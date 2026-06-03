"""CI gate: prove the FROZEN backend's native stack actually runs end to end.

Generates a short tone WAV, then drives the frozen binary over HTTP:
  upload   -> exercises pydub + bundled ffmpeg/ffprobe
  scan     -> exercises PyAV decode_audio + ctranslate2 (and onnxruntime/Silero
              when SMOKE_VAD=1)
Asserts each step returns HTTP 200 (word count may be 0 for a tone — the point
is that no native lib is missing). Downloads the 'tiny' model into a temp dir.

Usage:  python packaging/ci_smoke.py <path-to-frozen-binary>
Env:    SMOKE_VAD=1 to exercise the VAD/onnx path.
"""
from __future__ import annotations

import math
import os
import re
import struct
import subprocess
import sys
import tempfile
import time
import wave

import requests


def prefetch_model(model_name: str, models_dir: str) -> None:
    """Download the model (with retries) using the dev env's faster_whisper so
    the frozen binary loads it OFFLINE — decoupling the smoke from HuggingFace
    download flakiness/throttling, which otherwise stalls past the HTTP timeout."""
    cached = os.path.join(models_dir, f"models--Systran--faster-whisper-{model_name}")
    if os.path.isdir(cached):
        print(f"  model {model_name!r} already cached"); return
    from faster_whisper import WhisperModel
    last = None
    for attempt in range(1, 5):
        try:
            print(f"  prefetching model {model_name!r} (attempt {attempt})…", flush=True)
            WhisperModel(model_name, device="cpu", compute_type="int8", download_root=models_dir)
            return
        except Exception as e:  # noqa: BLE001
            last = e; print(f"    download failed: {e}", flush=True); time.sleep(8)
    raise RuntimeError(f"model prefetch failed after retries: {last}")


def make_tone(path: str, secs: int = 4, sr: int = 16000) -> None:
    with wave.open(path, "w") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        frames = bytearray()
        for i in range(secs * sr):
            frames += struct.pack("<h", int(6000 * math.sin(2 * math.pi * 220 * i / sr)))
        w.writeframesraw(bytes(frames))


def main() -> int:
    default_bin = os.path.join("dist", "song-scrubber-backend",
                               "song-scrubber-backend" + (".exe" if os.name == "nt" else ""))
    binary = sys.argv[1] if len(sys.argv) > 1 else default_bin
    vad = os.environ.get("SMOKE_VAD", "0")
    # Reuse a stable data dir across the two smoke runs (VAD off/on) so the model
    # is fetched once; SS_SMOKE_DATA lets CI share it between steps.
    workdir = os.environ.get("SS_SMOKE_DATA") or tempfile.mkdtemp(prefix="ss-ci-")
    models_dir = os.path.join(workdir, "models")
    os.makedirs(models_dir, exist_ok=True)
    prefetch_model("tiny", models_dir)

    clip = os.path.join(workdir, "tone.wav")
    make_tone(clip)

    env = dict(os.environ, SS_DATA_DIR=workdir, WHISPER_VAD_FILTER=vad)
    env.pop("SS_PORT", None)
    proc = subprocess.Popen([binary], env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)

    port = None
    t0 = time.time()
    while time.time() - t0 < 90:
        line = proc.stdout.readline()
        if not line:
            if proc.poll() is not None:
                print("backend exited early"); return 1
            continue
        sys.stdout.write("  [be] " + line)
        m = re.search(r"SONG_SCRUBBER_READY host=\S+ port=(\d+)", line)
        if m:
            port = int(m.group(1)); break
    if not port:
        print("no READY marker"); proc.kill(); return 1

    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(120):
            try:
                if requests.get(base + "/api/health", timeout=1).status_code == 200:
                    break
            except Exception:
                time.sleep(0.5)
        with open(clip, "rb") as f:
            up = requests.post(base + "/api/upload",
                               files={"file": ("tone.wav", f, "audio/wav")}, timeout=60)
        assert up.status_code == 200, f"upload {up.status_code}: {up.text[:200]}"
        sid = up.json()["session_id"]
        print(f"  upload OK (ffmpeg/ffprobe), session {sid}")

        sc = requests.post(base + "/api/scan",
                           json={"session_id": sid, "model": "tiny"}, timeout=600)
        assert sc.status_code == 200, f"scan {sc.status_code}: {sc.text[:300]}"
        print(f"  scan OK (PyAV+ctranslate2, VAD={vad}): words={sc.json()['transcript_word_count']}")
        print("CI SMOKE PASS")
        return 0
    finally:
        proc.terminate()
        try: proc.wait(5)
        except Exception: proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())

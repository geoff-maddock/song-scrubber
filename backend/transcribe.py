"""faster-whisper wrapper that returns word-level timestamps."""
from __future__ import annotations

import logging
from dataclasses import dataclass, asdict
from functools import lru_cache

import config

log = logging.getLogger("song_scrubber.transcribe")

# Bump when transcription parameters change so cached transcripts re-run.
PARAMS_VERSION = 3

# Long tracks make faster-whisper's seek/fallback logic drift and silently
# abandon whole sections (often the start). We instead transcribe fixed windows
# independently — each chunk gets a fresh decoder pass, so every second of audio
# is guaranteed a dedicated transcription. CHUNK_PAD gives each window a little
# context on both sides; words are "owned" only within the core (no overlap
# duplicates, no boundary gaps, since the cores tile contiguously).
CHUNK_SEC = 20.0
CHUNK_PAD_SEC = 5.0
SAMPLE_RATE = 16000


@dataclass
class Word:
    text: str
    start: float
    end: float
    probability: float

    def to_dict(self) -> dict:
        return asdict(self)


@lru_cache(maxsize=3)
def _load_model(model_name: str):
    """Load (and cache) a faster-whisper model, one instance per size.

    Models are stored in the project's `models/` dir (config.MODELS_DIR) rather
    than the user's ~/.cache. Once a model is present we load it offline so no
    network check or re-download happens on later runs.
    """
    from faster_whisper import WhisperModel

    kwargs = dict(
        device=config.WHISPER_DEVICE,
        compute_type=config.WHISPER_COMPUTE_TYPE,
        download_root=str(config.MODELS_DIR),
    )
    # Standard sizes map to a "Systran/faster-whisper-<size>" HF repo, cached as
    # this directory. If it's already there, skip the network entirely.
    cached = config.MODELS_DIR / f"models--Systran--faster-whisper-{model_name}"
    offline = cached.exists()
    if offline:
        kwargs["local_files_only"] = True
        log.info("loading model %r (offline) from %s", model_name, config.MODELS_DIR)
    else:
        log.info("model %r not cached — downloading to %s (first run, may take a "
                 "while)", model_name, config.MODELS_DIR)

    # Downloads can be slow/throttled (HuggingFace rate-limits anon requests);
    # retry a few times so a transient hiccup doesn't fail the whole scan.
    import time
    attempts = 1 if offline else 4
    last_err = None
    for i in range(1, attempts + 1):
        try:
            model = WhisperModel(model_name, **kwargs)
            log.info("model %r ready (device=%s compute=%s)", model_name,
                     config.WHISPER_DEVICE, config.WHISPER_COMPUTE_TYPE)
            return model
        except Exception as e:  # noqa: BLE001
            last_err = e
            log.warning("model %r load attempt %d/%d failed: %s",
                        model_name, i, attempts, e)
            if i < attempts:
                time.sleep(5)
    raise RuntimeError(
        f"Could not load model {model_name!r} after {attempts} attempt(s). "
        f"Last error: {last_err}"
    )


def transcribe(audio_path: str, model_name: str | None = None, progress=None) -> dict:
    """Transcribe a (WAV/MP3) file in fixed chunks and return words w/ timestamps.

    Returns: {"language": str, "duration": float, "words": [Word.to_dict, ...]}
    `model_name` selects the faster-whisper size (defaults to config.WHISPER_MODEL).
    `progress`, if given, is called with a 0..1 float as each chunk completes.
    """
    from faster_whisper.audio import decode_audio

    model = _load_model(model_name or config.WHISPER_MODEL)
    samples = decode_audio(audio_path, sampling_rate=SAMPLE_RATE)
    duration = len(samples) / SAMPLE_RATE
    log.info("transcribing %.1fs audio in %.0fs chunks", duration, CHUNK_SEC)

    words: list[dict] = []
    language: str | None = None
    core_start = 0.0
    while core_start < duration:
        core_end = min(core_start + CHUNK_SEC, duration)
        # Pad the window for context, but only keep words inside [core_start, core_end).
        lo = max(0.0, core_start - CHUNK_PAD_SEC)
        hi = min(duration, core_end + CHUNK_PAD_SEC)
        clip = samples[int(lo * SAMPLE_RATE):int(hi * SAMPLE_RATE)]

        segments, info = model.transcribe(
            clip,
            word_timestamps=True,
            vad_filter=config.WHISPER_VAD_FILTER,
            # Repetitive lyrics otherwise collapse the decoder into a loop.
            condition_on_previous_text=False,
            # "Keep everything we decode." Defaults make faster-whisper silently
            # drop whole windows on music — marking sung-over-beats as silence
            # (no_speech) or discarding repetitive/low-confidence segments. We'd
            # rather over-detect (a stray word you can toggle off) than miss
            # explicit words, so we relax all three discard thresholds.
            no_speech_threshold=1.0,
            compression_ratio_threshold=3.0,
            log_prob_threshold=-2.0,
        )
        if language is None:
            language = info.language
        for seg in segments:
            for w in (seg.words or []):
                start = w.start + lo  # chunk-relative -> absolute time
                if core_start <= start < core_end:
                    words.append(
                        Word(
                            text=w.word.strip(),
                            start=round(start, 3),
                            end=round(w.end + lo, 3),
                            probability=round(float(w.probability), 3),
                        ).to_dict()
                    )

        core_start = core_end
        if progress:
            progress(min(core_end / duration, 1.0))

    return {
        "language": language,
        "duration": round(duration, 3),
        "words": words,
    }


if __name__ == "__main__":
    # Quick CLI spike: python -m backend.transcribe path/to/clip.mp3
    import sys
    import json

    path = sys.argv[1]
    result = transcribe(path, progress=lambda p: print(f"  ...{p*100:5.1f}%", end="\r"))
    print()
    print(f"language={result['language']}  duration={result['duration']:.1f}s  "
          f"words={len(result['words'])}")
    print(json.dumps(result["words"][:25], indent=2))

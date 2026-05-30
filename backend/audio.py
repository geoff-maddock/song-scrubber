"""Audio editing: bleep / backmask segments and export to MP3."""
from __future__ import annotations

from pydub import AudioSegment
from pydub.generators import Sine

import config


def load_audio(path: str) -> AudioSegment:
    return AudioSegment.from_file(path)


def to_wav(src_path: str, dst_path: str) -> str:
    """Decode any input to a 16 kHz mono WAV (good for whisper) and save."""
    audio = AudioSegment.from_file(src_path)
    audio.set_frame_rate(16000).set_channels(1).export(dst_path, format="wav")
    return dst_path


def _make_bleep(duration_ms: int, reference: AudioSegment) -> AudioSegment:
    """Generate a bleep (tone or silence) matched to the reference loudness."""
    if not config.BLEEP_USE_TONE:
        return AudioSegment.silent(
            duration=duration_ms, frame_rate=reference.frame_rate
        ).set_channels(reference.channels)

    tone = Sine(config.BLEEP_FREQ_HZ).to_audio_segment(duration=duration_ms)
    tone = tone.set_frame_rate(reference.frame_rate).set_channels(reference.channels)
    # Match the tone roughly to the segment it replaces, then ease it down a touch.
    if reference.dBFS != float("-inf"):
        tone = tone.apply_gain(reference.dBFS - tone.dBFS - 3)
    return tone


def _replace_segment(
    audio: AudioSegment, start_ms: int, end_ms: int, replacement: AudioSegment
) -> AudioSegment:
    """Splice `replacement` in for [start_ms, end_ms] with short crossfades."""
    cf = min(config.CROSSFADE_MS, (end_ms - start_ms) // 2, len(replacement) // 2)
    cf = max(cf, 0)
    head = audio[:start_ms]
    tail = audio[end_ms:]
    # A crossfade can't exceed either piece being joined; clamp per side so a
    # hit at the very start/end (empty head or tail) just concatenates instead
    # of raising "Crossfade is longer than the original AudioSegment".
    cf_head = min(cf, len(head))
    cf_tail = min(cf, len(tail))
    out = head.append(replacement, crossfade=cf_head).append(tail, crossfade=cf_tail)
    return out


def apply_hits(audio: AudioSegment, hits: list[dict], default_mode: str) -> AudioSegment:
    """Apply all enabled hits. Process latest-first so earlier offsets stay valid."""
    enabled = [h for h in hits if h.get("enabled")]
    enabled.sort(key=lambda h: h["start"], reverse=True)

    out = audio
    pad = config.EDIT_PAD_MS
    for h in enabled:
        start_ms = max(0, int(h["start"] * 1000) - pad)
        end_ms = min(len(out), int(h["end"] * 1000) + pad)
        if end_ms <= start_ms:
            continue
        segment = out[start_ms:end_ms]
        mode = h.get("mode") or default_mode
        if mode == "backmask":
            replacement = segment.reverse()
        else:  # bleep
            replacement = _make_bleep(len(segment), segment)
        out = _replace_segment(out, start_ms, end_ms, replacement)
    return out


def export_mp3(audio: AudioSegment, dst_path: str, bitrate: str | None = None) -> str:
    audio.export(dst_path, format="mp3", bitrate=bitrate or config.EXPORT_BITRATE)
    return dst_path


def preview_hit(
    audio: AudioSegment, hit: dict, default_mode: str, context_ms: int = 1500
) -> AudioSegment:
    """Render a short snippet around one hit with its edit applied."""
    start_ms = max(0, int(hit["start"] * 1000) - context_ms)
    end_ms = min(len(audio), int(hit["end"] * 1000) + context_ms)
    snippet = audio[start_ms:end_ms]
    # Reposition the hit relative to the snippet and apply just this one.
    local = dict(hit)
    local["start"] = hit["start"] - start_ms / 1000
    local["end"] = hit["end"] - start_ms / 1000
    local["enabled"] = True
    return apply_hits(snippet, [local], default_mode)


def peaks(audio: AudioSegment, buckets: int = 800) -> list[float]:
    """Downsample to a small array of 0..1 peak magnitudes for waveform drawing."""
    import numpy as np

    samples = np.array(audio.get_array_of_samples())
    if audio.channels > 1:
        samples = samples.reshape((-1, audio.channels)).mean(axis=1)
    if samples.size == 0:
        return []
    samples = np.abs(samples.astype(np.float64))
    peak = samples.max() or 1.0
    chunks = np.array_split(samples, min(buckets, samples.size))
    return [round(float(c.max() / peak), 4) for c in chunks if c.size]

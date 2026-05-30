"""faster-whisper wrapper that returns word-level timestamps."""
from __future__ import annotations

from dataclasses import dataclass, asdict
from functools import lru_cache

import config

# Bump when transcription parameters change so cached transcripts re-run.
PARAMS_VERSION = 2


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
    if cached.exists():
        kwargs["local_files_only"] = True

    return WhisperModel(model_name, **kwargs)


def transcribe(audio_path: str, model_name: str | None = None, progress=None) -> dict:
    """Transcribe a (WAV/MP3) file and return words with timestamps.

    Returns: {"language": str, "duration": float, "words": [Word.to_dict, ...]}
    `model_name` selects the faster-whisper size (defaults to config.WHISPER_MODEL).
    `progress`, if given, is called with a 0..1 float as segments complete.
    """
    model = _load_model(model_name or config.WHISPER_MODEL)
    segments, info = model.transcribe(
        audio_path,
        word_timestamps=True,
        vad_filter=config.WHISPER_VAD_FILTER,
        # Songs repeat lyrics heavily; not conditioning on previous text keeps
        # the decoder from collapsing into a repetition loop and dropping the
        # later sections of the track.
        condition_on_previous_text=False,
    )

    words: list[dict] = []
    duration = float(info.duration) if info.duration else 0.0
    for seg in segments:
        if seg.words:
            for w in seg.words:
                words.append(
                    Word(
                        text=w.word.strip(),
                        start=round(float(w.start), 3),
                        end=round(float(w.end), 3),
                        probability=round(float(w.probability), 3),
                    ).to_dict()
                )
        if progress and duration:
            progress(min(seg.end / duration, 1.0))

    return {
        "language": info.language,
        "duration": duration,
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

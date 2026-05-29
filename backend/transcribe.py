"""faster-whisper wrapper that returns word-level timestamps."""
from __future__ import annotations

from dataclasses import dataclass, asdict
from functools import lru_cache

import config


@dataclass
class Word:
    text: str
    start: float
    end: float
    probability: float

    def to_dict(self) -> dict:
        return asdict(self)


@lru_cache(maxsize=1)
def _load_model():
    """Load (and cache) the faster-whisper model once per process."""
    from faster_whisper import WhisperModel

    return WhisperModel(
        config.WHISPER_MODEL,
        device=config.WHISPER_DEVICE,
        compute_type=config.WHISPER_COMPUTE_TYPE,
    )


def transcribe(audio_path: str, progress=None) -> dict:
    """Transcribe a (WAV/MP3) file and return words with timestamps.

    Returns: {"language": str, "duration": float, "words": [Word.to_dict, ...]}
    `progress`, if given, is called with a 0..1 float as segments complete.
    """
    model = _load_model()
    segments, info = model.transcribe(
        audio_path,
        word_timestamps=True,
        vad_filter=True,  # skip long instrumental/silent stretches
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

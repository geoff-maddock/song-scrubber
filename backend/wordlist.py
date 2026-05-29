"""Built-in + custom word list and transcript matching."""
from __future__ import annotations

import json
import re
from difflib import SequenceMatcher

import config

_PUNCT_RE = re.compile(r"[^\w']+", re.UNICODE)


def normalize(word: str) -> str:
    """Lowercase and strip surrounding punctuation."""
    return _PUNCT_RE.sub("", word.lower()).strip("'")


def load_builtin() -> set[str]:
    words: set[str] = set()
    if config.WORDLIST_FILE.exists():
        for line in config.WORDLIST_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                words.add(normalize(line))
    words.discard("")
    return words


def load_custom() -> list[str]:
    if config.CUSTOM_WORDLIST_FILE.exists():
        try:
            return json.loads(config.CUSTOM_WORDLIST_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return []
    return []


def save_custom(words: list[str]) -> None:
    cleaned = sorted({normalize(w) for w in words if normalize(w)})
    config.CUSTOM_WORDLIST_FILE.write_text(
        json.dumps(cleaned, indent=2), encoding="utf-8"
    )


def active_wordset(extra: list[str] | None = None) -> set[str]:
    words = load_builtin() | {normalize(w) for w in load_custom()}
    if extra:
        words |= {normalize(w) for w in extra}
    words.discard("")
    return words


def _variant_match(token: str, target: str) -> bool:
    """Catch simple plural / suffix variants without over-matching short words."""
    if token == target:
        return True
    if len(target) < 4:
        return False
    # token is target + common suffix (e.g. fuck -> fucking, fucker, fucks)
    for suffix in ("s", "es", "ed", "ing", "er", "ers", "in", "in'", "y"):
        if token == target + suffix:
            return True
    return False


def match_words(
    words: list[dict],
    extra: list[str] | None = None,
    fuzzy: bool = False,
    fuzzy_threshold: float = 0.86,
) -> list[dict]:
    """Match transcribed words against the active list; return hit dicts.

    Each hit: {id, word, matched, start, end, confidence, context, enabled, mode}
    `mode` is None here (inherits the global default chosen in the UI).
    """
    targets = active_wordset(extra)
    hits: list[dict] = []
    for i, w in enumerate(words):
        token = normalize(w["text"])
        if not token:
            continue

        matched: str | None = None
        for target in targets:
            if _variant_match(token, target):
                matched = target
                break
        if matched is None and fuzzy:
            for target in targets:
                if len(target) >= 4 and abs(len(token) - len(target)) <= 2:
                    if SequenceMatcher(None, token, target).ratio() >= fuzzy_threshold:
                        matched = target
                        break

        if matched is not None:
            context = " ".join(
                normalize(words[j]["text"]) or words[j]["text"]
                for j in range(max(0, i - 3), min(len(words), i + 4))
            )
            hits.append(
                {
                    "id": f"h_{i}",
                    "word": w["text"],
                    "matched": matched,
                    "start": w["start"],
                    "end": w["end"],
                    "confidence": w.get("probability", 0.0),
                    "context": context,
                    "enabled": True,
                    "mode": None,
                }
            )
    return hits

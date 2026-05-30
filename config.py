"""Central configuration for Song Scrubber."""
import os
import shutil
from pathlib import Path

# --- Paths ---------------------------------------------------------------
ROOT = Path(__file__).resolve().parent
TMP_DIR = ROOT / "tmp"
FRONTEND_DIR = ROOT / "frontend"
MODELS_DIR = ROOT / "models"  # faster-whisper models live here, not in ~/.cache
WORDLIST_FILE = ROOT / "backend" / "data" / "profanity.txt"
CUSTOM_WORDLIST_FILE = TMP_DIR / "custom_words.json"

TMP_DIR.mkdir(exist_ok=True)
MODELS_DIR.mkdir(exist_ok=True)


# --- ffmpeg --------------------------------------------------------------
# Look on PATH first (works on Linux/WSL/macOS and any Windows install on PATH),
# then fall back to optional bundled builds for machines without a system install.
# Override either with the FFMPEG_PATH / FFPROBE_PATH env vars.
_BUNDLED_DIRS = [
    Path(r"C:\Users\cutups\code\ffmpeg-2023\bin"),  # Windows: prebuilt bundle
]


def _find_tool(name: str, env_var: str) -> str:
    override = os.environ.get(env_var)
    if override:
        return override
    found = shutil.which(name)
    if found:
        return found
    for d in _BUNDLED_DIRS:
        for candidate in (d / name, d / f"{name}.exe"):
            if candidate.exists():
                return str(candidate)
    raise FileNotFoundError(
        f"{name} not found. Install it (e.g. `sudo apt install ffmpeg` on "
        f"Debian/WSL, `brew install ffmpeg` on macOS) or set {env_var}."
    )


def find_ffmpeg() -> str:
    return _find_tool("ffmpeg", "FFMPEG_PATH")


def find_ffprobe() -> str:
    return _find_tool("ffprobe", "FFPROBE_PATH")


FFMPEG_PATH = find_ffmpeg()
FFPROBE_PATH = find_ffprobe()

# Point pydub at the bundled binaries so no system install is required.
from pydub import AudioSegment  # noqa: E402

AudioSegment.converter = FFMPEG_PATH
AudioSegment.ffprobe = FFPROBE_PATH


# --- Transcription -------------------------------------------------------
# faster-whisper model size: tiny | base | small | medium | large-v3
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "small")
# Models the UI is allowed to request (guards against arbitrary HF downloads).
WHISPER_MODELS = ("tiny", "base", "small", "medium", "large-v3")
WHISPER_DEVICE = os.environ.get("WHISPER_DEVICE", "cpu")
WHISPER_COMPUTE_TYPE = os.environ.get("WHISPER_COMPUTE_TYPE", "int8")
# VAD (trained on speech) tends to mark sung vocals over loud music as
# non-speech and silently drop them — often the back third of a song. Off by
# default so the whole track is transcribed; scanning is slower but catches
# every word. Set WHISPER_VAD_FILTER=1 to re-enable it for speech-only audio.
WHISPER_VAD_FILTER = os.environ.get("WHISPER_VAD_FILTER", "0") == "1"


# --- Editing defaults ----------------------------------------------------
DEFAULT_MODE = "bleep"          # "bleep" | "backmask"
BLEEP_FREQ_HZ = 1000            # tone frequency for bleeps
BLEEP_USE_TONE = True           # True = tone, False = silence
EDIT_PAD_MS = 60                # extra padding around each detected word
CROSSFADE_MS = 5                # crossfade at edit boundaries to avoid clicks
EXPORT_BITRATE = "192k"

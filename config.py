"""Central configuration for Song Scrubber."""
import os
import shutil
import sys
from pathlib import Path

# --- Paths ---------------------------------------------------------------
# Two roots, so the same code runs both as a dev web app and as a frozen
# desktop bundle:
#   RES_ROOT  — read-only resources (code, frontend, bundled wordlist). Under
#               PyInstaller these live in the extraction dir (sys._MEIPASS).
#   DATA_ROOT — writable per-user state (models, sessions, custom words).
# In plain dev (not frozen, no SS_DATA_DIR) BOTH collapse to the repo root, so
# every path below is byte-identical to the original single-ROOT layout.
_FROZEN = getattr(sys, "frozen", False)
RES_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def _default_data_root() -> Path:
    """Writable dir for models/sessions/custom words.

    Honors SS_DATA_DIR (Electron passes app.getPath('userData')); when frozen
    without it, falls back to the per-OS app-data location; in dev collapses to
    the repo root so behavior is unchanged.
    """
    env = os.environ.get("SS_DATA_DIR")
    if env:
        return Path(env)
    if not _FROZEN:
        return Path(__file__).resolve().parent
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")
    return Path(base) / "SongScrubber"


DATA_ROOT = _default_data_root()
ROOT = RES_ROOT  # back-compat alias (was Path(__file__).parent)

# Writable state -> DATA_ROOT
TMP_DIR = DATA_ROOT / "tmp"
MODELS_DIR = DATA_ROOT / "models"  # faster-whisper models live here, not in ~/.cache
CUSTOM_WORDLIST_FILE = TMP_DIR / "custom_words.json"
# Read-only resources -> RES_ROOT
FRONTEND_DIR = RES_ROOT / "frontend"
WORDLIST_FILE = RES_ROOT / "backend" / "data" / "profanity.txt"

LOG_DIR = DATA_ROOT / "logs"

TMP_DIR.mkdir(parents=True, exist_ok=True)
MODELS_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)


# --- ffmpeg --------------------------------------------------------------
# Resolution order (see _find_tool): the FFMPEG_PATH / FFPROBE_PATH env vars
# first (the frozen runtime hook sets these to the bundled binaries; Electron
# can override), then PATH (dev/system installs), then any _BUNDLED_DIRS.
_BUNDLED_DIRS = [
    RES_ROOT / "ffmpeg",  # binaries bundled into the desktop build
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

# pydub locates ffprobe via which()/PATH (it does NOT honor AudioSegment.ffprobe
# for probing), so put the resolved ffmpeg dir on PATH. This is what makes the
# bundled binaries usable in the frozen app even with an otherwise-empty PATH;
# in dev it harmlessly re-adds the system ffmpeg dir.
for _tool_path in (FFMPEG_PATH, FFPROBE_PATH):
    _d = str(Path(_tool_path).resolve().parent)
    if _d and _d not in os.environ.get("PATH", "").split(os.pathsep):
        os.environ["PATH"] = _d + os.pathsep + os.environ.get("PATH", "")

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
# Models download from HuggingFace on first use; give slow/throttled connections
# more headroom per request so a big first download doesn't time out.
os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "60")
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

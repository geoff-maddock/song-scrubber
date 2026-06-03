"""PyInstaller runtime hook — runs in the frozen app BEFORE the entry script,
and crucially before config.py is imported (config resolves ffmpeg at import
time and reads these env vars).

Responsibilities:
  • Prevent the macOS OpenMP double-initialization abort (ctranslate2 +
    onnxruntime can each pull a libiomp/libomp).
  • If ffmpeg/ffprobe were bundled into the app, point config at them — unless
    the launcher (Electron) already provided explicit FFMPEG_PATH/FFPROBE_PATH.
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

_base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
for _tool, _var in (("ffmpeg", "FFMPEG_PATH"), ("ffprobe", "FFPROBE_PATH")):
    if os.environ.get(_var):
        continue  # respect an explicit path from the launcher
    for _cand in (
        _base / "ffmpeg" / _tool,
        _base / "ffmpeg" / f"{_tool}.exe",
        _base / _tool,
        _base / f"{_tool}.exe",
    ):
        if _cand.exists():
            os.environ[_var] = str(_cand)
            break

# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Song Scrubber backend sidecar (onedir).

Builds dist/song-scrubber-backend/ — a self-contained folder the Electron app
spawns. Entry point is sidecar.py (programmatic uvicorn, no reload/watchfiles).
Invoke from the repo root:  pyinstaller packaging/song_scrubber.spec
"""
import os
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

datas, binaries, hiddenimports = [], [], []

# Heavy native packages: pull python modules, data files, AND native libs.
# ctranslate2/onnxruntime/av carry .so/.dylib/.dll that won't be found by
# import analysis alone; faster_whisper carries the Silero VAD onnx asset.
for _pkg in (
    "faster_whisper",
    "ctranslate2",
    "onnxruntime",
    "av",
    "tokenizers",
    "huggingface_hub",
):
    _d, _b, _h = collect_all(_pkg)
    datas += _d
    binaries += _b
    hiddenimports += _h

# Make the Silero asset explicit (default-off VAD path is easy to miss).
datas += collect_data_files("faster_whisper")

# Our own resources, placed where config.RES_ROOT expects them.
datas += [
    (os.path.join(ROOT, "frontend"), "frontend"),
    (os.path.join(ROOT, "backend", "data"), os.path.join("backend", "data")),
]
hiddenimports += collect_submodules("backend")

# Bundle ffmpeg/ffprobe (fetched per-OS by packaging/fetch_ffmpeg.py) at
# <bundle>/ffmpeg/ so the runtime hook can point config at them — making the
# backend self-contained with no system ffmpeg. Optional: when absent (e.g. a
# dev rebuild), the app falls back to ffmpeg on PATH.
_ffmpeg_dir = os.path.join(SPECPATH, "ffmpeg")
if os.path.isdir(_ffmpeg_dir):
    for _f in os.listdir(_ffmpeg_dir):
        binaries.append((os.path.join(_ffmpeg_dir, _f), "ffmpeg"))

# uvicorn "standard" loop/protocol impls are imported lazily by string.
hiddenimports += [
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
    "uvicorn.lifespan.off",
    "anyio._backends._asyncio",
]

# setuptools' pkg_resources (pulled in transitively, then loaded by PyInstaller's
# pyi_rth_pkgres hook) imports jaraco.text -> jaraco.context -> backports.tarfile
# on newer setuptools. `backports` is a namespace package PyInstaller misses, so
# the frozen app crashes at startup with "No module named 'backports'". Bundle
# the whole chain. (Reproduces only with newer setuptools, e.g. on CI runners.)
import importlib.util as _ilu
for _m in ("backports", "backports.tarfile"):
    try:  # find_spec raises (not returns None) for a missing namespace pkg
        if _ilu.find_spec(_m) is not None:  # only add when actually installed
            hiddenimports.append(_m)
    except Exception:
        pass
for _pkg in ("jaraco", "backports", "pkg_resources"):
    try:
        hiddenimports += collect_submodules(_pkg)
    except Exception:
        pass

a = Analysis(
    [os.path.join(ROOT, "sidecar.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[os.path.join(SPECPATH, "runtime_hooks", "rthook_frozen_env.py")],
    excludes=["watchfiles", "tkinter", "matplotlib", "pytest", "IPython", "notebook"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="song-scrubber-backend",
    console=True,  # required: we print SONG_SCRUBBER_READY on stdout
    disable_windowed_traceback=False,
    strip=False,
    upx=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="song-scrubber-backend",
)

# Song Scrubber — Desktop (Electron) build

The desktop app wraps the existing FastAPI backend + frontend in an Electron
shell, with the Python backend frozen by PyInstaller into a self-contained
sidecar. **The original web workflow is unchanged** — `uvicorn backend.main:app
--reload` still runs the app exactly as before; everything desktop-related is
additive and inert unless frozen (`sys.frozen`) or `SS_DATA_DIR` is set.

## Architecture
Electron main (`electron/main.js`) spawns the frozen backend on a free localhost
port, waits for `/api/health`, then loads `http://127.0.0.1:<port>/` in a window.
The renderer stays same-origin with the API, so the frontend is unchanged apart
from vendored (offline) wavesurfer assets and an optional native Save dialog.

```
Electron main ──spawn──▶ song-scrubber-backend (PyInstaller onedir)
     │  poll /api/health           ├ backend.main:app (FastAPI + StaticFiles)
     │                             ├ faster-whisper / ctranslate2 / PyAV / onnx
     ▼  loadURL(127.0.0.1:port)    └ bundled ffmpeg/ffprobe
 BrowserWindow (frontend + preload: native save)
```
Writable state (models, sessions, custom words) lives in `SS_DATA_DIR`
(Electron passes `app.getPath('userData')`); read-only resources resolve from
the bundle. See `config.py` (`RES_ROOT` / `DATA_ROOT`).

## Prerequisites
- Python 3.11 + the project venv (`pip install -r requirements.txt`)
- `pip install pyinstaller==6.11.1 pyinstaller-hooks-contrib==2024.10`
- Node 20+ and `npm` (in `electron/`)

## Run in dev (no packaging)
Two terminals:
```bash
# 1) backend, exactly as before
uvicorn backend.main:app --reload          # serves on :8000

# 2) electron attaches to it (never spawns/kills it)
cd electron && npm install && npm run dev   # SS_DEV=1
```

## Build a packaged app (per-OS — native libs can't cross-compile)
```bash
# from repo root, on the target OS:
python packaging/fetch_ffmpeg.py                                  # LGPL ffmpeg+ffprobe
pyinstaller packaging/song_scrubber.spec --distpath dist --workpath build/pyi --noconfirm
python packaging/ci_smoke.py            # gate: real upload→scan on the frozen binary
SMOKE_VAD=1 python packaging/ci_smoke.py

cd electron
npm ci && npm run vendor                # vendor wavesurfer (committed; refresh only)
npm run build:linux   # or build:mac / build:win
# installers land in electron/release/
```

Locally test the frozen backend without packaging:
```bash
SS_SIDECAR_BIN="$PWD/dist/song-scrubber-backend/song-scrubber-backend" \
  SS_SMOKE=1 electron/node_modules/.bin/electron electron/ --no-sandbox
```

## CI
`.github/workflows/build.yml` runs the above per-OS (ubuntu-22.04, windows,
macos-13 x64, macos-14 arm64), gates on `ci_smoke.py` (both VAD paths), and
uploads installers as artifacts.

## Notes / not-yet-done
- **v1 ships unsigned** (Phase 7 deferred): macOS → right-click ▸ Open (or
  `xattr -dr com.apple.quarantine`); Windows → SmartScreen "More info ▸ Run anyway".
- **Models** download on first scan (default `small`) into `SS_DATA_DIR/models/`;
  a dedicated first-run progress modal is a planned polish item.
- **Size**: the static LGPL ffmpeg builds are ~175 MB each; a leaner shared build
  is a future size optimization (current Linux AppImage ≈ 400 MB).
- macOS arm64 ffmpeg source in `packaging/fetch_ffmpeg.py` is still a TODO
  (`SOURCES[("Darwin","arm64")]`).

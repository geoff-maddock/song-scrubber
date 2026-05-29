# 🎵 Song Scrubber

Drop in an MP3 → the app transcribes it, finds explicit words (built-in list + your own),
and lets you **bleep** or **backmask** each one individually before exporting a new MP3.

- **Backend:** Python + FastAPI, [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
  for word-level timestamps, `pydub`/`numpy` + `ffmpeg` for editing.
- **Frontend:** single `frontend/index.html` (vanilla JS + WaveSurfer.js via CDN — no build step).
- **Offline:** transcription runs locally; no audio leaves your machine.

> Note: the plan called for a React+Vite frontend; the MVP ships a single-file frontend
> instead to avoid a Node build step. Swap it for React later without touching the backend.

Requires **Python 3.10+** and `ffmpeg` (which bundles `ffprobe`).

## Setup

### Linux / WSL / macOS

```bash
# ffmpeg: `sudo apt install ffmpeg` (Debian/Ubuntu/WSL) or `brew install ffmpeg` (macOS)
cd song-scrubber
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

> On WSL, running from the native Linux filesystem (e.g. `~/song-scrubber`) is noticeably
> faster than `/mnt/c/...` — the whisper model and per-session temp files do a lot of I/O.

### Windows (PowerShell)

```powershell
cd C:\Users\cutups\code\song-scrubber
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

`ffmpeg`/`ffprobe` are looked up on `PATH` first, then from optional bundled build dirs
(e.g. `C:\Users\cutups\code\ffmpeg-2023\bin` on Windows). Override either with the
`FFMPEG_PATH` / `FFPROBE_PATH` env vars.

## Run

```bash
uvicorn backend.main:app --reload
```

Then open <http://127.0.0.1:8000>.

1. Drag in a song.
2. (Optional) add custom words, pick a default mode, toggle fuzzy matching.
3. **Scan for words** — first run downloads the whisper model (~100–500 MB depending on size).
4. Toggle hits on/off, set per-word bleep/backmask, preview (▶), seek (⤳).
5. **Export MP3**.

## Config (`config.py`)

| Setting | Default | Notes |
|---------|---------|-------|
| `WHISPER_MODEL` | `small` | `tiny`/`base` faster, `medium`/`large-v3` more accurate |
| `WHISPER_DEVICE` | `cpu` | set `cuda` if you have an NVIDIA GPU + CUDA |
| `DEFAULT_MODE` | `bleep` | `bleep` or `backmask` |
| `BLEEP_FREQ_HZ` | `1000` | bleep tone frequency |
| `BLEEP_USE_TONE` | `True` | `False` = silence instead of a tone |
| `EDIT_PAD_MS` | `60` | padding around each word so the whole syllable is covered |

All overridable via environment variables.

## Quick transcription test (no UI)

```powershell
python -m backend.transcribe path\to\clip.mp3
```

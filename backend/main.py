"""Song Scrubber FastAPI backend."""
from __future__ import annotations

import logging

import config  # noqa: F401  (configures ffmpeg paths on import)
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend import audio, logging_setup, sessions, transcribe, wordlist

logging_setup.setup_logging()
log = logging.getLogger("song_scrubber")

app = FastAPI(title="Song Scrubber")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def _unhandled_exception(request: Request, exc: Exception):
    """Log the full traceback and return JSON (not Starlette's plain-text 500,
    which the frontend can't parse) so the real error reaches the UI."""
    log.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": f"{type(exc).__name__}: {exc}"},
    )


# --- request models ------------------------------------------------------
class ScanRequest(BaseModel):
    session_id: str
    extra_words: list[str] = []
    fuzzy: bool = False
    model: str | None = None


class WordlistUpdate(BaseModel):
    add: list[str] = []
    remove: list[str] = []


class PreviewRequest(BaseModel):
    session_id: str
    hit: dict
    default_mode: str = config.DEFAULT_MODE


class ExportRequest(BaseModel):
    session_id: str
    hits: list[dict]
    default_mode: str = config.DEFAULT_MODE
    bitrate: str | None = None


# --- endpoints -----------------------------------------------------------
@app.get("/api/health")
def health():
    """Fast liveness probe — the Electron supervisor polls this before showing
    the window. Must stay cheap (no model load)."""
    return {"status": "ok"}


@app.get("/api/logs", response_class=PlainTextResponse)
def get_logs(lines: int = 300):
    """Tail of the app log — for in-app debugging. Includes key paths up top."""
    header = (
        f"# log file : {logging_setup.LOG_FILE}\n"
        f"# data dir : {config.DATA_ROOT}\n"
        f"# models   : {config.MODELS_DIR}\n"
        f"# ffmpeg   : {config.FFMPEG_PATH}\n"
        f"# ffprobe  : {config.FFPROBE_PATH}\n"
        f"# frozen   : {config._FROZEN}\n\n"
    )
    return header + logging_setup.tail(lines)


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    if not file.filename or not file.filename.lower().endswith((".mp3", ".wav", ".m4a", ".flac")):
        raise HTTPException(400, "Please upload an mp3/wav/m4a/flac file.")
    sess = sessions.new_session()
    with open(sess.source_path, "wb") as f:
        f.write(await file.read())

    clip = audio.load_audio(str(sess.source_path))
    sess.save_meta({"filename": file.filename, "duration": len(clip) / 1000.0})
    return {
        "session_id": sess.id,
        "filename": file.filename,
        "duration": len(clip) / 1000.0,
        "peaks": audio.peaks(clip),
    }


@app.post("/api/scan")
def scan(req: ScanRequest):
    sess = sessions.get_session(req.session_id)
    if not sess:
        raise HTTPException(404, "Session not found.")

    model_name = req.model or config.WHISPER_MODEL
    if model_name not in config.WHISPER_MODELS:
        raise HTTPException(400, f"Unknown model {model_name!r}.")

    meta = sess.load_meta() or {}
    # Cache the transcript per (params version, model). Re-transcribe when either
    # changes — e.g. the user switches to a more accurate model, or old truncated
    # transcripts predate the current params.
    stale = (
        meta.get("transcript_version") != transcribe.PARAMS_VERSION
        or meta.get("model") != model_name
    )
    if stale:
        log.info("scan: session=%s model=%s — transcoding to wav", sess.id, model_name)
        audio.to_wav(str(sess.source_path), str(sess.wav_path))
        log.info("scan: wav ready (%s); loading model + transcribing (first run "
                 "downloads the model)", sess.wav_path)
        result = transcribe.transcribe(str(sess.wav_path), model_name=model_name)
        meta.update(result)
        meta["transcript_version"] = transcribe.PARAMS_VERSION
        meta["model"] = model_name
        sess.save_meta(meta)
        log.info("scan: transcribed %d words", len(result.get("words", [])))
    else:
        log.info("scan: session=%s — using cached transcript", sess.id)

    hits = wordlist.match_words(meta["words"], extra=req.extra_words, fuzzy=req.fuzzy)
    return {
        "language": meta.get("language"),
        "duration": meta.get("duration"),
        "transcript_word_count": len(meta.get("words", [])),
        "model": model_name,
        "hits": hits,
    }


@app.get("/api/wordlist")
def get_wordlist():
    return {"builtin": sorted(wordlist.load_builtin()), "custom": wordlist.load_custom()}


@app.post("/api/wordlist")
def update_wordlist(req: WordlistUpdate):
    custom = set(wordlist.load_custom())
    custom |= {wordlist.normalize(w) for w in req.add}
    custom -= {wordlist.normalize(w) for w in req.remove}
    custom.discard("")
    wordlist.save_custom(sorted(custom))
    return {"custom": wordlist.load_custom()}


@app.post("/api/preview")
def preview(req: PreviewRequest):
    sess = sessions.get_session(req.session_id)
    if not sess:
        raise HTTPException(404, "Session not found.")
    clip = audio.load_audio(str(sess.source_path))
    snippet = audio.preview_hit(clip, req.hit, req.default_mode)
    out = sess.dir / f"preview_{req.hit.get('id', 'x')}.mp3"
    audio.export_mp3(snippet, str(out))
    return FileResponse(str(out), media_type="audio/mpeg")


@app.post("/api/export")
def export(req: ExportRequest):
    sess = sessions.get_session(req.session_id)
    if not sess:
        raise HTTPException(404, "Session not found.")
    clip = audio.load_audio(str(sess.source_path))
    edited = audio.apply_hits(clip, req.hits, req.default_mode)
    audio.export_mp3(edited, str(sess.export_path), bitrate=req.bitrate)
    meta = sess.load_meta() or {}
    name = meta.get("filename", "song.mp3").rsplit(".", 1)[0]
    return FileResponse(
        str(sess.export_path),
        media_type="audio/mpeg",
        filename=f"{name}_scrubbed.mp3",
    )


@app.get("/api/audio/{session_id}")
def get_audio(session_id: str):
    sess = sessions.get_session(session_id)
    if not sess or not sess.source_path.exists():
        raise HTTPException(404, "Audio not found.")
    return FileResponse(str(sess.source_path), media_type="audio/mpeg")


# --- static frontend (mounted last so /api/* wins) -----------------------
if config.FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(config.FRONTEND_DIR), html=True), name="ui")

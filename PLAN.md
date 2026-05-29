# Song Scrubber — Implementation Plan

A local web app that lets a user drag in an MP3, automatically detects explicit words
(from a built-in list plus user-supplied words), and either **bleeps** or **backmasks**
each occurrence. Every detected hit is individually toggleable, and the result can be
exported to a new MP3.

---

## 1. Decisions (locked in)

| Area | Choice |
|------|--------|
| Platform | **Local web app** — Python (FastAPI) backend + browser UI |
| Transcription | **faster-whisper** (local, offline, word-level timestamps) |
| Word list | **Built-in profanity list + user-added custom words** |
| Audio engine | **ffmpeg** (already present at `C:\Users\cutups\code\ffmpeg-2023\bin\ffmpeg.exe`) + `pydub`/`numpy` for segment edits |
| Censor modes | **Bleep** (1 kHz tone or silence) and **Backmask** (reverse the segment), chosen per-word and as a global default |

---

## 2. High-level flow

```
 ┌─────────┐   drag MP3    ┌──────────────┐   word timestamps   ┌──────────────┐
 │ Browser │ ────────────▶ │  FastAPI API │ ──────────────────▶ │ faster-whisper│
 │   UI    │ ◀──────────── │   backend    │ ◀────────────────── │  (transcribe) │
 └─────────┘   detections  └──────────────┘                     └──────────────┘
      │                          │
      │  toggle hits, pick mode  │  apply edits with ffmpeg/pydub
      │  preview, export         ▼
      │                    ┌──────────────┐
      └──────────────────▶ │  new MP3 out │
                           └──────────────┘
```

1. User drops an MP3 → uploaded to backend, stored in a per-session temp dir.
2. Backend decodes to WAV (ffmpeg) and runs faster-whisper with `word_timestamps=True`.
3. Backend matches each transcribed word against the active word list → list of **hits**
   (`word`, `start`, `end`, `confidence`, default action).
4. UI renders a waveform + a list of hits, each with a toggle (on/off) and a per-hit
   mode override (bleep / backmask). User can also add words and re-scan.
5. On preview/export, backend applies the enabled edits to the audio and renders an MP3.

---

## 3. Backend design (`backend/`)

### Stack
- **FastAPI** + **uvicorn** — REST + static file serving.
- **faster-whisper** — transcription with word timestamps (model size configurable;
  default `small` or `medium` for accuracy/speed balance; `tiny`/`base` for low-end CPU).
- **pydub** + **numpy** — load audio, slice segments, generate bleep tone, reverse for
  backmask, recombine.
- **ffmpeg** (bundled path) — decode MP3→WAV and encode final WAV→MP3. Set
  `pydub.AudioSegment.converter` to the local ffmpeg path so no system install is needed.

### Endpoints
| Method | Path | Purpose |
|--------|------|---------|
| `POST` | `/api/upload` | Accept MP3, create session, return `session_id` + duration + waveform peaks |
| `POST` | `/api/scan` | Run transcription + word matching for a session; return hits + full transcript |
| `GET`  | `/api/wordlist` | Return built-in + custom words |
| `POST` | `/api/wordlist` | Add/remove custom words (re-match without re-transcribing) |
| `POST` | `/api/preview` | Render a short audio snippet around one hit with its edit applied |
| `POST` | `/api/export` | Apply all enabled hits → produce final MP3, return download |
| `GET`  | `/api/audio/{session_id}` | Stream original audio for the player |

### Hit data model
```jsonc
{
  "id": "h_12",
  "word": "...",
  "start": 41.82,        // seconds
  "end": 42.31,
  "confidence": 0.93,
  "enabled": true,       // toggle
  "mode": "bleep",       // "bleep" | "backmask" | (inherits default if null)
  "context": "...the word in surrounding lyric..."
}
```

### Word matching
- Normalize transcript words (lowercase, strip punctuation).
- Match against the built-in set + custom set. Support:
  - exact match,
  - simple stem/variant matching (plurals, common suffixes),
  - optional fuzzy match toggle (catches mis-transcriptions) — off by default to avoid
    false positives.
- Each match gets a small time pad (e.g. ±60 ms) so the edit fully covers the syllable.

### Audio edit logic
- **Bleep:** replace `[start-pad, end+pad]` with a generated sine tone (default 1000 Hz)
  matched to the original loudness, or silence if the user prefers. Equal-power crossfade
  (~5 ms) at the boundaries to avoid clicks.
- **Backmask:** extract the segment, reverse the samples, splice it back in place
  (same boundaries, same crossfades).
- Edits are applied on a copy; the original is never mutated. Export re-encodes to MP3
  at the source bitrate (or user-selected).

---

## 4. Frontend design (`frontend/`)

### Stack
- Plain **React + Vite** (or a single-file build) served by FastAPI in production.
- **WaveSurfer.js** for the waveform + playback cursor + region overlays.

### Screens / components
1. **Drop zone** — drag an MP3, shows upload + scan progress.
2. **Settings bar** — global default mode (bleep/backmask), bleep tone vs silence,
   whisper model size, fuzzy-match toggle.
3. **Word list panel** — built-in list (collapsible), add/remove custom words, "Re-scan".
4. **Hit list** — one row per detection: timestamp, the word, context snippet,
   enable/disable toggle, per-hit mode dropdown, "preview" (play just that spot), and a
   "jump to" that seeks the waveform.
5. **Waveform** — colored regions for each enabled hit (color by mode); click a region to
   toggle it.
6. **Export bar** — pick bitrate/filename → download the censored MP3.

---

## 5. Project structure

```
song-scrubber/
├── PLAN.md                  (this file)
├── README.md                quickstart + usage
├── requirements.txt         python deps
├── config.py                ffmpeg path, model size, paths, defaults
├── backend/
│   ├── main.py              FastAPI app + routes
│   ├── transcribe.py        faster-whisper wrapper (word timestamps)
│   ├── wordlist.py          built-in list + matching logic
│   ├── audio.py             bleep / backmask / export via pydub+ffmpeg
│   ├── sessions.py          temp-dir session management + cleanup
│   └── data/profanity.txt   built-in word list
├── frontend/
│   ├── index.html
│   ├── src/...              React components
│   └── (built assets served by FastAPI)
└── tmp/                     per-session uploads + renders (gitignored)
```

---

## 6. Build order (milestones)

1. **Scaffold** — folders, `requirements.txt`, `config.py` (wire bundled ffmpeg), README.
2. **Transcription spike** — `transcribe.py`: given a WAV, return words with timestamps.
   Verify on a sample clip from the CLI before any UI.
3. **Word matching** — `wordlist.py` + built-in list; produce hits from transcript.
4. **Audio edits** — `audio.py`: implement bleep + backmask + export; unit-test on a
   known clip (verify boundaries land on the right syllables, no clicks).
5. **API** — `main.py`: upload → scan → export endpoints with session management.
6. **Frontend MVP** — drop zone, hit list with toggles, export button (no waveform yet).
7. **Waveform + previews** — WaveSurfer regions, per-hit preview, click-to-toggle.
8. **Polish** — settings (global mode, tone/silence, model size), custom-word re-scan,
   progress indicators, error handling, temp cleanup.

---

## 7. Key risks & mitigations

- **Transcription accuracy on sung/music audio** — Whisper is tuned for speech; lyrics
  over loud instrumentation reduce accuracy. Mitigations: use a larger model, allow fuzzy
  matching, and let the user manually add a hit by clicking the waveform (stretch goal).
- **Timestamp drift** — word boundaries may be slightly off; the ±pad and crossfades
  cover this. Make the pad adjustable.
- **CPU speed** — local whisper is slow on CPU. Show progress; default to a smaller model;
  cache the transcript so changing the word list doesn't re-transcribe.
- **False positives/negatives** — every hit is toggleable and the user can add words, so
  the human stays in control of the final result.

---

## 8. Stretch goals
- Manual hit creation by selecting a waveform region.
- Whisper GPU support (CUDA) when available.
- Remember custom word lists between sessions.
- Batch processing of multiple files.
- Additional censor styles (pitch-shift, gate, reverse-only the vowel).
```

# PRD: Local Voice Dictation App — Iteration 1

## 1. Context & Goal

Build a minimal desktop app that records the user's voice, transcribes it locally using Whisper, cleans the transcription with a local LLM, and displays the result for manual copy-paste. The purpose of Iteration 1 is to **validate transcription and cleanup quality** before investing in OS-level integration (global hotkey, auto-paste, menu bar).

**Non-goals for this iteration:**
- Global hotkey or push-to-talk behavior
- Auto-paste to active application
- Menu bar / tray app
- Packaging or installer
- Streaming/realtime transcription
- Settings UI
- Multiple language support

These will be considered for Iteration 2 after quality is confirmed.

## 2. Target Environment

- **Hardware:** MacBook Pro 14" (November 2023), M3 Pro
- **OS:** macOS (assume 14+ Sonoma or later)
- **Language:** English only
- **Privacy:** 100% local. No network calls except (a) one-time model downloads from Hugging Face, and (b) localhost HTTP to Ollama. No telemetry. No third-party services.

## 3. User Story

> As a user, I open the app, click Record, speak, click Stop, wait a few seconds, and see two text outputs: the raw Whisper transcription and a cleaned-up version. I can copy either one to the clipboard with a button click.

## 4. Functional Requirements

### 4.1 UI

A single window (~600×500px) containing, top to bottom:

1. **Status label** — shows `Idle` / `Recording...` / `Transcribing...` / `Cleaning up...` / `Done`
2. **Record button** — toggles between "● Record" (red dot, idle) and "■ Stop" (square, while recording). Disabled during transcription/cleanup.
3. **Recording timer** — `00:00` format, visible only while recording
4. **Raw transcription text area** — labeled "Raw transcription", read-only, scrollable, ~8 lines tall
5. **Copy raw button** — copies raw transcription to clipboard
6. **Cleaned transcription text area** — labeled "Cleaned", read-only, scrollable, ~8 lines tall
7. **Copy cleaned button** — copies cleaned transcription to clipboard

Both raw and cleaned outputs are shown side by side (or stacked) so the user can compare quality during this validation phase.

### 4.2 Recording flow

1. User clicks **Record**. App requests microphone permission on first run (macOS handles this via Info.plist or runtime prompt).
2. Audio capture begins: 16kHz, mono, 16-bit PCM, written to a temp WAV file under `/tmp/` or `tempfile.NamedTemporaryFile`.
3. Status updates to `Recording...`. Timer starts. Record button shows Stop state.
4. User clicks **Stop**. Audio capture ends. Temp WAV is finalized.
5. Status updates to `Transcribing...`. Record button is disabled.
6. Whisper model transcribes the WAV file. Raw text appears in the raw output area.
7. Status updates to `Cleaning up...`.
8. Raw text is sent to Ollama for cleanup. Cleaned text appears in cleaned output area.
9. Status updates to `Done`. Record button is re-enabled.
10. Temp WAV is deleted.

### 4.3 Error handling

- If Ollama is not running, show a clear error message in the cleaned text area: `Ollama not reachable at localhost:11434. Start Ollama and try again.` Raw transcription should still display.
- If Whisper fails (e.g., empty audio, decode error), show error in status and in raw text area.
- If recording fails to start (no mic permission), show error dialog with instructions to grant permission in System Settings.

## 5. Non-Functional Requirements

- **Latency target:** Transcription + cleanup of a 30-second clip should complete in under 15 seconds total on M3 Pro. (Whisper turbo via MLX should handle 30s of audio in 2-4s; Ollama 8B cleanup of ~100 words in 3-8s.)
- **Memory:** App + models loaded should fit comfortably in 16GB unified memory. Whisper-large-v3-turbo is ~1.5GB; Llama 3.1 8B Q4 is ~4.9GB.
- **UI responsiveness:** Transcription and LLM calls must run on a background thread. The UI must never freeze.

## 6. Technical Architecture

### 6.1 Stack

| Component | Choice | Rationale |
|---|---|---|
| Language | Python 3.11+ | Best ML ecosystem, fastest prototype |
| GUI | Tkinter (stdlib) | Zero install, sufficient for this UI |
| Audio capture | `sounddevice` + `soundfile` | Simple, reliable, well-maintained |
| Transcription | `mlx-whisper` | Apple Silicon-optimized, fastest Whisper backend on M-series |
| STT model | `mlx-community/whisper-large-v3-turbo` | Best accuracy/speed tradeoff for English; ~8x faster than large-v3 |
| LLM cleanup | Ollama HTTP API on `localhost:11434` | Standard local LLM runtime, simple REST interface |
| LLM model | `llama3.1:8b` | Good instruction-following, runs comfortably on M3 Pro |
| Clipboard | `pyperclip` | Simple cross-platform clipboard |
| Threading | `threading` (stdlib) | Standard pattern for keeping Tk responsive |

### 6.2 Project structure

```
voice-dictation/
├── README.md
├── requirements.txt
├── main.py              # Tkinter app entry point
├── recorder.py          # Audio capture (start/stop, returns WAV path)
├── transcriber.py       # mlx-whisper wrapper
├── cleaner.py           # Ollama HTTP client + cleanup prompt
└── config.py            # Constants (model names, sample rate, ports)
```

### 6.3 Module contracts

**`recorder.py`**
```python
class Recorder:
    def start(self) -> None: ...
    def stop(self) -> str:   # returns path to finalized WAV file
        ...
    @property
    def is_recording(self) -> bool: ...
    @property
    def elapsed_seconds(self) -> float: ...
```

**`transcriber.py`**
```python
def transcribe(wav_path: str) -> str:
    """Returns the raw transcription text. Blocking."""
```

**`cleaner.py`**
```python
def clean(raw_text: str) -> str:
    """Sends raw_text to Ollama with the cleanup prompt.
    Returns cleaned text. Raises CleanerError if Ollama unreachable."""
```

**`main.py`**
Owns the Tk window, wires buttons to recorder/transcriber/cleaner, manages background threads via a worker pattern, updates UI state via `root.after()` from worker threads.

### 6.4 LLM cleanup prompt

Use this prompt as the starting point (this is the most important lever for output quality and will need tuning):

```
You are a transcription editor. The input below is a raw speech-to-text transcription. Your job is to produce a clean, readable version of it.

Rules:
- Remove filler words (um, uh, like, you know, sort of, kind of) when they are clearly disfluencies, not meaningful content.
- Fix grammar and punctuation.
- Break run-on sentences into shorter, clearer ones.
- Correct obvious word-recognition errors using context (e.g., homophones).
- Preserve the speaker's meaning and tone. Do not add information that wasn't said. Do not summarize.
- Keep technical terms, names, and proper nouns as they appear unless clearly misrecognized.
- Output ONLY the cleaned text. No preamble, no explanation, no quotes around the output.

Raw transcription:
"""
{raw_text}
"""

Cleaned version:
```

Call this against `POST http://localhost:11434/api/generate` with `model: "llama3.1:8b"`, `stream: false`, and `prompt` set to the filled template. Parse `response.json()["response"]`.

## 7. Setup Requirements (one-time, user does these)

1. Install Homebrew (if not present).
2. Install ffmpeg: `brew install ffmpeg` (required by Whisper for audio decoding).
3. Install Ollama: download from ollama.com or `brew install ollama`.
4. Pull the LLM model: `ollama pull llama3.1:8b`.
5. Ensure Ollama is running: `ollama serve` (or it auto-starts as a service).
6. Install Python 3.11+ (via `brew install python@3.11` or pyenv).
7. Clone the repo and create a venv:
   ```
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
8. Run: `python main.py`. The first run will download the Whisper model (~1.5GB) from Hugging Face into `~/.cache/huggingface/`.

`requirements.txt`:
```
mlx-whisper
sounddevice
soundfile
numpy
pyperclip
requests
```

## 8. Build Plan (suggested order for Claude Code)

Each step is independently testable. Do not move on until the current step works.

### Step 1: Project scaffolding
- Create directory structure, `requirements.txt`, empty module files, `README.md` with run instructions.
- **Acceptance:** `pip install -r requirements.txt` succeeds; `python main.py` runs without error (empty window is fine).

### Step 2: Audio recording
- Implement `recorder.py`. Build a small standalone test that records 5 seconds and saves to `test.wav`.
- **Acceptance:** Playing `test.wav` reproduces clear audio of the user's voice.

### Step 3: Whisper transcription
- Implement `transcriber.py`. Build a standalone test that takes `test.wav` and prints the transcription.
- **Acceptance:** A test clip ("This is a test of the transcription system, recorded on a MacBook.") is transcribed accurately.

### Step 4: Ollama cleanup
- Implement `cleaner.py`. Build a standalone test that feeds a deliberately messy string ("um so like the the thing is i think we should uh maybe go with the the second option you know") and prints the cleaned output.
- **Acceptance:** Output reads as clean, grammatical English with fillers removed, e.g., "I think we should go with the second option."

### Step 5: Minimal Tkinter UI
- Build the window with all UI elements from §4.1, but wire them to placeholder functions that print to console. No threading yet.
- **Acceptance:** Window renders correctly, all buttons clickable, text areas display test strings.

### Step 6: Wire it all together with threading
- Connect Record/Stop to `recorder`. On Stop, kick off a background thread that calls `transcribe()`, updates the raw text area via `root.after()`, then calls `clean()`, then updates the cleaned text area.
- Implement Copy buttons.
- Implement status updates.
- **Acceptance:** End-to-end flow works. UI stays responsive during transcription and cleanup. Record a 30-second dictation and verify quality.

### Step 7: Error handling polish
- Add the error handling from §4.3.
- **Acceptance:** Killing Ollama mid-flow produces a clear error message, not a crash. Denying mic permission produces a clear error message.

## 9. Open Questions / Tuning Decisions Deferred to Build Time

These are things to figure out during/after Step 6, not before starting:

1. **Cleanup prompt iteration.** The prompt in §6.4 is a starting point. The user should record several real dictation samples and tune the prompt until cleaned output matches expectations. This is product work, not engineering work.
2. **Whisper model size fallback.** If `whisper-large-v3-turbo` feels slow on first try, the next step down is `mlx-community/whisper-small.en` (English-only, much smaller). Don't pre-optimize; only swap if real-world latency is unacceptable.
3. **Silence trimming.** If raw transcriptions consistently include long silences or hallucinated text at the start/end, consider adding a simple amplitude-based trim in `recorder.py` before passing to Whisper. Defer until observed.

## 10. Definition of Done for Iteration 1

- All 7 build steps pass their acceptance criteria.
- User can dictate a 1-minute paragraph and receive both raw and cleaned outputs within ~10-15 seconds.
- Cleaned output quality is subjectively comparable to ChatGPT voice dictation on the same input (this is the quality bar that justifies moving to Iteration 2).
- README documents setup, run, and known limitations.
- No network calls outside of model download and `localhost:11434`.

## 11. Iteration 2 Preview (NOT in scope for this PRD)

For context only — do not implement:
- Convert to a menu bar app (using `rumps` or PyObjC).
- Global push-to-talk hotkey (using `pynput`).
- Visual recording indicator overlay.
- Auto-paste into active application (requires Accessibility permission).
- Settings UI for prompt customization, model selection, hotkey config.
- Package as a `.app` bundle (using `py2app` or `briefcase`).

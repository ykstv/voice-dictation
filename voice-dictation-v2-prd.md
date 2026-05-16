# PRD: Voice Dictation v2 — Menu Bar + Global Hotkey

## 1. Context

Iteration 1 validated that local Whisper transcription produces high-quality output for English dictation. The Tkinter UI served its purpose (manual validation of raw + cleaned text), and the Llama 3.1 8B cleanup step was confirmed unnecessary (and counterproductive — over-edits).

**Iteration 2 turns this into a daily-driver tool.** No window. Hold a global hotkey to record; release to transcribe and copy result to clipboard. Menu bar icon for state feedback.

For the full history, architecture, and hard-won technical decisions from Iteration 1, read the Iteration 1 README in the `voice-dictation/` repo (not this repo). Critical decisions from that README — especially the **subprocess-isolated transcription** to avoid the MLX deadlock — are carried into this PRD by reference and must not be undone.

## 2. Project Location

Fresh repo at:

```
~/Documents/ClaudeLab/voice-dictation-v2/
```

This is a **new directory**, not an in-place refactor. Iteration 1's repo stays where it is for now, as a reference and safety net.

## 3. Files to Reuse vs. Build Fresh

From Iteration 1's `voice-dictation/`, **copy and use as-is** (do not modify unless explicitly required):

- `recorder.py` — `Recorder.start()` / `stop()` is exactly what hold-to-record needs.
- `transcriber.py` — the subprocess isolation is non-negotiable (MLX deadlocks otherwise). Keep verbatim.

From Iteration 1, **copy then prune**:

- `config.py` — keep `SAMPLE_RATE`, `CHANNELS`, `WHISPER_MODEL`. Drop everything Ollama-related.
- `requirements.txt` — keep `mlx-whisper`, `sounddevice`, `soundfile`, `numpy`, `pyperclip`. Drop `requests`. Add `pynput`, `rumps`.

Do **not** copy:

- `cleaner.py` (no LLM step in v2)
- `main.py` (UI is entirely different; full rewrite)
- `.venv/`, `__pycache__/`, test WAVs

The Whisper model stays in `~/.cache/huggingface/` (system cache, shared across projects). The Ollama model (`llama3.1:8b`) is no longer needed and the user can `ollama rm llama3.1:8b` to reclaim 4.6 GB.

## 4. User Flow

1. User launches the app from Terminal: `python main.py`.
2. A filled triangle icon appears in the macOS menu bar (top right). App is now **idle**.
3. User presses and holds `Control + Option + Command` (all three simultaneously, any order of press).
4. Icon changes to a **filled circle**. Audio recording begins.
5. User speaks while continuing to hold all three modifiers. A subtle system sound plays at recording start.
6. User releases any of the three modifiers. Recording stops. A subtle system sound plays at recording stop.
7. Icon changes to a **filled square**. Transcription begins (in a subprocess, see §6).
8. When transcription completes, the resulting text is written to the system clipboard via `pyperclip.copy()`.
9. Icon returns to **triangle**. App is idle again.
10. User pastes (`Cmd+V`) into any application of their choice.

No window. No notifications. No history. Console (stderr) is the only output for errors or debug messages.

## 5. Functional Requirements

### 5.1 Menu bar icon (rumps)

Three states, three icons, all monochrome shapes (no color, no animation):

| State | Icon |
|---|---|
| Idle | Triangle (▲) |
| Recording | Filled circle (●) |
| Transcribing | Filled square (■) |

Icons are PNG files in `assets/`, 22×22 logical pixels with a 44×44 retina variant. Template-style (black with transparency; macOS auto-adapts to light/dark menu bars). Generated as part of build step 2 below — do not require the user to draw them.

The menu bar app must have a dropdown menu with a single `Quit` item so the user can exit cleanly.

### 5.2 Global hotkey

- Chord: `Control + Option + Command` (all three modifier keys held simultaneously).
- Detected by virtual key code, not character — so it works regardless of active keyboard layout (English, Ukrainian, etc.).
- "Held" means: all three modifiers are currently pressed. Releasing any one triggers stop.
- Implemented with `pynput.keyboard.Listener`, tracking a set of currently-pressed keys.
- **Key-repeat guard:** ignore repeated keydown events for the same modifier. Only transition state on the *first* time all three are simultaneously pressed.

### 5.3 Recording

Reuses `recorder.py` from Iteration 1:

- `recorder.start()` on chord-pressed
- `recorder.stop()` on chord-released, off the main thread (decision #3 from Iteration 1 README — applies here too: `stop()` can be slow, must not block the menu bar event loop)
- Output: temp WAV file in `tempfile.gettempdir()`, 16 kHz mono int16

### 5.4 Transcription

Reuses `transcriber.py` from Iteration 1 (subprocess-isolated):

- Called from a background thread (same threading model as Iteration 1)
- On completion: `pyperclip.copy(text)`, then icon back to idle
- Temp WAV deleted after transcription

### 5.5 Memory while idle

By design, the app must consume minimal memory when idle. This is automatic because of decision #1 from Iteration 1: each transcription spawns a fresh subprocess that loads Whisper, transcribes, exits, and releases all memory.

**Expected behavior:**
- Idle: ~50–100 MB total (Python + rumps + pynput listener)
- During transcription: subprocess briefly loads ~1.5 GB, then exits
- Between transcriptions: back to ~50–100 MB

Do not introduce any "keep model loaded" optimization. The subprocess pattern is load-bearing for stability.

### 5.6 System sounds (subtle audio feedback)

Per user request (suggestion #1):

- On recording start: play a short, subtle system sound (the macOS "Pop" or "Tink" sound — `/System/Library/Sounds/Pop.aiff` or similar).
- On recording stop: play a different short system sound (e.g. `Tink.aiff`).
- Mechanism: `subprocess.Popen(['afplay', sound_path])` — non-blocking, no extra dependencies.
- Sounds are *audio cues only*. They do not replace the icon-state feedback; they augment it.

### 5.7 Maximum recording duration cap

Per user request (suggestion #2):

- Default: 5 minutes (300 seconds), defined as `MAX_RECORDING_SECONDS` in `config.py`.
- If the user holds the hotkey longer than this, recording auto-stops as if they released the chord, and proceeds to transcription normally.
- A message is printed to stderr: `[v2] Recording auto-stopped at max duration (300s).`
- Implementation: a `threading.Timer` started on recording start, cleared on recording stop, fires `_handle_chord_released()` if it reaches the cap.

### 5.8 Skip silent / very-short recordings

Per user request (suggestion #3):

- If recording duration is below `MIN_RECORDING_SECONDS` (default 0.5s), skip transcription entirely.
- Reasoning: prevents accidental brief taps of the chord from triggering a 2–3s transcription that produces Whisper hallucinations on near-silent audio, which would clobber the clipboard.
- Behavior on skip: stderr message `[v2] Recording too short (X.XXs), skipped.`, icon goes from circle directly back to triangle (no square / transcribing state), clipboard untouched.

### 5.9 Single-instance lockfile

Per user request (suggestion #5):

- On startup, check for `~/Documents/ClaudeLab/voice-dictation-v2/.lock`.
- If file exists and contains a PID of a running process, refuse to start. Print to stderr:
  ```
  [v2] Another instance is already running (PID xxxx). Exiting.
  ```
  and exit with code 1.
- If file exists but PID is stale (process gone), overwrite.
- On clean exit (Quit menu item), delete the lockfile.
- On crash, the stale lockfile is cleaned up on next launch via the PID check above.

### 5.10 Error handling

All errors print to stderr with a `[v2]` prefix and the failing operation. No log files. No popups.

Specific cases to handle:

- **Microphone permission denied**: catch `sounddevice.PortAudioError`, print `[v2] Microphone permission not granted. Open System Settings → Privacy & Security → Microphone and enable Python (or your terminal app).`, return icon to idle.
- **Accessibility permission denied for pynput**: pynput's listener will silently fail to receive events. On startup, print a one-time hint to stderr: `[v2] If hotkey doesn't trigger, grant Accessibility permission in System Settings → Privacy & Security → Accessibility.`
- **Transcription subprocess fails or times out (60s hard timeout)**: catch in the worker thread, print `[v2] Transcription failed: <error>`, return icon to idle. Clipboard untouched.
- **Whisper model not downloaded yet (first run)**: first run will block on download (~1.5 GB). Print `[v2] First-run model download in progress... this may take several minutes.` to stderr before kicking off the first transcription.

## 6. Non-Functional Requirements

- **Idle CPU**: <0.5% on M3 Pro when nothing is happening. (Listener is event-driven, not polling.)
- **Idle memory**: <150 MB resident.
- **End-to-end latency for a 10-second clip**: chord-release → clipboard updated in under 8 seconds (subprocess startup + Whisper load + transcribe).
- **No telemetry, no network calls** except the one-time model download on first run (already cached from Iteration 1; v2 reuses the same cache).

## 7. Architecture

### 7.1 Module layout

```
voice-dictation-v2/
├── assets/
│   ├── idle.png         (triangle, 22×22)
│   ├── idle@2x.png      (triangle, 44×44)
│   ├── recording.png    (circle, 22×22)
│   ├── recording@2x.png (circle, 44×44)
│   ├── transcribing.png (square, 22×22)
│   └── transcribing@2x.png (square, 44×44)
├── config.py            # constants: SAMPLE_RATE, CHANNELS, WHISPER_MODEL,
│                          HOTKEY_KEYS, MIN_RECORDING_SECONDS, MAX_RECORDING_SECONDS,
│                          LOCKFILE_PATH, sound paths
├── recorder.py          # copied verbatim from Iteration 1
├── transcriber.py       # copied verbatim from Iteration 1
├── hotkey.py            # pynput listener, chord detection, key-repeat guard,
│                          callbacks for chord_pressed / chord_released
├── lockfile.py          # single-instance check on startup, cleanup on exit
├── sounds.py            # play_start_sound(), play_stop_sound() via afplay
├── icons.py             # IconState enum, mapping to asset paths
├── app.py               # rumps.App subclass: menu bar, state machine,
│                          worker thread orchestration
├── main.py              # entry point: lockfile, app.run()
├── requirements.txt
└── README.md            # setup, run, permissions, troubleshooting
```

### 7.2 State machine

Three states, four transitions:

```
IDLE ──[chord pressed]──> RECORDING
RECORDING ──[chord released OR max duration hit]──> TRANSCRIBING
RECORDING ──[chord released, duration < min]──> IDLE  (skipped)
TRANSCRIBING ──[transcription complete]──> IDLE
```

State held in `app.py` as an `IconState` enum. Icon update happens on every transition. State transitions from worker threads marshal back to the rumps main thread via `rumps.Timer` or by setting `self.icon` directly (rumps tolerates this from threads on macOS in practice; verify during build).

### 7.3 Threading

Three threads in play, same discipline as Iteration 1:

1. **Main thread** — rumps event loop, owns the menu bar icon. Must never block.
2. **pynput listener thread** — internal to pynput, fires `on_press` / `on_release` callbacks. These callbacks must return quickly; they enqueue work to thread 3.
3. **Worker thread** — handles `recorder.stop()` (slow) and `transcribe()` (slow). Spawned fresh per recording. Posts icon updates back to the main thread.

`recorder.start()` itself is fast and can run on the listener thread directly.

### 7.4 Hotkey detection logic

`hotkey.py` maintains a set of currently-pressed modifier keys. On any modifier press/release, check whether the full chord is held. Trigger callbacks only on the *transitions* `not-all-held → all-held` and `all-held → not-all-held`. This is what filters out OS key-repeat and partial-chord noise.

Pseudocode:

```python
required = {Key.ctrl, Key.alt, Key.cmd}  # any side (left/right)
pressed = set()
was_all_held = False

def on_press(key):
    normalized = normalize_modifier(key)  # collapse left/right variants
    if normalized in required:
        pressed.add(normalized)
        check_transition()

def on_release(key):
    normalized = normalize_modifier(key)
    if normalized in required:
        pressed.discard(normalized)
        check_transition()

def check_transition():
    global was_all_held
    all_held_now = required.issubset(pressed)
    if all_held_now and not was_all_held:
        on_chord_pressed()
    elif was_all_held and not all_held_now:
        on_chord_released()
    was_all_held = all_held_now
```

Note: `pynput` reports left and right modifiers as distinct keys (`Key.ctrl_l`, `Key.ctrl_r`, etc.). `normalize_modifier()` collapses both sides into the generic `Key.ctrl` / `Key.alt` / `Key.cmd` for matching.

## 8. Setup

Documented in the new repo's README:

```bash
# 1. Create project directory
mkdir -p ~/Documents/ClaudeLab/voice-dictation-v2
cd ~/Documents/ClaudeLab/voice-dictation-v2

# 2. Set up venv
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3. Run
python main.py
```

### Permissions (one-time, macOS)

On first run, the user must grant two permissions:

1. **Microphone** — System Settings → Privacy & Security → Microphone → enable for Python (or the terminal app launching Python).
2. **Accessibility** — System Settings → Privacy & Security → Accessibility → enable for Python (or terminal). Required for global hotkey capture via `pynput`.

If either is missing, the app prints a hint to stderr. The user is expected to read the terminal output when something doesn't work.

These permissions are granted to the *binary* that launches Python — typically `Terminal.app` or `iTerm.app`. If you switch terminal apps, you'll need to re-grant.

## 9. Build Plan

Suggested order for Claude Code. Each step independently testable.

### Step 1: Project scaffold
- Create `~/Documents/ClaudeLab/voice-dictation-v2/` with directory structure from §7.1.
- Copy `recorder.py` and `transcriber.py` verbatim from Iteration 1 (`~/voice-dictation/`).
- Create `requirements.txt` with: `mlx-whisper`, `sounddevice`, `soundfile`, `numpy`, `pyperclip`, `pynput`, `rumps`.
- Empty stub files for the new modules.
- `pip install -r requirements.txt` succeeds.

**Acceptance:** `python -c "import rumps, pynput, mlx_whisper, sounddevice, pyperclip"` runs without error.

### Step 2: Icon assets
- Generate the six PNG files in `assets/` programmatically (use Pillow). Triangle, circle, square — black filled shapes on transparent background, 22×22 and 44×44.
- Provide a small `tools/generate_icons.py` script in the repo for regeneration. Commit the resulting PNGs.

**Acceptance:** Files exist at correct sizes. Manually open and visually verify.

### Step 3: Menu bar app skeleton
- `app.py` defines a minimal `rumps.App` subclass with the idle (triangle) icon and a Quit menu item.
- `main.py` instantiates and runs it.
- No hotkey, no state machine yet.

**Acceptance:** `python main.py` shows the triangle in the menu bar. Quit menu exits cleanly.

### Step 4: Lockfile
- Implement `lockfile.py`. On `main.py` startup, acquire the lock; on exit (via `atexit` or rumps `quit_application` hook), release it.
- Stale-PID check works.

**Acceptance:** Running `python main.py` twice produces the stderr message and exits the second instance with code 1.

### Step 5: Hotkey listener
- Implement `hotkey.py` with the state-tracking logic from §7.4.
- Standalone test mode: when run as `python hotkey.py`, prints `chord pressed` / `chord released` to stdout as the user presses/releases.

**Acceptance:** Standalone test correctly fires events. Critical: works regardless of active keyboard language (test by switching macOS input source to Ukrainian and verifying chord still triggers).

### Step 6: Wire hotkey → recorder → icon
- In `app.py`, chord-pressed starts recording and switches icon to circle. Chord-released stops recording on a worker thread.
- Skip transcription for now; just verify the temp WAV is produced.
- Implement min-duration skip (§5.8).
- Implement max-duration cap (§5.7).

**Acceptance:** Hold chord, talk, release. Icon goes triangle → circle → triangle (since transcription is stubbed). WAV file exists with audible content. Brief taps (<0.5s) produce no WAV and the stderr "too short" message. Holding for 5+ minutes auto-stops with stderr message.

### Step 7: Transcription + clipboard
- Worker thread calls `transcribe(wav)`, then `pyperclip.copy(result)`, then icon to idle.
- Icon goes to square during transcription.

**Acceptance:** Full flow works. Record a sentence, release, observe square briefly, then triangle. Paste anywhere — text matches what was said.

### Step 8: System sounds
- Implement `sounds.py`. Wire start/stop sounds in `app.py`.

**Acceptance:** Audible (subtle) feedback on chord press and release. No blocking.

### Step 9: Error paths
- Implement the error-handling cases from §5.10.
- Verify by simulating: stop Ollama (n/a — we don't use it), revoke mic permission, force a transcription subprocess crash by passing an invalid WAV.

**Acceptance:** Errors print to stderr in `[v2]` format. Icon always returns to idle. App does not crash.

### Step 10: README and polish
- Write the new repo's README with setup, permissions, run, troubleshooting, known limitations.
- Document that this iteration was built against the Iteration 1 README's hard-won decisions and they remain in force.

**Acceptance:** A reader following the README from scratch can set up and run the app on a clean Mac.

## 10. Definition of Done

- All 10 build steps pass acceptance.
- The user can run `python main.py`, see the triangle in the menu bar, hold `Ctrl+Opt+Cmd` to record, speak, release, and paste the transcription anywhere on the system.
- Idle memory under 150 MB.
- Works under both English and Ukrainian keyboard layouts (hotkey detection is layout-independent).
- No file is written to disk except temp WAVs (auto-cleaned), the lockfile (cleaned on exit), and stderr output (terminal only, not persisted).

## 11. Explicitly Out of Scope

These are *not* in Iteration 2. Do not add them.

- Auto-paste (Cmd+V simulation) — clipboard only.
- Transcription history.
- Settings UI.
- Configurable hotkey via UI (config.py edit is fine).
- LLM cleanup pass.
- Notifications (system or otherwise).
- Log files.
- Always-on-top overlay.
- `.app` bundling.
- Cross-platform support.
- Languages other than English (Whisper is multilingual but we constrain to English).
- Streaming / partial transcription.
- The Tkinter window from Iteration 1.

If any of these come up during build, push back to the user before implementing.

## 12. Reference: Iteration 1 Decisions Carried Forward

These are restated for the Claude Code instance building this. Full context in the Iteration 1 README, but the headlines:

1. **`transcribe()` must run in a fresh subprocess per call.** MLX deadlocks otherwise. Do not optimize this away.
2. **PortAudio: use `stream.abort()`, not `stream.stop()`.** Already in `recorder.py`. Don't change.
3. **`recorder.stop()` must run off the main thread.** Same threading discipline applies in v2 — but the "main thread" is now the rumps event loop, not Tk.
4. **Whisper `condition_on_previous_text=False`.** Already set in `transcriber.py`. Don't change.
5. **MLX-Whisper API has no `model=` kwarg.** Cannot preload model. Subprocess pattern is the only correct approach.

If anything in the existing `recorder.py` or `transcriber.py` seems wrong or improvable: do not change it without checking against the Iteration 1 README and asking the user first.

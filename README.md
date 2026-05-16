# Voice Dictation v2

Local push-to-talk dictation for macOS. Hold a chord, speak, release. Whisper transcription lands on your clipboard. Paste anywhere.

Lives in the menu bar. No window. No history. No cloud. Whisper runs locally via MLX.

## Setup

Apple Silicon Mac, macOS 14+, Python 3.11+ recommended.

```bash
cd ~/Documents/ClaudeLab/voice-dictation-v2  # adjust to your path
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

First transcription downloads `mlx-community/whisper-large-v3-turbo` (~1.5 GB) into `~/.cache/huggingface/`. Cached forever after. While it downloads, stderr prints `[v2] First-run model download in progress... this may take several minutes.`

## Permissions (one-time, macOS)

Both are granted to the *binary launching Python* — typically `Terminal.app` or `iTerm2.app`. If you switch terminals later, you'll need to re-grant.

1. **Microphone** — System Settings → Privacy & Security → Microphone → enable for your terminal.
2. **Accessibility** — System Settings → Privacy & Security → Accessibility → enable for your terminal. Required for global hotkey capture via `pynput`.

After granting either, **fully quit the terminal app (Cmd+Q) and reopen** — permissions only apply to processes spawned after the toggle flips.

## Run

```bash
.venv/bin/python main.py
```

A triangle icon appears in the menu bar.

- **Hold** `Ctrl + Option + Cmd` (any side, any order) — start recording. Icon → filled circle. Tink sound plays.
- **Release** any of the three — stop recording. Icon → filled square (transcription).
- When done — text is on clipboard. Glass chime plays. Icon → triangle.
- Paste with `Cmd+V` anywhere.

To quit: click the icon → Quit.

If a recording exceeds `MAX_RECORDING_SECONDS` (default 5 min), it auto-stops as if you released the chord. Brief taps under `MIN_RECORDING_SECONDS` (default 0.5s) are skipped — clipboard untouched, stderr prints `[v2] Recording too short (X.XXs), skipped.`

## Configuration

Edit [config.py](config.py):

| Knob | Purpose |
|---|---|
| `HOTKEY_KEYS` | Modifier chord. Tuple of `"ctrl"`, `"alt"`, `"cmd"` strings; hotkey.py maps them to pynput keys. |
| `MIN_RECORDING_SECONDS` | Below this, the tap is treated as accidental. |
| `MAX_RECORDING_SECONDS` | Recording auto-stops here. |
| `START_SOUND_PATH`, `START_SOUND_VOLUME` | Cue at recording start. `afplay -v <vol>`; values >1 amplify with mild clipping. |
| `DONE_SOUND_PATH`, `DONE_SOUND_VOLUME` | Cue when transcription text hits the clipboard. |
| `TRANSCRIBE_TIMEOUT_SECONDS` | Hard timeout on the transcription subprocess (default 60s; first-run download uses a separate 600s ceiling automatically). |
| `WHISPER_MODEL` | HuggingFace model ID. Changing this triggers a fresh download. |

## Troubleshooting

**`This process is not trusted!` in stderr** — Accessibility permission isn't active for the parent process. Toggle ON, fully `Cmd+Q` the terminal, reopen, then re-run.

**Hotkey doesn't trigger and no error** — almost always Accessibility. The startup hint in stderr reminds you each launch.

**`[v2] Microphone permission not granted.`** — toggle Microphone permission ON for the terminal, fully restart it, re-run.

**Menu bar icon missing on one of multiple displays** — System Settings → Desktop & Dock → Mission Control → enable "Displays have separate Spaces" (requires logout). The app creates a single `NSStatusItem`; macOS only replicates it across displays when each display has its own menu bar.

**Recording starts with a small delay after pressing the chord** — PortAudio's audio-device init (~50-200ms). The Tink cue plays during this window so by the time you hear it, real capture has begun. Eliminating this would require keeping the audio stream perpetually open, which would show the macOS mic-active indicator constantly.

**Second instance won't start** — by design. The `.lock` file blocks. If the first instance crashed without cleanup, the next launch reaps the stale lock automatically (PID check).

**Stale `.lock` after `kill -9` or similar** — the next launch reaps it. No manual cleanup needed.

## Architecture

Full PRD: [voice-dictation-v2-prd.md](voice-dictation-v2-prd.md). Iteration 1 PRD (for context): [whisper-dictation-prd.md](whisper-dictation-prd.md).

| File | Role |
|---|---|
| [main.py](main.py) | Acquire lockfile, run app. |
| [app.py](app.py) | rumps menu bar app; state machine (IDLE / RECORDING / TRANSCRIBING); worker thread orchestration. |
| [hotkey.py](hotkey.py) | Global chord detection via pynput; layout-independent (matches `pynput.Key` hardware codes, not produced character). |
| [recorder.py](recorder.py) | Audio capture via sounddevice → temp WAV. **Verbatim from Iteration 1.** |
| [transcriber.py](transcriber.py) | Subprocess-isolated mlx-whisper call. **Subprocess pattern verbatim from Iteration 1; optional `timeout` parameter added for v2.** |
| [lockfile.py](lockfile.py) | Single-instance enforcement with stale-PID reclaim. |
| [sounds.py](sounds.py) | afplay cues, non-blocking via `subprocess.Popen(start_new_session=True)`. |
| [icons.py](icons.py) | `IconState` enum, asset path lookup. |
| [config.py](config.py) | All tunables. |
| [assets/](assets/) | Triangle / circle / square PNGs at 22×22 and 44×44 (template images). |
| [tools/generate_icons.py](tools/generate_icons.py) | Re-generate the PNGs (requires Pillow). |

### Threading model

1. **Main thread** — rumps event loop, owns the menu bar icon. Never blocks.
2. **pynput listener thread** — fires `on_press` / `on_release`. Callbacks return quickly; they enqueue work to thread 3.
3. **Worker thread** — `recorder.stop()` (slow) and `transcribe()` (slow). Spawned fresh per recording. Posts icon updates back to the main thread (rumps tolerates `self.icon = …` from background threads in practice).

A `threading.Timer` is also briefly alive during a recording to enforce `MAX_RECORDING_SECONDS`.

## Carried forward from Iteration 1

The Iteration 1 README documents debugging cycles that should not be re-run. These decisions live unchanged in v2:

1. **`transcribe()` runs in a fresh subprocess per call.** MLX deadlocks otherwise after a few in-process invocations. Do not optimize this away — the ~2-3s subprocess startup is paid intentionally.
2. **PortAudio: use `stream.abort()`, not `stream.stop()`.** Already in [recorder.py](recorder.py). On the second recording lifecycle, `stop()` hangs in CoreAudio buffer flush; `abort()` doesn't.
3. **`recorder.stop()` runs off the main thread.** In v2 the main thread is rumps's event loop instead of Tk's, but the discipline is the same.
4. **Whisper `condition_on_previous_text=False`.** Set in [transcriber.py](transcriber.py). Without this, mlx-whisper can loop on silent or noisy clips.
5. **mlx-whisper's API has no `model=` kwarg.** Pre-loading isn't possible; the subprocess pattern is the only stable approach.

If `recorder.py` or `transcriber.py` looks improvable, read Iteration 1's README first and check with the user before changing.

## Out of scope (intentional)

- Auto-paste (clipboard only).
- Transcription history.
- Settings UI / configurable hotkey at runtime.
- LLM cleanup pass.
- System notifications.
- Log files.
- `.app` bundling.
- Cross-platform support.
- Streaming / partial transcription.
- Languages other than English (Whisper is multilingual; we don't constrain explicitly, but no special handling).
- Always-on-top overlay.

## Privacy

100% local. The only network call is the first-run model download from Hugging Face. No telemetry, no third-party services.

## Limits and known behavior

- Idle memory ~80 MB. During transcription, the subprocess briefly loads ~1.5 GB then exits.
- End-to-end latency (release → clipboard) for a 10s clip: typically <8s on M-series, dominated by subprocess startup + Whisper inference.
- Recording cap: 5 min (configurable). Min duration: 0.5s.
- Chord detection works regardless of active keyboard input source (tested with English and Ukrainian).
- The audio output device may go briefly idle between cues; if the start cue ever feels swallowed, bump `START_SOUND_VOLUME` or switch `START_SOUND_PATH` to a slightly longer file (e.g., `Bottle.aiff`).

"""rumps.App subclass: menu bar, state machine, worker thread orchestration."""
import os
import sys
import threading
from pathlib import Path

import pyperclip
import rumps
import sounddevice as sd

from config import MAX_RECORDING_SECONDS, MIN_RECORDING_SECONDS, WHISPER_MODEL
from hotkey import HotkeyListener
from icons import IconState, icon_path
from lockfile import release
from recorder import Recorder, RecorderError
from sounds import play_done_sound, play_start_sound
from transcriber import transcribe

FIRST_RUN_TIMEOUT_SECONDS = 600


def _model_cached() -> bool:
    cache_root = Path.home() / ".cache" / "huggingface" / "hub"
    model_id = WHISPER_MODEL.replace("/", "--")
    return (cache_root / f"models--{model_id}").exists()


class VoiceDictationApp(rumps.App):
    def __init__(self) -> None:
        super().__init__(
            name="VoiceDictation",
            icon=icon_path(IconState.IDLE),
            template=True,
            quit_button=None,
        )
        self.menu = [rumps.MenuItem("Quit", callback=self._on_quit)]
        self._state = IconState.IDLE
        self._state_lock = threading.Lock()
        self._recorder = Recorder()
        self._listener = HotkeyListener(
            on_chord_pressed=self._on_chord_pressed,
            on_chord_released=self._on_chord_released,
        )
        self._max_duration_timer: threading.Timer | None = None

    def run(self) -> None:
        sys.stderr.write(
            "[v2] If hotkey doesn't trigger, grant Accessibility permission in "
            "System Settings -> Privacy & Security -> Accessibility.\n"
        )
        self._listener.start()
        super().run()

    def _on_quit(self, _sender) -> None:
        self._listener.stop()
        release()
        rumps.quit_application()

    def _set_icon(self, state: IconState) -> None:
        self.icon = icon_path(state)

    def _on_chord_pressed(self) -> None:
        with self._state_lock:
            if self._state != IconState.IDLE:
                return
            self._state = IconState.RECORDING
        play_start_sound()
        try:
            self._recorder.start()
        except RecorderError as e:
            if isinstance(e.__cause__, sd.PortAudioError):
                sys.stderr.write(
                    "[v2] Microphone permission not granted. Open System Settings -> "
                    "Privacy & Security -> Microphone and enable Python (or your "
                    "terminal app).\n"
                )
            else:
                sys.stderr.write(f"[v2] Recording failed to start: {e}\n")
            self._reset_to_idle()
            return
        self._set_icon(IconState.RECORDING)
        timer = threading.Timer(MAX_RECORDING_SECONDS, self._on_max_duration)
        timer.daemon = True
        self._max_duration_timer = timer
        timer.start()

    def _on_chord_released(self) -> None:
        with self._state_lock:
            if self._state != IconState.RECORDING:
                return
            self._state = IconState.TRANSCRIBING
        if self._max_duration_timer is not None:
            self._max_duration_timer.cancel()
            self._max_duration_timer = None
        threading.Thread(target=self._worker, daemon=True).start()

    def _on_max_duration(self) -> None:
        sys.stderr.write(
            f"[v2] Recording auto-stopped at max duration ({MAX_RECORDING_SECONDS}s).\n"
        )
        self._on_chord_released()

    def _worker(self) -> None:
        elapsed = self._recorder.elapsed_seconds
        try:
            wav_path = self._recorder.stop()
        except RecorderError as e:
            if elapsed < MIN_RECORDING_SECONDS:
                sys.stderr.write(
                    f"[v2] Recording too short ({elapsed:.2f}s), skipped.\n"
                )
            else:
                sys.stderr.write(f"[v2] Recorder stop failed: {e}\n")
            self._reset_to_idle()
            return
        if elapsed < MIN_RECORDING_SECONDS:
            try:
                os.unlink(wav_path)
            except OSError:
                pass
            sys.stderr.write(
                f"[v2] Recording too short ({elapsed:.2f}s), skipped.\n"
            )
            self._reset_to_idle()
            return
        self._set_icon(IconState.TRANSCRIBING)
        if _model_cached():
            transcribe_timeout = None
        else:
            sys.stderr.write(
                "[v2] First-run model download in progress... this may take "
                "several minutes.\n"
            )
            sys.stderr.flush()
            transcribe_timeout = FIRST_RUN_TIMEOUT_SECONDS
        try:
            text = transcribe(wav_path, timeout=transcribe_timeout)
        except Exception as e:
            sys.stderr.write(
                f"[v2] Transcription failed: {type(e).__name__}: {e}\n"
            )
        else:
            pyperclip.copy(text)
            play_done_sound()
            preview = text if len(text) <= 80 else text[:77] + "..."
            sys.stderr.write(
                f"[v2] Transcribed ({elapsed:.2f}s, {len(text)} chars): {preview!r}\n"
            )
        finally:
            try:
                os.unlink(wav_path)
            except OSError:
                pass
            self._reset_to_idle()

    def _reset_to_idle(self) -> None:
        with self._state_lock:
            self._state = IconState.IDLE
        self._set_icon(IconState.IDLE)


def run() -> None:
    VoiceDictationApp().run()

"""Global hotkey listener.

Detects when all required modifier keys (HOTKEY_KEYS) are held simultaneously.
Layout-independent because pynput matches modifier keys by hardware code (Key
enum), not by produced character. Filters OS key-repeat by tracking the set
of currently-pressed modifiers and firing callbacks only on the transitions
not-all-held -> all-held and all-held -> not-all-held.

Standalone test mode:
    .venv/bin/python hotkey.py
Then hold Ctrl + Option + Cmd to see 'chord pressed' / 'chord released'.
Ctrl+C to exit.

Requires macOS Accessibility permission for the binary launching Python.
"""
import sys
from typing import Callable

from pynput import keyboard

from config import HOTKEY_KEYS


_KEY_BY_NAME = {
    "ctrl": keyboard.Key.ctrl,
    "alt": keyboard.Key.alt,
    "cmd": keyboard.Key.cmd,
}

REQUIRED_KEYS = frozenset(_KEY_BY_NAME[name] for name in HOTKEY_KEYS)


def _normalize(key) -> keyboard.Key | None:
    if key in (keyboard.Key.ctrl, keyboard.Key.ctrl_l, keyboard.Key.ctrl_r):
        return keyboard.Key.ctrl
    if key in (keyboard.Key.alt, keyboard.Key.alt_l, keyboard.Key.alt_r):
        return keyboard.Key.alt
    if key in (keyboard.Key.cmd, keyboard.Key.cmd_l, keyboard.Key.cmd_r):
        return keyboard.Key.cmd
    return None


class HotkeyListener:
    def __init__(
        self,
        on_chord_pressed: Callable[[], None],
        on_chord_released: Callable[[], None],
    ) -> None:
        self._on_pressed = on_chord_pressed
        self._on_released = on_chord_released
        self._pressed: set[keyboard.Key] = set()
        self._all_held = False
        self._listener: keyboard.Listener | None = None

    def _on_press(self, key) -> None:
        normalized = _normalize(key)
        if normalized is None or normalized not in REQUIRED_KEYS:
            return
        if normalized in self._pressed:
            return
        self._pressed.add(normalized)
        self._check_transition()

    def _on_release(self, key) -> None:
        normalized = _normalize(key)
        if normalized is None or normalized not in REQUIRED_KEYS:
            return
        self._pressed.discard(normalized)
        self._check_transition()

    def _check_transition(self) -> None:
        all_held_now = REQUIRED_KEYS.issubset(self._pressed)
        if all_held_now and not self._all_held:
            self._all_held = True
            self._on_pressed()
        elif self._all_held and not all_held_now:
            self._all_held = False
            self._on_released()

    def start(self) -> None:
        self._listener = keyboard.Listener(
            on_press=self._on_press, on_release=self._on_release
        )
        self._listener.start()

    def stop(self) -> None:
        if self._listener is not None:
            self._listener.stop()
            self._listener = None

    def join(self) -> None:
        if self._listener is not None:
            self._listener.join()


if __name__ == "__main__":
    print(
        "Hold Ctrl + Option + Cmd to fire events. Ctrl+C to exit.\n"
        "If nothing prints when you hold the chord, the binary launching this\n"
        "Python lacks Accessibility permission (System Settings -> Privacy &\n"
        "Security -> Accessibility).",
        flush=True,
    )
    listener = HotkeyListener(
        on_chord_pressed=lambda: print("chord pressed", flush=True),
        on_chord_released=lambda: print("chord released", flush=True),
    )
    listener.start()
    try:
        listener.join()
    except KeyboardInterrupt:
        listener.stop()
        sys.exit(0)

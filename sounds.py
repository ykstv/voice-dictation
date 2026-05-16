"""System sound cues via afplay. Non-blocking, no extra dependencies."""
import subprocess

from config import (
    DONE_SOUND_PATH,
    DONE_SOUND_VOLUME,
    START_SOUND_PATH,
    START_SOUND_VOLUME,
)


def _play(path: str, volume: float) -> None:
    try:
        subprocess.Popen(
            ["afplay", "-v", str(volume), path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        pass


def play_start_sound() -> None:
    _play(START_SOUND_PATH, START_SOUND_VOLUME)


def play_done_sound() -> None:
    _play(DONE_SOUND_PATH, DONE_SOUND_VOLUME)

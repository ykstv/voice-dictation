"""IconState enum and asset path mapping."""
import enum
import os

from config import ASSETS_DIR


class IconState(enum.Enum):
    IDLE = "idle"
    RECORDING = "recording"
    TRANSCRIBING = "transcribing"


def icon_path(state: IconState) -> str:
    return os.path.join(ASSETS_DIR, f"{state.value}.png")

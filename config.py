import os

SAMPLE_RATE = 16000
CHANNELS = 1
SAMPLE_WIDTH_BITS = 16

WHISPER_MODEL = "mlx-community/whisper-large-v3-turbo"

HOTKEY_KEYS = ("ctrl", "alt", "cmd")

MIN_RECORDING_SECONDS = 0.5
MAX_RECORDING_SECONDS = 300

_PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
LOCKFILE_PATH = os.path.join(_PROJECT_DIR, ".lock")
ASSETS_DIR = os.path.join(_PROJECT_DIR, "assets")

START_SOUND_PATH = "/System/Library/Sounds/Tink.aiff"
START_SOUND_VOLUME = 5.0
DONE_SOUND_PATH = "/System/Library/Sounds/Glass.aiff"
DONE_SOUND_VOLUME = 1.0

TRANSCRIBE_TIMEOUT_SECONDS = 60

import queue
import tempfile
import threading
import time

import numpy as np
import sounddevice as sd
import soundfile as sf

from config import CHANNELS, SAMPLE_RATE


class RecorderError(Exception):
    pass


class Recorder:
    def __init__(self, sample_rate: int = SAMPLE_RATE, channels: int = CHANNELS):
        self._sample_rate = sample_rate
        self._channels = channels
        self._frames_queue: queue.Queue[np.ndarray] = queue.Queue()
        self._stream: sd.InputStream | None = None
        self._start_time: float | None = None
        self._stop_time: float | None = None
        self._lock = threading.Lock()

    @property
    def is_recording(self) -> bool:
        with self._lock:
            return self._stream is not None

    @property
    def elapsed_seconds(self) -> float:
        with self._lock:
            if self._start_time is None:
                return 0.0
            end = self._stop_time if self._stop_time is not None else time.monotonic()
            return end - self._start_time

    def _callback(self, indata, frames, time_info, status):
        if status:
            pass
        self._frames_queue.put(indata.copy())

    def start(self) -> None:
        with self._lock:
            if self._stream is not None:
                raise RecorderError("Recorder is already running")
            while not self._frames_queue.empty():
                try:
                    self._frames_queue.get_nowait()
                except queue.Empty:
                    break
            try:
                self._stream = sd.InputStream(
                    samplerate=self._sample_rate,
                    channels=self._channels,
                    dtype="int16",
                    callback=self._callback,
                )
                self._stream.start()
            except Exception as e:
                self._stream = None
                raise RecorderError(f"Failed to start recording: {e}") from e
            self._start_time = time.monotonic()
            self._stop_time = None

    def stop(self) -> str:
        with self._lock:
            stream = self._stream
            if stream is None:
                raise RecorderError("Recorder is not running")
            self._stream = None
            self._stop_time = time.monotonic()
        try:
            stream.abort()
            stream.close()
        except Exception as e:
            raise RecorderError(f"Failed to stop recording cleanly: {e}") from e

        frames: list[np.ndarray] = []
        while True:
            try:
                frames.append(self._frames_queue.get_nowait())
            except queue.Empty:
                break

        if not frames:
            raise RecorderError("No audio was captured")

        audio = np.concatenate(frames, axis=0)

        tmp = tempfile.NamedTemporaryFile(
            prefix="voice-dictation-", suffix=".wav", delete=False
        )
        tmp.close()
        sf.write(tmp.name, audio, self._sample_rate, subtype="PCM_16")
        return tmp.name


if __name__ == "__main__":
    print("Recording 5 seconds... speak now.")
    r = Recorder()
    r.start()
    time.sleep(5)
    path = r.stop()
    print(f"Wrote: {path}")
    print(f"Elapsed: {r.elapsed_seconds:.2f}s")

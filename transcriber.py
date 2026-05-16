import json
import os
import subprocess
import sys

from config import TRANSCRIBE_TIMEOUT_SECONDS, WHISPER_MODEL


class TranscriberError(Exception):
    pass


def _transcribe_inproc(wav_path: str) -> str:
    """Actual mlx-whisper call. Run in a fresh subprocess from transcribe()."""
    import mlx_whisper

    result = mlx_whisper.transcribe(
        wav_path,
        path_or_hf_repo=WHISPER_MODEL,
        condition_on_previous_text=False,
    )
    text = result.get("text", "")
    if not isinstance(text, str):
        raise TranscriberError("Whisper returned no text")
    return text.strip()


def transcribe(wav_path: str, timeout: float | None = None) -> str:
    """Returns the raw transcription text. Blocking.

    Runs in a subprocess to isolate MLX state from the main Tk process,
    which avoided a deadlock observed after several in-process calls.

    timeout: subprocess hard timeout in seconds. Defaults to config's
    TRANSCRIBE_TIMEOUT_SECONDS. v2 callers pass a higher value on first
    run, since the initial 1.5 GB model download won't fit the default 60s.
    """
    if timeout is None:
        timeout = TRANSCRIBE_TIMEOUT_SECONDS
    proc = subprocess.run(
        [sys.executable, os.path.abspath(__file__), "--worker", wav_path],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise TranscriberError(
            f"Whisper subprocess failed (exit {proc.returncode}): "
            f"{proc.stderr.strip()[-500:]}"
        )
    try:
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError) as e:
        raise TranscriberError(
            f"Whisper subprocess produced unparseable output: {proc.stdout[-500:]}"
        ) from e
    if "error" in payload:
        raise TranscriberError(payload["error"])
    return payload["text"]


def _worker_main() -> int:
    wav_path = sys.argv[2]
    try:
        text = _transcribe_inproc(wav_path)
        sys.stdout.write(json.dumps({"text": text}) + "\n")
        return 0
    except Exception as e:
        sys.stdout.write(json.dumps({"error": f"{type(e).__name__}: {e}"}) + "\n")
        return 1


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--worker":
        sys.exit(_worker_main())
    path = sys.argv[1] if len(sys.argv) > 1 else "test.wav"
    print(f"Transcribing {path}...")
    print(_transcribe_inproc(path))

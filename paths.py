"""Where Glaux finds its files.

Read-only resources (assets/, models/) sit next to the code in development and inside the
PyInstaller bundle (sys._MEIPASS) when packaged. Writable data (logs) stays next to the code in
development, but goes to %LOCALAPPDATA%\Glaux when packaged, because the install folder may not
be writable."""
import os
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> Path:
    return Path(sys._MEIPASS) if is_frozen() else _HERE


def data_dir() -> Path:
    if not is_frozen():
        return _HERE
    base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    path = Path(base) / "Glaux"
    path.mkdir(parents=True, exist_ok=True)
    return path


ASSETS = resource_dir() / "assets"
MODELS = resource_dir() / "models"


def whisper_source(name: str) -> str:
    """A bundled faster-whisper model folder if present, else the model name (downloaded on first use)."""
    local = MODELS / f"faster-whisper-{name}"
    return str(local) if (local / "model.bin").exists() else name

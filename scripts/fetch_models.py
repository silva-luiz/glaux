"""Prepares models/ for packaging: copies the bundled Whisper models into models/ (real files,
not Hugging Face cache symlinks) and checks that the translation models were converted.

Usage: .venv\Scripts\python scripts\fetch_models.py
Exit code 1 if a translation model is missing."""
import os
import sys
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")  # the Xet downloader can stall at 0 bytes

from huggingface_hub import snapshot_download  # noqa: E402

MODELS = Path(__file__).resolve().parent.parent / "models"
WHISPER = ("base", "base.en")  # the only sizes Glaux uses by default
TRANSLATION = ("opus-mt-en-ptbr", "opus-mt-itc-ptbr")


def main() -> int:
    missing = [name for name in TRANSLATION if not (MODELS / name / "model.bin").exists()]
    if missing:
        print(f"Modelos de tradução ausentes: {', '.join(missing)}.\n"
              "Rode scripts\setup_windows.ps1 primeiro para converter os modelos de tradução.",
              file=sys.stderr)
        return 1
    for size in WHISPER:
        target = MODELS / f"faster-whisper-{size}"
        print(f"Whisper {size} -> {target}")
        snapshot_download(f"Systran/faster-whisper-{size}", local_dir=target,
                          allow_patterns=["config.json", "model.bin", "tokenizer.json", "vocabulary.*"])
    print("Modelos prontos.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

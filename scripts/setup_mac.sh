#!/usr/bin/env bash
# Glaux - one-shot setup for macOS.
#   bash scripts/setup_mac.sh
# Safe to re-run: every step is skipped when already done.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

# Translation models: "Hugging Face id|folder under models/"
MODELS=(
  "Helsinki-NLP/opus-mt-tc-big-en-pt|models/opus-mt-en-ptbr"    # English -> Portuguese
  "Helsinki-NLP/opus-mt-tc-big-itc-itc|models/opus-mt-itc-ptbr" # Spanish/French -> Portuguese
)

step() { printf '\n\033[36m==> %s\033[0m\n' "$1"; }
die()  { printf '\n\033[31mERROR: %s\033[0m\n' "$1" >&2; exit 1; }

# 1. Python (3.10+ with Tkinter)
step "Checking Python"
PY="${PYTHON:-python3}"
command -v "$PY" >/dev/null || die "python3 not found. Install Python 3.12 from https://www.python.org/downloads/macos/"
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
  || die "Glaux needs Python 3.10+. Found: $("$PY" --version). Install it from https://www.python.org/downloads/macos/"
"$PY" -c 'import tkinter' 2>/dev/null \
  || die "This Python has no Tkinter. Use the python.org installer, or with Homebrew run: brew install python-tk@$("$PY" -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')"
echo "$("$PY" --version) (Tkinter OK)"

# 2. BlackHole virtual audio device (macOS has no built-in way to record system audio)
step "Checking the BlackHole audio driver"
if system_profiler SPAudioDataType 2>/dev/null | grep -qi "BlackHole"; then
  echo "BlackHole found."
else
  echo "BlackHole 2ch is NOT installed. Install it with ONE of:"
  echo "   brew install blackhole-2ch"
  echo "   or the installer from https://existential.audio/blackhole/"
  echo "Then follow 'Route the audio' in the README. (Setup continues; Glaux will warn until it is installed.)"
fi

# 3. App environment
step "Creating the app environment (.venv) and installing dependencies"
[ -x .venv/bin/python ] || "$PY" -m venv .venv
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r requirements.txt

# 4. Translation models (one-time conversion to CTranslate2; needs PyTorch only while converting)
missing=()
for m in "${MODELS[@]}"; do
  [ -f "${m#*|}/model.bin" ] || missing+=("$m")
done
if [ ${#missing[@]} -gt 0 ]; then
  step "Converting translation models (one time, downloads ~2.5 GB, takes 10-30 min)"
  if [ "$(uname -m)" != "arm64" ]; then
    echo "Note: on Intel Macs PyTorch may not install for recent Python versions. If this step fails,"
    echo "copy the 'models' folder from another computer where the setup worked (Windows or Apple Silicon)."
  fi
  # Hugging Face's newer "Xet" downloader can stall at 0 bytes; the classic HTTP download is reliable.
  export HF_HUB_DISABLE_XET=1
  [ -x _cv/bin/python ] || "$PY" -m venv _cv
  _cv/bin/python -m pip install --quiet --upgrade pip
  _cv/bin/python -m pip install --quiet torch numpy transformers sentencepiece sacremoses ctranslate2
  for m in "${missing[@]}"; do
    echo "Converting ${m%%|*} -> ${m#*|}"
    _cv/bin/ct2-transformers-converter --model "${m%%|*}" --output_dir "${m#*|}" \
      --quantization int8 --copy_files source.spm target.spm --force
  done
  rm -rf _cv
else
  step "Translation models already installed"
fi

# 5. Icon and Glaux.app
step "Creating the icon and Glaux.app"
[ -f assets/glaux.icns ] || .venv/bin/python make_icon.py
bash "$ROOT/scripts/create_mac_app.sh"

step "Done! Open Glaux from Launchpad / Spotlight (Cmd+Space, type 'Glaux')."
echo "The speech model (~500 MB) downloads automatically the first time Glaux starts."
echo "On first launch macOS asks for Microphone permission: allow it (it is how apps read BlackHole)."

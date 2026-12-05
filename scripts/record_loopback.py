"""Records whatever the computer is playing (the same audio Glaux hears) to a .wav file,
to build test clips for test_pipeline.py.

Usage: python scripts/record_loopback.py recordings/en.wav --seconds 60
Output: 16 kHz, mono, 16-bit PCM. Recordings are git-ignored (third-party content).
"""
import argparse
import queue
import sys
import time
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from audio import SR, AudioCapture  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="Record the system audio to a 16 kHz mono .wav file.")
    ap.add_argument("out", type=Path)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--device", type=int, default=None, help="capture device index (default: system output)")
    args = ap.parse_args()

    cap = AudioCapture(args.device)
    print(f"Recording {args.seconds:.0f}s from: {cap.name}")
    chunks, got = [], 0
    cap.start()
    end = time.monotonic() + args.seconds
    try:
        while time.monotonic() < end:
            try:
                c = cap.out.get(timeout=0.3)
            except queue.Empty:
                # WASAPI delivers nothing while nothing plays: keep the timeline as silence
                c = np.zeros(int(SR * 0.3), np.float32)
            chunks.append(c)
            got += len(c)
    finally:
        cap.stop()

    audio = np.concatenate(chunks) if chunks else np.zeros(0, np.float32)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(args.out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
    rms = float(np.sqrt(np.mean(audio ** 2))) if len(audio) else 0.0
    print(f"Saved {args.out} ({len(audio) / SR:.1f}s, RMS {rms:.4f})")


if __name__ == "__main__":
    main()

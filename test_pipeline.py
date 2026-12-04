"""End-to-end pipeline test without the UI: replays a .wav file in real time, as if it
were playing in a call, through the segmenter and the engine.

Usage: python test_pipeline.py audio.wav [auto|en|es|fr] [whisper-size]
The .wav must be 16-bit PCM (any sample rate, mono or stereo).
"""
import queue
import sys
import time
import wave

import numpy as np

from audio import Segmenter, _resample
from engine import Engine


def main(path, language="auto", model="small"):
    with wave.open(path) as w:
        rate, ch = w.getframerate(), w.getnchannels()
        raw = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    audio = _resample(raw.reshape(-1, ch).mean(axis=1), rate)

    ready = queue.Queue()
    start = {}

    def on_status(msg):
        print("[status]", msg)
        if msg.startswith("Pronto"):
            ready.put(True)

    def on_result(kind, seg_id, lang, orig, pt, secs):
        if kind == "final" and orig:
            lag = time.perf_counter() - start["t"]
            print(f"\n[seg {seg_id}] processed in {secs:.2f}s (t={lag:.1f}s since start)\n"
                  f"  {lang.upper()}: {orig}\n  PT: {pt}")
        elif kind == "partial":
            print(f"  (partial {seg_id}) {pt}")

    eng = Engine(on_result, on_status, model=model, language=language)
    eng.start()
    ready.get()

    src = queue.Queue()
    seg = Segmenter(src, eng.submit)
    seg.start()
    start["t"] = time.perf_counter()
    step = 800  # 50 ms chunks, fed in real time like a live call
    for i in range(0, len(audio), step):
        src.put(audio[i:i + step])
        time.sleep(0.05)
    print(f"\n[end of audio at {time.perf_counter() - start['t']:.1f}s]")
    time.sleep(6)  # let the last segments finish


if __name__ == "__main__":
    main(sys.argv[1], *sys.argv[2:])

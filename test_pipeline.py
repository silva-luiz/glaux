"""End-to-end pipeline test without the UI: replays a .wav file in real time, as if it
were playing in a call, through the segmenter and the engine.

Usage: python test_pipeline.py audio.wav [auto|en|es] [--gain-db X] [--vocab "Jean, Murilo"]
--gain-db scales the audio first (e.g. -20 simulates a video played at low volume).
The .wav must be 16-bit PCM (any sample rate, mono or stereo).
Set GLAUX_VERBOSE=1 to also print the engine/segmenter log.

At the end it prints a summary: captions produced, latency after each sentence closed, and
the longest time the worker spent on a single segment (a stuck worker shows up there).
"""
import argparse
import logging
import os
import queue
import re
import sys
import time
import wave

import numpy as np

from audio import Segmenter, _resample
from engine import Engine


class _JobTimes(logging.Handler):
    """Collects 'done <kind> <id> in <secs>s' engine log lines to find the slowest job."""

    def __init__(self):
        super().__init__(logging.INFO)
        self.jobs: list[tuple[float, str]] = []

    def emit(self, record):
        m = re.match(r"done\s+(\w+) (\d+) in ([\d.]+)s", record.getMessage())
        if m:
            self.jobs.append((float(m.group(3)), f"{m.group(1)} {m.group(2)}"))


def main(path, language="auto", gain_db=0.0, vocab=()):
    jobs = _JobTimes()
    logging.getLogger("glaux").addHandler(jobs)
    logging.getLogger("glaux").setLevel(logging.INFO)
    if os.environ.get("GLAUX_VERBOSE"):
        h = logging.StreamHandler(sys.stdout)
        h.setFormatter(logging.Formatter("      log: %(message)s"))
        logging.getLogger("glaux").addHandler(h)

    with wave.open(path) as w:
        rate, ch = w.getframerate(), w.getnchannels()
        raw = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    audio = _resample(raw.reshape(-1, ch).mean(axis=1), rate) * np.float32(10 ** (gain_db / 20))

    ready = queue.Queue()
    start = {}
    closed, latencies, empty, merged = [], [], [], []

    def on_status(msg):
        print("[status]", msg)
        if msg.startswith("Pronto"):
            ready.put(True)

    def on_result(kind, seg_id, lang, orig, pt, secs, replaces=None):
        if kind == "final" and orig:
            latencies.append(secs)
            lag = time.perf_counter() - start["t"]
            if replaces is not None:
                merged.append(seg_id)
                print(f"\n[seg {seg_id} replaces seg {replaces}: whole sentence re-translated]", end="")
            print(f"\n[seg {seg_id}] caption ready {secs:.2f}s after the sentence closed (t={lag:.1f}s)\n"
                  f"  {lang.upper()}: {orig}\n  PT: {pt}")
        elif kind == "final":
            empty.append(seg_id)
        elif kind == "partial":
            print(f"  (partial {seg_id}) {pt}")

    eng = Engine(on_result, on_status, language=language, vocabulary=vocab)
    eng.start()
    ready.get()

    def submit(kind, seg_id, audio, cut=False):
        if kind == "final":
            closed.append(seg_id)
            print(f"  -> segment {seg_id} closed: {len(audio) / 16000:.1f}s of audio "
                  f"(t={time.perf_counter() - start['t']:.1f}s)")
        eng.submit(kind, seg_id, audio, cut)

    src = queue.Queue()
    seg = Segmenter(src, submit)
    seg.start()
    start["t"] = time.perf_counter()
    step = 800  # 50 ms chunks, fed in real time like a live call
    for i in range(0, len(audio), step):
        src.put(audio[i:i + step])
        time.sleep(0.05)
    print(f"\n[end of audio at {time.perf_counter() - start['t']:.1f}s]")
    time.sleep(6)  # let the last segments finish

    print("\n===== summary =====")
    print(f"sentences closed: {len(closed)}   captions shown: {len(latencies)}   "
          f"still queued: {len(eng._finals)}   empty finals: {len(empty)}   merged lines: {len(merged)}")
    if latencies:
        print(f"caption latency after sentence closed: median {np.median(latencies):.2f}s, "
              f"worst {max(latencies):.2f}s")
    if jobs.jobs:
        worst = sorted(jobs.jobs, reverse=True)[:3]
        print("slowest jobs: " + ", ".join(f"{name} {secs:.2f}s" for secs, name in worst))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("language", nargs="?", default="auto", choices=["auto", "en", "es"])
    ap.add_argument("--gain-db", type=float, default=0.0)
    ap.add_argument("--vocab", default="", help="the user's names and terms, comma-separated (vocabulary.py)")
    a = ap.parse_args()
    main(a.path, a.language, a.gain_db, [t.strip() for t in a.vocab.split(",") if t.strip()])

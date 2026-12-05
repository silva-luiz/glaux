"""Tests for the caption-quality changes: drop filter, quiet audio, Silero gate, caption replacement."""
import queue
import time
import wave
from pathlib import Path

import numpy as np
import pytest

from audio import SR, Segmenter, _resample, normalize
from engine import keep_segment


# --- drop filter -------------------------------------------------------------------------------
def test_confident_text_kept_even_if_no_speech_high():
    # "John, I glanced at your laptop..." was dropped with no_speech=0.65, logprob=-0.11
    assert keep_segment(0.65, -0.11, 1.0)


def test_whisper_silence_rule_drops():
    assert not keep_segment(0.61, -1.01, 1.0)


def test_low_confidence_with_speech_kept():
    # "Totally my sling." (no_speech=0.11, logprob=-1.27) now shows up
    assert keep_segment(0.11, -1.27, 0.7)


def test_very_low_confidence_dropped():
    assert not keep_segment(0.10, -1.51, 0.8)


def test_repetition_loop_dropped():
    assert not keep_segment(0.38, -0.52, 3.7)


# --- caption replacement in the window ----------------------------------------------------------
def test_replace_last_keeps_time():
    from app import apply_final
    h = [("10:00:00", "en", "so we", "então nós", 1)]
    assert apply_final(h, ("10:00:02", "en", "so we went", "então fomos", 2), 1) == \
        [("10:00:00", "en", "so we went", "então fomos", 2)]


def test_replace_after_clear_appends():
    from app import apply_final
    assert apply_final([], ("10:00:02", "en", "x", "y", 2), 1) == [("10:00:02", "en", "x", "y", 2)]


def test_replace_only_last_entry():
    from app import apply_final
    h = [("1", "en", "a", "a", 1), ("2", "en", "b", "b", 2)]
    assert len(apply_final(h, ("3", "en", "c", "c", 3), 1)) == 3


# --- quiet audio and the segmenter -------------------------------------------------------------
def _speechlike(db, secs=2.0):
    """220 Hz tone with a slow syllable-like wobble, ~0.05 RMS at 0 dB."""
    t = np.arange(int(SR * secs)) / SR
    env = 0.6 + 0.4 * np.sin(2 * np.pi * 3 * t)
    return (0.07 * 10 ** (db / 20) * np.sin(2 * np.pi * 220 * t) * env).astype(np.float32)


def _run(audio, **kw):
    src, got = queue.Queue(), []
    seg = Segmenter(src, lambda kind, i, a, cut=False: got.append((kind, cut, a)), **kw)
    silence = np.zeros(SR, np.float32)
    for block in (silence, audio, silence, silence):
        for i in range(0, len(block), 800):
            src.put(block[i:i + 800])
    seg.start()
    while not src.empty():
        time.sleep(0.05)
    time.sleep(0.5)
    seg.stop()
    seg.join()
    return [g for g in got if g[0] == "final"]


def test_normalize_reaches_target():
    out = normalize(_speechlike(-20))
    assert abs(np.sqrt(np.mean(out ** 2)) - 0.1) < 0.01


def test_normalize_caps_gain():
    a = np.full(16000, 1e-4, np.float32)
    assert np.max(np.abs(normalize(a))) <= 1e-4 * 30 + 1e-9


def test_normalize_silence_no_nan():
    out = normalize(np.zeros(16000, np.float32))
    assert not np.isnan(out).any() and not out.any()


def test_normalize_never_turns_down_loud_audio():
    a = np.full(16000, 0.5, np.float32)
    assert np.allclose(normalize(a), a)


def test_quiet_speech_detected_and_normalized():
    finals = _run(_speechlike(-20))
    assert len(finals) == 1
    assert abs(np.sqrt(np.mean(finals[0][2] ** 2)) - 0.1) < 0.03


def test_max_length_cut_flagged():
    finals = _run(_speechlike(0, secs=14), max_len=12.0)
    assert [f[1] for f in finals] == [True, False]


def test_noise_floor_does_not_climb_on_speech():
    # Speech frames spread over 0.01-0.15 RMS: the old average of "quiet" frames ratcheted up
    # towards the voice itself; the floor must stay at the quiet end.
    from audio import NoiseFloor
    rng = np.random.default_rng(0)
    nf = NoiseFloor()
    for x in np.exp(rng.uniform(np.log(0.01), np.log(0.15), 1000)):
        floor = nf.update(float(x))
    assert floor <= 0.02


def test_noise_floor_follows_steady_background():
    from audio import NoiseFloor
    nf = NoiseFloor()
    for _ in range(200):
        floor = nf.update(0.03)
    assert abs(floor - 0.03) < 1e-6


def test_noise_floor_drops_back_after_noise_stops():
    from audio import NoiseFloor
    nf = NoiseFloor()
    for _ in range(200):
        nf.update(0.05)
    for _ in range(100):  # 3 s of digital silence
        floor = nf.update(0.0)
    assert floor == 0.0


ES_WAV = Path(__file__).resolve().parent.parent / "recordings" / "es.wav"


def _load_wav(path):
    with wave.open(str(path)) as w:
        raw = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        return _resample(raw.reshape(-1, w.getnchannels()).mean(axis=1), w.getframerate())


@pytest.mark.skipif(not ES_WAV.exists(), reason="local recording (recordings/ is not in git)")
def test_continuous_speech_keeps_being_heard():
    # recordings/es.wav: from 15 s to 48 s the old segmenter produced no segment at all.
    finals = _run(_load_wav(ES_WAV), max_len=12.0)
    assert sum(len(f[2]) for f in finals) / SR >= 45


# --- Silero gate against music and noise -------------------------------------------------------
MUSIC_WAV = ES_WAV.parent / "musica.wav"
EN_WAV = ES_WAV.parent / "en.wav"


def test_white_noise_is_not_speech():
    from engine import has_speech
    rng = np.random.default_rng(0)
    assert not has_speech((rng.standard_normal(SR * 3) * 0.1).astype(np.float32))


def test_pure_tone_is_not_speech():
    from engine import has_speech
    t = np.arange(SR * 3) / SR
    assert not has_speech((0.1 * np.sin(2 * np.pi * 440 * t)).astype(np.float32))


@pytest.mark.skipif(not EN_WAV.exists(), reason="local recording (recordings/ is not in git)")
def test_recorded_speech_is_speech():
    from engine import has_speech
    assert has_speech(_load_wav(EN_WAV)[SR * 15: SR * 25])  # the first ~7 s are an intro jingle


@pytest.mark.skipif(not MUSIC_WAV.exists(), reason="local recording (recordings/ is not in git)")
def test_recorded_music_segments_are_not_speech():
    from engine import has_speech
    finals = _run(_load_wav(MUSIC_WAV), max_len=12.0)
    assert finals and not any(has_speech(f[2]) for f in finals)

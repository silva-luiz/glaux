"""Tests for the caption-quality changes: drop filter, quiet audio, Silero gate, caption replacement."""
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

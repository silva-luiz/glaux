from merge import Merger


def m(*pieces):
    """pieces: (text, start, end, cut[, lang]) -> list of offer() results."""
    mg, out = Merger(), []
    for i, p in enumerate(pieces, 1):
        text, s, e, cut, *lang = p
        out.append(mg.offer(i, (lang or ["en"])[0], text, s, e, cut))
    return out


def test_no_final_punctuation_merges():
    assert m(("your cozy little place to", 0, 2, False), ("learn English.", 2.5, 4, False))[1] == \
        ("your cozy little place to learn English.", 1)


def test_lowercase_start_merges_even_after_period():
    assert m(("para entender el 95% del español.", 0, 2, False), ("hablado.", 2.4, 3, False))[1][1] == 1


def test_spanish_punctuation_before_lowercase():
    assert m(("¿Cuál es el mejor método?", 0, 2, False), ("¿para qué sirve?", 2.4, 3, False))[1][1] == 1


def test_complete_sentence_not_merged():
    assert m(("Welcome back.", 0, 2, False), ("Your cozy place.", 2.4, 3, False))[1] == ("Your cozy place.", None)


def test_long_gap_not_merged():
    assert m(("your cozy little", 0, 2, False), ("place to learn.", 4.0, 5, False))[1][1] is None


def test_language_change_not_merged():
    assert m(("so we", 0, 2, False, "en"), ("hablamos.", 2.2, 3, False, "es"))[1][1] is None


def test_max_three_pieces():
    r = m(("a b", 0, 1, False), ("c d", 1.2, 2, False), ("e f", 2.2, 3, False), ("g h", 3.2, 4, False))
    assert [x[1] for x in r] == [None, 1, 2, None]


def test_word_cap():
    long = " ".join(["word"] * 35)
    assert m((long, 0, 2, False), ("and more words here now ok", 2.2, 3, False))[1][1] is None  # 41 words


def test_max_length_cut_merges_with_bigger_cap():
    long = " ".join(["word"] * 35)
    assert m((long + ".", 0, 12, True), ("browser tabs do you have open?", 12.0, 14, False))[1][1] == 1


def test_reset_breaks_line():
    mg = Merger()
    mg.offer(1, "en", "so we", 0, 1, False)
    mg.reset()
    assert mg.offer(2, "en", "went home.", 1.2, 2, False) == ("went home.", None)


# --- engine integration ------------------------------------------------------------------------
def _engine(results=None):
    import engine
    return engine.Engine(on_result=lambda *a: (results if results is not None else []).append(a),
                         on_status=lambda m: None)


def test_language_change_breaks_the_line():
    eng = _engine()
    eng._merger.offer(1, "en", "so we", 0, 1, False)
    eng.set_language("es")
    assert eng._merger.offer(2, "en", "went home.", 1.2, 2, False) == ("went home.", None)


def test_final_without_speech_breaks_the_line_and_reports_replaces_none():
    import numpy as np
    results = []
    eng = _engine(results)
    eng._merger.offer(1, "en", "so we", 0, 1, False)
    eng._process("final", 2, np.zeros(16000, np.float32), "auto", 1.5, False)
    assert results[-1][0] == "final" and results[-1][3] == "" and results[-1][6] is None
    assert eng._merger.offer(3, "en", "went home.", 1.7, 2, False) == ("went home.", None)

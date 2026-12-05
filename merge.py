"""Joins a sentence that a short pause cut in two, so it is translated whole.

The segmenter closes a sentence after a 0.5 s pause, which keeps captions fast but sometimes
splits one sentence ("your cozy little place to" + "learn English."). A translation of a
fragment reads badly, so when the next piece looks like the continuation of the last caption,
the engine translates the joined text again and the window replaces that caption.
"""
import re

MAX_GAP = 1.5        # seconds between the previous piece closing and the next one starting
MAX_PIECES = 3       # never join more than this many pieces into one caption
MAX_WORDS = 40       # ...nor make a caption longer than this
MAX_WORDS_CUT = 70   # larger cap when a piece was cut at the segmenter's maximum length (12 s)

_ENDS_SENTENCE = re.compile(r"[.!?…]\W*$")
_FIRST_LETTER = re.compile(r"[^\W\d_]")


def _starts_lowercase(text: str) -> bool:
    """Looks at the first letter, so Spanish "¿para…" or "¡vale!" count as lowercase starts."""
    m = _FIRST_LETTER.search(text)
    return bool(m) and m.group().islower()


class Merger:
    """Remembers the caption line currently on screen and decides whether a new final joins it."""

    def __init__(self):
        self.reset()

    def reset(self):
        """Breaks the line: the next piece starts a new caption (after an empty final, a language change...)."""
        self._line = None  # dict(seg_id, lang, text, end, pieces, cut, last_cut)

    def offer(self, seg_id: int, lang: str, text: str, start: float, end: float, cut: bool) -> tuple[str, int | None]:
        """Returns (caption text, seg_id of the caption it replaces, or None for a new caption).

        `start` is when this piece's speech began and `end` when the piece closed (perf_counter)."""
        prev = self._line
        if prev and self._joins(prev, lang, text, start, cut):
            replaces = prev["seg_id"]
            self._line = dict(seg_id=seg_id, lang=lang, text=f"{prev['text']} {text}", end=end,
                              pieces=prev["pieces"] + 1, cut=prev["cut"] or cut, last_cut=cut)
            return self._line["text"], replaces
        self._line = dict(seg_id=seg_id, lang=lang, text=text, end=end, pieces=1, cut=cut, last_cut=cut)
        return text, None

    @staticmethod
    def _joins(prev, lang, text, start, cut) -> bool:
        if lang != prev["lang"] or prev["pieces"] >= MAX_PIECES or start - prev["end"] > MAX_GAP:
            return False
        looks_cut = prev["last_cut"] or not _ENDS_SENTENCE.search(prev["text"]) or _starts_lowercase(text)
        if not looks_cut:
            return False
        cap = MAX_WORDS_CUT if prev["cut"] or cut else MAX_WORDS
        return len(prev["text"].split()) + len(text.split()) <= cap

"""Background worker: transcribes English/Spanish audio segments (faster-whisper) and translates
them to Brazilian Portuguese.

Whisper "base" is used for both the live preview and finished sentences: in user testing it gave
good captions about 0.5 s after each pause, while "small" was too slow to keep up on a regular CPU.

User-facing strings (status messages, language names) are in Portuguese on purpose: that is the UI language."""
import os

# Hugging Face's newer "Xet" downloader can stall at 0 bytes on first-run model downloads;
# the classic HTTP download is reliable. Must be set before huggingface_hub is imported.
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

import logging  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from collections import deque  # noqa: E402

import numpy as np  # noqa: E402
from faster_whisper import WhisperModel  # noqa: E402
from faster_whisper.audio import pad_or_trim  # noqa: E402
from faster_whisper.vad import VadOptions, get_speech_timestamps  # noqa: E402

from merge import Merger  # noqa: E402
from paths import whisper_source  # noqa: E402
from translator import Translator  # noqa: E402
from vocabulary import hotwords  # noqa: E402

log = logging.getLogger("glaux.engine")

LANG_NAMES = {"auto": "Automático", "en": "Inglês", "es": "Espanhol"}
SPOKEN = ("en", "es")  # languages Glaux listens to (French was dropped: quality was not good enough)
WHISPER_SIZE = "base"
MAX_TOKENS = 300  # per segment (segments are at most 12 s long); Whisper's own maximum is 448
WHISPER_CONTEXT = 448  # prompt (hint words + ~4 special tokens) + new tokens must fit in it


def token_budget(audio_secs: float, prompt_tokens: int) -> int:
    """New tokens allowed for a segment: proportional to the audio (cuts repetition loops short),
    and never so many that the hint-word prompt and the output overflow Whisper's context."""
    return max(1, min(MAX_TOKENS, int(audio_secs * 18) + 20, WHISPER_CONTEXT - prompt_tokens - 8))

# Phrases Whisper tends to "hallucinate" on non-speech audio; dropped when they make up the whole segment.
_HALLUCINATIONS = {
    "thank you.", "thanks for watching!", "thank you for watching.", "thanks for watching.",
    "you", "bye.", "so", "okay.", ".", "...", "subtitles by the amara.org community",
    "gracias.", "¡gracias!", "gracias por ver el video.", "subtítulos realizados por la comunidad de amara.org",
}


# Silero voice detector (ships with faster-whisper). The energy detector in audio.py decides where a
# sentence starts and ends; this one decides whether a segment contains speech at all, so music or
# noise that the (now very sensitive, gain-normalized) energy detector lets through never reaches Whisper.
# threshold=0.8: on the test recordings 0.5-0.7 let short amplified music bits through, and 0.8 lost no speech.
_SILERO = VadOptions(threshold=0.8, min_speech_duration_ms=250, min_silence_duration_ms=100, speech_pad_ms=0)


def has_speech(audio: np.ndarray) -> bool:
    return bool(get_speech_timestamps(audio, _SILERO))


def keep_segment(no_speech: float, logprob: float, compression: float) -> bool:
    """Whether a transcribed piece is kept. Dropped only for a repetition loop, for what Whisper
    itself treats as silence (likely no speech AND low confidence), or for very low confidence.
    (Requiring every signal to look good threw away well-recognised sentences.)"""
    if compression > 2.4:
        return False
    if no_speech > 0.6 and logprob < -1.0:
        return False
    return logprob >= -1.5


def default_threads() -> int:
    """One thread per physical core (logical CPUs / 2) works best for CTranslate2."""
    return max(2, (os.cpu_count() or 4) // 2)


class Engine(threading.Thread):
    """Receives segments via submit() and calls on_result(kind, seg_id, lang, original, pt, secs, replaces).

    `replaces` is the seg_id of the last caption when this final continues a sentence that a short
    pause had cut (original and pt are then the whole joined sentence), otherwise None.

    Final segments always win over partials; only the most recent partial is kept. For finals,
    `secs` is the time from the moment the sentence closed until its caption was ready
    (queue wait + transcription + translation)."""

    def __init__(self, on_result, on_status, language="auto", threads=None, model=None, vocabulary=None):
        super().__init__(daemon=True)
        self.on_result, self.on_status = on_result, on_status
        self.threads = threads or default_threads()
        self.language = language
        self._model_override = model.removesuffix(".en") if model else None  # --model on the command line
        self._whisper: dict[str, WhisperModel] = {}
        self._cv = threading.Condition()
        self._finals: deque = deque()
        self._partial = None          # only the most recent partial is kept
        self._last_final_id = 0
        self._current = "en" if language == "auto" else language  # language currently in use in auto mode
        self._halt = False
        self._merger = Merger()  # joins sentences cut by short pauses (used by the worker thread only)
        self._hint_cache: dict = {}
        self.set_vocabulary(vocabulary or ())

    # --- API used by the other threads ---
    def submit(self, kind, seg_id, audio: np.ndarray, cut: bool = False):
        """`cut` = the segmenter split this final at its maximum length, in the middle of speech."""
        with self._cv:
            if kind == "final":
                self._finals.append((seg_id, audio, time.perf_counter(), cut))
                if self._partial and self._partial[0] <= seg_id:
                    self._partial = None
            else:
                self._partial = (seg_id, audio, time.perf_counter())
            self._cv.notify()

    def set_language(self, lang: str):
        with self._cv:
            self.language = lang
            if lang != "auto":
                self._current = lang
            self._merger.reset()
            self._cv.notify()

    def set_vocabulary(self, terms):
        """The user's names and terms: hints for speech recognition, kept as they are in translation.
        One tuple assignment, so the worker thread always sees a consistent pair."""
        terms = tuple(terms)
        self._vocab = (terms, hotwords(terms))

    def stop(self):
        with self._cv:
            self._halt = True
            self._cv.notify()

    # --- models ---
    def _size(self) -> str:
        return self._model_override or WHISPER_SIZE

    def _get_whisper(self, size: str, english_only: bool) -> WhisperModel:
        # English uses the English-only ".en" model (more accurate); other languages and auto mode use the multilingual one
        name = f"{size}.en" if english_only and size in ("tiny", "base", "small", "medium") else size
        if name not in self._whisper:
            self.on_status(f"Carregando modelo de fala ({name})… na 1ª vez ele é baixado (~150-500 MB)")
            self._whisper[name] = WhisperModel(whisper_source(name), device="cpu", compute_type="int8", cpu_threads=self.threads)
        return self._whisper[name]

    def run(self):
        try:
            self.translator = Translator()
            missing = [LANG_NAMES[l] for l in SPOKEN if l not in Translator.available()]
            # Preload the speech model so the first sentence does not stall.
            self._get_whisper(self._size(), english_only=self.language == "en")
            self.on_status("Carregando modelo de tradução…")
            self.translator._model(self._current if self._current in Translator.available() else "en")
        except Exception:
            log.exception("could not load the models")
            self.on_status("Erro ao carregar os modelos. Detalhes no arquivo glaux.log")
            return
        self.on_status(f"Pronto. Ouvindo… (idioma: {LANG_NAMES[self.language]})")
        if missing:
            self.on_status(f"Pronto. Sem modelo de tradução para: {', '.join(missing)} (veja o README)")

        while True:
            with self._cv:
                while not self._halt and not self._finals and not self._partial:
                    self._cv.wait()
                if self._halt:
                    return
                if self._finals:  # finals take priority over partials
                    kind, (seg_id, audio, submitted, cut) = "final", self._finals.popleft()
                else:
                    kind, (seg_id, audio, submitted), cut = "partial", self._partial, False
                    self._partial = None
                    if seg_id <= self._last_final_id:
                        continue
                language = self.language
            t0 = time.perf_counter()
            log.info("start %s %d (%.1fs audio, waited %.2fs, %d finals queued)",
                     kind, seg_id, len(audio) / 16000, t0 - submitted, len(self._finals))
            try:
                self._process(kind, seg_id, audio, language, submitted, cut)
            except Exception as e:  # one bad segment must not take the app down
                log.exception("error processing %s %d", kind, seg_id)
                self.on_status(f"Erro ao processar áudio: {e}")
            log.info("done  %s %d in %.2fs", kind, seg_id, time.perf_counter() - t0)

    def _transcribe(self, whisper: WhisperModel, audio, lang, kind, encoder_output=None) -> str:
        """Transcribes and returns the text. If `encoder_output` is given (from _detect), it is
        reused for the first 30 s window instead of running Whisper's encoder a second time."""
        if encoder_output is not None:
            # One-shot override: the next encode() call returns the cached output, then the
            # instance attribute removes itself and the real method is used again.
            def encode_once(features, _cached=encoder_output):
                del whisper.encode
                return _cached
            whisper.encode = encode_once
        hints = self._vocab[1]
        try:
            segments, _ = whisper.transcribe(
                audio, language=lang, beam_size=1 if kind == "partial" else 3,
                # Guards against Whisper's repetition loops ("yeah yeah yeah ..."), which made the
                # worker spend many seconds per segment and captions stop appearing:
                #  - no previous-sentence prompt: a known trigger of those loops;
                #  - a single decoding pass: the default temperature fallback re-decodes a looping
                #    segment up to 6 times, with 5 sampled hypotheses each;
                #  - a token budget proportional to the audio, so a loop is cut off early. Measured on
                #    a fast talker: ~9 tokens/s truncated real sentences, ~13/s was enough; 18/s + 20
                #    leaves margin and still caps a loop far below the default 448 tokens.
                temperature=0.0, max_new_tokens=token_budget(len(audio) / 16000, self._hint_tokens(whisper, hints)),
                condition_on_previous_text=False, without_timestamps=True, vad_filter=False,
                # The user's names and terms (vocabulary.py): without them "Murilo" became
                # "Timurilo" and "Luis Paiva" became "Luis Piver" in a real meeting.
                hotwords=hints,
            )
            # Segments are produced lazily, so consume them while the override is in place.
            parts = []
            for s in segments:
                if keep_segment(s.no_speech_prob, s.avg_logprob, s.compression_ratio):
                    parts.append(s.text.strip())
                else:  # likely not speech, or a repetition loop
                    log.info("  dropped (no_speech=%.2f, logprob=%.2f, repetition=%.1f): %r",
                             s.no_speech_prob, s.avg_logprob, s.compression_ratio, s.text.strip()[:80])
        finally:
            whisper.__dict__.pop("encode", None)
        return " ".join(p for p in parts if p).strip()

    def _hint_tokens(self, whisper: WhisperModel, hints: str | None) -> int:
        """Length in tokens of the hint-word prompt (faster-whisper cuts it at half the context)."""
        if not hints:
            return 0
        key = (id(whisper), hints)
        if key not in self._hint_cache:
            n = len(whisper.hf_tokenizer.encode(" " + hints.strip(), add_special_tokens=False).ids)
            self._hint_cache = {key: min(n, WHISPER_CONTEXT // 2 - 1)}  # only the current list matters
        return self._hint_cache[key]

    def _detect(self, whisper: WhisperModel, audio):
        """Detects English or Spanish and returns (language, encoder_output) so transcription can reuse
        the encoder pass. That pass is the expensive part: Whisper always encodes a full 30 s
        window, even for a 2 s sentence, so running it twice nearly doubled the latency.

        Short utterances fool the detector, so the current language only changes on a
        confident detection of a reasonably long segment."""
        try:
            fe = whisper.feature_extractor
            features = fe(audio)
            # Exactly the window transcribe() encodes first: content frames, padded to 30 s.
            window = pad_or_trim(features[:, : min(features.shape[-1] - 1, fe.nb_max_frames)])
            encoder_output = whisper.encode(window)
            probs = [(tok[2:-2], p) for tok, p in whisper.model.detect_language(encoder_output)[0]]
        except Exception:
            # faster-whisper internals changed: fall back to the public API (two encoder passes).
            _, _, probs = whisper.detect_language(audio)
            encoder_output = None
        scores = {lang: p for lang, p in probs if lang in SPOKEN}
        best = max(scores, key=scores.get)
        if best != self._current and scores[best] > 0.6 and len(audio) > 16000 * 1.2:
            self._current = best
        return self._current, encoder_output

    def _process(self, kind, seg_id, audio, language, submitted, cut=False):
        t0 = time.perf_counter()
        if not has_speech(audio):
            log.info("  %s %d: no speech (silero, %.0f ms)", kind, seg_id, (time.perf_counter() - t0) * 1000)
            if kind == "final":
                self._last_final_id = seg_id
                self._merger.reset()
                self.on_result("final", seg_id, self._current, "", "", 0.0, None)  # clears the partial line in the UI
            return
        whisper = self._get_whisper(self._size(), english_only=language == "en")
        encoder_output = None
        if language == "auto" and kind == "final":
            lang, encoder_output = self._detect(whisper, audio)
        else:
            # partials keep the language of the last final sentence (no detection cost)
            lang = self._current if language == "auto" else language
        text = self._transcribe(whisper, audio, lang, kind, encoder_output)
        log.info("  %s %d [%s] %r", kind, seg_id, lang, text[:120])
        if kind == "final":
            self._last_final_id = seg_id
        if not text or text.lower() in _HALLUCINATIONS:
            if kind == "final":
                self._merger.reset()
                self.on_result("final", seg_id, lang, "", "", 0.0, None)  # clears the partial line in the UI
            return
        replaces = None
        if kind == "final":
            # start = when this piece's speech began (it closed `submitted`, after len(audio) of audio)
            text, replaces = self._merger.offer(seg_id, lang, text, submitted - len(audio) / 16000, submitted, cut)
            if replaces is not None:
                log.info("  final %d joins %d: %r", seg_id, replaces, text[:120])
        if lang in Translator.available():
            pt = self.translator.translate(text, lang, self._vocab[0])
        else:
            pt = f"[sem modelo de tradução para {LANG_NAMES[lang]}] {text}"
        self.on_result(kind, seg_id, lang, text, pt, time.perf_counter() - submitted, replaces)

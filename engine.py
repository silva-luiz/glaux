"""Background worker: transcribes audio segments (faster-whisper) and translates them to Brazilian Portuguese.

User-facing strings (status messages, language names) are in Portuguese on purpose: that is the UI language."""
import threading
import time
from collections import deque

import numpy as np
from faster_whisper import WhisperModel

from translator import Translator

LANG_NAMES = {"auto": "Automático", "en": "Inglês", "es": "Espanhol", "fr": "Francês"}

# Phrases Whisper tends to "hallucinate" on non-speech audio; dropped when they make up the whole segment.
_HALLUCINATIONS = {
    "thank you.", "thanks for watching!", "thank you for watching.", "thanks for watching.",
    "you", "bye.", "so", "okay.", ".", "...", "subtitles by the amara.org community",
    "gracias.", "¡gracias!", "gracias por ver el video.", "subtítulos realizados por la comunidad de amara.org",
    "merci.", "merci d'avoir regardé cette vidéo.", "sous-titres réalisés par la communauté d'amara.org",
}


class Engine(threading.Thread):
    """Receives segments via submit() and calls on_result(kind, seg_id, lang, original, pt, secs).
    Final segments always win over partials; only the most recent partial is kept."""

    def __init__(self, on_result, on_status, model="small", language="auto", threads=6):
        super().__init__(daemon=True)
        self.on_result, self.on_status = on_result, on_status
        self.model_size, self.threads = model.removesuffix(".en"), threads
        self.language = language
        self._whisper: dict[str, WhisperModel] = {}
        self._cv = threading.Condition()
        self._finals: deque = deque()
        self._partial = None          # only the most recent partial is kept
        self._last_final_id = 0
        self._context = ""
        self._current = "en" if language == "auto" else language  # language currently in use in auto mode
        self._halt = False

    # --- API used by the other threads ---
    def submit(self, kind, seg_id, audio: np.ndarray):
        with self._cv:
            if kind == "final":
                self._finals.append((seg_id, audio))
                if self._partial and self._partial[0] <= seg_id:
                    self._partial = None
            else:
                self._partial = (seg_id, audio)
            self._cv.notify()

    def set_language(self, lang: str):
        with self._cv:
            self.language = lang
            if lang != "auto":
                self._current = lang
            self._context = ""
            self._cv.notify()

    def stop(self):
        with self._cv:
            self._halt = True
            self._cv.notify()

    # --- models ---
    def _get_whisper(self, english_only: bool) -> WhisperModel:
        name = f"{self.model_size}.en" if english_only and self.model_size in ("tiny", "base", "small", "medium") else self.model_size
        if name not in self._whisper:
            self.on_status(f"Carregando modelo de fala ({name})… na 1ª vez ele é baixado (~250-500 MB)")
            self._whisper[name] = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=self.threads)
        return self._whisper[name]

    def _ready_status(self):
        self.on_status(f"Pronto. Ouvindo… (idioma: {LANG_NAMES[self.language]})")

    def run(self):
        self.translator = Translator()
        missing = [LANG_NAMES[l] for l in ("en", "es", "fr") if l not in Translator.available()]
        # English uses the English-only ".en" Whisper model (more accurate); other languages and auto mode use the multilingual one
        self._get_whisper(english_only=self.language == "en")
        self.on_status("Carregando modelo de tradução…")
        self.translator._model(self._current if self._current in Translator.available() else "en")
        self._ready_status()
        if missing:
            self.on_status(f"Pronto. Sem modelo de tradução para: {', '.join(missing)} (veja o README)")

        while True:
            with self._cv:
                while not self._halt and not self._finals and not self._partial:
                    self._cv.wait()
                if self._halt:
                    return
                if self._finals:  # finals take priority over partials
                    kind, (seg_id, audio) = "final", self._finals.popleft()
                else:
                    kind, (seg_id, audio) = "partial", self._partial
                    self._partial = None
                    if seg_id <= self._last_final_id:
                        continue
                language = self.language
            try:
                self._process(kind, seg_id, audio, language)
            except Exception as e:  # one bad segment must not take the app down
                self.on_status(f"Erro ao processar áudio: {e}")

    def _transcribe(self, whisper: WhisperModel, audio, lang, kind):
        """Returns (segments generator, info). With lang=None Whisper detects the language in
        the same pass (the encoder output is reused), so auto mode costs no extra encoding."""
        return whisper.transcribe(
            audio, language=lang, beam_size=1 if kind == "partial" else 3,
            initial_prompt=self._context or None, condition_on_previous_text=False,
            without_timestamps=True, vad_filter=False,
        )

    def _accept_detection(self, info, audio) -> bool:
        """Short utterances fool the detector, so only switch the current language on a
        confident EN/ES/FR detection of a reasonably long segment."""
        lang = info.language
        if lang == self._current:
            return True
        if lang in ("en", "es", "fr") and info.language_probability > 0.6 and len(audio) > 16000 * 1.2:
            self._current = lang
            self._context = ""
            return True
        return False

    def _process(self, kind, seg_id, audio, language):
        t0 = time.perf_counter()
        whisper = self._get_whisper(english_only=language == "en")
        if language == "auto" and kind == "final":
            # Decoding is lazy: the generator has not decoded anything yet when we look at info.
            segments, info = self._transcribe(whisper, audio, None, kind)
            if not self._accept_detection(info, audio):
                segments, _ = self._transcribe(whisper, audio, self._current, kind)  # rare: low confidence
            lang = self._current
        else:
            lang = self._current if language == "auto" else language
            segments, _ = self._transcribe(whisper, audio, lang, kind)
        parts = [s.text.strip() for s in segments if s.no_speech_prob < 0.6 and s.avg_logprob > -1.0]
        text = " ".join(p for p in parts if p).strip()
        if kind == "final":
            self._last_final_id = seg_id
        if not text or text.lower() in _HALLUCINATIONS:
            if kind == "final":
                self.on_result("final", seg_id, lang, "", "", 0.0)  # clears the partial line in the UI
            return
        if lang in Translator.available():
            pt = self.translator.translate(text, lang)
        else:
            pt = f"[sem modelo de tradução para {LANG_NAMES[lang]}] {text}"
        if kind == "final":
            self._context = text[-200:]
        self.on_result(kind, seg_id, lang, text, pt, time.perf_counter() - t0)

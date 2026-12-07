"""Offline English/Spanish -> Brazilian Portuguese translation (CTranslate2 + SentencePiece).

Models (both OPUS-MT from the University of Helsinki, converted to CTranslate2 int8 and
driven with the >>pob<< target token = Brazilian Portuguese):
  en -> models/opus-mt-en-ptbr   (Helsinki-NLP/opus-mt-tc-big-en-pt)
  es -> models/opus-mt-itc-ptbr  (Helsinki-NLP/opus-mt-tc-big-itc-itc, a Romance-languages model)
If the English model is missing, falls back to Argos (which leans towards European Portuguese).
"""
import re
import threading
from pathlib import Path

import ctranslate2
import sentencepiece as spm

import vocabulary
from paths import MODELS

OPUS_DIRS = {"en": MODELS / "opus-mt-en-ptbr", "es": MODELS / "opus-mt-itc-ptbr"}
ARGOS_DIR = MODELS / "translate-en_pt-1_9"

# Split into sentences so the model translates one at a time (better quality).
_SENT_SPLIT = re.compile(r"(?<=[.!?¿¡])\s+")


class _Model:
    def __init__(self, path: Path, spm_file: str, opus: bool, threads: int):
        self.opus = opus
        # OPUS-MT keeps source.spm next to model.bin; Argos keeps sentencepiece.model one level up.
        # Loaded from bytes: on Windows sentencepiece cannot open paths with accents (C:\Users\João).
        spm_path = path / spm_file if opus else path.parent / spm_file
        self.sp = spm.SentencePieceProcessor(model_proto=spm_path.read_bytes())
        self.ct2 = ctranslate2.Translator(str(path), device="cpu", compute_type="int8",
                                          inter_threads=1, intra_threads=threads)

    def translate(self, sentences: list[str]) -> list[str]:
        if self.opus:
            # multi-target OPUS-MT models need a target-language token; "pob" = Brazilian Portuguese
            batch = [[">>pob<<"] + self.sp.encode(s, out_type=str) + ["</s>"] for s in sentences]
        else:
            batch = [self.sp.encode(s, out_type=str) for s in sentences]
        results = self.ct2.translate_batch(batch, beam_size=2, max_decoding_length=256)
        return ["".join(r.hypotheses[0]).replace("▁", " ").strip() for r in results]


class Translator:
    """Loads each model lazily, the first time its language shows up."""

    def __init__(self, threads: int = 2):
        self.threads = threads
        self._cache: dict[Path, _Model] = {}
        self._lock = threading.Lock()

    @staticmethod
    def available() -> list[str]:
        """Source languages that have a translation model on disk."""
        langs = [l for l, p in OPUS_DIRS.items() if (p / "model.bin").exists()]
        if "en" not in langs and (ARGOS_DIR / "model").exists():
            langs.insert(0, "en")
        return langs

    def _model(self, lang: str) -> _Model:
        path = OPUS_DIRS.get(lang)
        if path is None:
            raise ValueError(f"Unsupported language: {lang}")
        with self._lock:
            if path not in self._cache:
                if (path / "model.bin").exists():
                    self._cache[path] = _Model(path, "source.spm", True, self.threads)
                elif lang == "en" and (ARGOS_DIR / "model").exists():
                    self._cache[path] = _Model(ARGOS_DIR / "model", "sentencepiece.model", False, self.threads)
                else:
                    raise FileNotFoundError(f"Translation model for '{lang}' not found in {path}.")
            return self._cache[path]

    def translate(self, text: str, lang: str = "en", user_terms=()) -> str:
        """`user_terms`: names and terms to keep as they are (see vocabulary.py), on top of the IT ones."""
        text = text.strip()
        if not text:
            return ""
        protected = vocabulary.protect(text, user_terms, english=lang == "en")
        sentences = [s for s in _SENT_SPLIT.split(protected.text) if s.strip()]
        out = " ".join(self._model(lang).translate(sentences))
        # The European -> Brazilian Portuguese fixes below stay on as a safety net.
        return vocabulary.restore(_to_ptbr(out), protected)


# The models saw a lot of European Portuguese in training; swap the most common terms for Brazilian ones.
_PTBR = {
    "ecrã": "tela", "ecrãs": "telas", "partilhar": "compartilhar", "partilha": "compartilha",
    "partilhado": "compartilhado", "partilhada": "compartilhada", "equipa": "equipe", "equipas": "equipes",
    "utilizador": "usuário", "utilizadores": "usuários", "utilizar": "usar", "ficheiro": "arquivo",
    "ficheiros": "arquivos", "telemóvel": "celular", "rato": "mouse", "registo": "registro",
    "facto": "fato", "contacto": "contato", "contactar": "contatar", "objectivo": "objetivo",
    "actual": "atual", "actualizar": "atualizar", "secção": "seção", "Podes": "Você pode",
    "podes": "você pode", "teu": "seu", "tua": "sua", "teus": "seus", "tuas": "suas",
    "projecto": "projeto", "projectos": "projetos", "direcção": "direção", "acção": "ação",
    "acções": "ações", "óptimo": "ótimo", "óptima": "ótima", "selecção": "seleção", "efectivamente": "efetivamente",
    "comboio": "trem", "autocarro": "ônibus", "pequeno-almoço": "café da manhã",
}
_PTBR_RE = re.compile(r"\b(" + "|".join(map(re.escape, _PTBR)) + r")\b")

# Multi-word fixes (applied before the single-word ones above).
_PTBR_PHRASES = {
    "o teu ecrã": "a sua tela", "o seu ecrã": "a sua tela", "o ecrã": "a tela", "do ecrã": "da tela",
    "no ecrã": "na tela", "por te juntares": "por participar", "por se juntarem": "por participarem",
    "por se juntar": "por participar", "participar à": "participar da",
    "participarem à": "participarem da", "participar na": "participar da", "participar no": "participar do",
    "à espera do": "esperando o", "à espera da": "esperando a", "à espera dos": "esperando os",
    "à espera das": "esperando as", "à espera de": "esperando", "temos de": "temos que", "tenho de": "tenho que",
}

# "estamos a trabalhar" (European) -> "estamos trabalhando" (Brazilian)
_GERUND_RE = re.compile(
    r"\b(estou|está|estás|estamos|estão|estava|estavas|estávamos|estavam|esteve|estar|estive|continua|continuamos|continuam|fica|ficam)"
    r"\s+a\s+(\w+?)(ar|er|ir|or)\b", re.IGNORECASE)
_GERUND_END = {"ar": "ando", "er": "endo", "ir": "indo", "or": "ondo"}
_UNK_A_RE = re.compile(r"<unk>(?=s?\s)")


def _to_ptbr(text: str) -> str:
    # The English model has no capital "À": "Sometimes" came out as "<unk>s vezes", "At night" as
    # "<unk> noite". Any other unknown character is dropped rather than shown as "<unk>".
    text = _UNK_A_RE.sub("À", text).replace("<unk>", "")
    text = _GERUND_RE.sub(lambda m: f"{m.group(1)} {m.group(2)}{_GERUND_END[m.group(3).lower()]}", text)
    for pt, br in _PTBR_PHRASES.items():
        text = text.replace(pt, br)
    return _PTBR_RE.sub(lambda m: _PTBR[m.group(1)], text)

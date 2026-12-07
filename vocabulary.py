"""IT vocabulary and the user's own names/terms, used in two places:

1. Speech recognition: `hotwords()` builds the hint list Whisper is primed with from the user's
   list, so names such as "Murilo" or "Paiva" stop turning into similar English words.
2. Translation: `protect()` swaps those terms for placeholders (XQ1, XQ2...) before the text goes
   to the translation model and `restore()` puts them back. The model copies placeholders as they
   are, so "pipeline" no longer becomes "oleoduto", "ticket" no longer becomes "bilhete" and a
   name is never translated. Fixing the output afterwards could not work: on IT sentences the
   model often drops the term ("abra um pedido" for "open a pull request") or invents something
   else ("Deixe-nos trabalhar" for "Let us deploy"), leaving nothing to fix.

IT verbs are rewritten with "do": "we need to merge this branch" -> "we need to do the XQ1 of this
XQ2" -> "precisamos fazer o merge deste branch", which is how Brazilian IT teams say it; the model
conjugates "do" (did -> fiz/fizemos...). Plural nouns get a plural placeholder ("XQ1s"), so the
model makes the article agree ("os pen tests").

The user's list lives in vocabulario.txt in the data folder, one name or term per line."""
import re
from pathlib import Path


def _edge(w: str) -> str:
    # \b only where it can hold: there is none between "can" and "n't"
    return (r"\b" if w[0].isalnum() and w != "n't" else "") + re.escape(w)


def _after(words: str, pattern: str) -> str:
    """`pattern` only right after one of `words` (Python lookbehinds are fixed-width: one per word)."""
    return "(?:" + "|".join(rf"(?<={_edge(w)} ){pattern}" for w in words.split()) + ")"


def _not_after(words: str, pattern: str) -> str:
    return "".join(rf"(?<!{_edge(w)} )" for w in words.split()) + pattern


_DETERMINERS = "the a an this that our my your their next last first new every each two three"

# IT nouns kept in English in the translation (whole words only). Words that also have an everyday
# meaning ("build a house", "a daily basis", "log in") count only right after a determiner.
_NOUNS = [
    r"pull requests?", r"merge requests?", r"code reviews?", r"pen ?tests?", r"feature flags?",
    r"release freeze", r"breaking changes?", r"(?:main|master|develop) branch(?:es)?",
    r"hotfix(?:es)?", r"pipelines?", r"branch(?:es)?", r"backlogs?", r"sprints?", r"endpoints?",
    r"commits?", r"deploys?", r"deployments?", r"rollbacks?", r"staging", r"bugs?", r"logs", r"QA",
    _not_after("plane train bus movie concert flight lottery show parking", r"tickets?"),
    _after(_DETERMINERS + " nightly failed", r"builds?"),
    _after(_DETERMINERS, r"releases?"),
    _after(_DETERMINERS, r"log"),
    _after("the our today's tomorrow's", r"daily"),
    _after("a the", r"(?:merge|push)"),
    # a ticket board ("in their board"), never a company's board ("board of directors", "the board met")
    "(?:" + "|".join(rf"(?<=\b{p} {d} )" for p in ("in", "on", "to", "from") for d in ("the", "their", "our", "your"))
    + "|" + _after("Jira kanban scrum sprint", "") + r")boards?(?! of\b)",
]

# IT verbs: base, 3rd person, past, -ing forms -> the noun used in "do the ...".
_VERBS = {
    "deploy": ("deploy", "deploys", "deployed", "deploying"),
    "merge": ("merge", "merges", "merged", "merging"),
    "push": ("push", "pushes", "pushed", "pushing"),
    "commit": ("commit", "commits", "committed", "committing"),
    "rollback": ("roll back", "rolls back", "rolled back", "rolling back"),
}
_DO = ("do", "does", "did", "doing")
# A base form ("merge", "push") is a verb only after one of these; otherwise it is the noun.
_VERB_CUES = ("to can cannot could will would should must might let's us we I you they please not "
              "n't 'll just and or then also gonna wanna")
# After "be" a past form is an adjective or passive ("I'm committed", "it was merged"): left alone.
_BE = "'m am is are was were be been being 're 's"
# Everyday uses of "push": "push the meeting to Thursday", "push back".
_NOT_PUSHED = r"(?! (?:(?:the|this|that|our|my|it)\s)?(?:meeting|call|date|deadline|back|button|notification|limit)s?\b)"

_OBJECT = r"(?:this|that|these|those|the|my|your|our|their|his|her|all|everything)\b"
_PLACEHOLDER = re.compile(r"XQ\d+s?")


def _word(pattern: str) -> str:
    return rf"(?<![\w-])(?:{pattern})(?![\w-])"


def _verb_patterns():
    out = []
    for noun, forms in _VERBS.items():
        for tense, form in enumerate(forms):
            p = _word(re.escape(form))
            p = _after(_VERB_CUES, p) if tense == 0 else _not_after(_BE, p)
            if noun == "push":
                p += _NOT_PUSHED
            # "it"/"them" (group 1) is dropped: "pushed it" -> "did the push";
            # another object gets "of": "merge this" -> "do the merge of this".
            out.append((len(form), re.compile(p + rf"(?:( it| them)\b|( {_OBJECT}))?", re.IGNORECASE),
                        noun, tense))
    out.sort(key=lambda v: -v[0])  # "rolled back" before shorter forms
    return [(p, noun, tense) for _, p, noun, tense in out]


_VERB_PATTERNS = _verb_patterns()
_NOUN_PATTERNS = [re.compile(_word(n), re.IGNORECASE) for n in _NOUNS]


class Protected:
    """Text with placeholders, plus what each placeholder stands for."""

    def __init__(self, text: str, terms: dict[str, str]):
        self.text, self.terms = text, terms


def protect(text: str, user_terms=(), english: bool = True) -> Protected:
    """`english=False` (Spanish source): only names and IT nouns, no English verb rewriting."""
    terms: dict[str, str] = {}

    def keep(term: str, plural: bool = False) -> str:
        key = next((k for k, v in terms.items() if v.lower() == term.lower()), None)
        if key is None:  # the same term gets the same placeholder
            key = f"XQ{sum(1 for k in terms) + 1}" + ("s" if plural else "")
            terms[key] = term
        return key

    # 1. The user's names and terms (longest first: "Luis Paiva" before "Luis").
    for term in sorted({t.strip() for t in user_terms if t.strip()}, key=len, reverse=True):
        text = re.sub(_word(re.escape(term)), lambda m: keep(m.group(0)), text, flags=re.IGNORECASE)

    # 2. IT verbs -> "do the XQn".
    if english:
        for pattern, noun, tense in _VERB_PATTERNS:
            text = pattern.sub(lambda m, noun=noun, tense=tense:
                               f"{_DO[tense]} the {keep(noun)}" + (f" of{m.group(2)}" if m.group(2) else ""),
                               text)

    # 3. IT nouns; a plural one gets a plural placeholder so the article agrees ("os XQ1s").
    for pattern in _NOUN_PATTERNS:
        text = pattern.sub(lambda m: keep(m.group(0), _is_plural(m.group(0))), text)
    return Protected(text, terms)


def _is_plural(term: str) -> bool:
    return term.lower().endswith("s") and not term.lower().endswith("ss")


def restore(translated: str, p: Protected) -> str:
    """Puts the terms back. If the model added or dropped a placeholder's plural "s", the term is
    still found. A placeholder the model dropped entirely is simply lost (as the term was before)."""
    def put_back(m):
        key = m.group(0)
        return p.terms.get(key) or p.terms.get(key.rstrip("s")) or p.terms.get(key + "s") or key
    return _PLACEHOLDER.sub(put_back, translated)


def hotwords(user_terms=()) -> str | None:
    """Hint list for Whisper: only the user's own names and terms, or None.

    No built-in IT list on purpose. Measured on the test recordings, a fixed list of ~30 IT terms
    made Whisper insert them into unclear audio ("Jira." out of Spanish speech, "QA, I combine...",
    "API, it looks like..."), while common IT words (deploy, pipeline, merge, ticket, pen test)
    were recognised just as well without it. Names are what Whisper cannot guess."""
    own = ", ".join(t.strip() for t in user_terms if t.strip())
    return own or None


# --- the user's list (vocabulario.txt) ---
def parse_terms(text: str) -> list[str]:
    """One term per line; commas and semicolons also separate. Duplicates dropped, order kept."""
    seen, out = set(), []
    for t in re.split(r"[\n,;]+", text):
        t = " ".join(t.split())
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out


def load_terms(path: Path) -> list[str]:
    try:
        return parse_terms(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []


def save_terms(path: Path, terms: list[str]):
    path.write_text("\n".join(terms) + "\n", encoding="utf-8")

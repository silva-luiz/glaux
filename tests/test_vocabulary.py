"""IT terms and the user's names survive translation (vocabulary.py). Cases from a real meeting."""
import pytest

import vocabulary as v


def protected(text, user=(), english=True):
    return v.protect(text, user, english).text


# --- protect: what is kept, what is left to the model ---
@pytest.mark.parametrize("src, expected", [
    ("The pipeline is broken again.", "The XQ1 is broken again."),
    ("This ticket is in their board for months.", "This XQ1 is in their XQ2 for months."),
    ("Some people sent tickets about the pen test.", "Some people sent XQ2s about the XQ1."),
    ("The pen tests found some vulnerabilities.", "The XQ1s found some vulnerabilities."),
    ("Check the logs.", "Check the XQ1s."),
    ("The build failed on the main branch.", "The XQ2 failed on the XQ1."),
    ("Please open a pull request.", "Please open a XQ1."),
])
def test_it_nouns_become_placeholders(src, expected):
    assert protected(src) == expected


@pytest.mark.parametrize("src, expected", [
    ("We need to merge this branch.", "We need to do the XQ1 of this XQ2."),
    ("I pushed it yesterday.", "I did the XQ1 yesterday."),
    ("Let us deploy on Friday.", "Let us do the XQ1 on Friday."),
    ("During the release freeze we cannot deploy.", "During the XQ2 we cannot do the XQ1."),
    ("We can't deploy today.", "We can't do the XQ1 today."),
    ("We should roll back.", "We should do the XQ1."),
    ("We deployed it to staging.", "We did the XQ1 to XQ2."),
])
def test_it_verbs_rewritten_with_do(src, expected):
    assert protected(src) == expected


@pytest.mark.parametrize("src", [
    "I bought two concert tickets.",
    "We talk on a daily basis.",
    "Can you push the meeting to Thursday?",
    "Please push back the deadline.",
    "I'm committed to this project.",
    "It was merged yesterday.",
    "Let me log in first.",
    "The company will build a new office.",
    "The board of directors met today.",
    "We will release it next week.",
])
def test_everyday_words_left_alone(src):
    assert protected(src) == src


def test_user_names_protected_longest_first():
    p = v.protect("It was done by Luis Paiva, ask Luis or Murilo.", ["Luis", "Luis Paiva", "Murilo"])
    assert p.text == "It was done by XQ1, ask XQ3 or XQ2."
    assert p.terms == {"XQ1": "Luis Paiva", "XQ2": "Murilo", "XQ3": "Luis"}


def test_user_terms_match_case_insensitively_and_keep_spoken_case():
    p = v.protect("the kiosk service is down", ["Kiosk"])
    assert v.restore("o serviço XQ1 caiu", p) == "o serviço kiosk caiu"


def test_spanish_keeps_nouns_but_no_english_verb_rewrite():
    assert protected("Hay que hacer el deploy del branch", english=False) == "Hay que hacer el XQ2 del XQ1"
    assert protected("we need to merge", english=False) == "we need to merge"


def test_same_term_reuses_placeholder():
    assert protected("The ticket and the ticket.") == "The XQ1 and the XQ1."


# --- restore ---
def test_restore_puts_terms_back():
    p = v.protect("The pen tests found bugs.")
    assert v.restore("Os XQ1s encontraram XQ2s.", p) == "Os pen tests encontraram bugs."


def test_restore_tolerates_plural_s_added_or_dropped():
    p = v.protect("Check the logs and the ticket.")
    assert v.restore("Verifique o XQ1 e os XQ2s.", p) == "Verifique o logs e os ticket."


def test_restore_without_placeholders_is_identity():
    p = v.protect("hello")
    assert v.restore("olá", p) == "olá"


# --- hotwords and the user's list ---
def test_hotwords_only_the_users_terms():
    # no built-in IT list: it made Whisper insert "Jira", "QA", "API" into unclear audio
    assert v.hotwords(["Jean", " Murilo ", ""]) == "Jean, Murilo"
    assert v.hotwords([]) is None


def test_token_budget_leaves_room_for_the_hint_prompt():
    from engine import MAX_TOKENS, WHISPER_CONTEXT, token_budget
    assert token_budget(2.0, 0) == 56                       # proportional to the audio, as before
    assert token_budget(12.0, 0) == min(MAX_TOKENS, 236)
    assert token_budget(12.0, 223) + 223 + 8 <= WHISPER_CONTEXT  # longest hint prompt still fits


def test_parse_terms_splits_trims_and_dedupes():
    assert v.parse_terms(" Jean \nMurilo, Luis   Paiva;\n\njean\n") == ["Jean", "Murilo", "Luis Paiva"]


def test_terms_round_trip(tmp_path):
    f = tmp_path / "vocabulario.txt"
    assert v.load_terms(f) == []
    v.save_terms(f, ["Jean", "Murilo"])
    assert v.load_terms(f) == ["Jean", "Murilo"]


# --- with the real translation model ---
@pytest.fixture(scope="module")
def translator():
    from translator import Translator
    if "en" not in Translator.available():
        pytest.skip("English translation model not installed")
    return Translator()


@pytest.mark.parametrize("src, must_have, must_not_have", [
    ("The pipeline is broken again.", "pipeline", "oleoduto"),
    ("This ticket is in their board for months.", "ticket", "bilhete"),
    ("The pen tests found some vulnerabilities.", "pen tests", "caneta"),
    ("We need to merge this branch.", "merge", "fundir"),
    ("The deploy is done.", "deploy", "destacamento"),
    ("I made a commit.", "commit", "compromisso"),
    ("I don't know if Jean and Murilo will be out too.", "Murilo", "Timurilo"),
])
def test_translation_keeps_terms(translator, src, must_have, must_not_have):
    out = translator.translate(src, "en", ["Jean", "Murilo"])
    assert must_have in out and must_not_have not in out.lower(), out


def test_capital_a_grave_restored():
    from translator import _to_ptbr
    assert _to_ptbr("<unk>s vezes falha.") == "Às vezes falha."
    assert _to_ptbr("<unk> noite.") == "À noite."
    assert _to_ptbr("x<unk>y") == "xy"

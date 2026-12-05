"""Checks on the customer installation guide (docs/guia/guia-de-instalacao.html): it must match what
the installer really shows and must not push buyers to weaken Windows protection beyond Glaux itself."""
import re
from pathlib import Path

GUIDE = (Path(__file__).resolve().parent.parent / "docs" / "guia" / "guia-de-instalacao.html").read_text(encoding="utf-8")


def _section(number: int) -> str:
    start = GUIDE.index(f'<span class="n">{number}</span>')
    nxt = GUIDE.find(f'<span class="n">{number + 1}</span>')
    return GUIDE[start: nxt if nxt != -1 else len(GUIDE)]


def test_no_language_step():
    # The installer has a single language, so Inno shows no language page.
    assert "Escolha o idioma" not in GUIDE


def test_license_page_named_as_inno_shows_it():
    assert "Acordo de Licença" in _section(4)


def test_no_flat_virus_guarantee():
    assert "Não é um vírus" not in GUIDE


def test_antivirus_exception_only_for_the_members_area_download():
    row = re.search(r"Antivírus bloqueou</td><td>(.*?)</td>", GUIDE, re.S).group(1)
    assert "área de membros" in row


def test_smart_app_control_recommends_support_before_turning_it_off():
    sac = _section(3)[_section(3).index("Controle Inteligente de Aplicativos"):]
    assert "computador inteiro" in sac          # says it cannot be allowed for one program only
    assert sac.index("suporte") < sac.index("Desativado")


def test_terms_name_the_licensor():
    terms = (Path(__file__).resolve().parent.parent / "installer" / "termos-de-uso.txt").read_text(encoding="utf-8-sig")
    assert "Luiz Henrique Gomes" in terms

"""Regression tests for the issues found in the installer branch review."""
import logging
import os
import threading
from pathlib import Path

import pytest

import paths

ROOT = Path(__file__).resolve().parent.parent
OPUS_EN = ROOT / "models" / "opus-mt-en-ptbr"


@pytest.mark.skipif(not (OPUS_EN / "model.bin").exists(), reason="translation model not converted")
def test_translation_model_loads_from_accented_path(tmp_path):
    # Many Brazilian Windows user names have accents (C:\Users\João Silva\AppData\...).
    from translator import _Model
    target = tmp_path / "João Silva" / "opus-mt-en-ptbr"
    target.mkdir(parents=True)
    for f in OPUS_EN.iterdir():
        os.link(f, target / f.name)  # hard links: no 200 MB copy
    model = _Model(target, "source.spm", True, threads=1)
    assert model.translate(["Can you share your screen?"])[0]


def test_engine_startup_failure_reports_status(monkeypatch):
    import engine

    def broken():
        raise RuntimeError("model missing")
    monkeypatch.setattr(engine, "Translator", broken)
    statuses = []
    eng = engine.Engine(on_result=lambda *a: None, on_status=statuses.append)
    eng.run()  # must return instead of dying silently
    assert any("Erro" in s and "glaux.log" in s for s in statuses)


def test_rotate_log_survives_locked_log(tmp_path):
    from app import rotate_log
    log_file = tmp_path / "glaux.log"
    handler = logging.FileHandler(log_file, encoding="utf-8")  # another Glaux still writing to it
    try:
        result = rotate_log(log_file)
    finally:
        handler.close()
    assert result != log_file  # falls back to a different file instead of crashing


def test_rotate_log_keeps_previous_session(tmp_path):
    from app import rotate_log
    log_file = tmp_path / "glaux.log"
    log_file.write_text("old session", encoding="utf-8")
    assert rotate_log(log_file) == log_file
    assert (tmp_path / "glaux.prev.log").read_text(encoding="utf-8") == "old session"


def test_single_instance_second_call_is_refused():
    from app import acquire_single_instance
    name = f"Glaux.Test.{os.getpid()}.{threading.get_ident()}"
    first = acquire_single_instance(name)
    assert first
    assert not acquire_single_instance(name)


def test_license_notice_has_readable_ffmpeg_path():
    text = (ROOT / "THIRD_PARTY_LICENSES.txt").read_text(encoding="utf-8-sig")
    assert "\x07" not in text
    assert r"_internal\av.libs" in text


def test_default_save_dir_is_documents(monkeypatch, tmp_path):
    from app import default_save_dir
    (tmp_path / "Documents").mkdir()
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert default_save_dir() == tmp_path / "Documents"


def test_default_save_dir_without_documents(monkeypatch, tmp_path):
    from app import default_save_dir
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert default_save_dir() == tmp_path

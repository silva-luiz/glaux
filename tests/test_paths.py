import sys
from pathlib import Path

import paths


def test_dev_mode_uses_project_dir(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    project = Path(paths.__file__).resolve().parent
    assert paths.resource_dir() == project
    assert paths.data_dir() == project


def test_resource_dir_frozen_uses_meipass(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert paths.resource_dir() == tmp_path


def test_data_dir_frozen_uses_localappdata(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert paths.data_dir() == tmp_path / "Glaux"
    assert (tmp_path / "Glaux").is_dir()


def test_data_dir_frozen_without_localappdata(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert paths.data_dir() == tmp_path / "AppData" / "Local" / "Glaux"
    assert paths.data_dir().is_dir()


def test_whisper_source_uses_local_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "MODELS", tmp_path)
    local = tmp_path / "faster-whisper-base.en"
    local.mkdir()
    (local / "model.bin").write_bytes(b"")
    assert paths.whisper_source("base.en") == str(local)


def test_whisper_source_falls_back_to_name(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "MODELS", tmp_path)
    (tmp_path / "faster-whisper-base.en").mkdir()
    assert paths.whisper_source("base.en") == "base.en"

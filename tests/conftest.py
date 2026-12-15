import pytest
import os

from src import config
from pathlib import Path

@pytest.fixture(autouse=True)
def isolated_app_dirs(tmp_path, monkeypatch):
    root = tmp_path / "fake_install"
    data = root / "Program Files"

    monkeypatch.setattr(config, 'DATA', data)
    monkeypatch.setattr(config, 'PROCESSED_AUDIO_DIR', data / 'processed')
    monkeypatch.setattr(config, 'DB', data / 'sen.db')
    monkeypatch.setattr(config, 'UNPROCESSED_AUDIO_DIR', root / 'unprocessed')
    monkeypatch.setattr(config, 'AUDIO_OUT_DIR', root / 'out')
    monkeypatch.setattr(config, 'NOTES', root / 'my_notes.txt')
    monkeypatch.setattr(config, 'HELP', root / 'MP3_help.pdf')

    assert str(tmp_path) in str(config.DB), f'config.DB is not in the sandbox environment'

    for d in (data, data / 'processed', root / 'unprocessed', root / 'out'):
        d.mkdir(parents=True, exist_ok=True)

    yield {"root": root, "data": data, "db": config.DB, "processed": config.PROCESSED_AUDIO_DIR,
           "unprocessed": root / "unprocessed", "out": root / "out"}
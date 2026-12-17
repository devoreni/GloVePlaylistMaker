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

def pytest_addoption(parser):
    group = parser.getgroup("fuzz")
    group.addoption("--seed", type=int, default=None, help="RNG seed (random if omitted)")
    group.addoption("--duration", type=int, default=200, help="actions, or seconds if --by-time")
    group.addoption("--by-time", action="store_true", help="treat --duration as seconds")
    group.addoption("--file-deletion", action="store_true", help="let the fuzzer delete files")
    group.addoption("--speed", type=float, default=1.0, help="delay multiplier (0.05 = 20x faster)")

def pytest_collection_modifyitems(session, items):
    """Drop fuzz tests unless the command line names the fuzz folder/file."""
    if any("fuzz" in str(arg) for arg in session.config.args):
        return
    keep = [i for i in items if "fuzz" not in i.keywords]
    dropped = [i for i in items if "fuzz" in i.keywords]
    items[:] = keep
    session.config.hook.pytest_deselected(items=dropped)
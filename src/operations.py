from pathlib import Path
from src import config
import shutil

def move_song_out(song_path: str) -> bool:
    if not config.AUDIO_OUT_DIR.exists():
        config.AUDIO_OUT_DIR.mkdir()
    if not Path(old_path := config.PROCESSED_AUDIO_DIR / song_path).exists():
        return False
    shutil.move(old_path, config.AUDIO_OUT_DIR / song_path)
    return True

def ensure_dirs():
    for d in [config.APPDATA, config.UNPROCESSED_AUDIO_DIR, config.PROCESSED_AUDIO_DIR,
                config.AUDIO_OUT_DIR]:
        d.mkdir(parents=True, exist_ok=True)
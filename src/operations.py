import os
from pathlib import Path
from src import config
import shutil

def move_song_out(song_path: str) -> bool:
    if not config.AUDIO_OUT_DIR.exists():
        config.AUDIO_OUT_DIR.mkdir()
    if not Path(song_path).exists():
        return False
    for i in range(30):
        print(i)
        filename = f'{Path(song_path).stem}{'' if i == 0 else f'({i})'}.mp3'
        if Path(config.AUDIO_OUT_DIR / filename).exists():
            continue
        else:
            break
    else:
        os.remove(song_path)
        return False
    shutil.move(song_path, config.AUDIO_OUT_DIR / filename)
    return True

def ensure_dirs():
    for d in [config.DATA, config.UNPROCESSED_AUDIO_DIR, config.PROCESSED_AUDIO_DIR,
                config.AUDIO_OUT_DIR]:
        d.mkdir(parents=True, exist_ok=True)
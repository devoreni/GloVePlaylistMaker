import os
import sqlite3
import time
import threading

from src import validate_db, audio_processing, config, data_handling
from pathlib import Path

def main() -> None:
    conn = validate_db.get_connection(Path(__file__).parent / 'sen.db')
    for audio_file in config.UNPROCESSED_AUDIO_DIR.iterdir():
        if audio_file.is_file() and audio_file.suffix in ('.mp3', '.wav'):
            print(f'Processing {os.path.basename(audio_file)}')
            result = audio_processing.process_audio(audio_file, conn)
            print(result[1])

    song = threading.Thread(target=data_handling.start_playlist, args=(14, -170), kwargs={'verbose': True})
    song.start()
    time.sleep(15)
    data_handling.pause_or_play()
    time.sleep(5)
    data_handling.stop_playback()
    song.join()


if __name__ == "__main__":
    main()

import os
import sqlite3
import time
import threading

from src import validate_db, audio_processing, config, data_handling
from pathlib import Path

def main() -> None:
    conn = validate_db.get_connection(Path(__file__).parent / 'sen.db')
    for audio_file in config.UNPROCESSED_AUDIO_DIR.iterdir():
        if audio_file.is_file() and audio_file.suffix  == '.mp3':
            print(f'Processing {os.path.basename(audio_file)}')
            result = audio_processing.process_audio(audio_file, conn)
            print(result[1])

    song = threading.Thread(target=data_handling.start_playlist, args=(11, -170), kwargs={'shuffle': False, 'verbose': True})
    song.start()

    # Example uses of commands
    time.sleep(5) # Let song play for 5 seconds
    data_handling.pause_or_play() # pause song
    time.sleep(5) # check that pause doesn't run down time
    data_handling.pause_or_play() # play song
    time.sleep(5)
    data_handling.skip_song() #next song
    time.sleep(5)
    data_handling.skip_song() #next song
    time.sleep(5)
    data_handling.play_previous() # play previous
    time.sleep(5) # play previous
    data_handling.play_previous() #play first song
    time.sleep(5)
    data_handling.play_previous() # play first song
    time.sleep(5)
    data_handling.stop_playback() #stop entirely
    song.join()


if __name__ == "__main__":
    main()

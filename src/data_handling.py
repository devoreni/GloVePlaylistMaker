import os
import sqlite3
from src import config
from pathlib import Path
from pprint import pprint
import pickle
import pygame
import time
import threading
from mutagen.mp3 import MP3

playback_event = threading.Event()
playback_code = 0
event_lock = threading.Lock()


def generate_playlist(conn: sqlite3.Connection, song_id: int, similarity_score: int) -> list[tuple[tuple, float]]:
    cur = conn.cursor()
    starting_song = cur.execute("""
        select * from tracks where id = ?
    """, (song_id,)).fetchone()

    if not starting_song:
        raise ValueError('invalid song id')

    starting_mixture = pickle.loads(starting_song[4])
    baseline_score = sum(sorted(starting_mixture.score_samples(starting_mixture.means_), reverse=True)[:3]) / 3

    all_songs = cur.execute(
        """select * from tracks"""
    ).fetchall()
    playlist = []
    not_in_playlist = []
    for song in all_songs:
        current_mixture = pickle.loads(song[4])
        sm_to_cm = sum(sorted(starting_mixture.score_samples(current_mixture.means_), reverse=True)[:3]) / 3
        cm_to_sm = sum(sorted(current_mixture.score_samples(starting_mixture.means_), reverse=True)[:3]) / 3
        current_score = (sm_to_cm + cm_to_sm) / 2 - baseline_score

        if current_score > similarity_score:
            playlist.append(((song[0], song[1], song[2], song[3], song[5]), float(current_score)))
        else:
            not_in_playlist.append(((song[0], song[1], song[2], song[3], song[5]), float(current_score)))


    return playlist, not_in_playlist

def play_song(song_path: str) -> None:
    global playback_code
    file = Path(config.PROCESSED_AUDIO_DIR) / song_path

    pygame.init()
    pygame.mixer.music.load(file)
    song_length = MP3(file).info.length
    elapsed_time = 0

    print(os.getpid(), 'Playing Song')
    pygame.mixer.music.play()
    is_playing = True
    while True:
        timer_start = time.time()
        # if the song is over, playback_event() will evaluate to false, so, `not playback_event` will be true
        is_song_over = not playback_event.wait(song_length - elapsed_time)
        if is_song_over:
            pygame.mixer.music.stop()
            break

        if playback_code == 1:
            if is_playing:
                elapsed_time += time.time() - timer_start
                pygame.mixer.music.pause()
                is_playing = False
            else:
                pygame.mixer.music.unpause()
                is_playing = True
        elif playback_code == 2:
            break

        with event_lock:
            playback_code = 0
        playback_event.clear()

    return None

def pause_or_play():
    global playback_code
    with event_lock:
        playback_code = 1
    playback_event.set()

def skip_song():
    global playback_code
    with event_lock:
        playback_code = 2
    playback_event.set()




if __name__ == '__main__':
    # global playback_code

    conn = sqlite3.connect(Path(__file__).parent.parent / 'sen.db')
    playlist, not_in_playlist = generate_playlist(conn, 24, -120)
    pprint(playlist)
    print('\n\n')
    pprint(not_in_playlist)
    tid = threading.Thread(target=play_song, args=(playlist[0][0][4],))
    tid.start()

    tid.join()

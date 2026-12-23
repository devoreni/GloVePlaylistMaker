import copy
import os
import random
import sqlite3
from src import config
from pathlib import Path
from pprint import pprint
import pickle
import pygame
import time
import threading
from mutagen.mp3 import MP3

# lock for shared variables
event_lock = threading.Lock()

playback_event = threading.Event()
playback_code = 0

playlist_event = threading.Event()
playlist_code = 0

# All songs currently in the playlist for display in the gui
playlist = []
current_song_info = None  # (_id, title, artist, length_seconds)


def generate_playlist(conn: sqlite3.Connection, song_id: int, similarity_score: int, verbose:bool = False) -> list[tuple[tuple, float]]:
    """
    Generates a base score using the gmm for the starting song and its own centers.

    Loop over all songs in sen.db and calculate the log likelihood based on the three most similar centers.
    Calculate in both directions and average. Subtract the baseline score of the song to itself. If the value is larger
    than similarity_score, add it to the playlist.

    :param conn: connection to sen.db
    :param song_id: the primary key of the song in sen.db for which the playlist should be based around
    :param similarity_score: The value for which a song's log_likelihood should exceed in order to be added to the playlist (negative value)
    :param verbose: print additional information as the function runs (optional
    :return: A list of songs in the playlist and their scores
    """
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

    if verbose:
        print("Items excluded from playlist:")
        pprint(not_in_playlist)
        print()

    return playlist

def play_song(song_path: str, verbose:bool = False) -> None:
    """
    playback_event() codes:
        0: waiting for a playback code, should never receive a 0 code
        1: Pause or unpause the current song
        2: Stop the current song immediately

    :param song_path: filename of the song (assumed to be in PROCESSED_AUDIO_DIR)
    :param verbose: prints additional info while the function runs
    :return:
    """
    playback_event.clear()
    global playback_code
    global playlist_code
    file = Path(config.PROCESSED_AUDIO_DIR) / song_path

    pygame.mixer.music.load(file)
    song_length = MP3(file).info.length
    elapsed_time = 0

    pygame.mixer.music.play()
    is_playing = True
    while True:
        timer_start = time.time()
        # if the song is over, playback_event() will evaluate to false, so, `not playback_event` will be true
        # if the song is currently paused, the timeout argument will be None (should not be counting down if the song is paused)
        is_song_over = not playback_event.wait(song_length - elapsed_time if is_playing else None)
        if is_song_over:
            # The song is over, tell the playlist to start playing the next song and break
            pygame.mixer.music.stop()
            with event_lock:
                if verbose:
                    print('Song Done, exiting play_song()')
                playlist_code = 1
            playlist_event.set()
            break

        if playback_code == 1:
            # Pause/unpause, check if the song is playing, update the elapsed time of the song
            if is_playing:
                if verbose:
                    print('Pausing Song')
                # Calculate how long the song has been playing for to update the timeout argument for the wait()
                elapsed_time += time.time() - timer_start
                pygame.mixer.music.pause()
                is_playing = False
            else:
                if verbose:
                    print('Unpausing Song')
                pygame.mixer.music.unpause()
                is_playing = True
        elif playback_code == 2:
            # The song was skipped. Stop the mixer, tell the playlist to play a new song
            pygame.mixer.music.stop()
            if verbose:
                print('Song Done, exiting play_song()')
            playback_event.clear()
            with event_lock:
                playback_code = 0
            break

        # Reset the playback code and clear the event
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
    global playlist_code
    with event_lock:
        playback_code = 2
        playlist_code = 1
    playback_event.set()
    playlist_event.set()

def stop_playback():
    global playback_code
    global playlist_code
    with event_lock:
        playback_code = 2
        playlist_code = 2
    playback_event.set()
    playlist_event.set()

def play_previous():
    global playback_code
    global playlist_code
    with event_lock:
        playback_code = 2
        playlist_code = 3
    playback_event.set()
    playlist_event.set()


def _update_current_song_info(song_tuple) -> None:
    global current_song_info
    _id, title, artist, _album, path = song_tuple
    try:
        length = MP3(Path(config.PROCESSED_AUDIO_DIR) / path).info.length
    except FileNotFoundError:
        length = 0.0
    current_song_info = (_id, title, artist, length)

def start_playlist(song_id: int, log_likelihood: int, replay_time: int = 60, shuffle = False, verbose: bool = False):
    """
    Connect to the database and store the result as the global playlist list. Deep copy the elements into unplayed_songs
    global playlist will remain unchanged until the next generate_playlist call. unplayed_songs will have songs swapped into and out of


    playlist_event() codes:
        0: Waiting, doing nothing, should never receive a 0 code
        1: Song was skipped or ended naturally
        2: End the current playlist
        3: Play the previous song

    :param song_id: The primary key of the song in sen.db
    :param log_likelihood: the 'similarity' score (negative)
    :param replay_time: How long until a song can be replayed
    :param shuffle: shuffle or sequential song plays
    :param verbose: print additional info while the function runs
    :return:
    """
    # Initialization steps
    global playlist_code
    global playlist
    conn = sqlite3.connect(config.DB)
    playlist = generate_playlist(conn, song_id, log_likelihood, verbose=verbose)
    if not playlist:
        print("No songs passed similarity check")
        return None
    pygame.init()
    unplayed_songs = copy.deepcopy(playlist)
    played_songs = []
    song_times = []

    # convert replay_time to seconds
    replay_time *= 60

    # Queue the first song (done outside the loop so replay functionality works properly)
    # Pop songs off that don't exist until you find one that does
    while not (Path(config.PROCESSED_AUDIO_DIR) / (check_song := (
                unplayed_songs.pop(random.randint(0, len(unplayed_songs) - 1) if shuffle else -1)))[0][4]
                ).exists():
        if verbose:
            print('Bad')
        if not unplayed_songs:
            return None
        pass
    current_song = check_song
    _update_current_song_info(current_song[0])
    if verbose:
        print(f'Now playing {current_song[0][1]}\n')

    while True:
        playlist_event.clear()
        if verbose:
            pprint(unplayed_songs)
            print()


        # Queue song, guaranteed to be a valid path at this point
        tid = threading.Thread(target=play_song, args=(current_song[0][4],), kwargs={'verbose': verbose})
        tid.start()

        playlist_event.wait()
        playlist_event.clear()
        tid.join()

        if playlist_code == 1:
            # The song was skipped or ended naturally, queue next song
            playlist_code = 0
            played_songs.append(current_song)
            song_times.append(MP3(Path(config.PROCESSED_AUDIO_DIR) / current_song[0][4]).info.length)

            # Check the song path exists before setting the current song
            while True:
                try:
                    # Pop off songs trying to find one with a valid path
                    while not (Path(config.PROCESSED_AUDIO_DIR) / (check_song := (unplayed_songs.pop(
                                random.randint(0, len(unplayed_songs) - 1) if shuffle else -1)))[0][4]
                                ).exists():
                        # not a valid song, try again
                        pass
                    # a valid song was found
                    break
                except (IndexError, ValueError):
                    # IndexError, there are no valid songs in unplayed_songs
                    # ValueError, unplayed songs is empty
                    if played_songs:
                        # If there is nothing left in unplayed_songs but there are in played_songs, add all the songs back in
                        unplayed_songs = played_songs[::-1]
                        played_songs = []
                        song_times = []
                    else:
                        # There are no valid songs in played or unplayed songs
                        return None

            current_song = check_song
            _update_current_song_info(current_song[0])

            if verbose:
                print(f'Now playing {current_song[0][1]}\n')
            if shuffle and sum(song_times) + MP3(Path(config.PROCESSED_AUDIO_DIR) / current_song[0][4]).info.length >= replay_time and played_songs:
                unplayed_songs.append(played_songs.pop(0))
                song_times.pop(0)
        elif playlist_code == 2:
            # The playlist is terminating
            playlist_code = 0
            break
        elif playlist_code == 3:
            while True:
                try:
                    # Pop off songs trying to find one with a valid path
                    while not (Path(config.PROCESSED_AUDIO_DIR) / (check_song := played_songs.pop())[0][4]).exists():
                        # not a valid song, try again
                        pass
                    # a valid song was found
                    unplayed_songs.append(current_song)
                    current_song = check_song
                    _update_current_song_info(current_song[0])
                    song_times.pop()
                    break
                except IndexError:
                    # no valid songs, replay last song
                    break
            playlist_code = 0
            pass

    conn.close()
    return None


if __name__ == '__main__':
    pass


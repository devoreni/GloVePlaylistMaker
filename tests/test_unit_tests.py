"""
Unit tests for testable functions in the application
"""
import shutil
from pathlib import Path
from src import config, validate_db, audio_processing, operations
import pytest

samples_directory = Path(__file__).resolve().parent / 'audio_samples'

class TestAudioProcessing:
    def test_process_audio_stores_track(self):
        assert config.UNPROCESSED_AUDIO_DIR.is_dir()
        # Set up test
        global samples_directory
        for x in samples_directory.glob('*.mp3'):
            if x.stem not in ['broken_corrupt1']:
                shutil.copy2(x, config.UNPROCESSED_AUDIO_DIR)
        assert len(list(config.UNPROCESSED_AUDIO_DIR.glob('*.mp3'))) == len(list(samples_directory.glob('*.mp3'))) - 1


        conn = validate_db.get_connection(config.DB)
        for sample in config.UNPROCESSED_AUDIO_DIR.glob('*'):
            ok, msg = audio_processing.process_audio(sample, conn)
            assert ok
            assert 'Successfully processed' in msg
            assert not sample.exists()


        shutil.copy2(sorted(samples_directory.glob('*.mp3'))[0], config.UNPROCESSED_AUDIO_DIR / 'reused 1.mp3')
        ok, msg = audio_processing.process_audio(config.UNPROCESSED_AUDIO_DIR / 'reused 1.mp3', conn)
        assert not ok
        assert 'Track already Exists' in msg
        assert not (samples_directory / 'reused 1.mp3').exists()

        assert conn.execute("select count(*) from tracks").fetchone()[0] == len(list(samples_directory.glob('*.mp3'))) - 1
        conn.close()

class TestOperations:
    def test_ensure_dirs(self):
        # check that the directories exist to start
        for d in [config.UNPROCESSED_AUDIO_DIR, config.DATA, config.PROCESSED_AUDIO_DIR, config.AUDIO_OUT_DIR]:
            if d.exists():
                assert True
            else:
                assert False, f'{str(d)} is missing'

        # remove them and check that they were removed
        for d in [config.UNPROCESSED_AUDIO_DIR, config.DATA, config.AUDIO_OUT_DIR]:
            shutil.rmtree(d)
            if not d.exists():
                assert True
            else:
                assert False, f'{str(d)} is missing'

        # call ensure_dirs to check that they are present again
        operations.ensure_dirs()
        for d in [config.UNPROCESSED_AUDIO_DIR, config.DATA, config.PROCESSED_AUDIO_DIR, config.AUDIO_OUT_DIR]:
            if d.exists():
                assert True
            else:
                assert False, f'{str(d)} is missing'


    def test_move_song_out(self):
        # set up test
        global samples_directory
        shutil.copy2(sample_name := sorted(samples_directory.glob('*.mp3'))[0], config.PROCESSED_AUDIO_DIR)
        sample_name = sample_name.name

        # check that the sample exists in the procssed folder and not in out
        assert (config.PROCESSED_AUDIO_DIR / sample_name).exists()
        assert not (config.AUDIO_OUT_DIR / sample_name).exists()

        # call move_song_out
        operations.move_song_out(config.PROCESSED_AUDIO_DIR / sample_name)

        # check that the sample has been moved from processed to out
        assert not (config.PROCESSED_AUDIO_DIR / sample_name).exists()
        assert (config.AUDIO_OUT_DIR / sample_name).exists()
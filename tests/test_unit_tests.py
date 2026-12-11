"""
Unit tests for testable functions in the application
"""
import shutil
from pathlib import Path
from src import config, validate_db, audio_processing
import pytest


class TestAudioProcessing:
    def test_process_audio_stores_track(self):
        assert config.UNPROCESSED_AUDIO_DIR.is_dir()
        # Set up test
        samples_directory = Path(__file__).resolve().parent / 'audio_samples'
        for x in samples_directory.glob('*.mp3'):
            shutil.copy2(x, config.UNPROCESSED_AUDIO_DIR)
        assert len(list(config.UNPROCESSED_AUDIO_DIR.glob('*.mp3'))) == 10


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

        assert conn.execute("select count(*) from tracks").fetchone()[0] == 10
        conn.close()


"""
Check that the paths are isolated and not part of the real project
check that migrations apply properly
"""
from src import config, validate_db


def test_paths_are_isolated(isolated_app_dirs):
    """
    Test each path in config to make sure they all contain 'fake_install' in the path

    :param isolated_app_dirs:
    :return:
    """
    assert config.DB == isolated_app_dirs['db']
    assert "fake_install" in str(config.DB), 'DB not isolated'
    assert "fake_install" in str(config.UNPROCESSED_AUDIO_DIR), 'unprocessed directory not isolated'
    assert "fake_install" in str(config.AUDIO_OUT_DIR), 'out directory not isolated'
    assert "fake_install" in str(config.PROCESSED_AUDIO_DIR), 'processed directory not isolated'

    # Use the real Migrations directory, read only
    assert "fake_install" not in str(config.MIGRATIONS_DIR), 'wrong path for migrations directory in conftest.py'

def test_migrations_apply_properly(isolated_app_dirs):
    """
    Test that validate_db does not raise and that the database is persistent

    :param isolated_app_dirs:
    :return:
    """
    conn = validate_db.get_connection(config.DB)
    conn.close()
    assert config.DB.exists()






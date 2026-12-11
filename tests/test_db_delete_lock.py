"""
Check that the database 'sen.db' cannot be deleted while the program is open
"""

import os
import sqlite3
import sys
import pytest
from src import config, validate_db

@pytest.mark.skipif(sys.platform != 'win32', reason='Windows only test')
def test_open_connection_blocks_deletion():
    conn = validate_db.get_connection(config.DB)
    try:
        with pytest.raises(PermissionError):
            os.remove(config.DB)
        assert config.DB.exists()
    finally:
        conn.close()
    os.remove(config.DB)
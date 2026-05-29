import os.path
from pathlib import Path

project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))

MIGRATIONS_DIR = Path(project_root) / 'migrations'
UNPROCESSED_AUDIO_DIR = Path(project_root) / 'unprocessed'
AUDIO_OUT_DIR = Path(project_root) / 'out'

# App data directories
APPDATA = Path(os.environ['APPDATA']) / 'DNi MP3 Player'
PROCESSED_AUDIO_DIR = APPDATA / 'processed'
DB = APPDATA / 'sen.db'
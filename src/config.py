import os.path
from pathlib import Path

project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))

MIGRATIONS_DIR = Path(project_root) / 'migrations'
UNPROCESSED_AUDIO_DIR = Path(project_root) / 'unprocessed'
AUDIO_OUT_DIR = Path(project_root) / 'out'

# Program Files directories
DATA = Path(project_root) / 'Program Files'
PROCESSED_AUDIO_DIR = DATA / 'processed'
DB = DATA / 'sen.db'

ASSETS_DIR = Path(project_root) / 'assets'
NOTES = Path(project_root) / 'my_notes.txt'
HELP = Path(project_root) / 'MP3_help.pdf'
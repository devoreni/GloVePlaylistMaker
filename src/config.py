import os.path
from pathlib import Path

project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))

MIGRATIONS_DIR = Path(project_root) / 'migrations'
UNPROCESSED_AUDIO_DIR = Path(project_root) / 'unprocessed'
PROCESSED_AUDIO_DIR = Path(project_root) / 'processed'
AUDIO_OUT_DIR = Path(project_root) / 'out'
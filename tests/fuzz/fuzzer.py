import argparse
import faulthandler
import json
import os
import random
import shutil
import string
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path
from src import config

from PyQt6.QtCore import QTimer, Qt, QtMsgType, QUrl, qInstallMessageHandler
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import (
    QAbstractButton, QApplication, QLineEdit, QPushButton,
    QSlider, QSpinBox, QWidget,
)
class Fuzzer:
    def __init__(self, seed: int, duration: int, by_time: bool, file_deletion: bool, speed: float):
        self.rng = random.Random(seed)
        self.seed = seed
        self.duration = duration
        self.by_time = by_time
        self.file_deletion = file_deletion
        self.speed = speed
        self.findings: list[str] = []

    def log(self, message: str) -> bool:
        try:
            with open(Path(__file__).parent / 'fuzz_results.txt', 'a') as file:
                file.write(f'{message}\n')
                return True
        except PermissionError:
            return False

    def run(self) -> list[str]:
        log_path = Path(__file__).parent / 'fuzz_results.txt'
        if log_path.exists():
            os.remove(log_path)
        self.log(f'starting fuzzer with args: --seed={self.seed} --duration={self.duration} {'--by-time ' if self.by_time else ''}{'--file-deletion ' if self.file_deletion else ''}--speed={self.speed}')

        condition = True
        start_time = time.perf_counter()
        actions = 0
        while condition:
            if self.by_time:
                if time.perf_counter() - start_time > self.duration:
                    break
            else:
                if actions >= self.duration:
                    break
            actions += 1
            action_taken = 'hello world'



            # log the action number, elapsed time, and action taken
            # to line up min 5, estimate the number of actions if --by_time
            self.log(f'{actions:0{min([len(str(self.duration)), 5]) if not self.by_time else min([len(str(int((self.speed / 2)**-1 * self.duration))), 5])}d}\t\t{(time.perf_counter() - start_time):.15f}\t\t{action_taken}')
            time.sleep(random.random() * self.speed)



        return self.findings



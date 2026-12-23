import os
import random
import shutil
import string
import sys
import time
import traceback
import threading
import tempfile
import faulthandler
from pydub import AudioSegment
from pathlib import Path

from PyQt6.QtCore import QTimer, Qt, QtMsgType, qInstallMessageHandler
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import (
    QAbstractButton, QApplication, QLineEdit, QPushButton,
    QSlider, QSpinBox, QWidget
)

from src import config


class LaunchError(Exception):
    """The app failed to launch."""


class Fuzzer:
    def __init__(self, seed: int, duration: int, by_time: bool, file_deletion: bool, speed: float):
        self.hang_file = None
        self.rng = random.Random(seed)
        self.seed = seed
        self.duration = duration
        self.by_time = by_time
        self.file_deletion = file_deletion
        self.speed = speed
        self.findings: list[str] = []
        self.window = None
        self.focused_text: QLineEdit | None = None
        self.modal_timer: QTimer | None = None
        self.log_path = Path(__file__).parent / 'fuzz_results.txt'
        self._app = QApplication.instance() or QApplication(sys.argv)

    def log(self, message: str) -> bool:
        try:
            with open(self.log_path, 'a', encoding='utf-8') as file:
                file.write(f'{message}\n')
            return True
        except OSError:
            return False

    def _format_prefix(self, actions: int, elapsed: float) -> str:
        if not self.by_time:
            width = min(len(str(max(1, self.duration))), 5)
        else:
            estimated = int((2 / max(self.speed, 0.001)) * self.duration)
            width = min(len(str(max(1, estimated))), 5)
        decimals = max(3, 9 - len(str(int(elapsed))))
        return f'{actions:0{width}d}\t\t{elapsed:.{decimals}f}'

    def _limit_reached(self, start_time: float, actions: int) -> bool:
        if self.by_time:
            return (time.perf_counter() - start_time) > self.duration
        return actions >= self.duration

    def launch_app(self) -> tuple[bool, str]:
        import main
        from src import playlist_funcs, operations
        operations.ensure_dirs()
        # reset global variables
        playlist_funcs.playback_code = playlist_funcs.playlist_code = 0
        playlist_funcs.playback_event.clear()
        playlist_funcs.playlist_event.clear()
        playlist_funcs.playlist = []
        playlist_funcs.current_song_info = None
        try:
            self.window = main.MP3PlayerWindow()
            self.window.show()
            return True, 'successfully opened app'
        except Exception as e:
            self.window = None
            return False, f'{type(e).__name__}: {e}'

    def close_app(self) -> tuple[bool, str]:
        self.focused_text = None
        if self.window is not None and self._alive(self.window):
            self.window.close()
        self.window = None
        self.wait(0.3)
        return True, 'App closed'

    @staticmethod
    def wait(delay: float):
        QTest.qWait(max(0, int(delay * 1000)))

    def dismiss_modal(self):
        def tick():
            modal = QApplication.activeModalWidget()
            if modal is None or not self._alive(modal):
                return
            buttons = [
                b for b in modal.findChildren(QPushButton)
                if b.isVisible() and b.isEnabled()
            ]
            if buttons:
                self.rng.choice(buttons).click()

        self.modal_timer = QTimer()
        self.modal_timer.timeout.connect(tick)
        self.modal_timer.start(max(20, int(150 * self.speed)))

    def interactive_widgets(self) -> list[QWidget]:
        w = self.window
        if w is None or not self._alive(w):
            return []
        kinds = (QAbstractButton, QLineEdit, QSlider, QSpinBox)
        out: list[QWidget] = []
        for kind in kinds:
            out.extend(x for x in w.findChildren(kind) if x.isVisible() and x.isEnabled())
        return out

    @staticmethod
    def _alive(w) -> bool:
        if w is None:
            return False
        try:
            return w.isVisible()
        except RuntimeError:  # underlying C++ object deleted
            return False

    def delete_file(self) -> tuple[str, bool, str]:
        raw_dirs = [
            config.UNPROCESSED_AUDIO_DIR,
            config.AUDIO_OUT_DIR,
            config.PROCESSED_AUDIO_DIR,
            config.DATA,
        ]
        directories = [Path(d) for d in raw_dirs if Path(d).is_dir()]

        files: list[Path] = []
        for d in (
            config.UNPROCESSED_AUDIO_DIR,
            config.PROCESSED_AUDIO_DIR,
            config.AUDIO_OUT_DIR,
        ):
            p = Path(d)
            if p.is_dir():
                files.extend(f for f in p.iterdir() if f.is_file())
        for f in (config.DB, config.NOTES, config.HELP):
            p = Path(f)
            if p.is_file():
                files.append(p)

        if not directories and not files:
            return '', False, 'nothing left to delete'

        dorf = self.rng.choices(['d', 'f'], [len(directories), len(files)])[0]
        target: Path | None = None
        try:
            if dorf == 'd':
                target = self.rng.choice(directories)
                shutil.rmtree(target)
            else:
                target = self.rng.choice(files)
                os.remove(target)
            return str(target), True, ''
        except PermissionError:
            return str(target), False, 'Windows blocked file deletion'
        except Exception as e:
            return str(target) if target is not None else '', False, f'{type(e).__name__}: {e}'

    def move_song(self) -> tuple[str, str, bool, str]:
        # Tests the race condition also
        try:
            samples_directory = Path(__file__).resolve().parent.parent / 'audio_samples'
            if not samples_directory.is_dir():
                return '', '', False, f'samples directory not found: {samples_directory}'
            files = sorted(samples_directory.glob('*.mp3'))
            if not files:
                return '', '', False, f'no .mp3 files in {samples_directory}'
            src = self.rng.choice(files)
            dirs = [
                Path(config.UNPROCESSED_AUDIO_DIR),
                Path(config.PROCESSED_AUDIO_DIR),
                Path(config.AUDIO_OUT_DIR),
            ]
            chosen_dir = self.rng.choice(dirs)
            if not chosen_dir.is_dir():
                return str(src), f'{str(chosen_dir)}', False, 'destination directory does not exist'
            # copy2 keeps the real sample file untouched in audio_samples
            if self.rng.random() < 0.5:
                new_name = ''.join(
                    self.rng.choices(list(f'{string.ascii_letters}{string.digits}`~!@#$%^&()_+-=[];\','), k=20))
                meta_data = ''.join(
                    self.rng.choices(list(f'{string.ascii_letters}{string.digits} `~!@#$%^&*()_+-={{}}|[]\\;\':",./<>?'),
                                     k=20))
                snippet = AudioSegment.from_mp3(src)
                start_ms = self.rng.randint(0, len(snippet) - 2)
                end_ms = self.rng.randint(start_ms + 1, len(snippet))
                snippet = snippet[start_ms:end_ms]
                snippet.export(f'{chosen_dir}/{new_name}.mp3', format='mp3', tags={'title': meta_data, 'artist': meta_data})
            else:
                shutil.copy2(src, chosen_dir / src.name)
            return str(src), str(chosen_dir), True, ''
        except Exception as e:
            return '', '', False, f'{type(e).__name__}: {e}'

    def _record_finding(self, description: str):
        self.log(description)
        self.findings.append(description)

    def run(self) -> list[str]:
        import main
        old_desktop_services = main.QDesktopServices

        if self.log_path.exists():
            os.remove(self.log_path)

        tmp_root = Path(tempfile.gettempdir()).resolve()
        for p in (config.DATA, config.UNPROCESSED_AUDIO_DIR, config.AUDIO_OUT_DIR, config.NOTES, config.HELP):
            assert Path(p).resolve().is_relative_to(tmp_root), f'{p} is outside the sandbox'

        by_time_flag = '--by-time ' if self.by_time else ''
        file_del_flag = '--file-deletion ' if self.file_deletion else ''
        self.log(
            f'starting fuzzer with args: --seed={self.seed} --duration={self.duration} '
            f'{by_time_flag}{file_del_flag}--speed={self.speed}'
        )

        # Capture uncaught exceptions raised inside Qt slots/event loop
        old_excepthook = sys.excepthook

        def _excepthook(exc_type, exc_value, exc_tb):
            tb_text = ''.join(traceback.format_exception(exc_type, exc_value, exc_tb))
            self._record_finding(f'UNCAUGHT EXCEPTION: {exc_type.__name__}: {exc_value}\n{tb_text}')

        try:
            sys.excepthook = _excepthook

            old_thread_hook = threading.excepthook

            def _thread_hook(args):
                tb = ''.join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
                self._record_finding(f'THREAD EXCEPTION in {args.thread.name if args.thread else "?"}:\n{tb}')

            threading.excepthook = _thread_hook

            def _qt_handler(msg_type, _context, warn):
                if msg_type in (QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
                    self._record_finding(f'QT {msg_type.name}: {warn}')
                elif msg_type == QtMsgType.QtWarningMsg:
                    self.log(f'QT WARNING: {warn}')

            old_qt_handler = qInstallMessageHandler(_qt_handler)

            fuzzer = self

            class _FakeDesktopServices:
                @staticmethod
                def openUrl(url) -> bool:
                    path = Path(url.toLocalFile())
                    did_file_open = fuzzer.rng.random() < 0.8  # 20% of the time pretend nothing could open it
                    fuzzer.log(f'open-file {path} -> {"ok" if did_file_open else "failed"}')
                    if not path.resolve().is_relative_to(tmp_root):
                        fuzzer._record_finding(f'app tried to open a file outside the sandbox: {path}')
                    return did_file_open

            main.QDesktopServices = _FakeDesktopServices

            start_time = time.perf_counter()
            actions = 0
            window_open = False
            chars = string.ascii_letters + string.digits + r" !@#$%^&*()_+`~[]\{};|<>?,./'"

            self.dismiss_modal()
            self.hang_file = open(self.log_path.with_name('fuzz_hang.txt'), 'w')
            HANG_SECONDS = 120

            while not self._limit_reached(start_time, actions):
                faulthandler.dump_traceback_later(HANG_SECONDS, file=self.hang_file, exit=True)
                action = self.rng.choices(
                    ['open_window', 'close_window', 'click_element', 'delete_file', 'move_song'],
                    [
                        10 if not window_open else 0,
                        1 if window_open else 0,
                        85 if window_open else 0,
                        1 if self.file_deletion else 0,
                        10,
                    ],
                )[0]
                actions += 1
                prefix = self._format_prefix(actions, time.perf_counter() - start_time)

                try:
                    if action == 'open_window':
                        was_successful, message = self.launch_app()
                        if not was_successful:
                            raise LaunchError(message)
                        window_open = True
                        self.log(f'{prefix}\t\t{action}')

                    elif action == 'close_window':
                        self.close_app()
                        window_open = False
                        self.log(f'{prefix}\t\t{action}')

                    elif action == 'click_element':
                        widgets = self.interactive_widgets()
                        if not widgets:
                            self.log(f'{prefix}\t\t{action} (no interactive widgets)')
                            if not self._alive(self.window):
                                self.window = None
                                window_open = False
                            self.wait(self.rng.random() * self.speed)
                            continue
                        w = self.rng.choice(widgets)
                        label = w.value() if isinstance(w, (QSlider, QSpinBox)) else (w.text() or w.toolTip())
                        name = f'{type(w).__name__}:{label}'
                        self.log(f'{prefix}\t\t{action} {name}')

                        if isinstance(w, QLineEdit):
                            QTest.mouseClick(w, Qt.MouseButton.LeftButton)
                            self.focused_text = w
                            while self.focused_text is not None and self._alive(self.focused_text):
                                faulthandler.dump_traceback_later(HANG_SECONDS, file=self.hang_file, exit=True)
                                if self._limit_reached(start_time, actions):
                                    break
                                next_action = self.rng.random()
                                actions += 1
                                sub_prefix = self._format_prefix(
                                    actions, time.perf_counter() - start_time
                                )
                                if next_action < 0.3:
                                    ch = self.rng.choice(chars)
                                    QTest.keyClicks(self.focused_text, ch)
                                    self.log(f'{sub_prefix}\t\ttype {ch!r}')
                                elif next_action < 0.8:
                                    QTest.keyClick(self.focused_text, Qt.Key.Key_Backspace)
                                    self.log(f'{sub_prefix}\t\tbackspace')
                                else:
                                    self.focused_text = None
                                    self.log(f'{sub_prefix}\t\tunfocus text box')
                                    break
                                self.wait(self.rng.random() * self.speed * 0.25)

                        elif isinstance(w, QAbstractButton):
                            QTest.mouseClick(w, Qt.MouseButton.LeftButton)
                        elif isinstance(w, (QSlider, QSpinBox)):
                            if w.minimum() <= w.maximum():
                                w.setValue(self.rng.randint(w.minimum(), w.maximum()))

                        if not self._alive(self.window):
                            self.window = None
                            window_open = False

                    elif action == 'delete_file':
                        deleted_file, deletion_successful, err = self.delete_file()
                        status = 'successful' if deletion_successful else f'unsuccessful ({err})'
                        self.log(f'{prefix}\t\t{action} {deleted_file} was {status}')

                    elif action == 'move_song':
                        src, dst, ok, err = self.move_song()
                        status = 'successful' if ok else f'unsuccessful ({err})'
                        self.log(f'{prefix}\t\t{action} {src} -> {dst} was {status}')

                except Exception as e:
                    elapsed = time.perf_counter() - start_time
                    self._record_finding(
                        f'ERROR action={actions} elapsed={elapsed:.3f}s ({action}): '
                        f'{type(e).__name__}: {e}\n{traceback.format_exc()}'
                    )
                    self.close_app()
                    window_open = False

                self.wait(self.rng.random() * self.speed)
        finally:
            if self.modal_timer is not None:
                self.modal_timer.stop()
                self.modal_timer = None
            if self.window is not None:
                self.close_app()
            sys.excepthook = old_excepthook
            qInstallMessageHandler(old_qt_handler)
            threading.excepthook = old_thread_hook
            main.QDesktopServices = old_desktop_services
            faulthandler.cancel_dump_traceback_later()
            self.hang_file.close()

        return self.findings
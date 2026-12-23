import os
import shutil
import sys
import sqlite3
import threading
from pathlib import Path

import mutagen.mp3
from mutagen.mp3 import MP3

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QSlider, QSpinBox, QCheckBox, QFrame,
    QTableWidget, QTableWidgetItem, QHeaderView, QLineEdit,
    QMessageBox, QSizePolicy, QAbstractItemView, QToolButton
)
from PyQt6.QtCore import Qt, QTimer, QSize, pyqtSignal, QUrl
from PyQt6.QtGui import QPainter, QColor, QFont, QPen, QIcon, QDesktopServices

import pygame

from src import validate_db, audio_processing, config, playlist_funcs, operations


# ---------------------------------------------------------------------------
# Custom progress-bar widget (read-only, purely visual)
# ---------------------------------------------------------------------------

class SongProgressBar(QWidget):
    """Horizontal progress bar that shows song playback position.
    Non-interactive — the user cannot drag or click it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._progress = 0.0          # 0.0 -> 1.0
        self.setFixedHeight(22)
        self.setMinimumWidth(120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_progress(self, value: float) -> None:
        self._progress = max(0.0, min(1.0, float(value)))
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        cy = h // 2          # vertical centre

        # ── track background ─────────────────────────────────────────
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(195, 195, 195))
        painter.drawRoundedRect(0, cy - 3, w, 6, 3, 3)

        # ── filled portion ────────────────────────────────────────────
        filled_w = int(w * self._progress)
        if filled_w > 0:
            painter.setBrush(QColor(100, 100, 100))
            painter.drawRoundedRect(0, cy - 3, filled_w, 6, 3, 3)

        # ── handle (circle at current position) ───────────────────────
        cx = int(w * self._progress)
        r = 7
        painter.setBrush(QColor(60, 60, 60))
        painter.drawEllipse(cx - r, cy - r, r * 2, r * 2)


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------

class MP3PlayerWindow(QMainWindow):
    _processing_update = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("MP3 Player")
        self.setMinimumSize(940, 700)

        # State
        self._selected_song_id: int | None = None
        self._selected_title: str = ""
        self._selected_artist: str = ""
        self._playlist_thread: threading.Thread | None = None
        self._song_length: float = 0.0
        self._last_song_info = None
        self._conn: sqlite3.Connection | None = None

        self._build_ui()
        self._init_db()
        self._start_timers()

        self._closing = threading.Event()

    # ------------------------------------------------------------------ #
    #  Initialisation                                                    #
    # ------------------------------------------------------------------ #

    def _init_db(self) -> None:
        """Open the database, process any new audio files, populate song list."""
        db_path = config.DB
        self._conn = validate_db.get_connection(db_path)
        self._reload_songs()

        self.lbl_status.setText("Checking for new files to process…")

        self._processing_update.connect(self._on_processing_update)
        t = threading.Thread(target=self._process_audio_files, daemon=True)
        t.start()

    def _process_audio_files(self):
        """Runs in a background thread. Emits a signal after each file."""
        thread_conn = sqlite3.connect(config.DB)
        found_any = False
        try:
            for audio_file in config.UNPROCESSED_AUDIO_DIR.iterdir():
                if self._closing.is_set():
                    break
                if audio_file.is_file() and audio_file.suffix == ".mp3":
                    found_any = True
                    try:
                        if MP3(audio_file).info.length < 1:
                            self._processing_update.emit(f'{Path(audio_file).name} is too short. Audio files must be a minimum of 1 second.')
                            operations.move_song_out(audio_file)
                            continue
                        result = audio_processing.process_audio(audio_file, thread_conn)
                        self._processing_update.emit(result[1])  # thread-safe
                    except Exception as e:
                        operations.move_song_out(audio_file)
                        self._processing_update.emit(f'{audio_file.name} is corrupted and has been moved out (not processed)')
            if not found_any:
                self._processing_update.emit("")
        finally:
            thread_conn.close()

    def _on_processing_update(self, message: str) -> None:
        """Slot — always called on the main thread by Qt's signal machinery."""
        if self._closing.is_set():
            return
        if message:
            self.lbl_status.setText(message)
        else:
            self.lbl_status.setText("")
        self._reload_songs()

    def _start_timers(self) -> None:
        # Progress bar — fires every 500 ms
        self._progress_timer = QTimer(self)
        self._progress_timer.timeout.connect(self._tick_progress)
        self._progress_timer.start(500)

        # Now-playing label — fires every 500 ms
        self._song_info_timer = QTimer(self)
        self._song_info_timer.timeout.connect(self._check_current_song)
        self._song_info_timer.start(500)

        # Playlist panel — fires every 1 000 ms
        self._playlist_timer = QTimer(self)
        self._playlist_timer.timeout.connect(self._refresh_playlist_panel)
        self._playlist_timer.start(1000)

    # ------------------------------------------------------------------ #
    #  UI construction                                                   #
    # ------------------------------------------------------------------ #

    def _build_ui(self) -> None:
        root_widget = QWidget()
        self.setCentralWidget(root_widget)
        root = QVBoxLayout(root_widget)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # ── Row 0: notes / help icons ─────────────────────────────────
        root.addLayout(self._build_icon_bar())

        # ── Row 1: playback (left) + playlist panel (right) ──────────
        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        top_row.addWidget(self._build_playback_panel(), stretch=3)
        top_row.addWidget(self._build_playlist_panel(), stretch=2)
        root.addLayout(top_row)

        # ── Row 2: settings (selected track, similarity, Go!) ─────────
        root.addWidget(self._build_settings_panel())

        # ── Row 3: song selector (full width, scrollable) ─────────────
        root.addWidget(self._build_song_selector(), stretch=1)

    # ── Icon bar (notes + help) ────────────────────────────────────── #

    def _build_icon_bar(self) -> QHBoxLayout:
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(4)

        btn_notes = self._make_icon_button(
            config.ASSETS_DIR / "pencil.png", "MP3 notes", self._open_notes
        )
        btn_help = self._make_icon_button(
            config.ASSETS_DIR / "question_mark.png", "Application Help", self._open_help
        )
        bar.addWidget(btn_notes)
        bar.addWidget(btn_help)
        bar.addStretch()
        return bar

    @staticmethod
    def _make_icon_button(icon_path: Path, tooltip: str, slot) -> QToolButton:
        btn = QToolButton()
        btn.setIcon(QIcon(str(icon_path)))
        btn.setIconSize(QSize(16, 16))
        btn.setToolTip(tooltip)
        btn.setAutoRaise(True)  # flat until hovered
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(slot)
        return btn

    def _open_notes(self) -> None:
        """Open my_notes.txt in the user's default text editor."""
        try:
            config.NOTES.touch(exist_ok=True)  # create it if it doesn't exist yet
        except OSError as e:
            QMessageBox.warning(self, "Notes", f"Could not create the notes file:\n{e}")
            return
        self._open_with_default_app(config.NOTES, "notes")

    def _open_help(self) -> None:
        """Open MP3_help.pdf in the user's default PDF viewer."""
        if not config.HELP.is_file():
            QMessageBox.warning(self, "Help", f"Help file not found:\n{config.HELP}")
            return
        self._open_with_default_app(config.HELP, "help")

    def _open_with_default_app(self, path: Path, what: str) -> None:
        # QDesktopServices hands the file to the OS's registered handler
        # (Windows/macOS/Linux), so no platform-specific code is needed.
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            QMessageBox.warning(
                self, "Cannot Open",
                f"No default application could open the {what} file:\n{path}",
            )

    # ── Playback panel ─────────────────────────────────────────────── #

    def _build_playback_panel(self) -> QFrame:
        frame = QFrame()
        frame.setFrameShape(QFrame.Shape.StyledPanel)
        frame.setFrameShadow(QFrame.Shadow.Raised)
        layout = QVBoxLayout(frame)
        layout.setSpacing(8)
        layout.setContentsMargins(16, 14, 16, 14)

        # Now-playing text
        self.lbl_now_playing = QLabel("Currently Playing: —")
        self.lbl_now_playing.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_now_playing.setWordWrap(True)
        font = self.lbl_now_playing.font()
        font.setPointSize(10)
        self.lbl_now_playing.setFont(font)
        layout.addWidget(self.lbl_now_playing)

        layout.addSpacing(4)

        # Progress bar (custom, non-interactive)
        self.progress_bar = SongProgressBar()
        layout.addWidget(self.progress_bar)

        # Elapsed / total time
        self.lbl_time = QLabel("0:00 / 0:00")
        self.lbl_time.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.lbl_time)

        layout.addSpacing(4)

        # Transport buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(0)
        btn_row.addStretch()

        # ◀◀◀ Previous
        self.btn_prev = QPushButton("◀◀◀")
        self.btn_prev.setFixedSize(90, 42)
        self.btn_prev.setStyleSheet(_RECT_BTN_STYLE)
        self.btn_prev.clicked.connect(playlist_funcs.play_previous)
        btn_row.addWidget(self.btn_prev)

        btn_row.addSpacing(16)

        # ▶/⏸  Play / Pause (large circle)
        self.btn_play_pause = QPushButton("⏯")
        self.btn_play_pause.setFixedSize(76, 76)
        self.btn_play_pause.setStyleSheet(_CIRCLE_BTN_STYLE)
        self.btn_play_pause.clicked.connect(playlist_funcs.pause_or_play)
        btn_row.addWidget(self.btn_play_pause)

        btn_row.addSpacing(16)

        # ▶▶▶ Next
        self.btn_next = QPushButton("▶▶▶")
        self.btn_next.setFixedSize(90, 42)
        self.btn_next.setStyleSheet(_RECT_BTN_STYLE)
        self.btn_next.clicked.connect(playlist_funcs.skip_song)
        btn_row.addWidget(self.btn_next)

        btn_row.addStretch()
        layout.addLayout(btn_row)

        return frame

    # ── Playlist panel ─────────────────────────────────────────────── #

    def _build_playlist_panel(self) -> QFrame:
        frame = QFrame()
        frame.setFrameShape(QFrame.Shape.Box)
        frame.setLineWidth(2)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(0)

        self.tbl_playlist = QTableWidget(0, 2)
        self.tbl_playlist.setHorizontalHeaderLabels(["This Playlist", "Similarity"])
        hdr = self.tbl_playlist.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_playlist.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_playlist.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.tbl_playlist.setWordWrap(True)
        self.tbl_playlist.verticalHeader().setVisible(False)
        self.tbl_playlist.setShowGrid(True)
        self.tbl_playlist.setAlternatingRowColors(False)
        layout.addWidget(self.tbl_playlist)

        return frame

    # ── Settings panel ─────────────────────────────────────────────── #

    def _build_settings_panel(self) -> QFrame:
        frame = QFrame()
        frame.setFrameShape(QFrame.Shape.StyledPanel)
        outer = QVBoxLayout(frame)
        outer.setSpacing(6)
        outer.setContentsMargins(12, 10, 12, 10)

        # Row 1 ── selected track label  +  shuffle checkbox ──────────
        row1 = QHBoxLayout()
        self.lbl_selected = QLabel("Selected Track: —")
        self.lbl_selected.setWordWrap(True)
        row1.addWidget(self.lbl_selected, stretch=1)
        row1.addSpacing(20)
        row1.addWidget(QLabel("Shuffle:"))
        self.chk_shuffle = QCheckBox()
        row1.addWidget(self.chk_shuffle)
        outer.addLayout(row1)

        # Row 2 ── similarity label + spinbox ─────────────────────────
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Similarity:"))
        self.spn_similarity = QSpinBox()
        self.spn_similarity.setRange(-9999, -1)   # accepts any negative integer
        self.spn_similarity.setValue(-120)
        self.spn_similarity.setFixedWidth(85)
        row2.addWidget(self.spn_similarity)
        row2.addStretch()
        outer.addLayout(row2)

        # Row 3 ── slider  +  Go! button ──────────────────────────────
        row3 = QHBoxLayout()
        row3.setSpacing(12)

        # Slider + tick labels packaged together
        slider_block = QWidget()
        sv = QVBoxLayout(slider_block)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(2)

        self.sld_similarity = QSlider(Qt.Orientation.Horizontal)
        # Internal range 50–200; displayed value = -slider_value
        self.sld_similarity.setRange(50, 200)
        self.sld_similarity.setValue(120)
        self.sld_similarity.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.sld_similarity.setTickInterval(50)
        sv.addWidget(self.sld_similarity)

        # Tick labels: -50 Identical | -100 Similar | -150 Variety | -200 Diverse
        tick_row = QHBoxLayout()
        tick_row.setContentsMargins(0, 0, 0, 0)
        tick_data = [("-50", "Identical"), ("-100", "Similar"),
                     ("-150", "Variety"),  ("-200", "Diverse")]
        for i, (val, name) in enumerate(tick_data):
            lbl = QLabel(f"{val}\n{name}")
            lbl.setStyleSheet("font-size: 8pt;")
            if i == 0:
                lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            elif i == len(tick_data) - 1:
                lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
            else:
                lbl.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            tick_row.addWidget(lbl)
        sv.addLayout(tick_row)

        row3.addWidget(slider_block, stretch=1)

        # Go! button
        self.btn_go = QPushButton("Go!")
        self.btn_go.setFixedSize(64, 52)
        self.btn_go.setStyleSheet(_GO_BTN_STYLE)
        self.btn_go.clicked.connect(self._on_go)
        row3.addWidget(self.btn_go)

        outer.addLayout(row3)

        # Wire slider ↔ spinbox (bidirectional, clamped)
        self.sld_similarity.valueChanged.connect(self._slider_to_spinbox)
        self.spn_similarity.valueChanged.connect(self._spinbox_to_slider)

        return frame

    def _slider_to_spinbox(self, value: int) -> None:
        """Slider moved → update spinbox (blocks re-entry)."""
        self.spn_similarity.blockSignals(True)
        self.spn_similarity.setValue(-value)
        self.spn_similarity.blockSignals(False)

    def _spinbox_to_slider(self, value: int) -> None:
        """Spinbox changed → update slider, clamping to valid range."""
        # clamp: if value > -50 → slider pin at 50; if value < -200 → pin at 200
        slider_val = max(50, min(200, -value))
        self.sld_similarity.blockSignals(True)
        self.sld_similarity.setValue(slider_val)
        self.sld_similarity.blockSignals(False)

    # ── Song selector ──────────────────────────────────────────────── #

    def _build_song_selector(self) -> QFrame:
        frame = QFrame()
        frame.setFrameShape(QFrame.Shape.StyledPanel)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)

        self.lbl_status = QLabel("")
        self.lbl_status.setStyleSheet("color: #888; font-style: italic; font-size: 8pt;")
        layout.addWidget(self.lbl_status)

        # Filter header row — mirrors the four columns of the table below
        header_row = QHBoxLayout()
        header_row.setSpacing(6)

        select_lbl = QLabel("Select")
        select_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        select_lbl.setFixedWidth(54)
        header_row.addWidget(select_lbl)

        header_row.addWidget(QLabel("Title:"))
        self.txt_title_filter = QLineEdit()
        self.txt_title_filter.setPlaceholderText("Filter by title…")
        self.txt_title_filter.setMaxLength(250)
        self.txt_title_filter.textChanged.connect(self._reload_songs)
        header_row.addWidget(self.txt_title_filter, stretch=2)

        header_row.addSpacing(14)

        header_row.addWidget(QLabel("Artist:"))
        self.txt_artist_filter = QLineEdit()
        self.txt_artist_filter.setPlaceholderText("Filter by artist…")
        self.txt_artist_filter.setMaxLength(250)
        self.txt_artist_filter.textChanged.connect(self._reload_songs)
        header_row.addWidget(self.txt_artist_filter, stretch=1)

        header_row.addSpacing(6)
        delete_lbl = QLabel("Delete")
        delete_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        delete_lbl.setFixedWidth(54)
        header_row.addWidget(delete_lbl)

        layout.addLayout(header_row)

        # Song table — columns: Select | Title | Artist | Delete
        self.tbl_songs = QTableWidget(0, 4)
        self.tbl_songs.horizontalHeader().setVisible(False)   # filters above serve as header
        vh = self.tbl_songs.horizontalHeader()
        vh.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        vh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        vh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        vh.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.tbl_songs.setColumnWidth(0, 54)
        self.tbl_songs.setColumnWidth(3, 54)
        self.tbl_songs.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_songs.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.tbl_songs.verticalHeader().setVisible(False)
        self.tbl_songs.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.tbl_songs.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tbl_songs.setAlternatingRowColors(True)
        layout.addWidget(self.tbl_songs)

        return frame

    # ------------------------------------------------------------------ #
    #  Data methods                                                        #
    # ------------------------------------------------------------------ #

    def _reload_songs(self) -> None:
        """Query the database with current filter values and repopulate the table."""
        if not self._conn:
            return

        title_text  = getattr(self, "txt_title_filter",  None)
        artist_text = getattr(self, "txt_artist_filter", None)
        title_q  = title_text.text()  if title_text  else ""
        artist_q = artist_text.text() if artist_text else ""

        try:
            cur = self._conn.cursor()
            rows = cur.execute(
                "SELECT id, title, artist FROM tracks "
                "WHERE title LIKE ? AND artist LIKE ?",
                (f"%{title_q}%", f"%{artist_q}%"),
            ).fetchall()
        except sqlite3.ProgrammingError:
            return None

        self.tbl_songs.setRowCount(0)
        for song_id, title, artist in rows:
            r = self.tbl_songs.rowCount()
            self.tbl_songs.insertRow(r)

            # Select button (cyan +)
            btn_sel = QPushButton("+")
            btn_sel.setStyleSheet(_SEL_BTN_STYLE)
            btn_sel.setToolTip("Select as playlist seed")
            btn_sel.clicked.connect(
                lambda _checked, sid=song_id, t=title, a=artist:
                    self._select_song(sid, t, a)
            )
            self.tbl_songs.setCellWidget(r, 0, btn_sel)

            title_item = QTableWidgetItem(title  or "")
            title_item.setFlags(title_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.tbl_songs.setItem(r, 1, title_item)

            artist_item = QTableWidgetItem(artist or "")
            artist_item.setFlags(artist_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.tbl_songs.setItem(r, 2, artist_item)

            # Delete button (red ✕)
            btn_del = QPushButton("✕")
            btn_del.setStyleSheet(_DEL_BTN_STYLE)
            btn_del.setToolTip("Delete from database")
            btn_del.clicked.connect(
                lambda _checked, sid=song_id: self._delete_song(sid)
            )
            self.tbl_songs.setCellWidget(r, 3, btn_del)

    def _select_song(self, song_id: int, title: str, artist: str) -> None:
        self._selected_song_id  = song_id
        self._selected_title    = title
        self._selected_artist   = artist
        self.lbl_selected.setText(f"Selected Track: {title}, by {artist}")

    def _delete_song(self, song_id: int) -> None:
        """
        Check if the current song id matches the song being deleted, if so, do not delete
        Open confirmation window
        Attempt to move song to the out dir then delete from database
        """
        current_info = playlist_funcs.current_song_info
        if current_info is not None and song_id == current_info[0]:
            QMessageBox.warning(
                self, "Cannot Delete",
                "This song is currently playing. Skip it or stop playback before deleting"
            )
            return
        ans = QMessageBox.question(
            self, "Delete Song",
            "Permanently delete this song from the database?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            row = self._conn.execute("SELECT path FROM tracks WHERE id = ?", (song_id,)).fetchone()
            if row:
                operations.move_song_out(config.PROCESSED_AUDIO_DIR / row[0])
            self._conn.execute("DELETE FROM tracks WHERE id = ?", (song_id,))
            self._conn.commit()
            self._reload_songs()
            if self._selected_song_id == song_id:
                self._selected_song_id = None
                self._selected_title = ""
                self._selected_artist = ""
                self.lbl_selected.setText("Selected Track: —")


    # ------------------------------------------------------------------ #
    #  Playback control                                                    #
    # ------------------------------------------------------------------ #

    def _on_go(self) -> None:
        if self._selected_song_id is None:
            QMessageBox.warning(
                self, "No Track Selected",
                "Please select a track from the list below before starting the playlist.",
            )
            return

        # Stop any currently running playlist thread
        if self._playlist_thread and self._playlist_thread.is_alive():
            playlist_funcs.stop_playback()
            self._playlist_thread.join(timeout=3)

        similarity = self.spn_similarity.value()     # raw value from box (any negative int)
        shuffle    = self.chk_shuffle.isChecked()

        self._playlist_thread = threading.Thread(
            target=playlist_funcs.start_playlist,
            args=(self._selected_song_id, similarity),
            kwargs={"shuffle": shuffle},
            daemon=True,
        )
        self._playlist_thread.start()

    # ------------------------------------------------------------------ #
    #  Timer callbacks                                                     #
    # ------------------------------------------------------------------ #

    def _tick_progress(self) -> None:
        """Update the visual progress bar and time label every 500 ms."""
        if not pygame.mixer.get_init():
            return
        pos_ms = pygame.mixer.music.get_pos()
        if pos_ms < 0 or self._song_length <= 0:
            return
        elapsed = pos_ms / 1000.0
        self.progress_bar.set_progress(elapsed / self._song_length)
        self.lbl_time.setText(
            f"{_fmt_time(elapsed)} / {_fmt_time(self._song_length)}"
        )

    def _check_current_song(self) -> None:
        """Detect when playlist_funcs has moved to a new song and update the label."""
        info = getattr(playlist_funcs, "current_song_info", None)
        if info and info != self._last_song_info:
            self._last_song_info = info
            _id, title, artist, length = info
            self.lbl_now_playing.setText(f"Currently Playing: {title}, by {artist}")
            self._song_length = length
            self.progress_bar.set_progress(0.0)

    def _refresh_playlist_panel(self) -> None:
        """Repopulate the right-hand playlist panel from playlist_funcs.playlist."""
        playlist = playlist_funcs.playlist   # list[((id, title, artist, album, path), score)]
        self.tbl_playlist.setRowCount(0)
        for song_tuple, score in playlist:
            _id, title, artist, _album, _path = song_tuple
            r = self.tbl_playlist.rowCount()
            self.tbl_playlist.insertRow(r)

            title_item = QTableWidgetItem(title or "")
            title_item.setFlags(title_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            title_item.setTextAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            )
            self.tbl_playlist.setItem(r, 0, title_item)

            score_item = QTableWidgetItem(f"{score:.1f}")
            score_item.setFlags(score_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            score_item.setTextAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            self.tbl_playlist.setItem(r, 1, score_item)

        self.tbl_playlist.resizeRowsToContents()

    # ------------------------------------------------------------------ #
    #  Window lifecycle                                                    #
    # ------------------------------------------------------------------ #

    def closeEvent(self, event) -> None:
        self._closing.set()
        if self._playlist_thread and self._playlist_thread.is_alive():
            playlist_funcs.stop_playback()
        if self._conn:
            self._conn.close()
        event.accept()


# ---------------------------------------------------------------------------
# Stylesheet constants
# ---------------------------------------------------------------------------

_RECT_BTN_STYLE = """
QPushButton {
    background-color: #d0d0d0;
    border: 2px solid #999;
    border-radius: 4px;
    font-size: 11pt;
    font-weight: bold;
    padding: 2px 6px;
}
QPushButton:hover   { background-color: #bbbbbb; }
QPushButton:pressed { background-color: #999999; }
"""

_CIRCLE_BTN_STYLE = """
QPushButton {
    border-radius: 38px;
    background-color: #c0c0c0;
    border: 2px solid #888;
    font-size: 20pt;
}
QPushButton:hover   { background-color: #aaaaaa; }
QPushButton:pressed { background-color: #888888; }
"""

_GO_BTN_STYLE = """
QPushButton {
    background-color: #e8e8e8;
    border: 2px solid #888;
    border-radius: 4px;
    font-size: 13pt;
    font-weight: bold;
}
QPushButton:hover   { background-color: #d0d0d0; }
QPushButton:pressed { background-color: #aaaaaa; }
"""

_SEL_BTN_STYLE = """
QPushButton {
    background-color: #5b9bd5;
    color: white;
    border: 1px solid #3a7fc1;
    border-radius: 2px;
    font-size: 13pt;
    font-weight: bold;
}
QPushButton:hover   { background-color: #3a7fc1; }
QPushButton:pressed { background-color: #2a5fa0; }
"""

_DEL_BTN_STYLE = """
QPushButton {
    background-color: #cc3333;
    color: white;
    border: 1px solid #992222;
    border-radius: 2px;
    font-size: 10pt;
    font-weight: bold;
}
QPushButton:hover   { background-color: #ee4444; }
QPushButton:pressed { background-color: #aa2222; }
"""


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _fmt_time(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 60}:{s % 60:02d}"


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    operations.ensure_dirs()
    app = QApplication(sys.argv)
    window = MP3PlayerWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()


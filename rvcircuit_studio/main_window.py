# Copyright 2026 Armstrong Subero
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

from .common import *
from PySide6.QtCore import QModelIndex
from .filesystem import (CustomFileSystemModel, WorkspaceFilterProxy, name_problem,
                         files_to_mime, files_from_mime, paste_items)
from .toolbar import ToolbarManager
from .snippets import SnippetManager
from .editor_ui import EditorWidget
from .findreplace import FindReplaceWidget
from .file_watch import disk_stamp
from .circuitpython_mode import (BoardWatcher, BoardStatus, safe_write, save_to_board,
                                 detect_circuitpy, read_boot_out, check_cp_version_async,
                                 is_baochip)
from .repl_widget import REPLWidget
from .settings import SettingsDialog
from .plotter import SerialPlotter
from .debugger_panel import DebuggerPanel

_CP_STARTER_TEMPLATE = """# code.py, CircuitPython starter
# RV Circuit Studio

import board
import digitalio
import time

led = digitalio.DigitalInOut(board.LED)
led.direction = digitalio.Direction.OUTPUT

while True:
    led.value = True
    time.sleep(0.5)
    led.value = False
    time.sleep(0.5)
"""


def _is_under(path: str, root: str) -> bool:
    """True when path is root or inside it."""
    p = os.path.normcase(os.path.abspath(path))
    r = os.path.normcase(os.path.abspath(root)).rstrip(os.sep)
    return p == r or p.startswith(r + os.sep)


def _strip_dirty(title: str) -> str:
    """Remove the trailing " *" dirty marker."""
    return title[:-2] if title.endswith(" *") else title


class CircuitStudioEditor(QWidget):
    """Main editor widget for RV Circuit Studio."""

    _autoinstall_done = Signal(object, object)  # installed, skipped
    _cp_update_found = Signal(str, str, str)    # board_ver, latest_ver, url

    def __init__(self, window: QMainWindow, project_dir=None):
        super().__init__()
        self.window = window
        self.current_project_directory = project_dir
        self._board_drive = None
        self._repl_port   = None
        self._repl_running = False
        self._manual_port = None
        self._saving_for_run = False
        self._autoinstall_done.connect(self._on_autoinstall_done)
        self._cp_update_found.connect(self._on_cp_update_found)

        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)

        self.toolbar_manager = ToolbarManager(self, self, self.window)
        self.main_layout.addWidget(self.toolbar_manager.get_toolbar())
        self.main_layout.addWidget(self.toolbar_manager.get_accent_line())

        self._build_board_status_bar()

        self._debug_bar = self._build_debug_bar()
        self._debug_bar.setVisible(False)
        self.main_layout.addWidget(self._debug_bar)

        self.main_splitter    = QSplitter(Qt.Orientation.Vertical)
        self.central_splitter = QSplitter(Qt.Orientation.Horizontal)

        self.snippets_window_top    = QWidget()
        self.snippets_window_bottom = QWidget()
        self.snippets_splitter      = QSplitter(Qt.Orientation.Vertical)

        self.fileSystemModel = CustomFileSystemModel()
        self.fileSystemModel.setFilter(QDir.Filter.NoDotAndDotDot | QDir.Filter.AllEntries)

        self.proxyModel = WorkspaceFilterProxy()
        self.proxyModel.setSourceModel(self.fileSystemModel)

        self.fileView = QTreeView(self.snippets_window_top)
        self.fileView.setModel(self.proxyModel)
        self.fileView.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.fileView.customContextMenuRequested.connect(self.show_context_menu)
        self.fileView.setRootIsDecorated(True)
        self.fileView.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._build_tree_actions()
        _init_root = self.current_project_directory
        if not _init_root or not os.path.isdir(_init_root):
            _init_root = (
                os.path.join(os.path.expanduser("~"), "Documents")
                if os.path.isdir(os.path.join(os.path.expanduser("~"), "Documents"))
                else os.path.expanduser("~")
            )

        _src = self.fileSystemModel.setRootPath(_init_root)
        self.fileView.setRootIndex(self.proxyModel.mapFromSource(_src))

        for i in range(1, self.fileSystemModel.columnCount()):
            self.fileView.hideColumn(i)

        self.fileView.header().setStyleSheet(
            f"QHeaderView::section {{ background-color: {CS_BG_TOOLBAR}; color: {CS_TEXT}; }}"
        )

        top_layout = QVBoxLayout(self.snippets_window_top)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.addWidget(self.fileView)

        self.snippets_splitter.addWidget(self.snippets_window_top)
        self.snippets_splitter.addWidget(self.snippets_window_bottom)
        self.central_splitter.addWidget(self.snippets_splitter)
        self.fileView.doubleClicked.connect(self.open_file_from_tree)

        self.editor_tab_widget = QTabWidget(self)
        self.editor_tab_widget.setTabsClosable(True)
        self.editor_tab_widget.tabCloseRequested.connect(self.close_tab)
        self.central_splitter.addWidget(self.editor_tab_widget)

        self._debug_side_panel = QWidget()
        self._debug_side_panel.setMinimumWidth(280)
        self._debug_side_panel.setStyleSheet(f"background: {CS_BG_DEEP};")
        self._debug_side_panel.setVisible(False)
        self.central_splitter.addWidget(self._debug_side_panel)

        self.central_splitter.setSizes([220, 900, 0])

        self.snippet_manager = SnippetManager(self.snippets_window_bottom, self.editor_tab_widget)

        self.bottom_panel = QWidget()
        bottom_layout = QVBoxLayout(self.bottom_panel)
        bottom_layout.setContentsMargins(0, 0, 0, 0)
        bottom_layout.setSpacing(0)

        tab_bar = QWidget()
        tab_bar.setFixedHeight(32)
        tab_bar.setStyleSheet("background: #1e1e2e; border-top: 1px solid #3a3a5c;")
        tab_bar_layout = QHBoxLayout(tab_bar)
        tab_bar_layout.setContentsMargins(4, 0, 4, 0)
        tab_bar_layout.setSpacing(2)

        _btn_style_active = (
            f"QPushButton {{ background: {CS_ACCENT}; color: #fff; border: none; "
            "padding: 4px 14px; border-radius: 3px; font-weight: bold; }"
        )
        _btn_style_inactive = (
            "QPushButton { background: transparent; color: #aaa; border: none; "
            "padding: 4px 14px; border-radius: 3px; } "
            "QPushButton:hover { background: #2a2a4a; color: #fff; }"
        )

        self.repl_tab_btn    = QPushButton("REPL")
        self.plotter_tab_btn = QPushButton("Plotter")
        self.repl_tab_btn.setStyleSheet(_btn_style_active)
        self.plotter_tab_btn.setStyleSheet(_btn_style_inactive)
        self.repl_tab_btn.setCheckable(True)
        self.repl_tab_btn.setChecked(False)

        self.camera_tab_btn = QPushButton("Camera")
        self.camera_tab_btn.setStyleSheet(_btn_style_inactive)

        tab_bar_layout.addWidget(self.repl_tab_btn)
        tab_bar_layout.addWidget(self.plotter_tab_btn)
        tab_bar_layout.addWidget(self.camera_tab_btn)
        tab_bar_layout.addStretch()

        _btn_style_clear = (
            f"QPushButton {{ background: transparent; color: {CS_TEXT_MUTED}; "
            f"border: none; padding: 4px 10px; border-radius: 3px; font-size: {ui_pt(9)}; }}"
            f"QPushButton:hover {{ background: {CS_DANGER}; color: #fff; }}"
        )
        self.repl_clear_btn = QPushButton("✕ Clear")
        self.repl_clear_btn.setStyleSheet(_btn_style_clear)
        self.repl_clear_btn.setToolTip("Clear REPL output")
        self.repl_clear_btn.clicked.connect(self._on_repl_clear)
        tab_bar_layout.addWidget(self.repl_clear_btn)

        self.bottom_stack = QStackedWidget()
        self.repl_panel   = REPLWidget()
        self.plotter_panel = self._build_plotter_panel()
        self.bottom_stack.addWidget(self.repl_panel)      # index 0
        self.bottom_stack.addWidget(self.plotter_panel)   # index 1
        from .camera_panel import CameraPanel
        self.camera_panel = CameraPanel()
        self.bottom_stack.addWidget(self.camera_panel)    # index 2

        self.debugger_panel = DebuggerPanel(repl_widget=None, parent=self)
        self.debugger_panel.set_main_editor(self)
        self.debugger_panel.setVisible(False)

        _dsp_layout = QVBoxLayout(self._debug_side_panel)
        _dsp_layout.setContentsMargins(0, 0, 0, 0)
        _dsp_layout.setSpacing(0)
        _dsp_header = QLabel("  Advanced Debugger")
        _dsp_header.setFixedHeight(28)
        _dsp_header.setStyleSheet(
            f"background: {CS_BG_TOOLBAR}; color: {CS_ACCENT}; "
            f"font-weight: bold; font-size: 11px; border-bottom: 1px solid {CS_ACCENT_SOFT};"
        )
        _dsp_layout.addWidget(_dsp_header)
        self.debugger_panel._config_page.setParent(self._debug_side_panel)
        self.debugger_panel._config_page.setVisible(True)
        _dsp_layout.addWidget(self.debugger_panel._config_page)
        _watch_lbl = QLabel("  Watch Values:")
        _watch_lbl.setStyleSheet(
            f"color: {CS_ACCENT}; font-weight: bold; font-size: 11px; padding: 4px 0;")
        _dsp_layout.addWidget(_watch_lbl)
        self.debugger_panel._watch_display.setParent(self._debug_side_panel)
        self.debugger_panel._watch_display.setVisible(True)
        _dsp_layout.addWidget(self.debugger_panel._watch_display)

        bottom_layout.addWidget(tab_bar)
        bottom_layout.addWidget(self.bottom_stack)

        self.bottom_panel.setMinimumHeight(32)
        self.bottom_panel.setSizePolicy(QSizePolicy.Policy.Preferred,
                                        QSizePolicy.Policy.Preferred)

        self.repl_panel.data_received.connect(self._on_serial_data)
        self.repl_panel.data_received.connect(self.debugger_panel.feed_serial)
        self.debugger_panel.sig_session_ended.connect(self._teardown_debug_ui)
        self.debugger_panel.sig_status.connect(self._show_debug_status)

        self.repl_tab_btn.clicked.connect(self._on_repl_tab_clicked)
        self.plotter_tab_btn.clicked.connect(lambda: self._switch_bottom_tab(1))
        self.camera_tab_btn.clicked.connect(self._on_camera_tab_clicked)

        self.bottom_panel.setVisible(False)

        self.main_splitter.addWidget(self.central_splitter)
        self.main_splitter.addWidget(self.bottom_panel)
        self.main_splitter.setSizes([600, 250])
        self.main_splitter.setCollapsible(0, False)
        self.main_splitter.setCollapsible(1, False)

        self.main_layout.addWidget(self.main_splitter, 1)

        self.board_watcher = BoardWatcher(self)
        self.board_watcher.board_connected.connect(self._on_board_connected)
        self.board_watcher.board_disconnected.connect(self._on_board_disconnected)
        self.board_watcher.board_status_changed.connect(self._on_board_status_changed)
        self.board_watcher.start()

        # Ctrl+C is Copy, so Ctrl+. interrupts the board from anywhere.
        self._stop_shortcut = QShortcut(QKeySequence("Ctrl+."), self.window)
        self._stop_shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
        self._stop_shortcut.activated.connect(self._global_interrupt)

        from .file_watch import install_file_watch
        from .tab_menu import install_tab_menu
        from .shortcuts import install_shortcuts
        self._closed_files = []
        from . import completion
        completion.set_host(self)
        install_file_watch(self)
        install_tab_menu(self)
        install_shortcuts(self)

        self.toolbar_manager.initial_port_scan()
        self.repl_panel.raw_run_finished.connect(self._on_raw_run_finished)
        if self._board_cfg().get("manual_mode"):
            self.toolbar_manager.set_manual_checked(True)
            QTimer.singleShot(3000, self._restore_manual)

        if project_dir:
            self._open_project(project_dir)

        config = self._load_config()
        editor_fs = int(config.get("editor", {}).get("font_size", 10))
        self.apply_font_size_to_all_tabs(editor_fs)
        self.apply_editor_settings()
        ui_fs = int(config.get("ui", {}).get("font_size", 10))
        self.apply_ui_font_size(ui_fs)

    def _build_board_status_bar(self):
        self.board_status_widget = QWidget()
        self.board_status_widget.setFixedHeight(24)
        self.board_status_widget.setStyleSheet(
            f"background-color: {CS_BG_TOOLBAR}; border-bottom: 1px solid {CS_ACCENT_SOFT};"
        )
        row = QHBoxLayout(self.board_status_widget)
        row.setContentsMargins(8, 0, 8, 0)
        row.setSpacing(8)

        self.board_dot = QLabel("●")
        self.board_dot.setStyleSheet(f"color: {CS_DANGER}; font-size: 10px;")
        row.addWidget(self.board_dot)

        self.board_label = QLabel("No board connected")
        self.board_label.setStyleSheet(f"color: {CS_TEXT_MUTED}; font-size: {ui_pt(9)};")
        row.addWidget(self.board_label)

        row.addStretch()

        self.drive_label = QLabel("")
        self.drive_label.setStyleSheet(f"color: {CS_TEXT_MUTED}; font-size: {ui_pt(9)};")
        row.addWidget(self.drive_label)

        self.port_label = QLabel("")
        self.port_label.setStyleSheet(f"color: {CS_TEXT_MUTED}; font-size: {ui_pt(9)};")
        row.addWidget(self.port_label)

        self.main_layout.addWidget(self.board_status_widget)

    def _set_board_status_ui(self, status: str, drive: str = "", port: str = ""):
        if status == BoardStatus.CONNECTED:
            self.board_dot.setStyleSheet(f"color: {CS_SUCCESS}; font-size: 10px;")
            self.board_label.setText("Board connected")
            self.board_label.setStyleSheet(f"color: {CS_SUCCESS}; font-size: {ui_pt(9)};")
        elif status == BoardStatus.PARTIAL:
            self.board_dot.setStyleSheet(f"color: {CS_WARNING}; font-size: 10px;")
            self.board_label.setText("Drive found (no REPL)")
            self.board_label.setStyleSheet(f"color: {CS_WARNING}; font-size: {ui_pt(9)};")
        else:
            self.board_dot.setStyleSheet(f"color: {CS_DANGER}; font-size: 10px;")
            self.board_label.setText("No board connected")
            self.board_label.setStyleSheet(f"color: {CS_TEXT_MUTED}; font-size: {ui_pt(9)};")

        self.drive_label.setText(f"Drive: {drive}" if drive else "")
        self.port_label.setText(f"  Port: {port}" if port else "")

    def _on_board_connected(self, drive: str, port: str):
        if self._manual_port is not None or self.toolbar_manager.manual_checked():
            self._manual_port = None
            self.toolbar_manager.set_manual_checked(False)
            self._save_board_cfg(manual_mode=False)

        self._board_drive = drive
        self._repl_port   = port

        # Leftover debug copies crash the board on reload without the IDE.
        try:
            from .cp_debugger import cleanup_debug_files
            cleanup_debug_files(drive)
        except Exception:
            pass

        boot = read_boot_out(drive)
        self._cp_version  = boot.get("version", "9")
        self._cp_major    = boot.get("major") or "9"
        self._board_name  = boot.get("board", "")
        self._is_baochip  = is_baochip(boot)
        self._board_id    = boot.get("board_id") or None
        self.toolbar_manager.set_baochip_mode(self._is_baochip)

        if boot.get("version"):
            status_msg = (
                f"Board connected: {self._board_name}  |  "
                f"CircuitPython {self._cp_version}  |  "
                f"Drive: {drive}  Port: {port}"
            )
        else:
            status_msg = f"Board connected  |  Drive: {drive}  Port: {port}"

        self._set_board_status_ui(BoardStatus.CONNECTED, drive, port)
        self.window.statusBar().showMessage(status_msg, 8000)

        if boot.get("version") and boot.get("board_id"):
            # Called on a worker thread, so hand off through a signal.
            check_cp_version_async(
                boot["version"], boot.get("board_id", ""),
                lambda bv, lv, url: self._cp_update_found.emit(bv, lv, url)
            )

        self._pre_board_project_dir = self.current_project_directory
        source_idx = self.fileSystemModel.setRootPath(drive)
        proxy_idx  = self.proxyModel.mapFromSource(source_idx)
        self.fileView.setRootIndex(proxy_idx)

        config = self._load_config()
        if config.get("board", {}).get("auto_connect", True) and port:
            baud = int(self.toolbar_manager.baud_combo.currentText() or "115200")
            ok = self.repl_panel.connect(port, baud)
            self._update_repl_btn(connected=bool(ok))
            self.bottom_panel.setVisible(True)
            self._switch_bottom_tab(0)

            if ok:
                from PySide6.QtCore import QTimer
                QTimer.singleShot(500, lambda: self.repl_panel._write_bytes(b'\x04'))
                self._repl_running = True
                self._set_run_btn_state(running=True)

            idx = self.toolbar_manager.port_combo.findText(port)
            if idx < 0:
                self.toolbar_manager.port_combo.addItem(port)
                idx = self.toolbar_manager.port_combo.findText(port)

            self.toolbar_manager.port_combo.setCurrentIndex(idx)

        self.debugger_panel.set_drive(drive)
        self.debugger_panel.set_repl(self.repl_panel)

    def _on_cp_update_found(self, board_ver, latest_ver, url):
        reply = QMessageBox.question(
            self.window,
            "CircuitPython Update Available",
            f"Your board is running CircuitPython {board_ver}.\n"
            f"The latest stable release is {latest_ver}.\n\n"
            f"Would you like to open the download page for\n"
            f"{getattr(self, '_board_name', '') or 'your board'}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            from PySide6.QtGui import QDesktopServices
            from PySide6.QtCore import QUrl
            QDesktopServices.openUrl(QUrl(url))

    def _on_board_disconnected(self):
        self._board_drive = None
        self._board_id    = None
        self._repl_port   = None
        self._is_baochip  = False
        self._perm_save_busy = False
        self.toolbar_manager.set_baochip_mode(False)
        self._set_board_status_ui(BoardStatus.DISCONNECTED)
        if self.repl_panel.is_connected:
            self.repl_panel.disconnect()

        self._update_repl_btn(connected=False)
        self._repl_running = False
        self._set_run_btn_state(running=False)
        self.debugger_panel.set_drive(None)
        restore_dir = getattr(self, '_pre_board_project_dir', None)
        workspace = self._load_config().get("workspace_directory", "")
        for d in (restore_dir, self.current_project_directory, workspace):
            if d and os.path.isdir(d):
                self._open_project(d)
                return

        backups = os.path.join(os.path.expanduser("~"), "CircuitStudioBackups")
        try:
            os.makedirs(backups, exist_ok=True)
            self._open_project(backups)
        except OSError:
            pass

    def _on_board_status_changed(self, status: str):
        drive = self.board_watcher.drive_path or ""
        port  = self.board_watcher.repl_port or ""
        self._set_board_status_ui(status, drive, port)

    def _global_interrupt(self):
        """Send Ctrl+C to the board from anywhere and show the REPL."""
        if getattr(self.repl_panel, "is_connected", False):
            self.repl_panel.send_interrupt()
            self._repl_running = False
            self._set_run_btn_state(running=False)
            self.bottom_panel.setVisible(True)
            self._switch_bottom_tab(0)
            self.repl_panel.setFocus()
            self.window.statusBar().showMessage("Stopped", 3000)
        else:
            self.window.statusBar().showMessage("No board connected to stop.", 3000)

    def run_on_board(self):
        """Stop the board if running, otherwise save to the board and run."""
        if self._repl_running:
            if self.repl_panel.is_connected:
                self.repl_panel._write_bytes(b'\x03')

            self._repl_running = False
            self._set_run_btn_state(running=False)
            self.window.statusBar().showMessage("Stopped", 3000)
        else:
            drive = self._board_drive or detect_circuitpy()
            if not drive:
                if self._manual_ready():
                    self._run_manual()
                elif not self._board_cfg().get("ask_manual", True):
                    QMessageBox.warning(self.window, "No Board",
                                        "No CIRCUITPY drive detected.\n\n"
                                        "Connect a board, or tick Manual and pick a port.")

                return

            code = self._get_current_editor_text()
            if code is None:
                return

            config   = self._load_config()
            filename = config.get("board", {}).get("filename", "code.py")

            # Run writes the current tab to the entry file, so confirm first.
            idx = self.editor_tab_widget.currentIndex()
            widget = self.editor_tab_widget.widget(idx) if idx >= 0 else None
            cur_path = getattr(widget, '_file_path', None)
            cur_name = os.path.basename(cur_path) if cur_path else None
            if cur_name and cur_name != filename:
                reply = QMessageBox.question(
                    self.window, "Overwrite Board Entry Point?",
                    f"Run will replace {filename} on the board with "
                    f"{cur_name}.\n\nContinue?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No
                )
                if reply != QMessageBox.StandardButton.Yes:
                    return

            if not self._entry_runs(drive, filename):
                return

            if self.repl_panel.is_connected:
                self._run_at_prompt(code, drive, filename, cur_name)
                return

            self._write_and_run(code, drive, filename, cur_name)

    def _run_at_prompt(self, code, drive, filename, cur_name):
        """Stop the board and wait for the prompt before writing."""
        from PySide6.QtCore import QTimer
        seen = []
        hook = seen.append
        self.repl_panel.data_received.connect(hook)
        self.repl_panel._write_bytes(b'\x03')
        QTimer.singleShot(200, lambda: self.repl_panel._write_bytes(b'\r'))
        self.window.statusBar().showMessage("Stopping the board...", 3000)
        start = time.monotonic()

        def check():
            if ">>>" not in "".join(seen)[-200:] and time.monotonic() - start < 3:
                QTimer.singleShot(100, check)
                return

            try:
                self.repl_panel.data_received.disconnect(hook)
            except (RuntimeError, TypeError):
                pass

            self._write_and_run(code, drive, filename, cur_name)

        QTimer.singleShot(300, check)

    def _write_and_run(self, code, drive, filename, cur_name):
        ok = save_to_board(code, drive, filename)
        if ok:
            try:
                proj = self.current_project_directory
                on_board = bool(proj) and _is_under(proj, drive)
                # Keep a local copy of the entry file.
                if proj and not on_board and (not cur_name or cur_name == filename):
                    backup_path = os.path.join(proj, filename)
                    safe_write(backup_path, code)
            except Exception:
                pass

            self._repl_running = True
            self._set_run_btn_state(running=True)
            self.window.statusBar().showMessage(
                f"Running. Saved to {os.path.join(drive, filename)}", 3000)
            if self.repl_panel.is_connected:
                # Give the drive a moment so the board reads the new file.
                QTimer.singleShot(500, self.repl_panel.send_soft_reboot)
        else:
            QMessageBox.critical(self.window, "Save Failed",
                                 f"Could not write to {drive}.\n\n"
                                 "The drive may be read only (check boot.py for\n"
                                 "storage.remount()) or the board is in safe mode.\n\n"
                                 "Double tap reset or remove boot.py.")

    def _board_cfg(self) -> dict:
        b = self._load_config().get("board", {})
        return b if isinstance(b, dict) else {}

    def _save_board_cfg(self, **values):
        from .app import _load_config, _save_config
        cfg = _load_config()
        board = cfg.get("board", {})
        if not isinstance(board, dict):
            board = {}

        board.update(values)
        cfg["board"] = board
        _save_config(cfg)

    def _list_ports(self):
        try:
            import serial.tools.list_ports
            return [(p.device, p.description or "") for p in serial.tools.list_ports.comports()]
        except Exception:
            return []

    def _ask_manual_port(self):
        """Port picked by the user when there is no drive, or None."""
        ports = self._list_ports()
        if not ports:
            QMessageBox.warning(self.window, "No Board",
                                "No CIRCUITPY drive or serial port found.")
            return None

        dlg = QDialog(self.window)
        dlg.setWindowTitle("No CIRCUITPY Drive")
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.addWidget(QLabel("No CIRCUITPY drive found.\n"
                             "Pick a serial port to use the REPL and plotter."))
        combo = QComboBox(dlg)
        for dev, desc in ports:
            combo.addItem(f"{dev}    {desc}" if desc and desc != dev else dev, dev)

        want = self._board_cfg().get("manual_port")
        if not want:
            want = self.toolbar_manager.port_combo.currentText()

        i = combo.findData(want)
        if i >= 0:
            combo.setCurrentIndex(i)

        lay.addWidget(combo)
        dont_ask = QCheckBox("Don't ask again", dlg)
        lay.addWidget(dont_ask)
        row = QHBoxLayout()
        row.addStretch()
        use = QPushButton("Use Port")
        cancel = QPushButton("Cancel")
        use.setDefault(True)
        use.clicked.connect(dlg.accept)
        cancel.clicked.connect(dlg.reject)
        row.addWidget(use)
        row.addWidget(cancel)
        lay.addLayout(row)
        accepted = dlg.exec() == QDialog.DialogCode.Accepted
        port = combo.currentData()
        never = dont_ask.isChecked()
        dlg.deleteLater()
        if not accepted:
            if never:
                self._save_board_cfg(ask_manual=False)

            return None

        if never:
            self._save_board_cfg(manual_mode=True)
            self.toolbar_manager.set_manual_checked(True)

        return port

    def _manual_ready(self) -> bool:
        """True when a manual port is connected, asking for one if needed."""
        if self._manual_port and self.repl_panel.is_connected:
            return True

        cfg = self._board_cfg()
        if self.toolbar_manager.manual_checked():
            port = self.toolbar_manager.port_combo.currentText() or cfg.get("manual_port")
            if port:
                return self._enter_manual(port)

        if not cfg.get("ask_manual", True):
            return False

        port = self._ask_manual_port()
        return bool(port) and self._enter_manual(port)

    def _enter_manual(self, port: str) -> bool:
        baud = int(self.toolbar_manager.baud_combo.currentText() or "115200")
        same = self.repl_panel.is_connected and self.repl_panel._port == port
        if not same and not self.repl_panel.connect(port, baud, no_reset=True):
            QMessageBox.warning(self.window, "Manual Port", f"Could not open {port}.")
            return False

        self._manual_port = port
        self.debugger_panel.set_repl(self.repl_panel)
        self.debugger_panel.set_serial_project(self.current_project_directory)
        self._update_repl_btn(connected=True)
        self.toolbar_manager.select_port(port)
        self._save_board_cfg(manual_port=port)
        self._set_manual_status_ui()
        return True

    def _leave_manual(self):
        if self._manual_port is None:
            return

        self._manual_port = None
        self.debugger_panel.set_serial_project(None)
        if self.repl_panel.raw_running:
            self.repl_panel.stop_raw()

        if not self._board_drive and self.repl_panel.is_connected:
            self.repl_panel.disconnect()
            self._update_repl_btn(connected=False)

        self._repl_running = False
        self._set_run_btn_state(running=False)
        if not self._board_drive:
            self._set_board_status_ui(BoardStatus.DISCONNECTED)

    def _set_manual_status_ui(self):
        self.board_dot.setStyleSheet(f"color: {CS_WARNING}; font-size: 10px;")
        self.board_label.setText("Manual port (no drive)")
        self.board_label.setStyleSheet(f"color: {CS_WARNING}; font-size: {ui_pt(9)};")
        self.drive_label.setText("")
        self.port_label.setText(f"  Port: {self._manual_port}")

    def _restore_manual(self):
        """Reconnect the remembered port when no drive showed up."""
        try:
            if self._board_drive or self._manual_port or not self.toolbar_manager.manual_checked():
                return

            port = self._board_cfg().get("manual_port")
            if port and port in [d for d, _ in self._list_ports()]:
                self._enter_manual(port)
        except RuntimeError:
            pass

    def set_manual_mode(self, on: bool):
        """The Manual tick in the toolbar."""
        if not on:
            self._save_board_cfg(manual_mode=False)
            self._leave_manual()
            return

        if self._board_drive:
            self.toolbar_manager.set_manual_checked(False)
            self.window.statusBar().showMessage(
                "A CIRCUITPY drive is connected, so Manual is not needed.", 4000)
            return

        port = self.toolbar_manager.port_combo.currentText()
        if not port:
            self.toolbar_manager.set_manual_checked(False)
            self.window.statusBar().showMessage("Pick a port first.", 3000)
            return

        if self._enter_manual(port):
            self._save_board_cfg(manual_mode=True)
        else:
            self.toolbar_manager.set_manual_checked(False)

    def on_port_picked(self, port: str):
        if self._manual_port and port and port != self._manual_port:
            self._enter_manual(port)

    def _run_manual(self):
        """Run the current tab from memory on a board with no drive."""
        code = self._get_current_editor_text()
        if code is None:
            return

        idx = self.editor_tab_widget.currentIndex()
        widget = self.editor_tab_widget.widget(idx) if idx >= 0 else None
        has_file = widget is not None and getattr(widget, '_file_path', None)
        if has_file and getattr(widget, '_modified', False):
            self._saving_for_run = True
            try:
                self.on_save()
            finally:
                self._saving_for_run = False

        self.bottom_panel.setVisible(True)
        self._switch_bottom_tab(0)
        if self.repl_panel.run_raw(code):
            self._repl_running = True
            self._set_run_btn_state(running=True)
            self.window.statusBar().showMessage(
                f"Running on {self._manual_port}. Nothing is saved to the board.", 4000)

    def _board_target(self, path: str):
        """Path on the board for a saved file, or None."""
        proj = self.current_project_directory
        if not proj or not path.lower().endswith(".py"):
            return None

        try:
            rel = os.path.relpath(path, proj)
        except ValueError:
            return None

        parts = rel.split(os.sep)
        if parts[0] == os.pardir:
            return None

        if len(parts) == 1 or (len(parts) == 2 and parts[0] == "lib"):
            return "/" + "/".join(parts)

        return None

    @staticmethod
    def _board_write_script(target: str, code: str) -> str:
        """Python run on the board to write one file."""
        from .board_serial import files_script
        return files_script({target: code})

    def _save_to_board_serial(self, path: str, code: str):
        """Write a saved file to a board with no drive, then restart it."""
        target = self._board_target(path)
        if target is None:
            return

        name = os.path.basename(path)

        def done(out, err):
            if out is None:
                self.window.statusBar().showMessage(
                    "Saved locally. The board did not answer.", 5000)
                return

            if "RV_SAVED" in out:
                self._repl_running = False
                self._set_run_btn_state(running=False)
                self.repl_panel.send_soft_reboot()
                self.window.statusBar().showMessage(f"Saved {name} to the board", 3000)
                return

            from .board_serial import error_line
            last = error_line(err)
            if "30" in last or "Read-only" in last:
                msg = "Saved locally. Board storage is read only."
            else:
                msg = f"Saved locally. Board said: {last}"

            self.window.statusBar().showMessage(msg, 8000)
            self.repl_panel._append_error(f"\n{msg}\n")

        self.window.statusBar().showMessage(f"Saving {name} to the board", 3000)
        self.repl_panel.run_raw(self._board_write_script(target, code), on_done=done)

    def _on_raw_run_finished(self):
        if self._manual_port:
            self._repl_running = False
            self._set_run_btn_state(running=False)

    def save_permanently(self):
        """Save the tab, then copy CIRCUITPY from RAM to the Baochip."""
        from PySide6.QtCore import QTimer

        if not getattr(self, "_is_baochip", False):
            self.window.statusBar().showMessage(
                "Save Permanently is for Baochip boards.", 4000)
            return

        if getattr(self, "_perm_save_busy", False):
            return

        if not self.repl_panel.is_connected:
            QMessageBox.warning(self.window, "Not Connected",
                                "Connect the REPL first, then save permanently.")
            return

        idx = self.editor_tab_widget.currentIndex()
        widget = self.editor_tab_widget.widget(idx) if idx >= 0 else None
        if widget is not None and getattr(widget, "_modified", False):
            if not self.on_save():
                return

        self._perm_save_busy = True
        self._perm_save_buf = ""
        self._perm_was_running = bool(self._repl_running)
        self.toolbar_manager.show_permanent_save_status("busy")
        self.window.statusBar().showMessage("Saving to the chip. Do not unplug.", 0)

        if not getattr(self, "_perm_save_hooked", False):
            self.repl_panel.data_received.connect(self._on_perm_save_data)
            self._perm_save_hooked = True

        # Let the drive settle, stop the program, then ask the board to save.
        def _stop():
            self.repl_panel._write_bytes(b"\x03")

        def _send():
            self.repl_panel._write_bytes(
                b"\r\nimport baochip; print('RVSAVE', baochip.save())\r\n")

        QTimer.singleShot(1500, _stop)
        QTimer.singleShot(2000, _send)
        QTimer.singleShot(45000, self._perm_save_timeout)

    def _on_perm_save_data(self, text: str):
        if not getattr(self, "_perm_save_busy", False):
            return

        import re
        self._perm_save_buf = (self._perm_save_buf + text)[-4000:]
        m = re.search(r"RVSAVE (-?\d+)", self._perm_save_buf)
        # Only the reply to the save command counts.
        sent = self._perm_save_buf.rfind("baochip.save()")
        reply = self._perm_save_buf[sent:] if sent >= 0 else ""
        if m:
            pages = int(m.group(1))
            self._finish_perm_save(
                True, f"Saved permanently. {pages} pages written."
                if pages else "Already saved. Nothing to write.")
        elif re.search(r"Traceback \(most recent call last\)|(ImportError|OSError|AttributeError)",
                       reply):
            self._finish_perm_save(
                False, "Save Permanently failed. See the REPL for the error.")

    def _perm_save_timeout(self):
        if getattr(self, "_perm_save_busy", False):
            self._finish_perm_save(
                False, "Save Permanently failed. The board did not answer.")

    def _finish_perm_save(self, ok: bool, message: str):
        self._perm_save_busy = False
        self.toolbar_manager.show_permanent_save_status("done" if ok else "error")
        self.window.statusBar().showMessage(message, 8000)
        if ok and getattr(self, "_perm_was_running", False) and self.repl_panel.is_connected:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(300, self.repl_panel.send_soft_reboot)

    def format_code(self):
        """Format current file with black."""
        code = self._get_current_editor_text()
        if code is None:
            return

        try:
            import black
            mode = black.Mode(line_length=79)
            formatted = black.format_str(code, mode=mode)
            idx = self.editor_tab_widget.currentIndex()
            widget = self.editor_tab_widget.widget(idx)
            if hasattr(widget, 'qpart') and widget.qpart.isReadOnly():
                return

            if formatted != code and hasattr(widget, 'qpart'):
                # Edit in place so the change can be undone.
                c = widget.qpart.textCursor()
                c.beginEditBlock()
                c.select(QTextCursor.SelectionType.Document)
                c.insertText(formatted)
                c.endEditBlock()

            self.window.statusBar().showMessage("Code formatted.", 2000)
        except ImportError:
            QMessageBox.warning(self.window, "Black not installed",
                                "Run: pip install black")
        except Exception as e:
            self.window.statusBar().showMessage(f"Format error: {e}", 4000)

    def _set_run_btn_state(self, running: bool):
        """Show whether the board is running or at the REPL."""
        btn = self.toolbar_manager.run_action
        w = self.toolbar_manager.toolbar.widgetForAction(btn)
        if running:
            btn.setText("  Stop")
            btn.setToolTip("Stop running code (Ctrl+C)")
            if w:
                w.setStyleSheet("")
        else:
            btn.setText("  Run")
            btn.setToolTip("Save and run on board")
            if w:
                w.setStyleSheet("background: #6c3fc4; border-radius: 4px; padding: 2px 4px;")

    def _build_debug_bar(self):
        """Inline debug controls, shown during a debug session."""
        _IDE_ROOT = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))

        def _dbg_icon(name):
            for ext in (".svg", ".png"):
                p = os.path.join(_IDE_ROOT, "icons", name.replace(".png", ext))
                if os.path.exists(p):
                    return QIcon(p)

            return QIcon()

        bar = QWidget(self)
        bar.setFixedHeight(36)
        bar.setStyleSheet(
            f"background: {CS_BG_TOOLBAR}; border-bottom: 1px solid {CS_ACCENT_SOFT};")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(8, 3, 8, 3)
        layout.setSpacing(5)

        status = QLabel("Debugging")
        status.setStyleSheet(f"color: {CS_ACCENT}; font-weight: bold; padding-right: 8px;")
        layout.addWidget(status)
        self._dbg_status_label = status

        _btn_css = (
            f"QPushButton {{ background: {CS_SURFACE}; "
            f"border: 1px solid {CS_ACCENT_SOFT}; border-radius: 4px; }}"
            f"QPushButton:hover {{ background: {CS_ACCENT_SOFT}; }}"
        )

        controls = [
            ("debug_continue.png", "Run (visual line tracking)", self._cp_dbg_run),
            ("debug_step_over.png", "Step to next line",         self._cp_dbg_step),
            ("return.png",          "Restart from the top",      self._cp_dbg_restart),
            ("debug_stop.png",      "Stop debugging",            self._cp_dbg_stop),
        ]
        for icon_name, tip, handler in controls:
            btn = QPushButton(bar)
            btn.setIcon(_dbg_icon(icon_name))
            btn.setIconSize(QSize(18, 18))
            btn.setToolTip(tip)
            btn.setFixedSize(32, 28)
            btn.setStyleSheet(_btn_css)
            btn.clicked.connect(handler)
            layout.addWidget(btn)

        self._dbg_line_label = QLabel("")
        self._dbg_line_label.setStyleSheet(
            f"color: {CS_TEXT_MUTED}; font-size: 10px; padding: 0 8px;"
        )
        layout.addWidget(self._dbg_line_label)

        self._dbg_watches_label = QLabel("")
        self._dbg_watches_label.setStyleSheet(
            f"color: {CS_SUCCESS}; font-size: 10px; padding: 0 4px;"
        )
        layout.addWidget(self._dbg_watches_label)

        layout.addStretch()

        full_btn = QPushButton("Advanced Debugger", bar)
        full_btn.setToolTip("Open the full debugger panel with watches and config")
        full_btn.setFixedHeight(28)
        full_btn.setStyleSheet(
            f"QPushButton {{ color: {CS_TEXT}; background: {CS_SURFACE}; "
            f"border: 1px solid {CS_ACCENT_SOFT}; border-radius: 4px; padding: 0 12px; }}"
            f"QPushButton:hover {{ background: {CS_ACCENT_SOFT}; color: #FFFFFF; }}"
        )
        full_btn.clicked.connect(self._on_debug_tab_clicked)
        layout.addWidget(full_btn)

        return bar

    def start_cp_debugging(self):
        if not self._board_drive and not self._manual_port:
            if not self._manual_ready():
                return

        self._debug_bar.setVisible(True)
        self.debugger_panel._on_start_clicked()
        if self.debugger_panel._debugger_running:
            self._debug_bar.setVisible(True)
            self._dbg_status_label.setText("Debugging")
            self._dbg_status_label.setStyleSheet(
                f"color: {CS_ACCENT}; font-weight: bold; padding-right: 8px;"
            )
            self.repl_panel._debug_mode = True
        else:
            self._debug_bar.setVisible(False)

    def _cp_dbg_run(self):
        """Continue with visual line tracking (CW)."""
        if not self._dbg_active():
            return

        self.debugger_panel._on_continue_log()

    def _cp_dbg_step(self):
        """Step one line."""
        if not self._dbg_active():
            return

        self.debugger_panel._on_step()

    def _dbg_active(self) -> bool:
        """True while a session is running and accepting step commands."""
        panel = self.debugger_panel
        if panel._pending_start is not None:
            return False

        if panel._debugger_running:
            return True

        self._teardown_debug_ui()
        return False

    def _cp_dbg_restart(self):
        """Restart the debug session from the top."""
        self.debugger_panel._on_restart()
        if self.debugger_panel._debugger_running:
            self._debug_bar.setVisible(True)
            self.repl_panel._debug_mode = True

    def _cp_dbg_stop(self):
        """Stop the debug session and hide the inline bar."""
        self.debugger_panel._on_stop()
        self._teardown_debug_ui()

    def _show_debug_status(self, text: str, color: str):
        try:
            self._dbg_status_label.setText(text)
            self._dbg_status_label.setStyleSheet(
                f"color: {color}; font-weight: bold; padding-right: 8px;")
        except Exception:
            pass

    def _teardown_debug_ui(self):
        """Reset the UI after a session stops or ends."""
        self._debug_bar.setVisible(False)
        self._clear_all_debug_highlights()
        self.clear_error_highlights()
        self.repl_panel._debug_mode = False
        self.repl_panel._dbg_hold = ""

    def highlight_debug_line(self, filename, line_number):
        """Highlight the executing line in the editor tab."""
        if not filename or not line_number:
            return

        target_base = os.path.basename(filename)

        match_widget = None
        for i in range(self.editor_tab_widget.count()):
            w = self.editor_tab_widget.widget(i)
            cf = getattr(w, "current_file", None) or getattr(w, "_file_path", None)
            if cf and os.path.basename(cf) == target_base:
                match_widget = w
                self.editor_tab_widget.setCurrentIndex(i)
                break

        if match_widget is None and self._board_drive:
            path = os.path.join(self._board_drive, filename)
            if os.path.isfile(path):
                self._open_file(path)
                match_widget = self.editor_tab_widget.currentWidget()

        if match_widget is None or not hasattr(match_widget, "qpart"):
            return

        qpart = match_widget.qpart
        block = qpart.document().findBlockByNumber(max(0, line_number - 1))
        if not block.isValid():
            return

        cursor = qpart.textCursor()
        cursor.setPosition(block.position())
        qpart.setTextCursor(cursor)
        qpart.ensureCursorVisible()

        # Through the editor so it works with the other highlights.
        try:
            match_widget.set_debug_line(line_number)
            self._debug_highlight_editor = match_widget
        except Exception:
            pass

    def _clear_all_debug_highlights(self):
        """Remove the debug line highlight from any editor."""
        ed = getattr(self, "_debug_highlight_editor", None)
        if ed is not None:
            try:
                ed.set_debug_line(None)
            except Exception:
                pass

            self._debug_highlight_editor = None

    def update_debug_info(self, filename: str, line_num: int, watches: dict):
        """Update the debug bar with the current line and watch values."""
        if hasattr(self, '_dbg_line_label'):
            self._dbg_line_label.setText(f"{filename}:{line_num}")

        if hasattr(self, '_dbg_watches_label') and watches:
            parts = [f"{k} = {v}" for k, v in watches.items()]
            self._dbg_watches_label.setText("  |  ".join(parts))
        elif hasattr(self, '_dbg_watches_label'):
            self._dbg_watches_label.setText("")

    def _on_repl_tab_clicked(self):
        self._switch_bottom_tab(0)
        if not self.repl_panel.is_connected:
            self.toggle_serial()
            self._update_repl_btn(connected=self.repl_panel.is_connected)

        self.repl_panel.setFocus()

    def _on_debug_tab_clicked(self):
        """Toggle the advanced debugger side panel (config + watch values)."""
        self.debugger_panel.set_repl(self.repl_panel)
        if self._board_drive:
            self.debugger_panel.set_drive(self._board_drive)

        visible = self._debug_side_panel.isVisible()
        self._debug_side_panel.setVisible(not visible)
        if not visible:
            self.central_splitter.setSizes([220, 600, 350])

    def _on_camera_tab_clicked(self):
        """Show the live camera panel."""
        self.bottom_panel.setVisible(True)
        self._switch_bottom_tab(2)

    def _on_repl_clear(self):
        """Clear the REPL output."""
        self.repl_panel.clear_output()
        self._switch_bottom_tab(0)

    def _switch_bottom_tab(self, index: int):
        """Switch the bottom stack to a tab index and update button styles."""
        self.bottom_stack.setCurrentIndex(index)
        _active = (
            f"QPushButton {{ background: {CS_ACCENT}; color: #fff; border: none; "
            "padding: 4px 14px; border-radius: 3px; font-weight: bold; }"
        )
        _inactive = (
            "QPushButton { background: transparent; color: #aaa; border: none; "
            "padding: 4px 14px; border-radius: 3px; } "
            "QPushButton:hover { background: #2a2a4a; color: #fff; }"
        )
        self.repl_tab_btn.setStyleSheet(_active if index == 0 else _inactive)
        self.plotter_tab_btn.setStyleSheet(_active if index == 1 else _inactive)
        self.camera_tab_btn.setStyleSheet(_active if index == 2 else _inactive)

    def _update_repl_btn(self, connected: bool):
        """Update REPL tab button text to reflect connection state."""
        if connected:
            self.repl_tab_btn.setText("■ REPL")
            self.repl_tab_btn.setToolTip("Click to disconnect REPL")
        else:
            self.repl_tab_btn.setText("REPL")
            self.repl_tab_btn.setToolTip("Click to connect REPL")

    def toggle_serial(self):
        """Show the REPL panel and connect if needed."""
        self.bottom_panel.setVisible(True)
        self._switch_bottom_tab(0)
        if self.repl_panel.is_connected:
            return

        if not self._board_drive and self._manual_ready():
            return

        port = self.toolbar_manager.port_combo.currentText()
        baud = int(self.toolbar_manager.baud_combo.currentText() or "115200")
        if port and (self._board_drive or not self._board_cfg().get("ask_manual", True)):
            self.repl_panel.connect(port, baud)

    def toggle_repl(self):
        """Toggle bottom panel visibility."""
        self.bottom_panel.setVisible(not self.bottom_panel.isVisible())

    def toggle_plotter(self):
        """Toggle plotter tab."""
        if self.bottom_panel.isVisible() and self.bottom_stack.currentIndex() == 1:
            self.bottom_panel.setVisible(False)
        else:
            if not self._board_drive and not self.repl_panel.is_connected:
                self._manual_ready()

            self._switch_bottom_tab(1)
            self.bottom_panel.setVisible(True)

    def show_library_manager(self):
        """Open library manager dialog."""
        from .library_manager import LibraryManagerDialog
        drive = self._board_drive or detect_circuitpy()
        cp_version = getattr(self, '_cp_version', '9')
        if hasattr(self, '_board_name') and self._board_name:
            self.window.statusBar().showMessage(
                f"Library Manager: CircuitPython {cp_version} bundle", 4000
            )

        dlg = LibraryManagerDialog(
            drive,
            cp_version=cp_version,
            project_dir=getattr(self, "current_project_directory", None),
            parent=self.window,
        )
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dlg.exec()

    def _build_plotter_panel(self):
        """Serial plotter panel."""
        self._serial_plotter = SerialPlotter()
        return self._serial_plotter

    def _on_serial_data(self, text: str):
        """Forward raw serial data to the plotter and parse tracebacks."""
        self._serial_plotter.feed(text)
        self._traceback_buf = getattr(self, '_traceback_buf', '') + text
        self._traceback_buf = self._traceback_buf[-2048:]
        self._parse_traceback(self._traceback_buf)

    def clear_error_highlights(self):
        """Drop the red error line from every tab and forget the traceback."""
        self._traceback_buf = ''
        self._last_traceback = None
        for i in range(self.editor_tab_widget.count()):
            w = self.editor_tab_widget.widget(i)
            if hasattr(w, 'clear_error_highlight'):
                try:
                    w.clear_error_highlight()
                except Exception:
                    pass

    def _parse_traceback(self, text: str):
        """Parse CircuitPython traceback and highlight the offending line."""
        import re
        matches = list(re.finditer(
            r'File "([^"]+)", line (\d+)',
            text
        ))
        if not matches:
            return

        last_tb = text.rfind('Traceback (most recent call last)')
        if last_tb == -1:
            return

        matches = [m for m in matches if m.start() > last_tb]
        if not matches:
            return

        # Use the deepest frame from a real file.
        frame = None
        for m in reversed(matches):
            name = os.path.basename(m.group(1))
            if name.startswith('ide_debug_') or name.startswith('<'):
                continue

            if name in ('code.py', 'main.py'):
                frame = (name, int(m.group(2)))
                break

        if frame is None:
            return

        # The buffer is rescanned on every chunk, so apply each traceback once.
        if frame == getattr(self, '_last_traceback', None):
            return

        self._last_traceback = frame

        self._highlight_editor_line(*frame)

    def _highlight_editor_line(self, filename: str, line_num: int):
        for i in range(self.editor_tab_widget.count()):
            widget = self.editor_tab_widget.widget(i)
            fp = getattr(widget, '_file_path', None) or getattr(widget, 'current_file', None)
            if fp and os.path.basename(fp) == filename:
                if hasattr(widget, 'highlight_error_line'):
                    try:
                        widget.clear_error_highlight()
                        if line_num > widget.qpart.document().blockCount():
                            return
                    except Exception:
                        pass

                    self.editor_tab_widget.setCurrentIndex(i)
                    widget.highlight_error_line(line_num)

                return

        if self._board_drive:
            path = os.path.join(self._board_drive, filename)
            if os.path.isfile(path):
                self._open_file(path)
                for i in range(self.editor_tab_widget.count()):
                    widget = self.editor_tab_widget.widget(i)
                    fp = getattr(widget, '_file_path', None)
                    if not fp:
                        fp = getattr(widget, 'current_file', None)

                    if fp and os.path.basename(fp) == filename:
                        if hasattr(widget, 'highlight_error_line'):
                            widget.highlight_error_line(line_num)

                        return

    def _get_current_editor_text(self):
        idx = self.editor_tab_widget.currentIndex()
        if idx < 0:
            return None

        widget = self.editor_tab_widget.widget(idx)
        if hasattr(widget, 'qpart'):
            return widget.qpart.toPlainText()

        if hasattr(widget, 'toPlainText'):
            return widget.toPlainText()

        return None

    def _check_missing_libraries(self, silent_if_none=True, saved_path=None):
        """Offer to install libraries the code needs that the board lacks."""
        from . import bundle_logic as bl
        from . import library_manager as lm

        drive = getattr(self, "_board_drive", None)

        if saved_path and drive:
            try:
                np = os.path.normcase(os.path.abspath(saved_path))
                nd = os.path.normcase(os.path.abspath(drive))
                if not np.startswith(nd):
                    return
            except Exception:
                pass

        if not drive:
            return

        lib_dir = os.path.join(drive, "lib")

        code = self._get_current_editor_text()
        if not code:
            return

        cp_major = getattr(self, "_cp_major", "9") or "9"
        cached = lm.load_cached_bundle(cp_major)
        if not cached:
            return

        zip_path, index, manifest = cached

        missing = bl.find_missing_libraries(code, lib_dir, index, manifest)
        if not missing:
            if not silent_if_none:
                self.window.statusBar().showMessage(
                    "All imported libraries are present on the board.", 3000
                )

            return

        sig = tuple(missing)
        if getattr(self, "_last_missing_sig", None) == sig:
            return

        self._last_missing_sig = sig

        targets = bl.resolve_dependencies(manifest, missing) if manifest else missing
        deps_only = [t for t in targets if t not in missing]

        names = ", ".join(missing)
        detail = f"Your code imports {len(missing)} librar" \
                 f"{'y' if len(missing) == 1 else 'ies'} not on the board:\n\n  {names}"
        if deps_only:
            detail += "\n\nDependencies that will come along:\n  " + ", ".join(deps_only)

        detail += "\n\nInstall now?"

        reply = QMessageBox.question(
            self.window, "Missing Libraries", detail,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        # Unzipping to a slow board takes a while, so install off the UI thread.
        self.window.statusBar().showMessage("Installing libraries…", 0)

        def _worker():
            installed, skipped = lm.install_libraries(zip_path, index, targets, lib_dir)
            self._autoinstall_done.emit(installed, skipped)

        import threading
        threading.Thread(target=_worker, daemon=True).start()

    def _on_autoinstall_done(self, installed, skipped):
        """Runs on the UI thread after a background install finishes."""
        if installed:
            self._last_missing_sig = None
            self.window.statusBar().showMessage(
                f"Installed {len(installed)} librar"
                f"{'y' if len(installed) == 1 else 'ies'} to the board, reloading…", 4000
            )
            try:
                self._traceback_buf = ''
                for i in range(self.editor_tab_widget.count()):
                    w = self.editor_tab_widget.widget(i)
                    if hasattr(w, "clear_error_highlight"):
                        w.clear_error_highlight()
            except Exception:
                pass

            try:
                if getattr(self.repl_panel, "is_connected", False):
                    # Ctrl+D only reloads from the prompt, so interrupt first.
                    self.repl_panel.send_interrupt()
                    QTimer.singleShot(300, self.repl_panel.send_soft_reboot)
            except Exception:
                pass

        if skipped:
            self.window.statusBar().showMessage(
                f"Could not install: {', '.join(skipped)}", 5000
            )

    def _connect_editor_signals(self, editor: "EditorWidget", idx_getter):
        """Track the modified state and tab title of an editor."""
        def on_modified():
            if not editor._modified:
                return

            for i in range(self.editor_tab_widget.count()):
                if self.editor_tab_widget.widget(i) is editor:
                    title = self.editor_tab_widget.tabText(i)
                    if not title.endswith(" *"):
                        self.editor_tab_widget.setTabText(i, title + " *")

                    break

        editor.qpart.textChanged.connect(on_modified)

        def on_autosaved():
            for i in range(self.editor_tab_widget.count()):
                if self.editor_tab_widget.widget(i) is editor:
                    title = self.editor_tab_widget.tabText(i)
                    if title.endswith(" *"):
                        self.editor_tab_widget.setTabText(i, title[:-2])

                    break

        if hasattr(editor, "autosaved"):
            editor.autosaved.connect(on_autosaved)

    def add_new_tab(self):
        editor = EditorWidget()
        editor.qpart.setPlainText("# New file\n")
        editor._modified = False
        try:
            editor.qpart.detectSyntax(language='Python')
        except Exception:
            pass

        idx = self.editor_tab_widget.addTab(editor, "untitled.py")
        self.editor_tab_widget.setCurrentIndex(idx)
        self._connect_editor_signals(editor, lambda: idx)
        self.debugger_panel.install_gutter(editor.qpart, "untitled.py")
        return editor

    def on_save(self) -> bool:
        """Save the current tab. Returns True only if the file was written."""
        idx = self.editor_tab_widget.currentIndex()
        if idx < 0:
            return False

        widget    = self.editor_tab_widget.widget(idx)
        code      = self._get_current_editor_text()
        if code is None:
            return False

        config    = self._load_config()
        auto_save = config.get("board", {}).get("auto_save", True)
        filename  = config.get("board", {}).get("filename", "code.py")
        drive     = self._board_drive

        current_path = getattr(widget, '_file_path', None)
        if not current_path:
            return self.on_save_as()

        if not self.confirm_save_over_disk(widget):
            return False

        try:
            self.toolbar_manager.show_saving_in_progress()
            safe_write(current_path, code)
            widget._disk_stamp = disk_stamp(current_path)
            widget._file_path = current_path
            widget.current_file = current_path
            widget._modified = False
            if hasattr(widget, 'clear_error_highlight'):
                widget.clear_error_highlight()

            self._traceback_buf = ''
            self.editor_tab_widget.setTabText(idx, os.path.basename(current_path))
            self.window.statusBar().showMessage(f"Saved: {current_path}", 2000)
            self.toolbar_manager.show_save_status(True)

            if drive and _is_under(current_path, drive):
                self.window.statusBar().showMessage("Saved to board, reloading", 3000)
            elif auto_save and drive:
                self._mirror_to_board(current_path, code, drive)
            elif (auto_save and not drive and self._manual_port
                    and self.repl_panel.is_connected and not self._saving_for_run):
                self._save_to_board_serial(current_path, code)

            QTimer.singleShot(
                400, lambda p=current_path: self._check_missing_libraries(saved_path=p))
            return True
        except Exception as e:
            self.toolbar_manager.show_save_status(False)
            QMessageBox.critical(self.window, "Save Error", str(e))
            return False

    _ENTRY_ORDER = ("code.txt", "code.py", "main.txt", "main.py")

    def _entry_runs(self, drive, filename) -> bool:
        """Confirm when an earlier entry file on the board would run instead."""
        if filename not in self._ENTRY_ORDER:
            return True

        earlier = self._ENTRY_ORDER[:self._ENTRY_ORDER.index(filename)]
        shadow = next((n for n in earlier if os.path.exists(os.path.join(drive, n))), None)
        if not shadow:
            return True

        reply = QMessageBox.question(
            self.window, f"{filename} Will Not Run",
            f"The board has {shadow}, which runs before {filename}.\n\n"
            f"Write {filename} anyway?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        return reply == QMessageBox.StandardButton.Yes

    def _mirror_to_board(self, path, code, drive):
        """Copy a saved file in the project root or lib/ to the board."""
        proj = self.current_project_directory
        if not proj or not path.lower().endswith(".py"):
            return

        if self.debugger_panel._debugger_running:
            return

        try:
            rel = os.path.relpath(path, proj)
        except ValueError:
            return

        parts = rel.split(os.sep)
        in_lib = len(parts) == 2 and parts[0] == "lib"
        if parts[0] == os.pardir or not (len(parts) == 1 or in_lib):
            return

        if len(parts) == 1 and not self._entry_runs(drive, rel):
            return

        dest = os.path.join(drive, rel)
        try:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            safe_write(dest, code)
            self.note_file_written(dest)
            self.window.statusBar().showMessage(f"Saved to {path} and the board", 3000)
        except OSError:
            self.window.statusBar().showMessage(
                "Saved locally. Could not write to the board.", 5000)

    def on_save_as(self) -> bool:
        """Returns True only if a path was chosen and the write succeeded."""
        idx = self.editor_tab_widget.currentIndex()
        if idx < 0:
            return False

        widget = self.editor_tab_widget.widget(idx)
        code   = self._get_current_editor_text()
        if code is None:
            return False

        start_dir = self._board_drive or (self.current_project_directory or "")
        path, _ = QFileDialog.getSaveFileName(
            self.window, "Save As", start_dir, "Python Files (*.py);;All Files (*)"
        )
        if path:
            for i in range(self.editor_tab_widget.count()):
                other = self.editor_tab_widget.widget(i)
                fp = getattr(other, 'current_file', None)
                if other is not widget and fp and _is_under(fp, path) and _is_under(path, fp):
                    QMessageBox.warning(
                        self.window, "Save As",
                        f"{os.path.basename(path)} is open in another tab. Close that tab first.")
                    return False

            try:
                safe_write(path, code)
                widget._file_path = path
                widget.current_file = path
                widget._disk_stamp = disk_stamp(path)
                widget._modified = False
                self.editor_tab_widget.setTabText(idx, os.path.basename(path))
                self.window.statusBar().showMessage(f"Saved: {path}", 2000)

                save_dir = os.path.dirname(path)
                np = os.path.normcase(os.path.abspath(path))
                proj = self.current_project_directory
                inside_proj = bool(proj) and np.startswith(
                    os.path.normcase(os.path.abspath(proj)) + os.sep)
                on_board = bool(self._board_drive) and np.startswith(
                    os.path.normcase(os.path.abspath(self._board_drive)) + os.sep)
                # Saving into lib or onto the board keeps the project.
                if not inside_proj and not on_board:
                    self._open_project(save_dir)

                src_idx   = self.fileSystemModel.index(path)
                proxy_idx = self.proxyModel.mapFromSource(src_idx)
                self.fileView.scrollTo(proxy_idx)
                self.fileView.setCurrentIndex(proxy_idx)
                self._repoint_gutter(widget, path)
                return True
            except Exception as e:
                QMessageBox.critical(self.window, "Save Error", str(e))
                return False

        return False

    def _repoint_gutter(self, widget, new_path: str):
        """Register a tab's gutter under its new path after Save As."""
        qpart = getattr(widget, 'qpart', None)
        if qpart is None:
            return

        try:
            marks = set()
            mark_area = qpart._margins[1]
            block = qpart.document().begin()
            while block.isValid():
                if mark_area.getBlockValue(block):
                    marks.add(block.blockNumber())

                block = block.next()

            self.debugger_panel.uninstall_gutter(qpart)
            self.debugger_panel.install_gutter(qpart, new_path)
            for n in marks:
                mark_area.setBlockValue(qpart.document().findBlockByNumber(n), 1)

            mark_area.update()
        except Exception:
            pass

    def close_tab(self, idx):
        widget = self.editor_tab_widget.widget(idx)
        if widget and getattr(widget, '_modified', False):
            name = _strip_dirty(self.editor_tab_widget.tabText(idx))
            reply = QMessageBox.question(
                self.window, "Unsaved Changes",
                f"{name} has unsaved changes.\nSave before closing?",
                QMessageBox.StandardButton.Save |
                QMessageBox.StandardButton.Discard |
                QMessageBox.StandardButton.Cancel
            )
            if reply == QMessageBox.StandardButton.Cancel:
                return

            if reply == QMessageBox.StandardButton.Save:
                self.editor_tab_widget.setCurrentIndex(idx)
                if not self.on_save():
                    return

        closed_path = getattr(widget, 'current_file', None)
        if closed_path:
            if closed_path in self._closed_files:
                self._closed_files.remove(closed_path)

            self._closed_files.append(closed_path)
            del self._closed_files[:-20]

        if widget and hasattr(widget, 'qpart'):
            self.debugger_panel.uninstall_gutter(widget.qpart)
            try:
                widget.qpart.terminate()
            except Exception:
                pass

        self.editor_tab_widget.removeTab(idx)
        # removeTab does not delete the widget.
        if widget is not None:
            try:
                if hasattr(widget, 'autosave_timer'):
                    widget.autosave_timer.stop()
            except Exception:
                pass

            widget.deleteLater()

    def reopen_closed_tab(self):
        while self._closed_files:
            path = self._closed_files.pop()
            if os.path.isfile(path):
                self._open_file(path)
                return

    def on_open(self):
        start_dir = self.current_project_directory or self._board_drive or ""
        paths, _ = QFileDialog.getOpenFileNames(
            self.window, "Open File", start_dir, "Python Files (*.py);;All Files (*)")
        for path in paths:
            self._open_file(path)

    def goto_line_dialog(self):
        w = self.editor_tab_widget.currentWidget()
        if w is None or not hasattr(w, "qpart"):
            return

        total = w.qpart.document().blockCount()
        current = w.qpart.textCursor().blockNumber() + 1
        line, ok = QInputDialog.getInt(
            self.window, "Go to Line", f"Line (1 to {total}):", current, 1, total)
        if not ok:
            return

        w.qpart.setTextCursor(QTextCursor(w.qpart.document().findBlockByNumber(line - 1)))
        w.qpart.centerCursor()
        w.qpart.setFocus()

    def show_shortcuts(self):
        from .shortcuts import show_shortcuts
        show_shortcuts(self)

    def _clear_dirty_indicator(self, widget):
        widget._modified = False
        i = self.editor_tab_widget.indexOf(widget)
        if i >= 0:
            self.editor_tab_widget.setTabText(i, _strip_dirty(self.editor_tab_widget.tabText(i)))

    def _toggle_editor_setting(self, key):
        from .app import _load_config, _save_config
        cfg = _load_config()
        editor = cfg.setdefault("editor", {})
        editor[key] = not bool(editor.get(key, False))
        _save_config(cfg)
        self.apply_editor_settings(cfg)

    def toggle_word_wrap(self):
        self._toggle_editor_setting("word_wrap")

    def toggle_whitespace(self):
        self._toggle_editor_setting("show_whitespace")

    def open_file_from_tree(self, index):
        source_idx = self.proxyModel.mapToSource(index)
        path = self.fileSystemModel.filePath(source_idx)
        if os.path.isfile(path):
            self._open_file(path)

    def _open_untitled_tab(self, content: str, title: str = "Untitled"):
        """Open content in a new tab with no file behind it."""
        editor = EditorWidget()
        editor.qpart.setPlainText(content)
        try:
            editor.qpart.detectSyntax(language='Python')
        except Exception:
            pass

        editor._file_path = None
        editor.current_file = None
        editor._modified = False
        idx = self.editor_tab_widget.addTab(editor, title)
        self.editor_tab_widget.setCurrentIndex(idx)
        self._connect_editor_signals(editor, lambda: idx)

    LARGE_FILE_BYTES = 8 * 1024 * 1024

    def _ok_to_open_large(self, path: str) -> bool:
        """Ask before loading a very large file, which can hold the editor up."""
        try:
            size = os.path.getsize(path)
        except OSError:
            return True

        if size <= self.LARGE_FILE_BYTES:
            return True

        reply = QMessageBox.question(
            self.window, "Large File",
            f"{os.path.basename(path)} is {size // (1024 * 1024)} MB. "
            "Opening it can make the editor slow.\n\nOpen it anyway?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        return reply == QMessageBox.StandardButton.Yes

    def _open_file(self, path: str):
        norm_path = os.path.normcase(os.path.abspath(path))
        basename  = os.path.basename(path)
        for i in range(self.editor_tab_widget.count()):
            w  = self.editor_tab_widget.widget(i)
            fp = getattr(w, '_file_path', None) or getattr(w, 'current_file', None)
            if fp:
                try:
                    if os.path.normcase(os.path.abspath(fp)) == norm_path:
                        self.editor_tab_widget.setCurrentIndex(i)
                        if hasattr(w, 'disk_changed'):
                            self._file_watch.check(w)

                        return
                except Exception:
                    pass

        if not self._ok_to_open_large(path):
            return

        editor = EditorWidget()
        if not editor.openFile(path):
            editor.deleteLater()
            return

        editor._modified = False
        if path.lower().endswith('.py') and not editor.qpart.language():
            try:
                editor.qpart.detectSyntax(language='Python')
            except Exception:
                pass

        editor._file_path   = path
        editor.current_file = path
        idx = self.editor_tab_widget.addTab(editor, basename)
        self.editor_tab_widget.setCurrentIndex(idx)
        self._connect_editor_signals(editor, lambda: idx)
        if path.lower().endswith('.py'):
            self.debugger_panel.install_gutter(editor.qpart, path)

    def _build_tree_actions(self):
        """Explorer actions, active only while the tree has focus."""
        def act(text, keys, slot):
            a = QAction(text, self.fileView)
            a.setShortcuts([QKeySequence(k) for k in keys])
            a.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
            a.triggered.connect(slot)
            self.fileView.addAction(a)
            return a

        self._tree_cut_act    = act("Cut", ["Ctrl+X"], lambda: self._tree_copy(cut=True))
        self._tree_copy_act   = act("Copy", ["Ctrl+C"], lambda: self._tree_copy(cut=False))
        self._tree_paste_act  = act("Paste", ["Ctrl+V"], lambda: self._tree_paste())
        self._tree_rename_act = act("Rename…", ["F2"], self._tree_rename_selected)
        self._tree_delete_act = act("Delete", ["Del"], self._tree_delete_selected)

    def _tree_path(self, proxy_index) -> str:
        return self.fileSystemModel.filePath(self.proxyModel.mapToSource(proxy_index))

    def _tree_selected_paths(self):
        """Selected paths, leaving out any inside another selected folder."""
        paths = []
        for idx in self.fileView.selectionModel().selectedRows(0):
            p = self._tree_path(idx)
            if p and p not in paths:
                paths.append(os.path.normpath(p))

        if not paths:
            cur = self.fileView.currentIndex()
            if cur.isValid():
                paths.append(os.path.normpath(self._tree_path(cur)))

        return [p for p in paths
                if not any(o != p and _is_under(p, o) for o in paths)]

    def _tree_default_dir(self) -> str:
        """Folder used when nothing in the tree is picked."""
        proj = self.current_project_directory
        if proj and os.path.isdir(proj):
            return proj

        return self.fileSystemModel.rootPath()

    def _tree_target_dir(self, path) -> str:
        if not path:
            return self._tree_default_dir()

        return path if os.path.isdir(path) else os.path.dirname(path)

    def _is_project_root(self, path) -> bool:
        return bool(path) and os.path.normpath(path) == os.path.normpath(
            self.current_project_directory or "")

    def _clipboard_files(self):
        return files_from_mime(QApplication.clipboard().mimeData())

    def show_context_menu(self, pos):
        index = self.fileView.indexAt(pos)
        is_file = index.isValid()
        menu = QMenu(self)

        if is_file:
            path = os.path.normpath(self._tree_path(index))
            is_dir = os.path.isdir(path)
            sel = self.fileView.selectionModel()
            if not sel.isRowSelected(index.row(), index.parent()):
                self.fileView.setCurrentIndex(index)

            selected = self._tree_selected_paths()
        else:
            path = None
            is_dir = False
            self.fileView.clearSelection()
            self.fileView.setCurrentIndex(QModelIndex())
            selected = []

        parent_dir = self._tree_target_dir(path)
        single = len(selected) <= 1

        if is_file and not is_dir and single:
            open_act = menu.addAction("Open")
            open_act.triggered.connect(lambda: self._open_file(path))
            menu.addSeparator()

        new_file_act = menu.addAction("New File…")
        new_file_act.triggered.connect(lambda: self._tree_new_file(parent_dir))

        new_folder_act = menu.addAction("New Folder…")
        new_folder_act.triggered.connect(lambda: self._tree_new_folder(parent_dir))

        menu.addSeparator()
        movable = [p for p in selected if not self._is_project_root(p)]
        self._tree_cut_act.setEnabled(bool(movable) and len(movable) == len(selected))
        self._tree_copy_act.setEnabled(bool(selected))
        self._tree_paste_act.setEnabled(bool(self._clipboard_files()[0]))
        menu.addAction(self._tree_cut_act)
        menu.addAction(self._tree_copy_act)
        menu.addAction(self._tree_paste_act)

        if is_file:
            menu.addSeparator()
            self._tree_rename_act.setEnabled(single and not self._is_project_root(path))
            self._tree_delete_act.setEnabled(True)
            menu.addAction(self._tree_rename_act)
            menu.addAction(self._tree_delete_act)

        files = [p for p in selected if os.path.isfile(p)]
        if files and len(files) == len(selected):
            menu.addSeparator()
            copy_act = menu.addAction("Copy to CIRCUITPY/lib/")
            copy_act.triggered.connect(lambda: [self._copy_to_lib(p) for p in files])

        menu.exec(self.fileView.mapToGlobal(pos))
        for a in (self._tree_cut_act, self._tree_copy_act, self._tree_paste_act,
                  self._tree_rename_act, self._tree_delete_act):
            a.setEnabled(True)

    def _tree_copy(self, cut: bool):
        paths = self._tree_selected_paths()
        if not paths:
            return

        if cut and any(self._is_project_root(p) for p in paths):
            self.window.statusBar().showMessage("The project folder cannot be cut.", 3000)
            return

        QApplication.clipboard().setMimeData(files_to_mime(paths, cut))
        what = paths[0] if len(paths) == 1 else f"{len(paths)} items"
        what = os.path.basename(what) if len(paths) == 1 else what
        verb = "Cut" if cut else "Copied"
        self.window.statusBar().showMessage(f"{verb} {what}", 2000)

    def _ask_conflict(self, name: str, is_dir: bool) -> str:
        kind = "A folder" if is_dir else "A file"
        box = QMessageBox(self.window)
        box.setWindowTitle("Paste")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(f"{kind} named {name} is already here.")
        replace = box.addButton("Replace", QMessageBox.ButtonRole.AcceptRole)
        keep = box.addButton("Keep Both", QMessageBox.ButtonRole.AcceptRole)
        skip = box.addButton("Skip", QMessageBox.ButtonRole.RejectRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(keep)
        box.exec()
        clicked = box.clickedButton()
        if clicked is replace:
            return "replace"

        if clicked is keep:
            return "keep"

        if clicked is skip:
            return "skip"

        return "cancel"

    def _tree_paste(self, dest_dir: str = None):
        sources, cut = self._clipboard_files()
        if not sources:
            self.window.statusBar().showMessage("Nothing to paste.", 2000)
            return

        if dest_dir is None:
            cur = self.fileView.currentIndex()
            picked = self._tree_path(cur) if cur.isValid() else None
            dest_dir = self._tree_target_dir(picked)

        if not os.path.isdir(dest_dir):
            return

        done, problems = paste_items(sources, dest_dir, cut, self._ask_conflict)

        for src, target in done:
            if cut:
                self._repoint_open_tabs(src, target)
            else:
                self.note_file_written(target)

        if cut and done:
            QApplication.clipboard().clear()

        if done:
            last = done[-1][1]
            QTimer.singleShot(150, lambda: self._tree_reveal(last))
            what = os.path.basename(last) if len(done) == 1 else f"{len(done)} items"
            verb = "Moved" if cut else "Pasted"
            self.window.statusBar().showMessage(f"{verb} {what}", 3000)

        if problems:
            QMessageBox.warning(self.window, "Paste", "\n".join(problems))

    def _tree_reveal(self, path: str):
        try:
            idx = self.proxyModel.mapFromSource(self.fileSystemModel.index(path))
            if idx.isValid():
                self.fileView.scrollTo(idx)
                self.fileView.setCurrentIndex(idx)
        except RuntimeError:
            pass

    def _tree_rename_selected(self):
        paths = self._tree_selected_paths()
        if len(paths) == 1 and not self._is_project_root(paths[0]):
            self._tree_rename(paths[0])

    def _tree_delete_selected(self):
        paths = self._tree_selected_paths()
        if len(paths) == 1:
            self._tree_delete(paths[0])
        elif paths:
            self._tree_delete_many(paths)

    def _tree_new_file(self, parent_dir: str):
        name, ok = QInputDialog.getText(self.window, "New File", "File name:")
        if not ok or not name.strip():
            return

        name = name.strip()
        if not os.path.splitext(name)[1]:
            name += ".py"

        problem = name_problem(name)
        if problem:
            QMessageBox.warning(self.window, "New File", problem)
            return

        path = os.path.join(parent_dir, name)
        if os.path.exists(path):
            QMessageBox.warning(self.window, "New File", f"{name} already exists.")
            return

        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write("")

            self._open_file(path)
            self.window.statusBar().showMessage(f"Created {name}", 2000)
        except Exception as e:
            QMessageBox.critical(self.window, "New File Error", str(e))

    def _tree_new_folder(self, parent_dir: str):
        name, ok = QInputDialog.getText(self.window, "New Folder", "Folder name:")
        if not ok or not name.strip():
            return

        name = name.strip()
        problem = name_problem(name)
        if problem:
            QMessageBox.warning(self.window, "New Folder", problem)
            return

        path = os.path.join(parent_dir, name)
        if os.path.exists(path):
            QMessageBox.warning(self.window, "New Folder", f"{name} already exists.")
            return

        try:
            os.makedirs(path)
            QTimer.singleShot(150, lambda: self._tree_reveal(path))
            self.window.statusBar().showMessage(f"Created folder {name}", 2000)
        except Exception as e:
            QMessageBox.critical(self.window, "New Folder Error", str(e))

    def _tree_rename(self, path: str):
        old_name = os.path.basename(path)
        new_name, ok = QInputDialog.getText(
            self.window, "Rename", "New name:", text=old_name
        )
        if not ok or not new_name.strip() or new_name.strip() == old_name:
            return

        new_name = new_name.strip()
        problem = name_problem(new_name)
        if problem:
            QMessageBox.warning(self.window, "Rename", problem)
            return

        new_path = os.path.join(os.path.dirname(path), new_name)
        same_item = os.path.normcase(new_path) == os.path.normcase(path)
        if not same_item and os.path.exists(new_path):
            QMessageBox.warning(self.window, "Rename", f"{new_name} already exists.")
            return

        try:
            if same_item and os.name == 'nt':
                import uuid
                tmp = os.path.join(os.path.dirname(path), f"_tmp_{uuid.uuid4().hex}")
                os.rename(path, tmp)
                os.rename(tmp, new_path)
            else:
                os.rename(path, new_path)

            if os.path.normpath(path) == os.path.normpath(self.current_project_directory or ""):
                self._open_project(new_path)

            self._repoint_open_tabs(path, new_path)
            QTimer.singleShot(150, lambda: self._tree_reveal(new_path))
            self.window.statusBar().showMessage(f"Renamed {old_name} to {new_name}", 2000)
        except Exception as e:
            QMessageBox.critical(self.window, "Rename Error", str(e))

    def _unsaved_under(self, paths):
        out = []
        for i in range(self.editor_tab_widget.count()):
            w = self.editor_tab_widget.widget(i)
            fp = getattr(w, '_file_path', None) or getattr(w, 'current_file', None)
            if fp and getattr(w, '_modified', False):
                if any(_is_under(fp, p) for p in paths):
                    out.append(os.path.basename(fp))

        return out

    def _remove_path(self, path: str):
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        else:
            os.remove(path)

    def _tree_delete(self, path: str):
        name = os.path.basename(path)
        kind = "folder" if os.path.isdir(path) else "file"
        unsaved = self._unsaved_under([path])
        extra = ("\n\nUnsaved changes will be lost in: " + ", ".join(unsaved)) if unsaved else ""
        reply = QMessageBox.question(
            self.window, "Delete",
            f"Delete {kind} {name}?\nThis cannot be undone.{extra}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        try:
            self._remove_path(path)
            self._close_tabs_under_path(path)
            self.window.statusBar().showMessage(f"Deleted {name}", 2000)
        except Exception as e:
            QMessageBox.critical(self.window, "Delete Error", str(e))

    def _tree_delete_many(self, paths):
        unsaved = self._unsaved_under(paths)
        extra = ("\n\nUnsaved changes will be lost in: " + ", ".join(unsaved)) if unsaved else ""
        names = "\n".join("  " + os.path.basename(p) for p in paths[:10])
        if len(paths) > 10:
            names += f"\n  and {len(paths) - 10} more"

        reply = QMessageBox.question(
            self.window, "Delete",
            f"Delete these {len(paths)} items?\n\n{names}\n\nThis cannot be undone.{extra}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        problems = []
        gone = 0
        for p in paths:
            try:
                self._remove_path(p)
                self._close_tabs_under_path(p)
                gone += 1
            except Exception as e:
                problems.append(f"{os.path.basename(p)}: {e}")

        self.window.statusBar().showMessage(f"Deleted {gone} items", 2000)
        if problems:
            QMessageBox.critical(self.window, "Delete Error", "\n".join(problems))

    def _copy_to_lib(self, path: str):
        drive = self._board_drive or detect_circuitpy()
        if not drive:
            QMessageBox.warning(self.window, "No Board", "No CIRCUITPY drive detected.")
            return

        lib_dir = os.path.join(drive, "lib")
        dest = os.path.join(lib_dir, os.path.basename(path))
        try:
            os.makedirs(lib_dir, exist_ok=True)
            shutil.copy2(path, dest)
            self.window.statusBar().showMessage(f"Copied to {dest}", 2000)
        except Exception as e:
            QMessageBox.critical(self.window, "Copy Error", str(e))

    def create_new_project(self):
        workspace = self._load_config().get("workspace_directory", "")
        if not workspace:
            workspace = QFileDialog.getExistingDirectory(self.window, "Select Workspace")
            if not workspace:
                return

        name, ok = QInputDialog.getText(self.window, "New Project", "Project name:")
        if not ok or not name.strip():
            return

        project_dir = os.path.join(workspace, name.strip())
        os.makedirs(project_dir, exist_ok=True)
        starter = os.path.join(project_dir, "code.py")
        if not os.path.exists(starter):
            with open(starter, 'w', encoding='utf-8') as f:
                f.write(_CP_STARTER_TEMPLATE)

        self._open_project(project_dir)
        self._open_file(starter)

    def open_existing_project(self):
        d = QFileDialog.getExistingDirectory(self.window, "Open Project Folder")
        if d:
            self._open_project(d)

    def _open_project(self, path: str):
        """Root the file tree at path, shown as a named top level node."""
        self.current_project_directory = path
        if getattr(self, "_manual_port", None):
            self.debugger_panel.set_serial_project(path)

        path = os.path.normpath(path)
        parent = os.path.dirname(path)

        is_drive_root = (parent == path)

        if is_drive_root:
            self.proxyModel.clear_root_filter()
            source_idx = self.fileSystemModel.setRootPath(path)
            proxy_idx  = self.proxyModel.mapFromSource(source_idx)
            self.fileView.setRootIndex(proxy_idx)
        else:
            folder_name = os.path.basename(path)
            self.proxyModel.set_root_filter(parent, folder_name)
            source_idx = self.fileSystemModel.setRootPath(parent)
            proxy_idx  = self.proxyModel.mapFromSource(source_idx)
            self.fileView.setRootIndex(proxy_idx)
            QTimer.singleShot(100, lambda: self._expand_project_node(path))

        self.window.setWindowTitle(f"RV Circuit Studio  |  {os.path.basename(path)}")

    def _expand_project_node(self, path: str):
        # Runs from a timer, which can fire after the window has closed.
        try:
            proj_src   = self.fileSystemModel.index(path)
            proj_proxy = self.proxyModel.mapFromSource(proj_src)
            if proj_proxy.isValid():
                self.fileView.expand(proj_proxy)
                self.fileView.scrollTo(proj_proxy)
        except RuntimeError:
            pass

    def _refresh_explorer(self):
        if self.current_project_directory:
            self._open_project(self.current_project_directory)

    def toggle_snippets_top(self):
        self.snippets_window_top.setVisible(not self.snippets_window_top.isVisible())

    def toggle_snippets_bottom(self):
        self.snippets_window_bottom.setVisible(not self.snippets_window_bottom.isVisible())

    def toggle_editor_tab(self):
        self.editor_tab_widget.setVisible(not self.editor_tab_widget.isVisible())

    def toggle_terminal(self):
        self.toggle_repl()

    def apply_font_size_to_all_tabs(self, font_size: int):
        for i in range(self.editor_tab_widget.count()):
            w = self.editor_tab_widget.widget(i)
            if hasattr(w, "qpart"):
                w.qpart.zoom_level = font_size
                w.qpart.set_zoom_font()

    def apply_ui_font_size(self, size: int):
        self.repl_panel.set_font_size(size)
        font_css = f"font-size: {ui_pt(size)};"
        self.fileView.setStyleSheet(f"QTreeView {{ {font_css} }}")
        if hasattr(self, 'snippet_manager') and self.snippet_manager:
            self.snippet_manager.tree_widget.setStyleSheet(f"QTreeWidget {{ {font_css} }}")

        self.bottom_panel.setStyleSheet(
            f"QTabWidget::pane {{ border-top: 1px solid {CS_ACCENT_SOFT}; }}\n"
            f"QTabBar::tab {{ {font_css} }}"
        )

    def apply_editor_settings(self, config: dict = None):
        """Apply the editor settings to every open tab."""
        cfg = (config or self._load_config()).get("editor", {})
        width  = int(cfg.get("tab_width", 4))
        auto   = bool(cfg.get("autocomplete", True))
        nums   = bool(cfg.get("line_numbers", True))
        vim    = bool(cfg.get("vim_mode", False))
        for i in range(self.editor_tab_widget.count()):
            w = self.editor_tab_widget.widget(i)
            q = getattr(w, "qpart", None)
            if q is None:
                continue

            try:
                q.indentWidth = width
                q.completionEnabled = auto
                if hasattr(q, "_margins") and q._margins:
                    q._margins[0].setVisible(nums)
                    q.updateViewport()

                if hasattr(q, "vimModeEnabled"):
                    q.vimModeEnabled = vim

                q.apply_view_settings(cfg)
                w.set_autosave_minutes(cfg.get("autosave_minutes", 5))
            except Exception:
                pass

    def show_settings(self):
        dlg = SettingsDialog(self.window)
        dlg.exec()
        config = self._load_config()
        font_size = int(config.get("editor", {}).get("font_size", 10))
        self.apply_font_size_to_all_tabs(font_size)
        ui_font_size = int(config.get("ui", {}).get("font_size", 10))
        self.apply_ui_font_size(ui_font_size)
        self.apply_editor_settings(config)

    def show_find_replace_dialog(self):
        idx = self.editor_tab_widget.currentIndex()
        if idx < 0:
            return

        widget = self.editor_tab_widget.widget(idx)
        if not hasattr(widget, 'qpart'):
            return

        from shiboken6 import isValid
        dlg = getattr(self, "_find_replace_dlg", None)
        if dlg is None or not isValid(dlg):
            dlg = FindReplaceWidget(widget, host=self)
            self._find_replace_dlg = dlg
        else:
            dlg.editor_widget = widget

        # A one line selection becomes the search text.
        sel = widget.qpart.textCursor().selectedText()
        if sel and " " not in sel and len(sel) <= 200:
            dlg.find_input.setText(sel)

        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        dlg.find_input.setFocus()
        dlg.find_input.selectAll()

    def _load_config(self):
        from .app import CONFIG_FILE
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception:
                pass

        return {}

    def _repoint_open_tabs(self, old_path: str, new_path: str):
        """Point open tabs at their new paths after a rename."""
        old_norm = os.path.normcase(os.path.abspath(old_path))
        sep = os.sep
        for i in range(self.editor_tab_widget.count()):
            w = self.editor_tab_widget.widget(i)
            fp = getattr(w, '_file_path', None) or getattr(w, 'current_file', None)
            if not fp:
                continue

            fp_norm = os.path.normcase(os.path.abspath(fp))
            if fp_norm == old_norm:
                updated = new_path
                star = " *" if getattr(w, '_modified', False) else ""
                self.editor_tab_widget.setTabText(i, os.path.basename(new_path) + star)
            elif fp_norm.startswith(old_norm + sep):
                updated = new_path + fp[len(old_path):]
            else:
                continue

            w._file_path = updated
            w.current_file = updated
            qpart = getattr(w, 'qpart', None)
            old_ext = os.path.splitext(fp)[1].lower()
            new_ext = os.path.splitext(updated)[1].lower()
            if qpart is not None and old_ext != new_ext:
                try:
                    if updated.lower().endswith('.rova'):
                        syntax_path = updated[:-5] + '.cpp'
                    else:
                        syntax_path = updated

                    qpart.detectSyntax(sourceFilePath=syntax_path)
                except Exception:
                    pass

            if qpart is not None and self.debugger_panel.has_gutter(qpart):
                self._repoint_gutter(w, updated)
                self.debugger_panel.forget_breakpoints(fp)

    def _close_tabs_under_path(self, path: str):
        """Close tabs for files at or under a deleted path."""
        norm = os.path.normcase(os.path.abspath(path))
        sep = os.sep
        for i in range(self.editor_tab_widget.count() - 1, -1, -1):
            w = self.editor_tab_widget.widget(i)
            fp = getattr(w, '_file_path', None) or getattr(w, 'current_file', None)
            if not fp:
                continue

            fp_norm = os.path.normcase(os.path.abspath(fp))
            if fp_norm == norm or fp_norm.startswith(norm + sep):
                if w and hasattr(w, 'qpart'):
                    self.debugger_panel.uninstall_gutter(w.qpart)
                    try:
                        w.qpart.terminate()
                    except Exception:
                        pass

                if hasattr(w, 'autosave_timer'):
                    try:
                        w.autosave_timer.stop()
                    except Exception:
                        pass

                self.editor_tab_widget.removeTab(i)
                if w is not None:
                    w.deleteLater()

    def confirm_close(self) -> bool:
        """Prompt for unsaved tabs before quitting. Returns False to cancel."""
        dirty = []
        for i in range(self.editor_tab_widget.count()):
            w = self.editor_tab_widget.widget(i)
            if getattr(w, '_modified', False):
                dirty.append((i, _strip_dirty(self.editor_tab_widget.tabText(i))))

        if not dirty:
            return True

        names = "\n".join("  " + n for _, n in dirty)
        reply = QMessageBox.question(
            self.window, "Unsaved Changes",
            f"These files have unsaved changes:\n\n{names}\n\nSave before quitting?",
            QMessageBox.StandardButton.Save |
            QMessageBox.StandardButton.Discard |
            QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save
        )
        if reply == QMessageBox.StandardButton.Cancel:
            return False

        if reply == QMessageBox.StandardButton.Discard:
            return True

        for i, _ in dirty:
            self.editor_tab_widget.setCurrentIndex(i)
            if not self.on_save():
                return False

        return True

    def terminate_editors(self):
        """qutepart needs terminate() before exit or its threads can crash."""
        for i in range(self.editor_tab_widget.count()):
            w = self.editor_tab_widget.widget(i)
            try:
                if hasattr(w, 'qpart'):
                    w.qpart.terminate()
            except Exception:
                pass

    def save_editor_state(self):
        pass

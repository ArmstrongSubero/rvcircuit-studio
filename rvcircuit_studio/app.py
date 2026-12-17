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

import os
import sys
import json
import time

os.environ['QT_OPENGL'] = 'desktop'

from .common import *
from .main_window import CircuitStudioEditor
from .utils import _fixSysPath

IDE_ROOT = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))


def _user_data_dir() -> str:
    """Writable per user folder for config, state and snippets."""
    try:
        from PySide6.QtCore import QStandardPaths
        # GenericDataLocation, since the app name is not set yet at import.
        base = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.GenericDataLocation)
    except Exception:
        base = ""

    if not base:
        base = os.path.join(os.path.expanduser("~"), ".rvcircuitstudio")
    else:
        base = os.path.join(base, "RV Circuit Studio")

    try:
        os.makedirs(base, exist_ok=True)
    except OSError:
        base = os.path.join(os.path.expanduser("~"), ".rvcircuitstudio")
        os.makedirs(base, exist_ok=True)

    return base


USER_DATA_DIR = _user_data_dir()
BUNDLED_DATA_DIR = os.path.join(IDE_ROOT, "data")


def _migrate_legacy(name: str):
    """Copy a file from the old package location once, if present."""
    new = os.path.join(USER_DATA_DIR, name)
    if os.path.exists(new):
        return

    for old_dir in (BUNDLED_DATA_DIR,
                    os.path.join(os.path.dirname(IDE_ROOT), "data")):
        old = os.path.join(old_dir, name)
        if os.path.exists(old):
            try:
                import shutil
                shutil.copyfile(old, new)
            except OSError:
                pass

            return


for _f in ("circuit_studio_config.json", "circuit_studio_state.json",
           "snippets.json"):
    _migrate_legacy(_f)


# Replaced with the registered family name once the bundled font loads.
MONO_FONT_FAMILY = "JetBrains Mono NL"
DATA_DIR  = USER_DATA_DIR
CONFIG_FILE = os.path.join(DATA_DIR, "circuit_studio_config.json")
STATE_FILE  = os.path.join(DATA_DIR, "circuit_studio_state.json")
SNIPPETS_FILE = os.path.join(DATA_DIR, "snippets.json")


def _find_bundled_snippets() -> str:
    """Path of the read only default snippets, in source and frozen builds."""
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in (os.path.join(IDE_ROOT, "rvcircuit_studio", "snippets.json"),
                 os.path.join(IDE_ROOT, "snippets.json"),
                 os.path.join(here, "snippets.json")):
        if os.path.exists(cand):
            return cand

    return os.path.join(here, "snippets.json")


BUNDLED_SNIPPETS = _find_bundled_snippets()


def get_ide_root():
    return IDE_ROOT


def get_data_dir():
    os.makedirs(DATA_DIR, exist_ok=True)
    return DATA_DIR


def _load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass

    return {}


def _save_config(config):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp_path = CONFIG_FILE + ".tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2)
            f.flush()
            os.fsync(f.fileno())

        os.replace(tmp_path, CONFIG_FILE)
    except Exception:
        try:
            os.remove(tmp_path)
        except OSError:
            pass


def _not_a_project(path: str) -> bool:
    """Home, Documents, Desktop and drive roots are never restored as a project."""
    if not path:
        return True

    from PySide6.QtCore import QStandardPaths
    home = os.path.expanduser("~")
    places = {home, os.path.join(home, "Documents"), os.path.join(home, "Desktop")}
    for loc in (QStandardPaths.StandardLocation.DocumentsLocation,
                QStandardPaths.StandardLocation.DesktopLocation,
                QStandardPaths.StandardLocation.HomeLocation):
        p = QStandardPaths.writableLocation(loc)
        if p:
            places.add(p)

    norm = os.path.normcase(os.path.normpath(path))
    if os.path.dirname(norm) == norm:
        return True

    return any(norm == os.path.normcase(os.path.normpath(p)) for p in places)


def _load_or_setup(app):
    config = _load_config()

    workspace = config.get("workspace_directory", "").strip()
    if not workspace or not os.path.isdir(workspace):
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.information(
            None,
            "Welcome to RV Circuit Studio",
            "Pick a folder for your projects. Each time you press Run,\n"
            "a copy of the code is kept there.\n\n"
            "You can change it later in Settings."
        )
        workspace = QFileDialog.getExistingDirectory(
            None,
            "Select Backup Folder"
        )
        if not workspace:
            workspace = os.path.join(os.path.expanduser("~"), "CircuitStudioBackups")

        os.makedirs(workspace, exist_ok=True)
        config["workspace_directory"] = workspace
        config["last_project_directory"] = workspace
        _save_config(config)

    last_dir = config.get("last_project_directory", "").strip()
    if (last_dir and os.path.isdir(last_dir) and not _not_a_project(last_dir)
            and config.get("restore_last", True)):
        return last_dir

    config["last_project_directory"] = workspace
    _save_config(config)
    return workspace


def _draw_snake(p, line, back):
    from PySide6.QtGui import QPainterPath, QPen
    from PySide6.QtCore import QPointF

    body = QPainterPath()
    body.moveTo(474, 98)
    body.cubicTo(548, 58, 676, 82, 662, 150)
    body.cubicTo(650, 206, 474, 170, 466, 234)
    body.cubicTo(459, 290, 600, 264, 724, 296)

    round_cap = Qt.PenCapStyle.RoundCap
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(line, 38, Qt.PenStyle.SolidLine, round_cap))
    p.drawPath(body)
    p.setPen(QPen(back, 32, Qt.PenStyle.SolidLine, round_cap))
    p.drawPath(body)

    p.setPen(QPen(line, 3, Qt.PenStyle.SolidLine, round_cap))
    tongue = QPainterPath()
    tongue.moveTo(426, 110)
    tongue.lineTo(404, 113)
    tongue.lineTo(393, 104)
    tongue.moveTo(404, 113)
    tongue.lineTo(393, 122)
    p.drawPath(tongue)

    p.setBrush(back)
    p.save()
    p.translate(456, 104)
    p.rotate(-12)
    p.drawEllipse(QPointF(0, 0), 33, 23)
    p.restore()

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(CS_SUCCESS))
    p.drawEllipse(QPointF(446, 97), 4, 4)


def _create_splash():
    from PySide6.QtGui import QPainter, QLinearGradient
    from PySide6.QtCore import QRect
    from ._version import __version__

    W, H = 680, 400
    left = 48
    back = QColor(CS_BG_DEEP)
    pix = QPixmap(W, H)
    pix.fill(back)

    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

    _draw_snake(p, QColor("#484F58"), back)

    for name in ("rovari_logo.svg", "rovari_logo.png"):
        logo_path = os.path.join(IDE_ROOT, "icons", name)
        if os.path.exists(logo_path):
            p.drawPixmap(left, 56, QIcon(logo_path).pixmap(92, 63))
            break

    title_font = QFont()
    title_font.setPixelSize(42)
    title_font.setWeight(QFont.Weight.DemiBold)
    p.setFont(title_font)
    p.setPen(QColor(CS_TEXT_BRIGHT))
    left_mid = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    p.drawText(QRect(left, 158, W - left, 56), left_mid, "RV Circuit Studio")

    small = QFont()
    small.setPixelSize(15)
    p.setFont(small)
    p.setPen(QColor(CS_TEXT))
    p.drawText(QRect(left, 218, W - left, 24), left_mid, f"Version {__version__}")

    foot = QFont()
    foot.setPixelSize(12)
    p.setFont(foot)
    p.setPen(QColor(CS_TEXT_MUTED))
    right_mid = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
    p.drawText(QRect(left, H - 58, W - 2 * left, 20), right_mid,
               "Copyright (c) 2026 Armstrong Subero")

    bar_x, bar_y, bar_w, bar_h = left, H - 26, W - 2 * left, 4
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(CS_SURFACE))
    p.drawRoundedRect(bar_x, bar_y, bar_w, bar_h, 2, 2)

    p.end()
    return pix, (bar_x, bar_y, bar_w, bar_h)


def _update_splash(splash, pix, bar_rect, progress, message=""):
    from PySide6.QtGui import QPainter, QLinearGradient
    from PySide6.QtCore import QRect

    frame = pix.copy()
    p = QPainter(frame)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    bx, by, bw, bh = bar_rect
    fill_w = int(bw * max(0.0, min(1.0, progress)))

    if fill_w > 0:
        grad = QLinearGradient(bx, 0, bx + bw, 0)
        grad.setColorAt(0.0, QColor(CS_PRIMARY))
        grad.setColorAt(1.0, QColor(CS_ACCENT))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawRoundedRect(bx, by, fill_w, bh, 2, 2)

    if message:
        foot = QFont()
        foot.setPixelSize(12)
        p.setFont(foot)
        p.setPen(QColor(CS_TEXT))
        left_mid = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        p.drawText(QRect(bx, by - 32, bw // 2, 20), left_mid, message)

    p.end()
    splash.setPixmap(frame)
    splash.repaint()
    QApplication.processEvents()


def main():
    _fixSysPath()

    app = QApplication(sys.argv)
    app.setApplicationName("RV Circuit Studio")
    app.setStyleSheet(GLOBAL_STYLE)

    font_path = os.path.join(IDE_ROOT, "font", "jetbrains.ttf")
    if os.path.exists(font_path):
        font_id = QFontDatabase.addApplicationFont(font_path)
        families = QFontDatabase.applicationFontFamilies(font_id)
        if families:
            # Asking for any other name triggers a slow alias lookup.
            global MONO_FONT_FAMILY
            MONO_FONT_FAMILY = families[0]
            app.setProperty("mono_font_family", families[0])

    pix, bar_rect = _create_splash()
    splash = QSplashScreen(pix)
    splash.show()
    app.processEvents()

    _update_splash(splash, pix, bar_rect, 0.2, "Loading workspace…")
    time.sleep(0.4)

    get_data_dir()

    _update_splash(splash, pix, bar_rect, 0.4, "Setting up project…")
    time.sleep(0.3)

    project_dir = _load_or_setup(app)

    _update_splash(splash, pix, bar_rect, 0.6, "Building interface…")
    time.sleep(0.3)

    window = QMainWindow()
    window.setWindowTitle("RV Circuit Studio")

    logo_path = os.path.join(IDE_ROOT, "icons", "rovari_logo.png")
    if not os.path.exists(logo_path):
        logo_path = os.path.join(IDE_ROOT, "icons", "rovari_logo.svg")

    if os.path.exists(logo_path):
        icon = QIcon(logo_path)
        ico_path = os.path.join(IDE_ROOT, "icons", "rovari_logo.ico")
        if os.path.exists(ico_path):
            icon.addFile(ico_path)

        window.setWindowIcon(icon)
        app.setWindowIcon(icon)

    editor = CircuitStudioEditor(window, project_dir=project_dir)
    window.setCentralWidget(editor)

    _update_splash(splash, pix, bar_rect, 0.85, "Almost ready…")
    time.sleep(0.3)

    def on_close(event):
        if not editor.confirm_close():
            event.ignore()
            return

        editor.save_editor_state()
        try:
            editor.board_watcher.stop()
        except Exception:
            pass

        # Release the serial port now, Windows holds it until the process exits.
        try:
            if hasattr(editor, 'repl_panel') and editor.repl_panel.is_connected:
                editor.repl_panel.disconnect()
        except Exception:
            pass

        try:
            for i in range(editor.editor_tab_widget.count()):
                w = editor.editor_tab_widget.widget(i)
                if hasattr(w, 'autosave_timer'):
                    w.autosave_timer.stop()
        except Exception:
            pass

        try:
            if hasattr(editor, "camera_panel"):
                editor.camera_panel.cleanup()
        except Exception:
            pass

        try:
            drive = getattr(editor, '_board_drive', None)
            if drive and os.path.isdir(drive):
                from .cp_debugger import cleanup_debug_files
                cleanup_debug_files(drive)
        except Exception:
            pass

        try:
            editor.terminate_editors()
        except Exception:
            pass

        try:
            geo = window.normalGeometry()
            with open(STATE_FILE, "w", encoding="utf-8") as f:
                json.dump({"window_maximized": window.isMaximized(),
                           "window_x": geo.x(),  "window_y": geo.y(),
                           "window_width": geo.width(),
                           "window_height": geo.height()}, f)
        except Exception:
            pass

        config = _load_config()
        current = editor.current_project_directory or ""
        if not _not_a_project(current):
            config["last_project_directory"] = current

        _save_config(config)
        event.accept()

    window.closeEvent = on_close

    status = QStatusBar()
    status.showMessage("Ready. Connect a CircuitPython board to begin.")
    window.setStatusBar(status)

    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                state = json.load(f)

            if state.get("window_maximized", True):
                window.showMaximized()
            else:
                window.setGeometry(
                    state.get("window_x", 100), state.get("window_y", 100),
                    state.get("window_width", 1280), state.get("window_height", 800),
                )
                window.show()
        except Exception:
            window.showMaximized()
    else:
        window.showMaximized()

    _update_splash(splash, pix, bar_rect, 1.0, "Ready")
    QTimer.singleShot(600, splash.close)

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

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

"""Tab right click menu, drag to reorder and middle click to close."""

import subprocess

from .common import *
from PySide6.QtCore import QObject, QFile
from PySide6.QtGui import QDesktopServices, QPainter


TAB_COLOURS = [
    ("Color 1", "#D9A343"),
    ("Color 2", "#6AAB73"),
    ("Color 3", "#6897BB"),
    ("Color 4", "#CC7832"),
    ("Color 5", "#C77DBB"),
]


def install_tab_menu(main):
    TabMenu(main)


class TabMenu(QObject):
    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self.tabs = main.editor_tab_widget
        self.tabs.setMovable(True)
        bar = self.tabs.tabBar()
        bar.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        bar.customContextMenuRequested.connect(self._show)
        bar.installEventFilter(self)
        main._tab_menu = self

    def eventFilter(self, obj, event):
        et = event.type()
        if et in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease) \
                and event.button() == Qt.MouseButton.MiddleButton:
            if et == QEvent.Type.MouseButtonRelease:
                index = obj.tabAt(event.position().toPoint())
                if index >= 0:
                    QTimer.singleShot(0, lambda i=index: self.main.close_tab(i))

            return True

        return False

    def _say(self, text):
        self.main.window.statusBar().showMessage(text, 5000)

    def _path(self, w):
        p = getattr(w, "current_file", None)
        return p if p and os.path.isfile(p) else None

    def _is_editor(self, w):
        return hasattr(w, "qpart")

    def _modified(self, w):
        return bool(getattr(w, "_modified", False))

    def _index(self, w):
        return self.tabs.indexOf(w)

    def _close(self, w):
        """Close one tab through the normal path. False if the user cancelled."""
        i = self._index(w)
        if i < 0:
            return True

        self.main.close_tab(i)
        return self._index(w) < 0

    def _close_many(self, widgets):
        for w in widgets:
            if getattr(w, "_tab_pinned", False):
                continue

            if not self._close(w):
                break

    def _widgets(self):
        return [self.tabs.widget(i) for i in range(self.tabs.count())]

    def _refresh_icon(self, w):
        i = self._index(w)
        if i < 0:
            return

        marks = ""
        if getattr(w, "_tab_pinned", False):
            marks += "\U0001F4CC"

        if getattr(w, "_tab_readonly", False):
            marks += "\U0001F512"

        if not marks:
            self.tabs.setTabIcon(i, QIcon())
            return

        size = 16
        pm = QPixmap(size * (2 if len(marks) > 1 else 1), size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        f = QFont()
        f.setPixelSize(12)
        p.setFont(f)
        p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, marks)
        p.end()
        self.tabs.setTabIcon(i, QIcon(pm))
        self.tabs.setIconSize(pm.size())

    def _show(self, pos):
        bar = self.tabs.tabBar()
        index = bar.tabAt(pos)
        if index < 0:
            return

        w = self.tabs.widget(index)
        path = self._path(w)
        editor = self._is_editor(w)
        widgets = self._widgets()

        m = QMenu(self.main)

        m.addAction("Close", lambda: self._close(w))

        multi = m.addMenu("Close Multiple Tabs")
        others = [x for x in widgets if x is not w]
        left = widgets[:index]
        right = widgets[index + 1:]
        unchanged = [x for x in widgets if not self._modified(x)]
        a = multi.addAction("Close All BUT This", lambda: self._close_many(others))
        a.setEnabled(bool(others))
        a = multi.addAction("Close All to the Left", lambda: self._close_many(left))
        a.setEnabled(bool(left))
        a = multi.addAction("Close All to the Right", lambda: self._close_many(right))
        a.setEnabled(bool(right))
        a = multi.addAction("Close All Unchanged", lambda: self._close_many(unchanged))
        a.setEnabled(bool(unchanged))
        multi.addSeparator()
        multi.addAction("Close All", lambda: self._close_many(widgets))

        m.addSeparator()
        a = m.addAction("Save", lambda: self._save(w))
        a.setEnabled(self._modified(w) or (editor and not path))
        a = m.addAction("Save As...", lambda: self._save_as(w))
        a.setEnabled(editor)

        into = m.addMenu("Open into")
        a = into.addAction("Open Containing Folder", lambda: self._reveal(path))
        a.setEnabled(bool(path))
        a = into.addAction("Open Containing Folder in Terminal", lambda: self._terminal(path))
        a.setEnabled(bool(path))
        into.addSeparator()
        a = into.addAction("Open in Default Viewer", lambda: self._default_viewer(path))
        a.setEnabled(bool(path))

        a = m.addAction("Rename", lambda: self._rename(w))
        a.setEnabled(bool(path))
        a = m.addAction("Move to Recycle Bin", lambda: self._trash(w))
        a.setEnabled(bool(path))
        a = m.addAction("Reload", lambda: self._reload(w))
        a.setEnabled(bool(path) and editor)
        a = m.addAction("Print...", lambda: self._print(w))
        a.setEnabled(editor)

        m.addSeparator()
        ro = m.addAction("Read-Only")
        ro.setCheckable(True)
        ro.setChecked(getattr(w, "_tab_readonly", False))
        ro.setEnabled(editor)
        ro.toggled.connect(lambda on: self._read_only(w, on))
        a = m.addAction("Clear Read-Only Flag", lambda: self._clear_flag(w))
        a.setEnabled(bool(path) and not os.access(path, os.W_OK))

        m.addSeparator()
        clip = m.addMenu("Copy to Clipboard")
        a = clip.addAction("Copy Full File Path", lambda: self._copy(path))
        a.setEnabled(bool(path))
        clip.addAction("Copy Filename", lambda: self._copy(
            os.path.basename(path) if path else self._title(w)))
        a = clip.addAction("Copy Current Dir. Path", lambda: self._copy(
            os.path.dirname(path) if path else ""))
        a.setEnabled(bool(path))

        move = m.addMenu("Move Document")
        a = move.addAction("Move to Start", lambda: self._move(w, 0))
        a.setEnabled(index > 0)
        a = move.addAction("Move to End", lambda: self._move(w, self.tabs.count() - 1))
        a.setEnabled(index < self.tabs.count() - 1)

        colour = m.addMenu("Apply Color to Tab")
        for name, hexcol in TAB_COLOURS:
            pm = QPixmap(12, 12)
            pm.fill(QColor(hexcol))
            colour.addAction(QIcon(pm), name, lambda c=hexcol: self._colour(w, c))

        colour.addSeparator()
        colour.addAction("Remove Color", lambda: self._colour(w, None))

        pinned = getattr(w, "_tab_pinned", False)
        m.addAction("Unpin Tab" if pinned else "Pin Tab", lambda: self._pin(w, not pinned))

        m.exec(bar.mapToGlobal(pos))
        m.deleteLater()

    def _title(self, w):
        t = self.tabs.tabText(self._index(w))
        return t[:-2] if t.endswith(" *") else t

    def _save(self, w):
        self.tabs.setCurrentWidget(w)
        self.main.on_save()

    def _save_as(self, w):
        self.tabs.setCurrentWidget(w)
        self.main.on_save_as()

    def _reveal(self, path):
        try:
            if sys.platform.startswith("win"):
                subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", path])
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))
        except OSError as e:
            self._say(f"Could not open folder: {e}")

    def _terminal(self, path):
        folder = os.path.dirname(path)
        try:
            if sys.platform.startswith("win"):
                subprocess.Popen(["cmd.exe", "/K", "cd", "/d", folder],
                                 creationflags=subprocess.CREATE_NEW_CONSOLE)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-a", "Terminal", folder])
            else:
                for term in ("x-terminal-emulator", "gnome-terminal", "konsole", "xterm"):
                    if shutil.which(term):
                        subprocess.Popen([term], cwd=folder)
                        break
        except OSError as e:
            self._say(f"Could not open terminal: {e}")

    def _default_viewer(self, path):
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _rename(self, w):
        path = self._path(w)
        if not path:
            return

        old = os.path.basename(path)
        name, ok = QInputDialog.getText(self.main, "Rename", "New name:", text=old)
        name = name.strip() if ok else ""
        if not name or name == old:
            return

        bad = '<>:"|?*' if os.name == "nt" else ""
        if ("/" in name or "\\" in name or name in (".", "..")
                or any(c in name for c in bad)):
            QMessageBox.warning(self.main, "Rename", f"{name} is not a valid file name.")
            return

        new_path = os.path.join(os.path.dirname(path), name)
        if os.path.exists(new_path):
            try:
                case_only = os.path.samefile(path, new_path)
            except OSError:
                case_only = False

            if not case_only:
                QMessageBox.warning(self.main, "Rename", f"{name} already exists.")
                return

        try:
            os.rename(path, new_path)
        except OSError as e:
            QMessageBox.warning(self.main, "Rename", f"Could not rename:\n{e}")
            return

        self.main._repoint_open_tabs(path, new_path)
        if self._is_editor(w):
            try:
                w.qpart.detectSyntax(sourceFilePath=new_path)
            except Exception:
                pass

        try:
            self.main._refresh_explorer()
        except Exception:
            pass

    def _trash(self, w):
        path = self._path(w)
        name = os.path.basename(path)
        ret = QMessageBox.question(
            self.main, "Move to Recycle Bin", f"Move {name} to the Recycle Bin?")
        if ret != QMessageBox.StandardButton.Yes:
            return

        res = QFile.moveToTrash(path)
        if not (res[0] if isinstance(res, tuple) else res):
            QMessageBox.warning(self.main, "Move to Recycle Bin",
                                f"Could not move {name} to the Recycle Bin.")
            return

        w._modified = False
        self._close(w)

    def _reload(self, w):
        if self._modified(w):
            ret = QMessageBox.question(
                self.main, "Reload",
                f"{self._title(w)} has unsaved changes.\nReload and lose them?")
            if ret != QMessageBox.StandardButton.Yes:
                return

        self.main.reload_tab(w)

    def _print(self, w):
        try:
            from PySide6.QtPrintSupport import QPrinter, QPrintDialog
        except ImportError:
            self._say("Printing is not available in this build.")
            return

        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        dlg = QPrintDialog(printer, self.main)
        ok = dlg.exec() == QDialog.DialogCode.Accepted
        dlg.deleteLater()
        if ok:
            w.qpart.document().print_(printer)

    def _read_only(self, w, on):
        w._tab_readonly = on
        w.qpart.setReadOnly(on)
        self._refresh_icon(w)

    def _clear_flag(self, w):
        path = self._path(w)
        try:
            import stat
            os.chmod(path, os.stat(path).st_mode | stat.S_IWRITE)
        except OSError as e:
            QMessageBox.warning(self.main, "Clear Read-Only Flag",
                                f"Could not change the file:\n{e}")

    def _copy(self, text):
        if text:
            QApplication.clipboard().setText(text)

    def _move(self, w, to):
        self.tabs.tabBar().moveTab(self._index(w), to)

    def _colour(self, w, hexcol):
        w._tab_colour = hexcol
        self.tabs.tabBar().setTabTextColor(self._index(w), QColor(hexcol) if hexcol else QColor())

    def _pin(self, w, on):
        w._tab_pinned = on
        if on:
            pins = sum(1 for x in self._widgets()
                       if x is not w and getattr(x, "_tab_pinned", False))
            self._move(w, pins)

        self._refresh_icon(w)

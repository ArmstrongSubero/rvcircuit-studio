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

"""Reload or ask when another program changes an open file."""

from .common import *
from PySide6.QtCore import QObject


def disk_stamp(path):
    """(modified time, size) of the file, or None when it is not there."""
    try:
        st = os.stat(path)
    except (OSError, TypeError, ValueError):
        return None

    return (st.st_mtime_ns, st.st_size)


def install_file_watch(main):
    FileWatch(main)


class FileWatch(QObject):
    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self._busy = False
        main._file_watch = self
        main.confirm_save_over_disk = self.ok_to_save
        main.note_file_written = self.note_written
        main.reload_tab = self.reload
        app = QApplication.instance()
        if app is not None:
            app.applicationStateChanged.connect(self._on_app_state)

        main.editor_tab_widget.currentChanged.connect(
            lambda _i: QTimer.singleShot(0, self.check_current))

    def _on_app_state(self, state):
        if state == Qt.ApplicationState.ApplicationActive:
            QTimer.singleShot(150, self.check_all)

    def _editors(self):
        tabs = self.main.editor_tab_widget
        out = []
        for i in range(tabs.count()):
            w = tabs.widget(i)
            is_editor = hasattr(w, "qpart") and hasattr(w, "disk_changed")
            if is_editor and getattr(w, "current_file", None):
                out.append(w)

        return out

    def note_written(self, path):
        """Circuit Studio wrote path. Bring any tab open on it up to date."""
        try:
            want = os.path.normcase(os.path.realpath(path))
        except Exception:
            return

        for w in self._editors():
            try:
                if os.path.normcase(os.path.realpath(w.current_file)) == want:
                    self.check(w)
            except Exception:
                pass

    def check_all(self):
        # Both run from timers, which can fire after the window has closed.
        try:
            for w in self._editors():
                self.check(w)
        except RuntimeError:
            pass

    def check_current(self):
        try:
            w = self.main.editor_tab_widget.currentWidget()
            if w in self._editors():
                self.check(w)
        except RuntimeError:
            pass

    def ok_to_save(self, w):
        """False when the save must not happen."""
        if not hasattr(w, "disk_changed") or not getattr(w, "current_file", None):
            return True

        return self.check(w, saving=True)

    def check(self, w, saving=False):
        if self._busy:
            return True

        path = w.current_file
        now = disk_stamp(path)
        if getattr(w, "_disk_stamp", None) is None:
            w._disk_stamp = now
            return True

        if now is None or now == w._disk_stamp:
            return True

        try:
            from .textio import read_text
            content, _fmt = read_text(path)
        except Exception:
            w._disk_stamp = now
            return True

        if content == w.qpart.toPlainText():
            w._disk_stamp = now
            return True

        name = os.path.basename(path)
        if not getattr(w, "_modified", False) and not saving:
            self.reload(w)
            status = self.main.window.statusBar()
            status.showMessage(f"Reloaded {name}. It was changed on disk.", 5000)
            return True

        self._busy = True
        try:
            box = QMessageBox(self.main.window)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("File Changed on Disk")
            box.setText(f"{name} was changed by another program.")
            if saving:
                box.setInformativeText("Saving will replace that version with yours.")
                keep = box.addButton("Overwrite", QMessageBox.ButtonRole.AcceptRole)
                reload_btn = box.addButton("Reload", QMessageBox.ButtonRole.DestructiveRole)
                box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
            else:
                box.setInformativeText("You also have unsaved edits to it here.")
                keep = box.addButton("Keep Mine", QMessageBox.ButtonRole.AcceptRole)
                reload_btn = box.addButton("Reload", QMessageBox.ButtonRole.DestructiveRole)
                box.setDefaultButton(keep)

            box.exec()
            clicked = box.clickedButton()
            box.deleteLater()
        finally:
            self._busy = False

        if clicked is keep:
            w._disk_stamp = disk_stamp(path)
            return True

        if clicked is reload_btn:
            self.reload(w)

        return False

    def reload(self, w):
        """Load the file again, keeping the cursor, scroll and breakpoints."""
        qpart = w.qpart
        pos = qpart.textCursor().position()
        scroll = qpart.verticalScrollBar().value()
        marks = []
        try:
            mark_area = qpart._margins[1]
            block = qpart.document().begin()
            while block.isValid():
                if mark_area.getBlockValue(block):
                    marks.append(block.blockNumber())

                block = block.next()
        except Exception:
            mark_area = None

        if w.openFile(w.current_file) is not True:
            w._disk_stamp = disk_stamp(w.current_file)
            return

        self.main._clear_dirty_indicator(w)
        c = qpart.textCursor()
        c.setPosition(min(pos, max(0, qpart.document().characterCount() - 1)))
        qpart.setTextCursor(c)
        qpart.verticalScrollBar().setValue(scroll)
        if marks and mark_area is not None:
            doc = qpart.document()
            for n in marks:
                block = doc.findBlockByNumber(n)
                if block.isValid():
                    mark_area.setBlockValue(block, 1)

            mark_area.update()

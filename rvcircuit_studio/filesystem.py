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
from PySide6.QtCore import QByteArray, QMimeData


class CustomFileSystemModel(QFileSystemModel):
    def headerData(self, section, orientation, role):
        is_display = role == Qt.ItemDataRole.DisplayRole
        is_horizontal = orientation == Qt.Orientation.Horizontal
        if is_display and section == 0 and is_horizontal:
            return "Project Explorer"

        return super().headerData(section, orientation, role)


class WorkspaceFilterProxy(QSortFilterProxyModel):
    """Hides system files and can limit the top level to one folder."""

    _HIDDEN_NAMES = {
        ".fseventsd", ".metadata_never_index", ".Trash-1000", ".Trashes",
        ".Spotlight-V100", ".DocumentRevisions-V100", "System Volume Information",
        "$RECYCLE.BIN", "desktop.ini", "thumbs.db",
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self._filter_parent = ""   # normalized parent folder
        self._filter_name   = ""   # folder shown at top level

    def _set_filter(self, parent_dir: str, folder_name: str):
        # Qt 6.10 replaced invalidateFilter() with a begin and end pair.
        modern = hasattr(self, "beginFilterChange") and hasattr(self, "endFilterChange")
        if modern:
            self.beginFilterChange()

        self._filter_parent = parent_dir
        self._filter_name   = folder_name
        if modern:
            self.endFilterChange()
        else:
            self.invalidateFilter()

    def set_root_filter(self, parent_dir: str, folder_name: str):
        """Show only `folder_name` at the top level of `parent_dir`."""
        self._set_filter(os.path.normpath(parent_dir) if parent_dir else "", folder_name)

    def clear_root_filter(self):
        self._set_filter("", "")

    def filterAcceptsRow(self, source_row, source_parent):
        source_model = self.sourceModel()
        index = source_model.index(source_row, 0, source_parent)
        file_path = source_model.filePath(index)
        if not file_path:
            return True

        name = os.path.basename(file_path)

        if name.startswith(".") or name in self._HIDDEN_NAMES:
            return False

        if name.startswith("ide_debug_") and name.endswith(".py"):
            return False

        if self._filter_parent and self._filter_name:
            parent_path = os.path.normpath(os.path.dirname(file_path))
            if parent_path == self._filter_parent:
                return name == self._filter_name

        return True


_WIN_BAD_CHARS = set('<>:"/\\|?*')
_WIN_RESERVED = (
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)


def name_problem(name: str) -> str:
    """Why name cannot be used, or an empty string when it is fine."""
    if not name or not name.strip():
        return "Enter a name."

    if name in (".", ".."):
        return "That name is not allowed."

    if any(c in _WIN_BAD_CHARS or ord(c) < 32 for c in name):
        return 'Names cannot contain < > : " / \\ | ? *'

    if name != name.rstrip(" ."):
        return "Names cannot end with a space or a dot."

    if name.split(".")[0].upper() in _WIN_RESERVED:
        return f"{name} is a reserved name."

    return ""


def is_under(path: str, root: str) -> bool:
    """True when path is root or inside it."""
    p = os.path.normcase(os.path.abspath(path))
    r = os.path.normcase(os.path.abspath(root)).rstrip(os.sep)
    return p == r or p.startswith(r + os.sep)


def copy_name(dest_dir: str, name: str) -> str:
    """A free name for a copy of name in dest_dir."""
    stem, ext = os.path.splitext(name)
    if os.path.isdir(os.path.join(dest_dir, name)) or stem.startswith("."):
        stem, ext = name, ""

    n = 1
    while True:
        cand = f"{stem} copy{ext}" if n == 1 else f"{stem} copy {n}{ext}"
        if not os.path.exists(os.path.join(dest_dir, cand)):
            return cand

        n += 1


_MIME_OWN_CUT = "application/x-rvcircuit-studio-cut"
_MIME_WIN_EFFECT = 'application/x-qt-windows-mime;value="Preferred DropEffect"'
_MIME_GNOME = "x-special/gnome-copied-files"
_MIME_KDE_CUT = "application/x-kde-cutselection"
_DROPEFFECT_COPY = 1
_DROPEFFECT_MOVE = 2


def files_to_mime(paths, cut: bool) -> QMimeData:
    """Clipboard data that file managers on Windows, macOS and Linux accept."""
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(p) for p in paths])
    mime.setText("\n".join(paths))
    effect = _DROPEFFECT_MOVE if cut else _DROPEFFECT_COPY | 4
    mime.setData(_MIME_WIN_EFFECT, QByteArray(effect.to_bytes(4, "little")))
    gnome = ("cut" if cut else "copy") + "".join(
        "\n" + QUrl.fromLocalFile(p).toString() for p in paths)
    mime.setData(_MIME_GNOME, QByteArray(gnome.encode("utf-8")))
    mime.setData(_MIME_KDE_CUT, QByteArray(b"1" if cut else b"0"))
    mime.setData(_MIME_OWN_CUT, QByteArray(b"1" if cut else b"0"))
    return mime


def files_from_mime(mime):
    """Paths and the cut flag from clipboard data."""
    if mime is None:
        return [], False

    paths = []
    if mime.hasUrls():
        paths = [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]
    elif mime.hasText():
        # Explorer "Copy as path" puts quoted paths on the clipboard as text.
        for line in mime.text().splitlines():
            p = line.strip().strip('"')
            if p and os.path.isabs(p) and os.path.exists(p):
                paths.append(p)
            elif p:
                return [], False

    paths = [os.path.normpath(p) for p in paths if p and os.path.exists(p)]

    cut = False
    fmts = mime.formats()
    if _MIME_OWN_CUT in fmts:
        cut = bytes(mime.data(_MIME_OWN_CUT)).startswith(b"1")
    elif _MIME_WIN_EFFECT in fmts:
        raw = bytes(mime.data(_MIME_WIN_EFFECT))
        if raw:
            v = raw[0]
            cut = bool(v & _DROPEFFECT_MOVE) and not v & _DROPEFFECT_COPY
    elif _MIME_GNOME in fmts:
        cut = bytes(mime.data(_MIME_GNOME)).startswith(b"cut")
    elif _MIME_KDE_CUT in fmts:
        cut = bytes(mime.data(_MIME_KDE_CUT)).startswith(b"1")

    return paths, cut


def paste_items(sources, dest_dir: str, cut: bool, on_conflict):
    """Copy, or move when cut, each source into dest_dir."""
    done, problems = [], []
    dest_dir = os.path.normpath(dest_dir)
    for src in sources:
        src = os.path.normpath(src)
        name = os.path.basename(src)
        if not os.path.exists(src):
            problems.append(f"{name} is no longer there.")
            continue

        if os.path.isdir(src) and is_under(dest_dir, src):
            problems.append(f"{name} cannot go inside itself.")
            continue

        same_dir = os.path.normcase(os.path.dirname(src)) == os.path.normcase(dest_dir)
        if same_dir and cut:
            continue

        target = os.path.join(dest_dir, name)
        if same_dir:
            target = os.path.join(dest_dir, copy_name(dest_dir, name))
        elif os.path.exists(target):
            if is_under(src, target):
                problems.append(f"{name} cannot replace a folder that holds it.")
                continue

            choice = on_conflict(name, os.path.isdir(target))
            if choice == "cancel":
                break

            if choice == "skip":
                continue

            if choice == "keep":
                target = os.path.join(dest_dir, copy_name(dest_dir, name))
            elif choice == "replace":
                try:
                    if os.path.isdir(target) and not os.path.islink(target):
                        shutil.rmtree(target)
                    else:
                        os.remove(target)
                except OSError as e:
                    problems.append(f"{name}: {e.strerror or e}")
                    continue
            else:
                continue

        try:
            if cut:
                shutil.move(src, target)
            elif os.path.isdir(src):
                shutil.copytree(src, target)
            else:
                shutil.copy2(src, target)

            done.append((src, target))
        except OSError as e:
            problems.append(f"{name}: {e.strerror or e}")

    return done, problems

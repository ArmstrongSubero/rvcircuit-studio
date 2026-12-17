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
from PySide6.QtCore import QObject


class SnippetManager:
    active_instance = None

    def __init__(self, parent_widget, editor_widget, snippet_filename=None):
        if snippet_filename is None:
            # User snippets live in the per user folder.
            from .app import SNIPPETS_FILE, BUNDLED_SNIPPETS
            snippet_filename = (SNIPPETS_FILE if os.path.exists(SNIPPETS_FILE)
                                else BUNDLED_SNIPPETS)

        if SnippetManager.active_instance:
            # The earlier panel may already be gone with its window.
            try:
                prev_layout = SnippetManager.active_instance.container.layout()
                for i in reversed(range(prev_layout.count())):
                    widget = prev_layout.itemAt(i).widget()
                    widget.setParent(None)
                    widget.deleteLater()
            except RuntimeError:
                pass

        self.container = parent_widget
        self.container.setLayout(QVBoxLayout())
        self.SNIPPET_FILENAME = snippet_filename

        self.search_box = QLineEdit(self.container)
        self.search_box.setPlaceholderText("Search snippets")
        self.search_box.setClearButtonEnabled(True)
        self.search_box.textChanged.connect(self.filter_snippets)
        self.search_box.installEventFilter(self._escape_filter())
        self.container.layout().addWidget(self.search_box)

        self.tree_widget = QTreeWidget(self.container)
        self.tree_widget.setHeaderHidden(True)
        self.tree_widget.itemDoubleClicked.connect(self.insert_snippet)
        self.container.layout().addWidget(self.tree_widget)

        self.tree_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree_widget.customContextMenuRequested.connect(self.show_snippet_context_menu)

        self.update_snippet_tree(self.SNIPPET_FILENAME)

        SnippetManager.active_instance = self
        self.editor = editor_widget

    def insert_snippet(self, item):
        snippet_code = item.data(0, Qt.UserRole)
        if not snippet_code:
            return

        snippet_name = item.text(0) or "Snippet"

        main = self.editor.parentWidget()
        while main is not None and not hasattr(main, "_open_untitled_tab"):
            main = main.parentWidget()

        if main is not None:
            main._open_untitled_tab(f"# Example: {snippet_name}\n\n{snippet_code}\n",
                                    f"Example: {snippet_name}")
            return

        current_widget = self.editor.currentWidget()
        if current_widget is None or not hasattr(current_widget, "qpart"):
            return

        current_editor = current_widget.qpart
        cursor = current_editor.textCursor()
        cursor.insertText(snippet_code)

    def create_snippets_tree(self, snippet_file=None):
        snippet_file = snippet_file or self.SNIPPET_FILENAME
        self.tree_widget.clear()
        categories = self.load_snippets_from_file(snippet_file)
        if not categories:
            return

        for category, snippets in categories.items():
            category_item = QTreeWidgetItem(self.tree_widget, [category])
            for snippet_name, snippet_code in snippets.items():
                snippet_item = QTreeWidgetItem(category_item, [snippet_name])
                snippet_item.setData(0, Qt.UserRole, snippet_code)

    def update_snippet_tree(self, snippet_file=None):
        self.create_snippets_tree(snippet_file)

    def filter_snippets(self, text):
        """Show snippets whose name or category holds every typed word."""
        words = text.lower().split()
        root = self.tree_widget.invisibleRootItem()
        for i in range(root.childCount()):
            cat = root.child(i)
            cat_name = cat.text(0).lower()
            shown = 0
            for j in range(cat.childCount()):
                item = cat.child(j)
                hay = cat_name + " " + item.text(0).lower()
                match = all(w in hay for w in words)
                item.setHidden(not match)
                shown += match

            cat.setHidden(bool(words) and shown == 0)
            cat.setExpanded(bool(words) and shown > 0)

    def _escape_filter(self):
        box_owner = self

        class _Esc(QObject):
            def eventFilter(self, obj, event):
                if (event.type() == QEvent.Type.KeyPress
                        and event.key() == Qt.Key.Key_Escape):
                    box_owner.search_box.clear()
                    return True

                if (event.type() == QEvent.Type.KeyPress
                        and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)):
                    box_owner._open_first_match()
                    return True

                return False

        self._esc = _Esc(self.container)
        return self._esc

    def _open_first_match(self):
        root = self.tree_widget.invisibleRootItem()
        for i in range(root.childCount()):
            cat = root.child(i)
            if cat.isHidden():
                continue

            for j in range(cat.childCount()):
                item = cat.child(j)
                if not item.isHidden():
                    self.insert_snippet(item)
                    return

    def add_custom_snippet(self):
        name, ok = QInputDialog.getText(self.editor, "Save Snippet", "Enter Snippet Name:")
        if ok and name:
            code, ok = QInputDialog.getMultiLineText(
                self.editor, "Save Snippet", "Enter Snippet Code:")
            if ok and code:
                category_item = self.tree_widget.topLevelItem(0)
                new_snippet_item = QTreeWidgetItem(category_item, [name])
                new_snippet_item.setData(0, Qt.UserRole, code)
                self.save_snippets_to_file()

    def on_save_snippet(self):
        self.add_custom_snippet()

    def save_snippets_to_file(self):
        data = {}
        root_item = self.tree_widget.invisibleRootItem()
        for index in range(root_item.childCount()):
            category_item = root_item.child(index)
            category_name = category_item.text(0)
            snippets_data = {}
            for i in range(category_item.childCount()):
                snippet_item = category_item.child(i)
                snippet_name = snippet_item.text(0)
                snippet_code = snippet_item.data(0, Qt.UserRole)
                snippets_data[snippet_name] = snippet_code

            data[category_name] = snippets_data

        try:
            from .app import SNIPPETS_FILE as target
        except Exception:
            target = self.SNIPPET_FILENAME

        tmp_path = target + ".tmp"
        try:
            with open(tmp_path, 'w', encoding='utf-8') as f:
                json.dump(data, f)
                f.flush()
                os.fsync(f.fileno())

            os.replace(tmp_path, target)
            self.SNIPPET_FILENAME = target
        except Exception:
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    def load_snippets_from_file(self, snippet_file=None):
        snippet_file = snippet_file or self.SNIPPET_FILENAME
        if not os.path.exists(snippet_file):
            return None

        try:
            with open(snippet_file, 'r', encoding='utf-8') as file:
                data = json.load(file)

            return data
        except Exception:
            return None

    def show_snippet_context_menu(self, position):
        item = self.tree_widget.itemAt(position)
        if not item:
            return

        menu = QMenu()
        delete_action = menu.addAction("Delete")
        delete_action.triggered.connect(lambda: self.delete_snippet(item))
        menu.exec_(self.tree_widget.viewport().mapToGlobal(position))

    def delete_snippet(self, checked=False, _=None):
        clicked_item = self.tree_widget.currentItem()
        parent = clicked_item.parent()
        if parent:
            parent.removeChild(clicked_item)
        else:
            self.tree_widget.takeTopLevelItem(self.tree_widget.indexOfTopLevelItem(clicked_item))

        self.save_snippets_to_file()

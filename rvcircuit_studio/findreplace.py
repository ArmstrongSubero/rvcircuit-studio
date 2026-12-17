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
from .textio import qt_offset, py_offset

HISTORY_KEY = "find_history"
OPTIONS_KEY = "find_options"
HISTORY_MAX = 20


def build_pattern(find_text, match_case=True, whole_word=False, regex=False):
    """Compile the search pattern."""
    if not find_text:
        return None

    src = find_text if regex else re.escape(find_text)
    if whole_word:
        src = r"(?<!\w)(?:%s)(?!\w)" % src

    flags = re.MULTILINE
    if not match_case:
        flags |= re.IGNORECASE

    return re.compile(src, flags)


def _matches(pattern, text, start=0):
    """Matches from start, skipping empty ones."""
    for m in pattern.finditer(text, start):
        if m.end() > m.start():
            yield m


def _replace_in_text(text, replace_text, pattern, regex=False):
    """Replace every match in one pass and return the new text and count."""
    result = []
    i = 0
    count = 0
    for m in pattern.finditer(text):
        result.append(text[i:m.start()])
        result.append(m.expand(replace_text) if regex else replace_text)
        i = m.end()
        count += 1

    if count == 0:
        return text, 0

    result.append(text[i:])
    return "".join(result), count


def _load_find_state():
    try:
        from .app import _load_config
        cfg = _load_config()
        history = [h for h in cfg.get(HISTORY_KEY, []) if isinstance(h, str)]
        options = cfg.get(OPTIONS_KEY, {})
        return history[:HISTORY_MAX], options if isinstance(options, dict) else {}
    except Exception:
        return [], {}


def _save_find_state(history=None, options=None):
    try:
        from .app import _load_config, _save_config
        cfg = _load_config()
        if history is not None:
            cfg[HISTORY_KEY] = list(history)[:HISTORY_MAX]

        if options is not None:
            cfg[OPTIONS_KEY] = dict(options)

        _save_config(cfg)
    except Exception:
        pass


class FindReplaceWidget(QWidget):
    def __init__(self, editor_widget, host=None):
        super().__init__()
        self.editor_widget = editor_widget
        self.host = host
        self.setWindowTitle("Find/Replace")
        self.init_ui()

    def init_ui(self):
        self.find_label = QLabel("Find:")
        self.find_input = QLineEdit()
        self.history_button = QToolButton()
        self.history_button.setArrowType(Qt.ArrowType.DownArrow)
        self.history_button.setToolTip("Recent searches")
        self.history_button.clicked.connect(self._show_history)
        self.replace_label = QLabel("Replace:")
        self.replace_input = QLineEdit()
        self._history, options = _load_find_state()
        self.case_cb = QCheckBox("Match case")
        self.word_cb = QCheckBox("Whole word")
        self.regex_cb = QCheckBox("Regex")
        self.case_cb.setChecked(bool(options.get("case", True)))
        self.word_cb.setChecked(bool(options.get("word", False)))
        self.regex_cb.setChecked(bool(options.get("regex", False)))
        for cb in (self.case_cb, self.word_cb, self.regex_cb):
            cb.toggled.connect(self._options_changed)

        self.find_input.returnPressed.connect(self.find_next)
        self.replace_input.returnPressed.connect(self.replace)
        self.find_input.installEventFilter(self)
        self.find_button = QPushButton("Find Next")
        self.replace_button = QPushButton("Replace")
        self.replace_all_button = QPushButton("Replace All")
        self.text_browser = QTextBrowser()

        self.find_button.clicked.connect(self.find_next)
        self.replace_button.clicked.connect(self.replace)
        self.replace_all_button.clicked.connect(self.replace_all)

        main_layout = QVBoxLayout()

        find_layout = QHBoxLayout()
        find_layout.addWidget(self.find_label)
        find_layout.addWidget(self.find_input)
        find_layout.addWidget(self.history_button)

        replace_layout = QHBoxLayout()
        replace_layout.addWidget(self.replace_label)
        replace_layout.addWidget(self.replace_input)

        options_layout = QHBoxLayout()
        options_layout.addWidget(self.case_cb)
        options_layout.addWidget(self.word_cb)
        options_layout.addWidget(self.regex_cb)
        options_layout.addStretch()

        button_layout = QHBoxLayout()
        button_layout.addWidget(self.find_button)
        button_layout.addWidget(self.replace_button)
        button_layout.addWidget(self.replace_all_button)

        main_layout.addLayout(find_layout)
        main_layout.addLayout(replace_layout)
        main_layout.addLayout(options_layout)
        main_layout.addLayout(button_layout)
        main_layout.addWidget(self.text_browser)

        self.setLayout(main_layout)

    def _options_changed(self, _checked=False):
        _save_find_state(options={"case": self.case_cb.isChecked(),
                                  "word": self.word_cb.isChecked(),
                                  "regex": self.regex_cb.isChecked()})

    def _pattern(self):
        """The compiled search, or None after saying why there is none."""
        find_text = self.find_input.text()
        if not find_text:
            self.text_browser.setPlainText("Enter text to find.")
            return None

        try:
            pattern = build_pattern(find_text, self.case_cb.isChecked(),
                                    self.word_cb.isChecked(), self.regex_cb.isChecked())
            if self.regex_cb.isChecked():
                pattern.sub(self.replace_input.text(), "")
        except (re.error, IndexError) as e:
            self.text_browser.setPlainText(f"Invalid regex: {e}")
            return None

        self._remember(find_text)
        return pattern

    def _expand(self, match):
        if self.regex_cb.isChecked():
            return match.expand(self.replace_input.text())

        return self.replace_input.text()

    def _remember(self, find_text):
        if self._history[:1] == [find_text]:
            return

        self._history = [find_text] + [h for h in self._history if h != find_text]
        del self._history[HISTORY_MAX:]
        _save_find_state(history=self._history)

    def _show_history(self):
        if not self._history:
            return

        menu = QMenu(self)
        for text in self._history:
            shown = text if len(text) <= 60 else text[:57] + "..."
            menu.addAction(shown.replace("&", "&&"),
                           lambda t=text: (self.find_input.setText(t), self.find_input.setFocus()))

        menu.exec(self.find_input.mapToGlobal(self.find_input.rect().bottomLeft()))
        menu.deleteLater()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return

        super().keyPressEvent(event)

    def eventFilter(self, obj, event):
        if obj is self.find_input and event.type() == QEvent.Type.KeyPress \
                and event.key() == Qt.Key.Key_Down:
            self._show_history()
            return True

        return super().eventFilter(obj, event)

    def _live_editor(self):
        """The editor to work on, falling back to the current tab."""
        from shiboken6 import isValid
        ed = self.editor_widget
        if ed is not None and not isValid(ed):
            ed = None

        if ed is None and self.host is not None:
            try:
                w = self.host.editor_tab_widget.currentWidget()
                ed = w if hasattr(w, "qpart") else None
            except Exception:
                ed = None

        self.editor_widget = ed
        return ed

    def find_next(self):
        find_text = self.find_input.text()
        pattern = self._pattern()
        if pattern is None:
            return

        if self._live_editor() is None:
            self.text_browser.setPlainText("No file open.")
            return

        qpart = self.editor_widget.qpart
        full = qpart.toPlainText()
        cursor = qpart.textCursor()
        pos = py_offset(full, max(cursor.position(), cursor.anchor()))
        m = next(_matches(pattern, full, pos), None)
        wrapped = False
        if m is None:
            m = next(_matches(pattern, full), None)
            wrapped = m is not None

        if m is None:
            self.text_browser.setPlainText("No matches for %r." % find_text)
            return

        cursor.setPosition(qt_offset(full, m.start()))
        cursor.setPosition(qt_offset(full, m.end()), QTextCursor.MoveMode.KeepAnchor)
        qpart.setTextCursor(cursor)
        qpart.centerCursor()
        self.text_browser.setPlainText(
            "Found %r.%s" % (find_text, " Wrapped to the top." if wrapped else ""))

    def replace(self):
        pattern = self._pattern()
        if pattern is None:
            return

        if self._live_editor() is None:
            self.text_browser.setPlainText("No file open.")
            return

        if self.editor_widget.qpart.isReadOnly():
            self.text_browser.setPlainText("This file is read only. Nothing was replaced.")
            return

        cursor = self.editor_widget.qpart.textCursor()
        if cursor.hasSelection():
            selected = cursor.selectedText().replace("\u2029", "\n")
            m = pattern.fullmatch(selected)
            if m is not None and selected:
                cursor.insertText(self._expand(m))

        self.find_next()

    def replace_all(self):
        find_text = self.find_input.text()
        pattern = self._pattern()
        if pattern is None:
            return

        if self._live_editor() is None:
            self.text_browser.setPlainText("No file open.")
            return

        qpart = self.editor_widget.qpart
        if qpart.isReadOnly():
            self.text_browser.setPlainText("This file is read only. Nothing was replaced.")
            return

        new_text, count = _replace_in_text(qpart.toPlainText(), self.replace_input.text(),
                                           pattern, self.regex_cb.isChecked())
        if count == 0:
            self.text_browser.setPlainText("No matches for %r." % find_text)
            return

        cursor = qpart.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(new_text)
        cursor.endEditBlock()
        qpart.setTextCursor(cursor)
        self.text_browser.setPlainText("Replaced %d occurrence(s)." % count)

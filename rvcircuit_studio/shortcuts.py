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

"""Keyboard shortcuts and the F1 shortcut list."""

from .common import *


def _call(main, name, *args):
    def run():
        fn = getattr(main, name, None)
        if callable(fn):
            fn(*args)

    return run


def _tab_step(main, step):
    def run():
        tabs = main.editor_tab_widget
        n = tabs.count()
        if n > 1:
            tabs.setCurrentIndex((tabs.currentIndex() + step) % n)

    return run


def _close_current(main):
    def run():
        i = main.editor_tab_widget.currentIndex()
        if i >= 0:
            main.close_tab(i)

    return run


def _toolbar(main, attr):
    def run():
        act = getattr(main.toolbar_manager, attr, None)
        if act is not None and act.isEnabled() and act.isVisible():
            act.trigger()

    return run


def _table(main):
    """Group, description, keys and factory for each shortcut."""
    return [
        ("File", "New file", ["Ctrl+N"], lambda: _call(main, "add_new_tab")),
        ("File", "Open file", ["Ctrl+O"], lambda: _call(main, "on_open")),
        ("File", "Open project", ["Ctrl+Shift+O"], lambda: _call(main, "open_existing_project")),
        ("File", "Save", ["Ctrl+S"], None),
        ("File", "Save As", ["Ctrl+Shift+S"], None),
        ("File", "Close tab", ["Ctrl+W"], lambda: _close_current(main)),
        ("File", "Reopen closed tab", ["Ctrl+Shift+T"], lambda: _call(main, "reopen_closed_tab")),

        ("Navigate", "Next tab", ["Ctrl+Tab", "Ctrl+PgDown"], lambda: _tab_step(main, 1)),
        ("Navigate", "Previous tab", ["Ctrl+Shift+Tab", "Ctrl+Backtab", "Ctrl+PgUp"],
         lambda: _tab_step(main, -1)),
        ("Navigate", "Go to line", ["Ctrl+G"], lambda: _call(main, "goto_line_dialog")),

        ("Edit", "Find and Replace", ["Ctrl+F", "Ctrl+H"],
         lambda: _call(main, "show_find_replace_dialog")),
        ("Edit", "Format code", ["Ctrl+Alt+L"], lambda: _call(main, "format_code")),
        ("Edit", "Word wrap", ["Alt+Z"], lambda: _call(main, "toggle_word_wrap")),
        ("Edit", "Show whitespace", ["Ctrl+Alt+W"], lambda: _call(main, "toggle_whitespace")),
        ("Edit", "Toggle line comment", ["Ctrl+/", "Ctrl+R"], None),
        ("Edit", "Indent", ["Ctrl+]"], None),
        ("Edit", "Unindent", ["Ctrl+["], None),
        ("Edit", "Fold or unfold block", ["Ctrl+M"], None),
        ("Edit", "Fold all", ["Ctrl+Alt+F"], None),
        ("Edit", "Unfold all", ["Ctrl+Alt+U"], None),
        ("Edit", "Zoom in", ["Ctrl+="], None),
        ("Edit", "Zoom out", ["Ctrl+-"], None),
        ("Edit", "Reset zoom", ["Ctrl+0"], None),
        ("Edit", "Complete word", ["Ctrl+Space"], None),

        ("Board", "Run or stop", ["F5"], lambda: _toolbar(main, "run_action")),
        ("Board", "Start debugging", ["F8"], lambda: _toolbar(main, "start_debug_action")),
        ("Board", "Toggle breakpoint", ["Ctrl+B"], None),
        ("Board", "Interrupt the board", ["Ctrl+."], None),
        ("Board", "Plotter", ["Ctrl+Shift+P"], lambda: _toolbar(main, "plotter_action")),
        ("Board", "Libraries", ["Ctrl+Shift+L"], lambda: _call(main, "show_library_manager")),
        ("Board", "Save Permanently", [], lambda: _toolbar(main, "save_permanent_action")),

        ("View", "Explorer", ["Ctrl+1"], lambda: _toolbar(main, "toggle_explorer_action")),
        ("View", "Snippets", ["Ctrl+2"], lambda: _toolbar(main, "toggle_snippets_action")),
        ("View", "Code panel", ["Ctrl+3"], lambda: _toolbar(main, "toggle_editor_action")),
        ("View", "Terminal", ["Ctrl+4"], lambda: _toolbar(main, "toggle_repl_action")),
        ("View", "Debug panel", ["Ctrl+5"], lambda: _toolbar(main, "toggle_debug_panel_action")),
        ("View", "Settings", ["Ctrl+,"], lambda: _call(main, "show_settings")),
        ("Help", "Keyboard shortcuts", ["F1"], lambda: _call(main, "show_shortcuts")),
    ]


# Default key shown in each toolbar tooltip.
_TOOLTIP_KEYS = {
    "new_tab_action": "Ctrl+N",
    "open_project_action": "Ctrl+Shift+O",
    "save_action": "Ctrl+S",
    "save_as_action": "Ctrl+Shift+S",
    "close_action": "Ctrl+W",
    "run_action": "F5",
    "start_debug_action": "F8",
    "format_action": "Ctrl+Alt+L",
    "plotter_action": "Ctrl+Shift+P",
    "libraries_action": "Ctrl+Shift+L",
    "find_replace_action": "Ctrl+F",
    "settings_action": "Ctrl+,",
    "toggle_explorer_action": "Ctrl+1",
    "toggle_snippets_action": "Ctrl+2",
    "toggle_editor_action": "Ctrl+3",
    "toggle_repl_action": "Ctrl+4",
    "toggle_debug_panel_action": "Ctrl+5",
}


CONFIG_KEY = "shortcuts"

# Keys the code editor uses itself. A custom shortcut may not take them.
_RESERVED = {
    "Ctrl+C", "Ctrl+V", "Ctrl+X", "Ctrl+Z", "Ctrl+Y", "Ctrl+Shift+Z", "Ctrl+A",
    "Alt+PgUp", "Alt+PgDown", "Ctrl+Up", "Ctrl+Down", "Ctrl+Shift+Up",
    "Ctrl+Shift+Down", "Tab", "Shift+Tab", "Ctrl+I", "Ctrl+Shift+Space",
    "Ctrl+Shift+Backspace", "Alt+Up", "Alt+Down", "Alt+Del", "Alt+X", "Alt+C", "Alt+V",
    "Alt+D", "Ctrl+P", "Return", "Enter", "Backspace", "Del", "Esc", "Space",
}


def _overrides():
    try:
        from .app import _load_config
        data = _load_config().get(CONFIG_KEY, {})
        if not isinstance(data, dict):
            return {}

        return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str)}
    except Exception:
        return {}


def _save_override(desc, key):
    """Store the user's key for one action. None goes back to the default."""
    from .app import _load_config, _save_config
    cfg = _load_config()
    data = cfg.get(CONFIG_KEY, {})
    data = {k: v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}
    if key is None:
        data.pop(desc, None)
    else:
        data[desc] = key

    cfg[CONFIG_KEY] = data
    _save_config(cfg)


def _rows(main):
    """The shortcut table with the user's keys applied."""
    over = _overrides()
    table = _table(main)

    def norm(key):
        return QKeySequence(key).toString()

    # A stored key that is invalid or already taken is ignored.
    taken = set()
    for _group, desc, keys, factory in table:
        if factory is None or desc not in over:
            taken.update(norm(k) for k in keys)

    out = []
    for group, desc, keys, factory in table:
        mine = keys
        if factory is not None and desc in over:
            want = norm(over[desc]) if over[desc] else ""
            if not over[desc]:
                mine = []
            elif want and want not in _RESERVED and want not in taken:
                mine = [want]
            else:
                mine = [k for k in keys if norm(k) not in taken]

            taken.update(norm(k) for k in mine)

        out.append((group, desc, mine, factory, keys))

    return out


def install_shortcuts(main):
    for old in getattr(main, "_shortcuts", []):
        try:
            old.setEnabled(False)
            old.deleteLater()
        except RuntimeError:
            pass

    main._shortcuts = []
    current = {}
    for _group, _desc, keys, factory, defaults in _rows(main):
        for d in defaults:
            current[d] = keys[0] if keys else ""

        if factory is None:
            continue

        slot = factory()
        for k in keys:
            sc = QShortcut(QKeySequence(k), main)
            sc.setContext(Qt.ShortcutContext.WindowShortcut)
            sc.activated.connect(slot)
            main._shortcuts.append(sc)

    for attr, default in _TOOLTIP_KEYS.items():
        act = getattr(main.toolbar_manager, attr, None)
        if act is None:
            continue

        keys = current.get(default, default)
        tip = act.toolTip() or act.text().replace("&&", "&")
        first, _, rest = tip.partition("\n")
        first = re.sub(r"  \([^()]*\)$", "", first)
        if keys:
            first = f"{first}  ({keys})"

        act.setToolTip(first + ("\n" + rest if rest else ""))


def _ask_key(parent, desc, current, default):
    """Returns the new key text, "" for no key, or None when cancelled."""
    dlg = QDialog(parent)
    dlg.setWindowTitle("Change Shortcut")
    lay = QVBoxLayout(dlg)
    lay.setContentsMargins(12, 12, 12, 12)
    lay.addWidget(QLabel(f"Press the new keys for: {desc}"))
    edit = QKeySequenceEdit(QKeySequence(current), dlg)
    try:
        edit.setMaximumSequenceLength(1)
    except AttributeError:
        pass

    lay.addWidget(edit)
    note = QLabel(f"Default: {default or 'none'}")
    note.setStyleSheet(f"color: {CS_TEXT_MUTED};")
    lay.addWidget(note)
    row = QHBoxLayout()
    reset = QPushButton("Use Default")
    clear = QPushButton("No Shortcut")
    ok = QPushButton("OK")
    cancel = QPushButton("Cancel")
    for b in (reset, clear):
        b.setAutoDefault(False)
        row.addWidget(b)

    row.addStretch()
    row.addWidget(ok)
    row.addWidget(cancel)
    lay.addLayout(row)
    result = {"value": None}

    def done(value):
        result["value"] = value
        dlg.accept()

    reset.clicked.connect(lambda: done("\0default"))
    clear.clicked.connect(lambda: done(""))
    ok.clicked.connect(lambda: done(edit.keySequence().toString().split(", ")[0]))
    cancel.clicked.connect(dlg.reject)
    edit.setFocus()
    accepted = dlg.exec() == QDialog.DialogCode.Accepted
    dlg.deleteLater()
    return result["value"] if accepted else None


def change_shortcut(main, desc, new_key):
    """Apply a new key to one action, or restore the default with None."""
    rows = _rows(main)
    row = next((r for r in rows if r[1] == desc), None)
    if row is None or row[3] is None:
        return "That shortcut belongs to the editor and cannot be changed."

    if new_key is None:
        new_key = row[4][0] if row[4] else ""
        store = None
    else:
        store = new_key

    if new_key:
        norm = QKeySequence(new_key).toString()
        if not norm:
            return "That key cannot be used."

        if norm in _RESERVED:
            return f"{norm} is used by the code editor."

        for _g, other, keys, _f, _d in rows:
            if other != desc and norm in [QKeySequence(k).toString() for k in keys]:
                return f"{norm} is already used by {other}."

        if store is not None:
            store = norm

    _save_override(desc, store)
    install_shortcuts(main)
    return ""


def show_shortcuts(main):
    dlg = QDialog(main)
    dlg.setWindowTitle("Keyboard Shortcuts")
    dlg.resize(540, 720)
    lay = QVBoxLayout(dlg)
    lay.setContentsMargins(12, 12, 12, 12)
    hint = QLabel("Double click a shortcut to change it.")
    hint.setStyleSheet(f"color: {CS_TEXT_MUTED};")
    lay.addWidget(hint)

    table = QTableWidget(0, 2, dlg)
    table.horizontalHeader().setVisible(False)
    table.verticalHeader().setVisible(False)
    table.setShowGrid(False)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
    table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
    table.verticalHeader().setDefaultSectionSize(26)
    bold = QFont()
    bold.setBold(True)

    def fill():
        rows = []
        last = None
        for group, desc, keys, factory, defaults in _rows(main):
            if group != last:
                rows.append((group, None, None, None))
                last = group

            shown = [k for k in keys if k != "Ctrl+Backtab"]
            rows.append((desc, ",  ".join(shown), factory is not None, keys != defaults))

        table.clearSpans()
        table.setRowCount(len(rows))
        for r, (a, b, editable, changed) in enumerate(rows):
            left = QTableWidgetItem(a)
            if b is None:
                left.setFont(bold)
                left.setForeground(QColor(CS_TEXT_BRIGHT))
                table.setItem(r, 0, left)
                table.setItem(r, 1, QTableWidgetItem(""))
                table.setSpan(r, 0, 1, 2)
                continue

            left.setForeground(QColor(CS_TEXT))
            left.setData(Qt.ItemDataRole.UserRole, a if editable else None)
            right = QTableWidgetItem(b)
            right.setForeground(QColor(CS_ACCENT if editable else CS_TEXT_MUTED))
            if changed:
                right.setFont(bold)

            if not editable:
                tip = "Handled by the code editor. Cannot be changed."
                left.setToolTip(tip)
                right.setToolTip(tip)

            table.setItem(r, 0, left)
            table.setItem(r, 1, right)

    def edit_row(row, _col):
        item = table.item(row, 0)
        desc = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if not desc:
            return

        entry = next((r for r in _rows(main) if r[1] == desc), None)
        if entry is None:
            return

        current = entry[2][0] if entry[2] else ""
        default = entry[4][0] if entry[4] else ""
        value = _ask_key(dlg, desc, current, default)
        if value is None:
            return

        problem = change_shortcut(main, desc, None if value == "\0default" else value)
        if problem:
            QMessageBox.warning(dlg, "Change Shortcut", problem)
            return

        fill()

    fill()
    table.cellDoubleClicked.connect(edit_row)
    lay.addWidget(table)

    btns = QHBoxLayout()
    btns.addStretch()
    close = QPushButton("Close")
    close.clicked.connect(dlg.accept)
    btns.addWidget(close)
    lay.addLayout(btns)
    dlg.exec()
    dlg.deleteLater()

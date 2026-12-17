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
from .textio import read_text, BinaryFileError, py_offset
from .file_watch import disk_stamp

DEFAULT_FONT_SIZE = 10

_PAIRS = {"(": ")", "[": "]", "{": "}", '"': '"', "'": "'"}
_CLOSERS = ")]}"
_QUOTES = "\"'"
_PAIR_BEFORE = ")]},;"


class CodeEditorWindow(Qutepart):
    def __init__(self, *args):
        super(CodeEditorWindow, self).__init__(*args)

        palette = self.palette()
        self._currentLineColor = QColor(CS_SURFACE)
        palette.setColor(QPalette.ColorRole.Base, QColor(CS_BG_DEEP))
        palette.setColor(QPalette.ColorRole.Text, QColor(CS_TEXT))
        self.setPalette(palette)

        self._zoomFactor = 1

        try:
            import json as _j
            from .app import CONFIG_FILE as _p
            if os.path.exists(_p):
                with open(_p, encoding='utf-8') as _f:
                    self.zoom_level = int(_j.load(_f).get("editor", {}).get("font_size", 10))
            else:
                self.zoom_level = 10
        except Exception:
            self.zoom_level = 10

        self.set_zoom_font()

        self.installEventFilter(self)

        self.zoom_in_action = QAction("Zoom In", self)
        self.zoom_in_action.setShortcut(QKeySequence("Ctrl+="))
        self.zoom_in_action.triggered.connect(self.zoom_in)
        self.addAction(self.zoom_in_action)

        self.zoom_out_action = QAction("Zoom Out", self)
        self.zoom_out_action.setShortcut(QKeySequence("Ctrl+-"))
        self.zoom_out_action.triggered.connect(self.zoom_out)
        self.addAction(self.zoom_out_action)

        self.zoom_reset_action = QAction("Reset Zoom", self)
        self.zoom_reset_action.setShortcut(QKeySequence("Ctrl+0"))
        self.zoom_reset_action.triggered.connect(self.zoom_reset)
        self.addAction(self.zoom_reset_action)

        self.comment_action = QAction("Toggle Comment", self)
        self.comment_action.setShortcut(QKeySequence("Ctrl+/"))
        self.comment_action.triggered.connect(self.toggle_block_comment)
        self.addAction(self.comment_action)

        self.indent_action = QAction("Indent", self)
        self.indent_action.setShortcut(QKeySequence("Ctrl+]"))
        self.indent_action.triggered.connect(self.increase_indent)
        self.addAction(self.indent_action)

        self.dedent_action = QAction("Unindent", self)
        self.dedent_action.setShortcut(QKeySequence("Ctrl+["))
        self.dedent_action.triggered.connect(self.decrease_indent)
        self.addAction(self.dedent_action)

        self.fold_all_action = QAction("Fold All", self)
        self.fold_all_action.setShortcut(QKeySequence("Ctrl+Alt+F"))
        self.fold_all_action.triggered.connect(lambda: self._fold_call("fold_all"))
        self.addAction(self.fold_all_action)

        self.unfold_all_action = QAction("Unfold All", self)
        self.unfold_all_action.setShortcut(QKeySequence("Ctrl+Alt+U"))
        self.unfold_all_action.triggered.connect(lambda: self._fold_call("unfold_all"))
        self.addAction(self.unfold_all_action)

    def eventFilter(self, obj, event):
        try:
            if event.type() == QEvent.Type.KeyPress:
                ctrl = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
                if not ctrl:
                    pass
                elif event.key() == Qt.Key.Key_M:
                    if event.modifiers() & Qt.KeyboardModifier.AltModifier:
                        return False

                    if hasattr(self, 'toggle_code_folding'):
                        self.toggle_code_folding()

                    return True
                elif event.key() == Qt.Key.Key_R:
                    if hasattr(self, 'toggle_block_comment'):
                        self.toggle_block_comment()

                    return True
                elif event.key() == Qt.Key.Key_Plus:
                    if hasattr(self, 'zoom_in'):
                        self.zoom_in()

                    return True
                elif event.key() == Qt.Key.Key_Minus:
                    if hasattr(self, 'zoom_out'):
                        self.zoom_out()

                    return True
        except Exception as e:
            print(f"Error encountered in eventFilter: {e}")

        return super(CodeEditorWindow, self).eventFilter(obj, event)

    def set_zoom_font(self):
        font = self.font()
        set_ui_points(font, self.zoom_level)
        self.setFont(font)

    def _save_font_size(self):
        try:
            import json as _j
            from .app import CONFIG_FILE as _p
            os.makedirs(os.path.dirname(_p), exist_ok=True)
            if os.path.exists(_p):
                with open(_p, encoding='utf-8') as _f:
                    cfg = _j.load(_f)
            else:
                cfg = {}

            cfg.setdefault("editor", {})["font_size"] = self.zoom_level
            _tmp = _p + ".tmp"
            with open(_tmp, "w", encoding='utf-8') as _f:
                _j.dump(cfg, _f, indent=2)
                _f.flush()
                os.fsync(_f.fileno())

            os.replace(_tmp, _p)
        except Exception:
            pass

    def zoom_in(self):
        self.zoom_level += 1
        self._apply_zoom_globally()

    def zoom_out(self):
        self.zoom_level = max(1, self.zoom_level - 1)
        self._apply_zoom_globally()

    def zoom_reset(self):
        self.zoom_level = DEFAULT_FONT_SIZE
        self._apply_zoom_globally()

    def _apply_zoom_globally(self):
        """Apply zoom_level to ALL open editor tabs, then save."""
        self._save_font_size()
        w = self.parent()
        while w is not None:
            if hasattr(w, 'apply_font_size_to_all_tabs'):
                w.apply_font_size_to_all_tabs(self.zoom_level)
                return

            w = w.parent()

        self.set_zoom_font()

    def apply_view_settings(self, settings):
        """Word wrap and visible whitespace, from the editor settings."""
        wrap = bool(settings.get("word_wrap", False))
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth if wrap
                             else QPlainTextEdit.LineWrapMode.NoWrap)
        self.drawAnyWhitespace = bool(settings.get("show_whitespace", False))
        self.viewport().update()

    # These write through a cursor, so switch them off when read only.
    _EDIT_ACTIONS = ("increaseIndentAction", "decreaseIndentAction", "autoIndentLineAction",
                     "indentWithSpaceAction", "unIndentWithSpaceAction", "undoAction",
                     "redoAction", "moveLineUpAction", "moveLineDownAction", "deleteLineAction",
                     "cutLineAction", "pasteLineAction", "duplicateLineAction",
                     "invokeCompletionAction", "comment_action", "indent_action",
                     "dedent_action")

    def setReadOnly(self, on):
        super(CodeEditorWindow, self).setReadOnly(on)
        for name in self._EDIT_ACTIONS:
            action = getattr(self, name, None)
            if action is not None:
                action.setEnabled(not on)

    def _fold_call(self, method):
        mgr = getattr(self, "_fold_manager", None)
        if mgr is not None:
            getattr(mgr, method)()

    def toggle_code_folding(self):
        self._fold_call("toggle_at_cursor")

    def keyPressEvent(self, event):
        if self.isReadOnly():
            QPlainTextEdit.keyPressEvent(self, event)
            return

        try:
            handled = self._pair_key(event)
        except Exception:
            handled = False

        if not handled:
            super(CodeEditorWindow, self).keyPressEvent(event)

    def _pair_key(self, event):
        """Auto close, step over and paired delete."""
        if self.isReadOnly() or self.overwriteMode():
            return False

        if getattr(self, "_vim", None) is not None:
            return False

        rect = getattr(self, "_rectangularSelection", None)
        if rect is not None and rect.isActive():
            return False

        cursor = self.textCursor()
        line = cursor.block().text()
        col = py_offset(line, cursor.positionInBlock())
        nxt = line[col] if col < len(line) else ""
        prev = line[col - 1] if col > 0 else ""

        if event.key() == Qt.Key.Key_Backspace:
            plain = event.modifiers() == Qt.KeyboardModifier.NoModifier
            if plain and not cursor.hasSelection() and prev in _PAIRS and nxt == _PAIRS[prev]:
                cursor.setPosition(cursor.position() - 1)
                cursor.setPosition(cursor.position() + 2, QTextCursor.MoveMode.KeepAnchor)
                cursor.removeSelectedText()
                self.setTextCursor(cursor)
                return True

            return False

        ch = event.text()
        if len(ch) != 1 or (ch not in _PAIRS and ch not in _CLOSERS):
            return False

        if cursor.hasSelection():
            if ch not in _PAIRS:
                return False

            start = cursor.selectionStart()
            end = cursor.selectionEnd()
            inner = cursor.selectedText()
            cursor.insertText(ch + inner + _PAIRS[ch])
            cursor.setPosition(start + 1)
            cursor.setPosition(end + 1, QTextCursor.MoveMode.KeepAnchor)
            self.setTextCursor(cursor)
            return True

        if nxt == ch and (ch in _CLOSERS or ch in _QUOTES):
            cursor.movePosition(QTextCursor.MoveOperation.Right)
            self.setTextCursor(cursor)
            return True

        if ch not in _PAIRS:
            return False

        if nxt and not (nxt.isspace() or nxt in _PAIR_BEFORE):
            return False

        if ch in _QUOTES and (prev == "\\" or prev == ch or prev.isalnum() or prev == "_"):
            return False

        # One insert, so undo never leaves half the pair.
        if not nxt and ch in self._indenter.triggerCharacters():
            with self:
                cursor.insertText(ch)
                try:
                    self._indenter.autoIndentBlock(cursor.block(), ch)
                except Exception:
                    pass

                cursor.insertText(_PAIRS[ch])
        else:
            cursor.insertText(ch + _PAIRS[ch])

        cursor.movePosition(QTextCursor.MoveOperation.Left)
        self.setTextCursor(cursor)
        self._lastKeyPressProcessedByParent = True
        return True

    def keyReleaseEvent(self, event):
        super(CodeEditorWindow, self).keyReleaseEvent(event)
        # A dot or a space can start completion of members or module names.
        if event.text() in (".", " ") and self._completer is not None \
                and self._lastKeyPressProcessedByParent \
                and self._completer._contextWords() is not None:
            try:
                self._completer.invokeCompletionIfAvailable()
            except Exception:
                pass

    def paintEvent(self, event):
        super(CodeEditorWindow, self).paintEvent(event)
        mgr = getattr(self, "_fold_manager", None)
        if mgr is not None:
            mgr.paint_markers()

    def toggle_block_comment(self):
        if self.isReadOnly():
            return

        cursor = self.textCursor()
        had_selection = cursor.hasSelection()
        start = cursor.selectionStart()
        end = cursor.selectionEnd()

        cursor.beginEditBlock()
        try:
            cursor.setPosition(start)
            cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
            block_start = cursor.position()
            # A selection ending at the start of a line does not take that line.
            cursor.setPosition(end)
            if had_selection and end > start and cursor.atBlockStart():
                cursor.movePosition(QTextCursor.MoveOperation.Left)

            cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
            block_end = cursor.position()
            cursor.setPosition(block_start)
            cursor.setPosition(block_end, QTextCursor.MoveMode.KeepAnchor)

            # selectedText() separates lines with U+2029.
            lines = cursor.selectedText().split('\u2029')

            code_lines = [ln for ln in lines if ln.strip()]
            all_commented = bool(code_lines) and all(
                ln.lstrip().startswith("#") for ln in code_lines
            )

            new_lines = []
            for ln in lines:
                indent = ln[:len(ln) - len(ln.lstrip())]
                body = ln[len(indent):]
                if all_commented:
                    if body.startswith("# "):
                        body = body[2:]
                    elif body.startswith("#"):
                        body = body[1:]

                    new_lines.append(indent + body)
                elif ln.strip():
                    new_lines.append(indent + "# " + body)
                else:
                    new_lines.append(ln)

            new_text = '\n'.join(new_lines)
            cursor.insertText(new_text)

            if had_selection:
                new_end = cursor.position()
                cursor.setPosition(new_end - len(new_text.encode("utf-16-le")) // 2)
                cursor.setPosition(new_end, QTextCursor.MoveMode.KeepAnchor)
                self.setTextCursor(cursor)
        finally:
            cursor.endEditBlock()

    def increase_indent(self):
        """Indent the current line or selection one level."""
        cursor = self.textCursor()
        if not cursor.hasSelection():
            cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
            cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock,
                                QTextCursor.MoveMode.KeepAnchor)
            self.setTextCursor(cursor)

        self._indenter.onChangeSelectedBlocksIndent(increase=True)

    def decrease_indent(self):
        """Unindent the current line or selection one level."""
        cursor = self.textCursor()
        if not cursor.hasSelection():
            cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
            cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock,
                                QTextCursor.MoveMode.KeepAnchor)
            self.setTextCursor(cursor)

        self._indenter.onChangeSelectedBlocksIndent(increase=False)


class EditorWidget(QWidget):

    autosaved = Signal()

    def __init__(self, parent=None):
        super(EditorWidget, self).__init__(parent)

        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(10, 10, 10, 10)
        self.layout.setSpacing(0)

        self.vimModeIndication = QLabel()
        self.vimModeIndication.setAutoFillBackground(True)
        self.layout.addWidget(self.vimModeIndication)

        self.qpart = CodeEditorWindow()
        try:
            from .app import _load_config as _lc
            _ed = _lc().get("editor", {})
            self.qpart.vimModeEnabled  = bool(_ed.get("vim_mode", False))
            self.qpart.indentWidth     = int(_ed.get("tab_width", 4))
            self.qpart.completionEnabled = bool(_ed.get("autocomplete", True))
            self.qpart.apply_view_settings(_ed)
            if not _ed.get("line_numbers", True) and self.qpart._margins:
                self.qpart._margins[0].setVisible(False)
                self.qpart.updateViewport()
        except Exception:
            self.qpart.vimModeEnabled = False

        self.qpart.completionThreshold = 2
        if self.qpart._completer is not None:
            self.qpart._completer.setContextProvider(self._completion_words)

        self.layout.addWidget(self.qpart)

        from .folding import FoldManager
        self.fold_manager = FoldManager(self.qpart)
        self.qpart._fold_manager = self.fold_manager

        self.qpart.vimModeIndicationChanged.connect(self.onVimModeChanged)
        self.qpart.textChanged.connect(self.on_content_changed)

        # Combined here since setExtraSelections replaces the whole list.
        self._error_line = None
        self._debug_line = None
        self.qpart.textChanged.connect(self._render_extra_selections)
        self._word_match_re = None
        self.qpart.selectionChanged.connect(self._on_selection_changed)

        self._modified = False
        self.current_file = None

        self.autosave_timer = QTimer(self)
        self.autosave_timer.timeout.connect(self.autosave)
        try:
            minutes = _lc().get("editor", {}).get("autosave_minutes", 5)
        except Exception:
            minutes = 5

        self.set_autosave_minutes(minutes)

    def set_autosave_minutes(self, minutes):
        """Apply the auto save period. Zero turns it off."""
        try:
            minutes = max(0, min(60, int(minutes)))
        except (TypeError, ValueError):
            minutes = 5

        self.autosave_interval = minutes * 60000
        self.autosave_timer.stop()
        if self.autosave_interval:
            self.autosave_timer.start(self.autosave_interval)

    def disk_changed(self):
        """True when the file on disk changed since this tab last saw it."""
        if not self.current_file:
            return False

        known = getattr(self, "_disk_stamp", None)
        now = disk_stamp(self.current_file)
        return known is not None and now is not None and now != known

    def _completion_words(self):
        path = self.current_file
        if path and not path.lower().endswith(".py"):
            return None

        from . import completion
        cursor = self.qpart.textCursor()
        line = cursor.block().text()
        prefix = line[:py_offset(line, cursor.positionInBlock())]
        board_id, dirs = completion.host_context(path)
        return completion.complete(self.qpart.toPlainText(), cursor.blockNumber(),
                                   prefix, board_id, dirs)

    def is_Modified(self):
        return self._modified

    def on_content_changed(self):
        self._modified = True

    def onVimModeChanged(self, color, text):
        if color is not None:
            palette = self.vimModeIndication.palette()
            palette.setColor(QPalette.Window, color)
            self.vimModeIndication.setPalette(palette)
            self.vimModeIndication.setText(text)

    def openFile(self, filepath):
        """Load a file. Returns False for binary or unreadable files."""
        if os.path.isdir(filepath):
            return False

        try:
            try:
                content, self._text_format = read_text(filepath)
            except BinaryFileError:
                QMessageBox.information(
                    self, "Binary File",
                    f"{os.path.basename(filepath)} looks like a binary file, so it "
                    "was not opened as text. Editing it here would corrupt it.")
                return False

            self.qpart.setPlainText(content)

            try:
                firstLine = content.splitlines()[0] if content else None
                syntax_path = filepath
                if filepath.lower().endswith('.rova'):
                    syntax_path = filepath[:-5] + '.cpp'

                self.qpart.detectSyntax(sourceFilePath=syntax_path, firstLine=firstLine)
            except Exception:
                pass

            self.current_file = filepath
            self._disk_stamp = disk_stamp(filepath)
            self._modified = False
            return True

        except OSError as e:
            logging.warning(f"Error opening file '{filepath}': {e}")
        except Exception as e:
            logging.warning(f"Error opening file '{filepath}': {e}")

        return False

    def on_save(self):
        self._modified = False

    def _on_selection_changed(self):
        """Highlight every occurrence of a selected word."""
        import re as _re
        from PySide6.QtGui import QColor, QTextCharFormat

        cursor = self.qpart.textCursor()
        sel = cursor.selectedText()

        if sel and _re.fullmatch(r"[A-Za-z_]\w*", sel):
            self._word_match_re = _re.compile(r"\b" + _re.escape(sel) + r"\b")
        else:
            self._word_match_re = None

        self._render_extra_selections()

    _F_WORD  = "#3a4a2a"    # subtle olive, like Mu
    _F_DEBUG = "#1a3a5c"    # blue debug bar
    _F_ERROR = "#3d1a1a"    # red error line

    def _sel_for_line(self, line_number: int):
        """Position and length of a one based line, or None."""
        block = self.qpart.document().findBlockByLineNumber(line_number - 1)
        if not block.isValid():
            return None

        return block.position(), max(block.length() - 1, 1)

    def _render_extra_selections(self):
        """Draw word matches, the debug line and the error line."""
        from PySide6.QtGui import QColor, QTextCharFormat
        from PySide6.QtWidgets import QTextEdit

        def make(pos, length, colour, fg=None, full_width=False):
            cursor = QTextCursor(self.qpart.document())
            cursor.setPosition(pos)
            cursor.setPosition(pos + length, QTextCursor.MoveMode.KeepAnchor)
            sel = QTextEdit.ExtraSelection()
            sel.cursor = cursor
            fmt = QTextCharFormat()
            fmt.setBackground(QColor(colour))
            if fg:
                fmt.setForeground(QColor(fg))

            if full_width:
                fmt.setProperty(QTextCharFormat.Property.FullWidthSelection, True)

            sel.format = fmt
            return sel

        out = []
        if self._word_match_re is not None:
            text = self.qpart.toPlainText()
            for m in self._word_match_re.finditer(text):
                out.append(make(m.start(), m.end() - m.start(), self._F_WORD))

        if self._debug_line:
            sel = self._sel_for_line(self._debug_line)
            if sel:
                out.append(make(*sel, self._F_DEBUG, "#58a6ff", True))

        if self._error_line:
            sel = self._sel_for_line(self._error_line)
            if sel:
                out.append(make(*sel, self._F_ERROR, "#ff7b72", True))

        try:
            self.qpart._userExtraSelections = out
            self.qpart._updateExtraSelections()
        except AttributeError:
            self.qpart.setExtraSelections(
                [(s.cursor.selectionStart(),
                  s.cursor.selectionEnd() - s.cursor.selectionStart())
                 for s in out])

    def set_debug_line(self, line_number):
        """Show the blue executing line bar, or clear it with None."""
        self._debug_line = line_number
        self._render_extra_selections()

    def highlight_error_line(self, line_number: int):
        """Highlight a line red. Coexists with word highlighting."""
        doc = self.qpart.document()
        block = doc.findBlockByLineNumber(line_number - 1)
        if not block.isValid():
            return

        start = block.position()
        self._error_line = line_number
        self._render_extra_selections()
        cursor = self.qpart.textCursor()
        cursor.setPosition(start)
        self.qpart.setTextCursor(cursor)
        self.qpart.ensureCursorVisible()

    def clear_error_highlight(self):
        """Remove error highlighting (leaves any word highlight intact)."""
        self._error_line = None
        self._render_extra_selections()

    def highlight_debug_line(self, line_number: int):
        """Highlight executing line during debug."""
        doc = self.qpart.document()
        block = doc.findBlockByLineNumber(line_number - 1)
        if not block.isValid():
            return

        start = block.position()
        self._debug_line = line_number
        self._render_extra_selections()
        cursor = self.qpart.textCursor()
        cursor.setPosition(start)
        self.qpart.setTextCursor(cursor)
        self.qpart.ensureCursorVisible()

    def clear_debug_highlight(self):
        """Clear debug highlight."""
        self._debug_line = None
        self._render_extra_selections()

    def get_text(self):
        return self.qpart.toPlainText()

    def set_text(self, text):
        self.qpart.setPlainText(text)

    def autosave(self):
        if not (self.is_Modified() and self.current_file):
            return

        # Never autosave over a change made by another program.
        if self.disk_changed():
            return

        # Never autosave onto CIRCUITPY, every write reloads the board.
        try:
            from .circuitpython_mode import detect_circuitpy
            drive = detect_circuitpy()
            if drive:
                d = os.path.normcase(os.path.abspath(drive))
                f = os.path.normcase(os.path.abspath(self.current_file))
                if f == d or f.startswith(d + os.sep):
                    return
        except Exception:
            return

        self.saveFile()
        if not self._modified:
            self.autosaved.emit()

    def saveFile(self):
        try:
            from .circuitpython_mode import safe_write
            safe_write(self.current_file, self.get_text())
            self._disk_stamp = disk_stamp(self.current_file)
            self._modified = False
        except Exception:
            # Stay modified so a manual save can retry.
            pass

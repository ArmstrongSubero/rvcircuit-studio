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

import re
import time

from .common import (
    QTextEdit, QTimer, QColor, QTextCursor, Signal, Qt,
    CS_BG_DEEP, CS_TEXT, CS_SUCCESS, CS_DANGER, CS_WARNING, CS_ACCENT,
    set_ui_points, _MAC,
)
from PySide6.QtCore import QObject
from PySide6.QtGui import QTextCharFormat, QFont, QKeyEvent

try:
    import serial
    import serial.tools.list_ports
    HAS_SERIAL = True
except ImportError:
    HAS_SERIAL = False

_SGR_FG = {
    30: "#000000", 31: CS_DANGER,   32: CS_SUCCESS, 33: CS_WARNING,
    34: CS_ACCENT, 35: "#B794F6",   36: "#79C0FF",  37: CS_TEXT,
    90: "#666666", 91: "#FF7B72",   92: "#56D364",  93: "#E3B341",
    94: "#79C0FF", 95: "#D2A8FF",   96: "#56D364",  97: "#F0F6FC",
}
_DEFAULT_FG = CS_TEXT
_DEFAULT_BG = CS_BG_DEEP


def _decode_keep_incomplete(buf: bytes):
    """Decode buf as UTF-8, returning the text and any incomplete bytes."""
    try:
        return buf.decode("utf-8"), b""
    except UnicodeDecodeError as e:
        # An error at the very end is an incomplete character, keep it.
        if e.end >= len(buf) and e.start < len(buf):
            good = buf[:e.start].decode("utf-8", errors="replace")
            return good, buf[e.start:]

        return buf.decode("utf-8", errors="replace"), b""


def _resolve_mono_font(size: int) -> QFont:
    """Return the first installed monospace font."""
    from PySide6.QtGui import QFontDatabase
    try:
        available = set(QFontDatabase.families())
    except Exception:
        available = set()

    for name in ("JetBrains Mono NL", "JetBrains Mono", "Cascadia Mono",
                 "Consolas", "DejaVu Sans Mono", "Menlo", "Courier New"):
        if name in available:
            f = QFont(name)
            set_ui_points(f, size)
            f.setStyleHint(QFont.StyleHint.Monospace)
            return f

    try:
        f = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        set_ui_points(f, size)
        return f
    except Exception:
        f = QFont()
        f.setStyleHint(QFont.StyleHint.Monospace)
        set_ui_points(f, size)
        return f


class REPLWidget(QTextEdit):
    data_received = Signal(str)
    raw_run_finished = Signal()

    RAW_CHUNK = 256
    _RAW_BANNER = "raw REPL; CTRL-B to exit"
    RAW_CHUNK_MS = 10
    BOOT_WAIT_S = 2.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(False)
        self.setAcceptRichText(False)
        self.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        # Cap scrollback so hours of output do not slow the widget.
        self.document().setMaximumBlockCount(5000)

        font = _resolve_mono_font(10)
        self.setFont(font)
        self.document().setDefaultFont(font)
        self._mono_font = font

        palette = self.palette()
        from PySide6.QtGui import QPalette
        palette.setColor(QPalette.ColorRole.Base, QColor(CS_BG_DEEP))
        palette.setColor(QPalette.ColorRole.Text, QColor(CS_TEXT))
        self.setPalette(palette)

        self._serial     = None
        self._port       = None
        self._baud       = 115200
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(50)
        self._poll_timer.timeout.connect(self._poll_serial)

        self._utf8_buf   = b""
        self._pending_cr = False
        self._ansi_re    = re.compile(r'\x1b\[([0-9;]*)([A-Za-z])')
        self._cur_fg     = _DEFAULT_FG
        self._cur_bold   = False
        self._paste_mode = False
        self._debug_mode = False
        self._alt_screen = False
        self._dbg_hold   = ""   # partial debug frame carried across polls
        self._osc_hold   = ""   # partial OSC title sequence
        self._vt_cursor  = None  # terminal cursor, kept between reads
        self._raw_state  = None  # None, "enter" or "run" while running a file from memory
        self._raw_hold   = ""
        self._raw_ends   = 0
        self._raw_queue  = []
        self._raw_token  = 0
        self._raw_done_cb = None
        self._raw_out    = []
        self._raw_err    = []

        self._append_system("RV Circuit Studio CircuitPython REPL")
        self._append_system("Connect a CircuitPython board to get started.")

    def set_font_size(self, size: int):
        font = _resolve_mono_font(size)
        self._mono_font = font
        self._mono_size = size
        self.setFont(font)
        self.document().setDefaultFont(font)
        cursor = self.textCursor()
        cursor.select(QTextCursor.SelectionType.Document)
        fmt = QTextCharFormat()
        fmt.setFontPointSize(round(size * 4 / 3) if _MAC else size)
        fmt.setFontFamilies([font.family()])
        cursor.mergeCharFormat(fmt)
        cursor.clearSelection()
        self.setTextCursor(cursor)

    @staticmethod
    def open_no_reset(port: str, baud: int, **kwargs):
        """Open a port without pulsing RTS, so ESP32 boards do not reset."""
        ser = serial.Serial()
        ser.port = port
        ser.baudrate = baud
        for k, v in kwargs.items():
            setattr(ser, k, v)

        ser.dtr = False
        ser.rts = False
        ser.open()
        try:
            ser.dtr = True
        except (OSError, ValueError):
            pass

        return ser

    def connect(self, port: str, baud: int = 115200, no_reset: bool = False):
        if not HAS_SERIAL:
            self._append_error("pyserial not installed. Run: pip install pyserial")
            return False

        if self._serial and self._serial.is_open:
            self.disconnect()

        try:
            self._port   = port
            self._baud   = baud
            if no_reset:
                self._serial = self.open_no_reset(port, baud, timeout=0, write_timeout=2)
            else:
                self._serial = serial.Serial(port, baud, timeout=0, write_timeout=2)

            self._opened_at = time.monotonic()
            self._poll_timer.start()
            self._append_system(f"\nConnected to {port} at {baud} baud\n")
            return True
        except Exception as e:
            self._append_error(f"Connection failed: {e}")
            return False

    def disconnect(self):
        self._poll_timer.stop()
        self._raw_reset()
        if self._serial and self._serial.is_open:
            try:
                self._serial.close()
            except Exception:
                pass

        self._serial = None
        self._append_system("\nDisconnected.\n")

    @property
    def is_connected(self):
        return self._serial is not None and self._serial.is_open

    def send_interrupt(self):
        self._write_bytes(b'\x03')

    def send_soft_reboot(self):
        self._write_bytes(b'\x04')

    @property
    def raw_running(self):
        return self._raw_state is not None

    def run_raw(self, code: str, on_done=None) -> bool:
        """Run code from memory through the raw REPL."""
        if not self.is_connected:
            return False

        self._raw_done_cb = on_done
        self._raw_out = []
        self._raw_err = []
        code = code.replace("\r\n", "\n").replace("\r", "\n")
        data = code.encode("utf-8", errors="replace")
        # Opening the port can reset some boards, so let them boot first.
        since_open = time.monotonic() - getattr(self, "_opened_at", 0.0)
        boot_wait = max(0, int((self.BOOT_WAIT_S - since_open) * 1000))
        steps = [(b"", boot_wait), (b"\x02", 50), (b"\x03", 100), (b"\x03", 100),
                 (b"\r", 300), (b"\x01", 300)]
        for i in range(0, len(data), self.RAW_CHUNK):
            steps.append((data[i:i + self.RAW_CHUNK], self.RAW_CHUNK_MS))

        steps.append((b"\x04", 0))
        self._raw_token += 1
        self._raw_state = "enter"
        self._raw_hold = ""
        self._raw_ends = 0
        self._raw_queue = steps
        self._raw_send_next(self._raw_token)
        return True

    def stop_raw(self):
        if self._raw_state is not None:
            self._write_bytes(b"\x03")

    def _raw_send_next(self, token):
        if token != self._raw_token or not self._raw_queue:
            return

        data, wait = self._raw_queue.pop(0)
        if data:
            self._write_bytes(data)

        if self._raw_queue:
            QTimer.singleShot(wait, lambda: self._raw_send_next(token))
        else:
            QTimer.singleShot(4000, lambda: self._raw_check_started(token))

    def _raw_check_started(self, token):
        if token == self._raw_token and self._raw_state in ("enter", "ready"):
            cb = self._raw_done_cb
            self._raw_reset()
            self._write_bytes(b"\x02")
            if cb is not None:
                cb(None, "")
                return

            self._append_error("\nThe board did not answer. Run failed.\n")
            self.raw_run_finished.emit()

    def _raw_reset(self):
        self._raw_done_cb = None
        self._raw_state = None
        self._raw_hold = ""
        self._raw_ends = 0
        self._raw_queue = []
        self._raw_token += 1

    def _filter_raw(self, text: str) -> str:
        """Hide the raw REPL protocol, leaving the program's output."""
        buf = self._raw_hold + text
        self._raw_hold = ""
        if self._raw_state == "enter":
            at = buf.find(self._RAW_BANNER)
            if at == -1:
                self._raw_hold = buf[-len(self._RAW_BANNER):]
                return ""

            self._raw_state = "ready"
            buf = buf[at + len(self._RAW_BANNER):]

        if self._raw_state == "ready":
            at = buf.find("OK")
            if at == -1:
                self._raw_hold = buf[-1:] if buf.endswith("O") else ""
                return ""

            self._raw_state = "run"
            buf = buf[at + 2:]

        out = []
        quiet = self._raw_done_cb is not None
        for ch in buf:
            if ch == "\x04":
                self._raw_ends += 1
                if self._raw_ends == 2:
                    cb = self._raw_done_cb
                    result = ("".join(self._raw_out), "".join(self._raw_err))
                    self._raw_reset()
                    self._raw_drop_prompt = True
                    self._write_bytes(b"\x02")
                    if cb is not None:
                        QTimer.singleShot(0, lambda: cb(*result))
                    else:
                        QTimer.singleShot(0, self.raw_run_finished.emit)

                    break

                continue

            if quiet:
                (self._raw_out if self._raw_ends == 0 else self._raw_err).append(ch)
            else:
                out.append(ch)

        return "".join(out)

    def clear_output(self):
        self.clear()
        self._append_system("REPL cleared.")

    def keyPressEvent(self, event: QKeyEvent):
        key  = event.key()
        mods = event.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)

        if not self.is_connected:
            if key in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
                super().keyPressEvent(event)

            return

        if ctrl:
            if key == Qt.Key.Key_C:
                self._write_bytes(b'\x03')
                return
            elif key == Qt.Key.Key_D:
                self._write_bytes(b'\x04')
                return
            elif key == Qt.Key.Key_E:
                self._write_bytes(b'\x05')
                self._paste_mode = True
                return
            elif key == Qt.Key.Key_A:
                self.selectAll()
                return
            elif key == Qt.Key.Key_V:
                self.paste_to_board()
                return
            elif key == Qt.Key.Key_X:
                self.copy()
                return

        if key == Qt.Key.Key_Backspace:
            self._write_bytes(b'\x7f')
            return
        elif key == Qt.Key.Key_Return or key == Qt.Key.Key_Enter:
            self._write_bytes(b'\r\n')
            return
        elif key in (Qt.Key.Key_Up, Qt.Key.Key_Down,
                     Qt.Key.Key_Left, Qt.Key.Key_Right):
            self._write_bytes({
                Qt.Key.Key_Up:    b'\x1b[A',
                Qt.Key.Key_Down:  b'\x1b[B',
                Qt.Key.Key_Right: b'\x1b[C',
                Qt.Key.Key_Left:  b'\x1b[D',
            }[key])
            return
        elif key == Qt.Key.Key_Home:
            # Not Ctrl+A, which enters the raw REPL on an empty line.
            self._write_bytes(b'\x1b[H')
            return
        elif key == Qt.Key.Key_End:
            # Not Ctrl+E, which is paste mode.
            self._write_bytes(b'\x1b[F')
            return
        elif key == Qt.Key.Key_Tab:
            self._write_bytes(b'\t')
            return
        elif key == Qt.Key.Key_Delete:
            self._write_bytes(b'\x1b[3~')
            return

        text = event.text()
        if not text:
            return

        if ctrl:
            if len(text) == 1 and ord(text[0]) < 0x20:
                self._write_bytes(text.encode('latin-1'))

            return

        self._write_bytes(text.encode('utf-8', errors='replace'))

    def paste_to_board(self):
        """Paste to the board, using paste mode for several lines."""
        from PySide6.QtWidgets import QApplication
        data = QApplication.clipboard().text()
        if not data or not self.is_connected:
            return

        data = data.replace("\r\n", "\n").replace("\r", "\n")
        if "\n" in data.rstrip("\n"):
            self._write_bytes(b'\x05')                     # enter paste mode
            self._write_bytes(data.encode('utf-8', errors='replace'))
            self._write_bytes(b'\x04')                     # execute
        else:
            self._write_bytes(data.rstrip("\n").encode('utf-8', errors='replace'))

    def contextMenuEvent(self, event):
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        act_copy  = menu.addAction("Copy")
        act_paste = menu.addAction("Paste to Board")
        act_clear = menu.addAction("Clear")
        act_copy.setEnabled(self.textCursor().hasSelection())
        act_paste.setEnabled(self.is_connected)
        chosen = menu.exec(event.globalPos())
        if chosen is act_copy:
            self.copy()
        elif chosen is act_paste:
            self.paste_to_board()
        elif chosen is act_clear:
            self.clear()

    def _write_bytes(self, data: bytes):
        if self._serial and self._serial.is_open:
            try:
                self._serial.write(data)
            except Exception as e:
                self._append_error(f"Write error: {e}")
                self.disconnect()

    def _poll_serial(self):
        if not self._serial or not self._serial.is_open:
            return

        try:
            waiting = self._serial.in_waiting
            if waiting > 0:
                raw = self._serial.read(waiting)
                self._utf8_buf += raw
                text, self._utf8_buf = _decode_keep_incomplete(self._utf8_buf)
                if not text:
                    return

                pending_cr = getattr(self, "_pending_cr", False)
                if pending_cr:
                    text = "\r" + text
                    self._pending_cr = False

                if text.endswith("\r"):
                    self._pending_cr = True
                    text = text[:-1]

                text = text.replace("\r\n", "\n").replace("\r", "\n")
                if not text:
                    return

                if self._raw_state is not None:
                    text = self._filter_raw(text)
                    if not text:
                        return
                elif getattr(self, "_raw_drop_prompt", False):
                    self._raw_drop_prompt = False
                    if text.startswith(">") and not text.startswith(">>>"):
                        text = text[1:]

                    if not text:
                        return

                self.data_received.emit(text)
                if self._debug_mode:
                    shown = self._strip_debug_frames(text)
                    if shown:
                        self._process_vt100(shown)
                else:
                    self._process_vt100(text)
        except Exception as e:
            self._append_error(f"Read error: {e}")
            self.disconnect()

    def _process_vt100(self, text: str):
        text = text.replace('\x7f', '')
        import re as _re
        # The title sequence can be split across reads, so carry it forward.
        text = self._osc_hold + text
        self._osc_hold = ""
        text = _re.sub(r'\x1b\].*?(?:\x07|\x1b\\)', '', text)
        osc = text.rfind('\x1b]')
        if osc != -1:
            tail = text[osc:]
            if '\x07' not in tail and '\x1b\\' not in tail:
                if len(tail) < 512:
                    self._osc_hold = tail

                text = text[:osc]

        if not text:
            return

        pos = 0
        # The board moves the cursor and reprints the line, so overwrite.
        cursor = self._vt_cursor
        doc = self.document()
        if cursor is None or cursor.document() is not doc:
            cursor = QTextCursor(doc)
            cursor.movePosition(QTextCursor.MoveOperation.End)
            self._vt_cursor = cursor
        elif cursor.block() != doc.lastBlock():
            cursor.movePosition(QTextCursor.MoveOperation.End)

        while pos < len(text):
            ch = text[pos]

            if ch == '\x08':
                if not cursor.atBlockStart():
                    cursor.movePosition(QTextCursor.MoveOperation.Left)

                pos += 1
                continue

            if ch == '\n':
                cursor.movePosition(QTextCursor.MoveOperation.End)
                self._insert_text(cursor, '\n')
                pos += 1
                continue

            if ch == '\r':
                if text.startswith('\r\n', pos):
                    cursor.movePosition(QTextCursor.MoveOperation.End)
                    self._insert_text(cursor, '\n')
                    pos += 2
                elif pos + 1 == len(text):
                    pos += 1
                else:
                    cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
                    pos += 1

                continue

            next_special = len(text)
            for special in ('\x1b', '\x08', '\r', '\n'):
                idx = text.find(special, pos)
                if idx >= 0:
                    next_special = min(next_special, idx)

            if next_special == len(text):
                self._insert_text(cursor, text[pos:])
                break

            if next_special > pos:
                self._insert_text(cursor, text[pos:next_special])
                pos = next_special
                continue

            if text[pos] == '\x1b':
                m = self._ansi_re.match(text, pos)
                if m:
                    self._handle_csi(cursor, m.group(1), m.group(2))
                    pos = m.end()
                else:
                    pos += 1

        self.setTextCursor(QTextCursor(cursor))
        self.ensureCursorVisible()

    def _handle_csi(self, cursor: QTextCursor, params_str: str, cmd: str):
        params = [int(p) if p else 0 for p in params_str.split(';')] if params_str else [0]
        n = params[0] if params else 0

        if cmd == 'D':
            steps = min(max(n, 1), cursor.positionInBlock())
            cursor.movePosition(QTextCursor.MoveOperation.Left,
                                QTextCursor.MoveMode.MoveAnchor, steps)
        elif cmd == 'C':
            room = cursor.block().length() - 1 - cursor.positionInBlock()
            steps = min(max(n, 1), room)
            if steps > 0:
                cursor.movePosition(QTextCursor.MoveOperation.Right,
                                    QTextCursor.MoveMode.MoveAnchor, steps)
        elif cmd == 'm':
            self._handle_sgr(params)
        elif cmd == 'K':
            if n == 0:
                cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock,
                                    QTextCursor.MoveMode.KeepAnchor)
            elif n == 1:
                cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock,
                                    QTextCursor.MoveMode.KeepAnchor)
            elif n == 2:
                cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
                cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock,
                                    QTextCursor.MoveMode.KeepAnchor)

            cursor.removeSelectedText()
        elif cmd == 'J':
            if n == 2:
                self.clear()

    def _handle_sgr(self, params):
        if not params or params == [0]:
            self._cur_fg   = _DEFAULT_FG
            self._cur_bold = False
            return

        for code in params:
            if code == 0:
                self._cur_fg   = _DEFAULT_FG
                self._cur_bold = False
            elif code == 1:
                self._cur_bold = True
            elif code == 22:
                self._cur_bold = False
            elif code in _SGR_FG:
                self._cur_fg = _SGR_FG[code]

    def _insert_text(self, cursor: QTextCursor, text: str):
        if not text:
            return

        fmt = QTextCharFormat()
        fmt.setFont(self._mono_font)
        fmt.setForeground(QColor(self._cur_fg))
        if self._cur_bold:
            fmt.setFontWeight(QFont.Weight.Bold)
        else:
            fmt.setFontWeight(QFont.Weight.Normal)

        if text != '\n':
            room = cursor.block().length() - 1 - cursor.positionInBlock()
            if room > 0:
                cursor.movePosition(QTextCursor.MoveOperation.Right,
                                    QTextCursor.MoveMode.KeepAnchor,
                                    min(room, len(text)))

        cursor.insertText(text, fmt)

    def _append_system(self, text: str):
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        fmt = QTextCharFormat()
        fmt.setFont(self._mono_font)
        fmt.setForeground(QColor(CS_ACCENT))
        fmt.setFontItalic(True)
        cursor.mergeCharFormat(fmt)
        cursor.insertText(text + "\n")
        self.setTextCursor(cursor)
        self.ensureCursorVisible()

    def _append_error(self, text: str):
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        fmt = QTextCharFormat()
        fmt.setFont(self._mono_font)
        fmt.setForeground(QColor(CS_DANGER))
        cursor.mergeCharFormat(fmt)
        cursor.insertText(text + "\n")
        self.setTextCursor(cursor)
        self.ensureCursorVisible()

    _ALT_ON  = "\x1b[?1049h"
    _ALT_OFF = "\x1b[?1049l"
    _SIG_RE  = re.compile(r"\[(?:S|CW|CO)\][ \t]*\r?\n?")
    # Tokens that must not be split across reads.
    _WHOLE_TOKENS = ("\x1b[?1049h", "[S]\r\n", "[CW]\r\n", "[CO]\r\n")

    @classmethod
    def _partial_tail(cls, s: str) -> int:
        best = 0
        for tok in cls._WHOLE_TOKENS:
            for n in range(min(len(tok) - 1, len(s)), best, -1):
                if s.endswith(tok[:n]):
                    best = n
                    break

        return best

    def _strip_debug_frames(self, text: str) -> str:
        """Remove the debugger frames, leaving program output."""
        buf = self._dbg_hold + text
        out = []
        while True:
            start = buf.find(self._ALT_ON)
            if start == -1:
                out.append(buf)
                buf = ""
                break

            end = buf.find(self._ALT_OFF, start)
            if end == -1:
                out.append(buf[:start])
                buf = buf[start:]
                break

            out.append(buf[:start])
            buf = buf[end + len(self._ALT_OFF):]

        shown = "".join(out)

        n = self._partial_tail(shown)
        if n:
            buf = shown[-n:] + buf
            shown = shown[:-n]

        self._dbg_hold = buf
        if len(self._dbg_hold) > 4096:
            self._dbg_hold = ""

        return self._SIG_RE.sub("", shown)

    def _filter_debug_noise(self, text: str) -> str:
        """Strip debug protocol noise from display."""
        import re as _re
        text = _re.sub(r'\x1b\[\?1049h.*?\x1b\[\?1049l', '', text, flags=_re.DOTALL)
        text = text.replace('[S]', '').replace('[CW]', '').replace('[CO]', '')
        text = text.replace('==== Start Debugging ====', '')
        text = text.replace('==== End Debugging ====', '')
        text = _re.sub(r'from ide_debug_\w+ import \*', '', text)
        text = text.replace('\x03', '').replace('\x04', '')
        text = _re.sub(r'\n\s*\n', '\n', text)
        text = text.strip()
        if not text or text == '>>>' or text == '>>> ':
            return ''

        return text

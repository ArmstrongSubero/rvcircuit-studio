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

"""Code folding. Folding only hides lines."""

from .common import *
from qutepart import iterateBlocksFrom
from PySide6.QtCore import QObject, QRect, QPointF, QPoint
from PySide6.QtGui import QPolygonF, QTextCursor, QPainter, QColor, QBrush, QPen


FOLD_MAX_CHARS = 2000000


def _logical_lines(lines):
    """Split source into logical lines."""
    out = []
    in_str = None
    depth = 0
    start = None
    indent = 0
    kind = "code"
    for idx, line in enumerate(lines):
        if in_str is None and depth == 0 and start is None:
            stripped = line.strip()
            if not stripped:
                continue

            start = idx
            expanded = line.expandtabs(8)
            indent = len(expanded) - len(expanded.lstrip())
            if stripped.startswith("#"):
                kind = "comment"
            elif re.match(r"[rRbBuUfF]{0,2}(\"\"\"|''')", stripped):
                kind = "string"
            else:
                kind = "code"

        i = 0
        n = len(line)
        continued = False
        while i < n:
            c = line[i]
            if in_str is not None:
                if c == "\\":
                    i += 2
                    continue

                if line.startswith(in_str, i):
                    in_str = None
                    i += 3
                    continue

                i += 1
                continue

            if c == "#":
                break

            if c in "\"'":
                if line.startswith(c * 3, i):
                    in_str = c * 3
                    i += 3
                    continue

                j = i + 1
                while j < n and line[j] != c:
                    j += 2 if line[j] == "\\" else 1

                i = j + 1
                continue

            if c in "([{":
                depth += 1
            elif c in ")]}":
                depth = max(0, depth - 1)
            elif c == "\\" and i == n - 1:
                continued = True

            i += 1

        if in_str is None and depth == 0 and not continued:
            out.append((start, idx, indent, kind))
            start = None

    if start is not None:
        out.append((start, len(lines) - 1, indent, kind))

    return out


def _code_part(text):
    """Text of a line with any trailing comment removed (quote aware)."""
    in_q = None
    i = 0
    while i < len(text):
        c = text[i]
        if in_q:
            if c == "\\":
                i += 2
                continue

            if c == in_q:
                in_q = None
        elif c in "\"'":
            in_q = c
        elif c == "#":
            return text[:i]

        i += 1

    return text


def scan_regions(text):
    """Every foldable region by header line, zero based."""
    lines = text.split("\n")
    logical = _logical_lines(lines)
    regions = {}
    count = len(logical)
    for k, (first, last, indent, kind) in enumerate(logical):
        if kind == "comment":
            continue

        end = last
        header_end = _code_part(lines[last]).rstrip()
        if kind == "code" and header_end.endswith(":"):
            for j in range(k + 1, count):
                f2, l2, ind2, kind2 = logical[j]
                if kind2 == "comment":
                    continue

                if ind2 <= indent:
                    break

                end = l2

            region_kind = "block"
        elif kind == "string":
            region_kind = "string"
        else:
            region_kind = "brace"

        if end > first:
            regions[first] = (end, region_kind)

    return regions


class FoldMargin(QWidget, MarginMixin):
    """Gutter with fold triangles, beside the line numbers."""

    _W = 14

    def __init__(self, qpart, manager):
        QWidget.__init__(self, qpart)
        MarginMixin.__init__(self, qpart, "fold_area", 0)
        self._qpart = qpart
        self._mgr = manager
        self._hover = None
        self.setMouseTracking(True)

    def sizeHint(self):
        return QSize(self.width(), 0)

    def width(self):
        return self._W

    def _block_at(self, y):
        return self._qpart.cursorForPosition(QPoint(0, int(y))).block()

    def mouseMoveEvent(self, event):
        b = self._block_at(event.position().y()).blockNumber()
        hover = b if b in self._mgr.regions else None
        if hover != self._hover:
            self._hover = hover
            self.update()

        return QWidget.mouseMoveEvent(self, event)

    def leaveEvent(self, event):
        self._hover = None
        self.update()
        return QWidget.leaveEvent(self, event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            b = self._block_at(event.position().y()).blockNumber()
            if b in self._mgr.regions:
                self._mgr.toggle(b)

        return QWidget.mousePressEvent(self, event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        qpart = self._qpart
        block = qpart.firstVisibleBlock()
        top = qpart.blockBoundingGeometry(block).translated(qpart.contentOffset()).top()
        muted = QColor(CS_TEXT_MUTED)
        bright = QColor(CS_TEXT_BRIGHT)
        for block in iterateBlocksFrom(block):
            if top > event.rect().bottom():
                break

            height = qpart.blockBoundingGeometry(block).height()
            if block.isVisible() and height > 0:
                num = block.blockNumber()
                if num in self._mgr.regions:
                    folded = self._mgr.is_folded(num)
                    colour = bright if (folded or num == self._hover) else muted
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QBrush(colour))
                    line_h = min(height, qpart.fontMetrics().height())
                    cx = self._W / 2.0
                    cy = top + line_h / 2.0
                    s = 3.5
                    if folded:
                        tri = [QPointF(cx - s * 0.6, cy - s), QPointF(cx + s * 0.9, cy),
                               QPointF(cx - s * 0.6, cy + s)]
                    else:
                        tri = [QPointF(cx - s, cy - s * 0.6), QPointF(cx + s, cy - s * 0.6),
                               QPointF(cx, cy + s * 0.9)]

                    painter.drawPolygon(QPolygonF(tri))

            top += height

        painter.end()


class FoldManager(QObject):
    def __init__(self, qpart):
        super().__init__(qpart)
        self.qpart = qpart
        self.regions = {}
        self._folds = []          # header cursor and header text
        self._hidden = set()
        self._marker_rects = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self.refresh)
        qpart.textChanged.connect(self._timer.start)
        self._chars = qpart.document().characterCount()
        qpart.document().contentsChange.connect(self._on_contents_change)
        qpart.cursorPositionChanged.connect(self._reveal_cursor)
        qpart.viewport().installEventFilter(self)
        self.margin = FoldMargin(qpart, self)
        try:
            qpart.addMargin(self.margin)
        except Exception:
            pass

        self.refresh()

    def is_folded(self, header):
        return any(c.block().blockNumber() == header for c, _t in self._folds)

    def _on_contents_change(self, pos, removed, added):
        # Whole text replaced on load, so old folds no longer apply.
        if pos == 0 and removed > 0 and removed >= self._chars - 1:
            self._folds = []

        self._chars = self.qpart.document().characterCount()

    def refresh(self):
        # Very large files get no folding, rescanning them held the editor up.
        if self.qpart.document().characterCount() > FOLD_MAX_CHARS:
            if not self.regions and not self._folds and not self._hidden:
                return

            self.regions = {}
        else:
            self.regions = scan_regions(self.qpart.toPlainText())

        keep = []
        seen = set()
        for c, t in self._folds:
            b = c.block().blockNumber()
            if b in self.regions and b not in seen and c.block().text().strip() == t:
                seen.add(b)
                keep.append((c, t))

        self._folds = keep
        self._apply()

    def _hidden_lines(self):
        hidden = set()
        for c, _t in self._folds:
            h = c.block().blockNumber()
            if h in self.regions:
                hidden.update(range(h + 1, self.regions[h][0] + 1))

        return hidden

    def _apply(self):
        hidden = self._hidden_lines()
        # Never hide the line the cursor is on.
        line = self.qpart.textCursor().blockNumber()
        if line in hidden:
            self._folds = [(c, t) for c, t in self._folds
                           if not (c.block().blockNumber() < line
                                   <= self.regions.get(c.block().blockNumber(), (0,))[0])]
            hidden = self._hidden_lines()

        doc = self.qpart.document()
        changed = False
        block = doc.firstBlock()
        while block.isValid():
            want = block.blockNumber() not in hidden
            if block.isVisible() != want:
                block.setVisible(want)
                doc.markContentsDirty(block.position(), block.length())
                changed = True

            block = block.next()

        self._hidden = hidden
        if changed:
            self.qpart.viewport().update()
            self.qpart.updateGeometry()

        self.margin.update()

    def fold(self, header):
        if header in self.regions and not self.is_folded(header):
            block = self.qpart.document().findBlockByNumber(header)
            self._folds.append((QTextCursor(block), block.text().strip()))
            self._move_cursor_out(header)
            self._apply()

    def unfold(self, header):
        self._folds = [f for f in self._folds if f[0].block().blockNumber() != header]
        self._apply()

    def toggle(self, header):
        if self.is_folded(header):
            self.unfold(header)
        else:
            self.fold(header)

    def toggle_at_cursor(self):
        self.refresh()
        line = self.qpart.textCursor().blockNumber()
        if line in self.regions:
            self.toggle(line)
            return

        best = None
        for h, (last, _k) in self.regions.items():
            if h < line <= last and (best is None or h > best):
                best = h

        if best is not None:
            self.fold(best)

    def fold_all(self):
        self.refresh()
        doc = self.qpart.document()
        self._folds = []
        for h in sorted(self.regions):
            block = doc.findBlockByNumber(h)
            self._folds.append((QTextCursor(block), block.text().strip()))

        self._move_cursor_out(None)
        self._apply()

    def unfold_all(self):
        self._folds = []
        self._apply()

    def reveal_line(self, line):
        """Open any fold hiding a 0 based line."""
        if line in self._hidden:
            self._folds = [(c, t) for c, t in self._folds
                           if not (c.block().blockNumber() < line
                                   <= self.regions.get(c.block().blockNumber(), (0,))[0])]
            self._apply()

    def _move_cursor_out(self, header):
        """Put the caret on the fold header if folding would hide it."""
        cur = self.qpart.textCursor()
        line = cur.blockNumber()
        for c, _t in self._folds:
            h = c.block().blockNumber()
            if h < line <= self.regions.get(h, (h,))[0]:
                cur.setPosition(c.block().position() + len(c.block().text()))
                self.qpart.blockSignals(True)
                self.qpart.setTextCursor(cur)
                self.qpart.blockSignals(False)
                return

    def _reveal_cursor(self):
        self.reveal_line(self.qpart.textCursor().blockNumber())

    def paint_markers(self):
        """Draw a small ... box after each folded header line."""
        qpart = self.qpart
        self._marker_rects = []
        if not self._folds:
            return

        painter = QPainter(qpart.viewport())
        fm = qpart.fontMetrics()
        offset = qpart.contentOffset()
        view_h = qpart.viewport().height()
        for c, _t in self._folds:
            block = c.block()
            if not block.isVisible():
                continue

            geo = qpart.blockBoundingGeometry(block).translated(offset)
            if geo.bottom() < 0 or geo.top() > view_h:
                continue

            text = block.text()
            label = "..."
            x = int(geo.left() + qpart.document().documentMargin()
                    + fm.horizontalAdvance(text.expandtabs(qpart.indentWidth))
                    + fm.horizontalAdvance(" "))
            w = fm.horizontalAdvance(label) + 8
            h = fm.height()
            rect = QRect(x, int(geo.top()), w, h)
            painter.setPen(QPen(QColor(CS_ACCENT_SOFT)))
            painter.setBrush(QBrush(QColor(CS_SURFACE)))
            painter.drawRoundedRect(rect.adjusted(0, 1, 0, -1), 2, 2)
            painter.setPen(QColor(CS_TEXT_MUTED))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
            self._marker_rects.append((rect, block.blockNumber()))

        painter.end()

    def eventFilter(self, obj, event):
        if (event.type() == QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.LeftButton):
            pos = event.position().toPoint()
            for rect, header in self._marker_rects:
                if rect.contains(pos):
                    self.unfold(header)
                    return True

        return super().eventFilter(obj, event)

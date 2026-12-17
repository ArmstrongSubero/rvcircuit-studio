"""Bracket highlighter.
Calculates list of QTextEdit.ExtraSelection
"""

import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QTextEdit


def _pyColumn(text, qtColumn):
    """Index in text of a Qt column. Qt counts a character outside the
    basic plane, such as an emoji, as two columns."""
    if text.isascii():
        return min(qtColumn, len(text))
    raw = text.encode('utf-16-le', 'surrogatepass')[:2 * max(0, qtColumn)]
    return len(raw.decode('utf-16-le', 'ignore'))


def _qtColumn(text, pyColumn):
    """Qt column of the character at an index in text."""
    if text.isascii():
        return pyColumn
    return len(text[:pyColumn].encode('utf-16-le', 'surrogatepass')) // 2


class _TimeoutException(UserWarning):
    """Operation timeout happened
    """
    pass


class BracketHighlighter:
    """Bracket highliter.
    Calculates list of QTextEdit.ExtraSelection

    Currently, this class might be just a set of functions.
    Probably, it will contain instance specific selection colors later
    """
    _MAX_SEARCH_TIME_SEC = 0.02

    _START_BRACKETS = '({['
    _END_BRACKETS = ')}]'
    _ALL_BRACKETS = _START_BRACKETS + _END_BRACKETS
    _OPOSITE_BRACKET = dict( (bracket, oposite)
                    for (bracket, oposite) in zip(_START_BRACKETS + _END_BRACKETS, _END_BRACKETS + _START_BRACKETS))

    currentMatchedBrackets = None  # instance variable. None or ((block, columnIndex), (block, columnIndex))

    def _iterateDocumentCharsForward(self, block, startColumnIndex):
        """Traverse document forward. Yield (block, columnIndex, char)
        Raise _TimeoutException if time is over
        """
        # Check the time limit inside long lines too.
        endTime = time.time() + self._MAX_SEARCH_TIME_SEC
        text = block.text()
        for columnIndex in range(startColumnIndex, len(text)):
            if columnIndex % 2048 == 2047 and time.time() > endTime:
                raise _TimeoutException('Time is over')
            yield block, columnIndex, text[columnIndex]
        block = block.next()

        # Next lines
        while block.isValid():
            text = block.text()
            for columnIndex, char in enumerate(text):
                if columnIndex % 2048 == 2047 and time.time() > endTime:
                    raise _TimeoutException('Time is over')
                yield block, columnIndex, char

            if time.time() > endTime:
                raise _TimeoutException('Time is over')

            block = block.next()

    def _iterateDocumentCharsBackward(self, block, startColumnIndex):
        """Traverse document forward. Yield (block, columnIndex, char)
        Raise _TimeoutException if time is over
        """
        endTime = time.time() + self._MAX_SEARCH_TIME_SEC
        text = block.text()
        for n, columnIndex in enumerate(range(min(startColumnIndex, len(text)) - 1, -1, -1)):
            if n % 2048 == 2047 and time.time() > endTime:
                raise _TimeoutException('Time is over')
            yield block, columnIndex, text[columnIndex]
        block = block.previous()

        # Next lines
        while block.isValid():
            text = block.text()
            for n, columnIndex in enumerate(range(len(text) - 1, -1, -1)):
                if n % 2048 == 2047 and time.time() > endTime:
                    raise _TimeoutException('Time is over')
                yield block, columnIndex, text[columnIndex]

            if time.time() > endTime:
                raise _TimeoutException('Time is over')

            block = block.previous()

    def _findMatchingBracket(self, bracket, qpart, block, columnIndex):
        """Find matching bracket for the bracket.
        Return (block, columnIndex) or (None, None)
        Raise _TimeoutException, if time is over
        """
        if bracket in self._START_BRACKETS:
            charsGenerator = self._iterateDocumentCharsForward(block, columnIndex + 1)
        else:
            charsGenerator = self._iterateDocumentCharsBackward(block, columnIndex)

        depth = 1
        oposite = self._OPOSITE_BRACKET[bracket]
        for block, columnIndex, char in charsGenerator:
            if char != oposite and char != bracket:
                continue
            if qpart.isCode(block, columnIndex):
                if char == oposite:
                    depth -= 1
                    if depth == 0:
                        return block, columnIndex
                elif char == bracket:
                    depth += 1
        else:
            return None, None

    def _makeMatchSelection(self, block, columnIndex, matched):
        """Make matched or unmatched QTextEdit.ExtraSelection
        """
        selection = QTextEdit.ExtraSelection()

        if matched:
            bgColor = Qt.green
        else:
            bgColor = Qt.red

        selection.format.setBackground(bgColor)
        selection.cursor = QTextCursor(block)
        selection.cursor.setPosition(block.position() + _qtColumn(block.text(), columnIndex))
        selection.cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor)

        return selection

    def _highlightBracket(self, bracket, qpart, block, columnIndex):
        """Highlight bracket and matching bracket
        Return tuple of QTextEdit.ExtraSelection's
        """
        try:
            matchedBlock, matchedColumnIndex = self._findMatchingBracket(bracket, qpart, block, columnIndex)
        except _TimeoutException:  # not found, time is over
            return[] # highlight nothing

        if matchedBlock is not None:
            self.currentMatchedBrackets = ((block, columnIndex), (matchedBlock, matchedColumnIndex))
            return [self._makeMatchSelection(block, columnIndex, True),
                    self._makeMatchSelection(matchedBlock, matchedColumnIndex, True)]
        else:
            self.currentMatchedBrackets = None
            return [self._makeMatchSelection(block, columnIndex, False)]

    def extraSelections(self, qpart, block, columnIndex):
        """List of QTextEdit.ExtraSelection's, which highlighte brackets
        """
        blockText = block.text()
        columnIndex = _pyColumn(blockText, columnIndex)

        if columnIndex < len(blockText) and \
             blockText[columnIndex] in self._ALL_BRACKETS and \
             qpart.isCode(block, columnIndex):
            return self._highlightBracket(blockText[columnIndex], qpart, block, columnIndex)
        elif columnIndex > 0 and \
           blockText[columnIndex - 1] in self._ALL_BRACKETS and \
           qpart.isCode(block, columnIndex - 1):
            return self._highlightBracket(blockText[columnIndex - 1], qpart, block, columnIndex - 1)
        else:
            self.currentMatchedBrackets = None
            return []

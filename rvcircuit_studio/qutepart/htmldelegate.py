"""
htmldelegate --- QStyledItemDelegate delegate. Draws HTML
=========================================================
"""

from PySide6.QtWidgets import QApplication, QStyle, QStyledItemDelegate, \
                            QStyleOptionViewItem
from PySide6.QtGui import QAbstractTextDocumentLayout, \
                        QTextDocument, QPalette, QColor
from PySide6.QtCore import QSize, Qt

import re

# Strips colour from <font> tags so the selected row uses the selection
# colour.
_FONT_COLOR_RE = re.compile(r'\s*color\s*=\s*"[^"]*"', re.IGNORECASE)

_HTML_ESCAPE_TABLE = \
{
    "&": "&amp;",
    '"': "&quot;",
    "'": "&apos;",
    ">": "&gt;",
    "<": "&lt;",
    " ": "&nbsp;",
    "\t": "&nbsp;&nbsp;&nbsp;&nbsp;",
}


def htmlEscape(text):
    """Replace special HTML symbols with escase sequences
    """
    return "".join(_HTML_ESCAPE_TABLE.get(c,c) for c in text)


class HTMLDelegate(QStyledItemDelegate):
    """QStyledItemDelegate implementation. Draws HTML

    http://stackoverflow.com/questions/1956542/how-to-make-item-view-render-rich-html-text-in-qt/1956781#1956781
    """
    def paint(self, painter, option, index):

        try:
            option.state &= ~QStyle.State_HasFocus  # never draw focus rect

            options = QStyleOptionViewItem(option)
            self.initStyleOption(options, index)

            style = QApplication.style() if options.widget is None else options.widget.style()

            # option.text is empty in this PySide build, so read the model.
            itemHtml = index.data(Qt.ItemDataRole.DisplayRole)
            if itemHtml is None:
                itemHtml = ""
            selected = bool(option.state & QStyle.State_Selected)
            if selected:
                # Strip inline <font color> so our explicit text colour applies.
                itemHtml = _FONT_COLOR_RE.sub('', itemHtml)

            doc = QTextDocument()
            doc.setDocumentMargin(1)
            doc.setHtml(itemHtml)
            if options.widget is not None:
                doc.setDefaultFont(options.widget.font())

            options.text = ""

            # Fill every row; the list sits on the editor viewport and would
            # show code through it.
            painter.save()
            if selected:
                painter.fillRect(option.rect, QColor("#264f78"))  # selection bar
            else:
                painter.fillRect(option.rect, QColor("#15191E"))  # popup background
            painter.restore()

            ctx = QAbstractTextDocumentLayout.PaintContext()
            if selected:
                ctx.palette.setColor(QPalette.ColorRole.Text, QColor("#ffffff"))

            textRect = style.subElementRect(QStyle.SE_ItemViewItemText, options)
            painter.save()
            painter.translate(textRect.topLeft())
            doc.documentLayout().draw(painter, ctx)

            painter.restore()
        except RuntimeError as e:
            pass

    def sizeHint(self, option, index):
        """QStyledItemDelegate.sizeHint implementation
     """
        options = QStyleOptionViewItem(option)
        self.initStyleOption(options,index)

        doc = QTextDocument()
        doc.setDocumentMargin(1)
        #  bad long (multiline) strings processing doc.setTextWidth(options.rect.width())
        itemHtml = index.data(Qt.ItemDataRole.DisplayRole)
        if itemHtml is None:
            itemHtml = ""
        doc.setHtml(itemHtml)
        if options.widget is not None:
            doc.setDefaultFont(options.widget.font())
        # Use the document height so rows are not spaced out.
        docSize = doc.documentLayout().documentSize()
        return QSize(int(doc.idealWidth()), int(docSize.height()))
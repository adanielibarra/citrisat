"""Small helpers shared by the tabs: sections as inner tabs, labels with a
red asterisk for required data, a one-line hint per section, and a way to
take the user to the field that is missing."""

import html

from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtWidgets import (QLabel, QTabWidget, QVBoxLayout, QWidget,
                                 QScrollArea, QFrame)

from ..core.i18n import tr

STAR = ' <span style="color:#c0392b;"><b>*</b></span>'


def req_label(dlg, key, *args):
    """QLabel 'text *' (the asterisk in red), retranslatable."""
    lab = QLabel()
    lab.setTextFormat(Qt.TextFormat.RichText)
    dlg._t(lambda t: lab.setText(html.escape(t) + STAR), key, *args)
    return lab


def hint(dlg, key):
    lab = QLabel()
    lab.setWordWrap(True)
    lab.setStyleSheet("color: gray;")
    dlg._t(lab.setText, key)
    return lab


def legend(dlg):
    lab = QLabel()
    lab.setTextFormat(Qt.TextFormat.RichText)
    lab.setAlignment(Qt.AlignmentFlag.AlignRight)
    dlg._t(lambda t: lab.setText(STAR.strip() + " " + html.escape(t)),
           "ui.required")
    return lab


class Sections(QTabWidget):
    """Inner tabs ("apartados"). Each page scrolls if the window is small."""

    def __init__(self, dlg):
        super().__init__()
        self.dlg = dlg
        self.keys = []
        self.setDocumentMode(True)

    def page(self, title_key, hint_key=None, required=False):
        """Add a page and return its layout. required adds the asterisk
        to the page title."""
        inner = QWidget()
        v = QVBoxLayout(inner)
        if hint_key:
            v.addWidget(hint(self.dlg, hint_key))
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sc.setWidget(inner)
        self.addTab(sc, "")
        self.keys.append((title_key, required))
        self._title(len(self.keys) - 1)
        return v

    def _title(self, i):
        key, required = self.keys[i]
        self.setTabText(i, "%d · %s%s" % (i + 1, tr(key),
                                          " *" if required else ""))

    def retranslate(self):
        for i in range(len(self.keys)):
            self._title(i)


def go_to(sections, index, widget=None):
    """Show the section and put the cursor on the missing field, with a
    short red outline so it is easy to see."""
    sections.setCurrentIndex(index)
    if widget is None:
        return
    widget.setFocus()
    old = widget.styleSheet()
    widget.setStyleSheet((old + ";" if old else "")
                         + "border: 2px solid #c0392b;")
    QTimer.singleShot(2500, lambda: widget.setStyleSheet(old))

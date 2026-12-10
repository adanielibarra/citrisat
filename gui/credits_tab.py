"""Last tab: credits, as the end titles of a film."""

import html
import os

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QPixmap
from qgis.PyQt.QtWidgets import (QFrame, QHBoxLayout, QLabel, QScrollArea,
                                 QVBoxLayout, QWidget)

from ..core import fruit
from ..core.i18n import tr
from .translatable import Translatable

PLUGIN_DIR = os.path.dirname(os.path.dirname(__file__))
PLUGINS_PAGE = "https://plugins.qgis.org/plugins/user/adanielibarra/admin"


CSS = """
p { color: #e8e8f0; }
.small { color: #9aa3c0; font-size: 9pt; letter-spacing: 3px; }
.title { color: #ffd83a; font-size: 34pt; font-weight: 700;
         letter-spacing: 8px; }
.role { color: #9aa3c0; font-size: 9pt; letter-spacing: 3px; }
.name { color: #ffffff; font-size: 16pt; font-weight: 600;
        letter-spacing: 2px; }
.name2 { color: #ffffff; font-size: 12pt; }
.film { color: #ffffff; font-size: 11pt; font-weight: 600; }
.syn { color: #9aa3c0; font-size: 9pt; font-style: italic; }
a { color: #ffd83a; text-decoration: none; }
"""


def _pixmap(name, height):
    """The image files are used as they are; they are only scaled on screen
    (smoothly), never modified."""
    pm = QPixmap(os.path.join(PLUGIN_DIR, *name.split("/")))
    if pm.isNull():
        return pm
    return pm.scaledToHeight(height, Qt.TransformationMode.SmoothTransformation)


def _pic(name, height):
    lab = QLabel()
    lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lab.setPixmap(_pixmap(name, height))
    lab.setStyleSheet("background: transparent;")
    return lab


class CreditsTab(QWidget, Translatable):
    def __init__(self, parent=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setStyleSheet("QScrollArea, #creditsPage { background: #0b1020; }")
        page = QWidget()
        page.setObjectName("creditsPage")
        v = QVBoxLayout(page)
        v.setContentsMargins(16, 18, 16, 18)
        logos = QHBoxLayout()
        logos.addStretch(1)
        logos.addWidget(_pic("logos/uat.png", 40))
        logos.addSpacing(18)
        logos.addWidget(_pic("logos/fic.png", 40))
        logos.addStretch(1)
        v.addLayout(logos)
        self.top = self._text()
        v.addWidget(self.top)
        self.poster = QLabel()
        self.poster.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.poster.setStyleSheet("background: transparent;")
        v.addWidget(self.poster)
        fruit.on_change(self._fruit_changed)
        self.destroyed.connect(lambda *_: fruit.off_change(self._fruit_changed))
        self.body = self._text()
        v.addWidget(self.body)
        v.addStretch(1)
        sc.setWidget(page)
        outer.addWidget(sc)
        self._t(lambda _: self.render(), "tab.credits")

    @staticmethod
    def _text():
        lab = QLabel()
        lab.setTextFormat(Qt.TextFormat.RichText)
        lab.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        lab.setWordWrap(True)
        lab.setOpenExternalLinks(True)
        lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        lab.setStyleSheet("background: transparent;")
        return lab

    def _fruit_changed(self, *_):
        self.render()

    def render(self):
        e = html.escape
        cur = fruit.current()
        pm = QPixmap(fruit.image(cur))
        if not pm.isNull():
            self.poster.setPixmap(pm.scaledToHeight(220,
                                                    Qt.TransformationMode.SmoothTransformation))
        self.top.setText(
            '<style>%s</style><p class="small">%s</p>'
            % (CSS, e(tr("cr.present"))))
        self.body.setText("""<style>%(css)s</style>
<p class="title">CITRISAT</p>
<p class="small">%(tagline)s</p>
<p>&nbsp;</p>
<p class="role">%(by_role)s</p>
<p class="name">DANIEL IBARRA MARINAS</p>
<p>&nbsp;</p>
<p class="role">%(other)s</p>
<p><a href="%(page)s">%(all)s</a></p>
<p>&nbsp;</p>
<p class="syn">%(footer)s</p>""" % {
            "css": CSS,
            "tagline": e(tr("cr.tagline")),
            "by_role": e(tr("cr.by")),
            "other": e(tr("cr.other")),
            "page": PLUGINS_PAGE,
            "all": e(tr("cr.all")),
            "footer": e(tr("cr.footer.naranja" if cur == "naranja"
                           else "cr.footer")),
        })

    def html(self):
        return self.top.text() + self.body.text()

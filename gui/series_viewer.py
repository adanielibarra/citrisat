"""Series viewer: one plot panel per index for one parcel.

Drawn with QPainter (no matplotlib needed). Grey dots: observed medians.
Red crosses: outliers left out. Line: smoothed series. Shaded bands:
dates with an alert, coloured like the alerts layer.
"""

import os
from datetime import date

from qgis.PyQt.QtCore import Qt, QPointF, QRectF, pyqtSignal
from qgis.PyQt.QtGui import QColor, QPainter, QPen, QBrush, QFont
from qgis.PyQt.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QComboBox, QCheckBox,
    QPushButton, QLabel, QFileDialog, QSizePolicy)

from ..core.i18n import tr
from ..core.timeseries import (load_series, load_alerts, alert_spans,
                               STATUS_ORDER)
from .translatable import Translatable

ALERT_COLORS = {
    "decline_local": "#d7191c",
    "decline_no_nb": "#f17c4a",
    "decline_regional": "#fec980",
    "below_neighbours": "#9e6fb8",
}
DEFAULT_SHOWN = ("NDRE", "NDMI")


class SeriesPlot(QWidget):
    """Stacked panels, shared time axis."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.panels = []   # [(index, rows, alert_row)]
        self.setMinimumSize(560, 260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_data(self, panels):
        self.panels = panels
        self.update()

    # -------------------------------------------------- drawing
    def paintEvent(self, _e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        bg = pal.color(self.backgroundRole())
        fg = pal.color(self.foregroundRole())
        p.fillRect(self.rect(), bg)
        if not self.panels:
            p.setPen(fg)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, tr("tv.empty"))
            p.end()
            return
        dates = [r["date"] for _, rows, _ in self.panels for r in rows]
        d0, d1 = min(dates), max(dates)
        span = max(1, (d1 - d0).days)
        left, right, top, bottom = 64, 16, 8, 28
        n = len(self.panels)
        h = (self.height() - top - bottom) / float(n)
        w = self.width() - left - right

        def xof(d):
            return left + w * (d - d0).days / span

        small = QFont(self.font())
        small.setPointSizeF(max(7.0, small.pointSizeF() - 1))
        for k, (ix, rows, al) in enumerate(self.panels):
            y0 = top + k * h
            ph = h - 18  # room for the title
            box = QRectF(left, y0 + 16, w, ph - 4)
            vals = [r["value"] for r in rows
                    if r["value"] is not None and not r["outlier"]]
            vals += [r["smooth"] for r in rows if r["smooth"] is not None]
            if not vals:
                continue
            lo, hi = min(vals), max(vals)
            pad = (hi - lo) * 0.08 or 0.01
            lo, hi = lo - pad, hi + pad

            def yof(v):
                v = min(max(v, lo), hi)
                return box.bottom() - box.height() * (v - lo) / (hi - lo)

            # alert bands
            for code, a, b in alert_spans(rows):
                c = QColor(ALERT_COLORS.get(code, "#999999"))
                c.setAlpha(70)
                xa = xof(a) - 2
                xb = xof(b) + 2
                p.fillRect(QRectF(xa, box.top(), xb - xa, box.height()), c)
            # frame and y ticks
            grid = QColor(fg)
            grid.setAlpha(50)
            p.setPen(QPen(grid, 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(box)
            p.setFont(small)
            for t in range(5):
                v = lo + (hi - lo) * t / 4.0
                y = yof(v)
                p.setPen(QPen(grid, 1, Qt.PenStyle.DotLine))
                p.drawLine(QPointF(box.left(), y), QPointF(box.right(), y))
                p.setPen(fg)
                p.drawText(QRectF(0, y - 8, left - 6, 16),
                           Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "%.3f" % v)
            # year lines
            for yr in range(d0.year + 1, d1.year + 1):
                x = xof(date(yr, 1, 1))
                p.setPen(QPen(grid, 1, Qt.PenStyle.DashLine))
                p.drawLine(QPointF(x, box.top()), QPointF(x, box.bottom()))
            # observations
            dot = QColor(fg)
            dot.setAlpha(110)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(dot))
            for r in rows:
                if r["value"] is None or r["outlier"]:
                    continue
                p.drawEllipse(QPointF(xof(r["date"]), yof(r["value"])),
                              2.2, 2.2)
            p.setPen(QPen(QColor("#d7191c"), 1.6))
            for r in rows:
                if r["value"] is None or not r["outlier"]:
                    continue
                x, y = xof(r["date"]), yof(r["value"])
                p.drawLine(QPointF(x - 3, y - 3), QPointF(x + 3, y + 3))
                p.drawLine(QPointF(x - 3, y + 3), QPointF(x + 3, y - 3))
            # smoothed line
            line = QColor("#2c7bb6")
            p.setPen(QPen(line, 2))
            prev = None
            for r in rows:
                if r["smooth"] is None:
                    prev = None
                    continue
                pt = QPointF(xof(r["date"]), yof(r["smooth"]))
                if prev is not None:
                    p.drawLine(prev, pt)
                prev = pt
            # title
            p.setPen(fg)
            f = QFont(self.font())
            f.setBold(True)
            p.setFont(f)
            title = ix
            if al:
                title += "  ·  " + tr("st." + al["status"])
                if al.get("since"):
                    title += " " + tr("tv.since", al["since"])
                if al.get("combo") not in (None, "", "ok") and ix == "NDRE":
                    title += "  ·  " + tr("cb." + al["combo"])
            p.drawText(QRectF(left, y0, w, 16),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, title)
        # x axis labels (years)
        p.setFont(small)
        p.setPen(fg)
        yb = self.height() - bottom + 4
        for yr in range(d0.year, d1.year + 1):
            a = max(d0, date(yr, 1, 1))
            b = min(d1, date(yr, 12, 31))
            if b < a:
                continue
            xm = (xof(a) + xof(b)) / 2
            p.drawText(QRectF(xm - 30, yb, 60, 16), Qt.AlignmentFlag.AlignCenter, str(yr))
        p.end()


class SeriesViewer(QDialog, Translatable):
    """Non-modal window: parcel selector, index checkboxes, plot."""
    parcelChanged = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.Window)
        self._t(self.setWindowTitle, "tv.title")
        self.resize(900, 620)
        self.data = {}
        self.alerts = {}
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(self._lbl("tv.parcel"))
        self.btn_prev = QPushButton("◀")
        self.btn_next = QPushButton("▶")
        for b in (self.btn_prev, self.btn_next):
            b.setFixedWidth(32)
        self.cb_parcel = QComboBox()
        self.cb_parcel.setMinimumWidth(260)
        top.addWidget(self.btn_prev)
        top.addWidget(self.cb_parcel, 1)
        top.addWidget(self.btn_next)
        self.idx_row = QHBoxLayout()
        top.addLayout(self.idx_row)
        self.btn_png = QPushButton()
        self._t(self.btn_png.setText, "tv.png")
        top.addWidget(self.btn_png)
        lay.addLayout(top)
        self.plot = SeriesPlot(self)
        lay.addWidget(self.plot, 1)
        legend = self._lbl("tv.legend")
        legend.setWordWrap(True)
        lay.addWidget(legend)
        self.idx_checks = {}
        self.cb_parcel.currentIndexChanged.connect(self._redraw)
        self.btn_prev.clicked.connect(lambda: self._step(-1))
        self.btn_next.clicked.connect(lambda: self._step(1))
        self.btn_png.clicked.connect(self.save_png)

    def _lbl(self, key):
        lab = QLabel()
        self._t(lab.setText, key)
        return lab

    # -------------------------------------------------- data
    def load(self, series_csv, alerts_csv=None):
        self.data = load_series(series_csv)
        alerts_csv = alerts_csv or os.path.join(
            os.path.dirname(series_csv), "alertas_parcelas.csv")
        self.alerts = load_alerts(alerts_csv)
        from ..core.indices import INDICES
        have = {ix for _, ix in self.data}
        indices = [i for i in INDICES if i in have] + sorted(
            have - set(INDICES))
        for c in self.idx_checks.values():
            self.idx_row.removeWidget(c)
            c.deleteLater()
        self.idx_checks = {}
        for ix in indices:
            c = QCheckBox(ix)
            c.setChecked(ix in DEFAULT_SHOWN or len(indices) == 1)
            c.toggled.connect(self._redraw)
            self.idx_checks[ix] = c
            self.idx_row.addWidget(c)
        if not any(c.isChecked() for c in self.idx_checks.values()) \
                and self.idx_checks:
            next(iter(self.idx_checks.values())).setChecked(True)
        self._fill_parcels()

    def _priority(self, pid):
        """Parcels with alerts first (by the NDRE status if there is one)."""
        for ix in ("NDRE",) + tuple(sorted({i for _, i in self.data})):
            a = self.alerts.get((pid, ix))
            if a:
                return STATUS_ORDER.index(a["status"]), a["status"]
        return len(STATUS_ORDER), ""

    def _fill_parcels(self):
        pids = sorted({pid for pid, _ in self.data},
                      key=lambda q: (self._priority(q)[0], q))
        self.cb_parcel.blockSignals(True)
        self.cb_parcel.clear()
        for pid in pids:
            st = self._priority(pid)[1]
            label = pid + ("   (%s)" % tr("st." + st) if st else "")
            self.cb_parcel.addItem(label, pid)
        self.cb_parcel.blockSignals(False)
        self._redraw()

    def show_parcel(self, pid):
        i = self.cb_parcel.findData(str(pid))
        if i >= 0:
            self.cb_parcel.setCurrentIndex(i)

    def current_parcel(self):
        return self.cb_parcel.currentData()

    def _step(self, d):
        n = self.cb_parcel.count()
        if n:
            self.cb_parcel.setCurrentIndex(
                (self.cb_parcel.currentIndex() + d) % n)

    def _redraw(self, *_):
        pid = self.cb_parcel.currentData()
        panels = []
        if pid is not None:
            for ix, c in self.idx_checks.items():
                if c.isChecked() and (pid, ix) in self.data:
                    al = self.alerts.get((pid, ix))
                    if ix == "NDRE" and al is not None:
                        al = dict(al)
                    panels.append((ix, self.data[(pid, ix)], al))
            self.parcelChanged.emit(str(pid))
        self.plot.set_data(panels)

    def save_png(self, path=None):
        pid = self.cb_parcel.currentData() or "serie"
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self, "CitriSat", "serie_%s.png" % pid, "PNG (*.png)")
        if path:
            self.plot.grab().save(path, "PNG")
        return path

    def _retranslate_extra(self):
        cur = self.cb_parcel.currentData()
        if self.data:
            self._fill_parcels()
            self.show_parcel(cur)

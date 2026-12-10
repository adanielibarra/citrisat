"""Tab 3: time series per parcel and anomalies (modules 4+5)."""

import math
import os

from qgis.core import (
    QgsApplication, QgsCategorizedSymbolRenderer, QgsCoordinateReferenceSystem,
    QgsCoordinateTransform, QgsFeature, QgsField, QgsFillSymbol,
    QgsGeometry, QgsMarkerSymbol, QgsPalLayerSettings, QgsPointXY,
    QgsProject, QgsRendererCategory, QgsSettings, QgsVectorLayer,
    QgsVectorLayerSimpleLabeling)
from qgis.gui import QgsFileWidget
from qgis.PyQt.QtCore import QVariant
from qgis.PyQt.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QGroupBox, QCheckBox,
    QDoubleSpinBox, QSpinBox, QComboBox, QPushButton, QPlainTextEdit,
    QProgressBar, QMessageBox, QLabel)

from ..core.indices import INDICES
from ..core.timeseries import DEFAULTS, STATUS_ORDER, COMBO_ORDER
from ..core.task import SeriesTask
from ..core.i18n import tr
from .translatable import Translatable
from .ui import Sections, go_to, legend, req_label

SETTINGS = "CitriSat/"
COLORS = {
    "decline_local": "#d7191c",
    "decline_no_nb": "#f17c4a",
    "decline_regional": "#fec980",
    "below_neighbours": "#9e6fb8",
    "ok": "#4dac26",
    "no_baseline": "#bdbdbd",
}
COMBO_COLORS = {
    "chl_only": "#d7191c",
    "chl_water_unclear": "#f17c4a",
    "chl_and_water": "#2c7bb6",
    "water_only": "#abd9e9",
    "ok": "#4dac26",
    "no_baseline": "#bdbdbd",
}


def utm_crs(lon, lat):
    zone = int((lon + 180) // 6) + 1
    return QgsCoordinateReferenceSystem(
        "EPSG:%d" % ((32600 if lat >= 0 else 32700) + zone))


class SeriesDialog(QDialog, Translatable):
    def __init__(self, iface, indices_tab=None, parent=None):
        super().__init__(parent)
        self.iface = iface
        self.ix_tab = indices_tab  # layer, field and selection come from it
        self.task = None
        self.viewer = None
        self.alert_layer = None
        self._t(self.setWindowTitle, "tab.series")
        self._build()
        s = QgsSettings()
        out = s.value(SETTINGS + "out_dir", "")
        if out:
            self.set_folder(out)

    # ------------------------------------------------------------ build
    def _build(self):
        lay = QVBoxLayout(self)
        self.sections = Sections(self)
        lay.addWidget(self.sections, 1)

        # ---- 1 · data
        v = self.sections.page("ts.sec.data", "ts.sec.data.hint",
                               required=True)
        g = QGroupBox()
        f = QFormLayout(g)
        self.fw_table = QgsFileWidget()
        self.fw_table.setFilter("CSV (*.csv)")
        self._t(self.fw_table.setToolTip, "ts.table.tip")
        f.addRow(req_label(self, "ts.table.req"), self.fw_table)
        note = self._lbl("ts.layer.note")
        note.setWordWrap(True)
        f.addRow("", note)
        v.addWidget(g)
        v.addStretch(1)

        # ---- 2 · smoothing
        v = self.sections.page("ts.sec.smooth", "ts.sec.smooth.hint")
        g2 = QGroupBox()
        f2 = QFormLayout(g2)
        self.sp_hw = self._spin(5, 120, DEFAULTS["half_window"], "ts.days")
        self._t(self.sp_hw.setToolTip, "ts.hw.tip")
        self.sp_order = QSpinBox()
        self.sp_order.setRange(1, 3)
        self.sp_order.setValue(DEFAULTS["order"])
        self.chk_out = QCheckBox()
        self._t(self.chk_out.setText, "ts.outliers")
        self.chk_out.setChecked(DEFAULTS["outliers"])
        self._t(self.chk_out.setToolTip, "ts.outliers.tip")
        f2.addRow(self._lbl("ts.hw"), self.sp_hw)
        f2.addRow(self._lbl("ts.order"), self.sp_order)
        f2.addRow("", self.chk_out)
        v.addWidget(g2)
        v.addStretch(1)

        # ---- 3 · anomalies and alerts
        v = self.sections.page("ts.sec.anom", "ts.sec.anom.hint")
        g3 = QGroupBox()
        f3 = QFormLayout(g3)
        self.sp_clim = self._spin(5, 60, DEFAULTS["clim_window"], "ts.days")
        self._t(self.sp_clim.setToolTip, "ts.clim.tip")
        self.sp_years = QSpinBox()
        self.sp_years.setRange(1, 10)
        self.sp_years.setValue(DEFAULTS["min_years"])
        self.sp_rad = QDoubleSpinBox()
        self.sp_rad.setRange(100, 50000)
        self.sp_rad.setDecimals(0)
        self.sp_rad.setSingleStep(500)
        self.sp_rad.setValue(DEFAULTS["nb_radius"])
        self.sp_rad.setSuffix(" m")
        self.sp_minnb = QSpinBox()
        self.sp_minnb.setRange(1, 50)
        self.sp_minnb.setValue(DEFAULTS["min_neighbours"])
        self.sp_thr = QDoubleSpinBox()
        self.sp_thr.setRange(-5, -0.5)
        self.sp_thr.setSingleStep(0.1)
        self.sp_thr.setValue(DEFAULTS["threshold"])
        self.sp_k = QSpinBox()
        self.sp_k.setRange(1, 10)
        self.sp_k.setValue(DEFAULTS["min_consecutive"])
        f3.addRow(self._lbl("ts.clim"), self.sp_clim)
        f3.addRow(self._lbl("ts.minyears"), self.sp_years)
        f3.addRow(self._lbl("ts.radius"), self.sp_rad)
        f3.addRow(self._lbl("ts.minnb"), self.sp_minnb)
        f3.addRow(self._lbl("ts.thr"), self.sp_thr)
        f3.addRow(self._lbl("ts.consec"), self.sp_k)
        v.addWidget(g3)
        v.addStretch(1)

        # ---- 4 · indices and map
        v = self.sections.page("ts.sec.map", "ts.sec.map.hint",
                               required=True)
        g4 = QGroupBox()
        v4 = QVBoxLayout(g4)
        v4.addWidget(req_label(self, "ix.indices.req"))
        row = QHBoxLayout()
        self.idx_checks = {}
        for name in INDICES:
            c = QCheckBox(name)
            c.setChecked(True)
            self.idx_checks[name] = c
            row.addWidget(c)
        row.addStretch(1)
        v4.addLayout(row)
        f4 = QFormLayout()
        self.cb_map = QComboBox()
        self.cb_map.addItems(list(INDICES))
        self.cb_map.setCurrentText("NDRE")
        f4.addRow(self._lbl("ts.mapindex"), self.cb_map)
        v4.addLayout(f4)
        self.chk_add = QCheckBox()
        self._t(self.chk_add.setText, "ts.addmap")
        self.chk_add.setChecked(True)
        v4.addWidget(self.chk_add)
        v.addWidget(g4)
        v.addStretch(1)

        # ---- 5 · field sampling
        v = self.sections.page("ts.sec.sampling", "ts.sec.sampling.hint")
        g5 = QGroupBox()
        f5 = QFormLayout(g5)
        self.sp_cases = QSpinBox()
        self.sp_cases.setRange(1, 200)
        self.sp_cases.setValue(10)
        self.sp_ctrl = QSpinBox()
        self.sp_ctrl.setRange(0, 5)
        self.sp_ctrl.setValue(1)
        self._t(self.sp_ctrl.setToolTip, "smp.controls.tip")
        self.sp_cdist = QDoubleSpinBox()
        self.sp_cdist.setRange(100, 50000)
        self.sp_cdist.setDecimals(0)
        self.sp_cdist.setSingleStep(500)
        self.sp_cdist.setValue(5000)
        self.sp_cdist.setSuffix(" m")
        self.btn_smp = QPushButton()
        self._t(self.btn_smp.setText, "smp.run")
        self.btn_smp.clicked.connect(self.make_sampling)
        f5.addRow(self._lbl("smp.maxcases"), self.sp_cases)
        f5.addRow(self._lbl("smp.controls"), self.sp_ctrl)
        f5.addRow(self._lbl("smp.maxdist"), self.sp_cdist)
        f5.addRow(self.btn_smp)
        v.addWidget(g5)
        v.addStretch(1)

        # ---- always visible
        run = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setVisible(False)
        self.btn_run = QPushButton()
        self._t(self.btn_run.setText, "ts.run")
        self.btn_run.clicked.connect(self.run)
        self.btn_cancel = QPushButton()
        self._t(self.btn_cancel.setText, "cancel")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(
            lambda: self.task and self.task.cancel())
        self.btn_view = QPushButton()
        self._t(self.btn_view.setText, "ts.view")
        self._t(self.btn_view.setToolTip, "ts.view.tip")
        self.btn_view.clicked.connect(lambda: self.open_viewer())
        run.addWidget(self.progress, 1)
        run.addWidget(self.btn_run)
        run.addWidget(self.btn_cancel)
        run.addWidget(self.btn_view)
        lay.addLayout(run)
        lay.addWidget(legend(self))
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(110)
        lay.addWidget(self.log)

    def _spin(self, lo, hi, val, suffix_key):
        sp = QDoubleSpinBox()
        sp.setRange(lo, hi)
        sp.setDecimals(0)
        sp.setValue(val)
        self._t(sp.setSuffix, suffix_key)
        return sp

    def _lbl(self, key):
        lab = QLabel()
        self._t(lab.setText, key)
        return lab

    def _msg(self, t):
        self.log.appendPlainText(t)

    def set_folder(self, folder):
        """Accepts the download folder or its indices/ subfolder."""
        for p in (os.path.join(folder, "indices", "indices_parcelas.csv"),
                  os.path.join(folder, "indices_parcelas.csv")):
            if os.path.exists(p):
                self.fw_table.setFilePath(p)
                return
        self.fw_table.setFilePath(
            os.path.join(folder, "indices", "indices_parcelas.csv"))

    # ------------------------------------------------------------ parcels
    def _layer_feats(self):
        t = self.ix_tab
        if t is None:
            return None, None, []
        layer = t.cb_layer.currentLayer()
        if layer is None:
            return None, None, []
        field = t.cb_field.currentField()
        feats = (layer.selectedFeatures() if t.chk_sel.isChecked()
                 else list(layer.getFeatures()))
        feats = [f for f in feats if f.hasGeometry()
                 and not f.geometry().isEmpty()]
        return layer, field, feats

    def centroids(self, layer, field, feats):
        """{str(parcel_id): (x, y)} in the UTM zone of the parcels."""
        if not feats:
            return {}
        prj = QgsProject.instance()
        to_ll = QgsCoordinateTransform(
            layer.crs(), QgsCoordinateReferenceSystem("EPSG:4326"), prj)
        pts = []
        for f in feats:
            c = f.geometry().centroid().asPoint()
            pts.append(to_ll.transform(c))
        lon = sum(p.x() for p in pts) / len(pts)
        lat = sum(p.y() for p in pts) / len(pts)
        to_utm = QgsCoordinateTransform(
            QgsCoordinateReferenceSystem("EPSG:4326"), utm_crs(lon, lat), prj)
        out = {}
        for f, p in zip(feats, pts):
            q = to_utm.transform(p)
            pid = f[field] if field else f.id()
            out[str(pid)] = (q.x(), q.y())
        return out

    # ------------------------------------------------------------ run
    def run(self):
        if self.task is not None:
            return
        table = self.fw_table.filePath()
        if (not table or not os.path.exists(table)) and self.ix_tab:
            # indices may have been computed after the path was filled
            self.set_folder(self.ix_tab.fw_in.filePath())
            table = self.fw_table.filePath()
        if not table or not os.path.exists(table):
            go_to(self.sections, 0, self.fw_table.lineEdit())
            QMessageBox.warning(self, "CitriSat", tr("ts.err.table", table))
            return
        wanted = [k for k, c in self.idx_checks.items() if c.isChecked()]
        if not wanted:
            go_to(self.sections, 3)
            QMessageBox.warning(self, "CitriSat", tr("ix.err.noidx"))
            return
        try:
            layer, field, feats = self._layer_feats()
            cent = self.centroids(layer, field, feats)
        except Exception as e:  # odd geometries or CRS
            self._msg(tr("error", e))
            layer, field, feats, cent = None, None, [], {}
        if not cent:
            self._msg(tr("ts.msg.nonb"))
        self._job = (layer, field, feats)
        self.log.clear()
        self._msg(tr("ts.msg.start", ", ".join(wanted)))
        self.task = SeriesTask(
            table, cent, wanted,
            half_window=self.sp_hw.value(), order=self.sp_order.value(),
            outliers=self.chk_out.isChecked(),
            clim_window=self.sp_clim.value(),
            min_years=self.sp_years.value(), nb_radius=self.sp_rad.value(),
            min_neighbours=self.sp_minnb.value(),
            threshold=self.sp_thr.value(),
            min_consecutive=self.sp_k.value())
        self.task.message.connect(self._msg)
        self.task.taskCompleted.connect(self._done)
        self.task.taskTerminated.connect(self._done)
        self.btn_run.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.progress.setVisible(True)
        QgsApplication.taskManager().addTask(self.task)

    def _done(self):
        t = self.task
        self.btn_run.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.progress.setVisible(False)
        if t.error:
            self._msg(tr("error", t.error))
            QMessageBox.critical(self, "CitriSat", t.error)
        elif t.result:
            series_csv, alerts_csv, _, alert_rows = t.result
            self.last_rows = alert_rows
            if self.chk_add.isChecked():
                self._load_tables(series_csv, alerts_csv)
                self._alerts_layer(alert_rows)
            if self.viewer is not None and self.viewer.isVisible():
                self.open_viewer()
        else:
            self._msg(tr("ts.msg.cancel"))
        self.task = None

    def _load_tables(self, *paths):
        for p in paths:
            uri = "file:///%s?delimiter=,&detectTypes=yes" % \
                p.replace("\\", "/").lstrip("/")
            name = os.path.splitext(os.path.basename(p))[0]
            lyr = QgsVectorLayer(uri, name, "delimitedtext")
            if lyr.isValid():
                QgsProject.instance().addMapLayer(lyr)

    def _alerts_layer(self, alert_rows):
        layer, field, feats = self._job
        if layer is None or not feats:
            return
        ix = self.cb_map.currentText()
        by_pid = {a["parcel_id"]: a for a in alert_rows if a["index"] == ix}
        if not by_pid:
            return
        # the combined label lives on the chlorophyll index rows
        combo = {a["parcel_id"]: a for a in alert_rows
                 if a["index"] == DEFAULTS["chl_index"] and a["combo"]}
        mem = QgsVectorLayer("Polygon?crs=%s" % layer.crs().authid(),
                             tr("ts.layername", ix), "memory")
        pr = mem.dataProvider()
        pr.addAttributes([
            QgsField("parcel_id", QVariant.String),
            QgsField("index", QVariant.String),
            QgsField("status", QVariant.String),
            QgsField("estado", QVariant.String),
            QgsField("since", QVariant.String),
            QgsField("last_date", QVariant.String),
            QgsField("last_smooth", QVariant.Double),
            QgsField("z_clim_last", QVariant.Double),
            QgsField("z_nb_last", QVariant.Double),
            QgsField("water_state", QVariant.String),
            QgsField("agua", QVariant.String),
            QgsField("combo", QVariant.String),
            QgsField("clorofila_agua", QVariant.String)])
        mem.updateFields()
        out = []
        for f in feats:
            pid = str(f[field] if field else f.id())
            a = by_pid.get(pid)
            if a is None:
                continue
            nf = QgsFeature(mem.fields())
            nf.setGeometry(f.geometry())

            def num(v):
                return None if v in ("", None) else float(v)
            nf.setAttributes([
                pid, ix, a["status"], tr("st." + a["status"]), a["since"],
                a["last_date"], num(a["last_smooth"]),
                num(a["z_clim_last"]), num(a["z_nb_last"])]
                + self._combo_attrs(combo.get(pid)))
            out.append(nf)
        pr.addFeatures(out)
        cats = []
        for st in STATUS_ORDER:
            sym = QgsFillSymbol.createSimple({
                "color": COLORS[st], "outline_color": "#333333",
                "outline_width": "0.3"})
            cats.append(QgsRendererCategory(st, sym, tr("st." + st)))
        mem.setRenderer(QgsCategorizedSymbolRenderer("status", cats))
        if combo:
            # a second style, chosen in Layer properties > Style
            sm = mem.styleManager()
            name_st, name_cb = tr("ts.style.status"), tr("ts.style.combo")
            sm.renameStyle(sm.currentStyle(), name_st)
            sm.addStyleFromLayer(name_cb)
            sm.setCurrentStyle(name_cb)
            cats = []
            for c in COMBO_ORDER:
                sym = QgsFillSymbol.createSimple({
                    "color": COMBO_COLORS[c], "outline_color": "#333333",
                    "outline_width": "0.3"})
                cats.append(QgsRendererCategory(c, sym, tr("cb." + c)))
            mem.setRenderer(QgsCategorizedSymbolRenderer("combo", cats))
            sm.setCurrentStyle(name_st)
        QgsProject.instance().addMapLayer(mem)
        self.alert_layer = mem
        mem.selectionChanged.connect(self._on_select)

    def _on_select(self, selected, *_):
        lyr = self.alert_layer
        if lyr is None or not selected:
            return
        f = lyr.getFeature(selected[-1])
        if f.isValid():
            self.open_viewer(str(f["parcel_id"]))

    def series_csv(self):
        t = self.fw_table.filePath()
        return os.path.join(os.path.dirname(t), "series_parcelas.csv") \
            if t else ""

    def open_viewer(self, pid=None):
        from .series_viewer import SeriesViewer
        path = self.series_csv()
        if not path or not os.path.exists(path):
            QMessageBox.information(self, "CitriSat",
                                    tr("ts.err.noseries", path))
            return None
        if self.viewer is None:
            self.viewer = SeriesViewer(self)
        cur = pid or self.viewer.current_parcel()
        self.viewer.load(path)
        if cur is not None:
            self.viewer.show_parcel(cur)
        self.viewer.show()
        self.viewer.raise_()
        return self.viewer

    # ------------------------------------------------------------ sampling
    def make_sampling(self):
        from ..core import sampling
        from ..core.timeseries import load_alerts
        t = self.fw_table.filePath()
        apath = os.path.join(os.path.dirname(t), "alertas_parcelas.csv") \
            if t else ""
        rows = list(load_alerts(apath).values()) if apath else []
        if not rows:
            QMessageBox.warning(self, "CitriSat", tr("smp.err.norows"))
            return None
        layer, field, feats = self._layer_feats()
        if layer is None or not feats:
            QMessageBox.warning(self, "CitriSat", tr("smp.err.nolayer"))
            return None
        to_ll = QgsCoordinateTransform(
            layer.crs(), QgsCoordinateReferenceSystem("EPSG:4326"),
            QgsProject.instance())
        points = {}
        for f in feats:
            pt = to_ll.transform(f.geometry().pointOnSurface().asPoint())
            points[str(f[field] if field else f.id())] = (pt.x(), pt.y())
        cent = self.centroids(layer, field, feats)
        out = sampling.select(
            rows, points, cent, chl_index=DEFAULTS["chl_index"],
            max_cases=self.sp_cases.value(),
            controls_per_case=self.sp_ctrl.value(),
            max_control_dist=self.sp_cdist.value())
        if not out:
            self._msg(tr("smp.msg.none"))
            return out
        csv_p, gpx_p = sampling.write_all(out, os.path.dirname(apath))
        n_case = sum(1 for r in out if r["role"] == "case")
        self._msg(tr("smp.msg.done", n_case, len(out) - n_case, csv_p,
                     gpx_p))
        self._sampling_layer(out)
        return out

    def _sampling_layer(self, rows):
        mem = QgsVectorLayer("Point?crs=EPSG:4326", tr("smp.layername"),
                             "memory")
        pr = mem.dataProvider()
        pr.addAttributes([
            QgsField("code", QVariant.String),
            QgsField("role", QVariant.String),
            QgsField("parcel_id", QVariant.String),
            QgsField("priority", QVariant.String),
            QgsField("combo", QVariant.String),
            QgsField("status", QVariant.String),
            QgsField("since", QVariant.String),
            QgsField("pair", QVariant.String)])
        mem.updateFields()
        feats = []
        for r in rows:
            f = QgsFeature(mem.fields())
            f.setGeometry(QgsGeometry.fromPointXY(
                QgsPointXY(r["lon"], r["lat"])))
            f.setAttributes([r["code"], r["role"], r["parcel_id"],
                             str(r["priority"]), r["combo"], r["status"],
                             r["since"], str(r["pair"])])
            feats.append(f)
        pr.addFeatures(feats)
        cats = []
        for role, color, key in (("case", "#d7191c", "smp.case"),
                                 ("control", "#1a9641", "smp.control")):
            sym = QgsMarkerSymbol.createSimple({
                "name": "circle", "color": color, "size": "3.2",
                "outline_color": "#ffffff", "outline_width": "0.5"})
            cats.append(QgsRendererCategory(role, sym, tr(key)))
        mem.setRenderer(QgsCategorizedSymbolRenderer("role", cats))
        lab = QgsPalLayerSettings()
        lab.fieldName = "code"
        lab.enabled = True
        mem.setLabeling(QgsVectorLayerSimpleLabeling(lab))
        mem.setLabelsEnabled(True)
        QgsProject.instance().addMapLayer(mem)
        self.sampling_layer = mem
        return mem

    def _retranslate_extra(self):
        self.sections.retranslate()
        if self.viewer is not None:
            self.viewer.retranslate()

    @staticmethod
    def _combo_attrs(a):
        if not a:
            return [None, None, None, None]
        ws, cb = a["water_state"], a["combo"]
        return [ws, tr("ws." + ws) if ws else None, cb, tr("cb." + cb)]

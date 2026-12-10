"""Dialog for module 1: search and download Sentinel-2 L2A."""

import os

from qgis.core import (
    QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform,
    QgsGeometry, QgsMapLayerProxyModel, QgsProject, QgsRasterLayer,
    QgsSettings, QgsMultiBandColorRenderer, QgsWkbTypes)
from qgis.gui import QgsMapLayerComboBox, QgsFileWidget
from qgis.PyQt.QtCore import Qt, QDate, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QGroupBox, QCheckBox,
    QComboBox, QDateEdit, QSpinBox, QDoubleSpinBox, QPushButton,
    QTableWidget, QTableWidgetItem, QPlainTextEdit, QLabel, QProgressBar,
    QMessageBox, QHeaderView, QGridLayout, QApplication, QLineEdit,
    QWidget)

from ..core import network, stac_client
from ..core.bands import BANDS, DEFAULT_BANDS, CLEAR_SCL
from ..core.task import ConnectionTask, DownloadTask
from ..core.i18n import tr
from .translatable import Translatable
from .ui import Sections, go_to, legend, req_label
from ..core.compat import qenum

SETTINGS = "CitriSat/"


class DownloadDialog(QDialog, Translatable):
    # emitted when a download ends with at least one scene saved
    downloadFinished = pyqtSignal(str)

    def __init__(self, iface, parent=None):
        super().__init__(parent)
        self.iface = iface
        self.scenes = []
        self.task = None
        self._t(self.setWindowTitle, "tab.download")
        self.resize(820, 760)
        self._build()
        self._load_settings()

    # ---------- UI ----------
    def _build(self):
        lay = QVBoxLayout(self)
        self.sections = Sections(self)
        lay.addWidget(self.sections, 1)

        # ---- 1 · area and dates
        v = self.sections.page("dl.sec.area", "dl.sec.area.hint",
                               required=True)
        g_aoi = QGroupBox()
        self._t(g_aoi.setTitle, "dl.aoi")
        f = QFormLayout(g_aoi)
        self.cb_layer = QgsMapLayerComboBox()
        self.cb_layer.setFilters(qenum(QgsMapLayerProxyModel, "Filter", "PolygonLayer"))
        self.chk_selected = QCheckBox()
        self._t(self.chk_selected.setText, "dl.selected")
        self.sp_buffer = QDoubleSpinBox()
        self.sp_buffer.setRange(0, 1000)
        self.sp_buffer.setValue(20)
        self.sp_buffer.setSuffix(" m")
        self._t(self.sp_buffer.setToolTip, "dl.buffer.tip")
        f.addRow(req_label(self, "dl.layer"), self.cb_layer)
        f.addRow("", self.chk_selected)
        f.addRow(self._lbl("dl.buffer"), self.sp_buffer)
        v.addWidget(g_aoi)

        g_s = QGroupBox()
        self._t(g_s.setTitle, "dl.search.group")
        f2 = QFormLayout(g_s)
        self.cb_coll = QComboBox()
        # long source names must not widen the whole page
        self.cb_coll.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cb_coll.setMinimumContentsLength(24)
        for k, (label, _, _) in stac_client.COLLECTIONS.items():
            self.cb_coll.addItem(tr(label), k)
        today = QDate.currentDate()
        self.d_from = QDateEdit(today.addMonths(-3))
        self.d_to = QDateEdit(today)
        for d in (self.d_from, self.d_to):
            d.setCalendarPopup(True)
            d.setDisplayFormat("yyyy-MM-dd")
        dates = QHBoxLayout()
        dates.addWidget(self.d_from)
        dates.addWidget(self._lbl("dl.dates.to"))
        dates.addWidget(self.d_to)
        self.sp_cloud = QSpinBox()
        self.sp_cloud.setRange(0, 100)
        self.sp_cloud.setValue(60)
        self.sp_cloud.setSuffix(" %")
        self._t(self.sp_cloud.setToolTip, "dl.cloud.tip")
        self.sp_clear = QSpinBox()
        self.sp_clear.setRange(0, 100)
        self.sp_clear.setValue(70)
        self.sp_clear.setSuffix(" %")
        self._t(self.sp_clear.setToolTip, "dl.clear.tip",
                ", ".join(map(str, CLEAR_SCL)))
        f2.addRow(req_label(self, "dl.source"), self.cb_coll)
        # Copernicus Data Space S3 keys (only shown for that source)
        self.w_keys = QWidget()
        hk = QHBoxLayout(self.w_keys)
        hk.setContentsMargins(0, 0, 0, 0)
        self.le_key = QLineEdit()
        self.le_secret = QLineEdit()
        self.le_secret.setEchoMode(QLineEdit.EchoMode.Password)
        self._t(self.le_key.setPlaceholderText, "dl.cdse.key")
        self._t(self.le_secret.setPlaceholderText, "dl.cdse.secret")
        self.lbl_keys = QLabel()
        self.lbl_keys.setOpenExternalLinks(True)
        self._t(self.lbl_keys.setText, "dl.cdse.link", network.CDSE_KEY_PAGE)
        hk.addWidget(self.le_key, 1)
        hk.addWidget(self.le_secret, 1)
        hk.addWidget(self.lbl_keys)
        self._t(self.w_keys.setToolTip, "dl.cdse.tip")
        self.lbl_keys_row = req_label(self, "dl.cdse")
        f2.addRow(self.lbl_keys_row, self.w_keys)
        f2.addRow(req_label(self, "dl.dates"), dates)
        f2.addRow(self._lbl("dl.cloud"), self.sp_cloud)
        f2.addRow(self._lbl("dl.clear"), self.sp_clear)
        self.btn_search = QPushButton()
        self._t(self.btn_search.setText, "dl.search")
        self.btn_search.clicked.connect(self.search)
        self.btn_test = QPushButton()
        self._t(self.btn_test.setText, "dl.test")
        self._t(self.btn_test.setToolTip, "dl.test.tip")
        self.btn_test.clicked.connect(self.test_connection)
        hb = QHBoxLayout()
        hb.addWidget(self.btn_search, 3)
        hb.addWidget(self.btn_test, 1)
        f2.addRow(hb)
        v.addWidget(g_s)
        v.addStretch(1)
        self.cb_coll.currentIndexChanged.connect(self._source_changed)
        self._source_changed()

        # ---- 2 · scenes
        v = self.sections.page("dl.sec.scenes", "dl.sec.scenes.hint")
        self.table = QTableWidget(0, 7)
        self._set_headers()
        self.table.horizontalHeader().setSectionResizeMode(
            6, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        v.addWidget(self.table, 1)
        sel = QHBoxLayout()
        self.lbl_count = QLabel("")
        b_all = QPushButton()
        b_none = QPushButton()
        self._t(b_all.setText, "dl.check.all")
        self._t(b_none.setText, "dl.check.none")
        b_all.clicked.connect(lambda: self._check_all(True))
        b_none.clicked.connect(lambda: self._check_all(False))
        sel.addWidget(self.lbl_count)
        sel.addStretch()
        sel.addWidget(b_all)
        sel.addWidget(b_none)
        v.addLayout(sel)

        # ---- 3 · bands and output
        v = self.sections.page("dl.sec.out", "dl.sec.out.hint",
                               required=True)
        g_b = QGroupBox()
        g_b.setTitle("")
        vb = QVBoxLayout(g_b)
        vb.addWidget(req_label(self, "dl.bands"))
        grid = QGridLayout()
        self.band_checks = {}
        for i, b in enumerate(BANDS):
            c = QCheckBox("%s (%d m)" % (b, BANDS[b][1]))
            c.setToolTip(BANDS[b][2])
            c.setChecked(b in DEFAULT_BANDS)
            self.band_checks[b] = c
            grid.addWidget(c, i // 4, i % 4)
        vb.addLayout(grid)
        v.addWidget(g_b)
        g_o = QGroupBox()
        self._t(g_o.setTitle, "dl.out.only")
        vo = QVBoxLayout(g_o)
        self.chk_resample = QCheckBox()
        self._t(self.chk_resample.setText, "dl.resample")
        self._t(self.chk_resample.setToolTip, "dl.resample.tip")
        self.chk_resample.setChecked(False)
        self.chk_add = QCheckBox()
        self._t(self.chk_add.setText, "dl.addmap")
        self.chk_add.setChecked(True)
        self.fw_out = QgsFileWidget()
        self.fw_out.setStorageMode(qenum(QgsFileWidget, "StorageMode", "GetDirectory"))
        self.chk_then_indices = QCheckBox()
        self._t(self.chk_then_indices.setText, "dl.then")
        self.chk_then_indices.setChecked(True)
        self.chk_then_indices.setVisible(False)  # only inside the main window
        row = QHBoxLayout()
        row.addWidget(req_label(self, "dl.outdir"))
        row.addWidget(self.fw_out)
        vo.addLayout(row)
        vo.addWidget(self.chk_resample)
        vo.addWidget(self.chk_add)
        vo.addWidget(self.chk_then_indices)
        v.addWidget(g_o)
        v.addStretch(1)

        # ---- always visible: run, legend and log
        run = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setVisible(False)  # shown while downloading
        self.btn_dl = QPushButton()
        self._t(self.btn_dl.setText, "dl.run")
        self.btn_dl.clicked.connect(self.download)
        self.btn_cancel = QPushButton()
        self._t(self.btn_cancel.setText, "cancel")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self.cancel)
        run.addWidget(self.progress, 1)
        run.addStretch(0)
        run.addWidget(self.btn_dl, 1)
        run.addWidget(self.btn_cancel)
        lay.addLayout(run)
        lay.addWidget(legend(self))
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(2000)
        self.log.setMaximumHeight(110)
        lay.addWidget(self.log)

    def _lbl(self, key):
        lab = QLabel()
        self._t(lab.setText, key)
        return lab

    # ---------- network ----------
    def source(self):
        return stac_client.SOURCE_OF.get(self.cb_coll.currentData(),
                                         "earth-search")

    def _source_changed(self, *_):
        cdse = self.source() == "cdse"
        self.w_keys.setVisible(cdse)
        self.lbl_keys_row.setVisible(cdse)

    def gdal_opts(self):
        return network.gdal_options(self.source(), self.le_key.text(),
                                    self.le_secret.text())

    def test_connection(self):
        try:
            _, bb = self.aoi_wkt_4326()
            bbox = (bb.xMinimum(), bb.yMinimum(), bb.xMaximum(),
                    bb.yMaximum())
        except ValueError:
            bbox = (-99.2, 23.7, -99.1, 23.8)  # Ciudad Victoria
        opts = self.gdal_opts()
        self._msg(tr("net.start", self.cb_coll.currentText(),
                     network.describe(opts)))
        if self.source() == "cdse" and not opts.get("AWS_ACCESS_KEY_ID"):
            self._msg(tr("net.nokeys.warn"))
        today = QDate.currentDate()
        self.conn_task = ConnectionTask(
            self.cb_coll.currentData(), bbox,
            today.addDays(-60).toString("yyyy-MM-dd"),
            today.toString("yyyy-MM-dd"), opts)
        self.btn_test.setEnabled(False)
        self.conn_task.taskCompleted.connect(self._test_done)
        self.conn_task.taskTerminated.connect(self._test_done)
        QgsApplication.taskManager().addTask(self.conn_task)

    def _test_done(self):
        self.btn_test.setEnabled(True)
        res = self.conn_task.result or [(False, tr("net.cancel"))]
        for ok, m in res:
            self._msg(("OK  " if ok else "ERROR  ") + m)
        good = all(ok for ok, _ in res) and len(res) >= 2
        self._msg(tr("net.good") if good else tr("net.bad"))
        self.conn_result = res

    def _set_headers(self):
        self.table.setHorizontalHeaderLabels(
            [""] + [tr("dl.col." + k) for k in
                    ("date", "tile", "sat", "cloud", "baseline", "warn")])

    def _retranslate_extra(self):
        self.sections.retranslate()
        self._set_headers()
        for i in range(self.cb_coll.count()):
            label = stac_client.COLLECTIONS[self.cb_coll.itemData(i)][0]
            self.cb_coll.setItemText(i, tr(label))
        if self.scenes:
            states = [self.table.item(r, 0).checkState()
                      for r in range(self.table.rowCount())]
            self._fill_table()
            for r, st in enumerate(states):
                self.table.item(r, 0).setCheckState(st)

    def _load_settings(self):
        s = QgsSettings()
        self.fw_out.setFilePath(s.value(SETTINGS + "out_dir", ""))
        self.sp_clear.setValue(int(s.value(SETTINGS + "min_clear", 70)))
        self.sp_cloud.setValue(int(s.value(SETTINGS + "max_cloud", 60)))

    def _save_settings(self):
        s = QgsSettings()
        s.setValue(SETTINGS + "out_dir", self.fw_out.filePath())
        s.setValue(SETTINGS + "min_clear", self.sp_clear.value())
        s.setValue(SETTINGS + "max_cloud", self.sp_cloud.value())

    def _msg(self, text):
        self.log.appendPlainText(text)

    # ---------- AOI ----------
    def aoi_wkt_4326(self):
        layer = self.cb_layer.currentLayer()
        if layer is None:
            raise ValueError(tr("err.nolayer"))
        feats = (layer.selectedFeatures() if self.chk_selected.isChecked()
                 else list(layer.getFeatures()))
        geoms = [f.geometry() for f in feats
                 if f.hasGeometry() and not f.geometry().isEmpty()]
        if not geoms:
            raise ValueError(tr("err.nogeom"))
        g = QgsGeometry.unaryUnion(geoms)
        if g.type() != qenum(QgsWkbTypes, "GeometryType", "PolygonGeometry"):
            raise ValueError(tr("err.notpoly"))
        xf = QgsCoordinateTransform(
            layer.crs(), QgsCoordinateReferenceSystem("EPSG:4326"),
            QgsProject.instance())
        g.transform(xf)
        return g.asWkt(), g.boundingBox()

    # ---------- search ----------
    def search(self):
        try:
            wkt, bb = self.aoi_wkt_4326()
        except ValueError as e:
            go_to(self.sections, 0, self.cb_layer)
            QMessageBox.warning(self, "CitriSat", str(e))
            return
        if self.d_from.date() > self.d_to.date():
            go_to(self.sections, 0, self.d_from)
            QMessageBox.warning(self, "CitriSat", tr("err.dates"))
            return
        self._wkt = wkt
        bbox = (bb.xMinimum(), bb.yMinimum(), bb.xMaximum(), bb.yMaximum())
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.scenes = stac_client.search(
                bbox, self.d_from.date().toString("yyyy-MM-dd"),
                self.d_to.date().toString("yyyy-MM-dd"),
                collection_key=self.cb_coll.currentData(),
                max_cloud=self.sp_cloud.value(),
                post_json=stac_client.qgis_post_json)
        except stac_client.StacError as e:
            QMessageBox.critical(self, "CitriSat", str(e))
            return
        finally:
            QApplication.restoreOverrideCursor()
        try:
            self.duplicates = stac_client.find_duplicates(self.scenes, wkt)
        except Exception as e:  # never block the search for this
            self.duplicates = {}
            self._msg(tr("dl.msg.dupfail", e))
        self._fill_table()
        if self.scenes:
            self.sections.setCurrentIndex(1)
        self._msg(tr("dl.msg.search", len(self.scenes),
                     len(self.duplicates)))

    def _fill_table(self):
        self.table.setRowCount(len(self.scenes))
        for r, sc in enumerate(self.scenes):
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            dup = getattr(self, "duplicates", {}).get(sc.id)
            chk.setCheckState(Qt.CheckState.Unchecked if dup else Qt.CheckState.Checked)
            self.table.setItem(r, 0, chk)
            warn = []
            if dup:
                warn.append(tr("dl.warn.dup", dup))
            if sc.missing:
                warn.append(tr("dl.warn.missing", ",".join(sc.missing)))
            offs = [a.offset for a in sc.assets.values()]
            if any(o != o for o in offs):  # NaN
                warn.append(tr("dl.warn.offset"))
            vals = [sc.date, sc.tile, sc.platform,
                    "%.1f" % sc.cloud_tile, sc.baseline, "; ".join(warn)]
            for c, v in enumerate(vals, start=1):
                it = QTableWidgetItem(v)
                it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                self.table.setItem(r, c, it)
        self.table.resizeColumnsToContents()
        tiles = sorted({s.tile for s in self.scenes})
        self.lbl_count.setText(tr("dl.count", len(self.scenes),
                                  ", ".join(tiles)))

    def _check_all(self, state):
        for r in range(self.table.rowCount()):
            self.table.item(r, 0).setCheckState(
                Qt.CheckState.Checked if state else Qt.CheckState.Unchecked)

    def _checked_scenes(self):
        return [self.scenes[r] for r in range(self.table.rowCount())
                if self.table.item(r, 0).checkState() == Qt.CheckState.Checked]

    # ---------- download ----------
    def download(self):
        scenes = self._checked_scenes()
        out_dir = self.fw_out.filePath()
        bands = [b for b, c in self.band_checks.items() if c.isChecked()]
        if not scenes:
            go_to(self.sections, 1 if self.scenes else 0,
                  None if self.scenes else self.btn_search)
            QMessageBox.warning(self, "CitriSat", tr("err.noscenes"))
            return
        if not out_dir:
            go_to(self.sections, 2, self.fw_out.lineEdit())
            QMessageBox.warning(self, "CitriSat", tr("err.nodir"))
            return
        if not bands:
            go_to(self.sections, 2)
            QMessageBox.warning(self, "CitriSat", tr("err.nobands"))
            return
        try:
            wkt, _ = self.aoi_wkt_4326()  # AOI may have changed
        except ValueError as e:
            go_to(self.sections, 0, self.cb_layer)
            QMessageBox.warning(self, "CitriSat", str(e))
            return
        opts = self.gdal_opts()
        if self.source() == "cdse":
            if not opts.get("AWS_ACCESS_KEY_ID") \
                    or not opts.get("AWS_SECRET_ACCESS_KEY"):
                go_to(self.sections, 0, self.le_key)
                QMessageBox.warning(self, "CitriSat",
                                    tr("net.nokeys.warn"))
                return
            self._msg(tr("net.cdse.slow"))
        self._msg(network.describe(opts))
        self._save_settings()
        self.task = DownloadTask(
            scenes, wkt, out_dir, bands,
            min_clear=self.sp_clear.value() / 100.0,
            buffer_m=self.sp_buffer.value(),
            resample_10m=self.chk_resample.isChecked(),
            gdal_opts=opts)
        self.task.message.connect(self._msg)
        self.task.progressChanged.connect(
            lambda p: self.progress.setValue(int(p)))
        self.task.taskCompleted.connect(self._done)
        self.task.taskTerminated.connect(self._done)
        self.btn_dl.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self._msg(tr("dl.msg.start", len(scenes), out_dir))
        QgsApplication.taskManager().addTask(self.task)

    def cancel(self):
        if self.task:
            self.task.cancel()

    def _done(self):
        t = self.task
        self.btn_dl.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.progress.setVisible(False)
        ok = sum(1 for r in t.records if r.get("status") == "ok")
        skipped = sum(1 for r in t.records
                      if str(r.get("status", "")).startswith("skipped"))
        err = sum(1 for r in t.records if r.get("status") == "error")
        self._msg(tr("dl.msg.end", ok, skipped, err))
        if t.manifest:
            self._msg(tr("dl.msg.manifest", t.manifest))
        if t.error:
            self._msg(tr("error", t.error))
        if self.chk_add.isChecked() and t.outputs:
            self._add_layers(t.outputs)
        out_dir = t.out_dir
        self.task = None
        if ok:
            self.downloadFinished.emit(out_dir)

    def _add_layers(self, outputs):
        root = QgsProject.instance().layerTreeRoot()
        group = root.findGroup("CitriSat") or root.insertGroup(0, "CitriSat")
        for o in outputs:
            p = o.get("10m") or o.get("all10m")
            if not p:
                continue
            lyr = QgsRasterLayer(p, os.path.splitext(os.path.basename(p))[0])
            if not lyr.isValid():
                continue
            descs = [lyr.dataProvider().bandDescription(i)
                     for i in range(1, lyr.bandCount() + 1)]
            r = lyr.renderer()
            if isinstance(r, QgsMultiBandColorRenderer) and all(
                    b in descs for b in ("B04", "B03", "B02")):
                r.setRedBand(descs.index("B04") + 1)
                r.setGreenBand(descs.index("B03") + 1)
                r.setBlueBand(descs.index("B02") + 1)
                lyr.setDefaultContrastEnhancement()
            QgsProject.instance().addMapLayer(lyr, False)
            group.addLayer(lyr)

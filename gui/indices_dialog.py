"""Dialog for modules 2+3: cleaning and indices per parcel."""

import os

from qgis.core import (
    QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform,
    QgsMapLayerProxyModel, QgsProject, QgsSettings,
    QgsVectorLayer)
from qgis.gui import QgsMapLayerComboBox, QgsFieldComboBox, QgsFileWidget
from qgis.PyQt.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QGroupBox, QCheckBox,
    QDoubleSpinBox, QSpinBox, QLineEdit, QPushButton, QPlainTextEdit,
    QProgressBar, QMessageBox, QLabel)

from ..core.indices import INDICES, DEFAULT_INDICES, VALID_SCL_DEFAULT
from ..core.bands import SCL_NAMES
from ..core.task import IndicesTask
from ..core.i18n import tr
from .translatable import Translatable
from .ui import Sections, go_to, legend, req_label
from ..core.compat import qenum

SETTINGS = "CitriSat/"


class IndicesDialog(QDialog, Translatable):
    def __init__(self, iface, parent=None):
        super().__init__(parent)
        self.iface = iface
        self.task = None
        self._t(self.setWindowTitle, "tab.indices")
        self.resize(720, 640)
        self._build()
        s = QgsSettings()
        self.fw_in.setFilePath(s.value(SETTINGS + "out_dir", ""))

    def _build(self):
        lay = QVBoxLayout(self)
        self.sections = Sections(self)
        lay.addWidget(self.sections, 1)

        # ---- 1 · parcels
        v = self.sections.page("ix.sec.parcels", "ix.sec.parcels.hint",
                               required=True)
        g = QGroupBox()
        f = QFormLayout(g)
        self.cb_layer = QgsMapLayerComboBox()
        self.cb_layer.setFilters(qenum(QgsMapLayerProxyModel, "Filter", "PolygonLayer"))
        self.cb_field = QgsFieldComboBox()
        self.cb_field.setAllowEmptyFieldName(True)
        self.cb_layer.layerChanged.connect(self.cb_field.setLayer)
        self.cb_field.setLayer(self.cb_layer.currentLayer())
        self.chk_sel = QCheckBox()
        self._t(self.chk_sel.setText, "dl.selected")
        f.addRow(req_label(self, "ix.layer"), self.cb_layer)
        f.addRow(self._lbl("ix.field.rec"), self.cb_field)
        f.addRow("", self.chk_sel)
        note = self._lbl("ix.fid")
        note.setWordWrap(True)
        f.addRow("", note)
        v.addWidget(g)
        v.addStretch(1)

        # ---- 2 · data and cleaning
        v = self.sections.page("ix.sec.data", "ix.sec.data.hint",
                               required=True)
        g2 = QGroupBox()
        f2 = QFormLayout(g2)
        self.fw_in = QgsFileWidget()
        self.fw_in.setStorageMode(qenum(QgsFileWidget, "StorageMode", "GetDirectory"))
        self._t(self.fw_in.setToolTip, "ix.folder.tip")
        self.sp_buf = QDoubleSpinBox()
        self.sp_buf.setRange(0, 200)
        self.sp_buf.setValue(10)
        self.sp_buf.setSuffix(" m")
        self._t(self.sp_buf.setToolTip, "ix.buffer.tip")
        self.le_scl = QLineEdit(",".join(map(str, VALID_SCL_DEFAULT)))
        self.le_scl.setToolTip("; ".join(
            "%d %s" % kv for kv in SCL_NAMES.items()))
        self.sp_minpx = QSpinBox()
        self.sp_minpx.setRange(1, 10000)
        self.sp_minpx.setValue(10)
        self._t(self.sp_minpx.setSuffix, "ix.minpx.suffix")
        self._t(self.sp_minpx.setToolTip, "ix.minpx.tip")
        f2.addRow(req_label(self, "ix.folder"), self.fw_in)
        f2.addRow(self._lbl("ix.buffer"), self.sp_buf)
        f2.addRow(req_label(self, "ix.scl"), self.le_scl)
        f2.addRow(self._lbl("ix.minpx"), self.sp_minpx)
        v.addWidget(g2)
        v.addStretch(1)

        # ---- 3 · indices
        v = self.sections.page("ix.sec.indices", "ix.sec.indices.hint",
                               required=True)
        g3 = QGroupBox()
        v3 = QVBoxLayout(g3)
        v3.addWidget(req_label(self, "ix.indices.req"))
        self.idx_checks = {}
        for name, (res, bands, desc) in INDICES.items():
            c = QCheckBox()
            label = "%s (%d m): {}  [%s]" % (name, res, ", ".join(bands))
            self._t(lambda d, c=c, label=label: c.setText(label.format(d)),
                    "ix.desc." + name)
            c.setChecked(name in DEFAULT_INDICES)
            self.idx_checks[name] = c
            v3.addWidget(c)
        self.chk_rasters = QCheckBox()
        self._t(self.chk_rasters.setText, "ix.rasters")
        self.chk_rasters.setChecked(True)
        self.chk_add = QCheckBox()
        self._t(self.chk_add.setText, "ix.addtable")
        self.chk_add.setChecked(True)
        v3.addSpacing(8)
        v3.addWidget(self.chk_rasters)
        v3.addWidget(self.chk_add)
        v.addWidget(g3)
        v.addStretch(1)

        # ---- always visible
        run = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setVisible(False)
        self.btn_run = QPushButton()
        self._t(self.btn_run.setText, "ix.run")
        self.btn_run.clicked.connect(self.run)
        self.btn_cancel = QPushButton()
        self._t(self.btn_cancel.setText, "cancel")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(
            lambda: self.task and self.task.cancel())
        run.addWidget(self.progress, 1)
        run.addWidget(self.btn_run)
        run.addWidget(self.btn_cancel)
        lay.addLayout(run)
        lay.addWidget(legend(self))
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(110)
        lay.addWidget(self.log)

    def _lbl(self, key):
        lab = QLabel()
        self._t(lab.setText, key)
        return lab

    def _msg(self, t):
        self.log.appendPlainText(t)

    def parcels(self):
        layer = self.cb_layer.currentLayer()
        if layer is None:
            raise ValueError(tr("ix.err.layer"))
        field = self.cb_field.currentField()
        feats = (layer.selectedFeatures() if self.chk_sel.isChecked()
                 else list(layer.getFeatures()))
        xf = QgsCoordinateTransform(
            layer.crs(), QgsCoordinateReferenceSystem("EPSG:4326"),
            QgsProject.instance())
        out, ids = [], set()
        for f in feats:
            if not f.hasGeometry() or f.geometry().isEmpty():
                continue
            g = f.geometry()
            g.transform(xf)
            pid = f[field] if field else f.id()
            if pid in ids:
                raise ValueError(tr("ix.err.dup", field, pid))
            ids.add(pid)
            out.append((pid, g.asWkt()))
        if not out:
            raise ValueError(tr("ix.err.none"))
        return out

    def run(self):
        try:
            parcels = self.parcels()
        except ValueError as e:
            go_to(self.sections, 0, self.cb_layer)
            QMessageBox.warning(self, "CitriSat", str(e))
            return
        try:
            scl = tuple(int(x) for x in self.le_scl.text().replace(
                " ", "").split(",") if x)
        except ValueError:
            scl = ()
        if not scl:
            go_to(self.sections, 1, self.le_scl)
            QMessageBox.warning(self, "CitriSat", tr("ix.err.scl"))
            return
        folder = self.fw_in.filePath()
        if not folder or not os.path.exists(
                os.path.join(folder, "manifest.csv")):
            go_to(self.sections, 1, self.fw_in.lineEdit())
            QMessageBox.warning(self, "CitriSat", tr("ix.err.folder"))
            return
        idx = [n for n, c in self.idx_checks.items() if c.isChecked()]
        if not idx:
            go_to(self.sections, 2)
            QMessageBox.warning(self, "CitriSat", tr("ix.err.noidx"))
            return
        self.task = IndicesTask(
            folder, parcels, indices=idx, valid_scl=scl,
            inner_buffer=self.sp_buf.value(),
            min_valid_area=self.sp_minpx.value() * 400.0,
            write_rasters=self.chk_rasters.isChecked())
        self.task.message.connect(self._msg)
        self.task.taskCompleted.connect(self._done)
        self.task.taskTerminated.connect(self._done)
        self.btn_run.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.progress.setVisible(True)
        self._msg(tr("ix.msg.start", len(parcels), ", ".join(idx)))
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
            table, rasters, rows = t.result
            flagged = sum(1 for r in rows if r["flag"])
            self._msg(tr("ix.msg.done", len(rows), flagged, len(rasters)))
            if self.chk_add.isChecked():
                uri = "file:///%s?delimiter=,&detectTypes=yes" % \
                    table.replace("\\", "/").lstrip("/")
                lyr = QgsVectorLayer(uri, "indices_parcelas", "delimitedtext")
                if lyr.isValid():
                    QgsProject.instance().addMapLayer(lyr)
        else:
            self._msg(tr("ix.msg.cancel"))
        self.task = None

    def _retranslate_extra(self):
        self.sections.retranslate()

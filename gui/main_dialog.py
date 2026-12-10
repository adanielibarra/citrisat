"""Single CitriSat window: home, download and indices as tabs."""

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QDialog, QTabWidget, QVBoxLayout

from ..core import i18n
from ..core.i18n import tr
from .download_dialog import DownloadDialog
from .home_tab import HomeTab
from .credits_tab import CreditsTab
from .indices_dialog import IndicesDialog
from .series_dialog import SeriesDialog

# Credits must always be the last tab
TAB_KEYS = ("tab.home", "tab.download", "tab.indices", "tab.series",
            "tab.credits")


class CitriSatDialog(QDialog):
    def __init__(self, iface, parent=None):
        i18n.set_lang(i18n.default_lang())
        super().__init__(parent)
        self.resize(860, 780)
        self.tabs = QTabWidget()
        self.home = HomeTab(self)
        self.download = DownloadDialog(iface, self)
        self.indices = IndicesDialog(iface, self)
        self.series = SeriesDialog(iface, self.indices, self)
        self.credits = CreditsTab(self)
        for w in (self.download, self.indices, self.series):
            w.setWindowFlags(Qt.WindowType.Widget)  # embed the dialogs as plain widgets
        for w in (self.home, self.download, self.indices, self.series,
                  self.credits):
            self.tabs.addTab(w, "")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(self.tabs)
        self._titles()

        d, i = self.download, self.indices
        d.chk_then_indices.setVisible(True)
        # the same parcels and folder in both tabs
        i.cb_layer.setLayer(d.cb_layer.currentLayer())
        d.cb_layer.layerChanged.connect(i.cb_layer.setLayer)
        d.chk_selected.toggled.connect(i.chk_sel.setChecked)
        d.fw_out.fileChanged.connect(i.fw_in.setFilePath)
        i.fw_in.fileChanged.connect(self.series.set_folder)
        if d.fw_out.filePath():
            i.fw_in.setFilePath(d.fw_out.filePath())
        d.downloadFinished.connect(self._after_download)
        self.home.languageChanged.connect(self._retranslate)

    def _titles(self):
        self.setWindowTitle(tr("win.title"))
        for n, key in enumerate(TAB_KEYS):
            self.tabs.setTabText(n, tr(key))

    def _retranslate(self, _code=None):
        self._titles()
        for w in (self.home, self.download, self.indices, self.series,
                  self.credits):
            w.retranslate()

    def _after_download(self, out_dir):
        self.indices.fw_in.setFilePath(out_dir)
        if self.download.chk_then_indices.isChecked():
            self.tabs.setCurrentWidget(self.indices)
            self.indices.run()

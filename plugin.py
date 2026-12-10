import os

from qgis.core import QgsApplication
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction
from .core.compat import qenum

ICON = os.path.join(os.path.dirname(__file__), "icon.png")
MENU = "&CitriSat"


class CitriSatPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.action = None
        self.dialog = None
        self.toolbar = None
        self.provider = None

    # Processing toolbox (also called by QGIS at startup, before initGui)
    def initProcessing(self):  # noqa: N802
        if self.provider is not None:
            return
        try:
            from .processing.provider import CitriSatProvider
            self.provider = CitriSatProvider()
            QgsApplication.processingRegistry().addProvider(self.provider)
        except Exception as e:  # the window must still work
            self.provider = None
            from qgis.core import QgsMessageLog, Qgis
            QgsMessageLog.logMessage("Processing: %s" % e, "CitriSat",
                                     qenum(Qgis, "MessageLevel", "Warning"))

    def initGui(self):  # noqa: N802
        self.initProcessing()
        from .core import fruit
        icon = QIcon(fruit.image())
        self.action = QAction(icon, "CitriSat", self.iface.mainWindow())
        self.action.setObjectName("citrisat_open")
        self.action.setToolTip("CitriSat: Sentinel-2 por parcela")
        self.action.triggered.connect(lambda *_: self.run())
        # own toolbar: visible even if the Raster toolbar is hidden
        self.toolbar = self.iface.addToolBar("CitriSat")
        if self.toolbar is not None:
            self.toolbar.setObjectName("CitriSatToolbar")
            self.toolbar.addAction(self.action)
        # Plugins menu and Raster menu
        self.iface.addPluginToMenu(MENU, self.action)
        self.iface.addPluginToRasterMenu(MENU, self.action)
        fruit.on_change(self._fruit_changed)

    def _fruit_changed(self, f):
        from .core import fruit
        if self.action is not None:
            self.action.setIcon(QIcon(fruit.image(f)))
        if self.dialog is not None:
            self.dialog.setWindowIcon(QIcon(fruit.image(f)))

    def unload(self):
        from .core import fruit
        fruit.off_change(self._fruit_changed)
        if self.action:
            self.iface.removePluginMenu(MENU, self.action)
            self.iface.removePluginRasterMenu(MENU, self.action)
        if self.toolbar is not None:
            self.toolbar.deleteLater()
            self.toolbar = None
        if self.provider is not None:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None
        if self.dialog:
            # a background task may still point at the dialog
            for t in (self.dialog.download.task, self.dialog.indices.task,
                      self.dialog.series.task):
                if t:
                    t.cancel()
            self.dialog.close()
            self.dialog.deleteLater()
            self.dialog = None

    def run(self, tab=0):
        from .gui.main_dialog import CitriSatDialog
        if self.dialog is None:
            self.dialog = CitriSatDialog(self.iface, self.iface.mainWindow())
            from .core import fruit
            self.dialog.setWindowIcon(QIcon(fruit.image()))
        self.dialog.tabs.setCurrentIndex(tab or 0)
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

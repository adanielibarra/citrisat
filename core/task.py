"""Background download task (QgsTask): keeps QGIS responsive."""

from qgis.core import QgsTask, QgsMessageLog, Qgis
from qgis.PyQt.QtCore import pyqtSignal

from .downloader import (SceneSkipped, process_scene, append_manifest)
from .i18n import tr
from .compat import qenum

TAG = "CitriSat"


class Cancelled(Exception):
    pass


class DownloadTask(QgsTask):
    message = pyqtSignal(str)

    def __init__(self, scenes, aoi_wkt_4326, out_dir, bands, min_clear,
                 buffer_m, resample_10m, gdal_opts=None):
        super().__init__("CitriSat: descarga Sentinel-2", qenum(QgsTask, "Flag", "CanCancel"))
        self.scenes = scenes
        self.aoi = aoi_wkt_4326
        self.out_dir = out_dir
        self.bands = bands
        self.min_clear = min_clear
        self.buffer_m = buffer_m
        self.resample_10m = resample_10m
        self.gdal_opts = gdal_opts
        self.records = []
        self.outputs = []
        self.error = None
        self.manifest = None

    def _log(self, msg):
        if self.isCanceled():
            raise Cancelled()
        QgsMessageLog.logMessage(msg, TAG, qenum(Qgis, "MessageLevel", "Info"))
        self.message.emit(msg)

    def run(self):
        n = len(self.scenes)
        try:
            for i, sc in enumerate(self.scenes):
                if self.isCanceled():
                    return False
                self.setProgress(100.0 * i / max(n, 1))
                try:
                    rec = process_scene(
                        sc, self.aoi, self.out_dir, self.bands,
                        min_clear=self.min_clear, buffer_m=self.buffer_m,
                        resample_10m=self.resample_10m, feedback=self._log,
                        gdal_opts=self.gdal_opts)
                    self.outputs.append(rec.pop("outputs"))
                except SceneSkipped as e:
                    rec = e.args[1] if len(e.args) > 1 else {
                        "scene_id": sc.id, "date": sc.date, "tile": sc.tile,
                        "collection": sc.collection}
                    rec["status"] = rec.get("status", "skipped")
                    rec["reason"] = e.args[0]
                    self._log(tr("core.skipped", sc.label, e.args[0]))
                except Cancelled:
                    return False
                except Exception as e:  # network or GDAL failure
                    rec = {"scene_id": sc.id, "date": sc.date,
                           "tile": sc.tile, "collection": sc.collection,
                           "status": "error", "reason": str(e)}
                    QgsMessageLog.logMessage(tr("core.error", sc.id, e),
                                             TAG, qenum(Qgis, "MessageLevel", "Warning"))
                    self.message.emit(tr("core.error", sc.label, e))
                self.records.append(rec)
            self.setProgress(100)
            return True
        except Cancelled:
            return False
        except Exception as e:
            self.error = str(e)
            return False
        finally:
            if self.records:
                try:
                    self.manifest = append_manifest(self.out_dir,
                                                    self.records)
                except Exception as e:
                    self.error = tr("core.manifest", e)


class IndicesTask(QgsTask):
    """Runs indices.process_folder in the background."""
    message = pyqtSignal(str)

    def __init__(self, folder, parcels, **kwargs):
        super().__init__("CitriSat: índices por parcela", qenum(QgsTask, "Flag", "CanCancel"))
        self.folder = folder
        self.parcels = parcels
        self.kwargs = kwargs
        self.result = None
        self.error = None

    def _log(self, msg):
        if self.isCanceled():
            raise Cancelled()
        QgsMessageLog.logMessage(msg, TAG, qenum(Qgis, "MessageLevel", "Info"))
        self.message.emit(msg)

    def run(self):
        from .indices import process_folder
        try:
            self.result = process_folder(self.folder, self.parcels,
                                         feedback=self._log, **self.kwargs)
            return True
        except Cancelled:
            return False
        except Exception as e:
            self.error = str(e)
            return False


class SeriesTask(QgsTask):
    """Runs timeseries.process in the background."""
    message = pyqtSignal(str)

    def __init__(self, table, centroids, indices, **params):
        super().__init__("CitriSat: series y anomalías", qenum(QgsTask, "Flag", "CanCancel"))
        self.table = table
        self.centroids = centroids
        self.indices = indices
        self.params = params
        self.result = None
        self.error = None

    def _log(self, msg):
        if self.isCanceled():
            raise Cancelled()
        QgsMessageLog.logMessage(msg, TAG, qenum(Qgis, "MessageLevel", "Info"))
        self.message.emit(msg)

    def run(self):
        from .timeseries import process
        try:
            self.result = process(self.table, self.centroids, self.indices,
                                  feedback=self._log, **self.params)
            return True
        except Cancelled:
            return False
        except Exception as e:
            self.error = str(e)
            return False


class ConnectionTask(QgsTask):
    """Connection test (catalogue + one small GDAL read) off the UI."""
    message = pyqtSignal(str)

    def __init__(self, collection_key, bbox, date_from, date_to, opts):
        super().__init__("CitriSat: prueba de conexión", qenum(QgsTask, "Flag", "CanCancel"))
        self.args = (collection_key, bbox, date_from, date_to)
        self.opts = opts
        self.result = []

    def run(self):
        from .network import check
        from .stac_client import qgis_post_json
        try:
            self.result = check(*self.args, post_json=qgis_post_json,
                                opts=self.opts)
        except Exception as e:
            self.result = [(False, str(e))]
        return True

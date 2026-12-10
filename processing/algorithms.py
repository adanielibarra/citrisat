"""CitriSat in the Processing toolbox: the four steps as algorithms, so
they can be found in the toolbox search, chained in the model designer
and run in batch. They call the same core code as the window."""

import os

from qgis.core import (
    QgsFeature, QgsFeatureSink, QgsField, QgsFields, QgsGeometry,
    QgsPointXY, QgsProcessing, QgsProcessingAlgorithm,
    QgsProcessingException, QgsProcessingOutputFile,
    QgsProcessingOutputFolder, QgsProcessingParameterBoolean,
    QgsProcessingParameterDateTime, QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink, QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField, QgsProcessingParameterFile,
    QgsProcessingParameterFileDestination,
    QgsProcessingParameterFolderDestination, QgsProcessingParameterNumber,
    QgsProcessingParameterString, QgsWkbTypes, QgsCoordinateReferenceSystem)
from qgis.PyQt.QtCore import QDate, QDateTime, QVariant
from qgis.PyQt.QtGui import QIcon

from ..core.i18n import tr
from ..core.indices import INDICES, DEFAULT_INDICES, VALID_SCL_DEFAULT
from ..core import timeseries
from .common import plots, centroids_and_points
from ..core.compat import qenum

ICON = os.path.join(os.path.dirname(os.path.dirname(__file__)), "icon.png")
INDEX_NAMES = list(INDICES)
TAGS = "citrisat,citrus,cítricos,sentinel-2,sentinel,hlb,ndvi,ndre,ndmi," \
       "stac,anomalías,anomalies,muestreo,sampling"


class Base(QgsProcessingAlgorithm):
    KEY = ""

    def createInstance(self):  # noqa: N802
        return type(self)()

    def name(self):
        return self.KEY

    def displayName(self):  # noqa: N802
        return tr("pr.%s.name" % self.KEY)

    def shortHelpString(self):  # noqa: N802
        return tr("pr.%s.help" % self.KEY)

    def icon(self):
        from ..core import fruit
        return QIcon(fruit.image())

    def tags(self):
        return TAGS.split(",")

    def group(self):
        return ""

    def groupId(self):  # noqa: N802
        return ""

    @staticmethod
    def _log(feedback):
        def f(msg):
            if feedback.isCanceled():
                raise QgsProcessingException(tr("ts.msg.cancel"))
            feedback.pushInfo(str(msg))
        return f

    def _plots(self, parameters, context, name="PARCELS", field="ID_FIELD"):
        src = self.parameterAsSource(parameters, name, context)
        if src is None:
            return None
        fld = self.parameterAsString(parameters, field, context) or None
        return plots(src, fld, context)


# ------------------------------------------------------------------ 1
class DownloadAlgorithm(Base):
    KEY = "download"

    def initAlgorithm(self, config=None):  # noqa: N802
        from ..core.stac_client import COLLECTIONS
        self.coll_keys = list(COLLECTIONS)
        self.addParameter(QgsProcessingParameterFeatureSource(
            "PARCELS", tr("dl.layer"), [qenum(QgsProcessing, "SourceType", "TypeVectorPolygon")]))
        today = QDate.currentDate()
        self.addParameter(QgsProcessingParameterDateTime(
            "DATE_FROM", tr("pr.date_from"),
            qenum(QgsProcessingParameterDateTime, "Type", "Date"),
            QDateTime(today.addMonths(-3))))
        self.addParameter(QgsProcessingParameterDateTime(
            "DATE_TO", tr("pr.date_to"),
            qenum(QgsProcessingParameterDateTime, "Type", "Date"), QDateTime(today)))
        self.addParameter(QgsProcessingParameterEnum(
            "SOURCE", tr("dl.source"),
            [tr(COLLECTIONS[k][0]) for k in self.coll_keys], defaultValue=0))
        self.addParameter(QgsProcessingParameterNumber(
            "MAX_CLOUD", tr("dl.cloud"), qenum(QgsProcessingParameterNumber, "Type", "Integer"),
            60, minValue=0, maxValue=100))
        self.addParameter(QgsProcessingParameterNumber(
            "MIN_CLEAR", tr("dl.clear"), qenum(QgsProcessingParameterNumber, "Type", "Integer"),
            70, minValue=0, maxValue=100))
        self.addParameter(QgsProcessingParameterNumber(
            "BUFFER", tr("dl.buffer"), qenum(QgsProcessingParameterNumber, "Type", "Double"),
            20, minValue=0, maxValue=1000))
        self.addParameter(QgsProcessingParameterString(
            "CDSE_KEY", tr("pr.cdse_key"), optional=True))
        self.addParameter(QgsProcessingParameterString(
            "CDSE_SECRET", tr("pr.cdse_secret"), optional=True))
        self.addParameter(QgsProcessingParameterFolderDestination(
            "OUTPUT", tr("dl.outdir")))
        self.addOutput(QgsProcessingOutputFile("MANIFEST", "manifest.csv"))

    def processAlgorithm(self, parameters, context, feedback):  # noqa: N802
        from ..core import network, stac_client
        from ..core.bands import BANDS
        from ..core.downloader import (SceneSkipped, process_scene,
                                       append_manifest)
        log = self._log(feedback)
        pl = self._plots(parameters, context, field="__none__")
        g = QgsGeometry.unaryUnion([geom for _, geom in pl])
        wkt, bb = g.asWkt(), g.boundingBox()
        d0 = self.parameterAsDateTime(parameters, "DATE_FROM", context).date()
        d1 = self.parameterAsDateTime(parameters, "DATE_TO", context).date()
        if d0 > d1:
            raise QgsProcessingException(tr("err.dates"))
        key = self.coll_keys[self.parameterAsEnum(parameters, "SOURCE",
                                                  context)]
        out_dir = self.parameterAsString(parameters, "OUTPUT", context)
        os.makedirs(out_dir, exist_ok=True)
        kind = stac_client.SOURCE_OF.get(key, "earth-search")
        opts = network.gdal_options(
            kind, self.parameterAsString(parameters, "CDSE_KEY", context),
            self.parameterAsString(parameters, "CDSE_SECRET", context))
        if kind == "cdse" and not opts.get("AWS_ACCESS_KEY_ID"):
            raise QgsProcessingException(tr("net.nokeys.warn"))
        log(network.describe(opts))
        scenes = stac_client.search(
            (bb.xMinimum(), bb.yMinimum(), bb.xMaximum(), bb.yMaximum()),
            d0.toString("yyyy-MM-dd"), d1.toString("yyyy-MM-dd"),
            collection_key=key,
            max_cloud=self.parameterAsInt(parameters, "MAX_CLOUD", context),
            bands=list(BANDS), post_json=stac_client.qgis_post_json)
        try:
            dup = stac_client.find_duplicates(scenes, wkt)
        except Exception:
            dup = {}
        scenes = [s for s in scenes if s.id not in dup]
        log(tr("pr.found", len(scenes), len(dup)))
        min_clear = self.parameterAsInt(parameters, "MIN_CLEAR",
                                        context) / 100.0
        buf = self.parameterAsDouble(parameters, "BUFFER", context)
        records = []
        try:
            for i, sc in enumerate(scenes):
                if feedback.isCanceled():
                    break
                feedback.setProgress(100.0 * i / max(1, len(scenes)))
                try:
                    rec = process_scene(sc, wkt, out_dir, list(BANDS),
                                        min_clear=min_clear, buffer_m=buf,
                                        feedback=log, gdal_opts=opts)
                    rec.pop("outputs", None)
                except SceneSkipped as e:
                    rec = e.args[1] if len(e.args) > 1 else {
                        "scene_id": sc.id, "date": sc.date, "tile": sc.tile,
                        "collection": sc.collection}
                    rec["status"] = rec.get("status", "skipped")
                    rec["reason"] = e.args[0]
                    log(tr("core.skipped", sc.label, e.args[0]))
                except QgsProcessingException:
                    raise
                except Exception as e:
                    rec = {"scene_id": sc.id, "date": sc.date,
                           "tile": sc.tile, "collection": sc.collection,
                           "status": "error", "reason": str(e)}
                    feedback.reportError(tr("core.error", sc.label, e))
                records.append(rec)
        finally:
            manifest = append_manifest(out_dir, records) if records else ""
        return {"OUTPUT": out_dir, "MANIFEST": manifest}


# ------------------------------------------------------------------ 2
class IndicesAlgorithm(Base):
    KEY = "indices"

    def initAlgorithm(self, config=None):  # noqa: N802
        self.addParameter(QgsProcessingParameterFile(
            "FOLDER", tr("ix.folder"),
            behavior=qenum(QgsProcessingParameterFile, "Behavior", "Folder")))
        self.addParameter(QgsProcessingParameterFeatureSource(
            "PARCELS", tr("ix.layer"), [qenum(QgsProcessing, "SourceType", "TypeVectorPolygon")]))
        self.addParameter(QgsProcessingParameterField(
            "ID_FIELD", tr("ix.field.rec"), parentLayerParameterName="PARCELS",
            optional=True))
        self.addParameter(QgsProcessingParameterEnum(
            "INDICES", tr("ix.indices.req"), INDEX_NAMES, allowMultiple=True,
            defaultValue=[INDEX_NAMES.index(k) for k in INDEX_NAMES
                          if k in DEFAULT_INDICES]))
        self.addParameter(QgsProcessingParameterNumber(
            "INNER_BUFFER", tr("ix.buffer"),
            qenum(QgsProcessingParameterNumber, "Type", "Double"), 10, minValue=0,
            maxValue=200))
        self.addParameter(QgsProcessingParameterString(
            "VALID_SCL", tr("ix.scl"),
            ",".join(map(str, VALID_SCL_DEFAULT))))
        self.addParameter(QgsProcessingParameterNumber(
            "MIN_PX", tr("ix.minpx"), qenum(QgsProcessingParameterNumber, "Type", "Integer"),
            10, minValue=1))
        self.addParameter(QgsProcessingParameterBoolean(
            "RASTERS", tr("ix.rasters"), True))
        self.addOutput(QgsProcessingOutputFile("TABLE",
                                               "indices_parcelas.csv"))
        self.addOutput(QgsProcessingOutputFolder("OUT_DIR", "indices"))

    def processAlgorithm(self, parameters, context, feedback):  # noqa: N802
        from ..core.indices import process_folder
        folder = self.parameterAsFile(parameters, "FOLDER", context)
        if not os.path.exists(os.path.join(folder, "manifest.csv")):
            raise QgsProcessingException(tr("ix.err.folder"))
        pl = self._plots(parameters, context)
        idx = [INDEX_NAMES[i] for i in self.parameterAsEnums(
            parameters, "INDICES", context)]
        if not idx:
            raise QgsProcessingException(tr("ix.err.noidx"))
        try:
            scl = tuple(int(x) for x in self.parameterAsString(
                parameters, "VALID_SCL", context).replace(" ", "").split(",")
                if x)
        except ValueError:
            scl = ()
        if not scl:
            raise QgsProcessingException(tr("ix.err.scl"))
        table, _, _ = process_folder(
            folder, [(p, g.asWkt()) for p, g in pl], indices=idx,
            valid_scl=scl,
            inner_buffer=self.parameterAsDouble(parameters, "INNER_BUFFER",
                                                context),
            min_valid_area=self.parameterAsInt(parameters, "MIN_PX",
                                               context) * 400.0,
            write_rasters=self.parameterAsBool(parameters, "RASTERS",
                                               context),
            feedback=self._log(feedback))
        return {"TABLE": table, "OUT_DIR": os.path.dirname(table)}


# ------------------------------------------------------------------ 3
class SeriesAlgorithm(Base):
    KEY = "series"
    D = timeseries.DEFAULTS

    def initAlgorithm(self, config=None):  # noqa: N802
        D = self.D
        N = QgsProcessingParameterNumber
        self.addParameter(QgsProcessingParameterFile(
            "TABLE", tr("ts.table.req"), extension="csv"))
        self.addParameter(QgsProcessingParameterFeatureSource(
            "PARCELS", tr("pr.parcels_opt"),
            [qenum(QgsProcessing, "SourceType", "TypeVectorPolygon")], optional=True))
        self.addParameter(QgsProcessingParameterField(
            "ID_FIELD", tr("ix.field.rec"), parentLayerParameterName="PARCELS",
            optional=True))
        self.addParameter(QgsProcessingParameterEnum(
            "INDICES", tr("ix.indices.req"), INDEX_NAMES, allowMultiple=True,
            defaultValue=list(range(len(INDEX_NAMES)))))
        self.addParameter(N("HALF_WINDOW", tr("ts.hw") + tr("ts.days"),
                            qenum(N, "Type", "Double"), D["half_window"], minValue=5,
                            maxValue=120))
        self.addParameter(N("ORDER", tr("ts.order"), qenum(N, "Type", "Integer"), D["order"],
                            minValue=1, maxValue=3))
        self.addParameter(QgsProcessingParameterBoolean(
            "OUTLIERS", tr("ts.outliers"), D["outliers"]))
        self.addParameter(N("CLIM_WINDOW", tr("ts.clim") + tr("ts.days"),
                            qenum(N, "Type", "Double"), D["clim_window"], minValue=5,
                            maxValue=60))
        self.addParameter(N("MIN_YEARS", tr("ts.minyears"), qenum(N, "Type", "Integer"),
                            D["min_years"], minValue=1, maxValue=10))
        self.addParameter(N("NB_RADIUS", tr("ts.radius") + " (m)", qenum(N, "Type", "Double"),
                            D["nb_radius"], minValue=100, maxValue=50000))
        self.addParameter(N("MIN_NB", tr("ts.minnb"), qenum(N, "Type", "Integer"),
                            D["min_neighbours"], minValue=1, maxValue=50))
        self.addParameter(N("THRESHOLD", tr("ts.thr"), qenum(N, "Type", "Double"),
                            D["threshold"], minValue=-5, maxValue=-0.5))
        self.addParameter(N("CONSEC", tr("ts.consec"), qenum(N, "Type", "Integer"),
                            D["min_consecutive"], minValue=1, maxValue=10))
        self.addParameter(QgsProcessingParameterEnum(
            "MAP_INDEX", tr("ts.mapindex"), INDEX_NAMES,
            defaultValue=INDEX_NAMES.index("NDRE")))
        self.addParameter(QgsProcessingParameterFeatureSink(
            "ALERTS_LAYER", tr("pr.alerts_layer"),
            qenum(QgsProcessing, "SourceType", "TypeVectorPolygon"), optional=True,
            createByDefault=True))
        self.addOutput(QgsProcessingOutputFile("SERIES",
                                               "series_parcelas.csv"))
        self.addOutput(QgsProcessingOutputFile("ALERTS",
                                               "alertas_parcelas.csv"))

    def processAlgorithm(self, parameters, context, feedback):  # noqa: N802
        table = self.parameterAsFile(parameters, "TABLE", context)
        pl = self._plots(parameters, context)
        cents = {}
        if pl:
            cents, _ = centroids_and_points(pl, context)
        else:
            feedback.pushInfo(tr("ts.msg.nonb"))
        idx = [INDEX_NAMES[i] for i in self.parameterAsEnums(
            parameters, "INDICES", context)]
        P = self.parameterAsDouble
        I = self.parameterAsInt  # noqa: E741
        series_csv, alerts_csv, _, alert_rows = timeseries.process(
            table, cents, idx, feedback=self._log(feedback),
            half_window=P(parameters, "HALF_WINDOW", context),
            order=I(parameters, "ORDER", context),
            outliers=self.parameterAsBool(parameters, "OUTLIERS", context),
            clim_window=P(parameters, "CLIM_WINDOW", context),
            min_years=I(parameters, "MIN_YEARS", context),
            nb_radius=P(parameters, "NB_RADIUS", context),
            min_neighbours=I(parameters, "MIN_NB", context),
            threshold=P(parameters, "THRESHOLD", context),
            min_consecutive=I(parameters, "CONSEC", context))
        res = {"SERIES": series_csv, "ALERTS": alerts_csv}
        if pl and parameters.get("ALERTS_LAYER") is not None:
            ix = INDEX_NAMES[self.parameterAsEnum(parameters, "MAP_INDEX",
                                                  context)]
            by = {a["parcel_id"]: a for a in alert_rows if a["index"] == ix}
            chl = {a["parcel_id"]: a for a in alert_rows
                   if a["index"] == timeseries.DEFAULTS["chl_index"]}
            fields = QgsFields()
            for n, t in (("parcel_id", QVariant.String),
                         ("index", QVariant.String),
                         ("status", QVariant.String),
                         ("estado", QVariant.String),
                         ("since", QVariant.String),
                         ("z_clim_last", QVariant.Double),
                         ("z_nb_last", QVariant.Double),
                         ("combo", QVariant.String),
                         ("clorofila_agua", QVariant.String)):
                fields.append(QgsField(n, t))
            sink, dest = self.parameterAsSink(
                parameters, "ALERTS_LAYER", context, fields,
                qenum(QgsWkbTypes, "Type", "MultiPolygon"),
                QgsCoordinateReferenceSystem("EPSG:4326"))
            if sink is not None:
                for pid, g in pl:
                    a = by.get(str(pid))
                    if a is None:
                        continue
                    c = chl.get(str(pid), {})
                    f = QgsFeature(fields)
                    f.setGeometry(g)

                    def num(v):
                        return None if v in ("", None) else float(v)
                    f.setAttributes([
                        str(pid), ix, a["status"], tr("st." + a["status"]),
                        a["since"], num(a["z_clim_last"]),
                        num(a["z_nb_last"]), c.get("combo") or None,
                        tr("cb." + c["combo"]) if c.get("combo") else None])
                    sink.addFeature(f, qenum(QgsFeatureSink, "Flag", "FastInsert"))
                res["ALERTS_LAYER"] = dest
        return res


# ------------------------------------------------------------------ 4
class SamplingAlgorithm(Base):
    KEY = "sampling"

    def initAlgorithm(self, config=None):  # noqa: N802
        N = QgsProcessingParameterNumber
        self.addParameter(QgsProcessingParameterFile(
            "ALERTS", tr("pr.alerts_csv"), extension="csv"))
        self.addParameter(QgsProcessingParameterFeatureSource(
            "PARCELS", tr("ix.layer"), [qenum(QgsProcessing, "SourceType", "TypeVectorPolygon")]))
        self.addParameter(QgsProcessingParameterField(
            "ID_FIELD", tr("ix.field.rec"), parentLayerParameterName="PARCELS",
            optional=True))
        self.addParameter(N("MAX_CASES", tr("smp.maxcases"), qenum(N, "Type", "Integer"), 10,
                            minValue=1, maxValue=200))
        self.addParameter(N("CONTROLS", tr("smp.controls"), qenum(N, "Type", "Integer"), 1,
                            minValue=0, maxValue=5))
        self.addParameter(N("MAX_DIST", tr("smp.maxdist") + " (m)", qenum(N, "Type", "Double"),
                            5000, minValue=100, maxValue=50000))
        self.addParameter(QgsProcessingParameterFeatureSink(
            "OUTPUT", tr("smp.layername"), qenum(QgsProcessing, "SourceType", "TypeVectorPoint")))
        self.addParameter(QgsProcessingParameterFileDestination(
            "GPX", "GPX", "GPX (*.gpx)"))

    def processAlgorithm(self, parameters, context, feedback):  # noqa: N802
        from ..core import sampling
        rows = list(timeseries.load_alerts(self.parameterAsFile(
            parameters, "ALERTS", context)).values())
        if not rows:
            raise QgsProcessingException(tr("smp.err.norows"))
        pl = self._plots(parameters, context)
        cents, pts = centroids_and_points(pl, context)
        out = sampling.select(
            rows, pts, cents,
            chl_index=timeseries.DEFAULTS["chl_index"],
            max_cases=self.parameterAsInt(parameters, "MAX_CASES", context),
            controls_per_case=self.parameterAsInt(parameters, "CONTROLS",
                                                  context),
            max_control_dist=self.parameterAsDouble(parameters, "MAX_DIST",
                                                    context))
        if not out:
            feedback.pushInfo(tr("smp.msg.none"))
        fields = QgsFields()
        for n in sampling.FIELDS:
            fields.append(QgsField(n, QVariant.String))
        sink, dest = self.parameterAsSink(
            parameters, "OUTPUT", context, fields, qenum(QgsWkbTypes, "Type", "Point"),
            QgsCoordinateReferenceSystem("EPSG:4326"))
        for r in out:
            f = QgsFeature(fields)
            f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(r["lon"],
                                                             r["lat"])))
            f.setAttributes([str(r[n]) for n in sampling.FIELDS])
            sink.addFeature(f, qenum(QgsFeatureSink, "Flag", "FastInsert"))
        gpx = self.parameterAsFileOutput(parameters, "GPX", context)
        if gpx:
            sampling.write_gpx(out, gpx)
            sampling.write_csv(out, os.path.splitext(gpx)[0] + ".csv")
        n_case = sum(1 for r in out if r["role"] == "case")
        feedback.pushInfo(tr("pr.smp.done", n_case, len(out) - n_case))
        return {"OUTPUT": dest, "GPX": gpx}


ALGORITHMS = (DownloadAlgorithm, IndicesAlgorithm, SeriesAlgorithm,
              SamplingAlgorithm)

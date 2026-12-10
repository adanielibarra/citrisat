"""CitriSat in the Processing toolbox: provider, the four algorithms run
with processing.run on synthetic data (no internet).

Run with the Python that ships with QGIS:  python tests/test_processing.py
"""
import csv
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

FAIL = []


def check(c, m):
    print(("OK   " if c else "FAIL ") + m)
    if not c:
        FAIL.append(m)


def main():
    from qgis.core import (QgsApplication, QgsVectorLayer, QgsFeature,
                           QgsGeometry, QgsProject, QgsRectangle,
                           QgsSettings)
    from qgis.PyQt.QtCore import QCoreApplication as _QCA
    _QCA.setOrganizationName("CitriSatTest")
    _QCA.setApplicationName("CitriSatTest")
    app = QgsApplication([], False)
    app.initQgis()
    QgsSettings().setValue("CitriSat/lang", "es")
    for p in ("/usr/share/qgis/python/plugins",
              os.path.join(QgsApplication.prefixPath(), "python",
                           "plugins")):
        if os.path.isdir(p) and p not in sys.path:
            sys.path.append(p)
    import processing
    from processing.core.Processing import Processing
    Processing.initialize()
    from citrisat.tests import test_indices as T
    from citrisat.tests import test_timeseries as TS
    from citrisat.core import stac_client
    from citrisat.core.bands import BANDS
    from citrisat import classFactory

    class Iface:
        def mainWindow(self):
            return None

        def __getattr__(self, n):
            return lambda *a, **k: None

    plug = classFactory(Iface())
    plug.initProcessing()
    reg = QgsApplication.processingRegistry()
    prov = reg.providerById("citrisat")
    check(prov is not None and prov.name() == "CitriSat",
          "proveedor CitriSat en la caja de herramientas")
    ids = sorted(a.id() for a in prov.algorithms()) if prov else []
    check(ids == ["citrisat:download", "citrisat:indices",
                  "citrisat:sampling", "citrisat:series"],
          "cuatro algoritmos: %s" % ids)
    alg = reg.algorithmById("citrisat:series")
    check(alg.displayName() == "3 · Series y anomalías"
          and "cítricos" in alg.tags() and not alg.icon().isNull(),
          "nombre en español, etiquetas para la búsqueda e icono")
    tmp = tempfile.mkdtemp(prefix="citrisat_proc_")
    try:
        # ---- 1: download, with the catalogue replaced by local files
        T.TMP = tmp
        good = T.item("S2B_14QNG_20260801_0_L2A", "14QNG", T.build("good"))
        orig = stac_client.search
        stac_client.search = lambda *a, **k: [
            stac_client.parse_item(good, list(BANDS))]
        lyr = QgsVectorLayer("Polygon?crs=EPSG:4326&field=cod:string",
                             "p", "memory")
        feats = []
        for cod, (x, y, s) in (("A", (3000, 3000, 1500)),
                               ("B", (5000, 5000, 1000))):
            f = QgsFeature(lyr.fields())
            f.setGeometry(QgsGeometry.fromWkt(T.square(x, y, s)))
            f["cod"] = cod
            feats.append(f)
        lyr.dataProvider().addFeatures(feats)
        dl = os.path.join(tmp, "dl")
        try:
            r = processing.run("citrisat:download", {
                "PARCELS": lyr, "DATE_FROM": "2026-07-01",
                "DATE_TO": "2026-08-31", "SOURCE": 0, "MAX_CLOUD": 60,
                "MIN_CLEAR": 0, "BUFFER": 20, "OUTPUT": dl})
        finally:
            stac_client.search = orig
        man = r.get("MANIFEST")
        rows = list(csv.DictReader(open(man))) if man else []
        check(rows and rows[0]["status"] == "ok",
              "1 · descarga: manifest con la escena bajada")
        # ---- 2: indices
        r = processing.run("citrisat:indices", {
            "FOLDER": dl, "PARCELS": lyr, "ID_FIELD": "cod",
            "INDICES": [0, 1, 4], "INNER_BUFFER": 10, "MIN_PX": 10,
            "RASTERS": False})
        rows = list(csv.DictReader(open(r["TABLE"])))
        got = {(x["parcel_id"], x["index"]): x["median"] for x in rows}
        check(abs(float(got[("B", "NDRE")]) - T.EXPECT["NDRE"]) < 1e-4
              and ("A", "NDMI") in got,
              "2 · índices: NDRE exacto y NDMI calculado")
        # ---- 3: series with alerts layer
        table = os.path.join(tmp, "s", "indices_parcelas.csv")
        os.makedirs(os.path.dirname(table))
        cent, _ = TS.make_table(table, ndmi=True)
        pl = QgsVectorLayer("Polygon?crs=EPSG:32614&field=cod:string",
                            "parcelas", "memory")
        fs = []
        for pid, (x, y) in cent.items():
            f = QgsFeature(pl.fields())
            f.setGeometry(QgsGeometry.fromRect(QgsRectangle(
                520000 + x - 100, 2560000 + y - 100,
                520000 + x + 100, 2560000 + y + 100)))
            f["cod"] = pid
            fs.append(f)
        pl.dataProvider().addFeatures(fs)
        r = processing.run("citrisat:series", {
            "TABLE": table, "PARCELS": pl, "ID_FIELD": "cod",
            "ALERTS_LAYER": "memory:"})
        al = r["ALERTS_LAYER"]
        al = al if isinstance(al, QgsVectorLayer) else \
            QgsProject.instance().mapLayer(al) or QgsVectorLayer(al)
        st = {f["parcel_id"]: (f["status"], f["combo"])
              for f in al.getFeatures()} if al else {}
        check(os.path.exists(r["ALERTS"]) and len(st) == 9
              and st["P4"] == ("decline_local", "chl_only"),
              "3 · series: capa de alertas con P4 cae ella sola, solo "
              "clorofila (%s)" % (st.get("P4"),))
        # ---- 4: sampling
        gpx = os.path.join(tmp, "muestreo.gpx")
        r = processing.run("citrisat:sampling", {
            "ALERTS": r["ALERTS"], "PARCELS": pl, "ID_FIELD": "cod",
            "MAX_CASES": 10, "CONTROLS": 1, "MAX_DIST": 5000,
            "OUTPUT": "memory:", "GPX": gpx})
        out = r["OUTPUT"]
        out = out if isinstance(out, QgsVectorLayer) else \
            QgsProject.instance().mapLayer(out)
        codes = sorted(f["code"] for f in out.getFeatures()) if out else []
        check(codes[:2] == ["C01", "C01-K1"] and os.path.exists(gpx)
              and os.path.exists(gpx[:-4] + ".csv"),
              "4 · muestreo: puntos, GPX y CSV (%s)" % codes)
        # ---- unload removes the provider
        plug.unload()
        check(reg.providerById("citrisat") is None,
              "al desactivar el plugin se quita de la caja")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n%d fallos" % len(FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())

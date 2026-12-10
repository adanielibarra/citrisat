"""Single window: duplicate-pass detection and download -> indices chain.

Run with the Python that ships with QGIS:  python tests/test_main.py
"""
import csv
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from citrisat.tests import test_indices as T  # noqa: E402
from citrisat.core import stac_client  # noqa: E402
from osgeo import osr  # noqa: E402

FAIL = []


def check(c, m):
    print(("OK   " if c else "FAIL ") + m)
    if not c:
        FAIL.append(m)


def footprint(x0, y0, x1, y1):
    ct = osr.CoordinateTransformation(T.srs(T.EPSG), T.srs(4326))
    pts = [ct.TransformPoint(T.OX + x, T.OY - y)[:2]
           for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))]
    return {"type": "Polygon", "coordinates": [[list(p) for p in pts]]}


def items():
    a = T.build("xg")
    b = T.build("xh")
    i1 = T.item("S2B_T30SXG_20260801T105845_L2A", "30SXG", a)
    i2 = T.item("S2B_T30SXH_20260801T105845_L2A", "30SXH", b)
    i1["geometry"] = footprint(0, 0, 10000, 10000)   # contains the AOI
    i2["geometry"] = footprint(0, 0, 10000, 10000)   # also contains it
    return i1, i2


def test_duplicates(i1, i2):
    aoi = T.square(2900, 2900, 1700)
    sc = [stac_client.parse_item(i, ["B04", "SCL"]) for i in (i1, i2)]
    check(sc[0].datatake == sc[1].datatake, "misma pasada detectada por id")
    d = stac_client.find_duplicates(sc, aoi)
    check(d == {sc[1].id: "30SXG"}, "se desmarca una de las dos: %s" % d)
    # AOI needs both tiles -> keep both
    i2b = dict(i2, geometry=footprint(0, 0, 3000, 10000))
    i1b = dict(i1, geometry=footprint(3000, 0, 10000, 10000))
    sc = [stac_client.parse_item(i, ["B04"]) for i in (i1b, i2b)]
    check(stac_client.find_duplicates(sc, aoi) == {},
          "si ninguna tesela cubre todo, se bajan las dos")
    # no footprints -> keep both
    sc = [stac_client.parse_item(dict(i, geometry=None), ["B04"])
          for i in (i1, i2)]
    check(stac_client.find_duplicates(sc, aoi) == {},
          "sin huella, no se descarta nada")


def test_chain(i1, i2):
    from qgis.core import (QgsApplication, QgsVectorLayer, QgsFeature,
                           QgsGeometry, QgsProject)
    from qgis.PyQt.QtCore import QCoreApplication as _QCA
    _QCA.setOrganizationName("CitriSatTest")  # keep user settings clean
    _QCA.setApplicationName("CitriSatTest")
    app = QgsApplication([], True)
    app.initQgis()
    from citrisat import classFactory
    from citrisat.gui import download_dialog as dd

    class Iface:
        def mainWindow(self):
            return None

        def __getattr__(self, n):
            return lambda *a, **k: None

    from qgis.core import QgsSettings
    QgsSettings().setValue("CitriSat/lang", "es")
    plug = classFactory(Iface())
    plug.initGui()
    plug.run()
    win = plug.dialog
    lyr = QgsVectorLayer("Polygon?crs=EPSG:4326&field=cod:string", "p",
                         "memory")
    feats = []
    for cod, (x, y, s) in (("A", (3000, 3000, 1500)),
                           ("B", (5000, 5000, 1000))):
        f = QgsFeature(lyr.fields())
        f.setGeometry(QgsGeometry.fromWkt(T.square(x, y, s)))
        f["cod"] = cod
        feats.append(f)
    lyr.dataProvider().addFeatures(feats)
    QgsProject.instance().addMapLayer(lyr)
    win.download.cb_layer.setLayer(lyr)
    check(win.indices.cb_layer.currentLayer() == lyr,
          "la capa se comparte entre pestañas")
    out = os.path.join(T.TMP, "chain")
    win.download.fw_out.setFilePath(out)
    check(win.indices.fw_in.filePath() == out,
          "la carpeta se comparte entre pestañas")
    win.indices.cb_field.setField("cod")

    orig = dd.stac_client.search
    dd.stac_client.search = lambda *a, **k: orig(*a, **dict(
        k, post_json=lambda u, p: {"features": [i1, i2], "links": []}))
    win.download.search()
    t = win.download.table
    states = [t.item(r, 0).checkState() for r in range(t.rowCount())]
    check(states.count(2) == 1 and "misma pasada" in t.item(1, 6).text(),
          "tabla: duplicada desmarcada y avisada")
    win.download.sp_clear.setValue(0)  # synthetic tile has a cloud block
    win.download.download()
    for _ in range(600):
        app.processEvents()
        time.sleep(0.05)
        if (win.download.task is None and win.indices.task is None
                and os.path.exists(os.path.join(out, "indices",
                                                "indices_parcelas.csv"))):
            break
    man = list(csv.DictReader(open(os.path.join(out, "manifest.csv"))))
    check(len(man) == 1, "solo se descarga una tesela (%d)" % len(man))
    p = os.path.join(out, "indices", "indices_parcelas.csv")
    check(os.path.exists(p), "índices calculados solos al terminar")
    if os.path.exists(p):
        rows = list(csv.DictReader(open(p)))
        ids = sorted({r["parcel_id"] for r in rows})
        check(ids == ["A", "B"] and len(rows) == 10,
              "2 parcelas x 5 índices con su código (%s, %d)"
              % (ids, len(rows)))
        nd = [r for r in rows if r["parcel_id"] == "A"
              and r["index"] == "NDVI"][0]
        check(abs(float(nd["median"]) - 0.8) < 1e-3, "NDVI A = 0.8")
    check(win.tabs.currentIndex() == 2, "salta a la pestaña de índices")
    check(os.path.normpath(win.series.fw_table.filePath())
          == os.path.normpath(p),
          "la pestaña 3 apunta a la tabla de índices")
    plug.unload()
    from qgis.PyQt.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()
    QgsProject.instance().clear()
    app.exitQgis()


if __name__ == "__main__":
    i1, i2 = items()
    test_duplicates(i1, i2)
    test_chain(i1, i2)
    print("\n%d fallos" % len(FAIL))
    shutil.rmtree(T.TMP, ignore_errors=True)
    sys.exit(1 if FAIL else 0)

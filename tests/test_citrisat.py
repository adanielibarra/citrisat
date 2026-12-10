"""Offline tests for CitriSat module 1 (synthetic COGs, fake STAC).

Run with the Python that ships with QGIS, from the plugin folder:
    python tests/test_citrisat.py   (Linux headless: QT_QPA_PLATFORM=offscreen)
"""
import csv
import json
import os
import shutil
import sys
import tempfile

import numpy as np
from osgeo import gdal, osr

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
gdal.UseExceptions()

from citrisat.core import stac_client, downloader  # noqa: E402
from citrisat.core.bands import BANDS  # noqa: E402
from citrisat.core import i18n  # noqa: E402
i18n.set_lang("es")

TMP = tempfile.mkdtemp(prefix="citrisat_")
OX, OY = 499980.0, 2700000.0  # UTM 14N, ~24.4 N (Tamaulipas latitude)
EPSG = 32614
FAIL = []


def check(cond, msg):
    print(("OK   " if cond else "FAIL ") + msg)
    if not cond:
        FAIL.append(msg)


def make_cog(path, res, arr, dtype=gdal.GDT_UInt16):
    h, w = arr.shape
    mem = gdal.GetDriverByName("MEM").Create("", w, h, 1, dtype)
    mem.SetGeoTransform((OX, res, 0, OY, 0, -res))
    s = osr.SpatialReference()
    s.ImportFromEPSG(EPSG)
    mem.SetProjection(s.ExportToWkt())
    mem.GetRasterBand(1).WriteArray(arr)
    gdal.Translate(path, mem, format="COG")


def build_tile(name, cloudy):
    """Tile 20 x 20 km. Pixel values encode global col,row so alignment
    can be checked: v = 1 + (col % 200) + 200 * (row % 50)."""
    d = os.path.join(TMP, name)
    os.makedirs(d)
    assets = {}
    for b, (keys, res, _) in BANDS.items():
        n = int(20000 / res)
        rows, cols = np.mgrid[0:n, 0:n]
        if b == "SCL":
            arr = np.full((n, n), 4, np.uint8)
            if cloudy:
                arr[:, :] = 9
            else:
                arr[170:175, 100:300] = 3  # shadow strip across the AOI
        else:
            arr = (1 + (cols % 200) + 200 * (rows % 50)).astype(np.uint16)
        p = os.path.join(d, "%s.tif" % keys[0])
        make_cog(p, res, arr, gdal.GDT_Byte if b == "SCL" else
                 gdal.GDT_UInt16)
        a = {"href": p, "type": "image/tiff; application=geotiff",
             "eo:bands": [{"name": b}]}
        if b != "SCL":
            a["raster:bands"] = [{"scale": 0.0001, "offset": -0.1,
                                  "nodata": 0}]
        assets[keys[0]] = a
    return assets


def fake_items():
    clear = build_tile("clear", cloudy=False)
    cloud = build_tile("cloud", cloudy=True)
    base = {"type": "Feature", "collection": "sentinel-2-c1-l2a"}
    it1 = dict(base, id="S2B_14QNG_20260801_0_L2A", assets=clear,
               properties={"datetime": "2026-08-01T17:05:00Z",
                           "eo:cloud_cover": 12.3, "s2:mgrs_tile": "14QNG",
                           "s2:processing_baseline": "05.11",
                           "platform": "sentinel-2b"})
    it2 = dict(base, id="S2C_14QNG_20260806_0_L2A", assets=cloud,
               properties={"datetime": "2026-08-06T17:05:00Z",
                           "eo:cloud_cover": 40.0, "mgrs:utm_zone": 14,
                           "mgrs:latitude_band": "Q",
                           "mgrs:grid_square": "NG",
                           "s2:processing_baseline": "05.11",
                           "platform": "sentinel-2c"})
    return [it1, it2]


def aoi_wkt():
    """Polygon in lon/lat ~ 3-5 km inside the tile origin."""
    t = osr.CoordinateTransformation(
        _srs(EPSG), _srs(4326))
    pts = [(OX + 3013, OY - 3007), (OX + 4521, OY - 3007),
           (OX + 4521, OY - 4499), (OX + 3013, OY - 4499)]
    ll = [t.TransformPoint(x, y)[:2] for x, y in pts]
    ll.append(ll[0])
    return "POLYGON((%s))" % ",".join("%.8f %.8f" % p for p in ll)


def _srs(e):
    s = osr.SpatialReference()
    s.ImportFromEPSG(e)
    s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return s


# ---------------------------------------------------------------- STAC
def test_stac():
    items = fake_items()
    calls = []

    def post(url, payload):
        calls.append((url, payload))
        if len(calls) == 1:
            return {"features": [items[1]], "links": [
                {"rel": "next", "href": url, "method": "POST",
                 "body": {"next": "tok"}, "merge": True}]}
        assert payload.get("next") == "tok" and "collections" in payload
        return {"features": [items[0], items[1]], "links": []}

    sc = stac_client.search((-98.5, 24.3, -98.4, 24.4), "2026-08-01",
                            "2026-08-10", post_json=post)
    check(len(calls) == 2, "paginación POST con merge")
    check(len(sc) == 2, "dedupe de ítems repetidos")
    check(sc[0].date == "2026-08-01", "orden por fecha")
    check(sc[1].tile == "14QNG", "tesela desde mgrs:*")
    check(not sc[0].missing, "todas las bandas encontradas")
    check(sc[0].assets["B04"].offset == -0.1, "offset desde raster:bands")
    check(calls[0][1]["query"]["eo:cloud_cover"]["lte"] == 60,
          "filtro de nubes en la query")
    # fallback scale/offset by baseline
    it = json.loads(json.dumps(items[0]))
    for a in it["assets"].values():
        a.pop("raster:bands", None)
    s = stac_client.parse_item(it, ["B04"])
    check(s.assets["B04"].offset == -0.1, "fallback baseline>=4 -> -0.1")
    it["properties"]["s2:processing_baseline"] = "03.01"
    s = stac_client.parse_item(it, ["B04"])
    check(s.assets["B04"].offset == 0.0, "fallback baseline<4 -> 0")
    it["properties"].pop("s2:processing_baseline")
    s = stac_client.parse_item(it, ["B04"])
    check(s.assets["B04"].offset != s.assets["B04"].offset,
          "baseline desconocido -> NaN (avisa, no inventa)")
    return sc


# ------------------------------------------------------------ download
def test_download(scenes):
    out = os.path.join(TMP, "out")
    wkt = aoi_wkt()
    logs = []
    rec = downloader.process_scene(scenes[0], wkt, out,
                                   list(BANDS.keys()), min_clear=0.7,
                                   feedback=logs.append)
    check(rec["status"] == "ok", "escena despejada descargada")
    check(rec["crs"] == "32614", "CRS nativo conservado")
    p10, p20 = rec["outputs"]["10m"], rec["outputs"]["20m"]
    d10, d20 = gdal.Open(p10), gdal.Open(p20)
    check(d10.RasterCount == 4 and d20.RasterCount == 7, "nº de bandas")
    g10, g20 = d10.GetGeoTransform(), d20.GetGeoTransform()
    check(g10[1] == 10 and g20[1] == 20, "resoluciones nativas")
    check(g10[0] == g20[0] and g10[3] == g20[3], "misma esquina 10/20 m")
    check(d10.RasterXSize == 2 * d20.RasterXSize and
          d10.RasterYSize == 2 * d20.RasterYSize, "extensiones idénticas")
    check((g10[0] - OX) % 20 == 0 and (OY - g10[3]) % 20 == 0,
          "ajustado a la malla de la tesela (sin desplazamiento)")
    # pixel-exact check: output value == source value at same position
    col0 = int(round((g10[0] - OX) / 10))
    row0 = int(round((OY - g10[3]) / 10))
    a = d10.GetRasterBand(3).ReadAsArray()
    rows, cols = np.mgrid[0:a.shape[0], 0:a.shape[1]]
    exp = 1 + ((cols + col0) % 200) + 200 * ((rows + row0) % 50)
    check(np.array_equal(a, exp), "B04 copiado píxel a píxel (sin remuestreo)")
    b = d10.GetRasterBand(3)
    check(b.GetDescription() == "B04", "descripción de banda")
    check(abs(b.GetScale() - 1e-4) < 1e-12 and b.GetOffset() == -0.1,
          "scale/offset escritos en el GeoTIFF")
    check(d20.GetRasterBand(7).GetDescription() == "SCL", "SCL en 20 m")
    # AOI of ~1.5 x 1.5 km + 20 m buffer
    w_m = d10.RasterXSize * 10
    check(1500 <= w_m <= 1600, "tamaño del recorte razonable (%d m)" % w_m)
    check(100 > rec["clear_aoi_pct"] > 90,
          "franja de sombra descontada del %% despejado (%.1f)"
          % rec["clear_aoi_pct"])

    # cloudy scene skipped BEFORE downloading bands
    before = set(os.listdir(out))
    try:
        downloader.process_scene(scenes[1], wkt, out, list(BANDS.keys()),
                                 min_clear=0.7)
        check(False, "escena nublada debería descartarse")
    except downloader.SceneSkipped as e:
        check(e.args[1]["clear_aoi_pct"] == 0.0, "escena nublada: 0 %")
        check(set(os.listdir(out)) == before, "no se escribe nada al descartar")

    # resample option
    rec2 = downloader.process_scene(scenes[0], wkt,
                                    os.path.join(TMP, "out2"),
                                    list(BANDS.keys()), min_clear=0.0,
                                    resample_10m=True)
    d = gdal.Open(rec2["outputs"]["all10m"])
    check(d.RasterCount == 11 and d.GetGeoTransform() == g10,
          "apilado 10 m opcional con la misma malla")
    scl = d.GetRasterBand(11).ReadAsArray()
    check(set(np.unique(scl)) <= {3, 4}, "SCL remuestreada sin valores inventados")

    # outside tile
    far = "POLYGON((-90 20,-89.9 20,-89.9 20.1,-90 20.1,-90 20))"
    try:
        downloader.process_scene(scenes[0], far, out, ["B04", "SCL"])
        check(False, "AOI fuera debería fallar")
    except downloader.SceneSkipped:
        check(True, "AOI fuera de la tesela -> descartada")
    # vsimem leaks
    leaks = [x for x in (gdal.ReadDirRecursive("/vsimem/") or [])
             if not x.endswith("/")]
    check(not leaks, "sin restos en /vsimem (%s)" % leaks[:3])
    return rec


# ------------------------------------------------------------- QGIS GUI
def test_qgis(scenes):
    from qgis.core import (QgsApplication, QgsVectorLayer, QgsProject,
                           QgsFeature, QgsGeometry)
    from qgis.PyQt.QtCore import QCoreApplication as _QCA
    _QCA.setOrganizationName("CitriSatTest")  # keep user settings clean
    _QCA.setApplicationName("CitriSatTest")
    app = QgsApplication([], True)
    app.initQgis()
    from citrisat.gui import download_dialog as dd
    from citrisat import classFactory

    class FakeIface:
        def mainWindow(self):
            return None

        def addRasterToolBarIcon(self, a):
            pass

        def addPluginToRasterMenu(self, n, a):
            pass

        def removePluginRasterMenu(self, n, a):
            pass

        def removeRasterToolBarIcon(self, a):
            pass

        def addToolBar(self, name):  # noqa: N802
            from qgis.PyQt.QtWidgets import QToolBar
            self.tb = QToolBar(name)
            return self.tb

        def addPluginToMenu(self, n, a):  # noqa: N802
            self.menu = (n, a)

        def removePluginMenu(self, n, a):  # noqa: N802
            pass

    from qgis.core import QgsSettings
    QgsSettings().setValue("CitriSat/lang", "es")
    plug = classFactory(FakeIface())
    plug.initGui()
    plug.run()
    check(plug.dialog is not None, "plugin carga y abre la ventana")

    # parcels layer in UTM (different CRS from search -> tests transform)
    lyr = QgsVectorLayer("Polygon?crs=EPSG:32614", "parcelas", "memory")
    f = QgsFeature()
    f.setGeometry(QgsGeometry.fromWkt(
        "POLYGON((%f %f,%f %f,%f %f,%f %f,%f %f))" % (
            OX + 3013, OY - 3007, OX + 4521, OY - 3007, OX + 4521,
            OY - 4499, OX + 3013, OY - 4499, OX + 3013, OY - 3007)))
    lyr.dataProvider().addFeatures([f])
    QgsProject.instance().addMapLayer(lyr)
    dlg = plug.dialog.download
    dlg.cb_layer.setLayer(lyr)
    wkt, bb = dlg.aoi_wkt_4326()
    check(-99 < bb.xMinimum() < -98 and 24 < bb.yMinimum() < 25,
          "AOI transformada a lon/lat (%.4f, %.4f)" % (bb.xMinimum(),
                                                       bb.yMinimum()))
    items = fake_items_cache
    orig = dd.stac_client.search

    def fake_search(*a, **k):
        return orig(*a, **dict(k, post_json=lambda u, p: {
            "features": items, "links": []}))

    dd.stac_client.search = fake_search
    dlg.search()
    check(dlg.table.rowCount() == 2, "tabla con 2 escenas")
    out = os.path.join(TMP, "gui_out")
    dlg.fw_out.setFilePath(out)
    # run task synchronously
    from citrisat.core.task import DownloadTask
    t = DownloadTask(dlg._checked_scenes(), wkt, out,
                     list(BANDS.keys()), 0.7, 20, False)
    ok = t.run()
    check(ok, "tarea termina")
    st = [r["status"] for r in t.records]
    check(st == ["ok", "skipped_cloudy"], "estados: %s" % st)
    rows = list(csv.DictReader(open(t.manifest)))
    check(len(rows) == 2 and rows[1]["reason"].startswith("Nubes"),
          "manifiesto con motivo de descarte")
    dlg.task = t
    dlg._done()
    grp = QgsProject.instance().layerTreeRoot().findGroup("CitriSat")
    lyrs = grp.findLayers() if grp else []
    check(len(lyrs) == 1, "capa añadida al grupo CitriSat")
    if lyrs:
        r = lyrs[0].layer().renderer()
        check((r.redBand(), r.greenBand(), r.blueBand()) == (3, 2, 1),
              "color verdadero B04/B03/B02")
    plug.unload()
    from qgis.PyQt.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()
    QgsProject.instance().clear()
    app.exitQgis()


if __name__ == "__main__":
    fake_items_cache = fake_items()
    shutil.rmtree(os.path.join(TMP, "clear2"), ignore_errors=True)
    # STAC test builds its own tiles; reuse them for everything
    sc = stac_client.search((0, 0, 1, 1), "2026-08-01", "2026-08-10",
                            post_json=lambda u, p: {
                                "features": fake_items_cache, "links": []})
    test_stac.__globals__["fake_items"] = lambda: fake_items_cache
    test_stac()
    test_download(sc)
    test_qgis(sc)
    print("\n%d fallos" % len(FAIL))
    shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(1 if FAIL else 0)

"""End-to-end test of modules 2+3 with known reflectances.

Synthetic tile -> module 1 download -> module 2+3 indices -> check values.
Run with the Python that ships with QGIS:  python tests/test_indices.py
"""
import csv
import os
import shutil
import sys
import tempfile

import numpy as np
from osgeo import gdal, osr

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
gdal.UseExceptions()

from citrisat.core import stac_client, downloader, indices  # noqa: E402
from citrisat.core.bands import BANDS  # noqa: E402
from citrisat.core import i18n  # noqa: E402
i18n.set_lang("es")

TMP = tempfile.mkdtemp(prefix="citrisat_idx_")
OX, OY, EPSG = 499980.0, 2700000.0, 32614
FAIL = []
# healthy canopy reflectances
R = {"B02": 0.03, "B03": 0.06, "B04": 0.05, "B05": 0.10, "B06": 0.30,
     "B07": 0.40, "B08": 0.45, "B8A": 0.44, "B11": 0.20, "B12": 0.10}
# values under the cloud (must never reach the statistics)
RC = {k: 0.30 for k in R}
EXPECT = {"NDVI": 0.4 / 0.5, "NDRE": 0.34 / 0.54, "MTCI": 0.2 / 0.05,
          "CIre": 3.0, "NDMI": 0.24 / 0.64}


def check(c, m):
    print(("OK   " if c else "FAIL ") + m)
    if not c:
        FAIL.append(m)


def srs(e):
    s = osr.SpatialReference()
    s.ImportFromEPSG(e)
    s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return s


def cog(path, res, arr):
    h, w = arr.shape
    m = gdal.GetDriverByName("MEM").Create(
        "", w, h, 1, gdal.GDT_Byte if arr.dtype == np.uint8
        else gdal.GDT_UInt16)
    m.SetGeoTransform((OX, res, 0, OY, 0, -res))
    m.SetProjection(srs(EPSG).ExportToWkt())
    m.GetRasterBand(1).WriteArray(arr)
    gdal.Translate(path, m, format="COG")


# cloud: x 3000-3900 m, y 3000-4500 m below origin (60 % of parcel P1)
def cloud_mask(res):
    n = int(10000 / res)
    m = np.zeros((n, n), bool)
    m[int(3000 / res):int(4500 / res), int(3000 / res):int(3900 / res)] = 1
    return m


def build(name, scl_all=None):
    d = os.path.join(TMP, name)
    os.makedirs(d)
    assets = {}
    for b, (keys, res, _) in BANDS.items():
        n = int(10000 / res)
        cm = cloud_mask(res)
        if b == "SCL":
            a = np.full((n, n), 4, np.uint8)
            a[cm] = 9
            a[100:102, 100:102] = 6  # some water far away
            if scl_all is not None:
                a[:] = scl_all
        else:
            a = np.full((n, n), int(round((R[b] + 0.1) * 1e4)), np.uint16)
            a[cm] = int(round((RC[b] + 0.1) * 1e4))
        p = os.path.join(d, keys[0] + ".tif")
        cog(p, res, a)
        asset = {"href": p}
        if b != "SCL":
            asset["raster:bands"] = [{"scale": 1e-4, "offset": -0.1}]
        assets[keys[0]] = asset
    return assets


def item(iid, tile, assets):
    return {"id": iid, "collection": "sentinel-2-c1-l2a", "assets": assets,
            "properties": {"datetime": "2026-08-01T17:05:00Z",
                           "eo:cloud_cover": 10, "s2:mgrs_tile": tile,
                           "s2:processing_baseline": "05.11",
                           "platform": "sentinel-2b"}}


def square(x0, y0, size):
    """Square in UTM offsets from origin -> WKT lon/lat (densified)."""
    ct = osr.CoordinateTransformation(srs(EPSG), srs(4326))
    pts = []
    for (ax, ay), (bx, by) in zip(
            [(0, 0), (size, 0), (size, size), (0, size)],
            [(size, 0), (size, size), (0, size), (0, 0)]):
        for t in np.linspace(0, 1, 10, endpoint=False):
            x = OX + x0 + ax + (bx - ax) * t
            y = OY - y0 - ay - (by - ay) * t
            pts.append(ct.TransformPoint(x, y)[:2])
    pts.append(pts[0])
    return "POLYGON((%s))" % ",".join("%.9f %.9f" % p for p in pts)


def main():
    good = item("S2B_14QNG_20260801_0_L2A", "14QNG", build("good"))
    # same date, second tile fully cloudy over everything
    bad = item("S2B_14QNH_20260801_0_L2A", "14QNH", build("bad", 9))
    scenes = [stac_client.parse_item(i, list(BANDS)) for i in (good, bad)]
    parcels = [("P1", square(3000, 3000, 1500)),   # big, 60 % cloud
               ("P2", square(6000, 6000, 18)),     # vanishes with buffer
               ("P3", square(7000, 7000, 60))]     # too few pixels
    aoi = square(2900, 2900, 4300)
    dl = os.path.join(TMP, "dl")
    recs = []
    for s in scenes:
        try:
            recs.append(downloader.process_scene(s, aoi, dl, list(BANDS),
                                                 min_clear=0.0))
        except downloader.SceneSkipped as e:
            check(False, "descarga: %s" % e)
    for r in recs:
        r.pop("outputs")
    downloader.append_manifest(dl, recs)

    logs = []
    table, rasters, rows = indices.process_folder(
        dl, parcels, feedback=logs.append)
    by = {(r["parcel_id"], r["index"]): r for r in rows}
    for name, exp in EXPECT.items():
        r = by.get(("P1", name))
        ok = r is not None and r["median"] != "" and \
            abs(r["median"] - exp) < 1e-3 and abs(r["p25"] - exp) < 1e-3
        check(ok, "%s P1 = %.4f (esperado %.4f), nube excluida"
              % (name, r["median"] if r and r["median"] != "" else -1, exp))
    r = by[("P1", "NDVI")]
    # P1 1500 m -> 1480 m after 10 m inner buffer; 148 x 148 px of 10 m.
    check(r["n_total"] == 148 * 148, "n_total NDVI tras margen = %d"
          % r["n_total"])
    # cloud covers x 3000-3900 of 3010-4490 -> 89 of 148 columns
    exp_valid = 148 * (148 - 89)
    check(r["n_valid"] == exp_valid, "n_valid NDVI = %d (esperado %d)"
          % (r["n_valid"], exp_valid))
    r20 = by[("P1", "NDRE")]
    # polygon edges fall exactly on 20 m pixel centres here, so the
    # centre rule may go either way along an edge: accept 73..74 per side
    check(r20["resolution_m"] == 20 and 73 * 73 <= r20["n_total"] <= 74 * 74,
          "NDRE a 20 m, n_total %d" % r20["n_total"])
    check(r["scene_id"] == good["id"], "elige la tesela con más píxeles "
          "válidos (%s)" % r["tile"])
    check(("P2", "NDVI") not in by and any("P2" in m for m in logs),
          "parcela que desaparece con el margen: avisada")
    r3 = by.get(("P3", "NDRE"))
    check(r3 is not None and r3["median"] == "" and
          r3["flag"].startswith("few_valid_pixels"),
          "parcela pequeña: sin valor y con aviso (%s)"
          % (r3 and r3["flag"]))
    check(len(rasters) == 2 * 2, "rásters de índices por fecha y tesela")
    ds = gdal.Open(rasters[0])
    names = [ds.GetRasterBand(i).GetDescription()
             for i in range(1, ds.RasterCount + 1)]
    check(names in (["NDVI"], ["NDRE", "MTCI", "CIre", "NDMI"]),
          "bandas del ráster: %s" % names)
    a = ds.GetRasterBand(1).ReadAsArray()
    check(np.isclose(a[a != indices.NODATA], EXPECT[names[0]],
                     atol=1e-4).all(), "ráster sin valores de nube")
    rows_csv = list(csv.DictReader(open(table, encoding="utf-8")))
    check(len(rows_csv) == len(rows), "CSV escrito (%d filas)"
          % len(rows_csv))
    check(os.path.exists(os.path.join(dl, "indices", "parametros.txt")),
          "parametros.txt")

    # block mean and MTCI guard
    b = indices.block_mean_2x2(np.array([[1, 3], [5, 7]], np.float32))
    check(b.shape == (1, 1) and b[0, 0] == 4, "media 2x2")
    b = indices.block_mean_2x2(np.array([[1, np.nan], [5, 7]], np.float32))
    check(np.isnan(b[0, 0]), "media 2x2 con NaN -> NaN")


def gui():
    from qgis.core import QgsApplication, QgsProject
    from qgis.PyQt.QtCore import QCoreApplication as _QCA
    _QCA.setOrganizationName("CitriSatTest")  # keep user settings clean
    _QCA.setApplicationName("CitriSatTest")
    app = QgsApplication([], True)
    app.initQgis()
    from citrisat import classFactory

    class Iface:
        def mainWindow(self):
            return None

        def __getattr__(self, n):
            return lambda *a, **k: None

    p = classFactory(Iface())
    p.initGui()
    p.run(2)
    check(p.dialog is not None and p.dialog.tabs.currentIndex() == 2,
          "ventana única, pestaña de índices")
    p.unload()
    from qgis.PyQt.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()
    QgsProject.instance().clear()
    app.exitQgis()


if __name__ == "__main__":
    main()
    try:
        gui()
    except ImportError:
        print("(sin QGIS: prueba de interfaz omitida)")
    print("\n%d fallos" % len(FAIL))
    shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(1 if FAIL else 0)

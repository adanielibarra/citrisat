"""Network: QGIS proxy -> GDAL, Copernicus Data Space items, connection test.

A local web server serves a small SCL GeoTIFF and a local proxy forwards
and counts the requests, so we can see that GDAL really goes through the
proxy taken from QGIS. No internet needed.
Run with the Python that ships with QGIS:  python tests/test_network.py
"""
import http.server
import os
import shutil
import socketserver
import sys
import tempfile
import threading
import urllib.request

import numpy as np
from osgeo import gdal, osr

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
gdal.UseExceptions()

FAIL = []


def check(c, m):
    print(("OK   " if c else "FAIL ") + m)
    if not c:
        FAIL.append(m)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve(directory):
    handler = lambda *a, **k: Quiet(*a, directory=directory, **k)  # noqa
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


HITS = []


class Proxy(http.server.BaseHTTPRequestHandler):
    """Plain HTTP forward proxy (absolute URLs), enough for GDAL."""

    def log_message(self, *a):
        pass

    def _fwd(self, method):
        HITS.append((method, self.path))
        req = urllib.request.Request(self.path, method=method)
        for h in ("Range",):
            if self.headers.get(h):
                req.add_header(h, self.headers[h])
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
        try:
            r = opener.open(req, timeout=10)
            code, body, hdrs = r.status, r.read(), r.headers
        except urllib.error.HTTPError as e:
            code, body, hdrs = e.code, e.read(), e.headers
        self.send_response(code)
        for k in ("Content-Type", "Content-Range", "Accept-Ranges",
                  "Content-Length", "Last-Modified"):
            if hdrs.get(k):
                self.send_header(k, hdrs[k])
        self.end_headers()
        if method != "HEAD":
            self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        self._fwd("GET")

    def do_HEAD(self):  # noqa: N802
        self._fwd("HEAD")


def make_scl(path):
    ds = gdal.GetDriverByName("GTiff").Create(path, 256, 256, 1,
                                              gdal.GDT_Byte,
                                              ["TILED=YES"])
    ds.SetGeoTransform((499980, 20, 0, 2700000, 0, -20))
    s = osr.SpatialReference()
    s.ImportFromEPSG(32614)
    ds.SetProjection(s.ExportToWkt())
    ds.GetRasterBand(1).WriteArray(np.full((256, 256), 4, np.uint8))
    ds = None


def cdse_item(href_scl):
    a = lambda b, h: {"href": h % b, "type": "image/jp2",  # noqa: E731
                      "alternate": {"https": {
                          "href": "https://download.dataspace.copernicus.eu"
                                  "/odata/x/%s" % b}}}
    s3 = "s3://eodata/Sentinel-2/MSI/L2A/2024/03/05/X.SAFE/%s.jp2"
    assets = {k: a(k, s3) for k in ("B04_10m", "B04_20m", "B08_10m",
                                    "B05_20m", "B8A_20m", "B11_20m")}
    assets["SCL_20m"] = {"href": href_scl}
    return {
        "id": "S2A_MSIL2A_20240305T170451_N0510_R069_T14QNG_20240305T231106",
        "collection": "sentinel-2-l2a",
        "geometry": None,
        "properties": {"datetime": "2024-03-05T17:04:51Z",
                       "eo:cloud_cover": 3.1, "platform": "sentinel-2a",
                       "grid:code": "MGRS-14QNG",
                       "processing:version": "05.10"},
        "assets": assets}


def main():
    from qgis.core import QgsApplication, QgsNetworkAccessManager
    from qgis.PyQt.QtCore import QCoreApplication as _QCA
    from qgis.PyQt.QtNetwork import QNetworkProxy
    _QCA.setOrganizationName("CitriSatTest")
    _QCA.setApplicationName("CitriSatTest")
    app = QgsApplication([], False)
    app.initQgis()
    for k in ("GDAL_HTTP_PROXY", "http_proxy", "https_proxy", "HTTP_PROXY",
              "HTTPS_PROXY", "ALL_PROXY", "all_proxy", "no_proxy",
              "NO_PROXY"):
        os.environ.pop(k, None)
    from citrisat.core import network, stac_client, downloader, i18n
    i18n.set_lang("es")
    tmp = tempfile.mkdtemp(prefix="citrisat_net_")
    web = proxy = None
    try:
        # --- QGIS proxy -> GDAL options
        nam = QgsNetworkAccessManager.instance()
        nam.setFallbackProxyAndExcludes(
            QNetworkProxy(QNetworkProxy.HttpProxy, "proxy.uat.mx", 3128,
                          "dani", "secreto"), [], [])
        url, up = network.qgis_proxy()
        check(url == "http://proxy.uat.mx:3128" and up == "dani:secreto",
              "proxy de QGIS leído (%s)" % url)
        o = network.gdal_options()
        check(o.get("GDAL_HTTP_PROXY") == "http://proxy.uat.mx:3128"
              and o.get("GDAL_HTTP_PROXYUSERPWD") == "dani:secreto",
              "el proxy de QGIS pasa a las opciones de GDAL")
        check(o.get("GDAL_HTTP_TIMEOUT") and o.get(
            "GDAL_HTTP_CONNECTTIMEOUT"), "hay tiempos máximos de espera")
        check("secreto" not in network.describe(o)
              and "proxy.uat.mx" in network.describe(o),
              "el registro muestra el proxy sin la contraseña")
        nam.setFallbackProxyAndExcludes(
            QNetworkProxy(QNetworkProxy.NoProxy), [], [])
        check("GDAL_HTTP_PROXY" not in network.gdal_options(proxy=("", "")),
              "sin proxy no se pone nada")

        # --- CDSE options and keys
        c = network.gdal_options("cdse", "AK", "SK", proxy=("", ""))
        check(c["AWS_S3_ENDPOINT"] == "eodata.dataspace.copernicus.eu"
              and c["AWS_VIRTUAL_HOSTING"] == "FALSE"
              and c["AWS_NO_SIGN_REQUEST"] == "NO"
              and c["AWS_ACCESS_KEY_ID"] == "AK",
              "opciones S3 de Copernicus")
        os.environ["CDSE_S3_ACCESS_KEY"] = "ENVK"
        os.environ["CDSE_S3_SECRET_KEY"] = "ENVS"
        c2 = network.gdal_options("cdse", proxy=("", ""))
        check(c2["AWS_ACCESS_KEY_ID"] == "ENVK"
              and c2["AWS_SECRET_ACCESS_KEY"] == "ENVS",
              "claves leídas de las variables de entorno")
        check("ENVS" not in network.describe(c2),
              "el registro no muestra las claves")
        del os.environ["CDSE_S3_ACCESS_KEY"], os.environ["CDSE_S3_SECRET_KEY"]

        # --- CDSE item parsing and search payload
        sent = []

        def fake(url, payload):
            sent.append((url, payload))
            return {"features": [cdse_item("s3://eodata/x/SCL_20m.jp2")],
                    "links": []}
        sc = stac_client.search((-99, 23, -98.9, 23.1), "2024-03-01",
                                "2024-03-10", collection_key="cdse-l2a",
                                max_cloud=40, post_json=fake)
        u, pl = sent[0]
        check(u == "https://stac.dataspace.copernicus.eu/v1/search"
              and "query" not in pl and pl["filter"]["args"][1] == 40,
              "búsqueda en Copernicus con filtro CQL2 de nubes")
        s = sc[0]
        check(s.assets["B04"].key == "B04_10m"
              and s.assets["B05"].key == "B05_20m"
              and s.assets["SCL"].key == "SCL_20m",
              "bandas de Copernicus a su resolución nativa")
        check(s.assets["B04"].href.startswith("s3://eodata/"),
              "Copernicus usa la ruta s3, no el enlace https con token")
        check(downloader.gdal_path(s.assets["B04"].href).startswith(
            "/vsis3/eodata/"), "ruta GDAL /vsis3/eodata/...")
        check(s.tile == "14QNG" and s.date == "2024-03-05",
              "tesela y fecha de un item de Copernicus")
        check(abs(s.assets["B04"].offset + 0.1) < 1e-9
              and s.assets["B04"].scale == 0.0001,
              "scale/offset por baseline 05.10 cuando el catálogo no lo da")
        # Earth Search still uses query and https
        sent.clear()
        stac_client.search((-99, 23, -98.9, 23.1), "2024-03-01",
                           "2024-03-10", post_json=lambda u, p: (
                               sent.append(p) or {"features": [],
                                                  "links": []}))
        check("query" in sent[0] and "filter" not in sent[0],
              "Earth Search sigue usando query")

        # --- GDAL really goes through the proxy, inside a worker thread
        make_scl(os.path.join(tmp, "scl.tif"))
        web = serve(tmp)
        proxy = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Proxy)
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
        href = "http://127.0.0.1:%d/scl.tif" % web.server_address[1]
        purl = "http://127.0.0.1:%d" % proxy.server_address[1]
        opts = network.gdal_options(proxy=(purl, ""))
        res = {}

        def worker():
            res["r"] = network.check(
                "es-c1", (-99, 23, -98.9, 23.1), "2024-03-01",
                "2024-03-10",
                post_json=lambda u, p: {"features": [dict(
                    cdse_item(href), collection="sentinel-2-c1-l2a",
                    assets={"scl": {"href": href}})], "links": []},
                opts=opts)
        t = threading.Thread(target=worker)
        t.start()
        t.join(60)
        r = res.get("r", [])
        check(len(r) == 2 and all(ok for ok, _ in r),
              "prueba de conexión: catálogo y lectura correctos (%s)"
              % [m for _, m in r])
        check(any("scl.tif" in p for _, p in HITS),
              "GDAL pasa por el proxy (%d peticiones)" % len(HITS))
        # a dead proxy gives a clear error instead of hanging
        dead = network.gdal_options(proxy=("http://127.0.0.1:9", ""))
        dead["GDAL_HTTP_CONNECTTIMEOUT"] = "3"
        dead["GDAL_HTTP_MAX_RETRY"] = "0"
        gdal.VSICurlClearCache()
        res.clear()

        def worker2():
            res["r"] = network.check(
                "es-c1", (-99, 23, -98.9, 23.1), "2024-03-01",
                "2024-03-10",
                post_json=lambda u, p: {"features": [dict(
                    cdse_item(href + "?x=1"),
                    assets={"scl": {"href": href + "?x=1"}})],
                    "links": []}, opts=dead)
        t = threading.Thread(target=worker2)
        t.start()
        t.join(60)
        r = res.get("r", [])
        check(len(r) == 2 and r[0][0] and not r[1][0],
              "proxy caído: falla la lectura con mensaje (%s)"
              % (r[-1][1][:90] if r else "sin respuesta"))
        # S3 reads are signed with the user's keys (fake S3 endpoint)
        auth = []

        class S3(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _h(self):
                auth.append((self.path, self.headers.get("Authorization",
                                                         "")))
                self.send_response(403)
                self.send_header("Content-Length", "0")
                self.end_headers()
            do_GET = do_HEAD = _h  # noqa: N815
        s3 = socketserver.ThreadingTCPServer(("127.0.0.1", 0), S3)
        threading.Thread(target=s3.serve_forever, daemon=True).start()
        so = network.gdal_options("cdse", "MIACCESO", "MISECRETO",
                                  proxy=("", ""))
        so.update({"AWS_S3_ENDPOINT": "127.0.0.1:%d" % s3.server_address[1],
                   "AWS_HTTPS": "NO", "GDAL_HTTP_MAX_RETRY": "0"})
        res.clear()

        def worker3():
            downloader.set_remote_options(so)
            try:
                gdal.Open("/vsis3/eodata/Sentinel-2/x/SCL_20m.jp2")
            except Exception as e:
                res["e"] = str(e)
        t = threading.Thread(target=worker3)
        t.start()
        t.join(30)
        s3.shutdown()
        check(auth and auth[0][0].startswith("/eodata/Sentinel-2/")
              and "Credential=MIACCESO/" in auth[0][1],
              "GDAL firma la lectura S3 con la clave del usuario")
        check("e" in res, "un 403 de S3 da error, no se queda colgado")
        stac_fail = network.check(
            "es-c1", (-99, 23, -98.9, 23.1), "2024-03-01", "2024-03-10",
            post_json=lambda u, p: (_ for _ in ()).throw(
                OSError("Network unreachable")), opts=opts)
        check(len(stac_fail) == 1 and not stac_fail[0][0]
              and "catálogo" in stac_fail[0][1],
              "catálogo caído: se dice que falla el catálogo")
    finally:
        for s in (web, proxy):
            if s:
                s.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
        app.exitQgis()
    print("\n%d fallos" % len(FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())

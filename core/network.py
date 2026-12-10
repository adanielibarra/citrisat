"""Network settings for the GDAL side of the download, and a connection test.

The STAC search goes through the QGIS network stack, so it already uses the
proxy configured in QGIS. The pixel reads go through GDAL (/vsicurl/,
/vsis3/), which does not know about the QGIS proxy. Here the QGIS proxy (or
the system proxy, when QGIS is set to use it) is translated into GDAL
options. Copernicus Data Space (CDSE) data is read through its S3 endpoint
with the user's S3 keys (created at
https://eodata-s3keysmanager.dataspace.copernicus.eu/panel/s3-credentials).
"""

import os
import time

from .i18n import tr

# fail instead of hanging forever on a dead connection
TIMEOUTS = {
    "GDAL_HTTP_CONNECTTIMEOUT": "20",
    "GDAL_HTTP_TIMEOUT": "90",
}

CDSE_OPTIONS = {
    "AWS_S3_ENDPOINT": "eodata.dataspace.copernicus.eu",
    "AWS_HTTPS": "YES",
    "AWS_VIRTUAL_HOSTING": "FALSE",
    "AWS_NO_SIGN_REQUEST": "NO",
    "GDAL_HTTP_TCP_KEEPALIVE": "YES",
}
CDSE_KEY_PAGE = ("https://eodata-s3keysmanager.dataspace.copernicus.eu/"
                 "panel/s3-credentials")
ENV_KEYS = ("CDSE_S3_ACCESS_KEY", "CDSE_S3_SECRET_KEY")


def qgis_proxy(test_url="https://earth-search.aws.element84.com/v1"):
    """(proxy, userpwd) as GDAL wants them, or ("", "") for none.

    Uses the proxy QGIS itself uses (Settings > Network); when QGIS uses
    the system proxy, asks Qt for the system proxy of test_url."""
    try:
        from qgis.core import QgsNetworkAccessManager
        from qgis.PyQt.QtCore import QUrl
        from qgis.PyQt.QtNetwork import (QNetworkProxy, QNetworkProxyFactory,
                                         QNetworkProxyQuery)
    except ImportError:
        return "", ""
    nam = QgsNetworkAccessManager.instance()
    px = nam.fallbackProxy()
    kinds = {QNetworkProxy.ProxyType.HttpProxy: "http",
             QNetworkProxy.ProxyType.HttpCachingProxy: "http",
             QNetworkProxy.ProxyType.Socks5Proxy: "socks5h"}
    if px.type() not in kinds or not px.hostName():
        sys_px = QNetworkProxyFactory.systemProxyForQuery(
            QNetworkProxyQuery(QUrl(test_url)))
        px = next((p for p in sys_px if p.type() in kinds and p.hostName()),
                  None)
        if px is None:
            return "", ""
    url = "%s://%s:%d" % (kinds[px.type()], px.hostName(), px.port())
    userpwd = ("%s:%s" % (px.user(), px.password())) if px.user() else ""
    return url, userpwd


def cdse_keys(access=None, secret=None):
    """Keys typed in the dialog, else the environment variables."""
    access = access or os.environ.get(ENV_KEYS[0]) or ""
    secret = secret or os.environ.get(ENV_KEYS[1]) or ""
    return access.strip(), secret.strip()


def gdal_options(source="earth-search", access=None, secret=None,
                 proxy=None):
    """Options for the GDAL reads of one download.

    proxy: (url, userpwd) or None to read it from QGIS. A GDAL_HTTP_PROXY
    already set in the environment is respected."""
    opts = dict(TIMEOUTS)
    if not os.environ.get("GDAL_HTTP_PROXY"):
        url, userpwd = qgis_proxy() if proxy is None else proxy
        if url:
            opts["GDAL_HTTP_PROXY"] = url
            if userpwd:
                opts["GDAL_HTTP_PROXYUSERPWD"] = userpwd
    if source == "cdse":
        a, s = cdse_keys(access, secret)
        opts.update(CDSE_OPTIONS)
        opts["AWS_ACCESS_KEY_ID"] = a
        opts["AWS_SECRET_ACCESS_KEY"] = s
    return opts


def describe(opts):
    """One line for the log, without secrets."""
    parts = []
    if opts.get("GDAL_HTTP_PROXY"):
        parts.append(tr("net.proxy", opts["GDAL_HTTP_PROXY"]))
    else:
        parts.append(tr("net.noproxy"))
    if "AWS_S3_ENDPOINT" in opts:
        parts.append(tr("net.cdse", "***" if opts.get("AWS_ACCESS_KEY_ID")
                        else tr("net.nokeys")))
    return "; ".join(parts)


def check(collection_key, bbox, date_from, date_to, post_json, opts,
          log=None):
    """Connection test in two steps: catalogue search, then reading a small
    window of one SCL band with GDAL. Returns a list of (ok, message).

    Runs outside the main thread (QgsTask)."""
    from osgeo import gdal
    from . import stac_client
    from .downloader import gdal_path, set_remote_options
    log = log or (lambda m: None)
    out = []
    t0 = time.time()
    try:
        sc = stac_client.search(bbox, date_from, date_to,
                                collection_key=collection_key, max_cloud=100,
                                bands=["SCL"], post_json=post_json,
                                max_items=1)
    except Exception as e:
        out.append((False, tr("net.stac.fail", e)))
        return out
    out.append((True, tr("net.stac.ok", len(sc), time.time() - t0)))
    log(out[-1][1])
    sc = [s for s in sc if "SCL" in s.assets]
    if not sc:
        out.append((False, tr("net.noscene")))
        return out
    href = sc[0].assets["SCL"].href
    set_remote_options(opts)
    t0 = time.time()
    try:
        ds = gdal.Open(gdal_path(href))
        b = ds.GetRasterBand(1)
        n = min(64, ds.RasterXSize, ds.RasterYSize)
        b.ReadRaster(0, 0, n, n)
        out.append((True, tr("net.gdal.ok", sc[0].label,
                             time.time() - t0)))
    except Exception as e:
        msg = str(e)
        hint = ""
        if "403" in msg or "Access Denied" in msg or "InvalidAccessKeyId" \
                in msg or "SignatureDoesNotMatch" in msg:
            hint = tr("net.hint.keys")
        elif "timed out" in msg.lower() or "resolve" in msg.lower() \
                or "connect" in msg.lower():
            hint = tr("net.hint.proxy")
        out.append((False, tr("net.gdal.fail", msg) + hint))
    log(out[-1][1])
    return out

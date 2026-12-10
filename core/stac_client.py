"""Minimal STAC API client (search + pagination) with no external deps.

The HTTP transport is injectable: inside QGIS we use QgsBlockingNetworkRequest
(respects QGIS proxy settings); outside QGIS (tests) plain urllib.
"""

import json
import urllib.request
from dataclasses import dataclass, field

from .bands import BANDS, find_asset
from .i18n import tr
from .compat import qenum

EARTH_SEARCH_URL = "https://earth-search.aws.element84.com/v1"
CDSE_URL = "https://stac.dataspace.copernicus.eu/v1"

COLLECTIONS = {
    # key: (label, url, collection id)
    # label is an i18n key
    "es-c1": ("coll.c1", EARTH_SEARCH_URL, "sentinel-2-c1-l2a"),
    "es-l2a": ("coll.old", EARTH_SEARCH_URL, "sentinel-2-l2a"),
    # Copernicus Data Space: JPEG2000 on S3, needs the user's S3 keys
    "cdse-l2a": ("coll.cdse", CDSE_URL, "sentinel-2-l2a"),
}
# where the pixels are read from (see core.network.gdal_options)
SOURCE_OF = {"es-c1": "earth-search", "es-l2a": "earth-search",
             "cdse-l2a": "cdse"}

MAX_ITEMS = 1000


class StacError(Exception):
    pass


def urllib_post_json(url, payload, timeout=60):
    """POST payload as JSON, or GET if payload is None."""
    if not str(url).lower().startswith(("https://", "http://")):
        raise StacError("Only http(s) STAC URLs are allowed: %s" % url)
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, method="GET" if payload is None else "POST",
        headers={"Content-Type": "application/json",
                 "Accept": "application/geo+json"})
    # the scheme is checked above (http/https only)
    with urllib.request.urlopen(req, timeout=timeout) as r:  # nosec B310
        return json.loads(r.read().decode("utf-8"))


def qgis_post_json(url, payload, timeout=60):
    """POST (or GET if payload is None) using the QGIS network stack,
    so the user's proxy/SSL settings apply."""
    from qgis.core import QgsBlockingNetworkRequest
    from qgis.PyQt.QtCore import QUrl, QByteArray
    from qgis.PyQt.QtNetwork import QNetworkRequest

    req = QNetworkRequest(QUrl(url))
    req.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
    req.setRawHeader(b"Accept", b"application/geo+json")
    blocking = QgsBlockingNetworkRequest()
    if payload is None:
        err = blocking.get(req)
    else:
        err = blocking.post(
            req, QByteArray(json.dumps(payload).encode("utf-8")))
    if err != qenum(QgsBlockingNetworkRequest, "ErrorCode", "NoError"):
        raise StacError(tr("stac.net", blocking.errorMessage()))
    content = bytes(blocking.reply().content())
    try:
        return json.loads(content.decode("utf-8"))
    except ValueError as e:
        raise StacError(tr("stac.json", e))


@dataclass
class BandAsset:
    band: str
    key: str
    href: str
    scale: float
    offset: float


@dataclass
class Scene:
    id: str
    collection: str
    datetime: str
    date: str
    tile: str
    cloud_tile: float
    baseline: str
    platform: str
    assets: dict = field(default_factory=dict)  # band -> BandAsset
    missing: list = field(default_factory=list)
    footprint: dict = None   # GeoJSON geometry of valid data (lon/lat)
    datatake: str = ""       # same value = same satellite pass

    @property
    def label(self):
        return "%s  %s  %s" % (self.date, self.tile, self.platform)


def _tile_of(props, item_id):
    if props.get("s2:mgrs_tile"):
        return props["s2:mgrs_tile"]
    zone = props.get("mgrs:utm_zone")
    if zone is not None:
        return "%s%s%s" % (zone, props.get("mgrs:latitude_band", ""),
                           props.get("mgrs:grid_square", ""))
    code = props.get("grid:code", "")
    if code.startswith("MGRS-"):
        return code[5:]
    parts = item_id.split("_")
    return parts[1] if len(parts) > 1 else "?"


def _datatake_of(props, item_id, sc):
    """Key shared by all tiles of one satellite pass."""
    if props.get("s2:datatake_id"):
        return str(props["s2:datatake_id"])
    parts = item_id.split("_")
    # S2B_T30SXG_20260822T105845_L2A -> sensing start time
    if len(parts) > 2 and "T" in parts[2] and len(parts[2]) == 15:
        return "%s_%s" % (parts[0], parts[2])
    return "%s_%s" % (sc.platform, sc.date)


def _baseline_ge_4(baseline):
    try:
        return float(baseline) >= 4.0
    except (TypeError, ValueError):
        return None


def _scale_offset(asset, band, baseline):
    """Reflectance = DN * scale + offset, taken from STAC raster:bands.

    Fallback when the catalogue does not declare it: ESA convention,
    scale 1e-4 and offset -0.1 (BOA_ADD_OFFSET = -1000) for processing
    baseline >= 04.00, offset 0 before. SCL is categorical (1, 0).
    """
    if band == "SCL":
        return 1.0, 0.0
    rb = asset.get("raster:bands") or []
    if rb and ("scale" in rb[0] or "offset" in rb[0]):
        return float(rb[0].get("scale", 1.0)), float(rb[0].get("offset", 0.0))
    ge4 = _baseline_ge_4(baseline)
    if ge4 is None:
        # unknown baseline: be explicit rather than silently wrong
        return 0.0001, float("nan")
    return 0.0001, (-0.1 if ge4 else 0.0)


def _href(asset, prefer_s3=False):
    """Earth Search: the public https copy. CDSE: the s3:// path (its
    https links need a different, short-lived token)."""
    href = asset["href"]
    alts = asset.get("alternate") or {}
    if prefer_s3:
        if href.startswith("s3://"):
            return href
        s3 = (alts.get("s3") or {}).get("href")
        return s3 or href
    alt = (alts.get("https") or {}).get("href")
    if href.startswith("s3://") and alt:
        return alt
    return href


def parse_item(item, bands, prefer_s3=False):
    props = item.get("properties", {})
    dt = props.get("datetime") or ""
    baseline = str(props.get("s2:processing_baseline", props.get(
        "processing:version", "")))
    sc = Scene(
        id=item["id"], collection=item.get("collection", ""), datetime=dt,
        date=dt[:10], tile=_tile_of(props, item["id"]),
        cloud_tile=float(props.get("eo:cloud_cover", float("nan"))),
        baseline=baseline, platform=props.get("platform", ""))
    sc.footprint = item.get("geometry")
    sc.datatake = _datatake_of(props, item["id"], sc)
    for b in bands:
        key, asset = find_asset(item.get("assets", {}), b)
        if asset is None:
            sc.missing.append(b)
            continue
        scale, offset = _scale_offset(asset, b, baseline)
        sc.assets[b] = BandAsset(b, key, _href(asset, prefer_s3), scale,
                                 offset)
    return sc


def search(bbox_4326, date_from, date_to, collection_key="es-c1",
           max_cloud=60, bands=None, post_json=None, max_items=MAX_ITEMS):
    """Search scenes. bbox_4326 = (minx, miny, maxx, maxy) lon/lat.

    Returns a list of Scene sorted by date. Follows 'next' links.
    """
    if post_json is None:
        post_json = urllib_post_json
    bands = bands or list(BANDS.keys())
    _, url, coll = COLLECTIONS[collection_key]
    cdse = SOURCE_OF.get(collection_key) == "cdse"
    payload = {
        "collections": [coll],
        "bbox": list(bbox_4326),
        "datetime": "%sT00:00:00Z/%sT23:59:59Z" % (date_from, date_to),
        "limit": min(100, max_items),
    }
    if cdse:
        # CDSE documents the Filter extension (CQL2), not "query"
        payload["filter-lang"] = "cql2-json"
        payload["filter"] = {"op": "<=", "args": [
            {"property": "eo:cloud_cover"}, max_cloud]}
    else:
        payload["query"] = {"eo:cloud_cover": {"lte": max_cloud}}
    endpoint = url.rstrip("/") + "/search"
    scenes, seen = [], set()
    pages = 0
    while True:
        try:
            fc = post_json(endpoint, payload)
        except StacError:
            raise
        except Exception as e:  # network, HTTP, JSON
            raise StacError(tr("stac.fail", e))
        if "features" not in fc:
            raise StacError(tr("stac.unexpected", str(fc)[:300]))
        for item in fc["features"]:
            if item["id"] in seen:
                continue
            seen.add(item["id"])
            scenes.append(parse_item(item, bands, prefer_s3=cdse))
        pages += 1
        nxt = [lk for lk in fc.get("links", []) if lk.get("rel") == "next"]
        if not nxt or len(scenes) >= max_items or pages > 50:
            break
        lk = nxt[0]
        if lk.get("method", "GET").upper() == "POST" and lk.get("body"):
            body = dict(payload)
            if lk.get("merge"):
                body.update(lk["body"])
            else:
                body = lk["body"]
            endpoint, payload = lk["href"], body
        else:
            endpoint, payload = lk["href"], None  # GET
    scenes.sort(key=lambda s: (s.datetime, s.tile))
    return scenes


def find_duplicates(scenes, aoi_wkt_4326):
    """Scenes of the same satellite pass that repeat another tile.

    Within each pass, the first tile whose valid-data footprint contains
    the whole AOI is kept; the other tiles of that pass are returned as
    {scene_id: kept_tile}. If no single tile contains the AOI, nothing is
    marked (the AOI needs both tiles). Without footprints, nothing is
    marked either: better to download twice than to lose data.
    """
    from osgeo import ogr
    aoi = ogr.CreateGeometryFromWkt(aoi_wkt_4326)
    groups = {}
    for sc in scenes:
        groups.setdefault(sc.datatake, []).append(sc)
    dup = {}
    for group in groups.values():
        if len(group) < 2:
            continue
        keeper = None
        for sc in sorted(group, key=lambda s: s.tile):
            if not sc.footprint:
                continue
            fp = ogr.CreateGeometryFromJson(json.dumps(sc.footprint))
            if fp is not None and fp.Contains(aoi):
                keeper = sc
                break
        if keeper is None:
            continue
        for sc in group:
            if sc is not keeper:
                dup[sc.id] = keeper.tile
    return dup

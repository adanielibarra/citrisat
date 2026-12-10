"""Clip Sentinel-2 COGs to an area of interest without resampling.

Only GDAL/OGR/OSR (bundled with QGIS) are used, so this module runs inside
QGIS and in plain Python with GDAL.

Strategy per scene:
  1. Open the SCL band remotely (/vsicurl/), transform the AOI polygon to
     the tile CRS, compute an integer pixel window snapped to the 20 m grid.
  2. Read only that SCL window, rasterize the AOI polygon on it and compute
     the clear fraction (SCL in CLEAR_SCL). Skip the scene if below the
     user threshold, before downloading anything else.
  3. Read the same window from every band (integer srcWin, same CRS: no
     resampling at all) and write two stacks: 10 m and 20 m.
  4. Optionally a third stack with everything at 10 m (bilinear for
     reflectance, nearest for SCL). Off by default.
"""

import json
import math
import os

from osgeo import gdal, ogr, osr

from .bands import BANDS, CLEAR_SCL
from .i18n import tr

gdal.UseExceptions()

GDAL_REMOTE_OPTIONS = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif,.TIF,.tiff,.jp2,.JP2",
    "GDAL_HTTP_MAX_RETRY": "4",
    "GDAL_HTTP_RETRY_DELAY": "3",
    "GDAL_HTTP_MULTIRANGE": "YES",
    "GDAL_HTTP_MERGE_CONSECUTIVE_RANGES": "YES",
    "VSI_CACHE": "TRUE",
    "AWS_NO_SIGN_REQUEST": "YES",
}

GTIFF_OPTS = ["COMPRESS=DEFLATE", "PREDICTOR=2", "TILED=YES",
              "BIGTIFF=IF_SAFER"]

SNAP = 20.0  # metres, common multiple of 10 and 20 m grids


class SceneSkipped(Exception):
    pass


def set_remote_options(extra=None):
    """GDAL options for remote reads in the current thread. extra comes
    from core.network.gdal_options (proxy, timeouts, CDSE S3 keys)."""
    opts = dict(GDAL_REMOTE_OPTIONS)
    opts.update(extra or {})
    for k, v in opts.items():
        gdal.SetThreadLocalConfigOption(k, v)


def gdal_path(href):
    if href.startswith("s3://"):
        return "/vsis3/" + href[5:]
    if href.startswith("http://") or href.startswith("https://"):
        return "/vsicurl/" + href
    return href  # local path (tests)


def _srs_4326():
    s = osr.SpatialReference()
    s.ImportFromEPSG(4326)
    s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return s


def aoi_to_raster_srs(aoi_wkt_4326, ds):
    """Return an OGR geometry of the AOI in the CRS of `ds`."""
    geom = ogr.CreateGeometryFromWkt(aoi_wkt_4326)
    dst = osr.SpatialReference()
    dst.ImportFromWkt(ds.GetProjection())
    dst.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    geom.Segmentize(0.001)  # ~100 m in degrees, keeps edges honest
    geom.Transform(osr.CoordinateTransformation(_srs_4326(), dst))
    return geom


def snapped_window(geom, ds, buffer_m=20.0, snap=SNAP):
    """Integer pixel window (xoff, yoff, xsize, ysize) of `ds` that covers
    geom + buffer, with bounds snapped to a `snap` metre grid anchored at
    the raster origin. Same bounds work for 10 and 20 m bands of the tile.
    Returns (window, bounds) or raises SceneSkipped if outside the tile.
    """
    gt = ds.GetGeoTransform()
    if abs(gt[2]) > 0 or abs(gt[4]) > 0:
        raise ValueError("Rotated rasters not supported")
    minx, maxx, miny, maxy = geom.GetEnvelope()
    minx -= buffer_m
    maxx += buffer_m
    miny -= buffer_m
    maxy += buffer_m
    ox, oy = gt[0], gt[3]
    # snap outward relative to the origin
    minx = ox + math.floor((minx - ox) / snap) * snap
    maxx = ox + math.ceil((maxx - ox) / snap) * snap
    maxy = oy - math.floor((oy - maxy) / snap) * snap
    miny = oy - math.ceil((oy - miny) / snap) * snap
    # clamp to raster extent
    rx0, ry1 = ox, oy
    rx1 = ox + gt[1] * ds.RasterXSize
    ry0 = oy + gt[5] * ds.RasterYSize
    minx, maxx = max(minx, rx0), min(maxx, rx1)
    miny, maxy = max(miny, ry0), min(maxy, ry1)
    if minx >= maxx or miny >= maxy:
        raise SceneSkipped(tr("core.outside"))
    return _window_for(ds, (minx, miny, maxx, maxy)), (minx, miny, maxx, maxy)


def _window_for(ds, bounds):
    gt = ds.GetGeoTransform()
    minx, miny, maxx, maxy = bounds
    xoff = int(round((minx - gt[0]) / gt[1]))
    yoff = int(round((maxy - gt[3]) / gt[5]))
    xsize = int(round((maxx - minx) / gt[1]))
    ysize = int(round((miny - maxy) / gt[5]))
    return xoff, yoff, xsize, ysize


def clear_fraction(scl_window_ds, geom):
    """Fraction of AOI pixels (polygon, not bbox) whose SCL is clear.
    Pixels with no data (SCL 0, outside swath) count as not clear.
    Returns (fraction, n_pixels, histogram dict)."""
    arr = scl_window_ds.GetRasterBand(1).ReadAsArray()
    mem = gdal.GetDriverByName("MEM").Create(
        "", scl_window_ds.RasterXSize, scl_window_ds.RasterYSize, 1,
        gdal.GDT_Byte)
    mem.SetGeoTransform(scl_window_ds.GetGeoTransform())
    mem.SetProjection(scl_window_ds.GetProjection())
    drv = ogr.GetDriverByName("Memory")
    src = drv.CreateDataSource("aoi")
    srs = osr.SpatialReference()
    srs.ImportFromWkt(scl_window_ds.GetProjection())
    lyr = src.CreateLayer("aoi", srs, ogr.wkbUnknown)
    feat = ogr.Feature(lyr.GetLayerDefn())
    feat.SetGeometry(geom)
    lyr.CreateFeature(feat)
    gdal.RasterizeLayer(mem, [1], lyr, burn_values=[1],
                        options=["ALL_TOUCHED=FALSE"])
    mask = mem.GetRasterBand(1).ReadAsArray().astype(bool)
    if mask.sum() == 0:
        # polygon smaller than one 20 m pixel centre: use touched pixels
        mem.GetRasterBand(1).Fill(0)
        gdal.RasterizeLayer(mem, [1], lyr, burn_values=[1],
                            options=["ALL_TOUCHED=TRUE"])
        mask = mem.GetRasterBand(1).ReadAsArray().astype(bool)
    vals = arr[mask]
    n = int(vals.size)
    if n == 0:
        return 0.0, 0, {}
    hist = {}
    for v in set(vals.tolist()):
        hist[int(v)] = int((vals == v).sum())
    clear = sum(hist.get(c, 0) for c in CLEAR_SCL)
    return clear / float(n), n, hist


def _open(href):
    return gdal.Open(gdal_path(href))


def _read_window_to_mem(ds, window, name):
    """Copy an integer pixel window of ds into an in-memory GeoTIFF.
    Integer srcWin in the native CRS: pixels are copied, not resampled."""
    out = gdal.Translate("/vsimem/%s.tif" % name, ds, srcWin=list(window),
                         format="GTiff")
    return out


def _write_stack(path, mem_datasets, band_ids, scene, meta_extra):
    vrt_path = "/vsimem/stack_%s.vrt" % os.path.basename(path)
    srcs = [d.GetDescription() for d in mem_datasets]
    vrt = gdal.BuildVRT(vrt_path, srcs, separate=True)
    del vrt  # flush to /vsimem
    out = gdal.Translate(path, vrt_path, format="GTiff",
                         outputType=gdal.GDT_UInt16,
                         creationOptions=GTIFF_OPTS)
    for i, b in enumerate(band_ids, start=1):
        band = out.GetRasterBand(i)
        band.SetDescription(b)
        band.SetNoDataValue(0)
        if b != "SCL":
            a = scene.assets[b]
            band.SetScale(a.scale)
            if not math.isnan(a.offset):
                band.SetOffset(a.offset)
        band.SetMetadata({"band": b, "long_name": BANDS[b][2]})
    md = {
        "scene_id": scene.id, "collection": scene.collection,
        "datetime": scene.datetime, "tile": scene.tile,
        "processing_baseline": scene.baseline, "platform": scene.platform,
        "reflectance": "DN * scale + offset (per band)",
    }
    md.update({k: str(v) for k, v in meta_extra.items()})
    out.SetMetadata(md)
    out.FlushCache()
    out = None
    gdal.Unlink(vrt_path)


def _resample_to_10m(path10, path20, band_ids_10, band_ids_20, out_path,
                     scene, meta_extra):
    """Everything at 10 m on the exact grid of the 10 m stack."""
    ref = gdal.Open(path10)
    gt = ref.GetGeoTransform()
    w, h = ref.RasterXSize, ref.RasterYSize
    bounds = (gt[0], gt[3] + gt[5] * h, gt[0] + gt[1] * w, gt[3])
    parts = []
    for i, b in enumerate(band_ids_20, start=1):
        alg = "near" if b == "SCL" else "bilinear"
        p = "/vsimem/rs_%s_%s.tif" % (scene.id, b)
        single = "/vsimem/src_%s_%s.tif" % (scene.id, b)
        # band extraction first: Warp's band selection needs GDAL >= 3.7
        gdal.Translate(single, path20, bandList=[i], format="GTiff")
        gdal.Warp(p, single, outputBounds=bounds,
                  xRes=gt[1], yRes=abs(gt[5]), resampleAlg=alg,
                  srcNodata=0, dstNodata=0, format="GTiff")
        gdal.Unlink(single)
        parts.append(p)
    vrt_path = "/vsimem/all10_%s.vrt" % scene.id
    # separate=True takes band 1 of each source: expand the 10 m stack
    expanded = []
    for i in range(1, len(band_ids_10) + 1):
        p = "/vsimem/b10_%s_%d.tif" % (scene.id, i)
        gdal.Translate(p, path10, bandList=[i], format="GTiff")
        expanded.append(p)
    gdal.BuildVRT(vrt_path, expanded + parts, separate=True)
    out = gdal.Translate(out_path, vrt_path, format="GTiff",
                         outputType=gdal.GDT_UInt16,
                         creationOptions=GTIFF_OPTS)
    ids = band_ids_10 + band_ids_20
    for i, b in enumerate(ids, start=1):
        band = out.GetRasterBand(i)
        band.SetDescription(b)
        band.SetNoDataValue(0)
        if b != "SCL":
            a = scene.assets[b]
            band.SetScale(a.scale)
            if not math.isnan(a.offset):
                band.SetOffset(a.offset)
    md = {"scene_id": scene.id, "resampled_to_10m":
          "20 m bands bilinear, SCL nearest"}
    md.update({k: str(v) for k, v in meta_extra.items()})
    out.SetMetadata(md)
    out = None
    for p in expanded + parts + [vrt_path]:
        gdal.Unlink(p)


def process_scene(scene, aoi_wkt_4326, out_dir, bands, min_clear=0.7,
                  buffer_m=20.0, resample_10m=False, feedback=None,
                  gdal_opts=None):
    """Download one scene clipped to the AOI. Returns a manifest record.

    feedback: optional callable(str) for log messages; may raise to cancel.
    Raises SceneSkipped when the scene is rejected (cloudy / outside).
    """
    log = feedback or (lambda m: None)
    set_remote_options(gdal_opts)
    if "SCL" not in scene.assets:
        raise SceneSkipped(tr("core.noscl"))
    tag = "%s_%s_%s" % (scene.date.replace("-", ""), scene.tile,
                        scene.id.split("_")[0])
    scl_ds = _open(scene.assets["SCL"].href)
    geom = aoi_to_raster_srs(aoi_wkt_4326, scl_ds)
    win20, bounds = snapped_window(geom, scl_ds, buffer_m=buffer_m)
    scl_win = _read_window_to_mem(scl_ds, win20, "scl_" + tag)
    frac, npx, hist = clear_fraction(scl_win, geom)
    log(tr("core.clear", scene.label, 100 * frac, npx))
    record = {
        "scene_id": scene.id, "collection": scene.collection,
        "date": scene.date, "datetime": scene.datetime, "tile": scene.tile,
        "platform": scene.platform, "baseline": scene.baseline,
        "cloud_tile_pct": scene.cloud_tile,
        "clear_aoi_pct": round(100 * frac, 2), "aoi_px20": npx,
        "scl_hist": json.dumps(hist, sort_keys=True),
        "crs": osr.SpatialReference(wkt=scl_ds.GetProjection())
        .GetAuthorityCode(None) or "",
        "bounds": ",".join("%.1f" % v for v in bounds),
    }
    if frac < min_clear:
        gdal.Unlink(scl_win.GetDescription())
        record["status"] = "skipped_cloudy"
        raise SceneSkipped(tr("core.cloudy", 100 * frac, 100 * min_clear),
                           record)
    os.makedirs(out_dir, exist_ok=True)
    wanted = [b for b in bands if b in scene.assets]
    b10 = [b for b in wanted if BANDS[b][1] == 10]
    b20 = [b for b in wanted if BANDS[b][1] == 20]
    outputs = {}
    extra = {"clear_aoi_pct": record["clear_aoi_pct"],
             "clear_scl_classes": ",".join(map(str, CLEAR_SCL))}
    for res, ids in ((10, b10), (20, b20)):
        if not ids:
            continue
        mems = []
        for b in ids:
            log("  %s (%d m)" % (b, res))
            if b == "SCL":
                mems.append(scl_win)
                continue
            ds = _open(scene.assets[b].href)
            win = _window_for(ds, bounds)
            mems.append(_read_window_to_mem(ds, win, "%s_%s" % (b, tag)))
            ds = None
        path = os.path.join(out_dir, "S2_%s_%dm.tif" % (tag, res))
        _write_stack(path, mems, ids, scene, extra)
        for m in mems:
            gdal.Unlink(m.GetDescription())
        outputs["%dm" % res] = path
    if resample_10m and "10m" in outputs and "20m" in outputs:
        p = os.path.join(out_dir, "S2_%s_all10m.tif" % tag)
        _resample_to_10m(outputs["10m"], outputs["20m"], b10, b20, p,
                         scene, extra)
        outputs["all10m"] = p
    if "SCL" not in b20:  # SCL was read for the cloud check only
        gdal.Unlink(scl_win.GetDescription())
    record["status"] = "ok"
    record["files"] = ";".join(os.path.basename(v) for v in outputs.values())
    record["scales"] = json.dumps(
        {b: [scene.assets[b].scale, scene.assets[b].offset]
         for b in wanted if b != "SCL"})
    record["outputs"] = outputs
    return record


MANIFEST_FIELDS = ["scene_id", "collection", "date", "datetime", "tile",
                   "platform", "baseline", "cloud_tile_pct", "clear_aoi_pct",
                   "aoi_px20", "status", "reason", "crs", "bounds", "files",
                   "scales", "scl_hist"]


def append_manifest(out_dir, records):
    import csv
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "manifest.csv")
    new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_FIELDS,
                           extrasaction="ignore")
        if new:
            w.writeheader()
        for r in records:
            w.writerow(r)
    return path

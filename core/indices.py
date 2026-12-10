"""Module 2+3: per-pixel cleaning and vegetation / chlorophyll indices,
summarised per parcel.

Inputs are the stacks written by module 1 (S2_<tag>_10m.tif / _20m.tif,
DN with per-band scale/offset) and the manifest.csv of that folder.

Choices (agreed defaults, all overridable):
  * valid pixels: SCL in (4, 5)  (vegetation, not vegetated)
  * inner buffer of each parcel: 10 m, applied in the tile UTM CRS
  * NDVI at 10 m (SCL 20 m mapped to 10 m by 2x2 repetition, exact because
    the grids are aligned by module 1)
  * red-edge indices at 20 m; B04 brought to 20 m by 2x2 block mean of
    reflectance (no upsampling of 20 m bands)
  * parcel summary: median, p25, number of valid pixels, valid fraction
  * minimum valid area per parcel: 10 pixels of 20 m (4000 m2); below
    that the row is kept with empty values and a flag
  * a parcel that falls in two tiles on the same date gets the scene with
    more valid pixels (no mosaicking, the chosen scene is recorded)

Formulas (reflectance r = DN * scale + offset):
  NDVI  = (B08 - B04) / (B08 + B04)
  NDRE  = (B8A - B05) / (B8A + B05)
  MTCI  = (B06 - B05) / (B05 - B04)      NaN where B05 - B04 <= 0
  CIre  = B07 / B05 - 1
  NDMI  = (B8A - B11) / (B8A + B11)   water in the canopy (SWIR)
"""

import csv
import math
import os

import numpy as np
from osgeo import gdal, ogr, osr

from .i18n import tr

gdal.UseExceptions()

INDICES = {
    # name: (resolution, needed bands, description)
    "NDVI": (10, ("B04", "B08"), "vigor general"),
    "NDRE": (20, ("B05", "B8A"), "proxy de clorofila (red-edge)"),
    "MTCI": (20, ("B04", "B05", "B06"), "MERIS Terrestrial Chlorophyll "
             "Index adaptado a S2"),
    "CIre": (20, ("B05", "B07"), "Chlorophyll Index red-edge"),
    "NDMI": (20, ("B8A", "B11"), "agua en la copa (SWIR)"),
}
DEFAULT_INDICES = list(INDICES.keys())
VALID_SCL_DEFAULT = (4, 5)
NODATA = -9999.0

TABLE_FIELDS = ["parcel_id", "date", "index", "median", "p25", "n_valid",
                "n_total", "valid_frac", "flag", "tile", "scene_id",
                "platform", "resolution_m"]


class IndicesError(Exception):
    pass


# ------------------------------------------------------------ reading
def read_scenes(folder):
    """Downloaded scenes listed as ok in manifest.csv, with file paths.
    Later rows win if the same scene was downloaded twice."""
    man = os.path.join(folder, "manifest.csv")
    if not os.path.exists(man):
        raise IndicesError(tr("cx.nomanifest", folder))
    out = {}
    with open(man, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("status") != "ok":
                continue
            files = (r.get("files") or "").split(";")
            p10 = [x for x in files if x.endswith("_10m.tif")
                   and not x.endswith("all10m.tif")]
            p20 = [x for x in files if x.endswith("_20m.tif")]
            if not p10 or not p20:
                continue
            r["path10"] = os.path.join(folder, p10[0])
            r["path20"] = os.path.join(folder, p20[0])
            if os.path.exists(r["path10"]) and os.path.exists(r["path20"]):
                out[r["scene_id"]] = r
    return sorted(out.values(), key=lambda r: (r["date"], r["tile"]))


def _bands_by_name(ds):
    return {ds.GetRasterBand(i).GetDescription(): i
            for i in range(1, ds.RasterCount + 1)}


def _reflectance(ds, idx):
    """Band as float32 reflectance, NaN where DN is nodata (0)."""
    b = ds.GetRasterBand(idx)
    dn = b.ReadAsArray().astype(np.float32)
    scale = b.GetScale() or 1.0
    offset = b.GetOffset() or 0.0
    r = dn * scale + offset
    r[dn == 0] = np.nan
    return r


def block_mean_2x2(a):
    """10 m -> 20 m by 2x2 mean; NaN if any of the four is NaN."""
    h, w = (a.shape[0] // 2) * 2, (a.shape[1] // 2) * 2
    a = a[:h, :w]
    return a.reshape(h // 2, 2, w // 2, 2).mean(axis=(1, 3))


def repeat_2x2(a, shape):
    return np.repeat(np.repeat(a, 2, axis=0), 2, axis=1)[:shape[0],
                                                         :shape[1]]


def _div(a, b):
    with np.errstate(divide="ignore", invalid="ignore"):
        out = a / b
    out[~np.isfinite(out)] = np.nan
    return out


def compute_indices(path10, path20, valid_scl=VALID_SCL_DEFAULT,
                    wanted=None):
    """Returns dict name -> (array float32 with NaN, geotransform, wkt)
    and the valid masks. Invalid pixels (SCL / nodata) are NaN."""
    wanted = wanted or DEFAULT_INDICES
    d10, d20 = gdal.Open(path10), gdal.Open(path20)
    n10, n20 = _bands_by_name(d10), _bands_by_name(d20)
    if "SCL" not in n20:
        raise IndicesError(tr("cx.noscl", path20))
    scl = d20.GetRasterBand(n20["SCL"]).ReadAsArray()
    ok20 = np.isin(scl, list(valid_scl))
    shape10 = (d10.RasterYSize, d10.RasterXSize)
    if (shape10[0] != 2 * scl.shape[0] or shape10[1] != 2 * scl.shape[1]
            or d10.GetGeoTransform()[0] != d20.GetGeoTransform()[0]
            or d10.GetGeoTransform()[3] != d20.GetGeoTransform()[3]):
        raise IndicesError(tr("cx.grid", os.path.basename(path10)))
    ok10 = repeat_2x2(ok20, shape10)
    cache = {}

    def band(name):
        if name in cache:
            return cache[name]
        if name in n10:
            v = _reflectance(d10, n10[name])
        elif name in n20:
            v = _reflectance(d20, n20[name])
        else:
            raise IndicesError(tr("cx.band", name))
        cache[name] = v
        return v

    out = {}
    for name in wanted:
        res, needed, _ = INDICES[name]
        try:
            for b in needed:
                band(b)
        except IndicesError:
            continue  # index not computable with the bands downloaded
        if name == "NDVI":
            a = _div(band("B08") - band("B04"), band("B08") + band("B04"))
        elif name == "NDRE":
            a = _div(band("B8A") - band("B05"), band("B8A") + band("B05"))
        elif name == "MTCI":
            b4 = block_mean_2x2(band("B04"))
            den = band("B05") - b4
            den[den <= 0] = np.nan
            a = _div(band("B06") - band("B05"), den)
        elif name == "CIre":
            a = _div(band("B07"), band("B05")) - 1.0
        elif name == "NDMI":
            a = _div(band("B8A") - band("B11"), band("B8A") + band("B11"))
        a = a.astype(np.float32)
        a[~(ok10 if res == 10 else ok20)] = np.nan
        ds = d10 if res == 10 else d20
        out[name] = (a, ds.GetGeoTransform(), ds.GetProjection())
    return out, {10: ok10, 20: ok20}


# ------------------------------------------------------------ parcels
def parcel_labels(parcels, gt, wkt, shape, inner_buffer=10.0):
    """Rasterize parcels (list of (id, wkt_4326)) on a grid with pixel
    centre rule, after a negative buffer in the grid CRS (metres).
    Returns label array (0 = none, k = parcels[k-1]) and total pixel
    counts before masking."""
    src = osr.SpatialReference()
    src.ImportFromEPSG(4326)
    src.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    dst = osr.SpatialReference(wkt=wkt)
    dst.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    ct = osr.CoordinateTransformation(src, dst)
    mem = gdal.GetDriverByName("MEM").Create("", shape[1], shape[0], 1,
                                             gdal.GDT_Int32)
    mem.SetGeoTransform(gt)
    mem.SetProjection(wkt)
    vds = ogr.GetDriverByName("Memory").CreateDataSource("p")
    lyr = vds.CreateLayer("p", dst, ogr.wkbUnknown)
    lyr.CreateField(ogr.FieldDefn("k", ogr.OFTInteger))
    for k, (_, gwkt) in enumerate(parcels, start=1):
        g = ogr.CreateGeometryFromWkt(gwkt)
        g.Transform(ct)
        if inner_buffer:
            g = g.Buffer(-inner_buffer)
        if g is None or g.IsEmpty():
            continue
        f = ogr.Feature(lyr.GetLayerDefn())
        f.SetField("k", k)
        f.SetGeometry(g)
        lyr.CreateFeature(f)
    gdal.RasterizeLayer(mem, [1], lyr, options=["ATTRIBUTE=k"])
    return mem.GetRasterBand(1).ReadAsArray()


def summarise(arr, labels, n_parcels, min_valid):
    """Per parcel: median, p25, n_valid, n_total."""
    res = {}
    flat_l = labels.ravel()
    flat_a = arr.ravel()
    inside = flat_l > 0
    totals = np.bincount(flat_l[inside], minlength=n_parcels + 1)
    valid = inside & np.isfinite(flat_a)
    order = np.argsort(flat_l[valid], kind="stable")
    lv = flat_l[valid][order]
    av = flat_a[valid][order]
    bounds = np.searchsorted(lv, np.arange(1, n_parcels + 2))
    for k in range(1, n_parcels + 1):
        vals = av[bounds[k - 1]:bounds[k]]
        n_tot = int(totals[k])
        n_val = int(vals.size)
        if n_tot == 0:
            res[k] = (None, None, 0, 0, "no_pixels")
        elif n_val < min_valid:
            res[k] = (None, None, n_val, n_tot,
                      "few_valid_pixels (%d<%d)" % (n_val, min_valid))
        else:
            res[k] = (float(np.median(vals)),
                      float(np.percentile(vals, 25)), n_val, n_tot, "")
    return res


# ------------------------------------------------------------ writing
def write_index_raster(path, arrays, names):
    a0, gt, wkt = arrays[names[0]]
    ds = gdal.GetDriverByName("GTiff").Create(
        path, a0.shape[1], a0.shape[0], len(names), gdal.GDT_Float32,
        ["COMPRESS=DEFLATE", "PREDICTOR=3", "TILED=YES"])
    ds.SetGeoTransform(gt)
    ds.SetProjection(wkt)
    for i, n in enumerate(names, start=1):
        a = arrays[n][0].copy()
        a[~np.isfinite(a)] = NODATA
        b = ds.GetRasterBand(i)
        b.WriteArray(a)
        b.SetNoDataValue(NODATA)
        b.SetDescription(n)
    ds.FlushCache()
    ds = None


def process_folder(folder, parcels, out_dir=None, indices=None,
                   valid_scl=VALID_SCL_DEFAULT, inner_buffer=10.0,
                   min_valid_area=4000.0, write_rasters=True,
                   feedback=None):
    """parcels: list of (parcel_id, wkt in EPSG:4326).
    Returns (table_path, list of raster paths, rows)."""
    log = feedback or (lambda m: None)
    out_dir = out_dir or os.path.join(folder, "indices")
    os.makedirs(out_dir, exist_ok=True)
    indices = indices or DEFAULT_INDICES
    scenes = read_scenes(folder)
    if not scenes:
        raise IndicesError(tr("cx.noscenes"))
    n = len(parcels)
    # best[(date, parcel_k, index)] = row with most valid pixels
    best = {}
    rasters = []
    for i, sc in enumerate(scenes):
        log(tr("cx.scene", i + 1, len(scenes), sc["date"], sc["tile"]))
        try:
            arrays, _ = compute_indices(sc["path10"], sc["path20"],
                                        valid_scl, indices)
        except IndicesError as e:
            log(tr("cx.skip", e))
            continue
        if write_rasters:
            tag = os.path.basename(sc["path10"])[:-len("_10m.tif")]
            for res in (10, 20):
                names = [k for k in indices if k in arrays
                         and INDICES[k][0] == res]
                if names:
                    p = os.path.join(out_dir, "IDX_%s_%dm.tif"
                                     % (tag[3:], res))
                    write_index_raster(p, arrays, names)
                    rasters.append(p)
        label_cache = {}
        for name, (arr, gt, wkt) in arrays.items():
            res = INDICES[name][0]
            if res not in label_cache:
                label_cache[res] = parcel_labels(parcels, gt, wkt,
                                                 arr.shape, inner_buffer)
            labels = label_cache[res]
            min_px = int(math.ceil(min_valid_area / float(res * res)))
            stats = summarise(arr, labels, n, min_px)
            for k, (med, p25, nv, nt, flag) in stats.items():
                if nt == 0:
                    continue  # parcel not in this tile
                row = {
                    "parcel_id": parcels[k - 1][0], "date": sc["date"],
                    "index": name,
                    "median": "" if med is None else round(med, 5),
                    "p25": "" if p25 is None else round(p25, 5),
                    "n_valid": nv, "n_total": nt,
                    "valid_frac": round(nv / float(nt), 4),
                    "flag": flag, "tile": sc["tile"],
                    "scene_id": sc["scene_id"],
                    "platform": sc.get("platform", ""),
                    "resolution_m": res,
                }
                key = (sc["date"], k, name)
                if key not in best or nv > best[key]["n_valid"]:
                    best[key] = row
    seen = {r["parcel_id"] for r in best.values()}
    missing = [str(pid) for pid, _ in parcels if pid not in seen]
    if missing:
        log(tr("cx.missing", len(missing), ", ".join(missing[:20])
               + (" ..." if len(missing) > 20 else "")))
    rows = sorted(best.values(), key=lambda r: (str(r["parcel_id"]),
                                                r["date"], r["index"]))
    table = os.path.join(out_dir, "indices_parcelas.csv")
    with open(table, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=TABLE_FIELDS)
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(out_dir, "parametros.txt"), "w",
              encoding="utf-8") as f:
        f.write("CitriSat modulo 2+3\n")
        f.write("clases SCL validas: %s\n" % ",".join(map(str, valid_scl)))
        f.write("margen interior: %.1f m\n" % inner_buffer)
        f.write("area valida minima por parcela: %.0f m2\n" % min_valid_area)
        f.write("indices: %s\n" % ", ".join(indices))
        f.write("B04 a 20 m: media 2x2 de reflectancia\n")
        f.write("resumen: mediana y percentil 25\n")
        f.write("escenas: %d\n" % len(scenes))
    log(tr("cx.table", table, len(rows)))
    return table, rasters, rows

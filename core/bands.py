"""Sentinel-2 L2A band definitions used by CitriSat.

Asset keys follow the stactools-sentinel2 convention used by Earth Search v1
(red, nir, rededge1...). Upper-case band ids (B04...) and the eo:bands name
are accepted as fallbacks so the code does not break if a catalogue renames
assets.
"""

from collections import OrderedDict

# band id -> (candidate asset keys, native resolution in metres, description)
BANDS = OrderedDict([
    # Earth Search key, plain id, Copernicus Data Space key (native res.)
    ("B02", (["blue", "B02", "B02_10m"], 10, "Blue 490 nm")),
    ("B03", (["green", "B03", "B03_10m"], 10, "Green 560 nm")),
    ("B04", (["red", "B04", "B04_10m"], 10, "Red 665 nm")),
    ("B08", (["nir", "B08", "B08_10m"], 10, "NIR 842 nm")),
    ("B05", (["rededge1", "B05", "B05_20m"], 20, "Red edge 705 nm")),
    ("B06", (["rededge2", "B06", "B06_20m"], 20, "Red edge 740 nm")),
    ("B07", (["rededge3", "B07", "B07_20m"], 20, "Red edge 783 nm")),
    ("B8A", (["nir08", "B8A", "B8A_20m"], 20, "Narrow NIR 865 nm")),
    ("B11", (["swir16", "B11", "B11_20m"], 20, "SWIR 1610 nm")),
    ("B12", (["swir22", "B12", "B12_20m"], 20, "SWIR 2190 nm")),
    ("SCL", (["scl", "SCL", "SCL_20m"], 20, "Scene classification")),
])

DEFAULT_BANDS = list(BANDS.keys())

# SCL classes counted as "clear" inside the area of interest.
# 4 vegetation, 5 not vegetated, 6 water, 7 unclassified.
# Excluded: 0 no data, 1 saturated/defective, 2 dark area/topographic shadow,
# 3 cloud shadow, 8/9 cloud medium/high probability, 10 thin cirrus, 11 snow.
CLEAR_SCL = (4, 5, 6, 7)

SCL_NAMES = {
    0: "no data", 1: "saturated/defective", 2: "dark/topographic shadow",
    3: "cloud shadow", 4: "vegetation", 5: "not vegetated", 6: "water",
    7: "unclassified", 8: "cloud medium prob.", 9: "cloud high prob.",
    10: "thin cirrus", 11: "snow/ice",
}


def native_res(band_id):
    return BANDS[band_id][1]


def find_asset(assets, band_id):
    """Return (asset_key, asset_dict) for a band id, or (None, None)."""
    candidates, _, _ = BANDS[band_id]
    for key in candidates:
        if key in assets:
            return key, assets[key]
    # fallback: look at eo:bands names
    for key, asset in assets.items():
        for b in asset.get("eo:bands", []) or []:
            name = (b.get("name") or "").upper()
            if name == band_id or name == band_id.replace("B0", "B"):
                if "jp2" not in key.lower():
                    return key, asset
    return None, None

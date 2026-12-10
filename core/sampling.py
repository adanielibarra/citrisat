"""Field sampling points from the alerts (no QGIS needed).

Cases: parcels with a chlorophyll alert, in this order of priority
  1  chl_only + decline_local      loses chlorophyll, not water, on its own
  2  chl_only, any other alert
  3  chl_water_unclear + decline_local
  4  chl_water_unclear, any other alert
  5  chl_and_water                  probable lack of water
  6  water_only
Within a priority, the strongest anomaly first (lowest z of the comparison
that raised the alert). Without the combined label (no NDMI), the
chlorophyll status alone is used: decline_local, decline_no_nb,
below_neighbours, decline_regional.

Controls: for each case, the nearest parcel in "ok" status that is not
already a control (paired design: same area, same weather, same
date). Without "ok" parcels nearby (max_control_dist), the case goes
without control and the table says so.

Each parcel gets one point inside it (point on surface, given by the
caller), so that the point always falls inside the polygon.
"""

import csv
import math
import os
from html import escape as _html_escape

from .i18n import tr


def escape(text):
    """Escape text for the GPX (XML) file we write."""
    return _html_escape(str(text), quote=True)


PRIORITY_COMBO = [
    ("chl_only", "decline_local"),
    ("chl_only", None),
    ("chl_water_unclear", "decline_local"),
    ("chl_water_unclear", None),
    ("chl_and_water", None),
    ("water_only", None),
]
PRIORITY_STATUS = ["decline_local", "decline_no_nb", "below_neighbours",
                   "decline_regional"]
FIELDS = ["order", "code", "role", "parcel_id", "priority", "combo",
          "status", "since", "z", "pair", "pair_dist_m", "lat", "lon"]


def _num(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _priority(a, use_combo):
    if use_combo:
        for i, (combo, status) in enumerate(PRIORITY_COMBO, start=1):
            if a.get("combo") == combo and (status is None
                                           or a["status"] == status):
                return i
        return None
    if a["status"] in PRIORITY_STATUS:
        return PRIORITY_STATUS.index(a["status"]) + 1
    return None


def _z(a):
    """z of the comparison that raised the alert (for ordering)."""
    if a["status"] in ("decline_local", "below_neighbours"):
        z = _num(a.get("z_nb_last"))
    else:
        z = _num(a.get("z_clim_last"))
    if a.get("combo") == "water_only":
        z = None  # water-only rows carry chlorophyll z; keep their order
    return z if z is not None else 0.0


def select(alert_rows, points, centroids=None, chl_index="NDRE",
           max_cases=10, controls_per_case=1, max_control_dist=5000.0):
    """alert_rows: rows of alertas_parcelas.csv (dicts).
    points: {parcel_id: (lon, lat)} point inside each parcel.
    centroids: {parcel_id: (x, y)} in metres, for the nearest control
    (if None, controls are not chosen).
    Returns a list of dicts with FIELDS."""
    rows = [a for a in alert_rows if a["index"] == chl_index
            and str(a["parcel_id"]) in points]
    use_combo = any(a.get("combo") for a in rows)
    cases = []
    for a in rows:
        pr = _priority(a, use_combo)
        if pr is not None:
            cases.append((pr, _z(a), str(a["parcel_id"]), a))
    cases.sort(key=lambda c: (c[0], c[1], c[2]))
    cases = cases[:max_cases]
    pool = [str(a["parcel_id"]) for a in rows if a["status"] == "ok"
            and (not use_combo or a.get("combo") in ("ok", ""))]
    by_id = {str(a["parcel_id"]): a for a in rows}
    used = set()
    out = []
    n = 0
    for pr, z, pid, a in cases:
        n += 1
        code = "C%02d" % n
        out.append(_row(n, code, "case", pid, pr, a, z, "", "", points))
        if not centroids or pid not in centroids:
            continue
        cx, cy = centroids[pid]
        cand = sorted(
            (math.hypot(centroids[q][0] - cx, centroids[q][1] - cy), q)
            for q in pool if q not in used and q in centroids)
        got = 0
        for d, q in cand:
            if got >= controls_per_case or d > max_control_dist:
                break
            used.add(q)
            got += 1
            out.append(_row(n, "%s-K%d" % (code, got), "control", q, "",
                            by_id[q], None, code, round(d), points))
        if got < controls_per_case:
            out[-1 - got]["pair"] = tr("smp.nocontrol")
    return out


def _row(order, code, role, pid, pr, a, z, pair, dist, points):
    lon, lat = points[pid]
    return {
        "order": order, "code": code, "role": role, "parcel_id": pid,
        "priority": pr, "combo": a.get("combo", ""), "status": a["status"],
        "since": a.get("since", ""),
        "z": "" if z is None else round(z, 2), "pair": pair,
        "pair_dist_m": dist, "lat": round(lat, 7), "lon": round(lon, 7)}


def write_csv(rows, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    return path


def write_gpx(rows, path, creator="CitriSat"):
    """GPX 1.1 waypoints, one per row. Name = code + parcel id."""
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<gpx version="1.1" creator="%s" '
             'xmlns="http://www.topografix.com/GPX/1/1">' % escape(creator)]
    for r in rows:
        name = "%s %s" % (r["code"], r["parcel_id"])
        if r["role"] == "case":
            desc = "%s; %s; %s" % (
                tr("cb." + r["combo"]) if r["combo"] else "",
                tr("st." + r["status"]),
                tr("tv.since", r["since"]) if r["since"] else "")
        else:
            desc = tr("smp.control_of", r["pair"], r["pair_dist_m"])
        lines.append('  <wpt lat="%.7f" lon="%.7f">' % (r["lat"], r["lon"]))
        lines.append("    <name>%s</name>" % escape(name))
        lines.append("    <desc>%s</desc>" % escape(desc.strip("; ")))
        lines.append("    <sym>%s</sym>" % ("Flag, Red" if r["role"] == "case"
                                            else "Flag, Green"))
        lines.append("  </wpt>")
    lines.append("</gpx>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def write_all(rows, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    return (write_csv(rows, os.path.join(out_dir, "muestreo.csv")),
            write_gpx(rows, os.path.join(out_dir, "muestreo.gpx")))

"""Module 4+5: time series per parcel and anomalies.

Input: indices/indices_parcelas.csv written by module 2+3 (long format,
one row per parcel, date and index). Only rows with a median value are
used (rows flagged for too few valid pixels are skipped).

Steps, per parcel and index (all parameters overridable):

1. Smoothing. Savitzky-Golay generalised to irregular dates: at each date a
   polynomial (order 2) is fitted by least squares to the observations
   within +/- half_window days (30) and evaluated at that date. With
   regular spacing this is exactly Savitzky-Golay; Sentinel-2 dates are
   irregular once cloudy dates are dropped, so the local fit is done on
   the real dates.
   Optional outlier pass (on by default): observations whose residual to
   the first fit is beyond 3 robust standard deviations (1.4826 * MAD of
   the residuals) are marked and the fit is repeated without them. Meant
   for cloud or shadow pixels that the SCL mask let through.

2. Anomaly against the parcel's own history ("normal for this time of
   year"). For a date d, the baseline is the smoothed values of the same
   parcel within +/- clim_window days of the day of year of d, in OTHER
   years only. z_clim = (x - median) / sigma, where sigma is the larger of
   1.4826 * MAD of the baseline and the noise of the parcel's series
   (1.4826 * MAD of raw - smoothed). Needs at least min_years other years
   and min_baseline observations; otherwise it stays empty.

3. Anomaly against the neighbours on the same date. Neighbours are the
   parcels whose centroid is within nb_radius metres (at least
   min_neighbours of them, otherwise empty). d = x - median(neighbours).
   Since a parcel can be structurally above or below its neighbours
   (spacing, age, grass between rows), d is compared with the parcel's
   own history of d: z_nb = (d - median(d)) / sigma (same sigma rule).

4. Alerts. A run is a sequence of consecutive observations of the series
   with z <= threshold (-1.5). A run of at least min_consecutive (3)
   observations raises an alert. Fixed codes (independent of language):
       decline_local     both anomalies in alert: the parcel falls and
                         its neighbours do not
       decline_regional  own-history alert, neighbours available and not
                         in alert: the whole area falls (weather, season)
       decline_no_nb     own-history alert, no neighbour comparison
       below_neighbours  only the neighbour alert
       ok                none of the above
       no_baseline       not enough history nor neighbours to judge

5. Chlorophyll and water together (when both indices are computed). The
   chlorophyll index (NDRE by default) is read together with NDMI (water in
   the canopy) on the last date, using the same comparison that raised the
   chlorophyll alert (neighbours for decline_local and below_neighbours,
   own history otherwise). NDMI state: "falls" (alert: z <= threshold on
   min_consecutive dates), "normal" (z > water_normal, -1, on the last
   min_consecutive dates), "unclear" (anything in between or missing).
       chl_only           chlorophyll falls, water normal
       chl_and_water      both fall: probable lack of water
       chl_water_unclear  chlorophyll falls, water unclear
       water_only         water falls, chlorophyll does not
       ok                 neither
       no_baseline        not enough history nor neighbours
   That chl_only points to something other than water (nutrition,
   disease) is a working hypothesis, not validated for HLB.

All this measures vigour/chlorophyll proxies, not disease. An alert says
"go and look at this parcel", not "this parcel has HLB".
"""

import csv
import math
import os
from collections import defaultdict
from datetime import date as _date

import numpy as np

from .i18n import tr

MAD_K = 1.4826

DEFAULTS = dict(
    half_window=30.0,      # days, smoothing window half width
    order=2,               # polynomial order of the local fit
    outliers=True,         # one pass of robust outlier removal
    outlier_k=3.0,         # robust SDs
    clim_window=20.0,      # days, +/- day-of-year window for the baseline
    min_years=2,           # other years needed in the baseline
    min_baseline=4,        # observations needed in the baseline
    nb_radius=3000.0,      # metres
    min_neighbours=3,
    threshold=-1.5,        # z
    min_consecutive=3,     # observations
    chl_index="NDRE",      # chlorophyll index read together with water
    water_index="NDMI",
    water_normal=-1.0,     # z above this on the last dates = water normal
)

SERIES_FIELDS = ["parcel_id", "index", "date", "doy", "value", "smooth",
                 "outlier", "n_valid", "z_clim", "n_clim", "years_clim",
                 "z_nb", "n_nb", "run_clim", "run_nb", "alert"]
ALERT_FIELDS = ["parcel_id", "index", "status", "since", "last_date",
                "last_smooth", "z_clim_last", "z_nb_last", "n_obs",
                "first_date", "years", "water_state", "combo"]
STATUS_ORDER = ["decline_local", "decline_no_nb", "decline_regional",
                "below_neighbours", "ok", "no_baseline"]
COMBO_ORDER = ["chl_only", "chl_water_unclear", "chl_and_water",
               "water_only", "ok", "no_baseline"]
DECLINES = ("decline_local", "decline_no_nb", "decline_regional",
            "below_neighbours")


class SeriesError(Exception):
    pass


# ------------------------------------------------------------ helpers
def _d(s):
    return _date.fromisoformat(str(s)[:10])


def _mad_sigma(v):
    v = np.asarray(v, dtype=float)
    v = v[np.isfinite(v)]
    if v.size == 0:
        return float("nan")
    return MAD_K * float(np.median(np.abs(v - np.median(v))))


def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _fmt(v, nd=5):
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return ""
    return round(float(v), nd)


# ------------------------------------------------------------ reading
def read_table(path):
    """indices_parcelas.csv -> {(parcel_id, index): [(date, value, n_valid)]}
    sorted by date. parcel_id is kept as text."""
    if not os.path.exists(path):
        raise SeriesError(tr("ts.err.table", path))
    out = defaultdict(list)
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            v = _num(r.get("median"))
            if v is None:
                continue
            out[(str(r["parcel_id"]), r["index"])].append(
                (_d(r["date"]), v, int(float(r.get("n_valid") or 0))))
    for k in out:
        # one value per date (module 2+3 already keeps one, be safe)
        seen = {}
        for d, v, n in out[k]:
            if d not in seen or n > seen[d][2]:
                seen[d] = (d, v, n)
        out[k] = sorted(seen.values())
    return dict(out)


# ------------------------------------------------------------ smoothing
def local_poly(t, y, half_window, order, use=None):
    """Least-squares polynomial of given order fitted at each t[i] to the
    points within +/- half_window (and use==True). Order is lowered when
    there are too few points; with a single point the value is kept."""
    t = np.asarray(t, dtype=float)
    y = np.asarray(y, dtype=float)
    use = np.ones(t.size, bool) if use is None else np.asarray(use, bool)
    out = np.full(t.size, np.nan)
    for i in range(t.size):
        m = use & (np.abs(t - t[i]) <= half_window)
        n = int(m.sum())
        if n == 0:
            continue
        p = min(order, n - 1)
        # at the ends of the series the window is one-sided and a parabola
        # extrapolates badly: fall back to a straight line there
        left = int((m & (t < t[i])).sum())
        right = int((m & (t > t[i])).sum())
        if min(left, right) < max(1, (left + right) // 4):
            p = min(p, 1)
        if p <= 0:
            out[i] = float(np.mean(y[m]))
            continue
        x = (t[m] - t[i]) / half_window  # centred, scaled: well conditioned
        coef = np.polyfit(x, y[m], p)
        out[i] = float(coef[-1])  # value at x = 0
    return out


def smooth_series(dates, values, half_window=30.0, order=2, outliers=True,
                  outlier_k=3.0):
    """Returns (smoothed array, outlier mask, noise sigma)."""
    t = np.array([d.toordinal() for d in dates], dtype=float)
    y = np.asarray(values, dtype=float)
    out_mask = np.zeros(y.size, bool)
    s = local_poly(t, y, half_window, order)
    if outliers and y.size >= 5:
        res = y - s
        sig = _mad_sigma(res)
        # ignore float round-off: nothing to remove on a near-perfect fit
        if sig > 1e-9:
            dev = res - np.median(res)
            big = np.abs(dev) > outlier_k * sig
            # only isolated spikes: if the date before or after deviates
            # the same way by more than half the limit, it is a real change
            # (start of a decline), not a cloud
            half = 0.5 * outlier_k * sig
            prev_same = np.r_[False, (np.sign(dev[:-1]) == np.sign(dev[1:]))
                              & (np.abs(dev[:-1]) > half)]
            next_same = np.r_[(np.sign(dev[1:]) == np.sign(dev[:-1]))
                              & (np.abs(dev[1:]) > half), False]
            out_mask = big & ~prev_same & ~next_same
            if out_mask.any() and (~out_mask).sum() >= 3:
                s = local_poly(t, y, half_window, order, use=~out_mask)
            else:
                out_mask[:] = False
    noise = _mad_sigma((y - s)[~out_mask])
    return s, out_mask, noise


# ------------------------------------------------------------ anomalies
def _doy_dist(a, b):
    d = abs(a - b) % 365.25
    return min(d, 365.25 - d)


def clim_anomaly(dates, smooth, noise, clim_window, min_years,
                 min_baseline):
    """z against the same parcel, same time of year, other years."""
    n = len(dates)
    z = np.full(n, np.nan)
    nb = np.zeros(n, int)
    ny = np.zeros(n, int)
    doy = np.array([d.timetuple().tm_yday for d in dates], float)
    yrs = np.array([d.year for d in dates])
    ok = np.isfinite(smooth)
    for i in range(n):
        if not ok[i]:
            continue
        m = ok & (yrs != yrs[i]) & np.array(
            [_doy_dist(doy[i], x) <= clim_window for x in doy])
        nb[i] = int(m.sum())
        ny[i] = len(set(yrs[m].tolist()))
        if nb[i] < min_baseline or ny[i] < min_years:
            continue
        base = smooth[m]
        sig = max(_mad_sigma(base), noise if math.isfinite(noise) else 0.0)
        if not sig > 0:
            continue
        z[i] = (smooth[i] - float(np.median(base))) / sig
    return z, nb, ny


def neighbours(centroids, radius, min_n):
    """centroids: {pid: (x, y)} in metres -> {pid: [pids]} (only when at
    least min_n neighbours fall within radius)."""
    ids = list(centroids)
    if not ids:
        return {}
    xy = np.array([centroids[p] for p in ids], float)
    out = {}
    for i, p in enumerate(ids):
        d = np.hypot(xy[:, 0] - xy[i, 0], xy[:, 1] - xy[i, 1])
        idx = [j for j in np.argsort(d) if j != i and d[j] <= radius]
        if len(idx) >= min_n:
            out[p] = [ids[j] for j in idx]
    return out


def runs(cond):
    """Length of the current run of True at each position."""
    r = np.zeros(len(cond), int)
    c = 0
    for i, v in enumerate(cond):
        c = c + 1 if v else 0
        r[i] = c
    return r


def classify(alert_clim, alert_nb, has_clim, has_nb):
    if alert_clim and alert_nb:
        return "decline_local"
    if alert_clim:
        return "decline_regional" if has_nb else "decline_no_nb"
    if alert_nb:
        return "below_neighbours"
    if not has_clim and not has_nb:
        return "no_baseline"
    return "ok"


def water_state(r, cmp, thr, k, normal):
    """State of the water index series r on its last date, using the
    comparison cmp ("clim" or "nb"): falls, normal or unclear."""
    z = r["zc"] if cmp == "clim" else r["zn"]
    run = r["rc"] if cmp == "clim" else r["rn"]
    if run[-1] >= k:
        return "falls"
    tail = z[-k:]
    if len(tail) == k and all(math.isfinite(v) and v > normal
                              for v in tail):
        return "normal"
    return "unclear"


def combine(chl_status, water_status, wstate):
    """Combined label from the chlorophyll status, the water index status
    and the water state measured with the chlorophyll comparison."""
    if chl_status in DECLINES:
        return {"normal": "chl_only", "falls": "chl_and_water"}.get(
            wstate, "chl_water_unclear")
    if water_status in DECLINES:
        return "water_only"
    if chl_status == "no_baseline":
        return "no_baseline"
    return "ok"


# ------------------------------------------------------------ main
def process(table_path, centroids=None, indices=None, out_dir=None,
            feedback=None, **params):
    """centroids: {parcel_id(str): (x, y) metres} or None (no neighbour
    comparison). Returns (series_csv, alerts_csv, series_rows,
    alert_rows)."""
    log = feedback or (lambda m: None)
    p = dict(DEFAULTS)
    p.update({k: v for k, v in params.items() if v is not None})
    data = read_table(table_path)
    if indices:
        data = {k: v for k, v in data.items() if k[1] in indices}
    if not data:
        raise SeriesError(tr("ts.err.empty"))
    out_dir = out_dir or os.path.dirname(table_path)
    os.makedirs(out_dir, exist_ok=True)
    centroids = {str(k): v for k, v in (centroids or {}).items()}
    nbrs = neighbours(centroids, p["nb_radius"], p["min_neighbours"])

    # pass 1: smoothing and own-history anomaly
    S = {}
    for (pid, ix), obs in sorted(data.items()):
        dates = [o[0] for o in obs]
        vals = [o[1] for o in obs]
        s, om, noise = smooth_series(dates, vals, p["half_window"],
                                     p["order"], p["outliers"],
                                     p["outlier_k"])
        z, nb, ny = clim_anomaly(dates, s, noise, p["clim_window"],
                                 p["min_years"], p["min_baseline"])
        S[(pid, ix)] = dict(dates=dates, vals=vals, nv=[o[2] for o in obs],
                            s=s, om=om, noise=noise, zc=z, nc=nb, yc=ny)
    log(tr("ts.msg.smoothed", len(S)))

    # pass 2: neighbours on the same date. The difference with the
    # neighbours is taken on the observed values (outliers out) and then
    # smoothed, so the signal shared by the area cancels before smoothing
    by_date = defaultdict(dict)  # (ix, date) -> {pid: value}
    for (pid, ix), r in S.items():
        for d, v, o in zip(r["dates"], r["vals"], r["om"]):
            if not o:
                by_date[(ix, d)][pid] = v
    for (pid, ix), r in S.items():
        n = len(r["dates"])
        diff = np.full(n, np.nan)
        nn = np.zeros(n, int)
        zn = np.full(n, np.nan)
        r["zn"], r["nn"] = zn, nn
        if pid not in nbrs:
            continue
        for i, d in enumerate(r["dates"]):
            if r["om"][i]:
                continue
            vals = [by_date[(ix, d)][q] for q in nbrs[pid]
                    if q in by_date[(ix, d)]]
            nn[i] = len(vals)
            if len(vals) >= p["min_neighbours"]:
                diff[i] = r["vals"][i] - float(np.median(vals))
        fin = np.isfinite(diff)
        if fin.sum() < p["min_baseline"]:
            continue
        t = np.array([d.toordinal() for d in r["dates"]], float)
        sd = local_poly(t, np.where(fin, diff, 0.0), p["half_window"],
                        p["order"], use=fin)
        # the smoothed difference also gives an estimate on the dates left
        # out (outliers, too few neighbours that day)
        sig = max(_mad_sigma(sd[fin]), _mad_sigma(diff[fin] - sd[fin]))
        if sig > 0:
            ok = np.isfinite(sd)
            zn[ok] = (sd[ok] - float(np.median(sd[fin]))) / sig

    # pass 3: runs and alerts
    thr, k = p["threshold"], p["min_consecutive"]
    series_rows, alert_rows = [], []
    for (pid, ix), r in sorted(S.items()):
        rc = runs([math.isfinite(z) and z <= thr for z in r["zc"]])
        rn = runs([math.isfinite(z) and z <= thr for z in r["zn"]])
        r["rc"], r["rn"] = rc, rn
        codes = []
        for i, d in enumerate(r["dates"]):
            hc, hn = math.isfinite(r["zc"][i]), math.isfinite(r["zn"][i])
            code = classify(rc[i] >= k, rn[i] >= k, hc, hn)
            codes.append(code)
            series_rows.append({
                "parcel_id": pid, "index": ix, "date": d.isoformat(),
                "doy": d.timetuple().tm_yday,
                "value": _fmt(r["vals"][i]), "smooth": _fmt(r["s"][i]),
                "outlier": int(r["om"][i]), "n_valid": r["nv"][i],
                "z_clim": _fmt(r["zc"][i], 3), "n_clim": int(r["nc"][i]),
                "years_clim": int(r["yc"][i]),
                "z_nb": _fmt(r["zn"][i], 3), "n_nb": int(r["nn"][i]),
                "run_clim": int(rc[i]), "run_nb": int(rn[i]),
                "alert": code})
        last = len(codes) - 1
        status = codes[last]
        since = ""
        if status not in ("ok", "no_baseline"):
            # the alert starts at the first date of the run, not when k
            # consecutive dates were reached
            if status == "below_neighbours":
                run_len = rn[last]
            elif status == "decline_local":
                run_len = max(rc[last], rn[last])
            else:
                run_len = rc[last]
            since = r["dates"][last - run_len + 1].isoformat()
        alert_rows.append({
            "parcel_id": pid, "index": ix, "status": status,
            "since": since, "last_date": r["dates"][last].isoformat(),
            "last_smooth": _fmt(r["s"][last]),
            "z_clim_last": _fmt(r["zc"][last], 3),
            "z_nb_last": _fmt(r["zn"][last], 3),
            "n_obs": len(r["dates"]),
            "first_date": r["dates"][0].isoformat(),
            "years": len({d.year for d in r["dates"]}),
            "water_state": "", "combo": ""})

    # chlorophyll and water together, on the chlorophyll index rows
    ci, wi = p["chl_index"], p["water_index"]
    have = {ix for (_, ix) in S}
    if ci in have and wi in have:
        st = {(a["parcel_id"], a["index"]): a for a in alert_rows}
        for a in alert_rows:
            if a["index"] != ci:
                continue
            w = st.get((a["parcel_id"], wi))
            if w is None:
                continue
            cmp = "nb" if a["status"] in ("decline_local",
                                          "below_neighbours") else "clim"
            ws = water_state(S[(a["parcel_id"], wi)], cmp, thr, k,
                             p["water_normal"])
            a["water_state"] = ws
            a["combo"] = combine(a["status"], w["status"], ws)
            w["water_state"] = ws
            w["combo"] = a["combo"]
    else:
        log(tr("ts.msg.nocombo", ci, wi))
    alert_rows.sort(key=lambda a: (STATUS_ORDER.index(a["status"]),
                                   a["index"], a["parcel_id"]))

    series_csv = os.path.join(out_dir, "series_parcelas.csv")
    with open(series_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=SERIES_FIELDS)
        w.writeheader()
        w.writerows(series_rows)
    alerts_csv = os.path.join(out_dir, "alertas_parcelas.csv")
    with open(alerts_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=ALERT_FIELDS)
        w.writeheader()
        w.writerows(alert_rows)
    with open(os.path.join(out_dir, "parametros_series.txt"), "w",
              encoding="utf-8") as f:
        f.write("CitriSat modulo 4+5 (series y anomalias)\n")
        f.write("tabla de entrada: %s\n" % os.path.basename(table_path))
        f.write("suavizado: Savitzky-Golay en fechas irregulares (ajuste "
                "polinomico local), orden %d, ventana +/-%g dias\n"
                % (p["order"], p["half_window"]))
        f.write("atipicos: %s (residuo > %g * 1.4826 MAD)\n"
                % ("si" if p["outliers"] else "no", p["outlier_k"]))
        f.write("anomalia propia: misma parcela, +/-%g dias del dia del "
                "ano, otros anos; minimo %d anos y %d observaciones\n"
                % (p["clim_window"], p["min_years"], p["min_baseline"]))
        f.write("anomalia vecinas: radio %g m, minimo %d vecinas; "
                "diferencia con la mediana de las vecinas comparada con "
                "su propio historial\n"
                % (p["nb_radius"], p["min_neighbours"]))
        f.write("escala robusta: max(1.4826 MAD, ruido de la serie)\n")
        f.write("alerta: z <= %g en %d observaciones seguidas\n"
                % (thr, k))
        f.write("clorofila y agua: %s con %s; agua normal si z > %g en "
                "las ultimas %d fechas, cae si hay alerta, dudosa en "
                "medio\n" % (p["chl_index"], p["water_index"],
                              p["water_normal"], k))
        f.write("parcelas con centroide: %d; con vecinas suficientes: %d\n"
                % (len(centroids), len(nbrs)))
    counts = defaultdict(int)
    for a in alert_rows:
        counts[a["status"]] += 1
    log(tr("ts.msg.done", len(series_rows),
           ", ".join("%s %d" % (s, counts[s]) for s in STATUS_ORDER
                     if counts[s])))
    return series_csv, alerts_csv, series_rows, alert_rows


# ------------------------------------------------------------ reading back
def load_series(series_csv):
    """series_parcelas.csv -> {(parcel_id, index): [row dict, ...]} sorted
    by date, with numbers converted (None where empty)."""
    if not os.path.exists(series_csv):
        raise SeriesError(tr("ts.err.table", series_csv))
    out = defaultdict(list)
    with open(series_csv, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            row = dict(r)
            row["date"] = _d(r["date"])
            for k in ("value", "smooth", "z_clim", "z_nb"):
                row[k] = _num(r.get(k))
            row["outlier"] = r.get("outlier") in ("1", "True", "true")
            out[(str(r["parcel_id"]), r["index"])].append(row)
    for k in out:
        out[k].sort(key=lambda x: x["date"])
    return dict(out)


def load_alerts(alerts_csv):
    """alertas_parcelas.csv -> {(parcel_id, index): row dict}."""
    if not os.path.exists(alerts_csv):
        return {}
    with open(alerts_csv, encoding="utf-8") as f:
        return {(str(r["parcel_id"]), r["index"]): r
                for r in csv.DictReader(f)}


def alert_spans(rows):
    """Consecutive dates with the same non-ok alert code ->
    [(code, first_date, last_date)]."""
    spans = []
    for i, r in enumerate(rows):
        r = dict(r, _i=i)
        code = r.get("alert", "ok")
        if code in ("ok", "no_baseline", ""):
            continue
        if spans and spans[-1][0] == code and spans[-1][3] == r["_i"] - 1:
            spans[-1] = (code, spans[-1][1], r["date"], r["_i"])
        else:
            spans.append((code, r["date"], r["date"], r["_i"]))
    return [s[:3] for s in spans]

"""Test of module 4+5 (series and anomalies) with a synthetic table.

Nine plots on a 500 m grid, 2021-2024, irregular dates (clouds removed).
  * all plots: seasonal cycle + small noise + a fixed offset per plot
  * regional drought: every plot drops 0.06 from June to mid August 2022
  * plot P4 (centre): own decline from June 2024 to the end
  * plot P6: one cloudy date the SCL missed (value -0.15)
Expected: P4 ends as decline_local; the drought gives decline_regional,
never decline_local; the cloudy date is marked as outlier and raises no
alert; no healthy plot ends with an alert of its own; with one year only there is no baseline.

Runs without QGIS:  python tests/test_timeseries.py
"""
import csv
import math
import os
import shutil
import sys
import tempfile
from datetime import date, timedelta

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
from citrisat.core import timeseries as ts  # noqa: E402
from citrisat.core import i18n  # noqa: E402
i18n.set_lang("es")

FAIL = []


def check(c, m):
    print(("OK   " if c else "FAIL ") + m)
    if not c:
        FAIL.append(m)


def make_table(path, years=(2021, 2022, 2023, 2024), seed=1, ndmi=False):
    """With ndmi=True also NDMI: P4 keeps its water (chlorophyll only),
    P7 loses chlorophyll and water from June 2024, P2 loses only water."""
    rng = np.random.default_rng(seed)
    pids = ["P%d" % i for i in range(9)]
    cent = {p: (500.0 * (i % 3), 500.0 * (i // 3)) for i, p in
            enumerate(pids)}
    offs = {p: rng.normal(0, 0.03) for p in pids}
    d = date(years[0], 1, 3)
    dates = []
    while d.year <= years[-1]:
        if rng.random() > 0.4:          # 40 % of passes lost to clouds
            dates.append(d)
        d += timedelta(days=5)
    rows = []
    for p in pids:
        for d in dates:
            doy = d.timetuple().tm_yday
            v = 0.35 + 0.05 * math.sin(2 * math.pi * (doy - 80) / 365.25)
            v += offs[p] + rng.normal(0, 0.006)
            if date(2022, 6, 1) <= d <= date(2022, 8, 15):
                v -= 0.06
            ramp = min(1.0, max(0, (d - date(2024, 6, 1)).days) / 120.0)
            if p == "P4" and d >= date(2024, 6, 1):
                v -= 0.10 * ramp
            if ndmi and p == "P7":
                v -= 0.10 * ramp
            if p == "P6" and d == dates[len(dates) // 2]:
                v = 0.15                 # cloud the SCL missed
            rows.append({"parcel_id": p, "date": d.isoformat(),
                         "index": "NDRE", "median": round(v, 5),
                         "p25": "", "n_valid": 50, "n_total": 50,
                         "valid_frac": 1, "flag": "", "tile": "14QNG",
                         "scene_id": "x", "platform": "s2a",
                         "resolution_m": 20})
            if ndmi:
                w = 0.25 + 0.04 * math.sin(2 * math.pi * (doy - 60) / 365.25)
                w += offs[p] / 2 + rng.normal(0, 0.006)
                if date(2022, 6, 1) <= d <= date(2022, 8, 15):
                    w -= 0.05
                if p in ("P7", "P2"):
                    w -= 0.08 * ramp
                rows.append(dict(rows[-1], index="NDMI",
                                 median=round(w, 5)))
    # a parcel-date with too few pixels must be ignored
    rows.append({"parcel_id": "P0", "date": "2023-03-01", "index": "NDRE",
                 "median": "", "p25": "", "n_valid": 2, "n_total": 50,
                 "valid_frac": 0.04, "flag": "few_valid_pixels (2<10)",
                 "tile": "14QNG", "scene_id": "y", "platform": "s2a",
                 "resolution_m": 20})
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return cent, dates


def main():
    tmp = tempfile.mkdtemp(prefix="citrisat_ts_")
    try:
        # --- smoothing reproduces a parabola exactly (order 2)
        dd = [date(2023, 1, 1) + timedelta(days=int(x))
              for x in (0, 3, 11, 14, 22, 30, 31, 45, 52, 60)]
        t = np.array([x.toordinal() for x in dd], float)
        y = 0.001 * (t - t[0]) ** 2 - 0.02 * (t - t[0]) + 0.4
        s, om, _ = ts.smooth_series(dd, y, 30, 2, outliers=True)
        check(np.allclose(s[2:-2], y[2:-2], atol=1e-9) and not om.any(),
              "suavizado de orden 2 reproduce una parábola exacta (por "
              "dentro; en los extremos ajusta una recta)")

        table = os.path.join(tmp, "indices_parcelas.csv")
        cent, dates = make_table(table)
        series_csv, alerts_csv, srows, arows = ts.process(
            table, centroids=cent, out_dir=tmp)
        check(os.path.exists(series_csv) and os.path.exists(alerts_csv),
              "se escriben series_parcelas.csv y alertas_parcelas.csv")
        check(os.path.exists(os.path.join(tmp, "parametros_series.txt")),
              "se escribe parametros_series.txt")
        check(not any(r["date"] == "2023-03-01" and r["parcel_id"] == "P0"
                      and r["value"] == "" for r in srows),
              "las filas sin valor (pocos píxeles) no entran")

        last = {a["parcel_id"]: a for a in arows}
        check(last["P4"]["status"] == "decline_local",
              "P4 termina como decline_local (%s)" % last["P4"]["status"])
        since = last["P4"]["since"]
        check(since and "2024-06-01" <= since <= "2024-09-30",
              "la caída de P4 empieza entre junio y septiembre de 2024 "
              "(since=%s)" % since)
        others = [p for p in last if p != "P4"]
        bad = [p for p in others if last[p]["status"] in
               ("decline_local", "below_neighbours")]
        check(not bad, "ninguna parcela sana termina con alerta propia "
              "(fallan: %s)" % bad)

        drought = [r for r in srows if "2022-07-01" <= r["date"]
                   <= "2022-08-10" and r["parcel_id"] != "P4"]
        codes = [r["alert"] for r in drought]
        n_reg = codes.count("decline_regional")
        check(n_reg >= 0.6 * len(codes),
              "sequía 2022: mayoría decline_regional (%d de %d)"
              % (n_reg, len(codes)))
        n_loc = codes.count("decline_local")
        check(n_loc <= 0.05 * len(codes),
              "sequía 2022: casi ninguna fecha sale como decline_local "
              "(%d de %d, máximo 3 %%)" % (n_loc, len(codes)))

        cloud_date = dates[len(dates) // 2].isoformat()
        r6 = [r for r in srows if r["parcel_id"] == "P6"
              and r["date"] == cloud_date][0]
        check(r6["outlier"] == 1, "la nube colada en P6 se marca como "
              "atípico")
        check(r6["alert"] in ("ok", "decline_regional"),
              "la nube de P6 no dispara alerta propia (%s)" % r6["alert"])

        # --- no neighbours: decline_no_nb instead of decline_local
        _, _, _, a2 = ts.process(table, centroids=None, out_dir=tmp)
        l2 = {a["parcel_id"]: a for a in a2}
        check(l2["P4"]["status"] == "decline_no_nb",
              "sin capa de parcelas P4 sale como decline_no_nb")

        # --- one year only: no baseline
        t1 = os.path.join(tmp, "one_year.csv")
        c1, _ = make_table(t1, years=(2024,))
        _, _, s1, a1 = ts.process(t1, centroids=None, out_dir=tmp)
        check(all(a["status"] == "no_baseline" for a in a1),
              "con un solo año y sin vecinas: no_baseline")
        check(all(r["z_clim"] == "" for r in s1),
              "con un solo año no hay z_clim")

        # --- chlorophyll and water together
        t3 = os.path.join(tmp, "ndmi.csv")
        c3, _ = make_table(t3, ndmi=True)
        _, _, _, a3 = ts.process(t3, centroids=c3, out_dir=tmp)
        cb = {a["parcel_id"]: a["combo"] for a in a3 if a["index"] == "NDRE"}
        check(cb["P4"] == "chl_only",
              "P4 pierde clorofila y no agua: chl_only (%s)" % cb["P4"])
        check(cb["P7"] == "chl_and_water",
              "P7 pierde clorofila y agua: chl_and_water (%s)" % cb["P7"])
        check(cb["P2"] == "water_only",
              "P2 solo pierde agua: water_only (%s)" % cb["P2"])
        rest = [q for q in cb if q not in ("P2", "P4", "P7")
                and cb[q] not in ("ok",)]
        check(not rest, "el resto sale ok (fallan: %s)" % rest)
        _, _, _, a4 = ts.process(t3, centroids=c3, out_dir=tmp,
                                 indices=["NDRE"])
        check(all(a["combo"] == "" for a in a4),
              "sin NDMI no hay etiqueta combinada")

        # --- neighbour helper
        nb = ts.neighbours({"a": (0, 0), "b": (100, 0), "c": (0, 100),
                            "d": (5000, 0)}, 1000, 2)
        check("a" in nb and "d" not in nb,
              "vecinas: radio y mínimo respetados")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n%s" % ("TODO OK" if not FAIL else "%d FALLOS" % len(FAIL)))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())

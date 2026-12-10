"""Field sampling points (no QGIS needed).

Uses the synthetic table of test_timeseries (with NDMI): P4 loses only
chlorophyll on its own, P7 loses chlorophyll and water, P2 only water.
Run:  python tests/test_sampling.py
"""
import os
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
from citrisat.core import timeseries as ts, sampling  # noqa: E402
from citrisat.core import i18n  # noqa: E402
from citrisat.tests import test_timeseries as T  # noqa: E402
i18n.set_lang("es")

FAIL = []


def check(c, m):
    print(("OK   " if c else "FAIL ") + m)
    if not c:
        FAIL.append(m)


def main():
    tmp = tempfile.mkdtemp(prefix="citrisat_smp_")
    try:
        tb = os.path.join(tmp, "indices_parcelas.csv")
        cent, _ = T.make_table(tb, ndmi=True)
        _, _, _, alerts = ts.process(tb, centroids=cent, out_dir=tmp)
        # fake lon/lat: 1 m ~ 1e-5 degrees is enough for the test
        pts = {p: (-98.9 + x * 1e-5, 23.3 + y * 1e-5)
               for p, (x, y) in cent.items()}
        rows = sampling.select(alerts, pts, cent, max_cases=10)
        cases = [r for r in rows if r["role"] == "case"]
        ctrls = [r for r in rows if r["role"] == "control"]
        check([r["parcel_id"] for r in cases] == ["P4", "P7", "P2"],
              "orden de visita: P4 (solo clorofila), P7 (clorofila y "
              "agua), P2 (solo agua): %s" % [r["parcel_id"] for r in cases])
        check(cases[0]["code"] == "C01" and cases[0]["priority"] == 1,
              "P4 es C01 con prioridad 1")
        check(len(ctrls) == 3 and all(c["pair"] in ("C01", "C02", "C03")
                                      for c in ctrls),
              "un control por parcela visitada")
        okset = {a["parcel_id"] for a in alerts if a["index"] == "NDRE"
                 and a["status"] == "ok" and a["combo"] == "ok"}
        check(all(c["parcel_id"] in okset for c in ctrls),
              "los controles son parcelas normales")
        check(len({c["parcel_id"] for c in ctrls}) == len(ctrls),
              "ningún control se repite")
        c1 = [c for c in ctrls if c["pair"] == "C01"][0]
        check(c1["pair_dist_m"] == 500,
              "el control de P4 es una vecina a 500 m (%s m)"
              % c1["pair_dist_m"])
        one = sampling.select(alerts, pts, cent, max_cases=1,
                              controls_per_case=2)
        check([r["role"] for r in one] == ["case", "control", "control"],
              "máximo de casos y dos controles por caso")
        far = sampling.select(alerts, pts, cent, max_cases=1,
                              max_control_dist=100)
        check(len(far) == 1 and far[0]["pair"] == "sin control cercano",
              "sin vecina normal cerca, se avisa")
        csv_p, gpx_p = sampling.write_all(rows, tmp)
        root = ET.parse(gpx_p).getroot()
        ns = {"g": "http://www.topografix.com/GPX/1/1"}
        wpts = root.findall("g:wpt", ns)
        check(len(wpts) == len(rows), "GPX válido con %d puntos"
              % len(wpts))
        check(wpts[0].find("g:name", ns).text == "C01 P4",
              "nombre del primer punto: C01 P4")
        check("Pierde clorofila, no agua" in wpts[0].find("g:desc", ns).text,
              "descripción legible en el GPX")
        # without NDMI: status order only
        _, _, _, a2 = ts.process(tb, centroids=cent, out_dir=tmp,
                                 indices=["NDRE"])
        r2 = sampling.select(a2, pts, cent)
        ids = [r["parcel_id"] for r in r2 if r["role"] == "case"]
        check(ids[:2] and set(ids[:2]) == {"P4", "P7"},
              "sin NDMI se ordena por el estado de clorofila: %s" % ids)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n%s" % ("TODO OK" if not FAIL else "%d FALLOS" % len(FAIL)))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())

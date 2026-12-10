"""Tab 3 inside QGIS: synthetic table + plots layer -> task -> alerts layer.

Run with the Python that ships with QGIS:  python tests/test_series_gui.py
"""
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from citrisat.tests import test_timeseries as TS  # noqa: E402

FAIL = []


def check(c, m):
    print(("OK   " if c else "FAIL ") + m)
    if not c:
        FAIL.append(m)


def main():
    from qgis.core import (QgsApplication, QgsVectorLayer, QgsFeature,
                           QgsGeometry, QgsProject, QgsRectangle,
                           QgsSettings)
    from qgis.PyQt.QtCore import QCoreApplication as _QCA
    _QCA.setOrganizationName("CitriSatTest")
    _QCA.setApplicationName("CitriSatTest")
    app = QgsApplication([], True)
    app.initQgis()
    QgsSettings().setValue("CitriSat/lang", "es")
    from citrisat import classFactory

    class Iface:
        def mainWindow(self):
            return None

        def __getattr__(self, n):
            return lambda *a, **k: None

    tmp = tempfile.mkdtemp(prefix="citrisat_tsgui_")
    try:
        table = os.path.join(tmp, "indices", "indices_parcelas.csv")
        os.makedirs(os.path.dirname(table))
        cent, _ = TS.make_table(table, ndmi=True)
        # plots as 200 m squares around the synthetic centroids, in UTM 14N
        # near Llera (Tamaulipas)
        x0, y0 = 520000.0, 2560000.0
        lyr = QgsVectorLayer("Polygon?crs=EPSG:32614&field=cod:string",
                             "parcelas", "memory")
        feats = []
        for pid, (x, y) in cent.items():
            f = QgsFeature(lyr.fields())
            f.setGeometry(QgsGeometry.fromRect(QgsRectangle(x0 + x - 100, y0 + y - 100,
                              x0 + x + 100, y0 + y + 100)))
            f["cod"] = pid
            feats.append(f)
        lyr.dataProvider().addFeatures(feats)
        QgsProject.instance().addMapLayer(lyr)

        plug = classFactory(Iface())
        plug.initGui()
        plug.run()
        win = plug.dialog
        win.indices.cb_layer.setLayer(lyr)
        win.indices.cb_field.setField("cod")
        win.indices.fw_in.setFilePath(tmp)
        s = win.series
        check(os.path.normpath(s.fw_table.filePath())
              == os.path.normpath(table),
              "la pestaña 3 encuentra indices/indices_parcelas.csv")
        lay, fld, fs = s._layer_feats()
        cen = s.centroids(lay, fld, fs)
        d = ((cen["P0"][0] - cen["P1"][0]) ** 2
             + (cen["P0"][1] - cen["P1"][1]) ** 2) ** 0.5
        check(abs(d - 500) < 1, "centroides en metros (P0-P1 = %.1f m)" % d)
        s.run()
        for _ in range(600):
            app.processEvents()
            time.sleep(0.05)
            if s.task is None:
                break
        check(os.path.exists(os.path.join(tmp, "indices",
                                          "alertas_parcelas.csv")),
              "se escribe alertas_parcelas.csv")
        names = [l.name() for l in QgsProject.instance().mapLayers().values()]
        check("series_parcelas" in names and "alertas_parcelas" in names,
              "tablas cargadas en el proyecto")
        al = [l for l in QgsProject.instance().mapLayers().values()
              if l.name() == "CitriSat alertas NDRE"]
        check(len(al) == 1 and al[0].featureCount() == 9,
              "capa de alertas con las 9 parcelas")
        if al:
            st = {f["parcel_id"]: f["status"] for f in al[0].getFeatures()}
            check(st.get("P4") == "decline_local",
                  "P4 sale en rojo (decline_local)")
            es = {f["parcel_id"]: f["estado"] for f in al[0].getFeatures()}
            check(es.get("P4") == "Cae ella sola", "estado en español")
            r = al[0].renderer()
            check(r.type() == "categorizedSymbol"
                  and len(r.categories()) == 6, "simbología por estado")
            cb = {f["parcel_id"]: f["combo"] for f in al[0].getFeatures()}
            check(cb.get("P4") == "chl_only" and cb.get("P7")
                  == "chl_and_water" and cb.get("P2") == "water_only",
                  "etiqueta clorofila y agua en la capa (%s, %s, %s)"
                  % (cb.get("P4"), cb.get("P7"), cb.get("P2")))
            lab = {f["parcel_id"]: f["clorofila_agua"]
                   for f in al[0].getFeatures()}
            check(lab.get("P4") == "Pierde clorofila, no agua",
                  "etiqueta combinada en español")
            sm = al[0].styleManager()
            check(set(sm.styles()) == {"Estado", "Clorofila y agua"}
                  and sm.currentStyle() == "Estado",
                  "dos estilos: Estado (activo) y Clorofila y agua")
            sm.setCurrentStyle("Clorofila y agua")
            r2 = al[0].renderer()
            check(r2.classAttribute() == "combo"
                  and len(r2.categories()) == 6,
                  "el estilo Clorofila y agua pinta por combo")
            # viewer opens when a plot is selected in the alerts layer
            fid = [f.id() for f in al[0].getFeatures()
                   if f["parcel_id"] == "P7"][0]
            al[0].selectByIds([fid])
            app.processEvents()
            v = s.viewer
            check(v is not None and v.isVisible()
                  and v.current_parcel() == "P7",
                  "al seleccionar P7 en la capa se abre su serie")
            if v is not None:
                names = [p[0] for p in v.plot.panels]
                check(names == ["NDRE", "NDMI"],
                      "el visor muestra NDRE y NDMI (%s)" % names)
                png = v.save_png(os.path.join(tmp, "p7.png"))
                check(os.path.exists(png) and os.path.getsize(png) > 5000,
                      "se guarda la imagen de la serie")
                v._step(1)
                check(v.current_parcel() != "P7", "botón siguiente")
        # sampling
        out = s.make_sampling()
        check(out and out[0]["parcel_id"] == "P4" and out[0]["code"] == "C01",
              "muestreo: la primera parcela a visitar es P4")
        gpx = os.path.join(tmp, "indices", "muestreo.gpx")
        check(os.path.exists(gpx) and os.path.exists(
            os.path.join(tmp, "indices", "muestreo.csv")),
            "se escriben muestreo.csv y muestreo.gpx")
        ml = getattr(s, "sampling_layer", None)
        check(ml is not None and ml.featureCount() == len(out)
              and ml.labelsEnabled(), "capa de puntos con etiquetas")
        if ml is not None:
            p0 = [f for f in ml.getFeatures() if f["code"] == "C01"][0]
            poly = [f for f in lyr.getFeatures() if f["cod"] == "P4"][0]
            from qgis.core import (QgsCoordinateTransform,
                                   QgsCoordinateReferenceSystem)
            g = p0.geometry()
            g.transform(QgsCoordinateTransform(
                QgsCoordinateReferenceSystem("EPSG:4326"), lyr.crs(),
                QgsProject.instance()))
            check(poly.geometry().contains(g),
                  "el punto C01 cae dentro de la parcela P4")
        plug.unload()
        from qgis.PyQt.QtCore import QCoreApplication, QEvent
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()
        QgsProject.instance().clear()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        app.exitQgis()
    print("\n%d fallos" % len(FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())

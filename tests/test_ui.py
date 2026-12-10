"""Friendlier tabs: sections, required marks and jumping to what is missing.

Run with the Python that ships with QGIS:  python tests/test_ui.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

FAIL = []


def check(c, m):
    print(("OK   " if c else "FAIL ") + m)
    if not c:
        FAIL.append(m)


def main():
    from qgis.core import QgsApplication, QgsSettings
    from qgis.PyQt.QtCore import QCoreApplication as _QCA, QTimer
    from qgis.PyQt.QtWidgets import QMessageBox, QApplication, QLabel
    _QCA.setOrganizationName("CitriSatTest")
    _QCA.setApplicationName("CitriSatTest")
    app = QgsApplication([], True)
    app.initQgis()
    QgsSettings().setValue("CitriSat/lang", "es")
    QgsSettings().setValue("CitriSat/out_dir", "")
    from citrisat import classFactory

    class Iface:
        def mainWindow(self):
            return None

        def __getattr__(self, n):
            return lambda *a, **k: None

    # message boxes would block the test: answer them at once
    QMessageBox.warning = staticmethod(lambda *a, **k: 0)
    QMessageBox.information = staticmethod(lambda *a, **k: 0)
    p = classFactory(Iface())
    p.initGui()
    p.run()
    w = p.dialog
    d, i, s = w.download, w.indices, w.series
    titles = [d.sections.tabText(k) for k in range(d.sections.count())]
    check(titles == ["1 · Zona y fechas *", "2 · Escenas",
                     "3 · Bandas y salida *"],
          "apartados de la pestaña 1: %s" % titles)
    check(i.sections.count() == 3 and s.sections.count() == 5,
          "3 apartados en la pestaña 2 y 5 en la 3")
    stars = [lab for lab in d.findChildren(QLabel) if "*</b>" in lab.text()]
    check(len(stars) >= 5, "campos obligatorios con asterisco (%d)"
          % len(stars))
    check(not d.w_keys.isVisible(), "claves S3 ocultas con Earth Search")
    d.cb_coll.setCurrentIndex(d.cb_coll.findData("cdse-l2a"))
    w.tabs.setCurrentIndex(1)
    app.processEvents()
    check(d.w_keys.isVisible(), "claves S3 visibles con Copernicus")
    d.cb_coll.setCurrentIndex(0)
    # missing layer -> section 1
    d.sections.setCurrentIndex(2)
    d.search()
    check(d.sections.currentIndex() == 0,
          "sin capa, Buscar lleva al apartado Zona y fechas")
    # tab 2 without layer
    i.sections.setCurrentIndex(2)
    i.run()
    check(i.sections.currentIndex() == 0,
          "sin capa, Calcular índices lleva al apartado Parcelas")
    # tab 3 without table
    s.fw_table.setFilePath("")
    s.ix_tab = None
    s.sections.setCurrentIndex(4)
    s.run()
    check(s.sections.currentIndex() == 0,
          "sin tabla, Calcular series lleva al apartado Datos")
    # language switch keeps the sections translated
    from citrisat.core import i18n
    i18n.set_lang("en")
    w._retranslate()
    check(d.sections.tabText(0) == "1 · Area and dates *",
          "apartados traducidos al inglés")
    i18n.set_lang("es")
    w._retranslate()
    p.unload()
    app.exitQgis()
    print("\n%d fallos" % len(FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())

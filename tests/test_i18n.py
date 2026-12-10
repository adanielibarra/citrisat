"""Home tab, logos and ES/EN switch.

Run with the Python that ships with QGIS:  python tests/test_i18n.py
Optional argument: a folder where screenshots of the home tab are saved.
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(ROOT))
FAIL = []


def check(c, m):
    print(("OK   " if c else "FAIL ") + m)
    if not c:
        FAIL.append(m)


def test_keys():
    from citrisat.core.i18n import STRINGS
    used = set()
    for d, _, files in os.walk(ROOT):
        for f in files:
            if f.endswith(".py") and "tests" not in d:
                src = open(os.path.join(d, f), encoding="utf-8").read()
                used |= set(re.findall(r'(?:tr|_t\([^,]+,)\s*\(?\s*"'
                                       r'([a-z]+\.[a-zA-Z0-9_.]+|error|cancel)"',
                                       src))
                used |= set(re.findall(r'"(coll\.[a-z0-9]+)"', src))
    used = {k for k in used if not k.endswith(".")}  # prefix + variable
    missing = sorted(k for k in used if k not in STRINGS)
    check(not missing, "todas las claves usadas existen (%d usadas) %s"
          % (len(used), missing))
    bad = [k for k, (es, en) in STRINGS.items()
           if es.count("%") != en.count("%")]
    check(not bad, "mismos huecos %%s en ES y EN %s" % bad)
    dash = [k for k, (es, en) in STRINGS.items() if "—" in es + en]
    check(not dash, "sin guion largo %s" % dash)


def test_gui(shots):
    from qgis.core import QgsApplication, QgsProject, QgsSettings
    from qgis.PyQt.QtCore import QCoreApplication as _QCA
    _QCA.setOrganizationName("CitriSatTest")  # keep user settings clean
    _QCA.setApplicationName("CitriSatTest")
    app = QgsApplication([], True)
    app.initQgis()
    QgsSettings().setValue("CitriSat/lang", "es")
    QgsSettings().remove("CitriSat/fruit")
    from citrisat import classFactory
    from citrisat.core import i18n

    class Iface:
        def mainWindow(self):
            return None

        def __getattr__(self, n):
            return lambda *a, **k: None

    p = classFactory(Iface())
    p.initGui()
    p.run()
    w = p.dialog
    check(w.tabs.count() == 5 and w.tabs.currentIndex() == 0,
          "5 pestañas y se abre en Inicio")
    check(w.tabs.tabText(w.tabs.count() - 1) == "Créditos",
          "la última pestaña es Créditos")
    doc = w.credits.html()
    check("DANIEL IBARRA MARINAS" in doc and
          "plugins.qgis.org/plugins/user/adanielibarra/admin" in doc
          and "UAT Y FIC PRESENTAN" in doc and "OTRAS IDEAS" in doc
          and "Ninguna naranja fue hecha jugo" in doc,
          "créditos: presentan, autor, otras ideas y la naranja (por defecto)")
    from citrisat.core import fruit
    from qgis.PyQt.QtWidgets import QToolButton
    btn = w.home.findChild(QToolButton, "citrisat_fruit")
    check(btn is not None and btn.text() == "Limón",
          "Inicio: botón visible para cambiar a limón")
    btn.click()
    doc = w.credits.html()
    check(fruit.current() == "limon" and "Ningún limón fue hecho jugo" in doc
          and btn.text() == "Naranja",
          "un clic cambia a limón (créditos y botón)")
    btn.click()
    check(fruit.current() == "naranja", "otro clic vuelve a naranja")
    check(w.tabs.tabText(3) == "3 · Series y anomalías",
          "pestaña 3 con título en español")
    check(all(lab.pixmap() is not None and not lab.pixmap().isNull()
              for lab in w.home.logo_labels), "logos UAT y FIC cargados")
    check(w.tabs.tabText(1) == "1 · Descarga", "títulos en español")
    w.resize(860, 840)
    if shots:
        w.show()
        app.processEvents()
        w.grab().save(os.path.join(shots, "inicio_es.png"))
    # switch to English
    w.home.cb_lang.setCurrentIndex(w.home.cb_lang.findData("en"))
    app.processEvents()
    check(i18n.lang() == "en" and
          QgsSettings().value("CitriSat/lang") == "en",
          "idioma cambiado y guardado")
    check(w.tabs.tabText(1) == "1 · Download", "títulos de pestaña en inglés")
    check(w.download.btn_search.text() == "Search scenes",
          "botones de descarga en inglés")
    hdr = w.download.table.horizontalHeaderItem(1).text()
    check(hdr == "Date", "cabecera de tabla en inglés (%s)" % hdr)
    check("chlorophyll" in w.indices.idx_checks["NDRE"].text(),
          "casillas de índices en inglés")
    check("downloads the images clipped" in w.home.text.toPlainText(),
          "instrucciones en inglés")
    check(w.download.cb_coll.itemText(0).endswith("(recommended)"),
          "lista de fuentes en inglés")
    if shots:
        w.tabs.setCurrentIndex(0)
        app.processEvents()
        w.grab().save(os.path.join(shots, "home_en.png"))
        w.tabs.setCurrentIndex(1)
        app.processEvents()
        w.grab().save(os.path.join(shots, "download_en.png"))
    # back to Spanish
    w.home.cb_lang.setCurrentIndex(w.home.cb_lang.findData("es"))
    app.processEvents()
    check(w.download.btn_search.text() == "Buscar escenas" and
          "descarga las imágenes recortadas" in w.home.text.toPlainText().lower(),
          "vuelta a español")
    p.unload()
    from qgis.PyQt.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()
    QgsProject.instance().clear()
    app.exitQgis()


if __name__ == "__main__":
    test_keys()
    test_gui(sys.argv[1] if len(sys.argv) > 1 else None)
    print("\n%d fallos" % len(FAIL))
    sys.exit(1 if FAIL else 0)

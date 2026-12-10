"""Home tab: logos, language selector and instructions for every tab."""

import configparser
import os

from qgis.PyQt.QtCore import Qt, QSize, pyqtSignal
from qgis.PyQt.QtGui import QIcon, QPixmap
from qgis.PyQt.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QFrame,
    QTextBrowser, QToolButton)

from ..core import fruit, i18n
from .translatable import Translatable
from ..core.compat import qenum

PLUGIN_DIR = os.path.dirname(os.path.dirname(__file__))
LOGO_HEIGHT = 64


def plugin_version():
    cp = configparser.ConfigParser()
    try:
        cp.read(os.path.join(PLUGIN_DIR, "metadata.txt"), encoding="utf-8")
        return cp.get("general", "version")
    except Exception:
        return "?"


HTML = {
    "es": """
<h3>Qué es CitriSat</h3>
<p>Una herramienta para seguir el vigor y la clorofila de parcelas de cítricos
con imágenes Sentinel-2. Descarga las imágenes recortadas a tus parcelas,
descarta las fechas con nubes sobre ellas y calcula, para cada parcela y
fecha, índices de vigor (NDVI), de clorofila (NDRE, MTCI, CIre) y de agua
en la copa (NDMI). Su
objetivo es detectar a tiempo las parcelas que pierden vigor o clorofila y
decidir dónde ir a mirar en campo.</p>

<h3>Pestaña 1 · Descarga</h3>
<ol>
<li>Carga en QGIS una capa de <b>polígonos</b> con tus parcelas (cualquier
sistema de referencia) y elígela en <i>Capa de parcelas</i>.</li>
<li>Pon las fechas y los dos filtros de nubes: el de la tesela entera
(grueso) y el <b>mínimo despejado dentro de tus parcelas</b> (el que
importa).</li>
<li><i>Buscar escenas</i>. Revisa la tabla: la columna <i>Aviso</i> indica
bandas que faltan o pasadas repetidas en otra tesela (salen
desmarcadas).</li>
<li>Elige la <i>Carpeta de salida</i> y pulsa <i>Descargar
seleccionadas</i>. Por cada escena se baja primero la máscara de nubes
(SCL) del recorte; si no hay suficiente cielo despejado sobre las parcelas,
se descarta sin bajar nada más.</li>
<li>Resultado: dos GeoTIFF por fecha (bandas de 10 m y de 20 m, en su malla
original, sin remuestrear) y <code>manifest.csv</code> con todas las
escenas y el motivo de cada descarte.</li>
</ol>

<h3>Pestaña 2 · Índices por parcela</h3>
<ol>
<li>Usa la misma capa y carpeta que la pestaña 1. Elige el <i>Campo
identificador</i> de las parcelas (valores únicos).</li>
<li>Limpieza: margen interior (10 m por defecto, quita lindes y caminos),
clases SCL válidas (4 vegetación, 5 suelo) y mínimo de píxeles válidos por
parcela.</li>
<li>Índices: NDVI (10 m) para vigor; NDMI (20 m) para el agua en la copa;
NDRE, MTCI y CIre (20 m) como proxies
de clorofila.</li>
<li><i>Calcular</i>. Salida en la subcarpeta <code>indices/</code>:
<code>indices_parcelas.csv</code> (mediana y percentil 25 por parcela,
fecha e índice), rásters de índices y <code>parametros.txt</code>.</li>
</ol>
<p>Si en la pestaña 1 está marcada <i>Al terminar, calcular los índices</i>,
este paso se lanza solo al acabar la descarga.</p>

<h3>Pestaña 3 · Series y anomalías</h3>
<ol>
<li>Usa la tabla <code>indices_parcelas.csv</code> de la pestaña 2 y la
misma capa, campo y selección (para buscar las vecinas y pintar el
mapa).</li>
<li><b>Suavizado</b>: en cada fecha se ajusta un polinomio a las
observaciones de ± 30 días (Savitzky-Golay adaptado a fechas
irregulares). Los picos aislados, típicos de nubes o sombras que se
colaron en la SCL, se marcan como atípicos y no cuentan.</li>
<li><b>Frente a su historial</b>: cada fecha se compara con la misma parcela
en la misma época del año (± 20 días) en otros años. Hacen falta al menos
2 años más.</li>
<li><b>Frente a sus vecinas</b>: diferencia con la mediana de las parcelas a
menos de 3 km en la misma fecha, comparada con la diferencia de siempre
(una parcela puede estar siempre por debajo y no pasarle nada).</li>
<li><b>Aviso</b> cuando el valor está por debajo del umbral (z ≤ −1,5) en 3
fechas seguidas.</li>
</ol>
<p>Estados: <b>cae ella sola</b> (cae frente a su historial y frente a sus
vecinas: la más interesante para ir a campo), <b>cae toda la zona</b>
(probablemente tiempo o época), <b>por debajo de sus vecinas</b>,
<b>normal</b> y <b>sin historial suficiente</b>.</p>
<p><b>Clorofila y agua</b>: si has calculado NDRE y NDMI, cada parcela lleva
además una etiqueta que cruza los dos: <b>pierde clorofila, no agua</b> (la
primera para ir a campo), <b>pierde clorofila y agua</b> (probable falta de
agua), <b>pierde agua, no clorofila</b>, <b>agua dudosa</b> o <b>normal</b>.
En la capa de alertas se ve cambiando al estilo <i>Clorofila y agua</i>
(Propiedades de la capa → Estilo).</p>
<p>Salida: <code>series_parcelas.csv</code>, <code>alertas_parcelas.csv</code>
(estado actual de cada parcela), <code>parametros_series.txt</code> y una
capa de alertas coloreada.</p>
<p>Las últimas fechas de la serie son las menos fiables: el suavizado solo
tiene datos por un lado. Un aviso reciente conviene confirmarlo con la
siguiente imagen.</p>

<h3>Ver la serie de una parcela</h3>
<p>Botón <i>Ver series por parcela</i>, o selecciona una parcela en la capa
de alertas. Sale su gráfica de NDRE y NDMI: puntos de cada fecha, línea
suavizada, picos quitados (cruces rojas) y fechas con alerta (bandas de
color). <i>Guardar imagen</i> la exporta en PNG.</p>

<h3>Puntos de muestreo para campo</h3>
<p>Genera la lista de parcelas a visitar, de más a menos interesante (la
primera: pierde clorofila, no agua, y cae ella sola), y para cada una una
parcela <b>control</b> normal cercana para comparar. Salen
<code>muestreo.csv</code>, <code>muestreo.gpx</code> (para el GPS o el
móvil) y una capa de puntos rojos (visitar) y verdes (control).</p>

<h3>Conexión</h3>
<p>Si la descarga no arranca, pulsa <i>Probar conexión</i> en la pestaña 1:
dice si falla el catálogo o la lectura de las imágenes. El plugin usa el
proxy configurado en QGIS. <b>Copernicus Data Space</b> es la segunda fuente:
necesita tus claves S3 (enlace <i>Crear claves</i>) y es más lenta.</p>

<h3>Próximamente</h3>
<p>Clima por parcela para separar sequía de enfermedad, calibración con
datos de campo e informe en PDF.</p>

<h3>Limitaciones que conviene tener presentes</h3>
<ul>
<li>A 10 y 20 m cada píxel mezcla copa, suelo y lo que haya entre filas. No
se ven árboles sueltos.</li>
<li>Los índices red-edge son <b>relativos</b>: sin medidas de campo no dan
clorofila en unidades absolutas.</li>
<li>Parcelas de menos de 1 ha dan pocos píxeles útiles.</li>
<li>Se está revisando si Sentinel-2C da valores red-edge distintos de 2A y
2B.</li>
</ul>

<h3>Créditos</h3>
<p>Creado por Daniel Ibarra-Marinas.<br>
Facultad de Ingeniería y Ciencias, Universidad Autónoma de Tamaulipas.</p>
<p>Datos: contiene datos modificados de Copernicus Sentinel [año de los datos],
servidos por Earth Search (Element 84) desde el Registry of Open Data de
AWS.</p>
<p><a href="https://www.researchgate.net/profile/Daniel-Ibarra-Marinas">ResearchGate</a> · <a href="https://scholar.google.com/citations?user=5JgVP2MAAAAJ&amp;hl=es">Google Académico</a></p>
""",
    "en": """
<h3>What CitriSat is</h3>
<p>A tool to monitor vigour and chlorophyll of citrus plots with Sentinel-2
imagery. It downloads the images clipped to your plots, discards dates with
clouds over them and computes, for each plot and date, vigour (NDVI) and
chlorophyll (NDRE, MTCI, CIre) and canopy water (NDMI) indices. Its aim is to spot early the plots
that lose vigour or chlorophyll and decide where to look in the field.</p>

<h3>Tab 1 · Download</h3>
<ol>
<li>Load a <b>polygon</b> layer with your plots in QGIS (any coordinate
system) and choose it in <i>Plots layer</i>.</li>
<li>Set the dates and both cloud filters: the whole-tile one (coarse) and
the <b>minimum clear inside your plots</b> (the one that matters).</li>
<li><i>Search scenes</i>. Check the table: the <i>Warning</i> column shows
missing bands or passes repeated in another tile (these come
unchecked).</li>
<li>Choose the <i>Output folder</i> and press <i>Download checked</i>. For
each scene the cloud mask (SCL) of the clip is downloaded first; if there
is not enough clear sky over the plots, the scene is skipped without
downloading anything else.</li>
<li>Result: two GeoTIFFs per date (10 m and 20 m bands, on their original
grid, no resampling) and <code>manifest.csv</code> with every scene and the
reason for each skip.</li>
</ol>

<h3>Tab 2 · Indices per plot</h3>
<ol>
<li>Uses the same layer and folder as tab 1. Choose the plots' <i>ID
field</i> (unique values).</li>
<li>Cleaning: inner buffer (10 m by default, removes field edges and
roads), valid SCL classes (4 vegetation, 5 bare soil) and minimum valid
pixels per plot.</li>
<li>Indices: NDVI (10 m) for vigour; NDMI (20 m) for canopy water;
NDRE, MTCI and CIre (20 m) as
chlorophyll proxies.</li>
<li><i>Compute</i>. Output in the <code>indices/</code> subfolder:
<code>indices_parcelas.csv</code> (median and 25th percentile per plot,
date and index), index rasters and <code>parametros.txt</code>.</li>
</ol>
<p>If <i>When finished, compute indices</i> is checked in tab 1, this step
runs by itself when the download ends.</p>

<h3>Tab 3 · Series and anomalies</h3>
<ol>
<li>Uses <code>indices_parcelas.csv</code> from tab 2 and the same layer,
field and selection (to find neighbours and draw the map).</li>
<li><b>Smoothing</b>: at each date a polynomial is fitted to the
observations within ± 30 days (Savitzky-Golay adapted to irregular dates).
Isolated spikes, typical of clouds or shadows the SCL missed, are marked as
outliers and left out.</li>
<li><b>Against its own history</b>: each date is compared with the same plot
at the same time of year (± 20 days) in other years. At least 2 other years
are needed.</li>
<li><b>Against its neighbours</b>: difference with the median of the plots
within 3 km on the same date, compared with the usual difference (a plot
can always be lower and be fine).</li>
<li><b>Alert</b> when the value is below the threshold (z ≤ −1.5) on 3
consecutive dates.</li>
</ol>
<p>Status: <b>falls on its own</b> (against its history and its neighbours:
the one worth a field visit), <b>whole area falls</b> (probably weather or
season), <b>below its neighbours</b>, <b>normal</b> and <b>not enough
history</b>.</p>
<p><b>Chlorophyll and water</b>: if NDRE and NDMI were computed, each plot
also gets a label that crosses both: <b>loses chlorophyll, not water</b>
(the first one to visit), <b>loses chlorophyll and water</b> (probable lack
of water), <b>loses water, not chlorophyll</b>, <b>water unclear</b> or
<b>normal</b>. In the alerts layer, switch to the <i>Chlorophyll and
water</i> style (Layer properties → Style).</p>
<p>Output: <code>series_parcelas.csv</code>, <code>alertas_parcelas.csv</code>
(current status of each plot), <code>parametros_series.txt</code> and a
coloured alerts layer.</p>
<p>The last dates of the series are the least reliable: the smoothing only
has data on one side. A recent alert should be confirmed with the next
image.</p>

<h3>Viewing a plot's series</h3>
<p><i>View series per plot</i> button, or select a plot in the alerts
layer. Its NDRE and NDMI chart appears: dots for each date, smoothed line,
removed spikes (red crosses) and alert dates (coloured bands). <i>Save
image</i> exports it as PNG.</p>

<h3>Field sampling points</h3>
<p>Makes the list of plots to visit, from most to least interesting (first:
loses chlorophyll, not water, and falls on its own), and for each one a
nearby normal <b>control</b> plot to compare with. Outputs
<code>muestreo.csv</code>, <code>muestreo.gpx</code> (for GPS or phone)
and a layer with red (visit) and green (control) points.</p>

<h3>Connection</h3>
<p>If the download does not start, press <i>Test connection</i> in tab 1:
it tells whether the catalogue or the image reading fails. The plugin uses
the proxy set in QGIS. <b>Copernicus Data Space</b> is the second source:
it needs your S3 keys (<i>Create keys</i> link) and is slower.</p>

<h3>Coming next</h3>
<p>Weather per plot to tell drought from disease, calibration with field
data and a PDF report.</p>

<h3>Limitations to keep in mind</h3>
<ul>
<li>At 10 and 20 m each pixel mixes canopy, soil and whatever grows between
rows. Single trees are not visible.</li>
<li>Red-edge indices are <b>relative</b>: without field measurements they do
not give chlorophyll in absolute units.</li>
<li>Plots smaller than 1 ha give few usable pixels.</li>
<li>Whether Sentinel-2C gives different red-edge values from 2A and 2B is
under review.</li>
</ul>

<h3>Credits</h3>
<p>Created by Daniel Ibarra-Marinas.<br>
Facultad de Ingeniería y Ciencias, Universidad Autónoma de Tamaulipas.</p>
<p>Data: contains modified Copernicus Sentinel data [year of the data], served by
Earth Search (Element 84) from the AWS Registry of Open Data.</p>
<p><a href="https://www.researchgate.net/profile/Daniel-Ibarra-Marinas">ResearchGate</a> · <a href="https://scholar.google.com/citations?user=5JgVP2MAAAAJ&amp;hl=en">Google Scholar</a></p>
""",
}


class HomeTab(QWidget, Translatable):
    languageChanged = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)

        # logos only (transparent PNGs), no background strip
        strip = QFrame()
        strip.setObjectName("logoStrip")
        hl = QHBoxLayout(strip)
        hl.setContentsMargins(16, 10, 16, 10)
        self.logo_labels = []
        for name in ("uat.png", "fic.png"):
            lab = QLabel()
            pm = QPixmap(os.path.join(PLUGIN_DIR, "logos", name))
            if not pm.isNull():
                lab.setPixmap(pm.scaledToHeight(LOGO_HEIGHT,
                                                Qt.TransformationMode.SmoothTransformation))
            else:
                lab.setText(name.split(".")[0].upper())
            self.logo_labels.append(lab)
        # left to right: UAT, FIC ... and the fruit on the right
        hl.addWidget(self.logo_labels[0])
        hl.addSpacing(18)
        hl.addWidget(self.logo_labels[1])
        hl.addStretch()
        self.art = QLabel()
        hl.addWidget(self.art)
        # one click swaps orange <-> lemon (artwork, icon, credits)
        self.btn_fruit = QToolButton(strip)
        self.btn_fruit.setObjectName("citrisat_fruit")
        self.btn_fruit.setIconSize(QSize(40, 40))
        self.btn_fruit.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.btn_fruit.setAutoRaise(True)
        self.btn_fruit.clicked.connect(lambda *_: fruit.toggle())
        hl.addWidget(self.btn_fruit)
        self._show_fruit()
        fruit.on_change(self._show_fruit)
        self.destroyed.connect(lambda *_: fruit.off_change(self._show_fruit))
        lay.addWidget(strip)

        head = QHBoxLayout()
        title = QLabel("<span style='font-size:18pt; font-weight:600'>"
                       "CitriSat</span>")
        self.subtitle = QLabel()
        self._t(self.subtitle.setText, "home.subtitle")
        self.version = QLabel()
        self._t(self.version.setText, "home.version", plugin_version())
        tbox = QVBoxLayout()
        tbox.addWidget(title)
        tbox.addWidget(self.subtitle)
        tbox.addWidget(self.version)
        head.addLayout(tbox)
        head.addStretch()
        self.lbl_lang = QLabel()
        self._t(self.lbl_lang.setText, "home.language")
        self.cb_lang = QComboBox()
        for code, name in i18n.LANGS.items():
            self.cb_lang.addItem(name, code)
        self.cb_lang.setCurrentIndex(self.cb_lang.findData(i18n.lang()))
        self.cb_lang.currentIndexChanged.connect(self._lang_changed)
        head.addWidget(self.lbl_lang)
        head.addWidget(self.cb_lang)
        lay.addLayout(head)

        self.text = QTextBrowser()
        self.text.setOpenExternalLinks(True)
        lay.addWidget(self.text, 1)
        self._retranslate_extra()

    def _show_fruit(self, *_):
        cur = fruit.current()
        pm = QPixmap(fruit.image(cur))
        if not pm.isNull():
            self.art.setPixmap(pm.scaledToHeight(int(LOGO_HEIGHT * 1.3),
                                                 Qt.TransformationMode.SmoothTransformation))
        nxt = fruit.other(cur)
        self.btn_fruit.setIcon(QIcon(fruit.image(nxt)))
        key = "fruit.to_lemon" if nxt == "limon" else "fruit.to_orange"
        self.btn_fruit.setText(i18n.tr(key))
        self.btn_fruit.setToolTip(i18n.tr(key + ".tip"))

    def _lang_changed(self):
        code = self.cb_lang.currentData()
        i18n.set_lang(code)
        try:
            i18n.save_lang(code)
        except Exception as e:  # the choice still applies to this session
            from qgis.core import QgsMessageLog, Qgis
            QgsMessageLog.logMessage("Language not saved: %s" % e,
                                     "CitriSat", qenum(Qgis, "MessageLevel", "Warning"))
        self.languageChanged.emit(code)

    def _retranslate_extra(self):
        self.text.setHtml(HTML[i18n.lang()])
        self._show_fruit()
        idx = self.cb_lang.findData(i18n.lang())
        if idx != self.cb_lang.currentIndex():
            self.cb_lang.blockSignals(True)
            self.cb_lang.setCurrentIndex(idx)
            self.cb_lang.blockSignals(False)

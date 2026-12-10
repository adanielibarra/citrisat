"""Minimal ES/EN translation table for CitriSat (no Qt Linguist needed).

tr(key, *args) returns the text in the current language, formatted with
args. Unknown keys are returned as they are, so a missing entry is visible
but never breaks the plugin.
"""

LANGS = {"es": "Español", "en": "English"}
_lang = "es"


def set_lang(code):
    global _lang
    _lang = code if code in LANGS else "en"


def lang():
    return _lang


def tr(key, *args):
    entry = STRINGS.get(key)
    text = key if entry is None else entry[0 if _lang == "es" else 1]
    return text % args if args else text


def default_lang():
    """Saved choice, else the QGIS interface language, else English."""
    try:
        from qgis.core import QgsSettings
        s = QgsSettings()
        saved = s.value("CitriSat/lang", "")
        if saved in LANGS:
            return saved
        loc = s.value("locale/userLocale", "") or ""
        if not loc:
            from qgis.PyQt.QtCore import QLocale
            loc = QLocale().name()
        return "es" if str(loc).lower().startswith("es") else "en"
    except Exception:
        return "en"


def save_lang(code):
    from qgis.core import QgsSettings
    QgsSettings().setValue("CitriSat/lang", code)


# key: (español, english)
STRINGS = {
    # ---- main window
    "win.title": ("CitriSat", "CitriSat"),
    "tab.home": ("Inicio", "Home"),
    "tab.credits": ("Créditos", "Credits"),
    "tab.download": ("1 · Descarga", "1 · Download"),
    "tab.indices": ("2 · Índices por parcela", "2 · Indices per plot"),
    "home.language": ("Idioma", "Language"),
    "home.subtitle": ("Seguimiento de cítricos con Sentinel-2",
                      "Citrus monitoring with Sentinel-2"),
    "home.version": ("Versión %s (experimental)", "Version %s (experimental)"),

    # ---- download tab
    "dl.aoi": ("Área de interés", "Area of interest"),
    "dl.layer": ("Capa de parcelas", "Plots layer"),
    "dl.selected": ("Solo entidades seleccionadas", "Selected features only"),
    "dl.buffer": ("Margen de recorte", "Clip margin"),
    "dl.buffer.tip": (
        "Margen alrededor de las parcelas al recortar. No afecta al cálculo "
        "de nubes, que usa el polígono exacto.",
        "Margin around the plots when clipping. It does not affect the "
        "cloud check, which uses the exact polygon."),
    "dl.search.group": ("Búsqueda", "Search"),
    "dl.source": ("Fuente", "Source"),
    "dl.dates": ("Fechas", "Dates"),
    "dl.dates.to": ("a", "to"),
    "dl.cloud": ("Nubes máx. en la tesela", "Max. cloud in tile"),
    "dl.cloud.tip": (
        "Filtro grueso: nubosidad de la tesela entera (110 x 110 km). El "
        "filtro que importa es el de abajo, dentro de tus parcelas.",
        "Coarse filter: cloud cover of the whole tile (110 x 110 km). The "
        "filter that matters is the one below, inside your plots."),
    "dl.clear": ("Mínimo despejado en parcelas", "Min. clear inside plots"),
    "dl.clear.tip": (
        "Se descarga primero la banda SCL del recorte y solo se bajan las "
        "demás bandas si al menos este %% de píxeles de las parcelas está "
        "despejado. Clases SCL despejadas: %s.",
        "The SCL band of the clip is downloaded first; the other bands are "
        "only downloaded if at least this %% of plot pixels is clear. "
        "Clear SCL classes: %s."),
    "dl.search": ("Buscar escenas", "Search scenes"),
    "dl.col.date": ("Fecha", "Date"),
    "dl.col.tile": ("Tesela", "Tile"),
    "dl.col.sat": ("Satélite", "Satellite"),
    "dl.col.cloud": ("Nubes tesela %", "Tile cloud %"),
    "dl.col.baseline": ("Baseline", "Baseline"),
    "dl.col.warn": ("Aviso", "Warning"),
    "dl.check.all": ("Marcar todas", "Check all"),
    "dl.check.none": ("Desmarcar todas", "Uncheck all"),
    "dl.count": ("%d escenas · teselas: %s", "%d scenes · tiles: %s"),
    "dl.out.group": ("Bandas y salida", "Bands and output"),
    "dl.resample.tip": ("Las bandas de 20 m se remuestrean con bilineal y la "
                        "SCL con vecino más próximo. Los índices no lo "
                        "necesitan.", "20 m bands are resampled bilinear "
                        "and SCL nearest neighbour. Indices do not need "
                        "it."),
    "dl.resample": (
        "Crear además un apilado con todo a 10 m",
        "Also create a stack with everything at 10 m"),
    "dl.addmap": ("Cargar resultados en el mapa", "Add results to the map"),
    "dl.then": ("Al terminar, calcular los índices por parcela (pestaña 2)",
                "When finished, compute indices per plot (tab 2)"),
    "dl.outdir": ("Carpeta de salida", "Output folder"),
    "dl.run": ("Descargar seleccionadas", "Download checked"),
    "cancel": ("Cancelar", "Cancel"),
    "dl.warn.missing": ("faltan: %s", "missing: %s"),
    "dl.warn.offset": ("offset desconocido", "unknown offset"),
    "dl.warn.dup": ("misma pasada que %s (las parcelas caben enteras allí)",
                    "same pass as %s (the plots fit entirely there)"),
    "dl.msg.search": (
        "Búsqueda: %d escenas (%d desmarcadas por ser la misma pasada en "
        "otra tesela).",
        "Search: %d scenes (%d unchecked as the same pass in another "
        "tile)."),
    "dl.msg.dupfail": ("No se pudieron detectar duplicadas: %s",
                       "Could not detect duplicates: %s"),
    "dl.msg.start": ("Descargando %d escenas en %s",
                     "Downloading %d scenes to %s"),
    "dl.msg.end": ("Terminado: %d descargadas, %d descartadas, %d con error.",
                   "Finished: %d downloaded, %d skipped, %d failed."),
    "dl.msg.manifest": ("Manifiesto: %s", "Manifest: %s"),
    "err.nolayer": ("Elige una capa de polígonos con las parcelas.",
                    "Choose a polygon layer with the plots."),
    "err.nogeom": ("No hay geometrías (¿nada seleccionado?).",
                   "No geometries (nothing selected?)."),
    "err.notpoly": ("La unión de parcelas no es un polígono.",
                    "The union of plots is not a polygon."),
    "err.dates": ("Fechas al revés.", "Dates are reversed."),
    "err.noscenes": ("No hay escenas marcadas.", "No scenes checked."),
    "err.nodir": ("Elige carpeta de salida.", "Choose an output folder."),
    "err.nobands": ("No hay bandas marcadas.", "No bands checked."),
    "error": ("ERROR: %s", "ERROR: %s"),

    # ---- core: download
    "core.clear": ("%s: %.0f %% despejado dentro del AOI (%d píxeles de 20 m)",
                   "%s: %.0f %% clear inside the AOI (%d pixels of 20 m)"),
    "core.outside": ("El área de interés no cae en esta tesela",
                     "The area of interest is not in this tile"),
    "core.noscl": ("La escena no tiene banda SCL",
                   "The scene has no SCL band"),
    "core.cloudy": ("Nubes en el AOI (%.0f %% despejado < %.0f %%)",
                    "Clouds in the AOI (%.0f %% clear < %.0f %%)"),
    "core.skipped": ("%s: descartada (%s)", "%s: skipped (%s)"),
    "core.error": ("%s: ERROR %s", "%s: ERROR %s"),
    "core.manifest": ("No se pudo escribir el manifiesto: %s",
                      "Could not write the manifest: %s"),
    "stac.net": ("Error de red: %s", "Network error: %s"),
    "stac.json": ("Respuesta no JSON del servidor STAC: %s",
                  "Non-JSON response from the STAC server: %s"),
    "stac.fail": ("Fallo en la búsqueda STAC: %s", "STAC search failed: %s"),
    "stac.unexpected": ("Respuesta STAC inesperada: %s",
                        "Unexpected STAC response: %s"),
    "coll.c1": ("Earth Search, Sentinel-2 L2A Collection 1 (recomendada)",
                "Earth Search, Sentinel-2 L2A Collection 1 (recommended)"),
    "coll.cdse": ("Copernicus Data Space, Sentinel-2 L2A (necesita claves S3; "
                  "más lenta)", "Copernicus Data Space, Sentinel-2 L2A (needs "
                  "S3 keys; slower)"),
    "coll.old": ("Earth Search, Sentinel-2 L2A (antigua, rellena huecos de C1)",
                 "Earth Search, Sentinel-2 L2A (old, fills C1 gaps)"),

    # ---- indices tab
    "ix.parcels": ("Parcelas", "Plots"),
    "ix.layer": ("Capa", "Layer"),
    "ix.field": ("Campo identificador", "ID field"),
    "ix.fid": ("Si no eliges campo se usa el id interno de QGIS (fid).",
               "If no field is chosen, the QGIS internal id (fid) is used."),
    "ix.data": ("Datos y limpieza", "Data and cleaning"),
    "ix.folder": ("Carpeta de descarga", "Download folder"),
    "ix.folder.tip": ("Carpeta de descarga de la pestaña 1 (con manifest.csv).",
                      "Download folder from tab 1 (with manifest.csv)."),
    "ix.buffer": ("Margen interior", "Inner buffer"),
    "ix.buffer.tip": ("Se recorta cada parcela hacia dentro para evitar "
                      "caminos y lindes.",
                      "Each plot is shrunk inwards to avoid roads and "
                      "field edges."),
    "ix.scl": ("Clases SCL válidas", "Valid SCL classes"),
    "ix.minpx": ("Mínimo válido por parcela", "Min. valid per plot"),
    "ix.minpx.suffix": (" píxeles de 20 m", " pixels of 20 m"),
    "ix.minpx.tip": ("Por debajo, la parcela queda sin valor en esa fecha "
                     "(con aviso). Para NDVI a 10 m se usa la misma "
                     "superficie.",
                     "Below this, the plot gets no value on that date (with "
                     "a flag). For NDVI at 10 m the same area is used."),
    "ix.indices": ("Índices", "Indices"),
    "ix.rasters": ("Guardar también los rásters de índices por fecha",
                   "Also save index rasters per date"),
    "ix.addtable": ("Cargar la tabla en el proyecto",
                    "Add the table to the project"),
    "ix.run": ("Calcular", "Compute"),
    "ix.desc.NDVI": ("vigor general", "overall vigour"),
    "ix.desc.NDRE": ("proxy de clorofila (red-edge)",
                     "chlorophyll proxy (red-edge)"),
    "ix.desc.MTCI": ("índice de clorofila MTCI adaptado a S2",
                     "MTCI chlorophyll index adapted to S2"),
    "ix.desc.NDMI": ("agua en la copa (SWIR)", "water in the canopy (SWIR)"),
    "ix.desc.CIre": ("índice de clorofila red-edge",
                     "red-edge chlorophyll index"),
    "ix.err.layer": ("Elige la capa de parcelas.", "Choose the plots layer."),
    "ix.err.dup": ("El campo '%s' tiene valores repetidos (%s). Elige un "
                   "identificador único.",
                   "Field '%s' has repeated values (%s). Choose a unique "
                   "identifier."),
    "ix.err.none": ("No hay parcelas (¿nada seleccionado?).",
                    "No plots (nothing selected?)."),
    "ix.err.scl": ("Indica al menos una clase SCL válida.",
                   "Give at least one valid SCL class."),
    "ix.err.folder": ("Esa carpeta no tiene manifest.csv de la pestaña de "
                      "descarga.",
                      "That folder has no manifest.csv from the download "
                      "tab."),
    "ix.err.noidx": ("Marca algún índice.", "Check at least one index."),
    "ix.msg.start": ("%d parcelas, índices: %s", "%d plots, indices: %s"),
    "ix.msg.done": ("Hecho: %d filas (%d sin valor por pocos píxeles), %d "
                    "rásters.",
                    "Done: %d rows (%d without value, too few pixels), %d "
                    "rasters."),
    "ix.msg.cancel": ("Cancelado.", "Cancelled."),

    # ---- core: indices
    "cx.nomanifest": ("No hay manifest.csv en %s. ¿Es una carpeta de "
                      "descarga de CitriSat?",
                      "No manifest.csv in %s. Is it a CitriSat download "
                      "folder?"),
    "cx.noscl": ("%s no tiene banda SCL", "%s has no SCL band"),
    "cx.grid": ("Las mallas de 10 y 20 m no encajan en %s",
                "The 10 and 20 m grids do not match in %s"),
    "cx.band": ("Falta la banda %s", "Band %s is missing"),
    "cx.noscenes": ("No hay escenas descargadas (status ok) en el "
                    "manifiesto.",
                    "No downloaded scenes (status ok) in the manifest."),
    "cx.scene": ("[%d/%d] %s %s", "[%d/%d] %s %s"),
    "cx.skip": ("  saltada: %s", "  skipped: %s"),
    "cx.missing": ("AVISO: %d parcelas sin ningún píxel (fuera de las "
                   "imágenes o desaparecen con el margen interior): %s",
                   "WARNING: %d plots without any pixel (outside the "
                   "images or removed by the inner buffer): %s"),
    "cx.table": ("Tabla: %s (%d filas)", "Table: %s (%d rows)"),
    # ---- module 4+5: series and anomalies
    "tab.series": ("3 · Series y anomalías", "3 · Series and anomalies"),
    "ts.input": ("Entrada", "Input"),
    "ts.table": ("Tabla de índices", "Indices table"),
    "ts.table.tip": ("indices_parcelas.csv de la pestaña 2 (subcarpeta "
                     "indices/).", "indices_parcelas.csv from tab 2 "
                     "(indices/ subfolder)."),
    "ts.layer.note": ("Se usan la capa, el campo identificador y la "
                      "selección de la pestaña 2 (para las vecinas y el "
                      "mapa).", "The layer, ID field and selection of tab 2 "
                      "are used (for neighbours and the map)."),
    "ts.smooth": ("Suavizado", "Smoothing"),
    "ts.hw": ("Ventana (±)", "Window (±)"),
    "ts.hw.tip": ("Savitzky-Golay en fechas irregulares: en cada fecha se "
                  "ajusta un polinomio a las observaciones de ± estos días.",
                  "Savitzky-Golay on irregular dates: at each date a "
                  "polynomial is fitted to the observations within ± these "
                  "days."),
    "ts.order": ("Orden del polinomio", "Polynomial order"),
    "ts.outliers": ("Quitar picos aislados", "Remove isolated spikes"),
    "ts.outliers.tip": ("Nubes o sombras que se colaron en la SCL. Solo se "
                        "quitan los picos de una fecha: una caída que "
                        "sigue en la fecha siguiente se respeta.",
                        "Clouds or shadows the SCL missed. Only one-date "
                        "spikes are removed: a drop that continues on the "
                        "next date is kept."),
    "ts.anom": ("Anomalías", "Anomalies"),
    "ts.clim": ("Época del año (±)", "Time of year (±)"),
    "ts.clim.tip": ("Cada fecha se compara con la misma parcela en esta "
                    "ventana del año, en otros años.", "Each date is "
                    "compared with the same plot within this window of the "
                    "year, in other years."),
    "ts.minyears": ("Mínimo de otros años", "Min. other years"),
    "ts.radius": ("Radio de vecinas", "Neighbour radius"),
    "ts.minnb": ("Mínimo de vecinas", "Min. neighbours"),
    "ts.thr": ("Umbral (z)", "Threshold (z)"),
    "ts.consec": ("Fechas seguidas para avisar", "Consecutive dates to alert"),
    "ts.days": (" días", " days"),
    "ts.indices": ("Índices", "Indices"),
    "ts.mapindex": ("Índice para el mapa", "Index for the map"),
    "ts.addmap": ("Cargar en el proyecto la capa de alertas y las tablas",
                  "Load the alerts layer and the tables into the project"),
    "ts.run": ("Calcular series y anomalías", "Compute series and anomalies"),
    "ts.err.table": ("No encuentro la tabla %s. Calcula antes los índices "
                     "(pestaña 2).", "Table %s not found. Compute the "
                     "indices first (tab 2)."),
    "ts.err.empty": ("La tabla no tiene valores para esos índices.",
                     "The table has no values for those indices."),
    "ts.msg.start": ("Series: %s", "Series: %s"),
    "ts.msg.smoothed": ("%d series suavizadas", "%d series smoothed"),
    "ts.msg.done": ("Hecho: %d filas. Estado actual: %s",
                    "Done: %d rows. Current status: %s"),
    "ts.msg.nonb": ("Sin capa de parcelas: no se comparará con las vecinas.",
                    "No plots layer: no comparison with neighbours."),
    "ts.msg.cancel": ("Cancelado.", "Cancelled."),
    "ts.layername": ("CitriSat alertas %s", "CitriSat alerts %s"),
    "st.decline_local": ("Cae ella sola", "Falls on its own"),
    "st.decline_regional": ("Cae toda la zona", "Whole area falls"),
    "st.decline_no_nb": ("Cae (sin vecinas)", "Falls (no neighbours)"),
    "st.below_neighbours": ("Por debajo de sus vecinas",
                            "Below its neighbours"),
    "st.ok": ("Normal", "Normal"),
    "st.no_baseline": ("Sin historial suficiente", "Not enough history"),
    "ts.msg.nocombo": ("Sin %s y %s a la vez no se cruza clorofila con "
                       "agua.", "Without both %s and %s, chlorophyll and "
                       "water are not combined."),
    "ts.style.status": ("Estado", "Status"),
    "ts.style.combo": ("Clorofila y agua", "Chlorophyll and water"),
    "cb.chl_only": ("Pierde clorofila, no agua", "Loses chlorophyll, not water"),
    "cb.chl_water_unclear": ("Pierde clorofila, agua dudosa",
                             "Loses chlorophyll, water unclear"),
    "cb.chl_and_water": ("Pierde clorofila y agua",
                         "Loses chlorophyll and water"),
    "cb.water_only": ("Pierde agua, no clorofila",
                      "Loses water, not chlorophyll"),
    "cb.ok": ("Normal", "Normal"),
    "cb.no_baseline": ("Sin historial suficiente", "Not enough history"),
    "ws.falls": ("cae", "falls"),
    "ws.normal": ("normal", "normal"),
    "ws.unclear": ("dudosa", "unclear"),
    # ---- series viewer
    "tv.title": ("CitriSat · Serie por parcela", "CitriSat · Series per plot"),
    "tv.parcel": ("Parcela", "Plot"),
    "tv.png": ("Guardar imagen", "Save image"),
    "tv.empty": ("Sin datos para esta parcela.", "No data for this plot."),
    "tv.since": ("desde %s", "since %s"),
    "tv.legend": ("Puntos: mediana de la parcela en cada fecha. Cruces "
                  "rojas: atípicos que no cuentan. Línea azul: serie "
                  "suavizada. Bandas de color: fechas con alerta (rojo cae "
                  "ella sola, naranja cae sin vecinas, amarillo cae toda la "
                  "zona, morado por debajo de sus vecinas). Las líneas "
                  "discontinuas separan los años.",
                  "Dots: plot median on each date. Red crosses: outliers "
                  "left out. Blue line: smoothed series. Coloured bands: "
                  "dates with an alert (red falls on its own, orange falls "
                  "without neighbours, yellow whole area falls, purple "
                  "below its neighbours). Dashed lines separate years."),
    "ts.view": ("Ver series por parcela", "View series per plot"),
    "ts.view.tip": ("También se abre al seleccionar una parcela en la capa "
                    "de alertas.", "Also opens when a plot is selected in "
                    "the alerts layer."),
    "ts.err.noseries": ("Primero calcula las series (no encuentro %s).",
                        "Compute the series first (%s not found)."),
    # ---- field sampling
    "smp.group": ("Puntos de muestreo para campo", "Field sampling points"),
    "smp.maxcases": ("Máximo de parcelas a visitar", "Max. plots to visit"),
    "smp.controls": ("Controles por parcela", "Controls per plot"),
    "smp.controls.tip": ("Parcelas normales cercanas para comparar en campo. "
                         "Sin control no sabrás si lo que ves es raro.",
                         "Nearby normal plots to compare in the field. "
                         "Without a control you will not know whether what "
                         "you see is unusual."),
    "smp.maxdist": ("Distancia máxima al control", "Max. distance to control"),
    "smp.run": ("Generar puntos de muestreo", "Make sampling points"),
    "smp.nocontrol": ("sin control cercano", "no nearby control"),
    "smp.control_of": ("Control de %s (a %s m)", "Control for %s (%s m away)"),
    "smp.err.norows": ("Primero calcula las series y anomalías.",
                       "Compute series and anomalies first."),
    "smp.err.nolayer": ("Hace falta la capa de parcelas de la pestaña 2.",
                        "The plots layer of tab 2 is needed."),
    "smp.msg.none": ("No hay parcelas con alerta: no hay nada que muestrear.",
                     "No plots with an alert: nothing to sample."),
    "smp.msg.done": ("Muestreo: %d parcelas a visitar y %d controles. "
                     "Archivos: %s y %s", "Sampling: %d plots to visit and "
                     "%d controls. Files: %s and %s"),
    "smp.layername": ("CitriSat muestreo", "CitriSat sampling"),
    "smp.case": ("Visitar", "Visit"),
    "smp.control": ("Control", "Control"),
    # ---- network
    "dl.cdse": ("Claves S3", "S3 keys"),
    "dl.cdse.key": ("Clave de acceso", "Access key"),
    "dl.cdse.secret": ("Clave secreta", "Secret key"),
    "dl.cdse.link": ('<a href="%s">Crear claves</a>', '<a href="%s">Create keys</a>'),
    "dl.cdse.tip": ("Claves S3 de tu cuenta de Copernicus Data Space (no son "
                    "tu usuario y contraseña). No se guardan. También se "
                    "leen de las variables CDSE_S3_ACCESS_KEY y "
                    "CDSE_S3_SECRET_KEY.", "S3 keys of your Copernicus Data "
                    "Space account (not your user and password). They are "
                    "not saved. They are also read from the CDSE_S3_ACCESS_KEY "
                    "and CDSE_S3_SECRET_KEY variables."),
    "dl.test": ("Probar conexión", "Test connection"),
    "dl.test.tip": ("Busca una escena y lee un trocito de su SCL, con el "
                    "proxy y las claves que se usarán al descargar.",
                    "Searches one scene and reads a small piece of its SCL, "
                    "with the proxy and keys the download will use."),
    "net.proxy": ("proxy para GDAL: %s", "proxy for GDAL: %s"),
    "net.noproxy": ("sin proxy", "no proxy"),
    "net.cdse": ("Copernicus S3 (claves: %s)", "Copernicus S3 (keys: %s)"),
    "net.nokeys": ("faltan", "missing"),
    "net.nokeys.warn": ("Copernicus Data Space necesita tus claves S3 "
                        "(enlace Crear claves).", "Copernicus Data Space "
                        "needs your S3 keys (Create keys link)."),
    "net.cdse.slow": ("Copernicus guarda las bandas en JPEG2000, no en COG: "
                      "la descarga es más lenta que con Earth Search.",
                      "Copernicus stores bands as JPEG2000, not COG: "
                      "downloads are slower than with Earth Search."),
    "net.start": ("Probando %s (%s)...", "Testing %s (%s)..."),
    "net.stac.ok": ("catálogo: %d escena(s) en %.1f s",
                    "catalogue: %d scene(s) in %.1f s"),
    "net.stac.fail": ("catálogo: %s", "catalogue: %s"),
    "net.noscene": ("el catálogo responde pero no hay escenas con SCL en "
                    "los últimos 60 días para probar la lectura",
                    "the catalogue answers but there are no scenes with SCL "
                    "in the last 60 days to test reading"),
    "net.gdal.ok": ("lectura de píxeles (%s) en %.1f s",
                    "pixel read (%s) in %.1f s"),
    "net.gdal.fail": ("lectura de píxeles: %s", "pixel read: %s"),
    "net.hint.keys": (" (¿claves S3 bien copiadas o caducadas?)",
                      " (S3 keys mistyped or expired?)"),
    "net.hint.proxy": (" (¿proxy? En la red de la universidad revisa "
                       "Configuración > Opciones > Red en QGIS)",
                       " (proxy? On a university network check Settings > "
                       "Options > Network in QGIS)"),
    "net.good": ("Conexión correcta: se puede descargar.",
                 "Connection OK: download should work."),
    "net.bad": ("La conexión falla: mira los mensajes de arriba.",
                "Connection fails: see the messages above."),
    "net.cancel": ("Prueba cancelada.", "Test cancelled."),
    # ---- friendlier tabs
    "ui.required": ("obligatorio", "required"),
    "dl.out.only": ("Salida", "Output"),
    "dl.sec.area": ("Zona y fechas", "Area and dates"),
    "dl.sec.area.hint": ("Elige tus parcelas, de dónde bajar las imágenes y "
                         "entre qué fechas. Luego pulsa Buscar escenas.",
                         "Choose your plots, where to get the images from "
                         "and between which dates. Then press Search "
                         "scenes."),
    "dl.sec.scenes": ("Escenas", "Scenes"),
    "dl.sec.scenes.hint": ("Se bajan las escenas marcadas. Las pasadas "
                           "repetidas en otra tesela salen desmarcadas.",
                           "The checked scenes are downloaded. Passes "
                           "repeated in another tile come unchecked."),
    "dl.sec.out": ("Bandas y salida", "Bands and output"),
    "dl.sec.out.hint": ("Por defecto se bajan todas las bandas: las usan "
                        "los índices de la pestaña 2.", "All bands are "
                        "downloaded by default: tab 2 indices use them."),
    "dl.bands": ("Bandas (al menos una)", "Bands (at least one)"),
    "ix.sec.parcels": ("Parcelas", "Plots"),
    "ix.sec.parcels.hint": ("La capa y la selección vienen de la pestaña 1. "
                            "Elige el campo con el código de cada parcela.",
                            "Layer and selection come from tab 1. Choose "
                            "the field with each plot's code."),
    "ix.sec.data": ("Datos y limpieza", "Data and cleaning"),
    "ix.sec.data.hint": ("La carpeta es la de descarga de la pestaña 1. Los "
                         "valores por defecto sirven para casi todo.",
                         "The folder is the tab 1 download folder. The "
                         "defaults work for almost everything."),
    "ix.sec.indices": ("Índices", "Indices"),
    "ix.sec.indices.hint": ("NDRE y NDMI son los que usa la pestaña 3 para "
                            "cruzar clorofila y agua.", "NDRE and NDMI are "
                            "the ones tab 3 uses to cross chlorophyll and "
                            "water."),
    "ix.field.rec": ("Campo identificador (recomendado)",
                     "ID field (recommended)"),
    "ix.indices.req": ("Índices (al menos uno)", "Indices (at least one)"),
    "ts.sec.data": ("Datos", "Data"),
    "ts.sec.data.hint": ("Se rellena solo con la tabla de la pestaña 2.",
                         "Filled in automatically with the tab 2 table."),
    "ts.sec.smooth": ("Suavizado", "Smoothing"),
    "ts.sec.smooth.hint": ("Cómo se limpia la serie de cada parcela antes de "
                           "buscar anomalías.", "How each plot's series is "
                           "cleaned before looking for anomalies."),
    "ts.sec.anom": ("Avisos", "Alerts"),
    "ts.sec.anom.hint": ("Cuándo una caída cuenta como aviso. Si salen "
                         "demasiadas parcelas en rojo, sube las fechas "
                         "seguidas o baja el umbral.", "When a drop counts "
                         "as an alert. If too many plots come out red, raise "
                         "the consecutive dates or lower the threshold."),
    "ts.sec.map": ("Índices", "Indices"),
    "ts.sec.map.hint": ("Qué índices analizar y cuál pintar en la capa de "
                        "alertas.", "Which indices to analyse and which one "
                        "to draw in the alerts layer."),
    "ts.sec.sampling": ("Muestreo", "Sampling"),
    "ts.sec.sampling.hint": ("Después de calcular las series. Usa la capa de "
                             "parcelas de la pestaña 2.", "After computing "
                             "the series. Uses the plots layer of tab 2."),
    "ts.table.req": ("Tabla de índices", "Indices table"),
    # ---- processing toolbox
    "pr.download.name": ("1 · Descargar Sentinel-2 por parcelas",
                         "1 · Download Sentinel-2 for plots"),
    "pr.download.help": ("Busca escenas Sentinel-2 L2A entre dos fechas, "
                         "descarta las nubladas sobre las parcelas y las "
                         "pasadas repetidas en otra tesela, y baja solo el "
                         "recorte de las parcelas. Escribe manifest.csv. Es "
                         "lo mismo que la pestaña 1, sin elegir escenas a "
                         "mano.", "Searches Sentinel-2 L2A scenes between "
                         "two dates, drops those cloudy over the plots and "
                         "passes repeated in another tile, and downloads "
                         "only the plots window. Writes manifest.csv. Same "
                         "as tab 1, without picking scenes by hand."),
    "pr.indices.name": ("2 · Índices por parcela", "2 · Indices per plot"),
    "pr.indices.help": ("Calcula NDVI, NDRE, MTCI, CIre y NDMI por parcela y "
                        "fecha sobre una carpeta de descarga de CitriSat. "
                        "Escribe indices/indices_parcelas.csv.",
                        "Computes NDVI, NDRE, MTCI, CIre and NDMI per plot "
                        "and date over a CitriSat download folder. Writes "
                        "indices/indices_parcelas.csv."),
    "pr.series.name": ("3 · Series y anomalías", "3 · Series and anomalies"),
    "pr.series.help": ("Suaviza la serie de cada parcela, la compara con su "
                       "historial y con sus vecinas, y da un estado de "
                       "alerta por parcela. Con la capa de parcelas crea "
                       "además una capa de alertas.", "Smooths each plot's "
                       "series, compares it with its history and its "
                       "neighbours, and gives an alert status per plot. "
                       "With the plots layer it also makes an alerts "
                       "layer."),
    "pr.sampling.name": ("4 · Puntos de muestreo para campo",
                         "4 · Field sampling points"),
    "pr.sampling.help": ("Lista de parcelas a visitar por prioridad, con una "
                         "parcela normal cercana como control para cada una. "
                         "Crea una capa de puntos, un GPX y un CSV.",
                         "List of plots to visit by priority, with a nearby "
                         "normal plot as control for each. Makes a point "
                         "layer, a GPX and a CSV."),
    "pr.date_from": ("Desde", "From"),
    "pr.date_to": ("Hasta", "To"),
    "pr.cdse_key": ("Copernicus: clave de acceso S3 (solo para esa fuente)",
                    "Copernicus: S3 access key (only for that source)"),
    "pr.cdse_secret": ("Copernicus: clave secreta S3",
                       "Copernicus: S3 secret key"),
    "pr.found": ("%d escenas para descargar (%d pasadas repetidas "
                 "descartadas)", "%d scenes to download (%d repeated passes "
                 "dropped)"),
    "pr.parcels_opt": ("Capa de parcelas (para vecinas y capa de alertas)",
                       "Plots layer (for neighbours and alerts layer)"),
    "pr.alerts_layer": ("Capa de alertas", "Alerts layer"),
    "pr.alerts_csv": ("Tabla de alertas (alertas_parcelas.csv)",
                      "Alerts table (alertas_parcelas.csv)"),
    "pr.smp.done": ("%d parcelas a visitar y %d controles",
                    "%d plots to visit and %d controls"),
    # ---- credits
    "cr.present": ("UAT Y FIC PRESENTAN", "UAT AND FIC PRESENT"),
    "cr.tagline": ("SEGUIMIENTO DE CÍTRICOS DESDE EL ESPACIO",
                   "CITRUS MONITORING FROM SPACE"),
    "cr.by": ("BY", "BY"),
    "cr.other": ("OTRAS IDEAS", "OTHER IDEAS"),
    "cr.all": ("plugins.qgis.org/plugins/user/adanielibarra",
               "plugins.qgis.org/plugins/user/adanielibarra"),
    "cr.footer": ("Ningún limón fue hecho jugo durante la creación del "
                  "plugin.", "No lemons were juiced in the making of this "
                  "plugin."),
    "cr.footer.naranja": ("Ninguna naranja fue hecha jugo durante la "
                          "creación del plugin.", "No oranges were juiced "
                          "in the making of this plugin."),
    "fruit.to_lemon": ("Limón", "Lemon"),
    "fruit.to_orange": ("Naranja", "Orange"),
    "fruit.to_lemon.tip": ("Cambiar la imagen y el icono a limón (el "
                           "análisis no cambia)", "Switch the artwork and "
                           "icon to lemon (the analysis does not change)"),
    "fruit.to_orange.tip": ("Cambiar la imagen y el icono a naranja (el "
                            "análisis no cambia)", "Switch the artwork and "
                            "icon to orange (the analysis does not change)"),
}

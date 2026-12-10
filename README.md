# CitriSat

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25052115.svg)](https://doi.org/10.5281/zenodo.25052115)

Versión 0.7.9 (experimental). Una sola ventana con cuatro pestañas: Inicio, 1 · Descarga, 2 · Índices por parcela y 3 · Series y anomalías. Interfaz en español e inglés. QGIS 3.28 o superior. Sin dependencias extra (solo GDAL, que ya trae QGIS).

## Instalar

QGIS → Complementos → Administrar e instalar → Instalar a partir de ZIP → `citrisat_v0.7.9.zip`.
Aparece en el menú **Ráster → CitriSat** y en la barra de herramientas ráster (un solo botón).

## Dónde aparece en QGIS

- **Barra de herramientas propia "CitriSat"** con el icono de la naranja (o del limón, si lo eliges en Inicio). Si no la ves: clic derecho en cualquier barra de herramientas y marca *CitriSat*.
- **Menú Complementos → CitriSat** (y también en **Ráster → CitriSat**).
- **Caja de herramientas de Procesos → CitriSat**, con los cuatro pasos como algoritmos. Aparecen al buscar "citrisat", "cítricos", "sentinel", "ndre", "hlb" o "muestreo":
  1. Descargar Sentinel-2 por parcelas (como la pestaña 1, pero baja todas las escenas que pasan los filtros, sin elegirlas a mano)
  2. Índices por parcela
  3. Series y anomalías (con capa de alertas si le das la capa de parcelas)
  4. Puntos de muestreo para campo (capa de puntos, GPX y CSV)

  Al ser algoritmos se pueden encadenar en el modelador gráfico y ejecutar por lotes.

Comprobado en QGIS 3.34 de escritorio (Linux): con el plugin instalado desde el ZIP salen la barra con el icono, la entrada en el menú Complementos y los cuatro algoritmos en Procesos (`qgis_process list`).

## Créditos

La última pestaña es siempre **Créditos**, al estilo de los títulos de una película: logos y "UAT y FIC presentan", el póster de la naranja (o del limón), **CITRISAT**, "Seguimiento de cítricos desde el espacio", "by Daniel Ibarra Marinas", "Otras ideas" con el enlace a sus plugins en plugins.qgis.org, y la frase final, que sigue a la fruta elegida ("Ninguna naranja fue hecha jugo durante la creación del plugin." o "Ningún limón fue hecho jugo durante la creación del plugin.").

En la pestaña **Inicio**, junto a la imagen, un botón cambia entre naranja (por defecto) y limón con un clic: imagen, póster de Créditos, icono de la barra y de la ventana. El análisis es el mismo para los dos.

## Cómo está organizada la ventana

Cada pestaña está dividida en apartados numerados (pestañas pequeñas arriba):

| Pestaña | Apartados |
|---|---|
| 1 · Descarga | 1 Zona y fechas *, 2 Escenas, 3 Bandas y salida * |
| 2 · Índices por parcela | 1 Parcelas *, 2 Datos y limpieza *, 3 Índices * |
| 3 · Series y anomalías | 1 Datos *, 2 Suavizado, 3 Avisos, 4 Índices *, 5 Muestreo |

- El asterisco rojo marca los datos obligatorios, en el nombre del apartado y en cada campo. Los apartados sin asterisco se pueden dejar como vienen.
- Cada apartado tiene una línea gris arriba que dice para qué sirve.
- Los botones de ejecutar y el registro quedan siempre abajo, en cualquier apartado.
- Si falta algo al pulsar un botón, el plugin abre el apartado correspondiente y marca en rojo el campo durante un par de segundos.
- Al buscar escenas, salta solo al apartado *Escenas*.

## Pestaña Inicio e idioma

- Logos de la UAT y de la FIC (carpeta `logos/`, PNG con fondo transparente), sin franja de fondo: solo logo y letras. Con un tema oscuro de QGIS, las letras grises de los logos se leen peor.
- Selector de idioma (español / inglés). Cambia toda la interfaz, los avisos y el registro al momento, y se recuerda. La primera vez usa el idioma de QGIS.
- Instrucciones de cada pestaña, limitaciones y créditos, con la atribución de datos Copernicus.
- En `indices_parcelas.csv` la columna `flag` usa códigos fijos en inglés (`few_valid_pixels (n<m)`, `no_pixels`) sea cual sea el idioma, para que los scripts que lean la tabla no dependan de la interfaz.

## Flujo en la ventana única

- La capa de parcelas, la selección y la carpeta se comparten entre las dos pestañas.
- Casilla **"Al terminar, calcular los índices"** (marcada por defecto): cuando acaba la descarga, salta a la pestaña 2 y calcula los índices con lo que tenga puesto ahí (campo identificador, margen, clases SCL, índices). Revisa esa pestaña antes de descargar.
- **Pasadas duplicadas:** si una misma pasada del satélite sale en dos teselas y las parcelas caben enteras en una de ellas (según la huella de datos válidos del catálogo), la otra aparece desmarcada con el aviso "misma pasada que...". Si ninguna tesela cubre todas las parcelas, o el catálogo no trae huella, se dejan las dos marcadas.

# Módulo 1: descarga

## Qué hace

1. Toma una capa de polígonos (parcelas), todas o solo las seleccionadas, en cualquier SRC.
2. Busca escenas Sentinel-2 L2A en Earth Search (STAC, AWS) por fechas y nubosidad de tesela.
3. Por cada escena marcada, **baja primero solo la SCL del recorte** y calcula el % de píxeles despejados *dentro del polígono* (no del rectángulo). Clases que cuentan como despejadas: 4 vegetación, 5 suelo, 6 agua, 7 sin clasificar.
4. Si pasa el umbral, baja el resto de bandas **solo en la ventana de las parcelas** (lectura parcial de COG), sin remuestrear: se copian píxeles en el SRC nativo (UTM) de la tesela.
5. Escribe por escena:
   - `S2_<fecha>_<tesela>_<sat>_10m.tif`: B02, B03, B04, B08
   - `S2_<fecha>_<tesela>_<sat>_20m.tif`: B05, B06, B07, B8A, B11, B12, SCL
   - opcional `..._all10m.tif`: todo a 10 m (20 m bilineal, SCL vecino más próximo). Desactivado por defecto.
6. `manifest.csv` en la carpeta de salida: id de escena, colección, baseline, nubes de tesela, % despejado en parcelas, histograma SCL, scale/offset por banda, motivo de descarte. Pensado para poder citar exactamente qué datos se usaron.

Los GeoTIFF guardan DN (UInt16, nodata 0) con **scale y offset escritos en cada banda**: reflectancia = DN × scale + offset. Se leen del catálogo (`raster:bands`); si el catálogo no lo declara, se aplica la convención ESA (offset −0.1 desde baseline 04.00) y, si tampoco hay baseline, el offset queda en blanco y la tabla lo avisa en vez de inventarlo.

## Decisiones por defecto (cámbialas si no te convencen)

| Parámetro | Valor | Dónde |
|---|---|---|
| Colección | `sentinel-2-c1-l2a` (la antigua `sentinel-2-l2a` como alternativa para huecos) | diálogo |
| Nubes máx. de tesela | 60 % | diálogo |
| Mínimo despejado en parcelas | 70 % | diálogo |
| Margen de recorte | 20 m | diálogo |
| Clases SCL despejadas | 4, 5, 6, 7 | `core/bands.py` |
| Malla de ajuste | 20 m desde el origen de la tesela | `core/downloader.py` |

## Probado y no probado

**Probado** (QGIS 3.34 / GDAL 3.8, Linux, sin red, con teselas sintéticas; `tests/test_citrisat.py`, 37 comprobaciones):
búsqueda y paginación STAC simuladas, lectura de scale/offset, recorte píxel a píxel sin desplazamiento, alineación 10/20 m, % despejado con polígono, descarte sin escribir nada, apilado 10 m opcional, manifiesto, carga del plugin y del diálogo, capa en color verdadero.

**No probado**: conexión real con Earth Search (desde mi entorno el servidor estaba bloqueado), Windows, rendimiento con muchas escenas.

## Conexión, proxy y Copernicus Data Space

- **Proxy.** La búsqueda va por la red de QGIS y ya usaba su proxy. La descarga de píxeles va por GDAL, que no lo hereda. Ahora el plugin lee el proxy que usa QGIS (Configuración → Opciones → Red, o el del sistema si QGIS está puesto así) y se lo pasa a GDAL (`GDAL_HTTP_PROXY`, `GDAL_HTTP_PROXYUSERPWD`). Si ya tienes `GDAL_HTTP_PROXY` definido en el sistema, se respeta. El registro dice qué proxy se usa, sin la contraseña.
- **Tiempos máximos.** 20 s para conectar y 90 s por petición, con 4 reintentos. Antes una conexión muerta podía dejar la descarga colgada sin decir nada.
- **Probar conexión** (botón junto a *Buscar escenas*). Busca una escena de los últimos 60 días en tu zona (o en Ciudad Victoria si no hay capa) y lee un trozo de 64 × 64 píxeles de su SCL, con el mismo proxy y las mismas claves que usará la descarga. Dice qué paso falla: el catálogo, o la lectura de píxeles, con una pista (proxy o claves).
- **Copernicus Data Space (CDSE)** como segunda fuente. Catálogo STAC en `https://stac.dataspace.copernicus.eu/v1`, colección `sentinel-2-l2a`. Los píxeles se leen por S3 (`eodata.dataspace.copernicus.eu`) con **tus claves S3**, que se crean en https://eodata-s3keysmanager.dataspace.copernicus.eu/panel/s3-credentials (no son tu usuario y contraseña; la clave secreta solo se ve una vez). Se escriben en la pestaña 1, no se guardan, y también se leen de las variables `CDSE_S3_ACCESS_KEY` y `CDSE_S3_SECRET_KEY`.
- CDSE guarda las bandas en **JPEG2000, no en COG**: leer un recorte obliga a bajar más datos y es más lento que Earth Search. Úsalo para rellenar huecos, no como fuente principal.
- La configuración de CDSE sale de su documentación (S3 y STAC) y de ejemplos publicados. Está probada con un servidor S3 simulado (la petición sale firmada con tu clave), **pero no contra CDSE de verdad**: desde mi entorno el servidor estaba bloqueado. Lo primero en la prueba real: *Probar conexión* con CDSE.

## Pendiente de verificar en la primera prueba real

- Nombres de los assets en `sentinel-2-c1-l2a` (`red`, `nir`, `rededge1`, `scl`...). Hay plan B por `eo:bands`, pero conviene mirarlo.
- Que `raster:bands` traiga scale/offset en C1. Si no, se aplica el fallback.
- Huecos de C1 (el README de Earth Search mencionaba huecos en 2016–2019 y 2022, a fecha de abril de 2024).
- Si las parcelas necesitan dos teselas, salen dos ficheros por fecha. El módulo de índices no hace mosaico: para cada parcela usa la escena con más píxeles válidos.

# Módulos 2+3: limpieza e índices por parcela

Pestaña **2 · Índices por parcela**. Lee la carpeta de descarga (usa `manifest.csv`, solo escenas con estado `ok`).

## Qué hace, por cada escena

1. Pasa las bandas a reflectancia (DN × scale + offset). DN 0 = sin dato.
2. Máscara por píxel: solo cuentan los píxeles con SCL en las clases válidas (por defecto 4 vegetación y 5 suelo). A 10 m, la SCL de 20 m se aplica a los 4 píxeles que cubre (las mallas encajan exactas desde el módulo 1).
3. Calcula los índices:

| Índice | Fórmula | Resolución |
|---|---|---|
| NDVI | (B08 − B04) / (B08 + B04) | 10 m |
| NDRE | (B8A − B05) / (B8A + B05) | 20 m |
| MTCI | (B06 − B05) / (B05 − B04) | 20 m (B04 llevada a 20 m con media 2x2; vacío si B05 − B04 ≤ 0) |
| CIre | B07 / B05 − 1 | 20 m |
| NDMI | (B8A − B11) / (B8A + B11) | 20 m |

4. Recorta cada parcela hacia dentro (10 m por defecto) en el UTM de la tesela y asigna píxeles por su centro.
5. Por parcela: mediana, percentil 25, píxeles válidos, píxeles totales y fracción válida. Si hay menos de 10 píxeles de 20 m válidos (4000 m²; para NDVI la misma superficie, 40 píxeles de 10 m), la fila queda sin valor y con aviso.
6. Si una parcela cae en dos teselas la misma fecha, se queda la escena con más píxeles válidos (sin mosaico). La tabla dice cuál.

## Salida (subcarpeta `indices/`)

- `indices_parcelas.csv`: formato largo, una fila por parcela, fecha e índice. Se carga en el proyecto como tabla.
- `IDX_<fecha>_<tesela>_<sat>_10m.tif` (NDVI) y `..._20m.tif` (NDRE, MTCI, CIre, NDMI), Float32, nodata −9999. Opcional.
- `parametros.txt`: los parámetros usados, para los métodos.

## Lo que hay que tener claro al interpretar

- Los índices red-edge son **proxies relativos** de clorofila. Sin medidas de campo (SPAD o laboratorio) no son µg/cm².
- A 20 m cada píxel mezcla copa, suelo y lo que haya entre filas. Una parcela con marco más abierto o con hierba entre calles dará valores distintos sin estar más sana ni más enferma. Por eso el módulo 5 compara cada parcela **consigo misma** en el tiempo.
- El NDMI mide agua en la copa, no clorofila. Leído junto a los de clorofila ayuda a separar casos: si cae la clorofila y también el NDMI, apunta a falta de agua (riego, sequía, raíces); si cae la clorofila y el NDMI se mantiene, el problema es otro (nutrición, enfermedad). Esto último es una hipótesis de trabajo, sin validar para HLB con Sentinel-2 [VERIFICAR en bibliografía]. Referencia habitual del índice: Gao (1996), NDWI con 860 y 1240 nm; la versión con SWIR de 1,6 µm se suele llamar NDMI [VERIFICAR antes de citarla].
- Las fórmulas del MTCI y del CIre están adaptadas a las bandas de S2. Las referencias originales (Dash y Curran 2004, MTCI para MERIS; Gitelson et al. 2003, CI red-edge) están citadas de memoria [VERIFICAR antes de citarlas].

## Probado

`tests/test_indices.py`: escena sintética con reflectancias conocidas y un 60 % de nube sobre la parcela, con valores distintos bajo la nube. Los cinco índices salen exactos (NDVI 0,8; NDRE 0,6296; MTCI 4; CIre 3; NDMI 0,375), la nube no entra en ningún valor, el recuento de píxeles tras el margen es el esperado, elige bien la tesela, avisa de las parcelas pequeñas y de las que desaparecen con el margen. También se ha comprobado el diálogo con el gestor de tareas real de QGIS 3.34.

`tests/test_main.py`: detección de pasadas duplicadas (tres casos) y cadena completa en la ventana única con el gestor de tareas real: buscar, desmarcar la duplicada, descargar una sola tesela, calcular índices solos al terminar, con el código de parcela correcto.

# Módulos 4+5: series y anomalías

Pestaña **3 · Series y anomalías**. Lee `indices/indices_parcelas.csv` y usa la capa, el campo identificador y la selección de la pestaña 2. Código en `core/timeseries.py` (sin QGIS, se puede usar desde un script).

## Qué hace, por parcela e índice

1. **Suavizado.** Savitzky-Golay generalizado a fechas irregulares: en cada fecha se ajusta por mínimos cuadrados un polinomio de orden 2 a las observaciones de ± 30 días y se evalúa en esa fecha. En los extremos de la serie, donde la ventana solo tiene datos a un lado, el ajuste baja a una recta para no disparar la parábola.
2. **Atípicos** (activado por defecto). Se marca una fecha si su residuo pasa de 3 × 1,4826 × MAD **y** es un pico aislado: si la fecha anterior o la siguiente se desvía en el mismo sentido, se considera un cambio real (inicio de una caída) y no se toca. Las fechas marcadas no entran en el suavizado ni en la comparación con vecinas.
3. **Anomalía frente a su historial** (`z_clim`). Línea base: los valores suavizados de la misma parcela a ± 20 días del mismo día del año, solo de **otros** años. Mínimo 2 años y 4 observaciones. z = (valor − mediana) / σ, con σ = máx(1,4826 × MAD de la línea base, ruido de la serie).
4. **Anomalía frente a sus vecinas** (`z_nb`). Vecinas: centroides a menos de 3 km (mínimo 3). Se calcula la diferencia entre la parcela y la mediana de sus vecinas **en la misma fecha y con los valores observados**, y luego se suaviza esa diferencia. Así lo que comparte toda la zona (una sequía, la época) se anula antes de suavizar. La diferencia se compara con la de siempre de esa parcela, porque una parcela puede estar siempre por debajo (marco, edad, hierba entre calles) y estar bien.
5. **Avisos.** Hay alerta cuando z ≤ −1,5 en 3 fechas seguidas.

| Código (`alert`, `status`) | Significado |
|---|---|
| `decline_local` | Cae frente a su historial y frente a sus vecinas. La que merece visita de campo |
| `decline_regional` | Cae frente a su historial pero sus vecinas también: tiempo, época, algo de zona |
| `decline_no_nb` | Cae frente a su historial y no hay vecinas para comparar |
| `below_neighbours` | Solo cae frente a sus vecinas |
| `ok` | Nada de lo anterior |
| `no_baseline` | Ni historial ni vecinas suficientes |

Los códigos van siempre en inglés, como `flag`, para que los scripts no dependan del idioma.

## Clorofila y agua a la vez

Si se han calculado el NDRE y el NDMI, la última fecha de cada parcela se lee con los dos juntos. Para el NDMI se usa la misma comparación que disparó la alerta de clorofila: frente a las vecinas si es `decline_local` o `below_neighbours`, frente a su historial en los demás casos.

Estado del agua (`water_state`): `falls` si el NDMI tiene alerta (z ≤ −1,5 en 3 fechas seguidas), `normal` si su z está por encima de −1 en las 3 últimas fechas, `unclear` en medio o si falta el dato.

| `combo` | Clorofila (NDRE) | Agua (NDMI) | Lectura |
|---|---|---|---|
| `chl_only` | Cae | Normal | Pierde clorofila sin perder agua. La primera para ir a campo |
| `chl_water_unclear` | Cae | Dudosa | No se puede separar |
| `chl_and_water` | Cae | Cae | Probable falta de agua (riego, sequía, raíces) |
| `water_only` | No cae | Cae | Estrés hídrico que aún no afecta a la clorofila |
| `ok` | No cae | No cae | |
| `no_baseline` | Sin historial | | |

Que `chl_only` apunte a nutrición o enfermedad es una hipótesis de trabajo, sin validar para HLB con Sentinel-2 [VERIFICAR en bibliografía].

Las columnas `water_state` y `combo` van en `alertas_parcelas.csv` (en las filas del NDRE y del NDMI). La capa de alertas trae dos estilos: *Estado* (el de siempre, activo) y *Clorofila y agua*. Se cambia en Propiedades de la capa → Estilo.

## Salida (misma carpeta que la tabla de índices)

- `series_parcelas.csv`: una fila por parcela, índice y fecha, con valor, suavizado, atípico, `z_clim`, `z_nb`, rachas y código.
- `alertas_parcelas.csv`: estado en la última fecha de cada parcela e índice, desde cuándo, y las z de esa fecha. Ordenada de más a menos preocupante.
- `parametros_series.txt`: parámetros usados, para los métodos.
- En QGIS: las dos tablas y una capa de alertas coloreada para el índice que elijas (NDRE por defecto).

## Lo que hay que tener claro

- Esto mide pérdida de vigor o de clorofila, **no detecta HLB**. Una alerta dice "ve a mirar esta parcela", no "esta parcela tiene HLB". Sequía, helada, poda, abonado o un riego cortado dan la misma señal.
- `decline_regional` no descarta la enfermedad: si todo un sector está enfermo, también cae toda la zona.
- **Las últimas fechas son las menos fiables**, porque el suavizado solo tiene datos por un lado. Un aviso reciente conviene confirmarlo con la siguiente imagen.
- Con menos de 3 años de datos (la fecha actual más 2 años de referencia) no hay `z_clim`.

## Probado

`tests/test_timeseries.py` (sin QGIS): nueve parcelas sintéticas en una malla de 500 m, 2021 a 2024, con un 40 % de pasadas perdidas por nubes; una sequía que afecta a todas en verano de 2022; una caída propia de una parcela desde junio de 2024 (−0,10 de NDRE en 120 días); y una nube colada en otra parcela. Con NDMI añadido: la parcela que pierde solo clorofila sale `chl_only`, una que pierde clorofila y agua `chl_and_water` y otra que pierde solo agua `water_only` (30 de 30 repeticiones). Comprueba también que la parcela enferma acaba en `decline_local`, que la sequía sale como `decline_regional`, que la nube se marca como atípica sin disparar alerta, que sin capa sale `decline_no_nb` y que con un solo año no hay línea base.

Sensibilidad con 30 repeticiones de esos datos sintéticos (ruido gaussiano de 0,006, que es optimista frente a datos reales):

| Umbral z | Fechas seguidas | Falsas `decline_local` (% de fechas) | Parcelas sanas que acaban con alguna alerta | Caída detectada | Retraso mediano |
|---|---|---|---|---|---|
| −1,5 | 2 | 0,19 % | 7 de 240 | 30 de 30 | 30 días |
| **−1,5** | **3 (por defecto)** | **0,06 %** | **2 de 240** | **30 de 30** | **40 días** |
| −2,0 | 2 | 0,05 % | 0 de 240 | 30 de 30 | 40 días |
| −2,0 | 3 | 0,01 % | 0 de 240 | 30 de 30 | 50 días |

Con datos reales el ruido será mayor y estas cifras empeorarán. Hay que recalcularlas con parcelas de verdad.

## Visor de series por parcela

Botón **Ver series por parcela** en la pestaña 3, o seleccionando una parcela en la capa de alertas con la herramienta de selección de QGIS. Ventana aparte con un panel por índice (NDRE y NDMI por defecto, se pueden marcar los demás):

- puntos: mediana de la parcela en cada fecha;
- cruces rojas: picos quitados como atípicos;
- línea azul: serie suavizada;
- bandas de color: fechas con alerta, con los colores de la capa (rojo cae ella sola, naranja cae sin vecinas, amarillo cae toda la zona, morado por debajo de sus vecinas).

La lista de parcelas sale ordenada de más a menos preocupante, con flechas para pasar de una a otra. *Guardar imagen* exporta la gráfica en PNG. Está dibujado con Qt, sin matplotlib.

## Puntos de muestreo para campo

Grupo **Puntos de muestreo para campo** en la pestaña 3. Usa `alertas_parcelas.csv` y la capa de parcelas.

Orden de visita (parcelas "caso"):

| Prioridad | Etiqueta | Estado |
|---|---|---|
| 1 | Pierde clorofila, no agua (`chl_only`) | Cae ella sola |
| 2 | Pierde clorofila, no agua | Cualquier otra alerta |
| 3 | Pierde clorofila, agua dudosa | Cae ella sola |
| 4 | Pierde clorofila, agua dudosa | Cualquier otra alerta |
| 5 | Pierde clorofila y agua | |
| 6 | Pierde agua, no clorofila | |

Dentro de cada prioridad va primero la anomalía más fuerte. Sin NDMI se ordena solo por el estado de la clorofila. Máximo 10 parcelas por defecto.

**Controles**: por cada caso, la parcela normal más cercana que no se haya usado ya como control (1 por caso por defecto, a 5 km como mucho). Es un diseño por parejas: misma zona, mismo tiempo, mismo día de visita. Sin control no se puede saber en campo si lo que ves en la parcela es raro o es lo de toda la zona. Si no hay ninguna normal cerca, la tabla lo dice.

Cada parcela lleva un punto **dentro** del polígono (punto sobre la superficie, no el centroide, que en parcelas con forma rara puede caer fuera).

Salida en la carpeta de índices: `muestreo.csv` (código, caso o control, parcela, prioridad, etiqueta, desde cuándo, z, pareja, distancia, lat, lon) y `muestreo.gpx` (puntos con nombre "C01 P4" y descripción legible, para el GPS o el móvil). En QGIS, una capa de puntos rojos (visitar) y verdes (control) con su código.

## Siguiente

Clima por parcela (ERA5 o NASA POWER) para etiquetar los "cae toda la zona", calibración con datos de campo (SPAD o análisis foliar) e informe en PDF.


## Cómo citar

Ibarra-Marinas, D. (2026). *CitriSat: a QGIS plugin for citrus monitoring from space with Sentinel-2* (versión 0.7.9) [Software]. Zenodo. https://doi.org/10.5281/zenodo.25052115

Ese DOI agrupa todas las versiones; cada versión tiene además el suyo propio en Zenodo.

## Licencia

GNU General Public License v2 o posterior (ver LICENSE).

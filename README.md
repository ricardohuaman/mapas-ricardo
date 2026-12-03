# Mapas de compromisos en espacios de diálogo y población de Puno

Mapas hechos con Python (geopandas, folium, rasterio, rasterstats) sobre dos temas:

- los **compromisos abiertos en espacios de diálogo** del Estado peruano (junio de 2026), en todo el país;
- la **población estimada de Puno** por distrito en 2000 y 2020, a partir de la grilla de WorldPop.

**Ver el tablero: https://ricardohuaman.github.io/mapas-ricardo/**

## El tablero

[`index.html`](index.html), publicado en https://ricardohuaman.github.io/mapas-ricardo/, reúne todo en una sola página: cuatro cifras clave y cuatro mapas interactivos, uno debajo del otro, con OpenStreetMap de fondo.

1. **Dónde están los compromisos:** un punto por compromiso. Al hacer clic en un punto se ve el caso, la región y el tipo de compromiso.
2. **Dónde se concentran:** mapa de calor de esos mismos puntos.
3. **Compromisos por departamento:** coropleta. Al pasar el cursor se ve el número de compromisos.
4. **Puno:** la grilla de población 2020 y el cambio 2000–2020 por distrito, como dos capas que se encienden y se apagan.

Al pie de la página están las fuentes.

## Los tres mapas

| Archivo | Qué muestra | Script |
|---|---|---|
| [`mapas/mapa1_puntos.html`](mapas/mapa1_puntos.html) | Mapa interactivo con un punto por compromiso (506) | `scripts/mapa1_puntos.py` |
| [`mapas/mapa2_coropleta.png`](mapas/mapa2_coropleta.png) | Coropleta del número de compromisos por departamento (200 ppp) | `scripts/mapa2_coropleta.py` |
| [`mapas/mapa3_raster.png`](mapas/mapa3_raster.png) | Cambio de población 2000–2020 por distrito de Puno (200 ppp) | `scripts/indicadores_puno.py` |

`scripts/indicadores_puno.py` también guarda [`mapas/indicadores.csv`](mapas/indicadores.csv). Tiene una fila por cada uno de los 108 distritos de Puno, con estas columnas: código GADM, provincia, distrito, área (km²), población 2000, población 2020, cambio porcentual y densidad 2020 (hab/km²).

## Fuentes

Todos los archivos se descargaron el **2 de diciembre de 2026** con `scripts/descargar_datos.py`.

| Datos | Archivo | Dirección |
|---|---|---|
| Compromisos Abiertos en Espacios de Diálogo, junio de 2026. Plataforma Nacional de Datos Abiertos | CSV | https://www.datosabiertos.gob.pe/sites/default/files/Compromisos%20Abiertos%20en%20Espacios%20de%20Dialogo_Jun2026.csv |
| Límites de departamentos, GADM 4.1 (nivel 1) | GeoJSON comprimido | https://geodata.ucdavis.edu/gadm/gadm4.1/json/gadm41_PER_1.json.zip |
| Límites de distritos, GADM 4.1 (nivel 3) | GeoJSON comprimido | https://geodata.ucdavis.edu/gadm/gadm4.1/json/gadm41_PER_3.json.zip |
| Población estimada 2000, WorldPop, 1 km | GeoTIFF | https://data.worldpop.org/GIS/Population/Global_2000_2020_1km/2000/PER/per_ppp_2000_1km_Aggregated.tif |
| Población estimada 2020, WorldPop, 1 km | GeoTIFF | https://data.worldpop.org/GIS/Population/Global_2000_2020_1km/2020/PER/per_ppp_2020_1km_Aggregated.tif |

El mapa de fondo es de © colaboradores de [OpenStreetMap](https://www.openstreetmap.org/copyright).

Los datos no se guardan en el repositorio, porque la carpeta `datos/` está en `.gitignore`. Para volver a tenerlos, se ejecuta `scripts/descargar_datos.py`.

## Errores encontrados al verificar

### En el CSV de compromisos

- **No está en UTF-8.** Está en Windows-1252 y separado por punto y coma. Leído con la configuración por defecto, las tildes salen mal.
- **29 latitudes no se leen como número.** Todas son del caso *Cuenca de Llallimayo – Aruntani S.A.C. y CIEMSA Águilas* (Melgar, Puno) y están escritas `?-14.8818`, con un signo de interrogación que sobra. Se quitó ese carácter.
- **13 puntos de Loreto caen fuera del Perú.** Tienen la latitud `3.48972`, sin el signo negativo, que cae en Colombia. Con el signo (`-3.48972`) caen en Loreto, así que se corrigió.
- **20 puntos de Ucayali caen 8.5 km fuera de su región,** en Junín (caso de Atalaya). Se dejaron donde están: el script acepta puntos que caen hasta 20 km fuera de su región.
- **4 puntos tienen coordenadas de otro lugar:**
  - **ID 149** (Cusco, Espinar, Coporaque) cae en el distrito de Coporaque de Caylloma (Arequipa), que tiene el mismo nombre.
  - **IDs 387, 390 y 399** (Puno, Azángaro, Asillo) caen en Aquia (Áncash), a unos 800 km. Parecen copiadas de otro caso.

  Los cuatro se ubicaron en el centro de su distrito, y su popup lo indica.

Con estas correcciones, los 506 compromisos aparecen en el mapa. La coropleta cuenta por la columna REGIÓN, así que no depende de las coordenadas.

### En GADM

- **Los nombres no tienen espacios:** `LaLibertad`, `MadredeDios`, `SanAntoniodePutina`. Para unir las tablas se comparan los nombres en mayúsculas, sin tildes y sin espacios. En el tablero se muestran con espacios.
- **Lima está partida en dos polígonos:** `Lima` (la región) y `LimaProvince` (Lima Metropolitana). Por eso hay 26 polígonos para los 24 departamentos más el Callao.
- **Puno tiene 111 polígonos, pero 3 son agua:** el lago Titicaca, el lago de Arapa y la laguna Umayo. Se excluyeron, así que quedan 108 distritos.

### En WorldPop

- **Amantani no tiene datos.** WorldPop trata la isla como parte del lago Titicaca y no tiene ninguna celda con datos sobre ella. Queda vacío en la tabla y en gris en los mapas, en lugar de tener población 0.
- **Son estimaciones de un modelo, no cifras censales.** Esta versión no está ajustada a las cifras oficiales y da a Puno unos 1.57 millones de habitantes en 2020. Sirve para comparar distritos entre sí, no como total.
- **Algunos aumentos son poco creíbles,** como Usicayos (+666 %), Vilavila (+399 %) y Paratia (+387 %). Conviene contrastarlos con los censos antes de usarlos.
- **Unas 19 000 personas (2000) y 25 000 (2020) caen en celdas sobre el agua:** islas y orillas del Titicaca. No se suman a ningún distrito.

### Al ver los mapas

- **Con doble clic, el fondo sale bloqueado.** Si un `.html` se abre así (`file://`), OpenStreetMap rechaza el fondo con un error 403 ("Access blocked"). Para verlo en tu equipo, usa `python scripts/ver_mapa.py`. En el [enlace publicado](https://ricardohuaman.github.io/mapas-ricardo/) el fondo carga sin ese paso.

## Cómo se calculó la población por distrito

1. Los dos rásters de WorldPop se recortan al contorno de Puno: `datos/puno_ppp_<año>_1km.tif`.
2. Cada celda de 1 km se divide en 10 × 10 partes de unos 100 m, con la población repartida por igual entre ellas. Así, una celda que cruza un límite se reparte entre los distritos según el área que cae en cada uno, y los distritos pequeños no se quedan sin población.
3. Se suma la población de cada distrito. **Cambio %** = (población 2020 − población 2000) / población 2000 × 100. **Densidad** = población 2020 / área en km², con el área calculada en UTM 19S.

## Cómo reproducirlo

Requiere Python 3.11. Desde la carpeta del repositorio, en PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\descargar_datos.py
.\.venv\Scripts\python.exe scripts\mapa1_puntos.py
.\.venv\Scripts\python.exe scripts\mapa2_coropleta.py
.\.venv\Scripts\python.exe scripts\indicadores_puno.py
.\.venv\Scripts\python.exe scripts\tablero.py
.\.venv\Scripts\python.exe scripts\ver_mapa.py
```

`tablero.py` necesita que antes se haya ejecutado `indicadores_puno.py`.

## Estructura

```
datos/      datos descargados y recortes (no se versiona)
scripts/    descarga, mapas, indicadores y tablero
mapas/      los tres mapas y la tabla de indicadores
index.html  el tablero
```

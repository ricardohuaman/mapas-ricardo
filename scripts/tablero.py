"""Tablero en un solo archivo: index.html en la raíz del repositorio.

Arriba, cuatro cifras clave; debajo, cuatro mapas de folium uno tras otro
(todos con zoom y OpenStreetMap de fondo); al pie, las fuentes:
  1. Compromisos: un punto por compromiso (mismas correcciones que mapa1_puntos.py).
  2. Mapa de calor de esos mismos puntos.
  3. Coropleta de compromisos por departamento, con el dato al pasar el cursor.
  4. Puno: la grilla de población 2020 de WorldPop y el cambio 2000-2020 por
     distrito, como dos capas que se prenden y apagan.

Cada mapa va incrustado en el propio index.html (iframe con srcdoc), así que
no depende de otros archivos del repositorio.

Requiere haber ejecutado antes indicadores_puno.py (usa mapas/indicadores.csv
y los rásters recortados de datos/).

Uso (con el entorno activado, desde la carpeta del repositorio):
    python scripts/tablero.py
    python scripts/ver_mapa.py        # para verlo con el fondo de OpenStreetMap
"""

import base64
import html
import io
import re
import sys
from pathlib import Path

import folium
import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from folium.plugins import HeatMap
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import indicadores_puno as ind  # noqa: E402
import mapa1_puntos as m1  # noqa: E402
import mapa2_coropleta as m2  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "index.html"
TABLA = RAIZ / "mapas" / "indicadores.csv"
RASTER_2020 = RAIZ / "datos" / "puno_ppp_2020_1km.tif"
ALTO_MAPA = 540  # px

# Grilla de población: segunda escala secuencial, en naranja para no confundirse
# con el azul/rojo del cambio por distrito. Personas por celda de 1 km.
GRILLA_CORTES = [0, 5, 25, 100, 500, np.inf]
GRILLA_ETIQUETAS = ["Menos de 5", "5 a 25", "25 a 100", "100 a 500", "500 o más"]
GRILLA_COLORES = ["#fde3cf", "#f9b484", "#f47230", "#c04f12", "#7a2e05"]
# Mapa de calor: una sola escala (naranja, de claro a oscuro), no un arcoíris.
GRADIENTE_CALOR = {0.2: "#fde3cf", 0.4: "#f9b484", 0.6: "#f47230", 0.8: "#c04f12", 1.0: "#7a2e05"}
ESCALA_PIXEL = 4  # cada celda de 1 km se dibuja con 4×4 píxeles

# GADM escribe los nombres sin espacios ("LaLibertad", "MadredeDios").
NOMBRES_DEP = {"Lima": "Lima (región)", "LimaProvince": "Lima Metropolitana", "Ancash": "Áncash"}


def legible(nombre: str) -> str:
    """'MadredeDios' -> 'Madre de Dios', 'JoseDomingoChoquehuanca' -> 'Jose Domingo Choquehuanca'."""
    s = re.sub(r"(?<=[a-záéíóúñ])(de|del|la|las|los|y)(?=[A-ZÁÉÍÓÚÑ])", r" \1 ", nombre)
    s = re.sub(r"(?<=[a-záéíóúñ])(?=[A-ZÁÉÍÓÚÑ])", " ", s)
    return " ".join(s.split())


def a_iframe(mapa: folium.Map, titulo: str) -> str:
    """El HTML completo del mapa, incrustado en un iframe (srcdoc)."""
    doc = mapa.get_root().render()
    return (f'<iframe title="{html.escape(titulo)}" srcdoc="{html.escape(doc, quote=True)}" '
            f'style="width:100%;height:{ALTO_MAPA}px;border:0;display:block"></iframe>')


def leyenda(titulo: str, items: list[tuple[str, str]], extra: str = "") -> str:
    filas = "".join(f'<span class="item"><span class="caja" style="background:{c}"></span>'
                    f'{html.escape(t)}</span>' for t, c in items)
    return f'<div class="leyenda"><b>{html.escape(titulo)}</b>{filas}{extra}</div>'


def mapa_calor(puntos: pd.DataFrame) -> folium.Map:
    mapa = folium.Map(location=[-11.5, -74.5], zoom_start=5, tiles="OpenStreetMap")
    HeatMap(puntos[["lat", "lon"]].values.tolist(), radius=22, blur=18, min_opacity=0.35,
            gradient=GRADIENTE_CALOR, name="Concentración de compromisos").add_to(mapa)
    return mapa


def mapa_coropleta(deps: gpd.GeoDataFrame) -> folium.Map:
    deps = deps.copy()
    deps["departamento"] = deps["NAME_1"].map(lambda n: NOMBRES_DEP.get(n, legible(n)))
    deps["dato"] = deps["compromisos"].map(lambda v: "Sin compromisos registrados" if pd.isna(v)
                                           else f"{int(v)} compromisos")
    deps["color"] = deps["clase"].map(lambda c: m2.SIN_DATOS if pd.isna(c) else m2.AZULES[int(c)])
    deps["geometry"] = deps.geometry.simplify(0.005, preserve_topology=True)
    capa = deps[["departamento", "dato", "color", "geometry"]]

    mapa = folium.Map(location=[-9.2, -75.0], zoom_start=5, tiles="OpenStreetMap")
    folium.GeoJson(
        capa,
        name="Compromisos por departamento",
        style_function=lambda f: {"fillColor": f["properties"]["color"], "fillOpacity": 0.8,
                                  "color": "white", "weight": 1},
        highlight_function=lambda f: {"weight": 3, "color": "#191919", "fillOpacity": 0.9},
        tooltip=folium.GeoJsonTooltip(fields=["departamento", "dato"], aliases=["", ""],
                                      labels=False, sticky=True),
    ).add_to(mapa)
    return mapa


def imagen_grilla() -> tuple[str, list]:
    """La grilla de población 2020 de Puno como PNG (celdas sin dato transparentes).

    El ráster está en grados (EPSG:4326) y el mapa de fondo en Web Mercator, donde
    las filas no están igual de espaciadas. Por eso cada fila de la imagen se toma
    de la fila del ráster que le corresponde en latitud (vecino más cercano), y la
    grilla cae en su sitio en lugar de desplazarse hasta una celda."""
    with rasterio.open(RASTER_2020) as src:
        datos = src.read(1)
        b = src.bounds
        alto_celda = src.res[1]
        sin_dato = datos == src.nodata
    clase = np.digitize(np.where(sin_dato, 0, datos), GRILLA_CORTES[1:-1])
    rgba = np.zeros((*datos.shape, 4), dtype=np.uint8)
    for i, color in enumerate(GRILLA_COLORES):
        rgb = [int(color[k:k + 2], 16) for k in (1, 3, 5)]
        rgba[clase == i] = [*rgb, 255]
    rgba[sin_dato] = [0, 0, 0, 0]

    def merc_y(lat):
        return np.log(np.tan(np.pi / 4 + np.radians(lat) / 2))

    filas = datos.shape[0] * ESCALA_PIXEL
    ys = merc_y(b.top) + (np.arange(filas) + 0.5) / filas * (merc_y(b.bottom) - merc_y(b.top))
    lats = np.degrees(2 * np.arctan(np.exp(ys)) - np.pi / 2)
    fila_origen = np.clip(((b.top - lats) / alto_celda).astype(int), 0, datos.shape[0] - 1)
    rgba = np.repeat(rgba[fila_origen], ESCALA_PIXEL, axis=1)
    img = Image.fromarray(rgba, "RGBA")
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    return url, [[b.bottom, b.left], [b.top, b.right]]


def mapa_puno() -> tuple[folium.Map, dict]:
    tabla = pd.read_csv(TABLA)
    dist = gpd.read_file(ind.DISTRITOS).query("NAME_1 == 'Puno'")
    dist = dist[~dist["NAME_3"].isin(ind.AGUA)][["GID_3", "geometry"]]
    dist = dist.merge(tabla, left_on="GID_3", right_on="gid", how="left")
    if dist["distrito"].isna().any():
        raise ValueError("Hay distritos sin fila en indicadores.csv; vuelve a ejecutar indicadores_puno.py")

    dist["clase"] = pd.cut(dist["cambio_pct"], ind.CORTES, labels=False, right=False)
    dist["color"] = dist["clase"].map(lambda c: ind.SIN_DATOS if pd.isna(c) else ind.COLORES[int(c)])
    dist["Distrito"] = dist["distrito"].map(legible)
    dist["Provincia"] = dist["provincia"].map(legible)

    def cifra(v, fmt):
        return "sin datos" if pd.isna(v) else fmt.format(v).replace(",", " ")

    dist["Población 2000"] = dist["pob_2000"].map(lambda v: cifra(v, "{:,.0f}"))
    dist["Población 2020"] = dist["pob_2020"].map(lambda v: cifra(v, "{:,.0f}"))
    dist["Cambio"] = dist["cambio_pct"].map(lambda v: cifra(v, "{:+.1f} %"))
    dist["Densidad 2020"] = dist["densidad_2020_hab_km2"].map(lambda v: cifra(v, "{:,.1f} hab/km²"))
    dist["geometry"] = dist.geometry.simplify(0.001, preserve_topology=True)
    campos = ["Distrito", "Provincia", "Población 2000", "Población 2020", "Cambio", "Densidad 2020"]

    centro = dist.to_crs(ind.CRS_AREA).union_all().centroid
    centro = gpd.GeoSeries([centro], crs=ind.CRS_AREA).to_crs(4326).iloc[0]
    mapa = folium.Map(location=[centro.y, centro.x], zoom_start=7, tiles=None)
    # El fondo no aparece en el control de capas: solo las dos capas de datos.
    folium.TileLayer("OpenStreetMap", name="OpenStreetMap", control=False).add_to(mapa)

    url, limites = imagen_grilla()
    grilla = folium.FeatureGroup(name="Grilla de población 2020 (WorldPop, 1 km)", show=True)
    # pixelated=True: celdas nítidas, sin suavizado, al acercarse.
    folium.raster_layers.ImageOverlay(url, bounds=limites, opacity=0.8, pixelated=True).add_to(grilla)
    grilla.add_to(mapa)

    # Empieza apagada para que se vea la grilla; se enciende en el control de capas.
    cambio = folium.FeatureGroup(name="Cambio de población 2000–2020 por distrito", show=False)
    folium.GeoJson(
        dist[campos + ["color", "geometry"]],
        style_function=lambda f: {"fillColor": f["properties"]["color"], "fillOpacity": 0.75,
                                  "color": "white", "weight": 0.8},
        highlight_function=lambda f: {"weight": 3, "color": "#191919", "fillOpacity": 0.85},
        tooltip=folium.GeoJsonTooltip(fields=campos, sticky=True),
    ).add_to(cambio)
    cambio.add_to(mapa)

    folium.LayerControl(collapsed=False).add_to(mapa)

    resumen = {
        "pob_2000": tabla["pob_2000"].sum(), "pob_2020": tabla["pob_2020"].sum(),
        "pierden": int((tabla["cambio_pct"] < 0).sum()), "con_dato": int(tabla["cambio_pct"].notna().sum()),
        "sin_dato": tabla.loc[tabla["cambio_pct"].isna(), "distrito"].map(legible).tolist(),
    }
    return mapa, resumen


PLANTILLA = """<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Compromisos en espacios de diálogo y población de Puno</title>
<style>
  :root {{ --texto:#191919; --texto2:#666666; --borde:#e2e2e2; --fondo:#f6f6f4; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--fondo); color:var(--texto);
         font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; }}
  main {{ max-width:1100px; margin:0 auto; padding:32px 20px 48px; }}
  h1 {{ font-size:26px; margin:0 0 4px; }}
  .bajada {{ color:var(--texto2); margin:0 0 24px; }}
  .cifras {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(220px,1fr)); gap:12px; margin-bottom:28px; }}
  .cifra {{ background:#fff; border:1px solid var(--borde); border-radius:8px; padding:16px 18px; }}
  .cifra .valor {{ font-size:32px; font-weight:700; line-height:1.1; }}
  .cifra .etiqueta {{ color:var(--texto2); font-size:13px; margin-top:6px; }}
  section {{ background:#fff; border:1px solid var(--borde); border-radius:8px; margin-bottom:24px; overflow:hidden; }}
  section header {{ padding:16px 18px 10px; }}
  section h2 {{ font-size:18px; margin:0 0 2px; }}
  section p {{ color:var(--texto2); margin:0; font-size:14px; }}
  .leyenda {{ display:flex; flex-wrap:wrap; gap:6px 16px; align-items:center; padding:10px 18px 14px;
             font-size:13px; border-top:1px solid var(--borde); }}
  .leyenda b {{ margin-right:4px; }}
  .item {{ display:inline-flex; align-items:center; gap:6px; }}
  .caja {{ width:14px; height:14px; border-radius:3px; display:inline-block; }}
  .redonda {{ border-radius:50%; }}
  .gradiente {{ width:120px; height:12px; border-radius:3px; display:inline-block;
               background:linear-gradient(90deg,#fde3cf,#f9b484,#f47230,#c04f12,#7a2e05); }}
  footer {{ color:var(--texto2); font-size:13px; border-top:1px solid var(--borde); padding-top:16px; }}
  footer li {{ margin-bottom:4px; }}
  a {{ color:#1b64be; }}
</style>
</head>
<body>
<main>
  <h1>Compromisos en espacios de diálogo y población de Puno</h1>
  <p class="bajada">Compromisos abiertos a junio de 2026 en todo el Perú, y la población estimada de Puno por distrito entre 2000 y 2020.</p>

  <div class="cifras">{cifras}</div>

  <section>
    <header><h2>1. Dónde están los compromisos</h2>
      <p>Un punto por compromiso. Los puntos cercanos se agrupan; acércate o haz clic en un grupo para separarlos, y en un punto para ver el caso, la región y el tipo.</p></header>
    {mapa1}
    {leyenda1}
  </section>

  <section>
    <header><h2>2. Dónde se concentran</h2>
      <p>Mapa de calor de los mismos {n_puntos} puntos: cuanto más cálido el color, más compromisos alrededor.</p></header>
    {mapa2}
    {leyenda2}
  </section>

  <section>
    <header><h2>3. Compromisos por departamento</h2>
      <p>Pasa el cursor sobre un departamento para ver cuántos compromisos tiene.</p></header>
    {mapa3}
    {leyenda3}
  </section>

  <section>
    <header><h2>4. Puno: población 2020 y cambio 2000–2020</h2>
      <p>Dos capas que se prenden y apagan con el control de arriba a la derecha. Se abre con la grilla de población de 2020 (celdas de 1 km); enciende «Cambio de población» para ver los distritos y pasa el cursor sobre uno para ver sus cifras.</p></header>
    {mapa4}
    {leyenda4a}
    {leyenda4b}
  </section>

  <footer>
    <b>Fuentes</b>
    <ul>
      <li>Compromisos: «Compromisos Abiertos en Espacios de Diálogo» (junio de 2026), Plataforma Nacional de Datos Abiertos, <a href="https://www.datosabiertos.gob.pe">datosabiertos.gob.pe</a>. {nota_coordenadas}</li>
      <li>Límites de departamentos y distritos: <a href="https://gadm.org">GADM 4.1</a>.</li>
      <li>Población: <a href="https://www.worldpop.org">WorldPop</a>, población estimada por celda de 1 km, 2000 y 2020. Son estimaciones de un modelo sin ajustar a las cifras oficiales: sirven para comparar distritos, no como totales censales. {nota_sin_dato}</li>
      <li>Mapa de fondo: © colaboradores de <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>.</li>
    </ul>
  </footer>
</main>
</body>
</html>
"""


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    puntos = m1.cargar_puntos()
    deps, n_csv = m2.departamentos_con_conteo()
    mapa_p, resumen = mapa_puno()

    con = deps[deps["compromisos"].notna()]
    top = con.sort_values("compromisos", ascending=False).iloc[0]
    top_nombre = NOMBRES_DEP.get(top["NAME_1"], legible(top["NAME_1"]))
    cambio_puno = (resumen["pob_2020"] - resumen["pob_2000"]) / resumen["pob_2000"] * 100

    cifras = [
        (f"{n_csv}", "compromisos abiertos en espacios de diálogo"),
        (f"{len(con)}", "departamentos con al menos un compromiso"),
        (f"{int(top['compromisos'])}", f"compromisos en {top_nombre}, el {top['compromisos'] / n_csv:.0%} del total"),
        (f"{cambio_puno:+.0f} %", f"población estimada de Puno 2000–2020; "
                                 f"{resumen['pierden']} de {resumen['con_dato']} distritos pierden habitantes"),
    ]
    cifras_html = "".join(f'<div class="cifra"><div class="valor">{html.escape(v)}</div>'
                          f'<div class="etiqueta">{html.escape(e)}</div></div>' for v, e in cifras)

    aproximados = int(puntos["aproximado"].sum())
    nota_coord = (f"Se corrigieron coordenadas mal escritas; {aproximados} compromisos con coordenadas "
                  "erróneas se ubican en el centro de su distrito.") if aproximados else ""
    nota_sin = (f"Sin datos de WorldPop: {', '.join(resumen['sin_dato'])}."
                if resumen["sin_dato"] else "")

    clases_dep = [(f"{d}–{h}" if i < len(m2.CLASES) - 1 else f"{d} o más", c)
                  for i, ((d, h), c) in enumerate(zip(m2.CLASES, m2.AZULES))]
    pagina = PLANTILLA.format(
        cifras=cifras_html,
        n_puntos=len(puntos),
        mapa1=a_iframe(m1.crear_mapa(puntos), "Mapa de compromisos"),
        leyenda1=leyenda("Tipo de compromiso", list(m1.COLORES.items())).replace(
            'class="caja"', 'class="caja redonda"'),
        mapa2=a_iframe(mapa_calor(puntos), "Mapa de calor de compromisos"),
        leyenda2='<div class="leyenda"><b>Concentración</b><span class="item">menos '
                 '<span class="gradiente"></span> más</span></div>',
        mapa3=a_iframe(mapa_coropleta(deps), "Compromisos por departamento"),
        leyenda3=leyenda("Número de compromisos", clases_dep + [("Sin compromisos registrados", m2.SIN_DATOS)]),
        mapa4=a_iframe(mapa_p, "Puno: población y cambio por distrito"),
        leyenda4a=leyenda("Grilla: personas por celda de 1 km (2020)", list(zip(GRILLA_ETIQUETAS, GRILLA_COLORES))),
        leyenda4b=leyenda("Distritos: cambio de población 2000–2020",
                          list(zip(ind.ETIQUETAS, ind.COLORES)) + [("Sin datos en WorldPop", ind.SIN_DATOS)]),
        nota_coordenadas=nota_coord,
        nota_sin_dato=html.escape(nota_sin),
    )
    SALIDA.write_text(pagina, encoding="utf-8")
    print(f"Tablero -> {SALIDA.name} ({SALIDA.stat().st_size / 1024 / 1024:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

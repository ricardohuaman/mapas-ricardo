"""Población por distrito de Puno (WorldPop 2000 y 2020), cambio y densidad.

1. Recorta los dos rásters de WorldPop al departamento de Puno (GADM nivel 1)
   y los guarda en datos/puno_ppp_<año>_1km.tif.
2. Suma la población de cada distrito (GADM nivel 3). Cada celda de 1 km se
   reparte en subceldas de ~100 m, así que una celda que cruza un límite se
   divide entre los distritos según la parte que cae en cada uno.
3. Calcula el cambio porcentual 2000-2020 y la densidad 2020 (hab/km²).
4. Guarda mapas/indicadores.csv y el mapa del cambio en mapas/mapa3_raster.png.

Los tres polígonos de agua que GADM trae como si fueran distritos (lago
Titicaca, lago de Arapa y laguna Umayo) se dejan fuera de la tabla y se
dibujan como agua.

Uso (con el entorno activado, desde la carpeta del repositorio):
    python scripts/indicadores_puno.py
"""

import sys
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import rasterio  # noqa: E402
from affine import Affine  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from rasterio.mask import mask  # noqa: E402
from rasterstats import zonal_stats  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
DATOS = RAIZ / "datos"
REGIONES = DATOS / "gadm41_PER_1.json"
DISTRITOS = DATOS / "gadm41_PER_3.json"
ANIOS = (2000, 2020)
TABLA = RAIZ / "mapas" / "indicadores.csv"
MAPA = RAIZ / "mapas" / "mapa3_raster.png"

AGUA = {"n.a.(LakeTiticaca)", "LagodeArapa", "LagunaUmayo"}  # NAME_3 de GADM
CRS_AREA = 32719  # UTM 19S, la zona de Puno: áreas en km² con error mínimo
SUBDIV = 10  # cada celda de 1 km se reparte en 10×10 subceldas de ~100 m

# Clases del cambio %, con el 0 como centro: rojo = pierde población, azul = gana.
CORTES = [-np.inf, -20, -10, 0, 10, 20, 40, np.inf]
ETIQUETAS = ["Menos de −20 %", "−20 a −10 %", "−10 a 0 %", "0 a 10 %", "10 a 20 %", "20 a 40 %", "Más de 40 %"]
COLORES = ["#a8282a", "#ec4647", "#f8b4b4", "#cce3fd", "#84b9f3", "#338ced", "#1b64be"]
# Los lagos van en blanco con contorno gris, para no confundirse con el azul claro.
COLOR_AGUA, BORDE_AGUA, BORDE, SIN_DATOS = "white", "#9c9c9c", "white", "#d4d4d4"
TEXTO, TEXTO_2 = "#191919", "#666666"


def recortar(anio: int, puno: gpd.GeoDataFrame) -> Path:
    origen = DATOS / f"per_ppp_{anio}_1km_Aggregated.tif"
    destino = DATOS / f"puno_ppp_{anio}_1km.tif"
    with rasterio.open(origen) as src:
        geom = puno.to_crs(src.crs).geometry
        # all_touched=True: se guardan también las celdas del borde; el conteo
        # por distrito decide después a cuál pertenece cada una.
        datos, transform = mask(src, geom, crop=True, all_touched=True, nodata=src.nodata)
        perfil = src.profile | {"height": datos.shape[1], "width": datos.shape[2],
                                "transform": transform, "compress": "deflate"}
    with rasterio.open(destino, "w", **perfil) as dst:
        dst.write(datos)
    validos = datos[datos != perfil["nodata"]]
    print(f"{anio}: recorte {datos.shape[2]}×{datos.shape[1]} celdas -> {destino.name} "
          f"(población total en el recorte: {validos.sum():,.0f})")
    return destino


def subdividir(ruta: Path):
    """Parte cada celda de 1 km en SUBDIV×SUBDIV subceldas con la población repartida
    a partes iguales. Así una celda que cruza un límite se reparte entre los
    distritos según la parte que cae en cada uno (con precisión de ~100 m), y
    los distritos pequeños no se quedan sin población."""
    with rasterio.open(ruta) as src:
        datos = src.read(1).astype("float64")
        datos[datos == src.nodata] = 0.0  # sin dato = sin población (agua, fuera del país)
        fino = np.kron(datos, np.ones((SUBDIV, SUBDIV))) / SUBDIV**2
        transform = src.transform * Affine.scale(1 / SUBDIV)
        return fino, transform, src.crs


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    puno = gpd.read_file(REGIONES).query("NAME_1 == 'Puno'")
    todos = gpd.read_file(DISTRITOS).query("NAME_1 == 'Puno'")
    agua = todos[todos["NAME_3"].isin(AGUA)]
    dist = todos[~todos["NAME_3"].isin(AGUA)].copy()
    if len(agua) != len(AGUA):
        print(f"AVISO: se esperaban {len(AGUA)} polígonos de agua y hay {len(agua)}")
    print(f"Polígonos de Puno en GADM: {len(todos)}; distritos: {len(dist)}; agua: {len(agua)}")

    rasters = {anio: recortar(anio, puno) for anio in ANIOS}

    for anio, ruta in rasters.items():
        arr, transform, crs = subdividir(ruta)
        capas = dist.to_crs(crs)
        stats = zonal_stats(capas, arr, affine=transform, stats=["sum"], nodata=-1)
        dist[f"pob_{anio}"] = [s["sum"] or 0.0 for s in stats]
        en_agua = zonal_stats(agua.to_crs(crs), arr, affine=transform, stats=["sum"], nodata=-1)
        print(f"{anio}: suma de los distritos {dist[f'pob_{anio}'].sum():,.0f}; "
              f"en polígonos de agua {sum(s['sum'] or 0 for s in en_agua):,.0f}")

    # Un distrito donde WorldPop no tiene ninguna celda con dato (p. ej. la isla de
    # Amantani, que WorldPop trata como lago) queda sin datos, no con población 0.
    sin_pob = (dist["pob_2000"] <= 0) | (dist["pob_2020"] <= 0)
    if sin_pob.any():
        print(f"AVISO: distritos sin datos de WorldPop (quedan vacíos): {dist.loc[sin_pob, 'NAME_3'].tolist()}")
        dist.loc[sin_pob, ["pob_2000", "pob_2020"]] = np.nan

    dist["area_km2"] = dist.to_crs(CRS_AREA).area / 1e6
    dist["cambio_pct"] = (dist["pob_2020"] - dist["pob_2000"]) / dist["pob_2000"] * 100
    dist["densidad_2020"] = dist["pob_2020"] / dist["area_km2"]

    tabla = pd.DataFrame({
        "gid": dist["GID_3"],
        "provincia": dist["NAME_2"],
        "distrito": dist["NAME_3"],
        "area_km2": dist["area_km2"].round(1),
        "pob_2000": dist["pob_2000"].round(0).astype("Int64"),
        "pob_2020": dist["pob_2020"].round(0).astype("Int64"),
        "cambio_pct": dist["cambio_pct"].round(1),
        "densidad_2020_hab_km2": dist["densidad_2020"].round(1),
    }).sort_values(["provincia", "distrito"])
    TABLA.parent.mkdir(exist_ok=True)
    tabla.to_csv(TABLA, index=False, encoding="utf-8-sig")  # -sig: Excel muestra bien las tildes
    print(f"Tabla: {len(tabla)} distritos -> {TABLA.relative_to(RAIZ)}")
    print(tabla["cambio_pct"].describe().round(1).to_string())

    # Mapa del cambio porcentual.
    dist["clase"] = pd.cut(dist["cambio_pct"], CORTES, labels=False, right=False)
    d_m, a_m = dist.to_crs(CRS_AREA), agua.to_crs(CRS_AREA)
    fig, ax = plt.subplots(figsize=(8, 8.6))
    a_m.plot(ax=ax, color=COLOR_AGUA, edgecolor=BORDE_AGUA, linewidth=0.6)
    titicaca = a_m[a_m["NAME_3"] == "n.a.(LakeTiticaca)"]
    if len(titicaca):
        p = titicaca.geometry.iloc[0].representative_point()
        ax.annotate("Lago\nTiticaca", (p.x, p.y), ha="center", va="center",
                    fontsize=8, style="italic", color=TEXTO_2)
    d_m.plot(ax=ax, color=[SIN_DATOS if pd.isna(c) else COLORES[int(c)] for c in d_m["clase"]],
             edgecolor=BORDE, linewidth=0.4)
    gpd.GeoSeries(puno.to_crs(CRS_AREA).union_all()).boundary.plot(ax=ax, color=TEXTO_2, linewidth=0.6)
    ax.set_axis_off()

    total = {a: dist[f"pob_{a}"].sum() for a in ANIOS}  # sum() ignora los vacíos
    cambio_total = (total[2020] - total[2000]) / total[2000] * 100
    ax.set_title("Puno: cambio de la población por distrito, 2000–2020",
                 fontsize=12, fontweight="bold", color=TEXTO, loc="left", pad=22)
    ax.text(0, 1.012, f"{len(dist)} distritos · población estimada {total[2000]:,.0f} → {total[2020]:,.0f} "
            f"({cambio_total:+.1f} %)".replace(",", " "), transform=ax.transAxes, fontsize=9, color=TEXTO_2)

    n_clase = dist["clase"].value_counts()
    elementos = [Patch(facecolor=c, edgecolor="none", label=f"{e}  ({n_clase.get(i, 0)})")
                 for i, (e, c) in enumerate(zip(ETIQUETAS, COLORES))]
    extras = [Patch(facecolor=SIN_DATOS, edgecolor="none",
                    label=f"Sin datos en WorldPop  ({dist['clase'].isna().sum()})"),
              Patch(facecolor=COLOR_AGUA, edgecolor=BORDE_AGUA, label="Lagos")]
    # A la derecha, en el espacio libre junto al lago, sin tapar distritos.
    ax.legend(handles=elementos[::-1] + extras, title="Cambio de población\n(n.º de distritos)",
              loc="center left", bbox_to_anchor=(0.83, 0.47), frameon=False,
              fontsize=8, title_fontsize=9, labelcolor=TEXTO, alignment="left")

    fig.text(0.02, 0.015,
             "Fuente: WorldPop, población estimada 1 km (2000 y 2020). Límites: GADM 4.1. "
             "Las celdas que cruzan un límite se reparten según el área.",
             fontsize=7, color=TEXTO_2)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(MAPA, dpi=200, facecolor="white")
    print(f"Mapa -> {MAPA.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Coropleta: número de compromisos abiertos por departamento.

Cuenta los compromisos del CSV por la columna REGIÓN, los une a los límites
de GADM nivel 1 y guarda mapas/mapa2_coropleta.png a 200 ppp.

Uso (con el entorno activado, desde la carpeta del repositorio):
    python scripts/mapa2_coropleta.py
"""

import sys
import unicodedata
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
CSV = RAIZ / "datos" / "Compromisos Abiertos en Espacios de Dialogo_Jun2026.csv"
REGIONES = RAIZ / "datos" / "gadm41_PER_1.json"
SALIDA = RAIZ / "mapas" / "mapa2_coropleta.png"

# Clases (límite superior incluido) y una sola escala de azul, de claro a oscuro.
CLASES = [(1, 5), (6, 15), (16, 30), (31, 60), (61, 200)]
AZULES = ["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]
SIN_DATOS = "#d4d4d4"
TEXTO, TEXTO_2 = "#191919", "#666666"
CRS_MAPA = 32718  # UTM 18S: el Perú se ve con su forma real, no estirado


def normalizar(texto: str) -> str:
    """Mayúsculas, sin tildes ni espacios: 'San Martín' -> 'SANMARTIN'."""
    sin_tildes = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode()
    return "".join(sin_tildes.upper().split())


def clase_de(n: float) -> int | None:
    if pd.isna(n):
        return None
    for i, (desde, hasta) in enumerate(CLASES):
        if desde <= n <= hasta:
            return i
    raise ValueError(f"{n} no cabe en ninguna clase; amplía CLASES")


def departamentos_con_conteo() -> tuple[gpd.GeoDataFrame, int]:
    """Polígonos de GADM nivel 1 (EPSG:4326) con el número de compromisos y su clase.
    Devuelve también el total de filas del CSV."""
    df = pd.read_csv(CSV, sep=";", encoding="cp1252")
    conteo = df["REGIÓN"].map(normalizar).value_counts().rename("compromisos")

    deps = gpd.read_file(REGIONES)
    deps["clave"] = deps["NAME_1"].map(normalizar)
    sin_union = set(conteo.index) - set(deps["clave"])
    if sin_union:
        raise ValueError(f"departamentos del CSV que no están en GADM: {sorted(sin_union)}")
    deps = deps.merge(conteo, left_on="clave", right_index=True, how="left")
    deps["clase"] = deps["compromisos"].map(clase_de)
    return deps, len(df)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    deps, n_csv = departamentos_con_conteo()
    deps = deps.to_crs(CRS_MAPA)

    con = deps[deps["compromisos"].notna()]
    print(f"Compromisos en el CSV: {n_csv}; sumados en el mapa: {int(con['compromisos'].sum())}")
    print(f"Departamentos con datos: {len(con)} de {len(deps)}")
    print(con.sort_values("compromisos", ascending=False)[["NAME_1", "compromisos"]]
          .to_string(index=False))

    fig, ax = plt.subplots(figsize=(7, 9.2))
    deps[deps["clase"].isna()].plot(ax=ax, color=SIN_DATOS, edgecolor="white", linewidth=0.6)
    con.plot(ax=ax, color=[AZULES[int(c)] for c in con["clase"]], edgecolor="white", linewidth=0.6)

    # Etiqueta con el número en cada departamento con datos (texto claro sobre azul oscuro).
    for _, fila in con.iterrows():
        p = fila.geometry.representative_point()
        oscuro = int(fila["clase"]) >= 3
        ax.annotate(f"{int(fila['compromisos'])}", (p.x, p.y), ha="center", va="center",
                    fontsize=8, fontweight="bold", color="white" if oscuro else TEXTO)

    ax.set_axis_off()
    ax.set_title("Compromisos abiertos en espacios de diálogo por departamento",
                 fontsize=12, fontweight="bold", color=TEXTO, loc="left", pad=22)
    ax.text(0, 1.012, f"Perú, junio de 2026 · {n_csv} compromisos en {len(con)} departamentos",
            transform=ax.transAxes, fontsize=9, color=TEXTO_2)

    elementos = [Patch(facecolor=c, edgecolor="none",
                       label=f"{d}–{h}" if i < len(CLASES) - 1 else f"{d} o más")
                 for i, ((d, h), c) in enumerate(zip(CLASES, AZULES))]
    elementos.append(Patch(facecolor=SIN_DATOS, edgecolor="none", label="Sin compromisos registrados"))
    ax.legend(handles=elementos, title="Número de compromisos", loc="lower left",
              frameon=False, fontsize=8, title_fontsize=9, labelcolor=TEXTO)

    fig.text(0.02, 0.015,
             "Fuente: Compromisos Abiertos en Espacios de Diálogo (jun. 2026), datosabiertos.gob.pe. "
             "Límites: GADM 4.1.",
             fontsize=7, color=TEXTO_2)
    fig.tight_layout(rect=(0, 0.03, 1, 1))

    SALIDA.parent.mkdir(exist_ok=True)
    fig.savefig(SALIDA, dpi=200, facecolor="white")
    print(f"Guardado en {SALIDA.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

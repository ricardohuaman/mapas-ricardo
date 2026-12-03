"""Mapa interactivo de compromisos abiertos en espacios de diálogo (un punto por compromiso).

Lee datos/Compromisos Abiertos en Espacios de Dialogo_Jun2026.csv y guarda
mapas/mapa1_puntos.html.

Uso (con el entorno activado, desde la carpeta del repositorio):
    python scripts/mapa1_puntos.py

Correcciones de coordenadas que aplica (y reporta):
- LATITUD con caracteres sobrantes (p. ej. "?-14.8818"): se dejan solo los
  caracteres numéricos.
- Puntos que no caen en la región que dice el CSV, pero sí caen en ella al
  cambiar el signo de la latitud: se cambia el signo.
- Puntos que caen fuera de su región pero a menos de TOLERANCIA_KM de ella
  (coordenadas aproximadas junto al límite): se mantienen.
- Las demás filas cuyas coordenadas no se pueden leer o no caen en su región
  se ubican en el centro de su distrito (GADM nivel 3), y el popup lo indica.
Si el distrito no se encuentra, la fila queda fuera del mapa y se lista.
"""

import html
import sys
import unicodedata
from pathlib import Path

import folium
import geopandas as gpd
import pandas as pd
from folium.plugins import MarkerCluster

RAIZ = Path(__file__).resolve().parent.parent
CSV = RAIZ / "datos" / "Compromisos Abiertos en Espacios de Dialogo_Jun2026.csv"
REGIONES = RAIZ / "datos" / "gadm41_PER_1.json"
DISTRITOS = RAIZ / "datos" / "gadm41_PER_3.json"
SALIDA = RAIZ / "mapas" / "mapa1_puntos.html"

COLORES = {"PIP": "#1f77b4", "ACTIVIDAD": "#d62728"}
TOLERANCIA_KM = 20  # distancia máxima fuera de su región para mantener un punto


def normalizar(texto: str) -> str:
    """Mayúsculas, sin tildes ni espacios: 'Apurímac' -> 'APURIMAC', 'San Martín' -> 'SANMARTIN'."""
    sin_tildes = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode()
    return "".join(sin_tildes.upper().split())


def region_de(lon: pd.Series, lat: pd.Series, regiones: gpd.GeoDataFrame) -> pd.Series:
    """Nombre normalizado de la región donde cae cada punto (NaN si cae fuera del Perú)."""
    puntos = gpd.GeoDataFrame(geometry=gpd.points_from_xy(lon, lat), index=lon.index, crs=4326)
    unidos = gpd.sjoin(puntos, regiones[["clave", "geometry"]], how="left", predicate="within")
    return unidos.loc[~unidos.index.duplicated(), "clave"]


def cargar_puntos() -> pd.DataFrame:
    """Lee el CSV, corrige las coordenadas (ver arriba) e informa lo que hizo.
    Devuelve las filas con ubicación válida, con columnas lat, lon y aproximado."""
    df = pd.read_csv(CSV, sep=";", encoding="cp1252")
    for col in ("NOMBRE DEL CASO", "REGIÓN", "TIPO DE COMPROMISO"):
        df[col] = df[col].str.replace(r"\\n", " ", regex=True).str.strip()
    print(f"Filas en el CSV: {len(df)}")

    # 1. Coordenadas a número, quitando caracteres sobrantes.
    lat_texto = df["LATITUD"].astype(str).str.strip()
    lat_limpia = lat_texto.str.replace(r"[^0-9.\-]", "", regex=True)
    limpiadas = lat_limpia != lat_texto
    df["lat"] = pd.to_numeric(lat_limpia, errors="coerce")
    df["lon"] = pd.to_numeric(df["LONGITUD"], errors="coerce")
    if limpiadas.any():
        print(f"Latitudes con caracteres sobrantes corregidas: {limpiadas.sum()} "
              f"(p. ej. {lat_texto[limpiadas].iloc[0]!r} -> {lat_limpia[limpiadas].iloc[0]})")

    # 2. Comprobar que cada punto cae en la región que indica el CSV.
    regiones = gpd.read_file(REGIONES)
    regiones["clave"] = regiones["NAME_1"].map(normalizar)
    df["clave"] = df["REGIÓN"].map(normalizar)
    desconocidas = set(df["clave"]) - set(regiones["clave"])
    if desconocidas:
        print(f"AVISO: regiones del CSV que no están en GADM: {sorted(desconocidas)}")

    validas = df["lat"].notna() & df["lon"].notna()
    df["region_punto"] = region_de(df.loc[validas, "lon"], df.loc[validas, "lat"], regiones)
    mal = validas & (df["region_punto"] != df["clave"])

    # 3. Si al cambiar el signo de la latitud el punto cae en su región, se corrige.
    if mal.any():
        volteada = region_de(df.loc[mal, "lon"], -df.loc[mal, "lat"], regiones)
        arreglables = volteada[volteada == df.loc[mal, "clave"]].index
        if len(arreglables):
            ejemplo = df.loc[arreglables[0]]
            print(f"Latitudes con signo cambiado corregidas: {len(arreglables)} "
                  f"(región {ejemplo['REGIÓN']}, {ejemplo['lat']} -> {-ejemplo['lat']})")
            df.loc[arreglables, "lat"] *= -1
            mal.loc[arreglables] = False

    # 4. Puntos que caen a poca distancia de su región (coordenada aproximada junto
    #    al límite) se mantienen tal cual.
    if mal.any():
        regiones_m = regiones.to_crs(32718).set_index("clave").geometry
        puntos_m = gpd.GeoSeries(
            gpd.points_from_xy(df.loc[mal, "lon"], df.loc[mal, "lat"]), index=df.index[mal], crs=4326
        ).to_crs(32718)
        distancia_km = pd.Series(
            [p.distance(regiones_m[c]) / 1000 if c in regiones_m.index else float("inf")
             for p, c in zip(puntos_m, df.loc[mal, "clave"])],
            index=puntos_m.index,
        )
        cerca = distancia_km[distancia_km <= TOLERANCIA_KM].index
        if len(cerca):
            print(f"Puntos a menos de {TOLERANCIA_KM} km de su región, se mantienen: {len(cerca)} "
                  f"(regiones: {', '.join(sorted(df.loc[cerca, 'REGIÓN'].unique()))})")
            mal.loc[cerca] = False

    # 5. Las que siguen sin una ubicación válida se ponen en el centro de su distrito
    #    (región + provincia + distrito del CSV, buscados en GADM nivel 3). El punto
    #    usado está siempre dentro del distrito, y el popup avisa que es aproximado.
    df["aproximado"] = False
    pendientes = df.index[~validas | mal]
    if len(pendientes):
        distritos = gpd.read_file(DISTRITOS)
        distritos["clave"] = (distritos["NAME_1"].map(normalizar) + "|" + distritos["NAME_2"].map(normalizar)
                              + "|" + distritos["NAME_3"].map(normalizar))
        centros = distritos.set_index("clave").geometry.representative_point()
        for i in pendientes:
            fila = df.loc[i]
            clave = f"{fila['clave']}|{normalizar(fila['PROVINCIA'])}|{normalizar(fila['DISTRITO(S)'])}"
            if clave in centros.index and (centros.index == clave).sum() == 1:
                centro = centros[clave]
                print(f"ID {fila['ID']}: ubicado en el centro del distrito {fila['DISTRITO(S)']} "
                      f"({fila['PROVINCIA']}, {fila['REGIÓN']}): ({centro.y:.4f}, {centro.x:.4f})")
                df.loc[i, ["lat", "lon", "aproximado"]] = [centro.y, centro.x, True]
                validas.loc[i] = True
                mal.loc[i] = False

    fuera = df[~validas | mal]
    if len(fuera):
        print(f"Filas que quedan fuera del mapa: {len(fuera)}")
        print(fuera[["ID", "REGIÓN", "PROVINCIA", "DISTRITO(S)", "LATITUD", "LONGITUD"]].to_string(index=False))
    return df[validas & ~mal].copy()


def crear_mapa(puntos: pd.DataFrame) -> folium.Map:
    """Un marcador por compromiso. Muchos comparten coordenadas, así que se
    agrupan; al acercarse al máximo, los que coinciden se abren en abanico."""
    mapa = folium.Map(location=[-9.2, -75.0], zoom_start=5, tiles="OpenStreetMap")
    grupo = MarkerCluster(name="Compromisos").add_to(mapa)
    for _, fila in puntos.iterrows():
        popup = (
            f"<b>Caso:</b> {html.escape(fila['NOMBRE DEL CASO'])}<br>"
            f"<b>Región:</b> {html.escape(fila['REGIÓN'])}<br>"
            f"<b>Tipo de compromiso:</b> {html.escape(fila['TIPO DE COMPROMISO'])}"
        )
        if fila["aproximado"]:
            popup += ("<br><i>Ubicación aproximada: centro del distrito "
                      f"{html.escape(str(fila['DISTRITO(S)']))} (las coordenadas del CSV eran erróneas)</i>")
        color = COLORES.get(fila["TIPO DE COMPROMISO"], "#7f7f7f")
        folium.CircleMarker(
            location=[fila["lat"], fila["lon"]],
            radius=6, color=color, weight=1, fill=True, fill_color=color, fill_opacity=0.8,
            popup=folium.Popup(popup, max_width=350),
            tooltip=f"{fila['TIPO DE COMPROMISO']} · {fila['REGIÓN']}",
        ).add_to(grupo)

    leyenda = "".join(
        f'<div><span style="display:inline-block;width:10px;height:10px;border-radius:50%;'
        f'background:{c};margin-right:6px"></span>{t}</div>'
        for t, c in COLORES.items()
    )
    mapa.get_root().html.add_child(folium.Element(
        '<div style="position:fixed;bottom:24px;left:12px;z-index:1000;background:white;'
        'padding:8px 10px;border-radius:4px;box-shadow:0 1px 4px rgba(0,0,0,.3);'
        f'font:13px sans-serif"><b>Tipo de compromiso</b>{leyenda}</div>'
    ))
    return mapa


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    puntos = cargar_puntos()
    mapa = crear_mapa(puntos)
    SALIDA.parent.mkdir(exist_ok=True)
    mapa.save(SALIDA)
    print(f"Puntos en el mapa: {len(puntos)} (en {puntos.groupby(['lat', 'lon']).ngroups} ubicaciones distintas)")
    print(f"Guardado en {SALIDA.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

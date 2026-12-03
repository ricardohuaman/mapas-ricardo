"""Descarga los datos del proyecto a la carpeta datos/ y descomprime los .zip.

Uso (con el entorno activado, desde la carpeta del repositorio):
    python scripts/descargar_datos.py

Si un archivo ya existe, no se vuelve a descargar.
"""

import sys
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlparse

import requests

URLS = [
    "https://www.datosabiertos.gob.pe/sites/default/files/Compromisos%20Abiertos%20en%20Espacios%20de%20Dialogo_Jun2026.csv",
    "https://geodata.ucdavis.edu/gadm/gadm4.1/json/gadm41_PER_1.json.zip",
    "https://geodata.ucdavis.edu/gadm/gadm4.1/json/gadm41_PER_3.json.zip",
    "https://data.worldpop.org/GIS/Population/Global_2000_2020_1km/2000/PER/per_ppp_2000_1km_Aggregated.tif",
    "https://data.worldpop.org/GIS/Population/Global_2000_2020_1km/2020/PER/per_ppp_2020_1km_Aggregated.tif",
]

DATOS = Path(__file__).resolve().parent.parent / "datos"
HEADERS = {"User-Agent": "Mozilla/5.0 (descargar_datos.py)"}


def tamano(n_bytes: int) -> str:
    for unidad in ("B", "KB", "MB", "GB"):
        if n_bytes < 1024 or unidad == "GB":
            return f"{n_bytes:.1f} {unidad}" if unidad != "B" else f"{n_bytes} B"
        n_bytes /= 1024


def descargar(url: str) -> Path:
    nombre = unquote(Path(urlparse(url).path).name)
    destino = DATOS / nombre
    if destino.exists() and destino.stat().st_size > 0:
        print(f"  ya existe, se omite la descarga")
        return destino
    temporal = destino.with_suffix(destino.suffix + ".part")
    with requests.get(url, headers=HEADERS, stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(temporal, "wb") as f:
            for bloque in r.iter_content(chunk_size=1024 * 1024):
                f.write(bloque)
    temporal.replace(destino)
    return destino


def descomprimir(archivo: Path) -> list[Path]:
    """Extrae el .zip en datos/, rechazando rutas que salgan de la carpeta."""
    extraidos = []
    with zipfile.ZipFile(archivo) as z:
        for miembro in z.infolist():
            ruta = (DATOS / miembro.filename).resolve()
            if DATOS.resolve() not in ruta.parents:
                raise ValueError(f"ruta no permitida en el zip: {miembro.filename}")
            z.extract(miembro, DATOS)
            if not miembro.is_dir():
                extraidos.append(ruta)
    return extraidos


def main() -> int:
    DATOS.mkdir(exist_ok=True)
    errores = []
    for url in URLS:
        print(f"Descargando {url}")
        try:
            archivo = descargar(url)
            print(f"  OK  {archivo.name}  ({tamano(archivo.stat().st_size)})")
            if archivo.suffix.lower() == ".zip":
                for extraido in descomprimir(archivo):
                    print(f"  descomprimido  {extraido.name}  ({tamano(extraido.stat().st_size)})")
        except Exception as e:  # se reporta y se sigue con el siguiente
            print(f"  ERROR: {type(e).__name__}: {e}")
            errores.append((url, e))

    print()
    if errores:
        print(f"{len(errores)} archivo(s) no se pudieron descargar:")
        for url, e in errores:
            print(f"  - {url}\n    {type(e).__name__}: {e}")
        return 1
    print("Todos los archivos se descargaron correctamente.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

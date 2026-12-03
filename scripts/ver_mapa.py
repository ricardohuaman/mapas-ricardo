"""Abre el tablero o un mapa del repositorio en el navegador, servido desde este equipo.

Por qué: si el .html se abre con doble clic (file://), el navegador no envía la
página de origen al pedir el fondo, y los servidores de OpenStreetMap rechazan
esas peticiones ("Access blocked", error 403). Servido desde http://127.0.0.1
el fondo carga bien.

Uso (con el entorno activado, desde la carpeta del repositorio):
    python scripts/ver_mapa.py                          # abre index.html (el tablero)
    python scripts/ver_mapa.py mapas/mapa1_puntos.html  # cualquier otro .html del repositorio

Deja la ventana abierta mientras mires el mapa; Ctrl+C para cerrar el servidor.
El servidor solo responde a este equipo (127.0.0.1).
"""

import functools
import http.server
import sys
import webbrowser
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


class Silencioso(http.server.SimpleHTTPRequestHandler):
    """Igual que el servidor estándar, pero sin una línea por cada petición."""

    def log_message(self, *args):
        pass


def main() -> int:
    nombre = sys.argv[1] if len(sys.argv) > 1 else "index.html"
    archivo = (RAIZ / nombre).resolve()
    if not archivo.is_file() or RAIZ not in archivo.parents:
        print(f"No existe {nombre} dentro del repositorio")
        return 1
    ruta_url = archivo.relative_to(RAIZ).as_posix()

    manejador = functools.partial(Silencioso, directory=str(RAIZ))
    # Puerto 0: el sistema elige uno libre.
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), manejador) as servidor:
        url = f"http://127.0.0.1:{servidor.server_address[1]}/{ruta_url}"
        print(f"Abierto en {url}\nCtrl+C para cerrar.")
        webbrowser.open(url)
        try:
            servidor.serve_forever()
        except KeyboardInterrupt:
            print("Servidor cerrado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

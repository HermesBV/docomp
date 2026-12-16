"""
La línea de órdenes de docomp.

Uso: docomp original.ext nuevo.ext [-o salida.html]

Sin -o, la página va a un archivo temporal y se abre en el navegador.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import webbrowser
from pathlib import Path

from docomp import __version__
from docomp.alineacion import alinear
from docomp.extraccion import FORMATOS, ErrorDeExtraccion, extraer
from docomp.vista import generarHtml, resumir


def _argumentos(argumentos: list[str] | None) -> argparse.Namespace:
    """Interpreta los argumentos de la línea de órdenes."""
    analizador = argparse.ArgumentParser(
        prog="docomp",
        description="Compara dos documentos párrafo por párrafo y muestra los cambios en el navegador.",
        epilog=f"Formatos: {', '.join(sorted(FORMATOS))}. Los dos documentos pueden tener formatos distintos.",
    )
    analizador.add_argument("original", type=Path, help="el documento original (va a la izquierda o arriba)")
    analizador.add_argument("nuevo", type=Path, help="el documento nuevo (va a la derecha o abajo)")
    analizador.add_argument(
        "-o", "--salida", type=Path, metavar="SALIDA.html",
        help="guarda la página ahí en lugar de abrirla en el navegador",
    )
    analizador.add_argument("--version", action="version", version=f"docomp {__version__}")
    return analizador.parse_args(argumentos)


def _abrirEnNavegador(ruta: Path) -> None:
    """Abre la página en el navegador sin esperarlo: con xdg-open si está, y
    si no, con el navegador por omisión de Python."""
    if shutil.which("xdg-open"):
        subprocess.Popen(
            ["xdg-open", str(ruta)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    else:
        webbrowser.open(ruta.as_uri())


def principal(argumentos: list[str] | None = None) -> int:
    """Compara los dos documentos y entrega la página.

    **Retorna:**
        :param int: el código de salida: 0 si salió bien, 1 si un documento
        no se pudo leer y 2 si la salida no se pudo escribir.
    ---
    """
    opciones: argparse.Namespace = _argumentos(argumentos)
    inicio: float = time.perf_counter()
    try:
        izquierda = extraer(opciones.original)
        derecha = extraer(opciones.nuevo)
    except ErrorDeExtraccion as error:
        print(f"docomp: {error}", file=sys.stderr)
        return 1
    filas = alinear(izquierda, derecha)
    pagina: str = generarHtml(filas, opciones.original.name, opciones.nuevo.name)

    if opciones.salida is not None:
        destino: Path = opciones.salida
    else:
        descriptor, nombre = tempfile.mkstemp(prefix="docomp-", suffix=".html")
        os.close(descriptor)
        destino = Path(nombre)
    try:
        destino.write_text(pagina, encoding="utf-8")
    except OSError as error:
        print(f"docomp: no se pudo escribir «{destino}»: {error.strerror}", file=sys.stderr)
        return 2

    demora: float = time.perf_counter() - inicio
    print(f"docomp: {resumir(filas)}, en {demora:.1f} s → {destino}", file=sys.stderr)
    if opciones.salida is None:
        _abrirEnNavegador(destino)
    return 0


if __name__ == "__main__":
    sys.exit(principal())

"""
Extracción de párrafos de los documentos que docomp sabe leer.

Interfaz pública:
- extraer(ruta) -> list[Parrafo]: elige el extractor por la extensión.
- FORMATOS: las extensiones admitidas.
- ErrorDeExtraccion: el documento no se pudo leer.
"""

from collections.abc import Callable
from pathlib import Path

from docomp.extraccion.pdf import extraerPdf
from docomp.extraccion.txt import extraerTexto
from docomp.extraccion.word import extraerWord
from docomp.modelo import Parrafo

FORMATOS: dict[str, Callable[[Path], list[Parrafo]]] = {
    ".docx": extraerWord,
    ".pdf": extraerPdf,
    ".txt": extraerTexto,
    ".md": extraerTexto,
}


class ErrorDeExtraccion(Exception):
    """El documento no se pudo leer; el mensaje dice por qué, para mostrarlo tal cual."""


def extraer(ruta: Path) -> list[Parrafo]:
    """Extrae los párrafos de un documento según su extensión.

    **Levanta:**
        :param ErrorDeExtraccion: si el archivo no existe, si su formato no
        está admitido o si no se pudo leer.
    ---
    """
    if not ruta.is_file():
        raise ErrorDeExtraccion(f"no existe el archivo «{ruta}»")
    extension: str = ruta.suffix.lower()
    extractor: Callable[[Path], list[Parrafo]] | None = FORMATOS.get(extension)
    if extractor is None:
        admitidos: str = ", ".join(sorted(FORMATOS))
        raise ErrorDeExtraccion(f"«{ruta.name}»: formato no admitido; docomp lee {admitidos}")
    try:
        parrafos: list[Parrafo] = extractor(ruta)
    except Exception as error:
        raise ErrorDeExtraccion(f"no se pudo leer «{ruta.name}»: {error}") from error
    if extension == ".pdf" and not parrafos:
        raise ErrorDeExtraccion(f"«{ruta.name}» no tiene texto que leer (¿es un escaneo?)")
    return parrafos

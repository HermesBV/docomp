"""
Extracción de párrafos de un archivo de texto plano.

La codificación se detecta en este orden: la marca de orden de bytes (BOM),
UTF-8 estricto, charset-normalizer y, como último recurso, Windows-1252.
Los párrafos se separan por líneas en blanco; si el archivo no tiene ninguna,
cada línea es un párrafo.
"""

import codecs
import re
from pathlib import Path

from charset_normalizer import from_bytes

from docomp.modelo import SEPARADOR_CELDAS, Parrafo

_MARCAS_DE_ORDEN: tuple[tuple[bytes, str], ...] = (
    (codecs.BOM_UTF32_LE, "utf-32"),
    (codecs.BOM_UTF32_BE, "utf-32"),
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)
_LINEA_EN_BLANCO: re.Pattern[str] = re.compile(r"\n[ \t\f\v]*\n")
_TITULO: re.Pattern[str] = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
_EMPIEZA_PARRAFO: re.Pattern[str] = re.compile(
    r"^\s*(?:[-*+•·▪◦]\s|\d{1,3}[.)]\s|[a-zA-Z][.)]\s|\||#)"
)
_FILA_DE_TABLA: re.Pattern[str] = re.compile(r"^\s*\|.*\|\s*$")
_VIÑETA_DE_TEXTO: re.Pattern[str] = re.compile(r"^[-*+]\s+")


def decodificar(datos: bytes) -> str:
    """Decodifica los bytes de un archivo de texto detectando su codificación.

    **Retorna:**
        :param str: el texto, con los saltos de línea unificados en "\\n".
    ---
    """
    texto: str | None = None
    for marca, codificacion in _MARCAS_DE_ORDEN:
        if datos.startswith(marca):
            texto = datos.decode(codificacion, errors="replace")
            break
    if texto is None:
        try:
            texto = datos.decode("utf-8")
        except UnicodeDecodeError:
            mejor = from_bytes(datos).best()
            texto = str(mejor) if mejor is not None else datos.decode("cp1252", errors="replace")
    return texto.replace("\r\n", "\n").replace("\r", "\n")


def parrafosDeTexto(texto: str) -> list[Parrafo]:
    """Divide un texto plano en párrafos.

    Dentro de un bloque separado por líneas en blanco, las líneas se unen en un
    párrafo, salvo las que empiezan con una viñeta, un número de lista, un «|»
    o un «#», que abren uno nuevo. Las líneas que empiezan con «#» son títulos
    del nivel que marca la cantidad de «#»; las que van entre «|» son filas de
    tabla, como en Markdown, y las viñetas «-», «*» y «+» se muestran como «•».
    """
    bloques: list[str] = [b for b in _LINEA_EN_BLANCO.split(texto) if b.strip()]
    if len(bloques) == 1:
        lineas_sueltas: list[str] = [linea for linea in bloques[0].split("\n") if linea.strip()]
        return [p for p in (_parrafoDeLineas([linea]) for linea in lineas_sueltas) if p is not None]
    parrafos: list[Parrafo | None] = []
    for bloque in bloques:
        lineas: list[str] = []
        for linea in bloque.split("\n"):
            if not linea.strip():
                continue
            if lineas and _EMPIEZA_PARRAFO.match(linea):
                parrafos.append(_parrafoDeLineas(lineas))
                lineas = []
            lineas.append(linea)
            if _TITULO.match(linea.strip()) or _FILA_DE_TABLA.match(linea):
                parrafos.append(_parrafoDeLineas(lineas))
                lineas = []
        if lineas:
            parrafos.append(_parrafoDeLineas(lineas))
    return [p for p in parrafos if p is not None]


def _parrafoDeLineas(lineas: list[str]) -> Parrafo | None:
    """Une líneas en un párrafo. Devuelve None para la línea que separa el
    encabezado de una tabla de Markdown («|---|---|»)."""
    texto: str = " ".join(" ".join(lineas).split())
    titulo = _TITULO.match(texto)
    if titulo:
        return Parrafo(titulo.group(2), nivel=len(titulo.group(1)))
    if _FILA_DE_TABLA.match(texto):
        celdas: list[str] = [c.strip() for c in texto.strip().strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) for c in celdas if c):
            return None
        return Parrafo(SEPARADOR_CELDAS.join(c for c in celdas if c), es_tabla=True)
    return Parrafo(_VIÑETA_DE_TEXTO.sub("• ", texto, count=1))


def extraerTexto(ruta: Path) -> list[Parrafo]:
    """Extrae los párrafos de un archivo de texto plano."""
    return parrafosDeTexto(decodificar(ruta.read_bytes()))

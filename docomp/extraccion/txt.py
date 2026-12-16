"""
Extracción de párrafos de un archivo de texto plano.

La codificación se detecta en este orden: la marca de orden de bytes (BOM),
UTF-8 estricto, UTF-16 o UTF-32 sin marca y, entre las latinas de un byte
(Windows-1252, DOS 850 y Mac), la que da un texto más verosímil.
Los párrafos se separan por líneas en blanco; si el archivo no tiene ninguna,
cada línea es un párrafo.
"""

import codecs
import re
import unicodedata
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
_LATINAS: tuple[str, ...] = ("cp1252", "cp850", "mac_roman")
_PLAUSIBLES: frozenset[str] = frozenset("áéíóúÁÉÍÓÚñÑüÜ¿¡«»ºª°€çÇàèòùâêôãõ")
_SIGNOS: frozenset[str] = frozenset("“”‘’–—…")
_IMPROBABLES: frozenset[str] = frozenset("¤¦¨¯±²³´µ¶¸¹¼½¾×÷ßÞþðÐ�ƒ†‡ˆ‰Š‹ŒŽ•˜™š›œžŸ∑∏π∫Ω√≈∆◊")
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
            texto = _decodificarSinMarca(datos)
    return texto.replace("\r\n", "\n").replace("\r", "\n")


def _verosimilitud(texto: str) -> int:
    """Cuánto parece castellano (o portugués, o inglés) bien decodificado un
    texto: suma por cada letra acentuada o signo propio y resta por cada
    carácter que solo aparece cuando la codificación es la equivocada."""
    puntos: int = 0
    for posicion, caracter in enumerate(texto):
        if caracter in _SIGNOS:
            entre_letras: bool = (
                0 < posicion < len(texto) - 1 and texto[posicion - 1].isalpha() and texto[posicion + 1].isalpha()
            )
            puntos += -3 if entre_letras else 1
        elif caracter in _PLAUSIBLES:
            puntos += 1
        elif (
            caracter in _IMPROBABLES
            or 0x2500 <= ord(caracter) <= 0x259F
            or (unicodedata.category(caracter) in ("Cc", "Co", "Cn") and caracter not in "\n\r\t\f")
        ):
            puntos -= 3
    return puntos


def _esNoLatino(texto: str) -> bool:
    """Verdadero si la mayoría de las letras del texto no son latinas."""
    letras: list[str] = [c for c in texto if c.isalpha()]
    no_latinas: int = sum(1 for c in letras if not unicodedata.name(c, "LATIN").startswith("LATIN"))
    return bool(letras) and no_latinas > len(letras) / 2


def _decodificarSinMarca(datos: bytes) -> str:
    """Decodifica un texto que no es UTF-8 ni tiene marca de orden.

    charset-normalizer reconoce bien UTF-16 y UTF-32 sin marca y los
    alfabetos no latinos, pero en un texto castellano corto suele elegir
    Windows-1250 y convertir la «ñ» en «ń». Entre las codificaciones latinas
    de un byte decide la verosimilitud del texto decodificado, con
    Windows-1252 si empatan.
    """
    mejor = from_bytes(datos).best()
    if mejor is not None and (mejor.encoding.startswith(("utf_16", "utf_32")) or _esNoLatino(str(mejor))):
        return str(mejor)
    candidatos: list[tuple[int, str]] = []
    for codificacion in _LATINAS:
        texto: str = datos.decode(codificacion, errors="replace")
        candidatos.append((_verosimilitud(texto), texto))
    puntos, texto = max(candidatos, key=lambda candidato: candidato[0])
    if puntos <= 0 and mejor is not None:
        return str(mejor)
    return texto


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

"""
Extracción de párrafos de un PDF con PyMuPDF.

Un PDF no tiene párrafos: tiene líneas sueltas en posiciones de la página.
El párrafo se reconstruye así:

1. Se leen las líneas horizontales de cada página y se funden las que
   comparten renglón (el «1.» de una lista y su texto, por ejemplo).
2. Se sacan los encabezados y los pies: las líneas de los márgenes de arriba
   y de abajo que se repiten en varias páginas (con los números cambiados por
   un comodín) y los números de página.
3. Las tablas con bordes se leen aparte, una fila por párrafo, solo en las
   páginas que tienen trazos (buscarlas es lento).
4. Las líneas se unen en párrafos; un párrafo nuevo empieza con un salto de
   tamaño de letra, una viñeta, un espacio vertical mayor que el interlineado,
   una sangría de primera línea o cuando la línea anterior terminó antes de
   tiempo (la primera palabra de la siguiente entraba en el renglón). Al unir
   dos líneas se deshace el corte con guion. Entre páginas y columnas, el
   párrafo sigue si el anterior no terminó en punto o si el nuevo empieza en
   minúscula.
5. Los títulos se reconocen por el tamaño de letra respecto del cuerpo, o por
   ser una línea corta toda en negrita.
"""

import math
import re
from collections import Counter
from pathlib import Path

import pymupdf

from docomp.modelo import SEPARADOR_CELDAS, Parrafo

if hasattr(pymupdf, "no_recommend_layout"):
    pymupdf.no_recommend_layout()
pymupdf.TOOLS.mupdf_display_errors(False)
if hasattr(pymupdf.TOOLS, "mupdf_display_warnings"):
    pymupdf.TOOLS.mupdf_display_warnings(False)

ZONA_MARGEN: float = 0.12
SEPARACION_MARGEN: float = 1.6
FRACCION_REPETICION: float = 0.25
MINIMO_TRAZOS_TABLA: int = 4
MAXIMO_COLUMNAS_TABLA: int = 15
MINIMO_LLENADO_TABLA: float = 0.3
TOLERANCIA_RENGLON: float = 2.0
TOLERANCIA_TAMAÑO: float = 0.6
SANGRIA_MINIMA: float = 6.0
FACTOR_SALTO: float = 1.25
VECINAS_BORDE: int = 6

_BANDERAS_TEXTO: int = (
    pymupdf.TEXTFLAGS_DICT
    & ~pymupdf.TEXT_PRESERVE_IMAGES
    & ~pymupdf.TEXT_PRESERVE_LIGATURES
)
_NEGRITA: int = 16
_VIÑETA: re.Pattern[str] = re.compile(r"^[\uf000-\uf0ff•▪◦‣●○■□➢►✓✔·]\s*")
_GUION_DE_LISTA: re.Pattern[str] = re.compile(r"^[-–—]\s+")
_MARCA_DE_LISTA: re.Pattern[str] = re.compile(
    r"^(?:[\uf000-\uf0ff•▪◦‣●○■□➢►✓✔·–—-]|\(?\d{1,3}(?:\.\d{1,3})*[.)]|\(?[a-zA-Z][.)]|\(?[ivxlcIVXLC]{1,6}[.)])(?:\s|$)"
)
_NUMERO_DE_PAGINA: re.Pattern[str] = re.compile(
    r"^\s*(?:p[áa]g(?:ina)?\.?\s*)?[-–—]?\s*(?:\d{1,4}|[ivxlcdm]{1,7})\s*[-–—]?"
    r"(?:\s*(?:de|of|/)\s*\d{1,4})?\s*$",
    re.IGNORECASE,
)
_FIN_DE_ORACION: re.Pattern[str] = re.compile(r"[.!?:;…][\"'”’»)\]]*$")


class _Linea:
    """
    Un renglón de texto de una página, o una fila de tabla.

    Interfaz pública:
    - texto, x0, y0, x1, y1: el texto y su rectángulo.
    - base: la altura de la línea de base, para medir el interlineado.
    - tamaño: el tamaño de letra dominante.
    - negrita: verdadero si todo el renglón está en negrita.
    - pagina: el número de página.
    - es_tabla: verdadero si es una fila de tabla.
    """
    __slots__ = ("texto", "x0", "y0", "x1", "y1", "base", "tamaño", "negrita", "pagina", "es_tabla")

    texto: str
    x0: float
    y0: float
    x1: float
    y1: float
    base: float
    tamaño: float
    negrita: bool
    pagina: int
    es_tabla: bool

    def __init__(
        self,
        texto: str,
        rectangulo: tuple[float, float, float, float],
        base: float,
        tamaño: float,
        negrita: bool,
        pagina: int,
        es_tabla: bool = False,
    ) -> None:
        self.texto = texto
        self.x0, self.y0, self.x1, self.y1 = rectangulo
        self.base = base
        self.tamaño = tamaño
        self.negrita = negrita
        self.pagina = pagina
        self.es_tabla = es_tabla


class _ParrafoEnArmado:
    """
    Un párrafo mientras se le van sumando líneas.

    Interfaz pública:
    - lineas: las líneas que lo forman.
    - ultima: el índice de su última línea en la lista de todas las líneas.
    - texto: el texto unido, con los cortes con guion deshechos.
    - agregar(linea, indice): suma una línea al final.
    """
    __slots__ = ("lineas", "ultima", "texto")

    lineas: list[_Linea]
    ultima: int
    texto: str

    def __init__(self, linea: _Linea, indice: int) -> None:
        self.lineas = [linea]
        self.ultima = indice
        self.texto = linea.texto if linea.es_tabla else _VIÑETA.sub("• ", linea.texto, count=1)

    def agregar(self, linea: _Linea, indice: int) -> None:
        self.lineas.append(linea)
        self.ultima = indice
        self.texto = _unirLineas(self.texto, linea.texto)


def extraerPdf(ruta: Path) -> list[Parrafo]:
    """Extrae los párrafos de un PDF.

    **Levanta:**
        :param ValueError: si el PDF está cifrado con contraseña.
    ---
    """
    with pymupdf.open(str(ruta)) as documento:
        if documento.needs_pass:
            raise ValueError("el PDF está protegido con contraseña")
        paginas: list[list[_Linea]] = []
        altos: list[float] = []
        for pagina in documento:
            paginas.append(_lineasDePagina(pagina))
            altos.append(pagina.rect.height)
    tamaño_cuerpo: float = _tamañoDelCuerpo([linea for pagina in paginas for linea in pagina])
    _quitarEncabezadosYPies(paginas, altos, tamaño_cuerpo)
    lineas: list[_Linea] = [linea for pagina in paginas for linea in pagina]
    if not lineas:
        return []
    interlineados: dict[float, float] = _interlineados(lineas)
    armados: list[_ParrafoEnArmado] = _armarParrafos(paginas, interlineados)
    return [_cerrarParrafo(armado, tamaño_cuerpo) for armado in armados if armado.texto.strip()]


def _lineasDePagina(pagina: pymupdf.Page) -> list[_Linea]:
    """Las líneas horizontales de una página en orden de lectura, con las
    tablas convertidas en una línea por fila."""
    numero: int = pagina.number
    tablas: list[tuple[pymupdf.Rect, list[str]]] = _tablasDePagina(pagina)
    lineas: list[_Linea] = []
    datos: dict = pagina.get_text("dict", flags=_BANDERAS_TEXTO)
    for bloque in datos["blocks"]:
        for linea in bloque.get("lines", ()):
            if abs(linea["dir"][1]) > 0.1 or linea["dir"][0] <= 0:
                continue
            nueva: _Linea | None = _lineaDeSpans(linea, numero)
            if nueva is None or _dentroDeTabla(nueva, tablas):
                continue
            anterior: _Linea | None = lineas[-1] if lineas else None
            if anterior is not None and _mismoRenglon(anterior, nueva):
                _fundir(anterior, nueva)
            else:
                lineas.append(nueva)
    for rectangulo, filas in tablas:
        posicion: int = next((k for k, l in enumerate(lineas) if l.y0 >= rectangulo.y0), len(lineas))
        for desplazamiento, fila in enumerate(filas):
            alto_fila: float = rectangulo.height / max(1, len(filas))
            y0: float = rectangulo.y0 + desplazamiento * alto_fila
            lineas.insert(
                posicion + desplazamiento,
                _Linea(fila, (rectangulo.x0, y0, rectangulo.x1, y0 + alto_fila), y0, 0.0, False, numero, True),
            )
    return lineas


def _lineaDeSpans(linea: dict, pagina: int) -> _Linea | None:
    """Arma una _Linea con los spans de una línea de PyMuPDF; None si está vacía."""
    spans: list[dict] = linea["spans"]
    texto: str = "".join(span["text"] for span in spans)
    if not texto.strip():
        return None
    peso_por_tamaño: Counter[float] = Counter()
    negrita: bool = True
    for span in spans:
        if span["text"].strip():
            peso_por_tamaño[round(span["size"], 1)] += len(span["text"].strip())
            negrita = negrita and bool(span["flags"] & _NEGRITA or "bold" in span["font"].lower())
    tamaño: float = peso_por_tamaño.most_common(1)[0][0]
    base: float = max(span["origin"][1] for span in spans)
    return _Linea(" ".join(texto.split()), tuple(linea["bbox"]), base, tamaño, negrita, pagina)


def _mismoRenglon(anterior: _Linea, nueva: _Linea) -> bool:
    """Verdadero si las dos líneas comparten renglón y la nueva sigue a la derecha."""
    return (
        not anterior.es_tabla
        and abs(anterior.base - nueva.base) <= TOLERANCIA_RENGLON
        and nueva.x0 >= anterior.x1 - 1.0
    )


def _fundir(anterior: _Linea, nueva: _Linea) -> None:
    """Suma la línea nueva al final de la anterior, en el mismo renglón."""
    anterior.texto = f"{anterior.texto} {nueva.texto}"
    anterior.x1 = max(anterior.x1, nueva.x1)
    anterior.y0 = min(anterior.y0, nueva.y0)
    anterior.y1 = max(anterior.y1, nueva.y1)
    if len(nueva.texto) > len(anterior.texto) / 2:
        anterior.tamaño = max(anterior.tamaño, nueva.tamaño)
    anterior.negrita = anterior.negrita and nueva.negrita


def _tablasDePagina(pagina: pymupdf.Page) -> list[tuple[pymupdf.Rect, list[str]]]:
    """Las tablas con bordes de la página, cada una con el texto de sus filas.

    Solo se buscan en las páginas con trazos, y se descartan las que parecen
    gráficos (muchas columnas o casi todas las celdas vacías).
    """
    if len(pagina.get_cdrawings()) < MINIMO_TRAZOS_TABLA:
        return []
    tablas: list[tuple[pymupdf.Rect, list[str]]] = []
    for tabla in pagina.find_tables().tables:
        celdas: list[list[str | None]] = tabla.extract()
        total: int = sum(len(fila) for fila in celdas)
        llenas: int = sum(1 for fila in celdas for celda in fila if celda and celda.strip())
        if len(celdas) < 2 or tabla.col_count < 2 or tabla.col_count > MAXIMO_COLUMNAS_TABLA:
            continue
        if total == 0 or llenas / total < MINIMO_LLENADO_TABLA:
            continue
        filas: list[str] = []
        for fila in celdas:
            textos: list[str] = [" ".join(celda.split()) for celda in fila if celda and celda.strip()]
            if textos:
                filas.append(SEPARADOR_CELDAS.join(textos))
        tablas.append((pymupdf.Rect(tabla.bbox), filas))
    return tablas


def _dentroDeTabla(linea: _Linea, tablas: list[tuple[pymupdf.Rect, list[str]]]) -> bool:
    """Verdadero si el centro de la línea cae dentro de una tabla."""
    centro_x: float = (linea.x0 + linea.x1) / 2
    centro_y: float = (linea.y0 + linea.y1) / 2
    return any(r.x0 <= centro_x <= r.x1 and r.y0 <= centro_y <= r.y1 for r, _ in tablas)


def _firma(texto: str) -> str:
    """El texto de una línea con los números cambiados por «#», para reconocer
    un encabezado o un pie que se repite con otro número de página."""
    return re.sub(r"\d+", "#", " ".join(texto.lower().split()))


def _zona(linea: _Linea, alto: float) -> str | None:
    """«arriba» o «abajo» si la línea está en el margen de la página."""
    centro: float = (linea.y0 + linea.y1) / 2
    if centro < alto * ZONA_MARGEN:
        return "arriba"
    if centro > alto * (1 - ZONA_MARGEN):
        return "abajo"
    return None


def _candidatasDeMargen(lineas: list[_Linea], alto: float) -> list[tuple[_Linea, str]]:
    """Las líneas de una página que pueden ser encabezado o pie, con su zona.

    Además de estar en el margen, tienen que estar apartadas del cuerpo: un
    encabezado o un pie deja más aire que el interlineado con el texto más
    cercano, mientras que el último renglón de un párrafo que llegó al margen
    está pegado al anterior.
    """
    zonas: list[str | None] = [None if l.es_tabla else _zona(l, alto) for l in lineas]
    cuerpo: list[_Linea] = [l for l, z in zip(lineas, zonas) if z is None]
    candidatas: list[tuple[_Linea, str]] = []
    for linea, zona in zip(lineas, zonas):
        if zona is None:
            continue
        if zona == "arriba":
            vecinas: list[float] = [c.base - linea.base for c in cuerpo if c.base > linea.base]
        else:
            vecinas = [linea.base - c.base for c in cuerpo if c.base < linea.base]
        if not vecinas or min(vecinas) > SEPARACION_MARGEN * max(linea.tamaño, 1.0):
            candidatas.append((linea, zona))
    return candidatas


def _quitarEncabezadosYPies(paginas: list[list[_Linea]], altos: list[float], tamaño_cuerpo: float) -> None:
    """Saca de cada página los encabezados y los pies: las líneas de margen,
    apartadas del cuerpo, que se repiten en varias páginas (con los números
    cambiados por un comodín, al menos una letra y una letra no más grande que
    la del cuerpo, para no llevarse los títulos de capítulo que abren página)
    o que son un número de página.

    **Postcondiciones:**
    - Modifica `paginas` en el lugar.
    ---
    """
    cantidad: int = len(paginas)
    if cantidad < 2:
        return
    candidatas: list[list[tuple[_Linea, str]]] = [
        _candidatasDeMargen(lineas, alto) for lineas, alto in zip(paginas, altos)
    ]
    conteo: Counter[tuple[str, str]] = Counter()
    for de_la_pagina in candidatas:
        conteo.update({(zona, _firma(linea.texto)) for linea, zona in de_la_pagina})
    minimo: int = max(2, min(4, math.ceil(cantidad * FRACCION_REPETICION)))
    for numero, de_la_pagina in enumerate(candidatas):
        quitar: set[int] = set()
        for linea, zona in de_la_pagina:
            firma: str = _firma(linea.texto)
            repetida: bool = (
                conteo[(zona, firma)] >= minimo
                and any(c.isalpha() for c in firma)
                and linea.tamaño <= tamaño_cuerpo + TOLERANCIA_TAMAÑO
            )
            if repetida or _NUMERO_DE_PAGINA.match(linea.texto):
                quitar.add(id(linea))
        if quitar:
            paginas[numero] = [linea for linea in paginas[numero] if id(linea) not in quitar]


def _tamañoDelCuerpo(lineas: list[_Linea]) -> float:
    """El tamaño de letra del cuerpo: el más usado, pesado por caracteres."""
    peso: Counter[float] = Counter()
    for linea in lineas:
        if not linea.es_tabla:
            peso[linea.tamaño] += len(linea.texto)
    return peso.most_common(1)[0][0] if peso else 10.0


def _interlineados(lineas: list[_Linea]) -> dict[float, float]:
    """El interlineado más común de cada tamaño de letra, medido entre líneas
    de base consecutivas de la misma página."""
    medidas: dict[float, Counter[float]] = {}
    for anterior, linea in zip(lineas, lineas[1:]):
        if anterior.pagina != linea.pagina or anterior.es_tabla or linea.es_tabla:
            continue
        if abs(anterior.tamaño - linea.tamaño) > TOLERANCIA_TAMAÑO:
            continue
        distancia: float = linea.base - anterior.base
        if 0.8 * linea.tamaño <= distancia <= 2.5 * linea.tamaño:
            medidas.setdefault(linea.tamaño, Counter())[round(distancia * 2) / 2] += 1
    return {tamaño: conteo.most_common(1)[0][0] for tamaño, conteo in medidas.items()}


def _bordeDerecho(lineas: list[_Linea], indice: int) -> float:
    """El margen derecho del texto alrededor de una línea: el percentil 75 del
    final de las líneas vecinas de la misma página que se le superponen en
    horizontal (así sirve también con columnas)."""
    linea: _Linea = lineas[indice]
    finales: list[float] = []
    for vecina in lineas[max(0, indice - VECINAS_BORDE): indice + VECINAS_BORDE + 1]:
        if vecina.pagina == linea.pagina and not vecina.es_tabla and vecina.x0 < linea.x1 and vecina.x1 > linea.x0:
            finales.append(vecina.x1)
    finales.sort()
    return finales[min(len(finales) - 1, int(len(finales) * 0.75))]


def _terminoAntes(lineas: list[_Linea], indice: int, siguiente: _Linea) -> bool:
    """Verdadero si la línea `indice` terminó antes del margen aunque la
    primera palabra de la línea siguiente entraba en el renglón: es el final
    de un párrafo."""
    primera_palabra: str = siguiente.texto.split(" ", 1)[0]
    ancho_letra: float = (siguiente.x1 - siguiente.x0) / max(1, len(siguiente.texto))
    necesario: float = ancho_letra * (len(primera_palabra) + 1)
    return _bordeDerecho(lineas, indice) - lineas[indice].x1 > necesario


def _armarParrafos(paginas: list[list[_Linea]], interlineados: dict[float, float]) -> list[_ParrafoEnArmado]:
    """Une las líneas de todas las páginas en párrafos.

    Cuando un párrafo sigue en la página siguiente después de las notas al pie,
    las notas pasan a ir después del párrafo completo.
    """
    lineas: list[_Linea] = [linea for pagina in paginas for linea in pagina]
    armados: list[_ParrafoEnArmado] = []
    notas_pendientes: list[_ParrafoEnArmado] = []
    for indice, linea in enumerate(lineas):
        if armados and _continuaParrafo(lineas, indice, armados[-1], interlineados):
            armados[-1].agregar(linea, indice)
            continue
        posicion: int | None = _parrafoInterrumpido(lineas, indice, armados) if armados else None
        if posicion is not None:
            notas_pendientes.extend(armados[posicion + 1:])
            del armados[posicion + 1:]
            armados[-1].agregar(linea, indice)
            continue
        armados.extend(notas_pendientes)
        notas_pendientes.clear()
        armados.append(_ParrafoEnArmado(linea, indice))
    armados.extend(notas_pendientes)
    return armados


def _parrafoInterrumpido(
    lineas: list[_Linea],
    indice: int,
    armados: list[_ParrafoEnArmado],
) -> int | None:
    """La posición del párrafo que la primera línea de una página continúa,
    cuando entre los dos quedaron las notas al pie de la página anterior (en
    letra más chica); None si no hay tal párrafo."""
    linea: _Linea = lineas[indice]
    if linea.pagina == lineas[indice - 1].pagina or linea.es_tabla or _empiezaConMarca(linea.texto):
        return None
    posicion: int = len(armados) - 1
    while posicion > 0 and armados[posicion].lineas[0].tamaño < linea.tamaño - TOLERANCIA_TAMAÑO:
        posicion -= 1
    candidato: _ParrafoEnArmado = armados[posicion]
    if posicion == len(armados) - 1 or candidato.lineas[0].es_tabla:
        return None
    if abs(candidato.lineas[-1].tamaño - linea.tamaño) > TOLERANCIA_TAMAÑO:
        return None
    if _terminoAntes(lineas, candidato.ultima, linea):
        return None
    if _FIN_DE_ORACION.search(candidato.texto) and not linea.texto[:1].islower():
        return None
    return posicion


def _empiezaConMarca(texto: str) -> bool:
    """Verdadero si el texto empieza con una viñeta o un guion de lista."""
    return bool(_VIÑETA.match(texto) or _GUION_DE_LISTA.match(texto))


def _continuaParrafo(
    lineas: list[_Linea],
    indice: int,
    actual: _ParrafoEnArmado,
    interlineados: dict[float, float],
) -> bool:
    """Decide si la línea `indice` sigue el párrafo en armado o abre uno nuevo."""
    linea: _Linea = lineas[indice]
    anterior: _Linea = lineas[indice - 1]
    if linea.es_tabla or anterior.es_tabla:
        return False
    if abs(linea.tamaño - anterior.tamaño) > TOLERANCIA_TAMAÑO:
        return False
    if _empiezaConMarca(linea.texto):
        return False
    if _terminoAntes(lineas, indice - 1, linea):
        return False
    if linea.pagina != anterior.pagina or linea.base <= anterior.base:
        return not _FIN_DE_ORACION.search(actual.texto) or linea.texto[:1].islower()
    paso: float = interlineados.get(linea.tamaño, linea.tamaño * 1.2)
    if linea.base - anterior.base > max(paso * FACTOR_SALTO, paso + 1.5):
        return False
    if _MARCA_DE_LISTA.match(linea.texto) and linea.x0 < anterior.x0 - TOLERANCIA_RENGLON:
        return False
    if _MARCA_DE_LISTA.match(actual.lineas[0].texto):
        return True
    return not (linea.x0 > anterior.x0 + SANGRIA_MINIMA and _esSangriaDePrimeraLinea(lineas, indice))


def _esSangriaDePrimeraLinea(lineas: list[_Linea], indice: int) -> bool:
    """Verdadero si la línea `indice`, más adentro que la anterior, es la
    primera de un párrafo con sangría: la que le sigue vuelve al margen. Una
    sangría francesa (la de una viñeta o una bibliografía) sigue adentro."""
    linea: _Linea = lineas[indice]
    if indice + 1 >= len(lineas):
        return True
    siguiente: _Linea = lineas[indice + 1]
    if siguiente.pagina != linea.pagina or siguiente.es_tabla:
        return True
    return siguiente.x0 < linea.x0 - SANGRIA_MINIMA


def _unirLineas(texto: str, siguiente: str) -> str:
    """Une el texto de un párrafo con la línea siguiente, deshaciendo el corte
    con guion de una palabra partida al final del renglón.

    El guion se conserva, y las líneas se pegan sin espacio, cuando corta una
    palabra compuesta que ya tiene otro guion («Uso-de-la-») o una dirección
    web cortada en un separador («…/guias/»): ahí el guion o la barra son del
    texto y no del corte.
    """
    if texto.endswith("­"):
        return texto[:-1] + siguiente
    ultima_palabra: str = texto.rsplit(" ", 1)[-1]
    if "/" in ultima_palabra and ultima_palabra[-1] in "/-_=&?#.":
        return texto + siguiente
    if texto.endswith("-") and len(texto) >= 2 and texto[-2].isalnum():
        es_silaba: bool = texto[-2].isalpha() and siguiente[:1].islower() and "-" not in ultima_palabra[:-1]
        return texto[:-1] + siguiente if es_silaba else texto + siguiente
    return f"{texto} {siguiente}"


def _cerrarParrafo(armado: _ParrafoEnArmado, tamaño_cuerpo: float) -> Parrafo:
    """Convierte un párrafo armado en un Parrafo, con su nivel de título."""
    primera: _Linea = armado.lineas[0]
    texto: str = " ".join(armado.texto.split())
    if primera.es_tabla:
        return Parrafo(texto, es_tabla=True)
    proporcion: float = primera.tamaño / tamaño_cuerpo if tamaño_cuerpo else 1.0
    nivel: int = 0
    if proporcion >= 1.5:
        nivel = 1
    elif proporcion >= 1.25:
        nivel = 2
    elif proporcion >= 1.1:
        nivel = 3
    elif (
        all(linea.negrita for linea in armado.lineas)
        and len(armado.lineas) <= 2
        and len(texto) < 100
        and not re.search(r"[.,;]$", texto)
    ):
        nivel = 4
    return Parrafo(texto, nivel=nivel)

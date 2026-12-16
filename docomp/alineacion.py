"""
Alineación de dos documentos por párrafos y diff por palabras.

Primero se emparejan los párrafos iguales (con el texto normalizado). En cada
tramo que queda entre dos iguales, los párrafos parecidos se emparejan como
cambiados y el resto queda como borrado (solo a la izquierda) o agregado (solo
a la derecha). Un párrafo borrado cuyo texto aparece agregado en otro lugar se
marca como movido.
"""

import re
import unicodedata
from bisect import bisect_left
from difflib import SequenceMatcher

from docomp.modelo import Fila, Parrafo, Segmento, TipoFila

UMBRAL_PARECIDO: float = 0.5
VENTANA: int = 12
LIMITE_PARES_COMPLETO: int = 2500
LARGO_CORTO: int = 40
LARGO_MINIMO_MOVIDO: int = 20

_EQUIVALENCIAS: dict[int, str] = str.maketrans({
    "“": '"', "”": '"', "„": '"', "«": '"', "»": '"', "‟": '"',
    "‘": "'", "’": "'", "‚": "'", "‛": "'", "´": "'", "`": "'",
    "–": "-", "—": "-", "‐": "-", "‑": "-", "−": "-",
    "­": "", "​": "", "‌": "", "‍": "", "﻿": "",
})
_VIÑETA: re.Pattern[str] = re.compile(r"^[•·▪◦‣●○■□➢►✓✔]\s*")
_ENUMERADOR: re.Pattern[str] = re.compile(
    r"^(?:\(?\d{1,3}(?:\.\d{1,3})*[.)º°]?|\(?[a-zA-Z][.)]|\(?[ivxlcIVXLC]{1,6}[.)])\s+"
)
_TOKEN: re.Pattern[str] = re.compile(r"\w+\s*|[^\w\s]\s*|\s+")


def normalizar(texto: str) -> str:
    """Normaliza un texto para compararlo: Unicode NFKC, comillas y guiones
    unificados y espacios colapsados."""
    return " ".join(unicodedata.normalize("NFKC", texto).translate(_EQUIVALENCIAS).split())


def _claveTipo(texto: str) -> str:
    """La clave que decide si dos párrafos son iguales: el texto normalizado
    sin la viñeta inicial, que es formato y no contenido."""
    return _VIÑETA.sub("", normalizar(texto))


def _claveEmparejamiento(texto: str) -> str:
    """La clave que empareja párrafos iguales: además de la viñeta, sin el
    número o la letra de lista, para que un ítem renumerado siga siendo el
    mismo párrafo."""
    return _ENUMERADOR.sub("", _claveTipo(texto))


def _palabras(texto: str) -> list[str]:
    """Las palabras y signos normalizados de un texto, sin los espacios."""
    return [token.strip() for token in _TOKEN.findall(normalizar(texto)) if not token.isspace()]


def alinear(izquierda: list[Parrafo], derecha: list[Parrafo]) -> list[Fila]:
    """Alinea los párrafos del original (izquierda) con los del nuevo (derecha).

    **Retorna:**
        :param list[Fila]: las filas en orden de lectura; cada párrafo de cada
        lado aparece exactamente una vez y en su orden original.
    ---
    """
    claves_izquierda: list[str] = [_claveEmparejamiento(p.texto) for p in izquierda]
    claves_derecha: list[str] = [_claveEmparejamiento(p.texto) for p in derecha]
    comparador = SequenceMatcher(None, claves_izquierda, claves_derecha, autojunk=False)
    filas: list[Fila] = []
    for etiqueta, a1, a2, b1, b2 in comparador.get_opcodes():
        if etiqueta == "equal":
            for desplazamiento in range(a2 - a1):
                filas.append(_filaDePar(izquierda[a1 + desplazamiento], derecha[b1 + desplazamiento]))
        else:
            filas.extend(_alinearTramo(izquierda[a1:a2], derecha[b1:b2]))
    _marcarMovidos(filas)
    return filas


def bloquesDeCambio(filas: list[Fila]) -> list[tuple[int, int]]:
    """Agrupa las filas distintas de IGUAL en bloques consecutivos.

    **Retorna:**
        :param list[tuple[int, int]]: para cada bloque, el índice de su primera
        fila y el de la fila siguiente a la última.
    ---
    """
    bloques: list[tuple[int, int]] = []
    inicio: int | None = None
    for indice, fila in enumerate(filas):
        if fila.tipo is TipoFila.IGUAL:
            if inicio is not None:
                bloques.append((inicio, indice))
                inicio = None
        elif inicio is None:
            inicio = indice
    if inicio is not None:
        bloques.append((inicio, len(filas)))
    return bloques


def _filaDePar(parrafo_izquierda: Parrafo, parrafo_derecha: Parrafo) -> Fila:
    """La fila de dos párrafos emparejados: igual si su texto coincide y
    cambiado, con el diff por palabras, si no."""
    if _claveTipo(parrafo_izquierda.texto) == _claveTipo(parrafo_derecha.texto):
        return Fila(TipoFila.IGUAL, parrafo_izquierda, parrafo_derecha)
    segmentos: list[Segmento] = diferenciasPorPalabras(parrafo_izquierda.texto, parrafo_derecha.texto)
    return Fila(TipoFila.CAMBIADO, parrafo_izquierda, parrafo_derecha, segmentos)


def _parecido(comparador: SequenceMatcher, texto_a: str, texto_b: str) -> float:
    """La similitud entre dos párrafos, de 0 a 1, o 0 si no supera el umbral.

    El comparador ya tiene cargadas las palabras de los dos párrafos; las cotas
    rápidas descartan los pares que no pueden superar el umbral sin calcular
    la similitud completa. Los párrafos cortos se comparan por caracteres,
    porque una palabra cambiada en un título de tres palabras pesa demasiado.
    """
    if len(texto_a) < LARGO_CORTO and len(texto_b) < LARGO_CORTO:
        return max(comparador.ratio(), SequenceMatcher(None, texto_a, texto_b, autojunk=False).ratio())
    if comparador.real_quick_ratio() <= UMBRAL_PARECIDO or comparador.quick_ratio() <= UMBRAL_PARECIDO:
        return 0.0
    return comparador.ratio()


def _candidatos(cantidad_izquierda: int, cantidad_derecha: int, indice_derecha: int) -> range | set[int]:
    """Los índices de la izquierda contra los que se compara un párrafo de la
    derecha dentro de un tramo.

    En un tramo chico se comparan todos los pares. En uno grande, la búsqueda
    se acota a tres ventanas: alineada con el principio del tramo, alineada
    con el final y en la diagonal proporcional. Así se encuentran los cambios
    que siguen o preceden a un bloque grande borrado o agregado sin comparar
    cada párrafo contra todos.
    """
    if cantidad_izquierda * cantidad_derecha <= LIMITE_PARES_COMPLETO:
        return range(cantidad_izquierda)
    centros: tuple[int, int, int] = (
        indice_derecha,
        cantidad_izquierda - (cantidad_derecha - indice_derecha),
        round(indice_derecha * cantidad_izquierda / cantidad_derecha),
    )
    indices: set[int] = set()
    for centro in centros:
        indices.update(range(max(0, centro - VENTANA), min(cantidad_izquierda, centro + VENTANA + 1)))
    return indices


def _alinearTramo(izquierda: list[Parrafo], derecha: list[Parrafo]) -> list[Fila]:
    """Alinea un tramo sin párrafos iguales: empareja los parecidos de mayor a
    menor similitud, respetando el orden de los dos lados, y deja el resto
    como borrado o agregado (primero los borrados, después los agregados)."""
    if not izquierda or not derecha:
        return (
            [Fila(TipoFila.BORRADO, p, None) for p in izquierda]
            + [Fila(TipoFila.AGREGADO, None, p) for p in derecha]
        )
    palabras_izquierda: list[list[str]] = [_palabras(p.texto) for p in izquierda]
    comparador = SequenceMatcher(None, autojunk=False)
    candidatos: list[tuple[float, int, int]] = []
    for j, parrafo in enumerate(derecha):
        comparador.set_seq2(_palabras(parrafo.texto))
        for i in _candidatos(len(izquierda), len(derecha), j):
            comparador.set_seq1(palabras_izquierda[i])
            similitud: float = _parecido(comparador, izquierda[i].texto, parrafo.texto)
            if similitud > UMBRAL_PARECIDO:
                candidatos.append((similitud, i, j))
    candidatos.sort(key=lambda candidato: (-candidato[0], candidato[1], candidato[2]))

    pares_i: list[int] = []
    pares_j: list[int] = []
    for _, i, j in candidatos:
        posicion: int = bisect_left(pares_i, i)
        if posicion < len(pares_i) and pares_i[posicion] == i:
            continue
        if posicion > 0 and pares_j[posicion - 1] >= j:
            continue
        if posicion < len(pares_j) and pares_j[posicion] <= j:
            continue
        pares_i.insert(posicion, i)
        pares_j.insert(posicion, j)

    filas: list[Fila] = []
    siguiente_i: int = 0
    siguiente_j: int = 0
    for i, j in zip(pares_i + [len(izquierda)], pares_j + [len(derecha)]):
        filas.extend(Fila(TipoFila.BORRADO, p, None) for p in izquierda[siguiente_i:i])
        filas.extend(Fila(TipoFila.AGREGADO, None, p) for p in derecha[siguiente_j:j])
        if i < len(izquierda):
            filas.append(_filaDePar(izquierda[i], derecha[j]))
        siguiente_i, siguiente_j = i + 1, j + 1
    return filas


def _marcarMovidos(filas: list[Fila]) -> None:
    """Marca como movidos los pares de un párrafo borrado y uno agregado con el
    mismo texto, en el orden en que aparecen.

    **Postcondiciones:**
    - En cada par, `movido` de cada fila apunta a la otra.
    ---
    """
    borrados: dict[str, list[int]] = {}
    for indice, fila in enumerate(filas):
        if fila.tipo is TipoFila.BORRADO and fila.izquierda is not None:
            clave: str = _claveEmparejamiento(fila.izquierda.texto)
            if len(clave) >= LARGO_MINIMO_MOVIDO:
                borrados.setdefault(clave, []).append(indice)
    if not borrados:
        return
    for indice, fila in enumerate(filas):
        if fila.tipo is TipoFila.AGREGADO and fila.derecha is not None:
            pendientes: list[int] | None = borrados.get(_claveEmparejamiento(fila.derecha.texto))
            if pendientes:
                origen: int = pendientes.pop(0)
                filas[origen].movido = indice
                fila.movido = origen


def diferenciasPorPalabras(texto_izquierda: str, texto_derecha: str) -> list[Segmento]:
    """El diff por palabras entre dos textos.

    Las palabras se comparan normalizadas, pero los segmentos llevan el texto
    original de cada lado. Las coincidencias de una sola palabra corta entre
    dos cambios se absorben en el cambio, para que una oración reescrita no se
    lea como un rompecabezas de «de» y «la».

    **Retorna:**
        :param list[Segmento]: los segmentos en orden; concatenando los "=" y
        los "-" se obtiene el texto de la izquierda, y con los "=" (su
        texto_derecha, si lo tienen) y los "+", el de la derecha.
    ---
    """
    tokens_izquierda: list[str] = _TOKEN.findall(texto_izquierda)
    tokens_derecha: list[str] = _TOKEN.findall(texto_derecha)
    claves_izquierda: list[str] = [normalizar(t) for t in tokens_izquierda]
    claves_derecha: list[str] = [normalizar(t) for t in tokens_derecha]
    comparador = SequenceMatcher(None, claves_izquierda, claves_derecha, autojunk=False)
    operaciones: list[list] = [list(op) for op in comparador.get_opcodes()]
    operaciones = _absorberCoincidenciasCortas(operaciones, claves_izquierda)

    segmentos: list[Segmento] = []
    for etiqueta, a1, a2, b1, b2 in operaciones:
        izquierda: str = "".join(tokens_izquierda[a1:a2])
        derecha: str = "".join(tokens_derecha[b1:b2])
        if etiqueta == "equal":
            segmentos.append(Segmento("=", izquierda, derecha if derecha != izquierda else None))
            continue
        if izquierda:
            segmentos.append(Segmento("-", izquierda))
        if derecha:
            segmentos.append(Segmento("+", derecha))
    return segmentos


def _absorberCoincidenciasCortas(operaciones: list[list], claves: list[str]) -> list[list]:
    """Funde en un solo cambio los cambios separados por una coincidencia de
    una palabra de hasta tres letras o un signo."""
    resultado: list[list] = []
    for indice, operacion in enumerate(operaciones):
        etiqueta, a1, a2, b1, b2 = operacion
        es_puente: bool = (
            etiqueta == "equal"
            and 0 < indice < len(operaciones) - 1
            and a2 - a1 == 1
            and len(claves[a1]) <= 3
        )
        if es_puente or etiqueta != "equal":
            if resultado and resultado[-1][0] != "equal":
                resultado[-1][2] = a2
                resultado[-1][4] = b2
            else:
                resultado.append(["replace", a1, a2, b1, b2])
            continue
        resultado.append(operacion)
    return resultado

"""
Extracción de párrafos de un documento de Word (.docx) con python-docx.

Recorre el cuerpo en orden: los párrafos y las tablas, que dan un párrafo por
fila con las celdas unidas por SEPARADOR_CELDAS. El texto se lee del XML para
tomar el documento con los cambios controlados aceptados: entra lo insertado y
no entra lo borrado. Los ítems de una lista con viñetas llevan «• » al
principio; la numeración automática no se reproduce. Quedan afuera los
encabezados, los pies, las notas y los cuadros de texto flotantes.
"""

import re
from pathlib import Path

import docx
from docx.document import Document
from docx.oxml.ns import qn
from docx.styles.style import BaseStyle
from lxml.etree import _Element

from docomp.modelo import SEPARADOR_CELDAS, Parrafo

_P: str = qn("w:p")
_TBL: str = qn("w:tbl")
_TR: str = qn("w:tr")
_TC: str = qn("w:tc")
_SDT: str = qn("w:sdt")
_SDT_CONTENIDO: str = qn("w:sdtContent")
_T: str = qn("w:t")
_TAB: str = qn("w:tab")
_BR: str = qn("w:br")
_CR: str = qn("w:cr")
_GUION_DURO: str = qn("w:noBreakHyphen")
_PPR: str = qn("w:pPr")
_ESTILO_P: str = qn("w:pStyle")
_NIVEL_ESQUEMA: str = qn("w:outlineLvl")
_NUMERACION: str = qn("w:numPr")
_ID_NUMERACION: str = qn("w:numId")
_NIVEL_LISTA: str = qn("w:ilvl")
_VAL: str = qn("w:val")
_EXCLUIDOS: frozenset[str] = frozenset({qn("w:del"), qn("w:moveFrom"), qn("w:txbxContent")})
_NIVEL_EN_NOMBRE: re.Pattern[str] = re.compile(r"(?:heading|t[ií]tulo|encabezado)\s*(\d)", re.IGNORECASE)
_MAXIMO_HERENCIA: int = 10


def extraerWord(ruta: Path) -> list[Parrafo]:
    """Extrae los párrafos y las filas de tabla de un .docx, en orden."""
    return _LectorWord(docx.Document(str(ruta))).leer()


def _entero(elemento: _Element | None, predeterminado: int) -> int:
    """El atributo w:val de un elemento como entero, o el predeterminado."""
    if elemento is None:
        return predeterminado
    valor: str = elemento.get(_VAL, "")
    return int(valor) if valor.lstrip("-").isdigit() else predeterminado


class _LectorWord:
    """
    Lee un documento de Word ya abierto.

    Interfaz pública:
    - leer() -> list[Parrafo]: los párrafos y las filas de tabla, en orden.

    Herramientas internas: el nivel de título y la numeración de cada estilo
    (con su herencia) y el formato de cada nivel de cada lista numerada.
    """
    __slots__ = ("__documento", "__niveles", "__listas_de_estilo", "__formatos")

    __documento: Document
    __niveles: dict[str, int]
    __listas_de_estilo: dict[str, tuple[int, int]]
    __formatos: dict[int, dict[int, str]]

    def __init__(self, documento: Document) -> None:
        self.__documento = documento
        self.__niveles = {}
        self.__listas_de_estilo = {}
        for estilo in documento.styles:
            if not estilo.style_id:
                continue
            nivel: int = self.__nivelDeEstilo(estilo)
            if nivel:
                self.__niveles[estilo.style_id] = nivel
            lista: tuple[int, int] | None = self.__listaDeEstilo(estilo)
            if lista is not None:
                self.__listas_de_estilo[estilo.style_id] = lista
        self.__formatos = self.__formatosDeListas()

    def leer(self) -> list[Parrafo]:
        parrafos: list[Parrafo] = []
        self.__recorrer(self.__documento.element.body, parrafos)
        return parrafos

    @staticmethod
    def __nivelDeEstilo(estilo: BaseStyle | None) -> int:
        """El nivel de título de un estilo: por su nombre («Heading 2»,
        «Título 2», «Title») o por su nivel de esquema, propio o heredado."""
        for _ in range(_MAXIMO_HERENCIA):
            if estilo is None:
                break
            nombre: str = (estilo.name or "").strip()
            coincidencia = _NIVEL_EN_NOMBRE.search(nombre)
            if coincidencia:
                return min(int(coincidencia.group(1)) or 1, 6)
            if nombre.lower() in ("title", "título", "titulo"):
                return 1
            if nombre.lower() in ("subtitle", "subtítulo", "subtitulo"):
                return 2
            propiedades = estilo.element.find(_PPR)
            if propiedades is not None:
                esquema: int = _entero(propiedades.find(_NIVEL_ESQUEMA), 9)
                if esquema < 9:
                    return min(esquema + 1, 6)
            estilo = getattr(estilo, "base_style", None)
        return 0

    @staticmethod
    def __listaDeEstilo(estilo: BaseStyle | None) -> tuple[int, int] | None:
        """La lista (id de numeración y nivel) que un estilo aplica, propia o heredada."""
        for _ in range(_MAXIMO_HERENCIA):
            if estilo is None:
                break
            propiedades = estilo.element.find(_PPR)
            numeracion = propiedades.find(_NUMERACION) if propiedades is not None else None
            if numeracion is not None:
                return _entero(numeracion.find(_ID_NUMERACION), 0), _entero(numeracion.find(_NIVEL_LISTA), 0)
            estilo = getattr(estilo, "base_style", None)
        return None

    def __formatosDeListas(self) -> dict[int, dict[int, str]]:
        """El formato («bullet», «decimal»…) de cada nivel de cada lista, por id de numeración."""
        try:
            numeracion: _Element = self.__documento.part.numbering_part.element
        except (KeyError, NotImplementedError):
            return {}
        abstractas: dict[int, dict[int, str]] = {}
        for abstracta in numeracion.iterchildren(qn("w:abstractNum")):
            niveles: dict[int, str] = {}
            for nivel in abstracta.iterchildren(qn("w:lvl")):
                formato = nivel.find(qn("w:numFmt"))
                niveles[int(nivel.get(qn("w:ilvl"), "0"))] = formato.get(_VAL, "") if formato is not None else ""
            abstractas[int(abstracta.get(qn("w:abstractNumId"), "-1"))] = niveles
        formatos: dict[int, dict[int, str]] = {}
        for lista in numeracion.iterchildren(qn("w:num")):
            abstracta = lista.find(qn("w:abstractNumId"))
            formatos[int(lista.get(qn("w:numId"), "-1"))] = abstractas.get(_entero(abstracta, -1), {})
        return formatos

    def __recorrer(self, contenedor: _Element, parrafos: list[Parrafo]) -> None:
        """Agrega los párrafos y las filas de tabla de un contenedor del
        cuerpo, entrando en los controles de contenido."""
        for elemento in contenedor.iterchildren():
            if elemento.tag == _P:
                texto: str = _textoDeParrafo(elemento)
                if texto:
                    if self.__esViñeta(elemento):
                        texto = f"• {texto}"
                    parrafos.append(Parrafo(texto, nivel=self.__nivelDeParrafo(elemento)))
            elif elemento.tag == _TBL:
                _agregarTabla(elemento, parrafos)
            elif elemento.tag == _SDT:
                contenido = elemento.find(_SDT_CONTENIDO)
                if contenido is not None:
                    self.__recorrer(contenido, parrafos)

    def __nivelDeParrafo(self, parrafo: _Element) -> int:
        """El nivel de título de un párrafo: el de su nivel de esquema propio o
        el de su estilo; 0 si no es un título."""
        propiedades = parrafo.find(_PPR)
        if propiedades is None:
            return 0
        esquema: int = _entero(propiedades.find(_NIVEL_ESQUEMA), 9)
        if esquema < 9:
            return min(esquema + 1, 6)
        estilo = propiedades.find(_ESTILO_P)
        return self.__niveles.get(estilo.get(_VAL, ""), 0) if estilo is not None else 0

    def __esViñeta(self, parrafo: _Element) -> bool:
        """Verdadero si el párrafo es un ítem de una lista con viñetas."""
        propiedades = parrafo.find(_PPR)
        if propiedades is None:
            return False
        lista: tuple[int, int] | None = None
        numeracion = propiedades.find(_NUMERACION)
        if numeracion is not None:
            lista = (_entero(numeracion.find(_ID_NUMERACION), 0), _entero(numeracion.find(_NIVEL_LISTA), 0))
        else:
            estilo = propiedades.find(_ESTILO_P)
            if estilo is not None:
                lista = self.__listas_de_estilo.get(estilo.get(_VAL, ""))
        if lista is None or lista[0] == 0:
            return False
        return self.__formatos.get(lista[0], {}).get(lista[1]) == "bullet"


def _agregarTabla(tabla: _Element, parrafos: list[Parrafo]) -> None:
    """Agrega una fila de tabla por párrafo; las celdas vacías no cuentan."""
    for fila in tabla.iterchildren(_TR):
        celdas: list[str] = []
        for celda in fila.iterchildren(_TC):
            texto: str = " ".join(t for t in (_textoDeParrafo(p) for p in celda.iter(_P)) if t)
            if texto:
                celdas.append(texto)
        if celdas:
            parrafos.append(Parrafo(SEPARADOR_CELDAS.join(celdas), es_tabla=True))


def _textoDeParrafo(parrafo: _Element) -> str:
    """El texto visible de un párrafo, con los espacios colapsados."""
    partes: list[str] = []
    for nodo in parrafo.iter(_T, _TAB, _BR, _CR, _GUION_DURO):
        if _estaExcluido(nodo, parrafo):
            continue
        if nodo.tag == _T:
            partes.append(nodo.text or "")
        elif nodo.tag == _GUION_DURO:
            partes.append("-")
        else:
            partes.append(" ")
    return " ".join("".join(partes).split())


def _estaExcluido(nodo: _Element, parrafo: _Element) -> bool:
    """Verdadero si el nodo está dentro de algo borrado, movido de lugar o de
    un cuadro de texto."""
    padre = nodo.getparent()
    while padre is not None and padre is not parrafo:
        if padre.tag in _EXCLUIDOS:
            return True
        padre = padre.getparent()
    return False

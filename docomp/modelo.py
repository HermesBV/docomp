"""Modelo de datos de docomp: los párrafos extraídos y las filas de la comparación."""

from enum import StrEnum

SEPARADOR_CELDAS: str = " │ "


class Parrafo:
    """
    Un párrafo extraído de un documento, ya con los espacios colapsados.

    Interfaz pública:
    - texto: el texto del párrafo; en una fila de tabla, las celdas van unidas
      con SEPARADOR_CELDAS.
    - nivel: 0 para un párrafo común; de 1 a 6 para un título de ese nivel.
    - es_tabla: verdadero si el párrafo es una fila de tabla.
    """
    __slots__ = ("texto", "nivel", "es_tabla")

    texto: str
    nivel: int
    es_tabla: bool

    def __init__(self, texto: str, nivel: int = 0, es_tabla: bool = False) -> None:
        self.texto = texto
        self.nivel = nivel
        self.es_tabla = es_tabla

    def __repr__(self) -> str:
        marca: str = f" nivel={self.nivel}" if self.nivel else ""
        marca += " tabla" if self.es_tabla else ""
        return f"Parrafo({self.texto!r}{marca})"


class TipoFila(StrEnum):
    """El tipo de una fila de la comparación."""
    IGUAL = "igual"
    CAMBIADO = "cambiado"
    BORRADO = "borrado"
    AGREGADO = "agregado"


class Segmento:
    """
    Un tramo del diff por palabras de un párrafo cambiado.

    Interfaz pública:
    - operacion: "=" (en los dos lados), "-" (solo a la izquierda, borrado)
      o "+" (solo a la derecha, agregado).
    - texto: el texto del tramo; en "=", el de la izquierda.
    - texto_derecha: en "=", el texto de la derecha si difiere del de la
      izquierda (por comillas o espacios); si no, None.
    """
    __slots__ = ("operacion", "texto", "texto_derecha")

    operacion: str
    texto: str
    texto_derecha: str | None

    def __init__(self, operacion: str, texto: str, texto_derecha: str | None = None) -> None:
        self.operacion = operacion
        self.texto = texto
        self.texto_derecha = texto_derecha

    def __repr__(self) -> str:
        return f"Segmento({self.operacion!r}, {self.texto!r})"


class Fila:
    """
    Una fila de la comparación: el par de párrafos que van a la misma altura.

    Interfaz pública:
    - tipo: el TipoFila.
    - izquierda: el párrafo del original, o None en una fila agregada.
    - derecha: el párrafo del nuevo, o None en una fila borrada.
    - segmentos: el diff por palabras de una fila cambiada; vacío en las demás.
    - movido: en una fila borrada o agregada cuyo texto aparece en otro lugar
      del otro documento, el índice de la fila con su contraparte; si no, None.
    """
    __slots__ = ("tipo", "izquierda", "derecha", "segmentos", "movido")

    tipo: TipoFila
    izquierda: Parrafo | None
    derecha: Parrafo | None
    segmentos: list[Segmento]
    movido: int | None

    def __init__(
        self,
        tipo: TipoFila,
        izquierda: Parrafo | None,
        derecha: Parrafo | None,
        segmentos: list[Segmento] | None = None,
    ) -> None:
        self.tipo = tipo
        self.izquierda = izquierda
        self.derecha = derecha
        self.segmentos = segmentos if segmentos is not None else []
        self.movido = None

    def __repr__(self) -> str:
        return f"Fila({self.tipo.value}, {self.izquierda!r}, {self.derecha!r})"

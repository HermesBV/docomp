"""
Generación de la página HTML de la comparación.

La página es autocontenida: lleva en línea el CSS, el JavaScript y los datos
de las filas (en JSON), y el guion arma las dos vistas en el navegador.

Interfaz pública:
- generarHtml(filas, nombre_original, nombre_nuevo) -> str
- resumir(filas) -> str
"""

import html
import json
from collections import Counter
from importlib.resources import files

from docomp.alineacion import bloquesDeCambio
from docomp.modelo import Fila, Parrafo, TipoFila

_RECURSOS = files("docomp.vista")
_LETRAS: dict[TipoFila, str] = {
    TipoFila.IGUAL: "i",
    TipoFila.CAMBIADO: "c",
    TipoFila.BORRADO: "b",
    TipoFila.AGREGADO: "a",
}


def generarHtml(filas: list[Fila], nombre_original: str, nombre_nuevo: str) -> str:
    """Genera la página de la comparación.

    **Parametros:**
        :param list[Fila] filas: las filas de la alineación.
        :param str nombre_original: el nombre del archivo original, para mostrar.
        :param str nombre_nuevo: el nombre del archivo nuevo, para mostrar.

    **Retorna:**
        :param str: el HTML completo de la página.
    ---
    """
    datos: dict = {
        "filas": [_filaADatos(fila) for fila in filas],
        "bloques": [list(bloque) for bloque in bloquesDeCambio(filas)],
        "resumen": resumir(filas),
    }
    plantilla: str = _RECURSOS.joinpath("plantilla.html").read_text(encoding="utf-8")
    reemplazos: dict[str, str] = {
        "@@TITULO@@": html.escape(f"{nombre_original} ↔ {nombre_nuevo} · docomp"),
        "@@NOMBRE_ORIGINAL@@": html.escape(nombre_original),
        "@@NOMBRE_NUEVO@@": html.escape(nombre_nuevo),
        "@@ESTILO@@": _RECURSOS.joinpath("estilo.css").read_text(encoding="utf-8"),
        "@@GUION@@": _RECURSOS.joinpath("vista.js").read_text(encoding="utf-8"),
        "@@DATOS@@": _jsonParaScript(datos),
    }
    for marcador, valor in reemplazos.items():
        plantilla = plantilla.replace(marcador, valor)
    return plantilla


def resumir(filas: list[Fila]) -> str:
    """La cuenta de cambios en palabras, por ejemplo «3 cambios (párrafos:
    2 cambiados, 1 borrado)»."""
    bloques: int = len(bloquesDeCambio(filas))
    if not bloques:
        return "sin cambios"
    tipos: Counter[str] = Counter()
    for fila in filas:
        if fila.movido is not None:
            # Un párrafo movido son dos filas, la borrada y la agregada: cuenta una vez
            tipos["movido"] += 1 if fila.tipo is TipoFila.BORRADO else 0
        elif fila.tipo is not TipoFila.IGUAL:
            tipos[fila.tipo.value] += 1
    partes: list[str] = []
    for tipo in ("cambiado", "borrado", "agregado", "movido"):
        if tipos[tipo]:
            partes.append(f"{tipos[tipo]} {tipo if tipos[tipo] == 1 else tipo + 's'}")
    encabezado: str = f"{bloques} {'cambio' if bloques == 1 else 'cambios'}"
    return f"{encabezado} (párrafos: {', '.join(partes)})"


def _filaADatos(fila: Fila) -> dict:
    """Los datos de una fila para la página, con claves cortas para que un
    documento largo no pese de más: el texto va una sola vez (en una fila
    cambiada, solo en los segmentos del diff)."""
    datos: dict = {"t": _LETRAS[fila.tipo]}
    _agregarLado(datos, "a", fila.izquierda, con_texto=fila.tipo in (TipoFila.IGUAL, TipoFila.BORRADO))
    _agregarLado(datos, "b", fila.derecha, con_texto=fila.tipo is TipoFila.AGREGADO)
    if (
        fila.tipo is TipoFila.IGUAL
        and fila.izquierda is not None
        and fila.derecha is not None
        and fila.derecha.texto != fila.izquierda.texto
    ):
        datos["b"] = fila.derecha.texto
    if fila.segmentos:
        datos["d"] = [
            [s.operacion, s.texto] + ([s.texto_derecha] if s.texto_derecha is not None else [])
            for s in fila.segmentos
        ]
    if fila.movido is not None:
        datos["m"] = fila.movido
    return datos


def _agregarLado(datos: dict, lado: str, parrafo: Parrafo | None, con_texto: bool) -> None:
    """Agrega a los datos de una fila el texto, el nivel de título y la marca
    de tabla de un lado."""
    if parrafo is None:
        return
    if con_texto:
        datos[lado] = parrafo.texto
    if parrafo.nivel:
        datos[f"n{lado}"] = parrafo.nivel
    if parrafo.es_tabla:
        datos[f"t{lado}"] = 1


def _jsonParaScript(datos: dict) -> str:
    """Serializa los datos para ir dentro de un <script>: cada «<» va escapado
    («\\u003c», que en JSON solo puede estar dentro de un texto), así ningún
    «</script>» ni «<!--» del documento cierra el bloque antes de tiempo."""
    texto: str = json.dumps(datos, ensure_ascii=False, separators=(",", ":"))
    return texto.replace("<", "\\u003c")

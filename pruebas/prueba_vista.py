"""Pruebas de la página generada y de la línea de órdenes."""

import json
import re
from pathlib import Path

from docomp.alineacion import alinear
from docomp.cli import principal
from docomp.modelo import Parrafo
from docomp.vista import generarHtml


def _datos(pagina: str) -> dict:
    """Los datos en JSON que la página lleva en línea."""
    bloque = re.search(r'<script type="application/json" id="datos">(.*?)</script>', pagina, re.DOTALL)
    assert bloque is not None
    return json.loads(bloque.group(1))


def pruebaPaginaAutocontenida() -> None:
    pagina: str = generarHtml(alinear([Parrafo("Hola.")], [Parrafo("Chau.")]), "a.txt", "b.txt")
    assert "<link" not in pagina
    assert not re.search(r"\ssrc=", pagina)
    assert "http://" not in pagina and "https://" not in pagina
    assert "@@" not in pagina


def pruebaDatosDeLasFilas() -> None:
    izquierda: list[Parrafo] = [Parrafo("Título", nivel=1), Parrafo("Se va."), Parrafo("Igual.")]
    derecha: list[Parrafo] = [Parrafo("Título", nivel=1), Parrafo("Igual."), Parrafo("Llega nuevo.")]
    datos: dict = _datos(generarHtml(alinear(izquierda, derecha), "a.docx", "b.pdf"))
    assert [fila["t"] for fila in datos["filas"]] == ["i", "b", "i", "a"]
    assert datos["filas"][0] == {"t": "i", "a": "Título", "na": 1, "nb": 1}
    assert datos["filas"][1] == {"t": "b", "a": "Se va."}
    assert datos["filas"][3] == {"t": "a", "b": "Llega nuevo."}
    assert datos["bloques"] == [[1, 2], [3, 4]]


def pruebaElTextoDelDocumentoNoRompeLaPagina() -> None:
    peligroso: str = 'Un párrafo con </script><script>alert(1)</script> y <!-- adentro & "comillas".'
    pagina: str = generarHtml(alinear([Parrafo(peligroso)], [Parrafo(peligroso)]), "<a>.txt", "b.txt")
    assert pagina.count("</script>") == 2
    assert "<a>.txt" not in pagina
    assert _datos(pagina)["filas"][0]["a"] == peligroso


def pruebaLineaDeOrdenesEscribeLaPagina(ejemplos: Path, tmp_path: Path) -> None:
    salida: Path = tmp_path / "comparacion.html"
    codigo: int = principal([str(ejemplos / "original.docx"), str(ejemplos / "nuevo.pdf"), "-o", str(salida)])
    assert codigo == 0
    assert len(_datos(salida.read_text(encoding="utf-8"))["bloques"]) > 0


def pruebaLineaDeOrdenesConArchivoQueFalta(ejemplos: Path, tmp_path: Path) -> None:
    salida: Path = tmp_path / "comparacion.html"
    assert principal([str(ejemplos / "original.txt"), str(tmp_path / "no.txt"), "-o", str(salida)]) == 1
    assert not salida.exists()

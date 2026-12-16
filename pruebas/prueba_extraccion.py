"""Pruebas de la extracción de párrafos de txt, docx y pdf."""

from pathlib import Path

import pymupdf
import pytest

from docomp.extraccion import ErrorDeExtraccion, extraer
from docomp.extraccion.pdf import _unirLineas, extraerPdf
from docomp.extraccion.txt import decodificar, parrafosDeTexto
from docomp.modelo import SEPARADOR_CELDAS, Parrafo
from generar import NUEVO, ORIGINAL, parrafosEsperados


def _textos(parrafos: list[Parrafo]) -> list[str]:
    return [p.texto for p in parrafos]


# ===== LOS TRES FORMATOS DAN LOS MISMOS PÁRRAFOS =====

@pytest.mark.parametrize("extension", [".txt", ".docx", ".pdf"])
@pytest.mark.parametrize(("nombre", "elementos"), [("original", ORIGINAL), ("nuevo", NUEVO)])
def pruebaCadaFormatoDaLosParrafosEsperados(ejemplos: Path, extension: str, nombre: str, elementos: list) -> None:
    assert _textos(extraer(ejemplos / f"{nombre}{extension}")) == parrafosEsperados(elementos)


@pytest.mark.parametrize("extension", [".txt", ".docx", ".pdf"])
def pruebaTitulosYTablasMarcados(ejemplos: Path, extension: str) -> None:
    parrafos: list[Parrafo] = extraer(ejemplos / f"original{extension}")
    assert parrafos[0].nivel == 1
    assert parrafos[5].nivel == 2 and parrafos[5].texto == "Sala de lectura"
    assert [p.es_tabla for p in parrafos].count(True) == 3
    assert parrafos[11].texto == f"Servicio{SEPARADOR_CELDAS}Horario{SEPARADOR_CELDAS}Lugar"
    assert all(p.nivel == 0 for p in parrafos[1:5])


# ===== TEXTO PLANO =====

@pytest.mark.parametrize("archivo", ["original-cp1252.txt", "original-utf16.txt"])
def pruebaTextoDetectaLaCodificacion(ejemplos: Path, archivo: str) -> None:
    assert _textos(extraer(ejemplos / archivo)) == parrafosEsperados(ORIGINAL)


@pytest.mark.parametrize(("texto", "codificacion"), [
    ("Año de la «niñez»: acción", "cp1252"),
    ("canción", "cp1252"),
    ("“Comillas” y guiones — largos", "cp1252"),
    ("Año de la niñez y la acción", "cp850"),
    ("Año de la niñez y la acción", "mac_roman"),
    ("Texto en UTF-16 sin marca de orden, con acción y niño.", "utf-16-le"),
    ("Привет, как дела? Это проверка кодировки.", "cp1251"),
])
def pruebaTextoSinMarcaDetectaLaCodificacion(texto: str, codificacion: str) -> None:
    assert decodificar(texto.encode(codificacion)) == texto


def pruebaTextoUneLineasYSeparaPorLineasEnBlanco() -> None:
    texto: str = "Primera línea\nsigue el párrafo.\n\nSegundo párrafo.\n- una viñeta\n- otra viñeta\n"
    assert _textos(parrafosDeTexto(texto)) == [
        "Primera línea sigue el párrafo.",
        "Segundo párrafo.",
        "• una viñeta",
        "• otra viñeta",
    ]


def pruebaTextoSinLineasEnBlancoEsUnParrafoPorLinea() -> None:
    assert _textos(parrafosDeTexto("uno\ndos\r\ntres")) == ["uno", "dos", "tres"]


# ===== WORD =====

def pruebaWordTomaLosCambiosControladosAceptados(ejemplos: Path) -> None:
    assert extraer(ejemplos / "cambios-controlados.docx")[-1].texto == "Texto con cambios aceptados."


def pruebaWordViñetasYParrafosVacios(ejemplos: Path) -> None:
    parrafos: list[Parrafo] = extraer(ejemplos / "original.docx")
    assert all(p.texto for p in parrafos)
    assert [p.texto[:2] for p in parrafos if p.texto.startswith("•")] == ["• ", "• "]


# ===== PDF =====

def pruebaPdfDeshaceElGuionYUneEntrePaginas(ejemplos: Path) -> None:
    with pymupdf.open(str(ejemplos / "original.pdf")) as documento:
        crudo: str = "\n".join(pagina.get_text() for pagina in documento)
        assert len(documento) >= 2
    assert "equi-\n" in crudo
    textos: list[str] = _textos(extraerPdf(ejemplos / "original.pdf"))
    assert any("período equivalente si nadie" in t for t in textos)
    assert all("equi-" not in t for t in textos)


def pruebaPdfSacaEncabezadosPiesYNumerosDePagina(ejemplos: Path) -> None:
    with pymupdf.open(str(ejemplos / "original.pdf")) as documento:
        assert "Página 1 de" in documento[0].get_text()
    textos: str = "\n".join(_textos(extraerPdf(ejemplos / "original.pdf")))
    assert "Biblioteca Central" not in textos
    assert "Página" not in textos


def _renglones(texto: str, ancho: float) -> list[str]:
    """Corta un texto en renglones que llenan el ancho, como lo haría un procesador de texto."""
    renglones: list[str] = [""]
    for palabra in texto.split():
        prueba: str = f"{renglones[-1]} {palabra}".strip()
        if pymupdf.get_text_length(prueba, fontname="helv", fontsize=10) <= ancho:
            renglones[-1] = prueba
        else:
            renglones.append(palabra)
    return renglones


def pruebaPdfUnParrafoPartidoEntrePaginasQuedaEntero(tmp_path: Path) -> None:
    partido: str = (
        "Este párrafo empieza en la primera página, ocupa varios renglones completos de texto "
        "y como no entra entero sigue en la segunda página, donde termina con su punto final."
    )
    renglones: list[str] = _renglones(partido, 260)
    paginas: tuple[list[str], list[str]] = (
        ["Arriba del todo hay un párrafo corto.", ""] + renglones[:2],
        renglones[2:] + ["", "Otro párrafo."],
    )
    documento = pymupdf.open()
    for numero, contenido in enumerate(paginas, start=1):
        pagina = documento.new_page(width=300, height=200)
        for posicion, renglon in enumerate(contenido):
            if renglon:
                pagina.insert_text((20, 40 + posicion * 13), renglon, fontname="helv", fontsize=10)
        pagina.insert_text((145, 190), str(numero), fontname="helv", fontsize=8)
    ruta: Path = tmp_path / "partido.pdf"
    documento.save(str(ruta))
    assert len(renglones) >= 3
    assert _textos(extraerPdf(ruta)) == ["Arriba del todo hay un párrafo corto.", partido, "Otro párrafo."]


def pruebaPdfSinTextoEsUnError(ejemplos: Path) -> None:
    with pytest.raises(ErrorDeExtraccion, match="escaneo"):
        extraer(ejemplos / "sin-texto.pdf")


# ===== ERRORES =====

def pruebaFormatoNoAdmitido(tmp_path: Path) -> None:
    planilla: Path = tmp_path / "planilla.xlsx"
    planilla.write_bytes(b"PK")
    with pytest.raises(ErrorDeExtraccion, match="formato no admitido"):
        extraer(planilla)


def pruebaArchivoInexistente(tmp_path: Path) -> None:
    with pytest.raises(ErrorDeExtraccion, match="no existe"):
        extraer(tmp_path / "no-esta.txt")


def pruebaArchivoRoto(tmp_path: Path) -> None:
    roto: Path = tmp_path / "roto.docx"
    roto.write_bytes(b"esto no es un docx")
    with pytest.raises(ErrorDeExtraccion, match="no se pudo leer"):
        extraer(roto)


@pytest.mark.parametrize(("texto", "siguiente", "unido"), [
    ("un período equi-", "valente", "un período equivalente"),
    ("la guía Uso-de-la-Sala-de-", "lectura-anexa", "la guía Uso-de-la-Sala-de-lectura-anexa"),
    ("ver https://ejemplo.org/guias/", "uso-de-la-sala", "ver https://ejemplo.org/guias/uso-de-la-sala"),
    ("el expediente N.º", "1234/2026.", "el expediente N.º 1234/2026."),
    ("guion al final -", "y sigue", "guion al final - y sigue"),
    ("la sigla ISO-", "IEC", "la sigla ISO-IEC"),
    ("AB-2026-", "00001234", "AB-2026-00001234"),
])
def pruebaPdfUnirRenglones(texto: str, siguiente: str, unido: str) -> None:
    assert _unirLineas(texto, siguiente) == unido

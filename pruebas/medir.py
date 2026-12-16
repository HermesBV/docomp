"""
Mide cuánto tarda docomp con documentos grandes.

    python pruebas/medir.py [--paginas 150] [--pdf documento.pdf] [--salida carpeta]

Sin --pdf, inventa un texto de unas --paginas páginas. Con --pdf, toma los
párrafos de ese PDF. En los dos casos arma una versión nueva con cambios
(párrafos cambiados, borrados, agregados y movidos), la compone en PDF y en
Word en una carpeta temporal y mide cada etapa de las comparaciones PDF contra
PDF y PDF contra Word. Los documentos generados no se guardan salvo que se
pida --salida.
"""

import argparse
import random
import tempfile
import time
from html import escape
from pathlib import Path

import docx
import pymupdf

from docomp.alineacion import alinear, bloquesDeCambio
from docomp.extraccion import extraer
from docomp.modelo import Parrafo
from docomp.vista import generarHtml, resumir

_PALABRAS: list[str] = (
    "el la de que en los se del las por un una con para su al lo como más pero sus le ya o "
    "este sí porque esta entre cuando muy sin sobre también me hasta hay donde quien desde "
    "todo nos durante todos uno les ni contra otros ese eso ante ellos esto antes algunos "
    "informe oferta pliego cláusula plazo servicio equipo licencia soporte garantía dirección "
    "comisión evaluación documentación requisito respuesta observación procedimiento contrato"
).split()


def _textoInventado(azar: random.Random, parrafos: int) -> list[Parrafo]:
    """Un documento inventado con títulos cada tanto y párrafos de largo variable."""
    resultado: list[Parrafo] = []
    for numero in range(parrafos):
        if numero % 12 == 0:
            resultado.append(Parrafo(f"{numero // 12 + 1}. Sección {numero // 12 + 1} del informe", nivel=1))
        largo: int = azar.randint(25, 140)
        oracion: str = " ".join(azar.choice(_PALABRAS) for _ in range(largo))
        resultado.append(Parrafo(oracion[0].upper() + oracion[1:] + f" (párrafo {numero})."))
    return resultado


def _versionNueva(azar: random.Random, parrafos: list[Parrafo]) -> list[Parrafo]:
    """Una versión nueva: 8 % de párrafos cambiados, 3 % borrados, 3 % agregados y algunos movidos."""
    nueva: list[Parrafo] = []
    apartados: list[Parrafo] = []
    for parrafo in parrafos:
        suerte: float = azar.random()
        if parrafo.nivel or suerte > 0.14:
            nueva.append(parrafo)
        elif suerte < 0.03:
            continue
        elif suerte < 0.11:
            palabras: list[str] = parrafo.texto.split()
            for _ in range(max(1, len(palabras) // 15)):
                palabras[azar.randrange(len(palabras))] = azar.choice(_PALABRAS).upper()
            nueva.append(Parrafo(" ".join(palabras)))
        elif suerte < 0.12:
            apartados.append(parrafo)
        else:
            nueva.append(parrafo)
            agregado: str = " ".join(azar.choice(_PALABRAS) for _ in range(40))
            nueva.append(Parrafo(agregado[0].upper() + agregado[1:] + " (agregado)."))
    for parrafo in apartados:
        nueva.insert(azar.randrange(len(nueva)), parrafo)
    return nueva


def _escribirPdf(parrafos: list[Parrafo], ruta: Path) -> int:
    """Compone los párrafos en un PDF A4 con encabezado, pie y número de página."""
    cuerpo: str = "".join(
        f"<h2>{escape(p.texto)}</h2>" if p.nivel else f"<p>{escape(p.texto)}</p>" for p in parrafos
    )
    estilo: str = "p { font-size: 11pt; text-align: justify; margin-bottom: 6pt } h2 { font-size: 15pt }"
    historia = pymupdf.Story(html=cuerpo, user_css=estilo)
    escritor = pymupdf.DocumentWriter(str(ruta))
    hoja: pymupdf.Rect = pymupdf.paper_rect("a4")
    area: pymupdf.Rect = hoja + (72, 72, -72, -72)
    queda: bool = True
    while queda:
        dispositivo = escritor.begin_page(hoja)
        queda, _ = historia.place(area)
        historia.draw(dispositivo)
        escritor.end_page()
    escritor.close()
    with pymupdf.open(str(ruta)) as documento:
        cantidad: int = len(documento)
        for numero, pagina in enumerate(documento, start=1):
            pagina.insert_text((72, 40), "Informe de prueba · docomp", fontname="helv", fontsize=8)
            pagina.insert_text((290, 810), f"{numero}", fontname="helv", fontsize=8)
        documento.saveIncr()
    return cantidad


def _escribirWord(parrafos: list[Parrafo], ruta: Path) -> None:
    """Escribe los párrafos en un .docx, con los títulos como títulos."""
    documento = docx.Document()
    for parrafo in parrafos:
        if parrafo.nivel:
            documento.add_heading(parrafo.texto, level=1)
        else:
            documento.add_paragraph(parrafo.texto)
    documento.save(str(ruta))


def _medirComparacion(original: Path, nuevo: Path) -> None:
    """Mide cada etapa de una comparación y la muestra."""
    inicio: float = time.perf_counter()
    izquierda: list[Parrafo] = extraer(original)
    medio: float = time.perf_counter()
    derecha: list[Parrafo] = extraer(nuevo)
    extraido: float = time.perf_counter()
    filas = alinear(izquierda, derecha)
    alineado: float = time.perf_counter()
    pagina: str = generarHtml(filas, original.name, nuevo.name)
    fin: float = time.perf_counter()
    print(
        f"  {original.name} ({len(izquierda)} párrafos) contra {nuevo.name} ({len(derecha)} párrafos)\n"
        f"    extracción {medio - inicio:.2f} s + {extraido - medio:.2f} s, alineación {alineado - extraido:.2f} s, "
        f"página {fin - alineado:.2f} s; total {fin - inicio:.2f} s\n"
        f"    {resumir(filas)}; {len(bloquesDeCambio(filas))} bloques, página de {len(pagina) / 1e6:.1f} MB"
    )


def principal() -> None:
    """Arma los documentos y mide."""
    analizador = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    analizador.add_argument("--paginas", type=int, default=150)
    analizador.add_argument("--pdf", type=Path)
    analizador.add_argument("--salida", type=Path)
    opciones = analizador.parse_args()
    azar = random.Random(2026)
    with tempfile.TemporaryDirectory(prefix="docomp-medir-") as temporal:
        carpeta: Path = opciones.salida or Path(temporal)
        carpeta.mkdir(parents=True, exist_ok=True)
        if opciones.pdf:
            original_pdf: Path = opciones.pdf
            parrafos: list[Parrafo] = extraer(original_pdf)
        else:
            parrafos = _textoInventado(azar, opciones.paginas * 6)
            original_pdf = carpeta / "original.pdf"
            _escribirPdf(parrafos, original_pdf)
        nuevos: list[Parrafo] = _versionNueva(azar, parrafos)
        nuevo_pdf: Path = carpeta / "nuevo.pdf"
        nuevo_docx: Path = carpeta / "nuevo.docx"
        paginas: int = _escribirPdf(nuevos, nuevo_pdf)
        _escribirWord(nuevos, nuevo_docx)
        with pymupdf.open(str(original_pdf)) as documento:
            print(f"original: {len(documento)} páginas; nuevo: {paginas} páginas")
        _medirComparacion(original_pdf, nuevo_pdf)
        _medirComparacion(original_pdf, nuevo_docx)
        _medirComparacion(original_pdf, original_pdf)


if __name__ == "__main__":
    principal()

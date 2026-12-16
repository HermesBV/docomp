"""
Genera los documentos de ejemplo de las pruebas: un reglamento ficticio en
dos versiones, cada una en .txt, .docx y .pdf con el mismo contenido.

    python pruebas/ejemplos/generar.py

El PDF se compone a mano, renglón por renglón, en páginas chicas (A6) para
que haya párrafos partidos entre páginas, una palabra cortada con guion,
encabezado y pie repetidos con número de página, una lista con viñetas y una
tabla con bordes: todo lo que la extracción tiene que deshacer.

Las dos versiones difieren en un párrafo cambiado, uno borrado, uno agregado,
uno movido de lugar y una celda de la tabla. El original también va en
Windows-1252 y en UTF-16, para probar la detección de codificación.
"""

from pathlib import Path

import docx
import pymupdf

CARPETA: Path = Path(__file__).resolve().parent
GUION_BLANDO: str = "­"

# Cada elemento: ("titulo", nivel, texto), ("parrafo", texto),
# ("vineta", texto) o ("tabla", filas).
ORIGINAL: list[tuple] = [
    ("titulo", 1, "Reglamento de uso de la biblioteca"),
    ("parrafo", "La biblioteca atiende de lunes a viernes, de 9 a 18 horas, y los sábados de 9 a 13 horas."),
    ("parrafo", "Cada lector puede retirar hasta tres libros por vez y por un plazo de quince días corridos, "
                "renovable por un período equi" + GUION_BLANDO + "valente si nadie los reservó."),
    ("parrafo", "Los libros de referencia, las revistas y las tesis se consultan solamente en la sala de "
                "lectura y no salen de la biblioteca."),
    ("parrafo", "El lector que devuelva un libro con atraso no podrá retirar otro durante una semana por "
                "cada día de demora, salvo que el atraso tenga una causa justificada ante la dirección."),
    ("titulo", 2, "Sala de lectura"),
    ("parrafo", "En la sala se pide silencio. Los teléfonos deben estar en modo silencioso y las "
                "conversaciones se mantienen afuera, en el patio o en el hall de entrada."),
    ("parrafo", "Está prohibido comer en la sala. Se permite beber agua en recipientes cerrados, lejos "
                "de los libros y de las computadoras."),
    ("vineta", "Los bolsos y las mochilas se dejan en los casilleros de la entrada, que se cierran con "
               "una llave que entrega el mostrador."),
    ("vineta", "Las computadoras de la sala se reservan en el mostrador por turnos de una hora."),
    ("titulo", 2, "Horarios por servicio"),
    ("tabla", [["Servicio", "Horario", "Lugar"],
               ["Préstamo", "9 a 18", "Mostrador"],
               ["Consulta", "9 a 20", "Sala de lectura"]]),
    ("parrafo", "Las consultas sobre este reglamento se dirigen por escrito a la dirección de la biblioteca, "
                "que responde en un plazo de diez días hábiles."),
]

NUEVO: list[tuple] = [
    ORIGINAL[0],
    ("parrafo", "La biblioteca atiende de lunes a viernes, de 8 a 20 horas."),
    ORIGINAL[2],
    ORIGINAL[4],
    ORIGINAL[5],
    ORIGINAL[7],
    ORIGINAL[6],
    ORIGINAL[8],
    ORIGINAL[9],
    ("parrafo", "Los lectores pueden usar el escáner de la sala sin costo, hasta cincuenta páginas por día."),
    ORIGINAL[10],
    ("tabla", [["Servicio", "Horario", "Lugar"],
               ["Préstamo", "9 a 18", "Mostrador"],
               ["Consulta", "8 a 20", "Sala de lectura"]]),
    ORIGINAL[12],
]


def textoLimpio(texto: str) -> str:
    """El texto sin los guiones blandos, que solo sirven para cortar en el PDF."""
    return texto.replace(GUION_BLANDO, "")


def parrafosEsperados(elementos: list[tuple]) -> list[str]:
    """Los textos que la extracción tiene que devolver, en orden; las viñetas
    con «• » y las filas de tabla con el separador de celdas."""
    textos: list[str] = []
    for elemento in elementos:
        if elemento[0] == "titulo":
            textos.append(elemento[2])
        elif elemento[0] == "parrafo":
            textos.append(textoLimpio(elemento[1]))
        elif elemento[0] == "vineta":
            textos.append("• " + textoLimpio(elemento[1]))
        else:
            textos.extend(" │ ".join(fila) for fila in elemento[1])
    return textos


def _envolver(texto: str, ancho: int) -> list[str]:
    """Corta un texto en renglones de hasta `ancho` caracteres, para el .txt."""
    renglones: list[str] = []
    actual: str = ""
    for palabra in texto.split():
        if actual and len(actual) + 1 + len(palabra) > ancho:
            renglones.append(actual)
            actual = palabra
        else:
            actual = f"{actual} {palabra}" if actual else palabra
    if actual:
        renglones.append(actual)
    return renglones


def escribirTexto(elementos: list[tuple], ruta: Path, codificacion: str = "utf-8") -> None:
    """Escribe la versión en texto plano: títulos con «#», párrafos cortados a
    72 columnas, viñetas con «-» y la tabla en Markdown."""
    bloques: list[str] = []
    for elemento in elementos:
        if elemento[0] == "titulo":
            bloques.append("#" * elemento[1] + " " + elemento[2])
        elif elemento[0] == "parrafo":
            bloques.append("\n".join(_envolver(textoLimpio(elemento[1]), 72)))
        elif elemento[0] == "vineta":
            bloques.append("- " + "\n  ".join(_envolver(textoLimpio(elemento[1]), 70)))
        else:
            filas: list[str] = ["| " + " | ".join(fila) + " |" for fila in elemento[1]]
            filas.insert(1, "|" + "---|" * len(elemento[1][0]))
            bloques.append("\n".join(filas))
    ruta.write_text("\n\n".join(bloques) + "\n", encoding=codificacion)


def escribirWord(elementos: list[tuple], ruta: Path) -> None:
    """Escribe la versión de Word, con estilos de título, de viñeta y una tabla.

    En el original agrega además un cambio controlado: una palabra insertada
    (que tiene que aparecer) y una borrada (que no).
    """
    documento = docx.Document()
    for elemento in elementos:
        if elemento[0] == "titulo":
            documento.add_heading(elemento[2], level=elemento[1])
        elif elemento[0] == "parrafo":
            documento.add_paragraph(textoLimpio(elemento[1]))
        elif elemento[0] == "vineta":
            documento.add_paragraph(textoLimpio(elemento[1]), style="List Bullet")
        else:
            filas: list[list[str]] = elemento[1]
            tabla = documento.add_table(rows=len(filas), cols=len(filas[0]))
            tabla.style = "Table Grid"
            for fila, celdas in zip(tabla.rows, filas):
                for celda, texto in zip(fila.cells, celdas):
                    celda.text = texto
        documento.add_paragraph("")
    documento.save(str(ruta))


def _agregarCambioControlado(ruta: Path, ruta_salida: Path) -> None:
    """Copia un .docx con un párrafo final que tiene una inserción y un borrado
    controlados: el texto que vale es «Texto con cambios aceptados.»."""
    documento = docx.Document(str(ruta))
    parrafo = documento.add_paragraph("Texto con ")
    xml: str = (
        '<w:ins xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'w:id="1" w:author="docomp" w:date="2026-12-16T00:00:00Z">'
        '<w:r><w:t xml:space="preserve">cambios </w:t></w:r></w:ins>'
    )
    borrado: str = (
        '<w:del xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'w:id="2" w:author="docomp" w:date="2026-12-16T00:00:00Z">'
        '<w:r><w:delText xml:space="preserve">rechazados y </w:delText></w:r></w:del>'
    )
    from docx.oxml import parse_xml
    parrafo._p.append(parse_xml(xml))
    parrafo._p.append(parse_xml(borrado))
    parrafo.add_run("aceptados.")
    documento.save(str(ruta_salida))


class _Compositor:
    """
    Compone un PDF renglón por renglón en páginas A6, con encabezado y pie.

    Interfaz pública:
    - escribir(elementos): compone todos los elementos.
    - guardar(ruta): agrega encabezados y pies y guarda.
    - cortes_con_guion, parrafos_partidos: cuántas veces pasó cada cosa, para
      comprobar que el ejemplo ejercita lo que tiene que ejercitar.
    """
    __slots__ = ("documento", "pagina", "y", "cortes_con_guion", "parrafos_partidos")

    MARGEN: float = 28.0
    ARRIBA: float = 52.0
    ABAJO: float = 380.0
    TAMAÑO: float = 9.0
    INTERLINEADO: float = 12.0
    SEPARACION: float = 6.0

    def __init__(self) -> None:
        self.documento = pymupdf.open()
        self.pagina = None
        self.y = 0.0
        self.cortes_con_guion = 0
        self.parrafos_partidos = 0
        self.__paginaNueva()

    def __paginaNueva(self) -> None:
        self.pagina = self.documento.new_page(width=298, height=420)
        self.y = self.ARRIBA

    def __renglones(self, texto: str, ancho: float, fuente: str, tamaño: float) -> list[str]:
        renglones: list[str] = []
        actual: str = ""
        for palabra in texto.split():
            visible: str = palabra.replace(GUION_BLANDO, "")
            prueba: str = f"{actual} {visible}" if actual else visible
            if pymupdf.get_text_length(prueba, fontname=fuente, fontsize=tamaño) <= ancho:
                actual = prueba
                continue
            if GUION_BLANDO in palabra:
                inicio, fin = palabra.split(GUION_BLANDO, 1)
                con_guion: str = f"{actual} {inicio}-" if actual else f"{inicio}-"
                if pymupdf.get_text_length(con_guion, fontname=fuente, fontsize=tamaño) <= ancho:
                    renglones.append(con_guion)
                    self.cortes_con_guion += 1
                    actual = fin
                    continue
            renglones.append(actual)
            actual = visible
        if actual:
            renglones.append(actual)
        return renglones

    def __escribirRenglones(self, renglones: list[str], x: float, fuente: str, tamaño: float,
                            viñeta: bool = False) -> None:
        for numero, renglon in enumerate(renglones):
            if self.y + self.INTERLINEADO > self.ABAJO:
                self.__paginaNueva()
                if numero > 0:
                    self.parrafos_partidos += 1
            if viñeta and numero == 0:
                self.pagina.insert_text((x - 10, self.y), "•", fontname="helv", fontsize=tamaño)
            self.pagina.insert_text((x, self.y), renglon, fontname=fuente, fontsize=tamaño)
            self.y += self.INTERLINEADO if tamaño <= self.TAMAÑO else tamaño * 1.4
        self.y += self.SEPARACION

    def __escribirTabla(self, filas: list[list[str]]) -> None:
        alto_fila: float = 16.0
        if self.y + alto_fila * len(filas) > self.ABAJO:
            self.__paginaNueva()
        ancho_columna: float = (298 - 2 * self.MARGEN) / len(filas[0])
        tope: float = self.y - self.TAMAÑO
        for numero_fila, fila in enumerate(filas):
            for numero_columna, texto in enumerate(fila):
                x0: float = self.MARGEN + numero_columna * ancho_columna
                y0: float = tope + numero_fila * alto_fila
                self.pagina.draw_rect(pymupdf.Rect(x0, y0, x0 + ancho_columna, y0 + alto_fila), width=0.6)
                fuente: str = "hebo" if numero_fila == 0 else "helv"
                self.pagina.insert_text((x0 + 4, y0 + 11), texto, fontname=fuente, fontsize=8)
        self.y = tope + alto_fila * len(filas) + self.SEPARACION + self.TAMAÑO

    def escribir(self, elementos: list[tuple]) -> None:
        ancho: float = 298 - 2 * self.MARGEN
        for elemento in elementos:
            if elemento[0] == "titulo":
                tamaño: float = 15.0 if elemento[1] == 1 else 12.0
                self.y += 4
                self.__escribirRenglones(self.__renglones(elemento[2], ancho, "hebo", tamaño),
                                         self.MARGEN, "hebo", tamaño)
            elif elemento[0] == "parrafo":
                self.__escribirRenglones(self.__renglones(elemento[1], ancho, "helv", self.TAMAÑO),
                                         self.MARGEN, "helv", self.TAMAÑO)
            elif elemento[0] == "vineta":
                self.__escribirRenglones(self.__renglones(elemento[1], ancho - 14, "helv", self.TAMAÑO),
                                         self.MARGEN + 14, "helv", self.TAMAÑO, viñeta=True)
            else:
                self.__escribirTabla(elemento[1])

    def guardar(self, ruta: Path) -> None:
        cantidad: int = len(self.documento)
        for numero, pagina in enumerate(self.documento, start=1):
            pagina.insert_text((self.MARGEN, 26), "Biblioteca Central · Reglamento", fontname="helv", fontsize=7)
            pagina.insert_text((self.MARGEN, 404), f"Página {numero} de {cantidad}", fontname="helv", fontsize=7)
        self.documento.save(str(ruta))


def escribirPdf(elementos: list[tuple], ruta: Path) -> _Compositor:
    """Escribe la versión en PDF y devuelve el compositor, con sus cuentas."""
    compositor = _Compositor()
    compositor.escribir(elementos)
    compositor.guardar(ruta)
    return compositor


def generar() -> None:
    """Genera todos los ejemplos en la carpeta de este archivo."""
    for nombre, elementos in (("original", ORIGINAL), ("nuevo", NUEVO)):
        escribirTexto(elementos, CARPETA / f"{nombre}.txt")
        escribirWord(elementos, CARPETA / f"{nombre}.docx")
        compositor = escribirPdf(elementos, CARPETA / f"{nombre}.pdf")
        if compositor.cortes_con_guion == 0 or compositor.parrafos_partidos == 0:
            raise RuntimeError(f"{nombre}.pdf no tiene un corte con guion o un párrafo partido entre páginas")
    escribirTexto(ORIGINAL, CARPETA / "original-cp1252.txt", "cp1252")
    escribirTexto(ORIGINAL, CARPETA / "original-utf16.txt", "utf-16")
    _agregarCambioControlado(CARPETA / "original.docx", CARPETA / "cambios-controlados.docx")
    sin_texto = pymupdf.open()
    sin_texto.new_page(width=298, height=420).draw_rect(pymupdf.Rect(20, 20, 200, 200))
    sin_texto.save(str(CARPETA / "sin-texto.pdf"))


if __name__ == "__main__":
    generar()

"""Pruebas de la alineación por párrafos: igual, cambiado, borrado, agregado,
movido y el corte que deja lo borrado en el otro lado."""

import random
import time
from pathlib import Path

from docomp.alineacion import alinear, bloquesDeCambio, diferenciasPorPalabras
from docomp.extraccion import extraer
from docomp.modelo import Fila, Parrafo, Segmento, TipoFila


def _parrafos(*textos: str) -> list[Parrafo]:
    return [Parrafo(texto) for texto in textos]


def _tipos(filas: list[Fila]) -> list[str]:
    return [fila.tipo.value for fila in filas]


def _lados(segmentos: list[Segmento]) -> tuple[str, str]:
    """Rearma el texto de cada lado a partir de los segmentos."""
    izquierda: str = "".join(s.texto for s in segmentos if s.operacion in "=-")
    derecha: str = "".join(
        (s.texto_derecha if s.texto_derecha is not None else s.texto) if s.operacion == "=" else s.texto
        for s in segmentos
        if s.operacion in "=+"
    )
    return izquierda, derecha


A: str = "La biblioteca atiende de lunes a viernes, de 9 a 18 horas."
B: str = "Cada lector puede retirar hasta tres libros por vez."
C: str = "Los libros de referencia se consultan solamente en la sala."
D: str = "El lector que devuelva un libro con atraso no podrá retirar otro."


# ===== IGUAL =====

def pruebaDocumentosIgualesSonTodasFilasIguales() -> None:
    filas: list[Fila] = alinear(_parrafos(A, B, C), _parrafos(A, B, C))
    assert _tipos(filas) == ["igual"] * 3
    assert bloquesDeCambio(filas) == []


def pruebaEspaciosYComillasNoSonCambios() -> None:
    filas: list[Fila] = alinear(
        _parrafos("Dijo «hola»   y se fue — rápido."),
        _parrafos('Dijo "hola" y se fue - rápido.'),
    )
    assert _tipos(filas) == ["igual"]


def pruebaLaViñetaNoEsUnCambio() -> None:
    assert _tipos(alinear(_parrafos("• Un ítem de lista."), _parrafos("Un ítem de lista."))) == ["igual"]


# ===== CAMBIADO =====

def pruebaParrafoCambiadoConDiffPorPalabras() -> None:
    nuevo_a: str = "La biblioteca atiende de lunes a viernes, de 8 a 20 horas."
    filas: list[Fila] = alinear(_parrafos(A, B), _parrafos(nuevo_a, B))
    assert _tipos(filas) == ["cambiado", "igual"]
    segmentos: list[Segmento] = filas[0].segmentos
    assert [s.texto.strip() for s in segmentos if s.operacion == "-"] == ["9 a 18"]
    assert [s.texto.strip() for s in segmentos if s.operacion == "+"] == ["8 a 20"]
    assert _lados(segmentos) == (A, nuevo_a)


def pruebaDiffConservaElTextoOriginalDeCadaLado() -> None:
    izquierda: str = "Según «el pliego», el plazo es de diez días."
    derecha: str = 'Según "el pliego", el plazo es de quince días hábiles.'
    assert _lados(diferenciasPorPalabras(izquierda, derecha)) == (izquierda, derecha)


def pruebaItemRenumeradoEsElMismoParrafo() -> None:
    filas: list[Fila] = alinear(
        _parrafos("3. El préstamo se puede renovar una sola vez."),
        _parrafos("4. El préstamo se puede renovar una sola vez."),
    )
    assert _tipos(filas) == ["cambiado"]


def pruebaTituloCortoCambiado() -> None:
    filas: list[Fila] = alinear(_parrafos("Sala de lectura", B), _parrafos("Salas de lectura", B))
    assert _tipos(filas) == ["cambiado", "igual"]


# ===== BORRADO, AGREGADO Y EL CORTE =====

def pruebaParrafoBorradoDejaElCorteEnSuLugar() -> None:
    filas: list[Fila] = alinear(_parrafos(A, B, C, D), _parrafos(A, B, D))
    assert _tipos(filas) == ["igual", "igual", "borrado", "igual"]
    borrada: Fila = filas[2]
    assert borrada.izquierda is not None and borrada.izquierda.texto == C
    assert borrada.derecha is None
    assert bloquesDeCambio(filas) == [(2, 3)]


def pruebaParrafoAgregado() -> None:
    filas: list[Fila] = alinear(_parrafos(A, D), _parrafos(A, B, D))
    assert _tipos(filas) == ["igual", "agregado", "igual"]
    assert filas[1].izquierda is None and filas[1].derecha is not None


def pruebaVariosBorradosSeguidosSonUnSoloCorte() -> None:
    filas: list[Fila] = alinear(_parrafos(A, B, C, D), _parrafos(A, D))
    assert _tipos(filas) == ["igual", "borrado", "borrado", "igual"]
    assert bloquesDeCambio(filas) == [(1, 3)]


def pruebaReemplazoDistintoEsBorradoMasAgregado() -> None:
    otro: str = "Las computadoras se reservan por turnos de una hora en el mostrador."
    filas: list[Fila] = alinear(_parrafos(A, C, D), _parrafos(A, otro, D))
    assert _tipos(filas) == ["igual", "borrado", "agregado", "igual"]


def pruebaTramoMixtoEmparejaElParecido() -> None:
    c_cambiado: str = "Los libros de referencia se consultan solamente en la sala de lectura."
    nuevo: str = "El escáner de la sala se usa sin costo hasta cincuenta páginas por día."
    filas: list[Fila] = alinear(_parrafos(A, B, C, D), _parrafos(A, nuevo, c_cambiado, D))
    assert _tipos(filas) == ["igual", "borrado", "agregado", "cambiado", "igual"]


def pruebaParrafoMovido() -> None:
    filas: list[Fila] = alinear(_parrafos(A, B, C, D), _parrafos(A, C, D, B))
    borrado: int = next(k for k, f in enumerate(filas) if f.tipo is TipoFila.BORRADO)
    agregado: int = next(k for k, f in enumerate(filas) if f.tipo is TipoFila.AGREGADO)
    assert filas[borrado].izquierda.texto == B
    assert filas[borrado].movido == agregado
    assert filas[agregado].movido == borrado


def pruebaCambioDespuesDeUnBloqueGrandeBorrado() -> None:
    relleno: list[str] = [f"Párrafo de relleno número {k} con texto propio." for k in range(300)]
    cambiado: str = D.replace("otro", "ningún otro")
    filas: list[Fila] = alinear(_parrafos(A, *relleno, D), _parrafos(A, cambiado))
    assert _tipos(filas) == ["igual"] + ["borrado"] * 300 + ["cambiado"]


# ===== PROPIEDADES =====

def pruebaCadaParrafoApareceUnaVezYEnOrden() -> None:
    azar = random.Random(7)
    original: list[str] = [f"Párrafo {k}: " + " ".join(azar.choice("abcdefgh") * 3 for _ in range(12)) for k in range(200)]
    nuevo: list[str] = []
    for texto in original:
        suerte: float = azar.random()
        if suerte < 0.05:
            continue
        if suerte < 0.15:
            texto = texto.replace("aaa", "zzz", 1)
        nuevo.append(texto)
        if azar.random() < 0.05:
            nuevo.append(f"Agregado {azar.random()}")
    filas: list[Fila] = alinear(_parrafos(*original), _parrafos(*nuevo))
    assert [f.izquierda.texto for f in filas if f.izquierda is not None] == original
    assert [f.derecha.texto for f in filas if f.derecha is not None] == nuevo


def pruebaDocumentoLargoAlineaRapido() -> None:
    azar = random.Random(11)
    palabras: list[str] = "el la de que en los se del las por un una con para su al lo como más pero sus".split()
    original: list[str] = [" ".join(azar.choice(palabras) for _ in range(60)) + f" ({k})." for k in range(2000)]
    nuevo: list[str] = [t.replace(" de ", " desde ", 1) if k % 7 == 0 else t for k, t in enumerate(original)]
    inicio: float = time.perf_counter()
    filas: list[Fila] = alinear(_parrafos(*original), _parrafos(*nuevo))
    assert time.perf_counter() - inicio < 5
    assert _tipos(filas).count("cambiado") == sum(1 for k, t in enumerate(original) if k % 7 == 0 and " de " in t)


# ===== ENTRE FORMATOS =====

def pruebaWordContraPdfDelMismoDocumentoEsTodoIgual(ejemplos: Path) -> None:
    filas: list[Fila] = alinear(extraer(ejemplos / "original.docx"), extraer(ejemplos / "original.pdf"))
    assert set(_tipos(filas)) == {"igual"}


def pruebaEjemploCompleto(ejemplos: Path) -> None:
    filas: list[Fila] = alinear(extraer(ejemplos / "original.docx"), extraer(ejemplos / "nuevo.pdf"))
    tipos: list[str] = _tipos(filas)
    assert tipos.count("cambiado") == 2
    assert tipos.count("borrado") == 2
    assert tipos.count("agregado") == 2
    assert sum(1 for f in filas if f.movido is not None) == 2

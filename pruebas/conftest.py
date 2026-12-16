"""Configuración compartida de las pruebas: la carpeta de ejemplos y su generador."""

import sys
from pathlib import Path

import pytest

CARPETA_EJEMPLOS: Path = Path(__file__).resolve().parent / "ejemplos"
sys.path.insert(0, str(CARPETA_EJEMPLOS))


@pytest.fixture
def ejemplos() -> Path:
    """La carpeta con los documentos de ejemplo."""
    return CARPETA_EJEMPLOS

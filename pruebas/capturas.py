"""
Capturas y prueba de humo de la página de docomp en un Chromium sin pantalla.

Necesita Playwright, que no es dependencia de docomp; se corre con un Python
que lo tenga:

    python pruebas/capturas.py pagina.html carpeta/ [--prefijo nombre]

Saca la vista vertical, la horizontal, un salto con «n» en cada una, la vista
en un ancho de teléfono y la vista con el tema oscuro, y falla si la página
tira errores de JavaScript o si la navegación no responde.
"""

import argparse
import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright


def _cuenta(pagina: Page) -> str:
    """El texto de la cuenta de cambios."""
    return pagina.locator("#cuenta").inner_text()


_POSICIONES: str = (
    "[window.scrollY].concat(Array.from(document.querySelectorAll('.panel'), (panel) => panel.scrollTop)).join()"
)


def _esperarQuieto(pagina: Page) -> None:
    """Espera que termine un desplazamiento suave: que la ventana y los
    paneles dejen de moverse."""
    anterior: str = ""
    for _ in range(40):
        pagina.wait_for_timeout(100)
        actual: str = pagina.evaluate(_POSICIONES)
        if actual == anterior:
            break
        anterior = actual
    pagina.wait_for_timeout(100)


def _probarClics(pagina: Page) -> list[str]:
    """Prueba los controles con el ratón: las flechas de la cabecera, una
    marca del minimapa y un enlace de párrafo movido."""
    problemas: list[str] = []
    marcas: int = pagina.locator(".minimapa__marca").count()
    if marcas == 0:
        return problemas
    pagina.evaluate("window.scrollTo(0, 0)")
    _esperarQuieto(pagina)
    pagina.click("#boton_siguiente")
    _esperarQuieto(pagina)
    if not _cuenta(pagina).startswith("1 de"):
        problemas.append(f"la flecha › de la cabecera no llevó al primer cambio: {_cuenta(pagina)!r}")
    ultima = pagina.locator(".minimapa__marca").nth(marcas - 1)
    caja = ultima.bounding_box()
    if caja:
        pagina.mouse.click(caja["x"] + caja["width"] / 2, caja["y"] + max(1, caja["height"] / 2))
        _esperarQuieto(pagina)
        if not _cuenta(pagina).startswith(f"{marcas} de"):
            problemas.append(f"la última marca del minimapa no llevó al último cambio: {_cuenta(pagina)!r}")
    movido = pagina.locator("a.movido").first
    if movido.count():
        antes: float = pagina.evaluate("window.scrollY")
        movido.scroll_into_view_if_needed()
        movido.click()
        _esperarQuieto(pagina)
        if pagina.locator(".destello").count() == 0 and pagina.evaluate("window.scrollY") == antes:
            problemas.append("el enlace de un párrafo movido no llevó a su contraparte")
    return problemas


def capturar(ruta_html: Path, carpeta: Path, prefijo: str) -> list[str]:
    """Saca las capturas y devuelve los problemas encontrados."""
    problemas: list[str] = []
    carpeta.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        navegador = playwright.chromium.launch()
        pagina: Page = navegador.new_page(viewport={"width": 1440, "height": 900})
        pagina.on("pageerror", lambda error: problemas.append(f"error de JavaScript: {error}"))
        pagina.on(
            "console",
            lambda mensaje: problemas.append(f"consola: {mensaje.text}") if mensaje.type == "error" else None,
        )
        pagina.goto(ruta_html.resolve().as_uri())
        pagina.wait_for_timeout(300)
        pagina.screenshot(path=str(carpeta / f"{prefijo}-1-vertical.png"))
        cuenta_inicial: str = _cuenta(pagina)

        pagina.keyboard.press("n")
        _esperarQuieto(pagina)
        pagina.screenshot(path=str(carpeta / f"{prefijo}-2-vertical-salto-n.png"))
        if _cuenta(pagina) == cuenta_inicial and "Sin cambios" not in cuenta_inicial:
            problemas.append("la tecla n no movió la cuenta en la vista vertical")
        pagina.keyboard.press("n")
        _esperarQuieto(pagina)
        pagina.screenshot(path=str(carpeta / f"{prefijo}-3-vertical-salto-n-2.png"))

        pagina.keyboard.press("v")
        pagina.wait_for_timeout(400)
        if not pagina.evaluate("document.documentElement.classList.contains('modo-horizontal')"):
            problemas.append("la tecla v no pasó al corte horizontal")
        pagina.screenshot(path=str(carpeta / f"{prefijo}-4-horizontal.png"))
        pagina.keyboard.press("n")
        _esperarQuieto(pagina)
        pagina.screenshot(path=str(carpeta / f"{prefijo}-5-horizontal-salto-n.png"))
        pagina.mouse.move(720, 700)
        pagina.mouse.wheel(0, 600)
        pagina.wait_for_timeout(400)
        pagina.screenshot(path=str(carpeta / f"{prefijo}-6-horizontal-rueda-abajo.png"))
        pagina.keyboard.press("v")
        pagina.wait_for_timeout(300)
        problemas.extend(_probarClics(pagina))

        movil: Page = navegador.new_page(viewport={"width": 390, "height": 844})
        movil.on("pageerror", lambda error: problemas.append(f"error de JavaScript (teléfono): {error}"))
        movil.goto(ruta_html.resolve().as_uri())
        movil.wait_for_timeout(300)
        movil.keyboard.press("n")
        _esperarQuieto(movil)
        movil.screenshot(path=str(carpeta / f"{prefijo}-7-telefono.png"))

        oscura: Page = navegador.new_page(viewport={"width": 1440, "height": 900}, color_scheme="dark")
        oscura.goto(ruta_html.resolve().as_uri())
        oscura.wait_for_timeout(300)
        oscura.keyboard.press("n")
        _esperarQuieto(oscura)
        oscura.screenshot(path=str(carpeta / f"{prefijo}-8-oscuro.png"))
        navegador.close()
    return problemas


def principal() -> int:
    """Corre las capturas y muestra los problemas."""
    analizador = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    analizador.add_argument("html", type=Path)
    analizador.add_argument("carpeta", type=Path)
    analizador.add_argument("--prefijo", default="docomp")
    opciones = analizador.parse_args()
    problemas: list[str] = capturar(opciones.html, opciones.carpeta, opciones.prefijo)
    for problema in problemas:
        print(problema, file=sys.stderr)
    print(f"{len(problemas)} problemas; capturas en {opciones.carpeta}")
    return 1 if problemas else 0


if __name__ == "__main__":
    sys.exit(principal())

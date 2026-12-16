# docomp

Compara dos documentos párrafo por párrafo y muestra los cambios en el navegador, con los dos documentos en paralelo: el mismo párrafo queda siempre a la misma altura.

Lee `.docx`, `.pdf` y `.txt` (también `.md`), y los dos documentos pueden tener formatos distintos: un Word contra un PDF anda. La página que genera es un solo archivo HTML, sin servidor ni nada que se baje de internet.

## Instalación

Hace falta Python 3.11 o más nuevo.

```sh
cd ~/code/chaska/docomp
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -e .
ln -s "$PWD/.venv/bin/docomp" ~/.local/bin/docomp   # opcional: para tenerlo en el PATH
```

## Uso

```sh
docomp original.docx nuevo.pdf
docomp                                  # sin documentos: los pide en una ventana
```

Abre la comparación en el navegador (con `xdg-open`). Para guardarla en vez de abrirla:

```sh
docomp original.docx nuevo.docx -o comparacion.html
```

En la página:

| Tecla | Qué hace |
|---|---|
| `n` o `→` | Va al cambio siguiente |
| `p` o `←` | Va al cambio anterior |
| `v` | Pasa del corte vertical (original a la izquierda, nuevo a la derecha) al horizontal (original arriba, nuevo abajo) y vuelta |

La tira del costado derecho marca dónde hay cambios: un clic en una marca lleva a ese cambio, y un clic o un arrastre en otro lugar lleva a esa altura del documento. Arriba están los dos nombres de archivo, la cuenta de cambios con sus flechas y el botón para cambiar de corte.

Los colores:

- **Verde muy claro:** el párrafo está igual en los dos.
- **Amarillo:** el párrafo cambió. Adentro, lo que se fue va en rojo tachado y lo que entró, en verde.
- **Rojo:** el párrafo se borró; está solo en el original.
- **Azul:** el párrafo se agregó; está solo en el nuevo.
- **Violeta:** el párrafo se movió de lugar; el enlace «movido» lleva a la otra posición.
- **Franja rayada:** el corte, el lugar del otro documento donde falta lo borrado o lo agregado.

## Decisiones

- Un cambio es un bloque de párrafos seguidos que no están iguales; `n` y `p` saltan de bloque en bloque. Al abrir, la cuenta muestra el total; después, en qué cambio se está.
- Las flechas laterales saltan entre cambios; las verticales siguen moviendo la página como siempre. Junto a la cuenta hay dos flechas para hacer lo mismo sin teclado.
- En una pantalla angosta (menos de 640 px) la página arranca en corte horizontal.
- En el corte vertical, la fila de un párrafo borrado ocupa su alto en los dos lados, porque eso es lo que mantiene cada párrafo a la misma altura que su par; la franja del corte va arriba del hueco. En el corte horizontal la franja no ocupa el alto del párrafo.
- Los saltos cercanos se desplazan con suavidad; los de más de una pantalla y media son directos, para no esperar.
- Para comparar se ignoran los espacios, el tipo de comillas y de guiones y las viñetas. El número de un ítem de lista sirve para emparejar («3. Foo» con «4. Foo») pero se muestra como cambio.
- Un párrafo parecido (más de la mitad igual) es el mismo párrafo cambiado. En los tramos largos sin párrafos iguales, la búsqueda de parecidos se acota a ventanas, para que un documento grande no se trabe.
- Solo se marca como movido el párrafo que aparece con el mismo texto en otro lugar; si además cambió, queda como borrado y agregado.
- Word: entran los cambios controlados aceptados, y los ítems con viñeta llevan «•». La numeración automática no se reproduce, y quedan afuera los encabezados, los pies, las notas y los cuadros de texto.
- PDF: se reconstruyen los párrafos (se unen los renglones, se deshace el guion de fin de línea y se pegan los párrafos partidos entre páginas o por notas al pie) y se sacan los encabezados, los pies y los números de página que se repiten. Las tablas se leen fila por fila solo si tienen bordes. Un PDF escaneado, sin texto, da error: docomp no hace OCR.
- Texto: la codificación se detecta sola (UTF-8, UTF-16, Windows-1252, DOS y Mac). Un `#` al principio marca un título y las líneas entre `|` son filas de tabla, como en Markdown.
- El tema claro u oscuro sigue al del sistema.
- PyMuPDF va en la versión 1.x: la 2.x agrega unos 200 MB de dependencias de análisis de diseño que docomp no usa.

## Rendimiento

En una computadora de escritorio, un PDF de 126 páginas contra su versión modificada tarda 1 s, y uno de 335 páginas, 3 s; la página resultante abre en menos de 1 s y los saltos responden en unos 40 ms. Se mide con:

```sh
.venv/bin/python pruebas/medir.py --paginas 150
```

## Desarrollo

```sh
.venv/bin/pip install -e '.[pruebas]'
.venv/bin/pytest                                  # pruebas
.venv/bin/python pruebas/ejemplos/generar.py      # regenera los ejemplos de pruebas/ejemplos
python pruebas/capturas.py pagina.html carpeta/   # capturas, con un Python que tenga Playwright
```

## Pendiente

- Soporte para Excel (pedido por Hermes para más adelante).

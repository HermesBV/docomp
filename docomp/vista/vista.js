// @ts-check
/**
 * @fileoverview Navegación de la comparación de docomp.
 *
 * Arma las dos vistas a partir de los datos en línea (la vertical al cargar,
 * la horizontal la primera vez que se pide), lleva la cuenta de cambios,
 * salta entre ellos con el teclado, los botones y el minimapa, y sincroniza
 * el desplazamiento de los dos paneles de la vista horizontal.
 */

'use strict';

/**
 * Un tramo del diff por palabras: igual en los dos lados (con el texto de la
 * derecha aparte si difiere), solo a la izquierda o solo a la derecha.
 * @typedef {['=', string, string=] | ['-', string] | ['+', string]} Segmento
 */

/**
 * Una fila de la comparación, tal como la escribe docomp en la página.
 * @typedef {Object} FilaDatos
 * @property {'i'|'c'|'b'|'a'} t - Tipo: igual, cambiado, borrado o agregado
 * @property {string} [a] - Texto de la izquierda
 * @property {string} [b] - Texto de la derecha; en una fila igual, solo si difiere
 * @property {number} [na] - Nivel de título de la izquierda
 * @property {number} [nb] - Nivel de título de la derecha
 * @property {number} [ta] - 1 si la izquierda es una fila de tabla
 * @property {number} [tb] - 1 si la derecha es una fila de tabla
 * @property {Segmento[]} [d] - Diff por palabras de una fila cambiada
 * @property {number} [m] - Índice de la fila con la contraparte de un párrafo movido
 */

/**
 * @typedef {Object} Datos
 * @property {FilaDatos[]} filas - Las filas en orden de lectura
 * @property {[number, number][]} bloques - Primera fila y fila siguiente a la última de cada cambio
 * @property {string} resumen - La cuenta de párrafos por tipo, para el título de la cuenta
 */

/**
 * Lo que la navegación necesita de la vista activa, medido en coordenadas
 * del contenido (0 es el principio del documento).
 * @typedef {Object} Visor
 * @property {() => number} posicion - El contenido que está arriba de todo de lo visible
 * @property {() => number} visible - El alto visible
 * @property {() => number} maximo - La posición más baja a la que se puede llegar
 * @property {(y: number, suave: boolean) => void} desplazarA - Lleva la posición a y
 * @property {EventTarget} desplazador - Lo que emite los eventos de desplazamiento
 */

/**
 * @typedef {Object} Geometria
 * @property {number[]} topes - El tope de cada fila en la vista activa (en la horizontal, en el panel original)
 * @property {number[]} altos - El alto de cada fila en la vista activa
 * @property {number} total - El alto de todo el contenido
 * @property {number[]} topes_bloques - El tope de cada cambio
 * @property {number[]} unidades_original - En la horizontal, el tope de cada unidad de sincronización en el panel original, más el final
 * @property {number[]} unidades_nuevo - Lo mismo en el panel nuevo
 */

const DOCOMP = (function () {
    'use strict';

    // === PRIVADO ===

    /** @type {number} Fracción del alto visible a la que queda un cambio al saltar */
    const FRACCION_ANCLA = 0.25;
    /** @type {number} Ancho en px por debajo del cual se arranca en corte horizontal */
    const ANCHO_ESTRECHO = 640;
    /** @type {number} Distancia en px del minimapa dentro de la cual un clic va a la marca */
    const TOLERANCIA_MARCA = 8;
    /** @type {number} Espera máxima en ms del fin de un desplazamiento suave */
    const ESPERA_DESPLAZAMIENTO = 1500;
    /** @type {number} Distancia máxima, en altos visibles, de un salto suave; más lejos, el salto es directo */
    const ALCANCE_SUAVE = 1.5;
    /** @type {Record<string, string>} */
    const NOMBRES_TIPO = { i: 'igual', c: 'cambiado', b: 'borrado', a: 'agregado' };
    /** @type {RegExp} */
    const SEPARADOR_CELDAS = /\s*│\s*/;

    /** @type {Datos} */
    let _datos = { filas: [], bloques: [], resumen: '' };
    /** @type {'vertical'|'horizontal'} */
    let _vista = 'vertical';
    /** @type {number} Índice del cambio al que se saltó por última vez, o -1 */
    let _actual = -1;
    /** @type {number} Posición en la que quedó el último salto */
    let _posicion_tras_salto = -1;
    /** @type {boolean} */
    let _desplazando = false;
    /** @type {number} */
    let _temporizador = 0;
    /** @type {boolean} */
    let _cuadro_pendiente = false;
    /** @type {Geometria|null} */
    let _geometria = null;

    /** @type {HTMLElement} */
    let _principal;
    /** @type {HTMLElement} */
    let _contenedor_vertical;
    /** @type {HTMLElement[]} */
    let _filas_verticales = [];
    /** @type {HTMLElement|null} */
    let _panel_original = null;
    /** @type {HTMLElement|null} */
    let _panel_nuevo = null;
    /** @type {HTMLElement[]} */
    let _filas_original = [];
    /** @type {HTMLElement[]} */
    let _filas_nuevo = [];
    /** @type {HTMLElement|null} */
    let _panel_activo = null;
    /** @type {number[]} Fila en la que empieza cada unidad de sincronización */
    let _inicio_unidades = [];
    /** @type {HTMLElement[]} */
    let _marcas = [];
    /** @type {boolean} */
    let _arrastrando_minimapa = false;

    /**
     * Busca un elemento que la página tiene sí o sí.
     * @param {string} id
     * @returns {HTMLElement}
     */
    function _elemento(id) {
        const elemento = document.getElementById(id);
        if (!elemento) {
            throw new Error(`docomp: falta el elemento #${id}`);
        }
        return elemento;
    }

    /**
     * El último índice de un arreglo ordenado cuyo valor es menor o igual a y.
     * @param {number[]} valores
     * @param {number} y
     * @returns {number} -1 si todos son mayores
     */
    function _ultimoHasta(valores, y) {
        let desde = 0;
        let hasta = valores.length - 1;
        let resultado = -1;
        while (desde <= hasta) {
            const medio = (desde + hasta) >> 1;
            if (valores[medio] <= y) {
                resultado = medio;
                desde = medio + 1;
            } else {
                hasta = medio - 1;
            }
        }
        return resultado;
    }

    /**
     * Verdadero si el usuario pidió menos movimiento.
     * @returns {boolean}
     */
    function _movimientoReducido() {
        return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    }

    // --- Armado del texto ---

    /**
     * Agrega texto a un elemento; en una fila de tabla, con los separadores de celda marcados.
     * @param {HTMLElement} destino
     * @param {string} texto
     * @param {boolean} es_tabla
     * @returns {void}
     */
    function _agregarTexto(destino, texto, es_tabla) {
        if (!es_tabla) {
            destino.append(texto);
            return;
        }
        texto.split(SEPARADOR_CELDAS).forEach((parte, indice) => {
            if (indice > 0) {
                const separador = document.createElement('span');
                separador.className = 'separador';
                separador.textContent = '│';
                destino.append(separador);
            }
            destino.append(parte);
        });
    }

    /**
     * Agrega un tramo marcado (borrado o agregado), con el espacio final afuera de la marca.
     * @param {HTMLElement} destino
     * @param {'del'|'ins'} etiqueta
     * @param {string} texto
     * @param {boolean} es_tabla
     * @returns {void}
     */
    function _agregarMarcado(destino, etiqueta, texto, es_tabla) {
        const partes = /^([\s\S]*?)(\s*)$/.exec(texto);
        const cuerpo = partes ? partes[1] : texto;
        const espacio = partes ? partes[2] : '';
        const marca = document.createElement(etiqueta);
        _agregarTexto(marca, cuerpo, es_tabla);
        destino.append(marca);
        if (espacio) {
            destino.append(espacio);
        }
    }

    /**
     * Arma el párrafo de un lado de una fila.
     * @param {FilaDatos} fila
     * @param {'a'|'b'} lado
     * @param {number} indice - Índice de la fila, para el enlace de un movido
     * @returns {HTMLElement|null} null si el párrafo no está de ese lado
     */
    function _crearParrafo(fila, lado, indice) {
        if ((fila.t === 'b' && lado === 'b') || (fila.t === 'a' && lado === 'a')) {
            return null;
        }
        const nivel = (lado === 'a' ? fila.na : fila.nb) || 0;
        const es_tabla = (lado === 'a' ? fila.ta : fila.tb) === 1;
        const parrafo = document.createElement('div');
        parrafo.className = 'parrafo';
        if (nivel) {
            parrafo.classList.add(`parrafo--n${Math.min(nivel, 4)}`);
        }
        if (es_tabla) {
            parrafo.classList.add('parrafo--tabla');
        }
        if (fila.t !== 'i') {
            const etiqueta = document.createElement('span');
            etiqueta.className = 'sr-only';
            etiqueta.textContent = fila.m !== undefined ? 'Movido: ' : `${NOMBRES_TIPO[fila.t]}: `;
            parrafo.append(etiqueta);
        }
        if (fila.t === 'c') {
            for (const segmento of fila.d || []) {
                if (segmento[0] === '=') {
                    _agregarTexto(parrafo, lado === 'b' && segmento[2] !== undefined ? segmento[2] : segmento[1], es_tabla);
                } else if (segmento[0] === '-' && lado === 'a') {
                    _agregarMarcado(parrafo, 'del', segmento[1], es_tabla);
                } else if (segmento[0] === '+' && lado === 'b') {
                    _agregarMarcado(parrafo, 'ins', segmento[1], es_tabla);
                }
            }
        } else {
            const texto = lado === 'a' ? fila.a : (fila.b !== undefined ? fila.b : fila.a);
            _agregarTexto(parrafo, texto || '', es_tabla);
        }
        if (fila.m !== undefined) {
            parrafo.append(_crearEnlaceMovido(fila.m, indice, lado));
        }
        return parrafo;
    }

    /**
     * El enlace de un párrafo movido a su contraparte.
     * @param {number} destino - Índice de la fila de la contraparte
     * @param {number} indice - Índice de la fila propia
     * @param {'a'|'b'} lado
     * @returns {HTMLAnchorElement}
     */
    function _crearEnlaceMovido(destino, indice, lado) {
        const enlace = document.createElement('a');
        enlace.className = 'movido';
        enlace.href = `#f${destino}`;
        enlace.dataset.destino = String(destino);
        enlace.textContent = destino > indice ? 'movido ↓' : 'movido ↑';
        enlace.title = lado === 'a' ? 'Ir a donde quedó en el nuevo' : 'Ir a donde estaba en el original';
        return enlace;
    }

    /**
     * Verdadero si la fila es la primera de una racha del mismo tipo, que es
     * donde va la franja del corte.
     * @param {number} indice
     * @returns {boolean}
     */
    function _abreRacha(indice) {
        const filas = _datos.filas;
        return indice === 0 || filas[indice - 1].t !== filas[indice].t;
    }

    /**
     * La clase de tono de una fila: su tipo, o «movido».
     * @param {FilaDatos} fila
     * @returns {string}
     */
    function _tono(fila) {
        return fila.m !== undefined ? 'movido' : NOMBRES_TIPO[fila.t];
    }

    // --- Vista vertical ---

    /**
     * Arma la grilla de la vista vertical: una fila con dos celdas por par de párrafos.
     * @returns {void}
     */
    function _construirVertical() {
        _contenedor_vertical = document.createElement('div');
        _contenedor_vertical.className = 'comparacion__vertical';
        const fragmento = document.createDocumentFragment();
        _datos.filas.forEach((fila, indice) => {
            const elemento = document.createElement('div');
            elemento.className = `fila fila--${NOMBRES_TIPO[fila.t]}`;
            if (fila.m !== undefined) {
                elemento.classList.add('fila--movido');
            }
            elemento.id = `f${indice}`;
            elemento.dataset.i = String(indice);
            for (const lado of /** @type {('a'|'b')[]} */ (['a', 'b'])) {
                const celda = document.createElement('div');
                celda.className = `celda celda--${lado}`;
                const parrafo = _crearParrafo(fila, lado, indice);
                if (parrafo) {
                    celda.append(parrafo);
                } else {
                    celda.classList.add('celda--hueco');
                    celda.setAttribute('aria-hidden', 'true');
                    if (_abreRacha(indice)) {
                        celda.classList.add('celda--corte');
                    }
                }
                elemento.append(celda);
            }
            fragmento.append(elemento);
            _filas_verticales.push(elemento);
        });
        _contenedor_vertical.append(fragmento);
        _principal.append(_contenedor_vertical);
    }

    // --- Vista horizontal ---

    /**
     * Arma un panel de la vista horizontal con los párrafos de un lado; los
     * del otro lado dejan una franja de corte (la primera de cada racha) o un
     * marcador sin alto, para que cada fila tenga su elemento en los dos paneles.
     * @param {'a'|'b'} lado
     * @param {string} rotulo - El nombre del archivo, para el panel de abajo
     * @param {HTMLElement[]} destino - Donde se guardan los elementos de cada fila
     * @returns {HTMLElement}
     */
    function _construirPanel(lado, rotulo, destino) {
        const panel = document.createElement('section');
        panel.className = `panel panel--${lado === 'a' ? 'original' : 'nuevo'}`;
        panel.tabIndex = 0;
        panel.setAttribute('aria-label', lado === 'a' ? `Original: ${rotulo}` : `Nuevo: ${rotulo}`);
        if (lado === 'b') {
            const etiqueta = document.createElement('div');
            etiqueta.className = 'panel__rotulo';
            etiqueta.textContent = rotulo;
            etiqueta.title = `Nuevo: ${rotulo}`;
            panel.append(etiqueta);
        }
        const contenido = document.createElement('div');
        contenido.className = 'panel__contenido';
        const fragmento = document.createDocumentFragment();
        _datos.filas.forEach((fila, indice) => {
            const bloque = document.createElement('div');
            bloque.dataset.i = String(indice);
            const parrafo = _crearParrafo(fila, lado, indice);
            if (parrafo) {
                bloque.className = `bloque bloque--${_tono(fila)}`;
                bloque.append(parrafo);
            } else if (_abreRacha(indice)) {
                bloque.className = `bloque bloque--corte bloque--corte-${_tono(fila)}`;
                bloque.setAttribute('aria-hidden', 'true');
            } else {
                bloque.className = 'bloque bloque--ausente';
                bloque.setAttribute('aria-hidden', 'true');
            }
            fragmento.append(bloque);
            destino.push(bloque);
        });
        contenido.append(fragmento);
        panel.append(contenido);
        return panel;
    }

    /**
     * Arma la vista horizontal la primera vez que se pide.
     * @returns {void}
     */
    function _construirHorizontal() {
        if (_panel_original) {
            return;
        }
        const nombres = document.querySelectorAll('.cabecera__nombre');
        const nombre_original = nombres[0] ? nombres[0].textContent || '' : '';
        const nombre_nuevo = nombres[1] ? nombres[1].textContent || '' : '';
        _panel_original = _construirPanel('a', nombre_original, _filas_original);
        _panel_nuevo = _construirPanel('b', nombre_nuevo, _filas_nuevo);
        _principal.append(_panel_original, _panel_nuevo);
        _inicio_unidades = [];
        _datos.filas.forEach((fila, indice) => {
            const emparejada = fila.t === 'i' || fila.t === 'c';
            const anterior = indice > 0 ? _datos.filas[indice - 1] : null;
            if (indice === 0 || emparejada || (anterior && (anterior.t === 'i' || anterior.t === 'c'))) {
                _inicio_unidades.push(indice);
            }
        });
        for (const panel of [_panel_original, _panel_nuevo]) {
            const activar = () => { _panel_activo = panel; };
            panel.addEventListener('pointerenter', activar);
            panel.addEventListener('pointerdown', activar);
            panel.addEventListener('wheel', activar, { passive: true });
            panel.addEventListener('touchstart', activar, { passive: true });
            panel.addEventListener('focus', activar);
            panel.addEventListener('scroll', () => { _alDesplazar(panel); }, { passive: true });
        }
        _panel_activo = _panel_original;
    }

    /**
     * Lleva el panel que no se está moviendo a la misma fila que el que sí,
     * a la altura del ancla. Las filas que solo están de un lado se recorren
     * como una unidad, así el panel que tiene la franja avanza despacio
     * mientras el otro recorre el párrafo entero.
     * @param {HTMLElement} origen
     * @returns {void}
     */
    function _sincronizar(origen) {
        const geometria = _medir();
        const es_original = origen === _panel_original;
        const destino = es_original ? _panel_nuevo : _panel_original;
        if (!destino) {
            return;
        }
        const desde = es_original ? geometria.unidades_original : geometria.unidades_nuevo;
        const hacia = es_original ? geometria.unidades_nuevo : geometria.unidades_original;
        const y = origen.scrollTop + _margenSuperior(origen) + _altoVisiblePanel(origen) * FRACCION_ANCLA;
        const unidad = Math.max(0, Math.min(_ultimoHasta(desde, y), desde.length - 2));
        const alto_desde = desde[unidad + 1] - desde[unidad];
        const fraccion = alto_desde > 0 ? Math.min(1, Math.max(0, (y - desde[unidad]) / alto_desde)) : 0;
        const objetivo = hacia[unidad] + fraccion * (hacia[unidad + 1] - hacia[unidad]);
        destino.scrollTop = objetivo - _margenSuperior(destino) - _altoVisiblePanel(destino) * FRACCION_ANCLA;
    }

    /**
     * El alto del rótulo fijo de un panel, que tapa el principio de lo visible.
     * @param {HTMLElement} panel
     * @returns {number}
     */
    function _margenSuperior(panel) {
        const rotulo = panel.querySelector('.panel__rotulo');
        return rotulo instanceof HTMLElement ? rotulo.offsetHeight : 0;
    }

    /**
     * El alto visible de un panel, sin el rótulo.
     * @param {HTMLElement} panel
     * @returns {number}
     */
    function _altoVisiblePanel(panel) {
        return panel.clientHeight - _margenSuperior(panel);
    }

    // --- Geometría y visor ---

    /**
     * El alto de la cabecera fija.
     * @returns {number}
     */
    function _altoCabecera() {
        const cabecera = document.querySelector('.cabecera');
        return cabecera instanceof HTMLElement ? cabecera.offsetHeight : 0;
    }

    /**
     * El visor de la vista activa: en la vertical, la ventana; en la
     * horizontal, el panel del original, que conduce los saltos.
     * @returns {Visor}
     */
    function _visor() {
        if (_vista === 'horizontal' && _panel_original) {
            const panel = _panel_original;
            return {
                posicion: () => panel.scrollTop,
                visible: () => panel.clientHeight,
                maximo: () => panel.scrollHeight - panel.clientHeight,
                desplazarA: (y, suave) => {
                    _panel_activo = panel;
                    panel.scrollTo({ top: y, behavior: suave ? 'smooth' : 'auto' });
                },
                desplazador: panel,
            };
        }
        const desfase = () => _principal.offsetTop - _altoCabecera();
        return {
            posicion: () => window.scrollY - desfase(),
            visible: () => window.innerHeight - _altoCabecera(),
            maximo: () => document.documentElement.scrollHeight - window.innerHeight - desfase(),
            desplazarA: (y, suave) => {
                window.scrollTo({ top: y + desfase(), behavior: suave ? 'smooth' : 'auto' });
            },
            desplazador: window,
        };
    }

    /**
     * Mide la vista activa, o devuelve la medida guardada si sigue valiendo.
     * @returns {Geometria}
     */
    function _medir() {
        if (_geometria) {
            return _geometria;
        }
        const horizontal = _vista === 'horizontal' && _panel_original && _panel_nuevo;
        const elementos = horizontal ? _filas_original : _filas_verticales;
        const topes = elementos.map((elemento) => elemento.offsetTop);
        const altos = elementos.map((elemento) => elemento.offsetHeight);
        /** @type {number[]} */
        let unidades_original = [];
        /** @type {number[]} */
        let unidades_nuevo = [];
        let total = _contenedor_vertical.offsetHeight + _contenedor_vertical.offsetTop;
        if (horizontal && _panel_original && _panel_nuevo) {
            const fin_original = _panel_original.scrollHeight;
            const fin_nuevo = _panel_nuevo.scrollHeight;
            unidades_original = _inicio_unidades.map((fila) => topes[fila]).concat([fin_original]);
            unidades_nuevo = _inicio_unidades.map((fila) => _filas_nuevo[fila].offsetTop).concat([fin_nuevo]);
            total = fin_original;
        }
        const topes_bloques = _datos.bloques.map(([inicio]) => topes[inicio]);
        _geometria = { topes, altos, total, topes_bloques, unidades_original, unidades_nuevo };
        return _geometria;
    }

    /**
     * El tope de un cambio en la vista activa.
     * @param {number} bloque
     * @returns {number}
     */
    function _topeBloque(bloque) {
        return _medir().topes_bloques[bloque];
    }

    /**
     * La altura del contenido en la que se lee: la del ancla en lo visible,
     * o el principio si la vista está arriba de todo (así, al abrir, ningún
     * cambio cuenta como pasado y n lleva al primero).
     * @returns {number}
     */
    function _ancla() {
        const visor = _visor();
        const posicion = visor.posicion();
        return posicion <= 1 ? posicion : posicion + visor.visible() * FRACCION_ANCLA;
    }

    /**
     * Verdadero si lo que se ve sigue siendo el último salto: un desplazamiento
     * suave en curso o la vista quieta donde la dejó el salto.
     * @returns {boolean}
     */
    function _saltoVigente() {
        const quieta = Math.abs(_visor().posicion() - _posicion_tras_salto) < 2;
        return _actual >= 0 && (_desplazando || quieta);
    }

    /**
     * El último cambio que empieza arriba del ancla, o -1.
     * @returns {number}
     */
    function _bloqueEnAncla() {
        return _ultimoHasta(_medir().topes_bloques, _ancla() + 2);
    }

    // --- Navegación ---

    /**
     * El cambio al que lleva un paso en una dirección: si no se movió nada
     * desde el último salto, el contiguo a ese; si no, el más cercano al
     * ancla en esa dirección.
     * @param {1|-1} direccion
     * @returns {number} -1 si no hay cambio en esa dirección
     */
    function _objetivo(direccion) {
        const cantidad = _datos.bloques.length;
        if (_saltoVigente()) {
            const objetivo = _actual + direccion;
            return objetivo >= 0 && objetivo < cantidad ? objetivo : -1;
        }
        const topes = _medir().topes_bloques;
        const ancla = _ancla();
        if (direccion > 0) {
            const siguiente = _ultimoHasta(topes, ancla + 2) + 1;
            return siguiente < cantidad ? siguiente : -1;
        }
        return _ultimoHasta(topes, ancla - 2.001);
    }

    /**
     * Salta al cambio siguiente o al anterior.
     * @param {1|-1} direccion
     * @returns {void}
     */
    function _paso(direccion) {
        const objetivo = _objetivo(direccion);
        if (objetivo >= 0) {
            _irABloque(objetivo);
        }
    }

    /**
     * Lleva un cambio a la altura del ancla y lo marca como el actual.
     * @param {number} bloque
     * @returns {void}
     */
    function _irABloque(bloque) {
        _actual = bloque;
        _llevarAlAncla(_topeBloque(bloque));
        _marcarActual();
        _anunciar(bloque);
        _programarCuadro();
    }

    /**
     * Lleva una altura del contenido a la altura del ancla.
     * @param {number} y
     * @returns {void}
     */
    function _llevarAlAncla(y) {
        const visor = _visor();
        const destino = Math.max(0, Math.min(visor.maximo(), y - visor.visible() * FRACCION_ANCLA));
        _posicion_tras_salto = destino;
        const distancia = Math.abs(visor.posicion() - destino);
        const suave = !_movimientoReducido() && distancia > 1 && distancia <= visor.visible() * ALCANCE_SUAVE;
        if (suave) {
            _desplazando = true;
            window.clearTimeout(_temporizador);
            _temporizador = window.setTimeout(_terminarDesplazamiento, ESPERA_DESPLAZAMIENTO);
            visor.desplazador.addEventListener('scrollend', _terminarDesplazamiento, { once: true });
        }
        visor.desplazarA(destino, suave);
    }

    /**
     * Marca el fin de un desplazamiento suave.
     * @returns {void}
     */
    function _terminarDesplazamiento() {
        _desplazando = false;
        window.clearTimeout(_temporizador);
        _programarCuadro();
    }

    /**
     * Marca las filas y la marca del minimapa del cambio actual.
     * @returns {void}
     */
    function _marcarActual() {
        for (const marcada of document.querySelectorAll('.actual')) {
            marcada.classList.remove('actual');
        }
        if (_actual < 0) {
            return;
        }
        const [inicio, fin] = _datos.bloques[_actual];
        for (let fila = inicio; fila < fin; fila++) {
            for (const elementos of [_filas_verticales, _filas_original, _filas_nuevo]) {
                if (elementos[fila]) {
                    elementos[fila].classList.add('actual');
                }
            }
        }
        if (_marcas[_actual]) {
            _marcas[_actual].classList.add('actual');
        }
    }

    /**
     * Anuncia el cambio al lector de pantalla.
     * @param {number} bloque
     * @returns {void}
     */
    function _anunciar(bloque) {
        const [inicio, fin] = _datos.bloques[bloque];
        const tipos = new Set(_datos.filas.slice(inicio, fin).map((fila) => NOMBRES_TIPO[fila.t]));
        _elemento('anuncio').textContent =
            `Cambio ${bloque + 1} de ${_datos.bloques.length}: ${Array.from(tipos).join(' y ')}`;
    }

    /**
     * Va a la fila de la contraparte de un párrafo movido y la hace destellar.
     * @param {number} fila
     * @returns {void}
     */
    function _irAFila(fila) {
        const bloque = _datos.bloques.findIndex(([inicio, fin]) => fila >= inicio && fila < fin);
        _actual = bloque;
        _llevarAlAncla(_medir().topes[fila]);
        _marcarActual();
        const elementos = _vista === 'horizontal'
            ? [_filas_original[fila], _filas_nuevo[fila]]
            : [_filas_verticales[fila]];
        for (const elemento of elementos) {
            if (elemento && elemento.querySelector('.parrafo')) {
                elemento.classList.remove('destello');
                // Leer el ancho fuerza el cálculo y reinicia la animación
                void elemento.offsetWidth;
                elemento.classList.add('destello');
            }
        }
        _programarCuadro();
    }

    // --- Cambio de vista ---

    /**
     * Pasa de una vista a la otra conservando la fila que se está leyendo.
     * @returns {void}
     */
    function _cambiarVista() {
        const geometria = _medir();
        const ancla = _ancla();
        const fila = Math.max(0, _ultimoHasta(geometria.topes, ancla));
        const alto = geometria.altos[fila] || 1;
        const fraccion = geometria.topes.length ? Math.min(1, Math.max(0, (ancla - geometria.topes[fila]) / alto)) : 0;

        _vista = _vista === 'vertical' ? 'horizontal' : 'vertical';
        if (_vista === 'horizontal') {
            _construirHorizontal();
            window.scrollTo(0, 0);
        }
        const horizontal = _vista === 'horizontal';
        document.documentElement.classList.toggle('modo-horizontal', horizontal);
        _principal.classList.toggle('comparacion--horizontal', horizontal);
        _contenedor_vertical.hidden = horizontal;
        if (_panel_original && _panel_nuevo) {
            _panel_original.hidden = !horizontal;
            _panel_nuevo.hidden = !horizontal;
        }
        _geometria = null;
        _actualizarBotonVista();

        const nueva = _medir();
        if (nueva.topes.length) {
            const visor = _visor();
            const y = nueva.topes[fila] + fraccion * (nueva.altos[fila] || 0);
            visor.desplazarA(Math.max(0, y - visor.visible() * FRACCION_ANCLA), false);
            if (horizontal && _panel_original) {
                _sincronizar(_panel_original);
            }
        }
        if (horizontal && _panel_original) {
            // Con el foco en el panel, las teclas de desplazamiento (espacio, Av Pág) lo mueven
            _panel_original.focus({ preventScroll: true });
        }
        _posicion_tras_salto = _actual >= 0 ? _visor().posicion() : -1;
        _dibujarMinimapa();
        _programarCuadro();
    }

    /**
     * Pone el texto del botón de vista según la vista a la que lleva.
     * @returns {void}
     */
    function _actualizarBotonVista() {
        const boton = _elemento('boton_vista');
        const etiqueta = _vista === 'vertical'
            ? 'Pasar al corte horizontal (v)'
            : 'Pasar al corte vertical (v)';
        boton.setAttribute('aria-label', etiqueta);
        boton.title = etiqueta;
    }

    // --- Cuenta, botones y minimapa ---

    /**
     * Pide actualizar la cuenta y el minimapa en el próximo cuadro.
     * @returns {void}
     */
    function _programarCuadro() {
        if (_cuadro_pendiente) {
            return;
        }
        _cuadro_pendiente = true;
        window.requestAnimationFrame(() => {
            _cuadro_pendiente = false;
            _actualizarCuenta();
            _actualizarVentanaMinimapa();
        });
    }

    /**
     * Atiende el desplazamiento de la ventana o de un panel.
     * @param {HTMLElement|null} panel - El panel que se desplazó, o null si fue la ventana
     * @returns {void}
     */
    function _alDesplazar(panel) {
        if (panel && panel === _panel_activo) {
            _sincronizar(panel);
        }
        _programarCuadro();
    }

    /**
     * Actualiza la cuenta de cambios y habilita los botones que llevan a algún lado.
     * @returns {void}
     */
    function _actualizarCuenta() {
        const cantidad = _datos.bloques.length;
        const cuenta = _elemento('cuenta');
        if (cantidad === 0) {
            cuenta.textContent = 'Sin cambios';
        } else {
            const bloque = _saltoVigente() ? _actual : _bloqueEnAncla();
            cuenta.textContent = bloque >= 0
                ? `${bloque + 1} de ${cantidad}`
                : `${cantidad} ${cantidad === 1 ? 'cambio' : 'cambios'}`;
        }
        /** @type {HTMLButtonElement} */ (_elemento('boton_anterior')).disabled = _objetivo(-1) < 0;
        /** @type {HTMLButtonElement} */ (_elemento('boton_siguiente')).disabled = _objetivo(1) < 0;
    }

    /**
     * El tono de la marca de un cambio en el minimapa: el de sus filas si
     * son todas del mismo tipo, o el de cambiado si se mezclan.
     * @param {number} bloque
     * @returns {string}
     */
    function _tonoBloque(bloque) {
        const [inicio, fin] = _datos.bloques[bloque];
        const tonos = new Set(_datos.filas.slice(inicio, fin).map(_tono));
        return tonos.size === 1 ? Array.from(tonos)[0] : 'cambiado';
    }

    /**
     * Dibuja las marcas de los cambios en el minimapa, en proporción al documento.
     * @returns {void}
     */
    function _dibujarMinimapa() {
        const minimapa = _elemento('minimapa');
        for (const marca of _marcas) {
            marca.remove();
        }
        _marcas = [];
        const geometria = _medir();
        if (!geometria.total) {
            return;
        }
        const fragmento = document.createDocumentFragment();
        _datos.bloques.forEach(([inicio, fin], bloque) => {
            const tope = geometria.topes[inicio];
            const pie = geometria.topes[fin - 1] + geometria.altos[fin - 1];
            const marca = document.createElement('div');
            marca.className = `minimapa__marca minimapa__marca--${_tonoBloque(bloque)}`;
            // Una marca del final, con su alto mínimo, no se sale de la tira
            marca.style.top = `min(${(tope / geometria.total) * 100}%, calc(100% - 3px))`;
            marca.style.height = `${(Math.max(0, pie - tope) / geometria.total) * 100}%`;
            marca.dataset.bloque = String(bloque);
            fragmento.append(marca);
            _marcas.push(marca);
        });
        minimapa.append(fragmento);
        _marcarActual();
        _actualizarVentanaMinimapa();
    }

    /**
     * Ubica en el minimapa el recuadro de lo que se ve.
     * @returns {void}
     */
    function _actualizarVentanaMinimapa() {
        const geometria = _medir();
        const visor = _visor();
        const ventana = _elemento('minimapa_ventana');
        if (!geometria.total) {
            return;
        }
        ventana.style.top = `${(Math.max(0, visor.posicion()) / geometria.total) * 100}%`;
        ventana.style.height = `${(visor.visible() / geometria.total) * 100}%`;
    }

    /**
     * Atiende un clic o un arrastre en el minimapa: cerca de una marca, salta
     * a ese cambio; en otro lugar, lleva esa altura del documento al ancla.
     * @param {PointerEvent} evento
     * @param {boolean} es_inicio - Verdadero en el primer toque, que puede elegir una marca
     * @returns {void}
     */
    function _alTocarMinimapa(evento, es_inicio) {
        const minimapa = _elemento('minimapa');
        const caja = minimapa.getBoundingClientRect();
        const y = Math.min(caja.height, Math.max(0, evento.clientY - caja.top));
        if (es_inicio) {
            let elegido = -1;
            let distancia_menor = TOLERANCIA_MARCA;
            _marcas.forEach((marca, bloque) => {
                const arriba = marca.offsetTop;
                const abajo = arriba + Math.max(3, marca.offsetHeight);
                const distancia = y < arriba ? arriba - y : (y > abajo ? y - abajo : 0);
                if (distancia <= distancia_menor) {
                    distancia_menor = distancia;
                    elegido = bloque;
                }
            });
            if (elegido >= 0) {
                _irABloque(elegido);
                return;
            }
        }
        _arrastrando_minimapa = true;
        _actual = -1;
        _marcarActual();
        const geometria = _medir();
        const visor = _visor();
        const destino = (y / caja.height) * geometria.total - visor.visible() * FRACCION_ANCLA;
        visor.desplazarA(Math.max(0, Math.min(visor.maximo(), destino)), false);
        if (_vista === 'horizontal' && _panel_original) {
            _sincronizar(_panel_original);
        }
    }

    // --- Eventos ---

    /**
     * Atiende las teclas: n y → al cambio siguiente, p y ← al anterior, v cambia la vista.
     * @param {KeyboardEvent} evento
     * @returns {void}
     */
    function _alPresionar(evento) {
        if (evento.ctrlKey || evento.metaKey || evento.altKey || evento.defaultPrevented) {
            return;
        }
        const objetivo = evento.target;
        if (objetivo instanceof HTMLElement && objetivo.closest('input, textarea, select, [contenteditable]')) {
            return;
        }
        const tecla = evento.key.length === 1 ? evento.key.toLowerCase() : evento.key;
        if (tecla === 'n' || tecla === 'ArrowRight') {
            evento.preventDefault();
            _paso(1);
        } else if (tecla === 'p' || tecla === 'ArrowLeft') {
            evento.preventDefault();
            _paso(-1);
        } else if (tecla === 'v') {
            evento.preventDefault();
            _cambiarVista();
        }
    }

    /**
     * Engancha los eventos de la página.
     * @returns {void}
     */
    function _engancharEventos() {
        document.addEventListener('keydown', _alPresionar);
        window.addEventListener('scroll', () => { _alDesplazar(null); }, { passive: true });
        _elemento('boton_anterior').addEventListener('click', () => { _paso(-1); });
        _elemento('boton_siguiente').addEventListener('click', () => { _paso(1); });
        _elemento('boton_vista').addEventListener('click', _cambiarVista);
        _principal.addEventListener('click', (evento) => {
            const objetivo = evento.target;
            const enlace = objetivo instanceof Element ? objetivo.closest('a.movido') : null;
            if (enlace instanceof HTMLAnchorElement && enlace.dataset.destino) {
                evento.preventDefault();
                _irAFila(Number(enlace.dataset.destino));
            }
        });

        const minimapa = _elemento('minimapa');
        minimapa.addEventListener('pointerdown', (evento) => {
            evento.preventDefault();
            minimapa.setPointerCapture(evento.pointerId);
            _alTocarMinimapa(evento, true);
        });
        minimapa.addEventListener('pointermove', (evento) => {
            if (_arrastrando_minimapa) {
                _alTocarMinimapa(evento, false);
            }
        });
        const soltar = () => { _arrastrando_minimapa = false; };
        minimapa.addEventListener('pointerup', soltar);
        minimapa.addEventListener('pointercancel', soltar);

        const observador = new ResizeObserver(() => {
            _geometria = null;
            _dibujarMinimapa();
            _programarCuadro();
        });
        observador.observe(_principal);
    }

    // === PÚBLICO ===

    /**
     * Lee los datos de la página, arma la vista vertical y engancha la navegación.
     * En una pantalla angosta arranca en corte horizontal.
     * @returns {void}
     */
    function iniciar() {
        _datos = JSON.parse(_elemento('datos').textContent || '{}');
        _principal = _elemento('contenido_principal');
        _construirVertical();
        _engancharEventos();
        _actualizarBotonVista();
        if (window.innerWidth < ANCHO_ESTRECHO) {
            _cambiarVista();
        } else {
            _dibujarMinimapa();
            _programarCuadro();
        }
        const cuenta = _elemento('cuenta');
        cuenta.title = _datos.resumen || '';
    }

    return Object.freeze({
        iniciar,
    });
})();

DOCOMP.iniciar();

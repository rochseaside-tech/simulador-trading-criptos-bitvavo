// Gráficos propios, sin librerías de fuera. Los colores salen de estilo.css, así cambian con el modo claro u oscuro.
import { h, numero, diaCorto, diaHora, dia, hora } from './util.js';

const NS = 'http://www.w3.org/2000/svg';
export function v(etiqueta, at = {}, ...hijos) {
  const el = document.createElementNS(NS, etiqueta);
  for (const [k, x] of Object.entries(at)) if (x != null) el.setAttribute(k, x);
  el.append(...hijos.flat().filter(x => x != null && x !== false));
  return el;
}
const letrero = (x, y, texto, clase, ancla) => v('text', { x, y, class: clase, 'text-anchor': ancla }, document.createTextNode(texto));

const MIN = 60e3, H = 60 * MIN, D = 24 * H;
const lapiz = document.createElement('canvas').getContext('2d');
const LETRA = '13px Archivo, system-ui, sans-serif', GRUESA = `650 ${LETRA}`;
const ancho = (texto, letra = LETRA) => { lapiz.font = letra; return lapiz.measureText(texto).width; };

/** Un salto redondo (1, 2, 2,5, 5...) para que el eje se lea bien. */
export function saltoRedondo(rango, n) {
  const bruto = rango / n, p = 10 ** Math.floor(Math.log10(bruto)), r = bruto / p;
  return (r <= 1.0001 ? 1 : r <= 2.0001 ? 2 : r <= 2.5001 ? 2.5 : r <= 5.0001 ? 5 : 10) * p;
}

const SALTOS = [[15 * MIN], [30 * MIN], [H], [2 * H], [3 * H], [4 * H], [6 * H], [12 * H], [D, 1], [2 * D, 2], [3 * D, 3], [5 * D, 5], [7 * D, 7], [14 * D, 14],
  [30 * D, 0, 1], [61 * D, 0, 2], [91 * D, 0, 3], [182 * D, 0, 6], [365 * D, 0, 12], [730 * D, 0, 24]];

/** El número de una marca del eje, con los decimales justos para no redondearlo: 302,5 no es 303. */
export const enEje = (n, salto) => numero(n, [0, 1, 2].find(d => Number.isInteger(Number((salto * 10 ** d).toFixed(6)))) ?? 2);

/** Marcas del tiempo en horas, días o meses en punto. */
function marcasTiempo(t0, t1, max) {
  const n = SALTOS.findIndex(s => (t1 - t0) / s[0] <= max);
  for (let i = n < 0 ? SALTOS.length - 1 : n; i >= 0; i--) {        // si con un salto solo cabe una marca, prueba con el anterior
    const marcas = marcasDe(SALTOS[i], t0, t1).filter(([t]) => t >= t0 && t <= t1);
    if (marcas.length > 1) return marcas;
  }
  return [[t0, hora(t0 / 1000)], [t1, hora(t1 / 1000)]];
}

function marcasDe([ms, dias, meses], t0, t1) {
  const fin = [], d = new Date(t0);
  d.setHours(0, 0, 0, 0);
  if (meses) {
    d.setDate(1);
    if (meses >= 12) d.setMonth(0);
    else d.setMonth(Math.floor(d.getMonth() / meses) * meses);
    for (; +d <= t1; d.setMonth(d.getMonth() + meses)) {
      const mes = d.toLocaleDateString('es-ES', { month: 'short' });
      fin.push([+d, meses >= 12 ? String(d.getFullYear()) : d.getMonth() === 0 ? `${mes} ${d.getFullYear()}` : mes]);
    }
  } else if (dias) {
    for (; +d <= t1; d.setDate(d.getDate() + dias)) fin.push([+d, diaCorto(d / 1000)]);
  } else {
    for (let t = +d; t <= t1; t += ms) {
      const x = new Date(t);
      fin.push([t, x.getHours() === 0 && x.getMinutes() === 0 ? diaCorto(t / 1000) : hora(t / 1000)]);
    }
  }
  return fin;
}

const buscar = (puntos, t) => {              // último punto en t o antes
  let a = 0, b = puntos.length - 1;
  while (a < b) { const m = (a + b + 1) >> 1; if (puntos[m][0] <= t) a = m; else b = m - 1; }
  return puntos[a];
};

/** Separa en vertical unos rótulos para que no se pisen, sin salirse de los topes. */
function separar(lista, hueco, tope, fondo) {
  const o = lista.sort((a, b) => a.y - b.y);
  o.forEach((f, i) => { f.ty = Math.max(f.y, i ? o[i - 1].ty + hueco : tope); });
  for (let i = o.length - 1, max = fondo; i >= 0; i--, max -= hueco) o[i].ty = Math.min(o[i].ty, max);
  return o;
}

/**
 * op: { series: [{ nombre, color, puntos: [[ms, número]], fina }], alto: número o función del ancho, eje: número→texto, valor: número→texto, descripcion,
 *       referencia: { valor, texto }: línea discontinua con su nombre en la leyenda; sombra: true colorea lo que queda por encima o por debajo,
 *       niveles: [{ valor, texto, clase }]: precios con etiqueta en el eje; zonas: [{ desde, hasta, clase }]; derecha: true pone el eje a la derecha,
 *       amplitud: lo mínimo que abarca el eje, para no exagerar cambios pequeños; marcas: [{ t, valor, lado, texto }], nombres: true rotula el final de cada línea, conHora: el recuadro enseña la hora, tabla: false la quita }
 */
export function grafico(caja, op) {
  caja._op = op;
  if (!caja._mira) {
    caja.classList.add('grafico');
    let antes = 0;
    caja._mira = new ResizeObserver(() => {
      const w = Math.round(caja.clientWidth);
      if (w && w !== antes) { antes = w; pintar(caja); }
    });
    caja._mira.observe(caja);
  }
  if (caja.clientWidth) pintar(caja);
}

function pintar(caja) {
  const op = caja._op, W = Math.round(caja.clientWidth);
  const series = op.series.filter(s => s.puntos.length);
  if (!series.length || W < 60) { caja.replaceChildren(h('p', { class: 'vacio' }, op.vacio || 'Todavía no hay datos para dibujar.')); return; }

  const { referencia, niveles = [], zonas = [] } = op, alto = typeof op.alto === 'function' ? Math.round(op.alto(W)) : op.alto;
  const todos = series.flatMap(s => s.puntos);
  const t1 = Math.max(...series.map(s => s.puntos.at(-1)[0])), t0 = Math.min(...series.map(s => s.puntos[0][0]), t1 - MIN);
  const marcas = (op.marcas || []).filter(m => m.t >= t0 && m.t <= t1);
  const valores = [...todos.map(p => p[1]), ...niveles.map(l => l.valor), ...(referencia ? [referencia.valor] : [])];
  let lo = valores.reduce((a, b) => Math.min(a, b)), hi = valores.reduce((a, b) => Math.max(a, b));
  if (op.amplitud && hi - lo < op.amplitud) {       // unos céntimos no deben parecer un desplome
    const medio = referencia ? referencia.valor : (hi + lo) / 2;
    lo = Math.min(lo, medio - op.amplitud / 2); hi = Math.max(hi, medio + op.amplitud / 2);
  }
  const aire = (hi - lo) * 0.06 || Math.abs(hi) * 0.01 || 1;
  const enPositivo = lo >= 0;
  lo -= aire; hi += aire;
  if (enPositivo) lo = Math.max(0, lo);
  const salto = saltoRedondo(hi - lo, alto < 220 ? 3 : 4);
  lo = Math.floor(lo / salto + 1e-9) * salto; hi = Math.ceil(hi / salto - 1e-9) * salto;

  const ticksY = Array.from({ length: Math.round((hi - lo) / salto) + 1 }, (_, i) => lo + i * salto);
  const textosY = ticksY.map(y => op.eje(y, salto));
  const eje = Math.ceil(Math.max(...textosY.map(t => ancho(t)))) + 12;
  const rotular = op.nombres && W >= 640;
  const etiquetas = Math.ceil(Math.max(0, ...niveles.map(l => Math.max(ancho(l.texto), ancho(op.valor(l.valor), GRUESA))))) + 24;
  const izq = op.derecha ? 2 : eje;
  const der = op.derecha ? Math.max(eje, niveles.length ? etiquetas : 0, op.margen || 0) : rotular ? Math.ceil(Math.max(...series.map(s => ancho(s.nombre)))) + 34 : 14;
  const arriba = 10, abajo = 28, pw = W - izq - der, ph = alto - arriba - abajo;
  const X = t => izq + (t - t0) / (t1 - t0) * pw, Y = n => arriba + (hi - n) / (hi - lo) * ph;

  const chapas = separar(niveles.map(l => ({ ...l, y: Y(l.valor) })), 40, arriba + 9, arriba + ph - 9);
  const tapado = y => chapas.some(c => Math.abs(c.ty - y) < 28);
  const svg = v('svg', { width: W, height: alto, viewBox: `0 0 ${W} ${alto}`, role: 'img', tabindex: 0, 'aria-label': op.descripcion || '' });

  for (const q of zonas) {
    const a = Math.min(Y(q.desde), Y(q.hasta)), b = Math.max(Y(q.desde), Y(q.hasta));
    svg.append(v('rect', { x: izq, y: a, width: pw, height: b - a, class: `g-zona ${q.clase}` }));
  }
  ticksY.forEach((y, i) => {
    svg.append(v('line', { x1: izq, x2: izq + pw, y1: Y(y), y2: Y(y), class: i ? 'g-fila' : 'g-base' }));
    if (!op.derecha) svg.append(letrero(izq - 8, Y(y) + 4.5, textosY[i], 'g-texto', 'end'));
    else if (!tapado(Y(y))) svg.append(letrero(izq + pw + 8, Y(y) + 4.5, textosY[i], 'g-texto', 'start'));
  });
  for (const [t, texto] of marcasTiempo(t0, t1, Math.max(2, Math.floor(pw / 88)))) {
    const x = X(t), w = ancho(texto) / 2, ancla = x - w < izq - 6 ? 'start' : x + w > izq + pw + 8 ? 'end' : 'middle';
    svg.append(v('line', { x1: x, x2: x, y1: arriba + ph, y2: arriba + ph + 5, class: 'g-base' }), letrero(x, alto - 8, texto, 'g-texto', ancla));
  }

  const camino = s => s.puntos.map((p, i) => `${i ? 'L' : 'M'}${X(p[0]).toFixed(1)} ${Y(p[1]).toFixed(1)}`).join('');
  if (op.sombra) {
    const id = `r${Math.random().toString(36).slice(2, 8)}`, y = Y(referencia.valor), s = series[0];
    const area = `${camino(s)}L${X(s.puntos.at(-1)[0]).toFixed(1)} ${y}L${X(s.puntos[0][0]).toFixed(1)} ${y}Z`;
    svg.append(v('defs', {}, v('clipPath', { id: `${id}a` }, v('rect', { x: izq, y: 0, width: pw, height: Math.max(0, y) })),
      v('clipPath', { id: `${id}b` }, v('rect', { x: izq, y, width: pw, height: Math.max(0, alto - y) }))),
    v('path', { d: area, class: 'g-zona bien', 'clip-path': `url(#${id}a)` }), v('path', { d: area, class: 'g-zona mal', 'clip-path': `url(#${id}b)` }));
  }
  if (referencia) svg.append(v('line', { x1: izq, x2: izq + pw, y1: Y(referencia.valor), y2: Y(referencia.valor), class: 'g-limite' }));
  for (const c of chapas) svg.append(v('line', { x1: izq, x2: izq + pw, y1: c.y, y2: c.y, class: `g-nivel ${c.clase}` }));
  for (const s of series) svg.append(v('path', { d: camino(s), class: `g-linea ${s.fina ? 'fina' : ''}`, style: `stroke:${s.color}` }));

  const finales = series.map(s => ({ s, x: X(s.puntos.at(-1)[0]), y: Y(s.puntos.at(-1)[1]) }));
  for (const f of finales) svg.append(v('circle', { cx: f.x, cy: f.y, r: 4.5, class: 'g-punto', style: `fill:${f.s.color}` }));
  // tus compras van por debajo de la línea y tus ventas por encima
  for (const m of marcas) {
    const x = X(m.t), k = m.lado === 'compra' ? 1 : -1, y = Y(m.valor) + 14 * k;
    svg.append(v('path', { d: `M${x} ${y - 5.5 * k}L${x + 6.5} ${y + 5.5 * k}H${x - 6.5}Z`, class: `g-marca ${m.lado}` }));
  }
  // etiquetas de precio sobre el eje, como en las plataformas de verdad
  for (const c of chapas) {
    const x = izq + pw + 8;
    svg.append(v('path', { d: `M${izq + pw} ${c.y}L${x} ${c.ty - 5}V${c.ty + 5}Z`, class: `g-chapa ${c.clase}` }),
      v('rect', { x, y: c.ty - 18, width: der - 8, height: 36, rx: 3, class: `g-chapa ${c.clase}` }),
      letrero(x + 7, c.ty - 3.5, c.texto, 'g-sobre'), letrero(x + 7, c.ty + 12, op.valor(c.valor), 'g-sobre fuerte'));
  }
  if (rotular) {
    for (const f of separar(finales, 19, arriba, arriba + ph)) {
      svg.append(v('path', { d: `M${f.x + 7} ${f.y}L${izq + pw + 22} ${f.ty}`, class: 'g-hilo', style: `stroke:${f.s.color}` }),
        letrero(izq + pw + 27, f.ty + 4.5, f.s.nombre, 'g-nombre'));
    }
  }

  // ---------- la línea vertical que sigue al ratón ----------
  const guia = v('line', { y1: arriba, y2: arriba + ph, class: 'g-guia', visibility: 'hidden' });
  const puntos = series.map(s => v('circle', { r: 5, class: 'g-punto', style: `fill:${s.color}`, visibility: 'hidden' }));
  svg.append(guia, ...puntos);
  const globo = h('div', { class: 'globo', role: 'status', hidden: true });
  const tiempos = [...new Set(todos.map(p => p[0]))].sort((a, b) => a - b);
  let actual = -1;

  const quitar = () => {
    actual = -1;
    globo.hidden = true;
    [guia, ...puntos].forEach(e => e.setAttribute('visibility', 'hidden'));
  };
  const ir = i => {
    actual = Math.max(0, Math.min(tiempos.length - 1, i));
    const t = tiempos[actual], x = X(t);
    guia.setAttribute('x1', x); guia.setAttribute('x2', x); guia.setAttribute('visibility', 'visible');
    const filas = [];
    series.forEach((s, k) => {
      const p = buscar(s.puntos, t);
      const fuera = p[0] > t;
      puntos[k].setAttribute('visibility', fuera ? 'hidden' : 'visible');
      if (fuera) return;
      puntos[k].setAttribute('cx', x); puntos[k].setAttribute('cy', Y(p[1]));
      filas.push([p[1], h('div', { class: 'globo-fila' }, h('i', { style: `background:${s.color}` }), h('strong', {}, op.valor(p[1])),
        series.length > 1 && h('span', {}, s.nombre))]);
    });
    filas.sort((a, b) => b[0] - a[0]);
    const medio = i2 => (tiempos[i2] + tiempos[i2 + 1]) / 2;
    const desde = actual ? medio(actual - 1) : -Infinity, hasta = actual < tiempos.length - 1 ? medio(actual) : Infinity;
    globo.replaceChildren(h('div', { class: 'globo-fecha' }, op.conHora === false ? dia(t / 1000) : diaHora(t / 1000)), ...filas.map(f => f[1]),
      ...marcas.filter(m => m.t > desde && m.t <= hasta).map(m => h('div', { class: 'globo-nota' }, m.texto)));
    globo.hidden = false;
    const w = globo.offsetWidth, izquierda = x + 14 + w > W ? x - 14 - w : x + 14;
    globo.style.left = `${Math.max(0, izquierda)}px`;
    globo.style.top = `${arriba + 6}px`;
  };
  const cerca = clientX => {
    const x = clientX - svg.getBoundingClientRect().left, t = t0 + (x - izq) / pw * (t1 - t0);
    let a = 0, b = tiempos.length - 1;
    while (a < b) { const m = (a + b) >> 1; if (tiempos[m] < t) a = m + 1; else b = m; }
    return a && t - tiempos[a - 1] < tiempos[a] - t ? a - 1 : a;
  };
  // con el dedo: sale al tocar o al arrastrar de lado, y se queda unos segundos para poder leerlo
  const dejar = () => { clearTimeout(caja._espera); caja._raton = null; caja._quitar(); };
  const mirar = e => {
    clearTimeout(caja._espera);
    if (e.pointerType !== 'mouse') caja._espera = setTimeout(dejar, 5000);
    caja._raton = e.clientX;
    ir(cerca(e.clientX));
  };
  caja._quitar = quitar;
  let dedo = 0;
  svg.addEventListener('pointerdown', e => { dedo = e.clientX; });
  svg.addEventListener('pointermove', e => { if (e.pointerType === 'mouse' || Math.abs(e.clientX - dedo) > 6) mirar(e); });
  svg.addEventListener('click', mirar);
  svg.addEventListener('pointercancel', dejar);
  svg.addEventListener('pointerleave', e => { if (e.pointerType === 'mouse') dejar(); });
  svg.addEventListener('keydown', e => {
    const n = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (n) { e.preventDefault(); ir((actual < 0 ? tiempos.length - 1 : actual) + n * (e.shiftKey ? 10 : 1)); }
    if (e.key === 'Escape') quitar();
  });
  svg.addEventListener('focus', () => { if (svg.matches(':focus-visible')) ir(tiempos.length - 1); });
  svg.addEventListener('blur', quitar);

  const leyenda = (series.length > 1 || marcas.length > 0 || referencia) && h('ul', { class: 'leyenda' },
    series.length > 1 && series.map(s => h('li', {}, h('i', { style: `background:${s.color}` }), s.nombre)),
    referencia && h('li', {}, h('i', { class: 'discontinua' }), referencia.texto),
    marcas.some(m => m.lado === 'compra') && h('li', {}, h('b', { class: 'tri compra' }), 'compraste'),
    marcas.some(m => m.lado === 'venta') && h('li', {}, h('b', { class: 'tri venta' }), 'vendiste'));
  const abierta = caja.querySelector('details')?.open;
  const teniaFoco = caja.contains(document.activeElement) && document.activeElement.tagName === 'svg';
  caja.replaceChildren(...[leyenda, h('div', { class: 'lienzo' }, svg, globo), op.tabla !== false && tabla(op, series, tiempos, abierta)].filter(Boolean));
  if (teniaFoco) svg.focus();
  if (caja._raton != null) ir(cerca(caja._raton));
}

function tabla(op, series, tiempos, abierta) {
  const paso = Math.max(1, Math.ceil(tiempos.length / 40));
  const elegidos = tiempos.filter((_, i) => (tiempos.length - 1 - i) % paso === 0).reverse();
  const d = h('details', { class: 'ver-tabla' }, h('summary', {}, 'Ver estos datos en una tabla'));
  const llenar = () => {
    if (!d.open || d.querySelector('table')) return;
    d.append(h('div', { class: 'desliza' }, h('table', { class: 'tabla' },
      h('thead', {}, h('tr', {}, h('th', {}, 'Momento'), series.map(s => h('th', { class: 'num' }, s.nombre)))),
      h('tbody', {}, elegidos.map(t => h('tr', {}, h('td', {}, op.conHora === false ? dia(t / 1000) : diaHora(t / 1000)),
        series.map(s => { const p = buscar(s.puntos, t); return h('td', { class: 'num' }, p[0] > t ? '' : op.valor(p[1])); })))))));
  };
  d.addEventListener('toggle', llenar);
  if (abierta) { d.open = true; llenar(); }
  return d;
}

/** Una línea pequeña, sin ejes: el precio de las últimas horas en el menú lateral. */
export function chispa(numeros, w = 72, alto = 26) {
  const lo = Math.min(...numeros), hi = Math.max(...numeros), k = (hi - lo) || 1;
  const d = numeros.map((n, i) => `${i ? 'L' : 'M'}${(1 + i / (numeros.length - 1) * (w - 2)).toFixed(1)} ${(2 + (hi - n) / k * (alto - 4)).toFixed(1)}`).join('');
  return v('svg', { width: w, height: alto, viewBox: `0 0 ${w} ${alto}`, class: 'chispa', 'aria-hidden': 'true' }, v('path', { d }));
}

/** Dónde está el precio entre tus dos salidas. */
export function franja({ compra, ahora, abajo, arriba, precio, texto }) {
  const tope = arriba ?? compra + (compra - abajo), fuera = (tope - abajo) * 0.1;
  // si el precio ya ha pasado una de las salidas, la aguja se queda justo al otro lado de esa marca
  const lo = ahora < abajo ? abajo - fuera : abajo, hi = ahora > tope ? tope + fuera : tope;
  const pct = n => (Math.min(hi, Math.max(lo, n)) - lo) / (hi - lo) * 100, en = n => `left:${pct(n).toFixed(2)}%`;
  const pie = (clase, nombre, n, estilo) => h('span', { class: clase, style: estilo }, nombre, h('strong', {}, precio(n)));
  return h('div', { class: 'franja', role: 'img', 'aria-label': texto },
    h('p', { class: 'franja-ahora' }, h('span', { style: `left:clamp(66px, ${pct(ahora).toFixed(2)}%, calc(100% - 66px))` }, 'Ahora, ', h('strong', {}, precio(ahora)))),
    h('div', { class: 'franja-barra' }, h('i', { class: 'mal', style: `${en(abajo)};width:${(pct(compra) - pct(abajo)).toFixed(2)}%` }),
      h('i', { class: arriba == null ? null : 'bien', style: `${en(compra)};width:${(pct(tope) - pct(compra)).toFixed(2)}%` }), h('b', { class: 'franja-compra', style: en(compra) }), h('b', { class: 'franja-aguja', style: en(ahora) })),
    h('p', { class: 'franja-pie' }, pie('inicio', 'Si va mal', abajo, `margin-left:${pct(abajo).toFixed(2)}%`),
      pie('medio', 'Compraste a', compra, `left:clamp(calc(${pct(abajo).toFixed(2)}% + 130px), ${pct(compra).toFixed(2)}%, calc(${pct(tope).toFixed(2)}% - ${arriba == null ? 46 : 130}px))`),
      arriba != null && pie('final', 'Si va bien', arriba, `margin-right:${(100 - pct(arriba)).toFixed(2)}%`)));
}

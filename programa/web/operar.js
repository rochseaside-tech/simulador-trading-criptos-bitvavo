// Operar: elegir, escribir el plan y ver el ticket antes de confirmar.
import { $, S, h, poner, zona, rico, euros, precio, tanto, tasa, tono, numero, actualizar } from './util.js';
import { pedir, enviar, Parado, SITIO } from './conexion.js';
import { COLOR, MONEDAS, MOTIVOS } from './textos.js';
import { grafico } from './graficos.js';
import { mirar } from './cartera.js';

const RANGOS = { dia: ['Un día', '24 horas'], semana: ['Una semana', '7 días'], mes: ['Un mes', '30 días'], anio: ['Un año', '12 meses'] };
const GRANDE = matchMedia('(min-width: 1800px)');      // en monitores grandes caben a la vez gráfico, formulario y ticket
const vacio = () => ({ mercado: 'BTC-EUR', lado: 'compra', tipo: 'mercado', importe: '', todo: false, precio: '', motivo: '', abajo: '', arriba: '', salida: '', plan: null });
let p = vacio(), rango = 'mes', velas = [], mias = [], z = null, turno = 0, reloj = 0, ultimo = null, ultimoDe = '', hecha = null, enviando = false;
let porPoner = {};                           // porcentajes pulsados antes de que llegue el precio: se rellenan en cuanto llega

const leer = t => {                          // solo para dibujar y sugerir; el simulador vuelve a leerlo con exactitud
  let x = String(t ?? '').replace(/[€\s]/g, '');
  if (x.includes(',')) x = x.replace(/\./g, '').replace(',', '.');
  else if (/^\d{1,3}(\.\d{3})+$/.test(x)) x = x.replace(/\./g, '');
  const n = Number(x);
  return x && Number.isFinite(n) && n > 0 ? n : null;
};
const mercado = () => S.estado.mercados[p.mercado];
const compra = () => p.lado === 'compra';
const actual = () => Number(compra() ? mercado().venta : mercado().compra) || null;
/** El precio al que se haría: si el tuyo es peor que el de ahora, se hace ya, al de ahora. */
const base = () => {
  const a = actual(), mio = p.tipo === 'limitada' && leer(p.precio);
  return !mio || !a ? mio || a : compra() ? Math.min(mio, a) : Math.max(mio, a);
};
const escribir = n => numero(n, Number(mercado().paso) >= 1 ? 0 : 2);
const planes = () => S.estado.planes.filter(o => o.mercado === p.mercado);
const moneda = () => MONEDAS[p.mercado];
const tengo = () => S.estado.carteras[0].monedas.find(m => m.mercado === p.mercado);

export function montar(hoja) {
  hecha = null;
  if (S.preparar) { p = { ...vacio(), ...S.preparar }; S.preparar = null; porPoner = {}; }
  z = { monedas: h('div', { class: 'monedas', role: 'group', 'aria-label': 'Moneda' }), rangos: h('div', { class: 'rangos' }),
    grafico: h('div'), lados: h('div', { class: 'lados', role: 'group', 'aria-label': 'Comprar o vender' }), formulario: h('div'), ticket: h('div', { class: 'fijo' }) };
  hoja.append(h('div', { class: 'principal mesa' }, h('div', { class: 'mercado' }, h('h1', {}, 'Operar'), h('p', { class: 'suave opcional' }, 'Es opcional, para practicar tú. El bot va por su cuenta.'), z.monedas, z.rangos, z.grafico), h('div', { class: 'orden' }, z.lados, z.formulario)),
    h('aside', { class: 'lateral', 'aria-label': 'Ticket de la orden' }, z.ticket));
  // si el ticket es más alto que la ventana, se queda a la vista su parte de abajo, que es donde está el botón
  const ticket = z.ticket;
  new ResizeObserver(() => ticket.style.setProperty('--alto', `${ticket.offsetHeight}px`)).observe(ticket);
  pintarControles();
  pintarFormulario();
  if (p.tipo === 'limitada' && !p.precio) ponPorcentaje('precio', compra() ? 0.98 : 1.02);
  rellenar();
  traerVelas();
  traerMias();
  previa();
}

/** Desde los precios del menú: cambia de moneda sin borrar lo que ya habías escrito. */
export function elegir(moneda) {
  if (moneda === p.mercado) return;
  if (z) cambiar({ mercado: moneda, precio: '', abajo: '', arriba: '' });
  else { p = { ...p, mercado: moneda, precio: '', abajo: '', arriba: '' }; porPoner = {}; }
}

export function desmontar() {
  z = null;
  clearTimeout(reloj);
}

export function refrescar() {
  rellenar();
  pintarControles();
  dibujar();
  const libre = $('#libre');
  if (libre) zona(libre, [S.estado.carteras[0].libres, tengo()?.valor, mercado().minimo], textoLibre);
  if (!hecha && !enviando) previa(true);
}

// ---------- precio y gráfico ----------

function pintarControles() {
  zona(z.monedas, [p.mercado, Object.values(S.estado.mercados).map(m => [m.compra, m.venta]), p.lado], () => Object.entries(S.estado.mercados).map(([k, m]) =>
    h('button', { type: 'button', class: 'moneda', 'aria-pressed': String(k === p.mercado), 'data-foco': k, onclick: () => cambiar({ mercado: k, precio: '', abajo: '', arriba: '' }) },
      m.nombre, h('strong', {}, m.venta ? precio(compra() ? m.venta : m.compra) : '…'))));
  zona(z.rangos, [rango, velas.length && velas[0][4], base() && Math.round(base())], () => {
    const [ini, fin] = [Number(velas[0]?.[1]), actual()];
    return [h('div', { class: 'tramo', role: 'group', 'aria-label': 'Periodo del gráfico' }, Object.entries(RANGOS).map(([k, [nombre]]) =>
      h('button', { type: 'button', 'aria-pressed': String(k === rango), 'data-foco': k, onclick: () => { rango = k; pintarControles(); traerVelas(); } }, nombre))),
    ini && fin && h('span', {}, h('strong', { class: tono((fin / ini - 1) * 100) }, tanto(fin / ini - 1, true)), h('span', { class: 'suave' }, ` en ${RANGOS[rango][1]}`))];
  });
  zona(z.lados, p.lado, () => [['compra', 'Comprar'], ['venta', 'Vender']].map(([k, t]) =>
    h('button', { type: 'button', class: 'lado', 'aria-pressed': String(k === p.lado), 'data-foco': k,
      onclick: () => k !== p.lado && cambiar({ lado: k, importe: '', todo: k === 'venta', precio: '', motivo: '', abajo: '', arriba: '', salida: '', plan: null }) }, t)));
}

async function traerVelas() {
  const pide = `${p.mercado}${rango}`;
  try {
    const v = await pedir(`velas?mercado=${p.mercado}&rango=${rango}`);
    if (!z || pide !== `${p.mercado}${rango}`) return;
    velas = v;
    pintarControles();
    dibujar();
  } catch (e) {
    if (z && !velas.length) poner(z.grafico, h('p', { class: 'vacio' }, e.message));
  }
}

async function traerMias() {
  try {
    const d = await pedir('diario');
    mias = d.operaciones.filter(o => o.cartera_tipo === 'manual' && !o.guardada);
    if (z) dibujar();
  } catch { /* el gráfico funciona igual sin las marcas */ }
}

function dibujar() {
  if (!velas.length || !z) return;
  const puntos = velas.map(v => [v[0], Number(v[4])]), ahora = S.estado.ahora * 1000;
  if (actual() && ahora > puntos.at(-1)[0]) puntos.push([ahora, actual()]);
  // tus precios se dibujan sobre el gráfico: en rojo lo que pierdes si va mal, en verde lo que ganas si va bien
  const niveles = [], zonas = [], b = base(), abajo = leer(p.abajo), arriba = leer(p.arriba);
  const cabe = n => n && Math.abs(n / actual() - 1) < 0.6;
  if (actual()) niveles.push({ valor: actual(), texto: 'Ahora', clase: 'ahora' });
  if (!hecha && p.tipo === 'limitada' && cabe(leer(p.precio))) niveles.push({ valor: leer(p.precio), texto: 'Tu precio', clase: 'tuyo' });
  if (!hecha && compra() && cabe(b)) {
    if (abajo < b && cabe(abajo)) { niveles.push({ valor: abajo, texto: 'Si va mal', clase: 'mal' }); zonas.push({ desde: b, hasta: abajo, clase: 'mal' }); }
    if (arriba > b && cabe(arriba)) { niveles.push({ valor: arriba, texto: 'Si va bien', clase: 'bien' }); zonas.push({ desde: b, hasta: arriba, clase: 'bien' }); }
  }
  const [siglas, nombre] = moneda();
  grafico(z.grafico, {
    series: [{ nombre: siglas, color: COLOR.precio, puntos }], alto: () => (GRANDE.matches ? 440 : 290), niveles, zonas, derecha: true, margen: 96,
    eje: n => numero(n, n % 1 ? 2 : 0), valor: n => precio(n), conHora: rango !== 'anio',
    marcas: mias.filter(o => o.mercado === p.mercado).map(o => ({ t: o.momento * 1000, valor: Number(o.precio), lado: o.lado,
      texto: `${o.lado === 'compra' ? 'Compraste' : 'Vendiste'} ${euros(o.total)} a ${precio(Number(o.precio).toFixed(2))}` })),
    descripcion: `Precio de ${nombre} en los últimos ${RANGOS[rango][1]}: de ${precio(puntos[0][1])} a ${precio(puntos.at(-1)[1])}. Con las flechas del teclado puedes recorrerlo.`,
  });
}

// ---------- formulario ----------

function cambiar(que, repintar = true) {
  const otra = que.mercado && que.mercado !== p.mercado;
  Object.assign(p, que);
  for (const k of Object.keys(que)) delete porPoner[k];
  hecha = null;
  if (repintar) { pintarControles(); pintarFormulario(); }
  if (otra) { velas = []; traerVelas(); }
  dibujar();
  previa();
}

const fichas = (lista, elegida) => h('div', { class: 'fichas' }, lista.map(([texto, hacer, id]) =>
  h('button', { type: 'button', class: 'ficha', 'aria-pressed': elegida === undefined ? null : String(id === elegida), onclick: hacer }, texto)));

function campo(clave, etiqueta, extra = {}) {
  return h('label', { class: 'campo' }, h('span', { class: 'fuera' }, etiqueta),
    h('input', { type: 'text', inputmode: 'decimal', autocomplete: 'off', id: `c-${clave}`, value: p[clave], ...extra,
      oninput: ev => { p[clave] = ev.target.value; delete porPoner[clave]; if (clave === 'importe') { p.todo = false; marcarTodo(); } hecha = null; dibujar(); previa(); } }), '€');
}

/** Un precio a tanto por ciento del de ahora. */
function ponPorcentaje(clave, f) {
  porPoner[clave] = f;
  rellenar();
}

function rellenar() {
  const claves = ['precio', 'abajo', 'arriba'].filter(k => porPoner[k]);          // las salidas dependen de tu precio, así que van después
  if (!claves.length) return;
  for (const k of claves) {
    const casilla = $(`#c-${k}`), n = k === 'precio' ? actual() : base();
    if (n) { p[k] = escribir(n * porPoner[k]); delete porPoner[k]; }
    if (!casilla) continue;
    casilla.value = p[k];
    casilla.placeholder = n ? (k === 'arriba' ? 'opcional' : '') : 'esperando…';
  }
  hecha = null;
  dibujar();
  previa();
}
const marcarTodo = () => document.querySelectorAll('[data-todo]').forEach(b => b.setAttribute('aria-pressed', String(p.todo)));

const pregunta = (titulo, ...resto) => h('section', { class: 'pregunta', role: 'group', 'aria-label': titulo }, h('h2', {}, titulo), resto);

function textoLibre() {
  const min = mercado().minimo;
  if (compra()) return rico(`Tienes ${euros(S.estado.carteras[0].libres)} libres. El [[minimo|mínimo]] ahora es ${min ? euros(min) : '…'}.`);
  const t = tengo();
  return t ? `Tienes ${t.cantidad_texto}, que ahora vale ${t.valor == null ? '…' : euros(t.valor)} después de comisión.` : '';
}

function pintarFormulario() {
  const [siglas, nombre] = moneda(), c = S.estado.comisiones;
  if (!compra() && !tengo()) {
    poner(z.formulario, h('p', { class: 'texto', style: 'padding-top:20px' }, `Ahora mismo no tienes ${nombre}, así que no hay nada que vender.`),
      h('div', { class: 'botonera' }, h('button', { type: 'button', class: 'boton', onclick: () => cambiar({ lado: 'compra', importe: '25', todo: false }) }, `Comprar ${nombre}`)));
    return;
  }
  const radio = (valor, titulo, texto) => h('label', { class: 'opcion' },
    h('input', { type: 'radio', name: 'tipo', value: valor, checked: p.tipo === valor, onchange: () => {
      cambiar({ tipo: valor, precio: '' });
      if (valor === 'limitada') ponPorcentaje('precio', compra() ? 0.98 : 1.02);
      $(`input[name=tipo][value=${valor}]`)?.focus();
    } }), h('span', {}, h('strong', {}, titulo), h('small', {}, texto)));
  const poneImporte = n => () => { p.importe = String(n); p.todo = false; $('#c-importe').value = n; hecha = null; marcarTodo(); previa(); };
  const poneTodo = () => { p.todo = true; p.importe = ''; $('#c-importe').value = ''; hecha = null; marcarTodo(); previa(); };
  const ponePrecio = (clave, f) => () => ponPorcentaje(clave, f);
  const apunte = h('p', { class: 'apunte chico', hidden: true });
  const area = h('textarea', { id: 'c-motivo', maxlength: 500, 'aria-label': compra() ? 'Por qué entras' : 'Por qué vendes', value: p.motivo,
    placeholder: compra() ? 'Escríbelo con tus palabras. Dentro de un mes te servirá para ver si acertaste.' : '¿Qué te hace vender ahora?',
    oninput: ev => { p.motivo = ev.target.value; hecha = null; revisar(); } });
  const motivos = MOTIVOS[p.lado];
  const ponMotivo = (texto, nota) => () => {
    const suyo = p.motivo.trim();
    p.motivo = !suyo || motivos.some(m => m[0] === suyo) ? texto : suyo.includes(texto) ? suyo : `${suyo}. ${texto}`;
    area.value = p.motivo;
    apunte.textContent = nota;
    apunte.hidden = false;
    hecha = null;
    revisar();
  };
  const pl = planes();
  const libre = h('p', { class: 'suave chico', id: 'libre' });
  poner(z.formulario,
    pregunta(compra() ? '¿Cuántos euros quieres gastar?' : '¿Por cuántos euros quieres vender?',
      campo('importe', 'Euros', { placeholder: p.todo ? 'todo' : '0' }),
      h('div', { class: 'fichas' }, compra() && [25, 50, 100].map(n => h('button', { type: 'button', class: 'ficha', onclick: poneImporte(n) }, `${n} €`)),
        h('button', { type: 'button', class: 'ficha', 'data-todo': '', 'aria-pressed': String(p.todo), onclick: poneTodo }, 'Todo lo que tengo')), libre),
    pregunta(compra() ? '¿Cómo quieres comprar?' : '¿Cómo quieres vender?',
      radio('mercado', 'Ahora mismo', compra() ? `Al mejor precio que haya. Comisión del ${tasa(c.mercado)}.` : `Al mejor precio que ofrezcan. Comisión del ${tasa(c.mercado)}.`),
      radio('limitada', 'A mi precio', `${compra() ? 'Espera a que baje hasta donde tú digas' : 'Espera a que suba hasta donde tú digas'}. Comisión del ${tasa(c.limitada)}, pero puede que no llegue nunca.`),
      p.tipo === 'limitada' && h('div', { class: 'sangria' }, campo('precio', compra() ? 'Precio máximo de compra' : 'Precio mínimo de venta'),
        fichas((compra() ? [-1, -2, -5] : [1, 2, 5]).map(n => [`${numero(n, 0, true)} %`, ponePrecio('precio', 1 + n / 100)])))),
    pregunta(compra() ? '¿Por qué entras?' : '¿Por qué vendes?', fichas(motivos.map(([t, nota]) => [t, ponMotivo(t, nota)])), area, apunte, SITIO.publico && h('p', { class: 'suave chico', style: 'margin-top:8px' }, SITIO.publico)),
    compra() && pregunta('¿Cuándo saldrías?',
      h('p', { class: 'suave' }, 'Decídelo ahora, con la cabeza fría. El simulador te avisará, pero vendes tú.'),
      h('div', { class: 'salidas' },
        h('div', {}, h('p', {}, rico('[[salidamal|Si va mal]], vendo a')), campo('abajo', 'Si va mal, vendo a'), fichas([-3, -5, -10].map(n => [`${numero(n, 0, true)} %`, ponePrecio('abajo', 1 + n / 100)]))),
        h('div', {}, h('p', {}, rico('[[salidabien|Si va bien]], vendo a')), campo('arriba', 'Si va bien, vendo a (opcional)', { placeholder: 'opcional' }), fichas([5, 10, 20].map(n => [`${numero(n, 0, true)} %`, ponePrecio('arriba', 1 + n / 100)])))),
      h('label', {}, h('span', { class: 'suave chico' }, 'Otra razón para salir (opcional)'),
        h('input', { type: 'text', id: 'c-salida', maxlength: 300, style: 'width:100%', value: p.salida, placeholder: 'Ejemplo: si en dos semanas no se ha movido', oninput: ev => { p.salida = ev.target.value; } }))),
    !compra() && pl.length > 0 && pregunta('¿Esta venta sigue tu plan?',
      pl.map(o => h('p', { class: 'chico' }, `Al comprar escribiste: vender si baja a ${precio(o.salida_abajo)}${o.salida_arriba ? ` o si sube a ${precio(o.salida_arriba)}` : ''}${o.salida ? `, o «${o.salida}»` : ''}. Ahora está a ${precio(actual())}.`)),
      [['si', 'Sí, es lo que decidí al comprar'], ['no', 'No, he cambiado de idea'], ['practica', 'Solo estoy probando']].map(([k, t]) => h('label', { class: 'opcion' },
        h('input', { type: 'radio', name: 'plan', checked: p.plan === k, onchange: () => { p.plan = k; hecha = null; revisar(); } }), h('span', {}, t)))));
  zona(libre, [S.estado.carteras[0].libres, tengo()?.valor, mercado().minimo], textoLibre);
}

// ---------- ticket ----------

const datos = () => ({ mercado: p.mercado, lado: p.lado, tipo: p.tipo, importe: p.importe, todo: p.todo, precio: p.precio, motivo: p.motivo, salida: p.salida,
  salida_abajo: compra() ? p.abajo : null, salida_arriba: compra() ? p.arriba : null, sigue_plan: p.plan === 'si' ? true : p.plan === 'no' ? false : null, practica: p.plan === 'practica' });

/** Lo que cambia los números. Sirve para no confirmar nunca algo distinto de lo que enseña el ticket. */
const cuentasDe = () => JSON.stringify([p.mercado, p.lado, p.tipo, p.importe, p.todo, p.precio, p.abajo, p.arriba]);

function falta() {
  const f = [];
  if (p.motivo.trim().length < 3) f.push(compra() ? 'por qué entras' : 'por qué vendes');
  if (compra() && !leer(p.abajo)) f.push('a qué precio venderías si va mal');
  if (!compra() && planes().length && !p.plan) f.push('si sigue tu plan');
  return f;
}

function previa(callada = false) {
  clearTimeout(reloj);
  if (hecha || !z) return;
  if (!compra() && !tengo()) { ultimo = null; poner(z.ticket); return; }
  if (!p.todo && !leer(p.importe)) { ultimo = null; vacioTicket(); return; }
  revisar();
  const n = ++turno;
  reloj = setTimeout(async () => {
    try {
      const de = cuentasDe(), r = await pedir('previa', datos());
      if (n !== turno || hecha || !z) return;
      ultimo = r;
      ultimoDe = de;
      pintarTicket();
    } catch (e) {
      if (n !== turno || hecha || !z) return;
      ultimo = null;
      vacioTicket(e instanceof Parado ? 'El simulador está parado.' : e.message);
    }
  }, callada ? 0 : 250);
}

const renglon = (a, b, clase = '') => h('p', { class: `renglon ${clase}` }, h('span', {}, a), h('span', {}, b));

function vacioTicket(texto) {
  zona(z.ticket, ['vacio', texto, p.lado], () => h('div', { class: 'ticket' }, h('h2', {}, compra() ? 'Ticket de compra' : 'Ticket de venta'),
    h('p', { class: texto ? 'ticket-aviso' : 'suave' }, texto || 'Escribe una cantidad y aquí verás lo que pagas, la comisión y cuánto podrías perder.')));
}

function revisar() {
  if (ultimo && !hecha) pintarTicket();
}

function cuentas(r) {
  const [siglas, nombre] = MONEDAS[r.mercado], es = r.lado === 'compra';
  const mixto = r.al_momento && r.en_espera, t = r.al_momento ? r.tasa_ahora : r.tasa_espera;
  return [
    renglon(es ? 'Recibes' : 'Entregas', `${Number(r.cantidad).toLocaleString('es-ES', { maximumFractionDigits: 8 })} ${siglas}`),
    renglon(r.en_espera && !mixto ? 'A tu precio de' : 'A un precio de', precio(Number(r.precio_medio).toFixed(2))),
    renglon(es ? 'Eso cuesta' : 'Eso vale', euros(r.bruto)),
    renglon(h('span', {}, rico('[[comision|Comisión]]'), mixto ? '' : ` del ${tasa(t)}`), `${es ? '+' : '−'}${euros(r.comision)}`),
    renglon(es ? 'Pagas en total' : 'Te quedan', euros(r.total), 'total'),
    r.niveles > 1 && h('p', { class: 'suave chico', style: 'margin-top:8px' }, rico(`Se reparte entre ${r.niveles} precios del [[libro|libro de órdenes]], porque lo más ${es ? 'barato' : 'caro'} no alcanzaba.`)),
    r.en_espera && h('div', { class: 'ticket-parte' }, h('p', {}, mixto
      ? `Una parte (${euros(r.parte_al_momento)}) se hace ya y el resto se queda esperando a ${precio(r.precio)}.`
      : `Se queda esperando. Se hará si el precio ${es ? 'baja' : 'sube'} hasta ${precio(r.precio)}. ${es ? `Mientras, apartamos ${euros(r.total)}.` : ''}`)),
    h('div', { class: 'ticket-parte' }, es ? [
      h('p', {}, rico(`Para [[empate|no perder]], ${nombre} tiene que llegar a **${precio(Math.ceil(Number(r.precio_empate) * 100) / 100)}** (${tanto(r.subida_empate, true, 2)}).`)),
    ] : h('p', {}, 'Con esta venta ', Number(r.resultado) >= 0 ? 'ganas ' : 'pierdes ', h('strong', { class: tono(r.resultado) }, euros(Math.abs(r.resultado))), ', contando las comisiones de comprar y vender.')),
    es && r.perdida && h('div', { class: 'ticket-parte' }, balanza(r)),
    r.avisos.map(a => h('p', { class: 'ticket-aviso' }, a)),
  ];
}

/** Lo que pierdes si va mal frente a lo que ganas si va bien, a la misma escala. */
function balanza(r) {
  const mal = Number(r.perdida), bien = Number(r.ganancia || 0), x = bien / mal;
  if (!(bien > 0)) return h('p', {}, rico(`Si va mal, pierdes **${euros(mal)}**, el ${tanto(r.riesgo)} de tu cartera.`));
  return [h('div', { class: 'balanza' }, h('p', {}, 'Si va mal', h('strong', { class: 'pierde' }, euros(-mal, true))), h('p', {}, 'Si va bien', h('strong', { class: 'gana' }, euros(bien, true))),
    h('div', { class: 'balanza-barra', 'aria-hidden': 'true' }, h('i', { class: 'mal', style: `flex:${mal}` }), h('i', { class: 'bien', style: `flex:${bien}` }))),
  h('p', { class: 'suave' }, `Arriesgas el ${tanto(r.riesgo)} de tu cartera. ${x >= 1 ? `Ganarías ${numero(x, 1)} veces lo que arriesgas.` : 'Arriesgas más de lo que podrías ganar.'}`)];
}

function pintarTicket() {
  const r = ultimo, f = falta(), es = r.lado === 'compra';
  const enPlan = !es && p.plan === 'si' && planes().some(o => actual() > Number(o.salida_abajo) && !(o.salida_arriba && actual() >= Number(o.salida_arriba)) && !o.salida);
  zona(z.ticket, ['cuentas', r, f, enPlan, enviando], () => h('div', { class: 'ticket' },
    h('h2', {}, es ? 'Ticket de compra' : 'Ticket de venta'), cuentas(r),
    enPlan && h('p', { class: 'ticket-aviso' }, 'El precio aún no ha llegado a ninguna de tus dos salidas. ¿Seguro que esto era el plan?'),
    h('button', { type: 'button', class: 'boton', disabled: f.length > 0 || enviando, 'data-foco': 'confirmar', onclick: confirmar },
      SITIO.boton[r.en_espera && !r.al_momento ? 'espera' : r.lado]),
    h('p', { class: 'ticket-nota' }, f.length ? `Te falta decir ${f.length > 1 ? `${f.slice(0, -1).join(', ')} y ${f.at(-1)}` : f[0]}.` : SITIO.nota)));
}

/** La orden, dicha en una línea: «Comprar 50,00 € de Bitcoin a 44.000 €». */
const enCorto = () => `${compra() ? 'Comprar' : 'Vender'} ${p.todo ? (compra() ? 'con todo lo que tengo:' : 'todo mi') : `${euros(leer(p.importe))} de`} ${moneda()[1]}${p.tipo === 'limitada' ? ` a ${precio(ultimo.precio)}` : ''}`;

async function confirmar() {
  if (enviando) return;
  if (ultimoDe !== cuentasDe()) { previa(true); return; }      // has cambiado algo hace un instante: primero, los números nuevos
  enviando = true;
  clearTimeout(reloj);
  turno++;
  $('[data-foco=confirmar]').disabled = true;
  try {
    const r = await enviar('orden', { ...datos(), precio_visto: ultimo.precio_medio }, enCorto());
    hecha = r;
    const sitio = z?.ticket;
    p = { ...vacio(), mercado: p.mercado, lado: p.lado };
    porPoner = {};
    await actualizar();
    if (!z || z.ticket !== sitio) return;
    pintarFormulario();
    if (!r) {                                  // va de camino: lo que falta se explica arriba del todo
      ultimo = null;
      vacioTicket();
      dibujar();
      scrollTo(0, 0);
      return;
    }
    zona(z.ticket, ['hecha', r], () => h('div', { class: 'ticket' },
      h('p', { class: `hecho-ya ${r.al_momento ? '' : 'puesta'}`, role: 'status' }, h('i', { class: 'visto' }), r.al_momento ? (r.lado === 'compra' ? 'Compra hecha' : 'Venta hecha') : 'Orden puesta, esperando su precio'),
      h('h2', {}, r.lado === 'compra' ? 'Ticket de compra' : 'Ticket de venta'),
      cuentas({ ...r, avisos: [] }),
      h('a', { class: 'boton', href: '#/cartera', onclick: () => mirar('manual') }, 'Ver mi cartera'),
      h('p', { class: 'ticket-nota' }, r.lado === 'venta' ? 'Apunta en el Diario qué has aprendido.' : 'Queda guardada en tu Diario.')));
    z.ticket.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    traerMias();
  } catch (e) {
    if (z) {
      ultimo = null;
      vacioTicket(e.message);
      setTimeout(() => previa(), 2500);
    }
  } finally {
    enviando = false;
  }
}

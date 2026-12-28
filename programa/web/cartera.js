// Mi cartera: cuánto tengo, qué hago ahora y qué planes he escrito.
import { S, h, poner, zona, rico, euros, precio, tanto, tono, diaHora, dia, actualizar, mensaje, dialogo, termino } from './util.js';
import { pedir, enviar, comoSeEnvia, SITIO } from './conexion.js';
import { COLOR, PASOS, MONEDAS } from './textos.js';
import { enEje, franja, grafico } from './graficos.js';

let z = null, reloj, contadas = -1;

export function montar(hoja) {
  z = { urgente: h('div'), saldo: h('section'), curva: h('div', { class: 'curva' }), tengo: h('section'), paso: h('section'), novedades: h('div'),
    planes: h('section', { class: 'zona' }), ordenes: h('section', { class: 'zona' }), otras: h('section', { class: 'zona' }) };
  hoja.append(
    h('div', { class: 'principal' }, h('h1', {}, 'Mi cartera'), z.urgente, z.saldo, z.curva, z.tengo),
    h('aside', { class: 'lateral', 'aria-label': 'Tu siguiente paso' }, z.paso, z.novedades),
    h('div', { class: 'resto' }, z.planes, z.ordenes, z.otras,
      h('p', { class: 'pie' }, 'Dinero ficticio con precios reales de Bitvavo. Este programa no tiene relación con Bitvavo ni puede entrar en tu cuenta.')));
  contadas = -1;
  refrescar();
}

export function desmontar() {
  z = null;
  clearTimeout(reloj);
}

export function refrescar() {
  const e = S.estado, yo = e.carteras[0];
  // lo que pide una decisión va arriba; lo que solo informa, a la derecha
  const urge = e.avisos.some(a => a.nivel !== 'info');
  zona(z.urgente, urge && [e.avisos, e.avisos_total], () => urge && avisos(e));
  zona(z.novedades, !urge && [e.avisos, e.avisos_total], () => !urge && avisos(e));
  zona(z.saldo, [yo.valor], () => saldo(yo));
  zona(z.tengo, [yo.valor, yo.libres, yo.monedas, yo.euros], () => tengo(yo));
  zona(z.paso, e.pasos, () => siguiente(e.pasos));
  z.planes.hidden = !e.planes.length;
  zona(z.planes, [e.planes, e.mercados['BTC-EUR'].compra, e.mercados['ETH-EUR'].compra], () => e.planes.length && planes(e));
  z.ordenes.hidden = !e.ordenes.length;
  zona(z.ordenes, [e.ordenes, e.ordenes.map(o => llego(e, o))], () => e.ordenes.length && ordenes(e));
  zona(z.otras, e.carteras.map(c => [c.valor, c.resultado, c.estado]), () => otras(e.carteras));
  if (yo.operaciones !== contadas) { contadas = yo.operaciones; traerCurva(); }
}

// ---------- cuánto tengo ----------

const saldo = yo => [
  h('p', { class: 'saldo' }, euros(yo.valor)),
  h('p', { class: 'saldo-dif' }, h('strong', { class: tono(yo.resultado) }, euros(yo.resultado, true)), ` desde que empezaste (${tanto(yo.rendimiento, true)})`),
  h('p', { class: 'suave chico' }, rico('Es lo que tendrías si lo vendieras todo ahora mismo, con la [[comision|comisión]] ya descontada.')),
];

async function traerCurva() {
  clearTimeout(reloj);
  if (!contadas) return poner(z.curva, h('p', { class: 'curva-vacia' }, 'Aún no has comprado nada. Cuando hagas tu primera operación, aquí verás cómo se mueve tu dinero respecto a los 300 € del principio.'));
  try {
    const d = await pedir('comparativa'), e = S.estado, puntos = d.curvas.manual.map(([t, x]) => [t * 1000, Number(x)]);
    if (!z) return;
    if (e.ahora * 1000 > puntos.at(-1)[0]) puntos.push([e.ahora * 1000, Number(e.carteras[0].valor)]);       // que acabe en la cifra de arriba
    grafico(z.curva, {
      series: [{ nombre: 'Tu cartera', color: COLOR.manual, puntos }], alto: w => Math.min(320, Math.max(210, w * 0.25)), sombra: true, amplitud: 6,
      eje: enEje, valor: n => euros(n), referencia: { valor: 300, texto: 'los 300 € del principio' },
      descripcion: `Valor de tu cartera desde el ${dia(d.inicio)}. Empezó en 300 € y ahora vale ${euros(e.carteras[0].valor)}.`,
    });
  } catch { /* el valor de arriba sigue a la vista */ }
  if (z) reloj = setTimeout(traerCurva, 30000);
}

function tengo(yo) {
  const apartado = Number(yo.libres) !== Number(yo.euros);
  return [h('div', { class: 'desliza' }, h('table', { class: 'tabla' },
    h('thead', {}, h('tr', {}, h('th', {}, 'Lo que tienes'), h('th', { class: 'num' }, 'Te costó'), h('th', { class: 'num' }, 'Vale ahora'), h('th', { class: 'num' }, 'Resultado'))),
    h('tbody', {}, h('tr', {}, h('td', {}, 'Euros', apartado && h('small', {}, `${euros(yo.libres)} libres; el resto espera en una orden`)), h('td', { class: 'num' }), h('td', { class: 'num' }, euros(yo.euros)), h('td', { class: 'num' })),
      yo.monedas.map(m => h('tr', {}, h('td', {}, m.nombre, h('small', {}, m.cantidad_texto)), h('td', { class: 'num' }, euros(m.coste)),
        h('td', { class: 'num' }, m.valor == null ? '…' : euros(m.valor)), h('td', { class: `num ${tono(m.resultado)}` }, m.resultado == null ? '' : euros(m.resultado, true))))))),
  h('div', { class: 'botonera' }, h('a', { class: 'boton secundario', href: '#/operar' }, 'Comprar o vender'))];
}

// ---------- qué hago ahora ----------

function avisos(e) {
  if (!e.avisos.length) return null;
  const vistos = e.avisos.slice(0, 3);
  return h('div', { class: 'avisos' }, h('h3', {}, e.avisos_total === 1 ? 'Hay una novedad' : `Hay ${e.avisos_total} novedades`),
    vistos.map(a => h('p', { class: `aviso ${a.nivel}` }, h('time', {}, diaHora(a.momento)), a.texto)),
    h('p', { class: 'avisos-pie' },
      h('button', { type: 'button', class: 'enlace', 'data-foco': 'visto', onclick: async () => { await pedir('avisos-vistos', { hasta: e.avisos[0].id }); await actualizar(); } }, 'Entendido'),
      e.avisos_total > vistos.length && h('a', { href: '#/diario' }, 'Leerlas todas en el Diario')));
}

export function lanzar(paso) {
  if (paso.preparar) { S.preparar = paso.preparar; location.hash = '#/operar'; } else location.hash = `#/${paso.ir}`;
}

function siguiente(hechos) {
  const i = PASOS.findIndex(x => !hechos[x.id].hecho);
  const avance = h('div', { class: 'avance', 'aria-hidden': 'true' }, PASOS.map((x, k) => h('i', { class: hechos[x.id].hecho ? 'si' : k === i ? 'toca' : null })));
  if (i < 0) {
    return h('div', { class: 'siguiente' }, avance, h('h2', {}, 'Has completado los ocho pasos'),
      h('p', {}, 'Ahora toca decidir con datos. Repasa la lista antes de pensar en dinero real.'),
      h('a', { class: 'boton', href: '#/aprender' }, 'Abrir la lista'));
  }
  const paso = PASOS[i], hecho = hechos[paso.id];
  return h('div', { class: 'siguiente' }, h('p', { class: 'siguiente-num' }, `Paso ${i + 1} de ${PASOS.length} para aprender`), avance, h('h2', {}, paso.titulo),
    h('p', {}, rico(paso.texto)), hecho.progreso && h('p', { class: 'suave', style: 'margin-top:8px' }, `Llevas ${hecho.progreso}.`),
    paso.ir !== 'cartera' && h('button', { type: 'button', class: 'boton', 'data-foco': 'paso', onclick: () => lanzar(paso) }, paso.boton));
}

// ---------- planes y órdenes ----------

function planes(e) {
  return [h('h2', {}, 'Tus planes de salida'),
    h('p', { class: 'texto suave' }, 'Te avisaré cuando el precio llegue a una de tus salidas, pero vendes tú.'),
    e.planes.map(p => {
      const [, nombre] = MONEDAS[p.mercado], ahora = e.mercados[p.mercado].compra, compra = Number(p.precio_compra);
      return h('article', { class: 'plan' },
        h('h3', {}, `${nombre}, comprado el ${dia(p.creada)}`),
        ahora && franja({ compra, ahora: Number(ahora), abajo: Number(p.salida_abajo), arriba: p.salida_arriba ? Number(p.salida_arriba) : null, precio,
          texto: `Compraste a ${precio(compra)}. Ahora está a ${precio(ahora)}. Si va mal vendes a ${precio(p.salida_abajo)}${p.salida_arriba ? ` y si va bien a ${precio(p.salida_arriba)}` : ''}.` }),
        h('blockquote', {}, `Escribiste: «${p.motivo}».`, p.salida && ` Y también saldrías por esto: «${p.salida}».`),
        h('div', { class: 'botonera' }, h('button', { type: 'button', class: 'boton secundario', 'data-foco': `v${p.id}`,
          onclick: () => { S.preparar = { mercado: p.mercado, lado: 'venta', tipo: 'mercado', todo: true }; location.hash = '#/operar'; } }, `Vender ${nombre}`)));
    })];
}

/** ¿Ha llegado ya el precio a esta orden? Entonces está a punto de hacerse. */
const llego = (e, o) => { const x = e.mercados[o.mercado]; return o.lado === 'compra' ? x.venta && Number(x.venta) < Number(o.precio) : x.compra && Number(x.compra) > Number(o.precio); };

function ordenes(e) {
  return [h('h2', {}, 'Órdenes que esperan su precio'),
    h('p', { class: 'texto suave' }, SITIO.esperan),
    e.ordenes.map(o => {
      const [, nombre] = MONEDAS[o.mercado], compra = o.lado === 'compra';
      return h('div', { class: 'espera' },
        h('div', {}, h('h3', {}, `${compra ? 'Comprar' : 'Vender'} ${nombre} a ${precio(o.precio)}`),
          h('p', { class: 'suave chico' }, `${compra ? `Hasta ${euros(o.importe)}` : o.cantidad_texto}, puesta el ${diaHora(o.creada)}. «${o.motivo}»`),
          SITIO.llego && llego(e, o) && h('p', { class: 'apunte chico' }, SITIO.llego)),
        h('button', { type: 'button', class: 'boton secundario', 'data-foco': `c${o.id}`, onclick: () => dialogo({
          titulo: '¿Cancelar esta orden?', cerrar: 'Dejarla esperando',
          cuerpo: [h('p', {}, compra ? 'El dinero apartado vuelve a estar libre. Cancelar no cuesta nada.' : 'La moneda apartada vuelve a estar libre. Cancelar no cuesta nada.'), comoSeEnvia()],
          acciones: [{ texto: 'Cancelar la orden', hacer: async () => {
            if (await enviar('cancelar', { id: o.id }, `Cancelar la orden de ${compra ? 'comprar' : 'vender'} ${nombre} a ${precio(o.precio)}`)) mensaje('Orden cancelada');
            await actualizar();
          } }],
        }) }, 'Cancelar'));
    })];
}

function otras(cs) {
  return [h('h2', {}, '¿Vas mejor que las otras tres?'),
    h('div', { class: 'desliza' }, h('table', { class: 'tabla' },
      h('thead', {}, h('tr', {}, h('th', {}, 'Cartera'), h('th', { class: 'num' }, 'Vale ahora'), h('th', { class: 'num' }, termino('neto', 'Resultado neto')))),
      h('tbody', {}, cs.map(c => h('tr', { class: c.tipo === 'manual' ? 'tuya' : null },
        h('td', {}, h('i', { class: 'clave', style: `background:${COLOR[c.tipo]}` }), c.nombre, c.estado === 'pausada' && ' (pausado)'),
        h('td', { class: 'num' }, euros(c.valor)), h('td', { class: `num ${tono(c.resultado)}` }, euros(c.resultado, true))))))),
    h('p', { style: 'margin-top:14px' }, h('a', { href: '#/comparativa' }, 'Ver la comparativa completa'))];
}

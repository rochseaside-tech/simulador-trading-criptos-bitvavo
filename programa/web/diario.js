// Diario: cada compra y cada venta, por qué se hizo y cómo acabó.
import { S, h, poner, euros, precio, tasa, tono, hora, diaSemana, diaHora, actualizar, mensaje } from './util.js';
import { pedir, enviar, comoSeEnvia, SITIO } from './conexion.js';
import { cual } from './bot.js';

let z = null, d = null, filtro = null, firma = '';
const FILTROS = { bot: 'El bot', rapido: 'Bot rápido', manual: 'Las mías', todas: 'Todas', avisos: 'Avisos', cortes: 'Horas sin funcionar' };
const VACIO = { bot: 'El bot aún no ha comprado nada. Cuando lo haga, aquí verás a qué precio, por qué y cómo acabó.', rapido: 'El bot rápido aún no ha comprado nada. Cuando lo haga, aquí verás a qué precio, por qué y cómo acabó.', manual: 'Aquí aparecerán tus compras y ventas, con lo que pensabas en ese momento.', todas: 'Aún no hay ninguna operación.' };

export function montar(hoja) {
  filtro ??= cual();
  z = { filtros: h('div', { class: 'tramo filtros', role: 'group', 'aria-label': 'Qué ver' }), lista: h('div') };
  hoja.append(h('div', { class: 'principal solo' }, h('h1', {}, 'Diario'),
    h('p', { class: 'texto', style: 'margin-bottom:20px' }, 'Cada compra y cada venta: por qué se hizo y cómo acabó.'), z.filtros, z.lista));
  firma = '';
  filtros();
  traer();
}
export function desmontar() { z = null; }

export function refrescar() {
  const e = S.estado, f = JSON.stringify([e.carteras.map(c => c.operaciones), e.avisos_total, e.avisos[0]?.id, e.motivo, e.revisado]);
  if (f !== firma && !z.lista.contains(document.activeElement)) { firma = f; traer(); }
}

function filtros() {
  poner(z.filtros, Object.entries(FILTROS).map(([k, t]) => h('button', { type: 'button', 'aria-pressed': String(k === filtro),
    onclick: ev => { filtro = k; filtros(); pintar(); z.filtros.querySelector('[aria-pressed=true]').focus(); } }, t)));
}

async function traer() {
  try {
    d = await pedir('diario');
    if (z) pintar();
  } catch (e) {
    if (z && !d) poner(z.lista, h('p', { class: 'vacio' }, e.message));
  }
}

function porDias(lista, cada) {
  const dias = new Map();
  for (const x of lista) {
    const t = diaSemana(x.momento), k = t[0].toUpperCase() + t.slice(1);
    if (!dias.has(k)) dias.set(k, []);
    dias.get(k).push(x);
  }
  return [...dias].map(([k, xs]) => h('section', { class: 'dia' }, h('h2', {}, k), xs.map(cada)));
}

function pintar() {
  if (!d) return;
  if (filtro === 'avisos') return poner(z.lista, d.avisos.length ? porDias(d.avisos, a => h('article', { class: 'entrada' }, h('time', {}, hora(a.momento)), h('p', {}, a.nivel === 'alerta' ? h('strong', {}, a.texto) : a.texto)))
    : h('p', { class: 'vacio', style: 'padding-top:24px' }, 'No hay avisos.'));
  if (filtro === 'cortes') return poner(z.lista, d.cortes.length ? porDias(d.cortes.map(c => ({ ...c, momento: c.inicio })), c => h('article', { class: 'entrada' }, h('time', {}, hora(c.inicio)),
    h('div', {}, h('h3', {}, c.fin ? `${c.duracion}, hasta ${diaHora(c.fin)}` : `${c.duracion}, y sigue`), h('p', { class: 'suave' }, c.tipo === 'apagado' ? SITIO.corte : `Sin precios fiables. ${c.detalle || ''}`))))
    : h('p', { class: 'vacio', style: 'padding-top:24px' }, 'De momento no ha habido ningún corte.'));
  const ops = d.operaciones.filter(o => filtro === 'todas' || o.cartera_tipo === filtro);
  poner(z.lista, ops.length ? porDias(ops, entrada) : h('div', { style: 'padding-top:24px' }, h('p', { class: 'texto' }, VACIO[filtro]),
    filtro === 'manual' && h('div', { class: 'botonera' }, h('a', { class: 'boton', href: '#/operar' }, 'Hacer la primera'))));
}

function entrada(o) {
  const es = o.lado === 'compra', mia = o.cartera_tipo === 'manual';
  return h('article', { class: 'entrada' }, h('time', {}, hora(o.momento)),
    h('div', {}, h('h3', {}, `${es ? 'Compra' : 'Venta'} de ${o.nombre_moneda}`),
      !mia && h('p', { class: 'chico' }, o.cartera_nombre, o.guardada && ' (cartera guardada)'), mia && o.guardada && h('p', { class: 'chico' }, 'Cartera guardada'),
      h('p', { class: 'suave chico' }, `${o.cantidad_texto} a ${precio(Number(o.precio).toFixed(2))}, con ${euros(o.comision)} de comisión (${tasa(o.tasa)}).`),
      h('p', { class: 'dicho' }, h('strong', {}, 'Por qué: '), o.motivo),
      mia && es && o.salida_abajo && h('p', { class: 'dicho' }, h('strong', {}, 'Cuándo saldría: '), `si baja a ${precio(o.salida_abajo)}${o.salida_arriba ? ` o si sube a ${precio(o.salida_arriba)}` : ''}${o.salida ? `, y también por esto: «${o.salida}»` : ''}.`),
      mia && !es && o.sigue_plan != null && h('p', { class: 'dicho' }, h('strong', {}, '¿Seguí mi plan? '), o.sigue_plan ? 'Sí' : 'No'),
      mia && leccion(o)),
    h('div', { class: 'entrada-importe' }, h('strong', {}, euros(es ? -Number(o.total) : o.total, true)),
      o.resultado != null && h('span', { class: tono(o.resultado) }, `${Number(o.resultado) >= 0 ? 'Ganancia' : 'Pérdida'} ${euros(Math.abs(o.resultado))}`)));
}

function leccion(o) {
  const caja = h('div', { class: 'leccion' });
  const ver = () => poner(caja, o.aprendido ? h('p', { class: 'dicho' }, h('strong', {}, 'Lo que aprendí: '), o.aprendido, ' ', h('button', { type: 'button', class: 'enlace chico', onclick: editar }, 'Cambiar'))
    : h('button', { type: 'button', class: 'enlace', onclick: editar }, 'Apuntar qué has aprendido'));
  const editar = () => {
    const t = h('textarea', { 'aria-label': 'Qué has aprendido', maxlength: 500, value: o.aprendido || '', placeholder: 'Ejemplo: compré con prisa y a los diez minutos estaba más barato' });
    poner(caja, t, comoSeEnvia(), h('div', { class: 'botonera' }, h('button', { type: 'button', class: 'boton', onclick: async () => {
      try {
        if (await enviar('aprendido', { id: o.id, texto: t.value }, `Apuntar qué aprendí de mi ${o.lado} de ${o.nombre_moneda}`)) {
          o.aprendido = t.value.trim();
          mensaje('Guardado en tu Diario');
        } else scrollTo(0, 0);
        ver();
        actualizar();
      } catch (e) { mensaje(e.message); }
    } }, 'Guardar'), h('button', { type: 'button', class: 'boton secundario', onclick: ver }, 'Cancelar')));
    t.focus();
  };
  ver();
  return caja;
}

// Piezas comunes: crear elementos, dar formato en español y enseñar mensajes. Con el simulador habla conexion.js.
// Las cuentas de dinero las hace el simulador con decimales exactos; aquí solo se enseñan.

export const S = { estado: null, preparar: null };      // lo que saben todas las secciones

export const $ = (s, r = document) => r.querySelector(s);

/** Que el símbolo no se quede solo en la línea siguiente: «25,00 €», «2 %», «3 h». */
export const pegar = t => t.replace(/(\d) (?=[€%]|(?:d|h|min)\b)/g, '$1\u00a0');

const nodos = lista => lista.flat(Infinity).filter(x => x != null && x !== false && x !== '')
  .map(x => (x instanceof Node ? x : document.createTextNode(pegar(String(x)))));

const PROPIEDADES = new Set(['value', 'checked', 'disabled', 'selected', 'open', 'hidden']);

export function h(etiqueta, at, ...hijos) {
  const el = document.createElement(etiqueta);
  for (const [k, v] of Object.entries(at || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (PROPIEDADES.has(k)) el[k] = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  el.append(...nodos(hijos));
  return el;
}

export function poner(el, ...hijos) {
  el.replaceChildren(...nodos(hijos));
  return el;
}

/** Repinta un trozo de la página solo si ha cambiado algo, sin perder el foco del teclado. */
export function zona(el, datos, pintar) {
  const clave = JSON.stringify(datos);
  if (el._clave === clave) return;
  el._clave = clave;
  const { foco, termino: palabra } = el.contains(document.activeElement) ? document.activeElement.dataset : {};
  poner(el, pintar());
  if (foco || palabra) el.querySelector(foco ? `[data-foco="${CSS.escape(foco)}"]` : `[data-termino="${CSS.escape(palabra)}"]`)?.focus({ preventScroll: true });
}

/** Texto con palabras del glosario [[clave|como se lee]] y **negrita**. */
export function rico(texto) {
  return texto.split(/(\[\[[^\]]+\]\]|\*\*[^*]+\*\*)/).filter(Boolean).map(p => {
    if (p.startsWith('[[')) {
      const [clave, nombre] = p.slice(2, -2).split('|');
      return termino(clave, nombre || clave);
    }
    return p.startsWith('**') ? h('strong', {}, p.slice(2, -2)) : p;
  });
}

export const termino = (clave, nombre) =>
  h('button', { type: 'button', class: 'termino', 'data-termino': clave, 'aria-label': `${nombre}: ver qué significa` }, nombre);

// ---------- números y fechas ----------

const formato = dec => new Intl.NumberFormat('es-ES', { minimumFractionDigits: dec, maximumFractionDigits: dec, useGrouping: 'always' });
const FORMATOS = [0, 1, 2, 3, 4].map(formato);

export function numero(x, dec = 2, signo = false) {
  const n = Number(x), t = FORMATOS[dec].format(Math.abs(n));
  const cero = !/[1-9]/.test(t);
  return (cero ? '' : n < 0 ? '−' : signo ? '+' : '') + t;
}
export const euros = (x, signo = false) => `${numero(x, 2, signo)}\u00a0€`;
export const precio = x => `${numero(x, Number.isInteger(Number(x)) ? 0 : 2)}\u00a0€`;
export const tanto = (x, signo = false, dec = 1) => `${numero(Number(x) * 100, dec, signo)}\u00a0%`;
/** El tanto por ciento de una comisión, sin ceros de más: 0,25 % */
export const tasa = x => `${numero(Number(x) * 100, 4).replace(/,?0+$/, '')}\u00a0%`;
export const tono = x => (Number(x) > 0.004 ? 'gana' : Number(x) < -0.004 ? 'pierde' : '');

const fechas = op => new Intl.DateTimeFormat('es-ES', op);
const F = {
  dia: fechas({ day: 'numeric', month: 'long' }), diaAnio: fechas({ day: 'numeric', month: 'long', year: 'numeric' }),
  corto: fechas({ day: 'numeric', month: 'short' }), hora: fechas({ hour: '2-digit', minute: '2-digit' }),
  semana: fechas({ weekday: 'long', day: 'numeric', month: 'long' }), mes: fechas({ month: 'long', year: 'numeric' }),
};
const aFecha = seg => new Date(seg * 1000);
export const hora = seg => F.hora.format(aFecha(seg));
export const dia = seg => F.dia.format(aFecha(seg));
export const diaAnio = seg => F.diaAnio.format(aFecha(seg));
export const diaCorto = seg => F.corto.format(aFecha(seg));
export const diaSemana = seg => F.semana.format(aFecha(seg));
export const mes = seg => F.mes.format(aFecha(seg));
export const diaHora = seg => `${dia(seg)}, ${hora(seg)}`;

export function duracion(seg) {
  const m = Math.floor(seg / 60), d = Math.floor(m / 1440), hh = Math.floor(m / 60) % 24;
  return [d && `${d} d`, hh && `${hh} h`, !d && m % 60 && `${m % 60} min`].filter(Boolean).join(' ') || 'menos de 1 min';
}

export const cuantas = (n, una, varias) => `${n} ${n === 1 ? una : varias}`;

/** Pide que toda la página se ponga al día (lo escucha app.js). */
export const actualizar = () => new Promise(listo => document.dispatchEvent(new CustomEvent('actualizar', { detail: listo })));

// ---------- mensajes y diálogos ----------

let reloj;
export function mensaje(texto) {
  const el = $('#mensaje');
  el.textContent = pegar(texto);
  el.hidden = false;
  clearTimeout(reloj);
  reloj = setTimeout(() => { el.hidden = true; }, 5000);
}

export function dialogo({ titulo, cuerpo, acciones = [], ancho = '', cerrar = 'Cerrar' }) {
  const d = $('#dialogo');
  const fallo = h('p', { class: 'fallo', role: 'alert', hidden: true });
  d.className = `dialogo ${ancho}`;
  poner(d,
    h('div', { class: 'dialogo-cabeza' }, h('h2', { id: 'dialogo-titulo', tabindex: '-1' }, titulo),
      h('button', { type: 'button', class: 'cerrar', 'aria-label': 'Cerrar', onclick: () => d.close() }, '×')),
    h('div', { class: 'dialogo-cuerpo' }, cuerpo, fallo),
    h('div', { class: 'dialogo-pie' },
      acciones.map(a => h('button', {
        type: 'button', class: 'boton',
        onclick: async ev => {
          const b = ev.currentTarget;
          b.disabled = true;
          fallo.hidden = true;
          try {
            if (await a.hacer() !== false) d.close();
          } catch (e) {
            fallo.textContent = e.message;
            fallo.hidden = false;
          } finally {
            b.disabled = false;
          }
        },
      }, a.texto)),
      h('button', { type: 'button', class: 'boton secundario', onclick: () => d.close() }, cerrar)));
  d.setAttribute('aria-labelledby', 'dialogo-titulo');
  if (!d.open) d.showModal();
  $('#dialogo-titulo').focus();
  d.scrollTop = 0;
}

export async function copiar(texto) {
  try {
    await navigator.clipboard.writeText(texto);
    return true;
  } catch {
    const t = h('textarea', { class: 'fuera' });
    t.value = texto;
    (document.querySelector('dialog[open]') || document.body).append(t);
    t.select();
    const ok = document.execCommand('copy');
    t.remove();
    return ok;
  }
}

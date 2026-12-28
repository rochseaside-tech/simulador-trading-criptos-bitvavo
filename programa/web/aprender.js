// Aprender: los ocho pasos, la lista antes de poner dinero real y el glosario.
import { S, h, zona, rico, poner } from './util.js';
import { PASOS, GLOSARIO, explicacion } from './textos.js';
import { lanzar } from './cartera.js';

let z = null;

export function montar(hoja) {
  z = { pasos: h('ol'), real: h('ul', { class: 'lista-real' }), glosario: h('dl', { class: 'glosario' }) };
  const buscar = h('input', { type: 'text', class: 'buscar', placeholder: 'Busca una palabra', 'aria-label': 'Buscar en el glosario', oninput: ev => glosario(ev.target.value) });
  hoja.append(
    h('div', { class: 'principal' }, h('h1', {}, 'Aprender'),
      h('section', {}, h('h2', {}, 'Ocho pasos, en orden'), h('p', { class: 'texto', style: 'margin:6px 0 16px' }, 'Son para aprender a operar tú, si te apetece: el bot no los necesita. Se marcan solos cuando los haces, y los dos últimos piden semanas a propósito.'), z.pasos),
      h('section', { class: 'zona' }, h('h2', {}, 'Glosario'), buscar, z.glosario)),
    h('aside', { class: 'lateral', 'aria-label': 'Antes de poner dinero real' }, h('h2', {}, 'Antes de poner dinero real'),
      h('p', {}, 'Si algún día te lo planteas, comprueba primero esta lista. Cumplirla no garantiza que vayas a ganar; no cumplirla es una buena razón para esperar.'),
      z.real,
      h('div', { class: 'tramo-lateral' }, h('h2', {}, 'Lo más habitual es perder'), h('p', {}, 'Un ', h('a', { href: 'https://www.bis.org/publ/work1049.htm', target: '_blank', rel: 'noopener noreferrer' }, 'estudio del Banco de Pagos Internacionales'),
        ' sobre 95 países, con datos de 2015 a 2022, calcula que entre el 73 % y el 81 % de los pequeños inversores en criptos probablemente perdió dinero con su primera inversión.'),
      h('p', { style: 'margin-top:12px' }, rico('Si aun así das el paso, que sea solo con dinero que puedas perder entero, sin [[prestado|dinero prestado]] y sabiendo reconocer una [[estafa]]. Recuerda también que el simulador no descuenta [[impuestos]].')))));
  glosario('');
  refrescar();
}
export function desmontar() { z = null; }

export function refrescar() {
  const hechos = S.estado.pasos, toca = PASOS.findIndex(e => !hechos[e.id].hecho);
  const visto = () => h('i', { class: 'visto' });
  zona(z.pasos, hechos, () => PASOS.map((e, i) => {
    const x = hechos[e.id];
    return h('li', { class: `paso ${x.hecho ? 'hecho' : ''} ${i === toca ? 'toca' : ''}` }, h('span', { class: 'n' }, x.hecho ? visto() : i + 1),
      h('div', {}, h('h3', {}, e.titulo, x.hecho && h('span', { class: 'fuera' }, ' (hecho)')), !x.hecho && h('p', {}, rico(e.texto)), !x.hecho && x.progreso && h('p', { class: 'suave chico' }, `Llevas ${x.progreso}.`)),
      i === toca && e.ir !== 'aprender' && h('button', { type: 'button', class: 'boton', 'data-foco': e.id, onclick: () => lanzar(e) }, e.boton));
  }));
  zona(z.real, S.estado.antes_de_real, () => S.estado.antes_de_real.map(x => h('li', {}, h('span', { class: `casilla ${x.hecho ? 'si' : ''}`, 'aria-hidden': 'true' }, x.hecho && visto()),
    h('div', {}, x.texto, h('span', { class: 'fuera' }, x.hecho ? ' (conseguido)' : ' (pendiente)'), h('small', {}, x.detalle)))));
}

function glosario(texto) {
  const llano = t => t.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  const q = llano(texto.trim());
  const e = Object.entries(GLOSARIO).map(([k, [nombre, , otros]]) => ({ nombre, otros, que: explicacion(k) }))
    .filter(x => !q || llano(`${x.nombre} ${x.otros} ${x.que}`).includes(q)).sort((a, b) => a.nombre.localeCompare(b.nombre, 'es'));
  poner(z.glosario, e.length ? e.map(x => h('div', {}, h('dt', {}, x.nombre), h('dd', {}, x.que, x.otros && h('small', {}, `En otros sitios lo verás como: ${x.otros}`))))
    : h('p', { class: 'vacio' }, 'Esa palabra no está. Prueba con otra, o búscala en inglés.'));
}

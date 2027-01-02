// Cómo habla la página con el simulador cuando vive en GitHub. No hay ningún programa detrás: se lee lo que dejó publicado la última
// revisión, los precios los pregunta el propio móvil y, para cambiar algo, se abre GitHub con la petición ya escrita.
//
// LÍMITES, A PROPÓSITO: a Bitvavo solo se le piden dos cosas públicas, el libro de órdenes y las velas. Ni claves ni nada que enviar.
import { $, h, zona, duracion, hora, dia, mensaje } from './util.js';
import { texto } from './decimal.js';
import * as cuentas from './cuentas.js';

export class Parado extends Error {}

const REPO = $('meta[name=repositorio]').content, GITHUB = `https://github.com/${REPO}`;
const BITVAVO = 'https://api.bitvavo.com/v2', PERMITIDAS = /^\/(BTC-EUR|ETH-EUR)\/(book|candles)$/;
const MERCADOS = Object.keys(cuentas.MERCADOS);
const DIA = 86400, EDAD_MAXIMA = 60, TARDA = 6 * 60;

// ---------- lo que recuerda este móvil ----------

const memoria = {};                              // si el navegador no deja guardar nada, dura hasta cerrar la página
export const recordar = k => { try { return localStorage.getItem(`${REPO} ${k}`); } catch { return memoria[k] ?? null; } };
export const apuntar = (k, x) => { memoria[k] = String(x); try { localStorage.setItem(`${REPO} ${k}`, x); } catch { /* sin permiso para guardar */ } };

let desfase = 0;                                 // por si el reloj del móvil va mal: se compara con el de GitHub
const ahora = () => Date.now() / 1000 + desfase;
const limite = ms => (AbortSignal.timeout ? AbortSignal.timeout(ms) : undefined);

// ---------- lo que publicó GitHub en la última revisión ----------

let publicado = null, mirado = 0, sinPanel = false;
const hojas = {};

async function traer(ruta, opciones) {
  const r = await fetch(`api/${ruta}`, { ...opciones, signal: limite(15000) }).catch(() => { throw new Parado(SITIO.perdido); });
  if (!r.ok) throw r.status >= 500 ? new Parado(SITIO.perdido) : new Error('Esto aún no está publicado. Saldrá en la próxima revisión, dentro de unos minutos.');
  return r;
}

async function ponerAlDia() {
  if (publicado && Date.now() - mirado < (enCamino().length ? 8000 : 30000)) return;
  mirado = Date.now();
  try {
    const r = await traer(`estado.json?t=${mirado}`, { cache: 'no-store' }), nuevo = await r.json();
    const d = Date.parse(r.headers.get('Date')) / 1000 + Number(r.headers.get('Age') || 0) - Date.now() / 1000;
    desfase = Math.abs(d) > 5 ? d : 0;
    if (!publicado || nuevo.ahora >= publicado.ahora) publicado = nuevo;
    sinPanel = false;
  } catch (e) {
    if (!publicado) throw e;
    sinPanel = true;
  }
}

// al volver de GitHub, o al encender la pantalla, se mira enseguida si hay algo nuevo
document.addEventListener('visibilitychange', () => { mirado = 0; });

/** Los demás archivos de esa misma revisión. Solo se descargan una vez. */
async function hoja(nombre) {
  const clave = `${publicado?.ahora}`;
  if (hojas[nombre]?.clave !== clave) hojas[nombre] = { clave, datos: await (await traer(`${nombre}.json?v=${clave}`)).json() };
  return hojas[nombre].datos;
}

// ---------- los precios, en directo desde el móvil ----------

const libros = {}, fallos = {}, graficos = {};
let castigo = 0;

async function bitvavo(ruta, parametros) {
  if (!PERMITIDAS.test(ruta)) throw new Error('Esa consulta no está permitida.');
  if (Date.now() < castigo) throw new Error('Bitvavo ha pedido que esperemos un rato antes de volver a preguntar.');
  let r;
  try {
    r = await fetch(`${BITVAVO}${ruta}?${new URLSearchParams(parametros)}`, { method: 'GET', credentials: 'omit', referrerPolicy: 'no-referrer', cache: 'no-store', signal: limite(9000) });
  } catch {
    throw new Error('No consigo leer los precios de Bitvavo. Revisa la conexión del móvil.');
  }
  if (r.status === 429) castigo = Date.now() + 15 * 60000;
  if (!r.ok) throw new Error(`Bitvavo ha respondido con un error (${r.status}).`);
  return r.json();
}

async function leerLibro(m) {
  try {
    libros[m] = cuentas.leerLibro(await bitvavo(`/${m}/book`, { depth: 100 }));
    fallos[m] = null;
  } catch (e) {
    fallos[m] = e.message;
  }
}

/** Nada si se puede operar. Si no, por qué no. */
function motivo(m) {
  if (publicado.mercados[m].reglas?.abierto === false) return `Bitvavo tiene cerrado el mercado ${m} ahora mismo.`;
  if (!libros[m]) return fallos[m] || 'Todavía estoy pidiendo los precios a Bitvavo.';
  const edad = ahora() - libros[m].momento;
  if (edad < -EDAD_MAXIMA) return 'La hora de tu móvil no cuadra con la de los precios.';
  return edad > EDAD_MAXIMA ? `El último precio tiene ${duracion(edad)}. Con más de 60 segundos no se opera. ${fallos[m] || ''}`.trim() : null;
}

const RANGOS = { dia: ['15m', 96, 60], semana: ['1h', 168, 120], mes: ['4h', 180, 300], anio: ['1d', 365, 900] };

async function velas(m, rango) {
  const [interval, limit, vigencia] = RANGOS[rango], clave = m + rango, guardado = graficos[clave];
  if (guardado && Date.now() - guardado.t < vigencia * 1000) return guardado.velas;
  try {
    const d = (await bitvavo(`/${m}/candles`, { interval, limit })).map(v => v.slice(0, 5)).sort((a, b) => a[0] - b[0]);
    if (!d.length || d.some(v => v.some(x => !(Number(x) > 0)))) throw new Error('Bitvavo ha enviado un gráfico que no cuadra.');
    graficos[clave] = { t: Date.now(), velas: d };
  } catch (e) {
    if (!guardado) throw e;
  }
  return graficos[clave].velas;
}

/** Lo publicado, con el valor de cada cartera puesto al precio de este momento. */
function enVivo() {
  const e = publicado, motivos = Object.fromEntries(MERCADOS.map(m => [m, motivo(m)]));
  const buenos = Object.fromEntries(MERCADOS.filter(m => !motivos[m]).map(m => [m, libros[m]]));
  const mercados = Object.fromEntries(MERCADOS.map(m => {
    const x = e.mercados[m], l = libros[m];
    return [m, { ...x, motivo: motivos[m], ...(l && { compra: texto(l.bids[0][0]), venta: texto(l.asks[0][0]), minimo: x.reglas && texto(cuentas.minimo(e, libros, m)) }) }];
  }));
  const r = { ...e, ahora: ahora(), revisado: e.ahora, mercados, conectando: false, motivo: MERCADOS.map(m => motivos[m]).find(Boolean) || null };
  if (!e.empezado) return r;
  const vistos = Number(recordar('avisos') ?? Math.max(0, ...e.avisos.filter(a => a.momento < e.ahora - DIA).map(a => a.id)));
  const nuevos = e.avisos.filter(a => a.id > vistos);
  Object.assign(r, { carteras: e.carteras.map(c => cuentas.conPrecios(c, buenos, e)), avisos: nuevos.slice(0, 6), avisos_total: nuevos.length });
  if (recordar(`resumen ${e.carteras[0].ronda}`)) r.pasos = { ...e.pasos, semana: { ...e.pasos.semana, hecho: true } };
  return r;
}

// ---------- lo mismo que se le puede pedir al simulador del ordenador ----------

const RUTAS = {
  async estado() {
    await Promise.all([ponerAlDia(), ...MERCADOS.map(leerLibro)]);
    return enVivo();
  },
  async previa(_, pedido) {
    const m = pedido.mercado;
    if (!libros[m] || ahora() - libros[m].momento > 5) await leerLibro(m);
    const no = motivo(m);
    if (no) throw new Error(`${no} No se puede operar.`);
    const r = cuentas.previa(pedido, enVivo(), libros);
    if (enCamino().some(x => x.que === 'orden')) r.avisos.push('Tienes otra orden de camino: estos números aún no la cuentan.');
    return r;
  },
  velas: q => velas(q.get('mercado'), q.get('rango')),
  comparativa: () => hoja('comparativa'),
  diario: () => hoja('diario'),
  historico: () => hoja('historico'),
  async resumen() {
    if (publicado.dias >= 7) apuntar(`resumen ${publicado.carteras[0].ronda}`, 1);
    return hoja('resumen');
  },
  'avisos-vistos': (_, { hasta }) => apuntar('avisos', hasta),
};

export async function pedir(ruta, cuerpo) {
  const [que, consulta] = ruta.split('?');
  return RUTAS[que](new URLSearchParams(consulta), cuerpo);
}

export const archivo = que => `api/${que}.csv`;

// ---------- enviar algo: se abre GitHub con la petición escrita y tú la confirmas allí ----------

const enviadas = () => { try { return JSON.parse(recordar('envios') || '[]').filter(x => ahora() - x.t < DIA); } catch { return []; } };
const guardar = lista => apuntar('envios', JSON.stringify(lista));
const contestada = x => publicado?.pedidos?.find(p => p.ref === x.ref);
const enCamino = () => enviadas().filter(x => !contestada(x));
const aparte = url => ({ href: url, target: '_blank', rel: 'noopener noreferrer' });
const respuesta = p => (p.ok || /no (se ha|la he) hecho/i.test(p.texto) ? p.texto : `No se ha hecho. ${p.texto}`);

/** No devuelve nada: el resultado llega un poco más tarde y se enseña arriba. */
export function enviar(que, datos, titulo) {
  if (que === 'bot/regla') cuentas.revisarRegla(datos);
  const ref = [...crypto.getRandomValues(new Uint8Array(9))].map(x => x.toString(36).padStart(2, '0')).join('');
  const title = titulo.replace(/\u00a0/g, ' ');
  const body = `Pulsa «Create» para enviarlo. Es una petición para el simulador, con dinero ficticio.\n\n\`\`\`json\n${JSON.stringify({ que, ref, ...datos })}\n\`\`\`\n`;
  const url = `${GITHUB}/issues/new?${new URLSearchParams({ title, body })}`;
  if (url.length > 7500) throw new Error('El texto que has escrito es demasiado largo para enviarlo. Acórtalo un poco.');
  guardar([...enviadas(), { ref, que, titulo: title, url, t: ahora() }]);
  mirado = 0;
  h('a', aparte(url)).click();
  pintarEnvios();
  return null;
}

/** Cómo va lo que has enviado. Si GitHub abre dos veces lo mismo no pasa nada: el simulador solo lo cumple una. */
export function pintarEnvios() {
  const lista = enviadas().reverse().map(x => ({ ...x, p: contestada(x), tarda: ahora() - x.t > TARDA })), caja = $('#envios');
  for (const { ref, p } of lista) {
    if (!p) esperando.add(ref);
    else if (esperando.delete(ref) && caja.getBoundingClientRect().bottom < 60) mensaje(respuesta(p));      // si estás más abajo, no lo verías
  }
  zona(caja, lista.map(x => [x.ref, x.p?.numero, x.tarda]), () => lista.map(({ ref, titulo, url, p, tarda }) => {
    const boton = (t, onclick) => h('button', { type: 'button', class: 'enlace', 'data-foco': `${ref}${t}`, onclick }, t);
    const olvidar = () => { guardar(enviadas().filter(x => x.ref !== ref)); pintarEnvios(); };
    const [clase, que, ...botones] = p ? [p.ok ? 'hecho' : 'mal', respuesta(p), boton('Entendido', olvidar)]
      : [tarda ? 'mal' : '', tarda ? 'Aún no ha llegado. ¿Pulsaste «Create» en GitHub?' : 'Falta que pulses «Create» en GitHub. Desde ahí, tarda uno o dos minutos y lo verás aquí.',
        h('a', { ...aparte(url), class: 'enlace', 'data-foco': `${ref}abrir` }, 'Abrir GitHub otra vez'), boton('No lo envié', olvidar)];
    return h('div', { class: `envio ${clase}` }, h('p', {}, h('strong', {}, titulo)), h('p', {}, que), h('p', { class: 'envio-pie' }, botones));
  }));
}
const esperando = new Set();

// ---------- avisos y textos propios de esta versión ----------

export function alarma(e, parado) {
  if (parado || !e) return parado ? SITIO.perdido : '';
  const retraso = e.ahora - e.revisado;
  if (e.motivo) return `Sin precios en directo. ${e.motivo}`;
  if (sinPanel) return `No consigo poner al día tu panel. Lo que ves es de las ${hora(e.revisado)}.`;
  if (retraso > e.hueco) return `GitHub lleva ${duracion(retraso)} sin revisar los precios. Mientras tanto, el bot y tus órdenes esperan. `
    + (retraso > 3 * 3600 ? 'Ponlo en marcha otra vez: en la guía tienes cómo.' : 'Suele arreglarse solo.');
  return e.error_config || '';
}

export const comoSeEnvia = () => h('p', { class: 'suave' }, 'Se abrirá GitHub con la petición escrita. Pulsa allí el botón verde «Create» y vuelve.');

/** Cuándo trabajó el simulador por última vez. */
export const revision = e => (e.ahora - e.revisado > DIA ? `Última revisión: ${dia(e.revisado)}` : `Revisado hace ${duracion(Math.max(0, e.ahora - e.revisado))}`);

export const entrada = {
  falta: e => !e.empezado || !recordar('visto'),
  texto: 'Para saber si lo hace bien compite con otras [[cartera|carteras]], también de 300 €. **Trabajan solas, día y noche**: no hay que hacer nada ni tener nada encendido.',
  boton: e => (e.empezado ? 'Ver el bot' : ''),
  espera: 'Tus carteras se están preparando. Tarda unos minutos y esta página se actualiza sola.',
  entrar: async () => apuntar('visto', 1),
};

export const SITIO = {
  cada: 10000,
  perdido: 'No consigo abrir tu panel. Revisa la conexión del móvil; lo sigo intentando.',
  boton: { compra: 'Enviar la compra', venta: 'Enviar la venta', espera: 'Enviar la orden' },
  solo: 'El bot mira los precios cada diez minutos, compra y vende cuando toca, y te escribe un correo cada vez que hace algo. No hace falta que tengas nada encendido.',
  nota: 'Se abre GitHub con todo escrito. Pulsa allí el botón verde «Create» y vuelve: se hace en uno o dos minutos, con dinero ficticio.',
  publico: 'Tu GitHub es público: no escribas aquí nada personal.',
  esperan: 'Se harán solas si el precio real llega, aunque no tengas nada encendido. Mientras tanto, ese dinero queda apartado.',
  llego: 'El precio ya ha llegado. Se hará en la próxima revisión.',
  golpe: 'o entre dos revisiones',
  corte: 'GitHub tardó más de lo normal en revisar los precios.',
  deCuando: e => `Números de la última revisión, a las ${hora(e.revisado)}.`,
  primero: [
    ['Si quieres comprar o vender tú', [
      'Al enviar una orden se abre GitHub con todo ya escrito. Pulsa el botón verde «Create» y vuelve. En uno o dos minutos verás aquí arriba cómo ha quedado.',
      'La primera vez te pedirá entrar en tu cuenta de GitHub. Es lo que impide que otra persona opere con tus carteras.',
      '¿Se abre la aplicación de GitHub y no sale nada escrito? Vuelve aquí, mantén pulsado «Abrir GitHub otra vez» y elige abrirlo en el navegador.',
      'Se hace al precio que haya cuando llega. Si se ha movido más de un 1 % en tu contra, no se hace y te lo dice.']],
  ],
  guia: [
    ['Cómo funciona sola', [
      'El simulador vive en GitHub, una web que guarda programas y también los pone en marcha. Cada diez minutos, más o menos, mira los precios, hace trabajar a todas las carteras y actualiza esta página. No hace falta que tengas nada encendido.',
      'GitHub a veces se retrasa. A los bots casi les da igual, porque deciden cada hora o cada cuatro. Si pasan más de 45 minutos sin revisar, queda apuntado en el Diario y no se inventa lo que habría hecho.',
      'Los precios de esta página sí son en directo: los lee tu móvil cada pocos segundos.']],
    ['Avisos', [
      'Cuando el bot compra, vende o le salta el freno, GitHub te escribe un correo. También si operas a mano y una de tus órdenes se hace o el precio llega a una de tus salidas.']],
    ['Quién puede verlo', [
      'Cualquiera que tenga el enlace puede ver tus carteras ficticias y lo que escribas en ellas. Cambiarlas, solo tú. No pongas nada personal en tus notas.']],
    ['Tenerlo como una aplicación', [
      'En iPhone, ábrelo con Safari, pulsa el botón de compartir y «Añadir a pantalla de inicio». En Android, ábrelo con Chrome, pulsa los tres puntos y «Añadir a pantalla de inicio».']],
    ['Cómo pararlo y volver a ponerlo en marcha', [
      'Entra en tu proyecto de GitHub, pulsa «Actions», elige «Simulador» y, en los tres puntos, «Disable workflow». No se pierde nada.',
      'Para que vuelva, pulsa «Enable workflow», después «Run workflow» y, en el cuadro que se abre, el botón verde.',
      'Si aquí ves que lleva horas sin revisar los precios, GitHub lo ha dejado parado. Basta con «Run workflow». También se despierta solo cuando envías una orden.']],
  ],
  enlace: [`${GITHUB}/actions`, 'Abrir mi proyecto en GitHub'],
};

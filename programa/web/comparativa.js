// Comparativa: las carteras frente a frente, y la regla del bot probada con precios antiguos.
import { S, h, poner, zona, rico, termino, euros, precio, tanto, tono, numero, tasa, diaAnio, diaHora, dia, hora, mes, actualizar, copiar, dialogo, mensaje } from './util.js';
import { pedir, enviar, comoSeEnvia, archivo, SITIO } from './conexion.js';
import { cual, fraseBot, fraseFreno } from './bot.js';
import { COLOR } from './textos.js';
import { enEje, grafico } from './graficos.js';

let z = null, prueba = null, reloj, relojPrueba;

export function montar(hoja) {
  z = { cuando: h('p', { class: 'suave chico', style: 'margin:-10px 0 16px', hidden: !SITIO.deCuando }), grafico: h('div'), tabla: h('div'), explica: h('div', { class: 'explica' }), bot: h('section'), graficoBot: h('div', { style: 'margin-top:18px' }), rapido: h('section', { class: 'zona' }), prueba: h('section', { class: 'zona' }), guardadas: h('section', { class: 'zona' }) };
  hoja.append(
    h('div', { class: 'principal' }, h('h1', {}, 'Comparativa'),
      h('p', { class: 'texto', style: 'margin-bottom:20px' }, rico('Todas las carteras empezaron con 300 €. La rival es [[notocar|comprar y no tocar]]: si un bot no le gana, tanto comprar y vender no está sirviendo de nada.')),
      z.cuando, z.grafico, z.tabla),
    h('aside', { class: 'lateral', 'aria-label': 'Explicación' }, h('section', {}, h('h2', {}, 'Qué quieren decir estos números'), z.explica),
      h('section', { class: 'tramo-lateral' }, h('h2', {}, 'Llévate tus datos'),
        h('p', {}, 'El resumen semanal es un texto listo para pegar donde quieras. Los archivos CSV se abren con Excel.'),
        h('div', { class: 'botonera' }, h('button', { type: 'button', class: 'boton', onclick: resumen }, 'Copiar resumen semanal'),
          h('a', { class: 'boton secundario', href: archivo('operaciones'), download: '' }, 'Descargar operaciones (CSV)'),
          h('a', { class: 'boton secundario', href: archivo('evolucion'), download: '' }, 'Descargar evolución (CSV)')))),
    h('div', { class: 'ancho' }, h('div', { class: 'zona' }, z.bot, z.graficoBot, z.rapido, z.prueba, z.guardadas),
      h('p', { class: 'pie' }, h('button', { type: 'button', class: 'enlace', onclick: deNuevo }, 'Empezar una simulación nueva'), ' La actual no se borra: queda guardada aquí.')));
  traer();
  traerPrueba();
}

export function desmontar() {
  z = null;
  clearTimeout(reloj);
  clearTimeout(relojPrueba);
}

export function refrescar() {
  bot();
  rapido();
  const r = S.estado.bot.regla;
  if (prueba && Object.keys(r).some(k => Number(r[k]) !== Number(prueba.regla[k]))) reglaNueva();
}

/** Los números de la regla vieja no deben quedarse a la vista. */
function reglaNueva() {
  prueba = null;
  poner(z.prueba);
  traer();
  traerPrueba();
}

async function traer() {
  clearTimeout(reloj);
  try {
    const d = await pedir('comparativa');
    if (!z) return;
    pintar(d);
  } catch (e) {
    if (z && !z.tabla.childNodes.length) poner(z.tabla, h('p', { class: 'vacio' }, e.message));
  }
  if (z) reloj = setTimeout(traer, 20000);
}

function pintar(d) {
  bot();
  rapido();
  if (SITIO.deCuando) z.cuando.textContent = SITIO.deCuando(S.estado);
  grafico(z.grafico, {
    series: d.carteras.map(c => ({ nombre: c.nombre, color: COLOR[c.tipo], puntos: d.curvas[c.tipo].map(([t, v]) => [t * 1000, Number(v)]) })),
    alto: w => Math.min(460, Math.max(330, w * 0.36)), nombres: true, amplitud: 6, eje: enEje, valor: n => euros(n),
    referencia: { valor: 300, texto: 'los 300 € del principio' },
    descripcion: `Valor de las carteras desde el ${diaAnio(d.inicio)}. ${d.carteras.map(c => `${c.nombre}: ${euros(c.valor)}`).join('. ')}.`,
  });
  zona(z.tabla, d.carteras, () => tabla('Vale ahora', d.carteras));
  zona(z.explica, d.explicacion, () => d.explicacion.map(t => h('p', {}, t)));
  z.guardadas.hidden = !d.guardadas.length;
  zona(z.guardadas, d.guardadas, () => d.guardadas.length && [h('h2', {}, 'Carteras guardadas'),
    h('p', { class: 'texto suave' }, 'Ya no operan. Se conservan con el valor que tenían el día que las cerraste.'),
    tabla('Valor final', d.guardadas)]);
}

// en el móvil no cabe una tabla de seis columnas: cada cartera ocupa un bloque y cada número lleva su nombre al lado
const NUMEROS = [() => termino('neto', 'Resultado neto'), () => [termino('comision', 'Comisiones'), ' pagadas'], () => termino('peorcaida', 'Peor caída'), () => 'Operaciones'];

const tabla = (valor, lista) => h('div', { class: 'desliza', style: 'margin-top:18px' }, h('table', { class: 'tabla apilada', role: 'table' },
  h('thead', { role: 'rowgroup' }, h('tr', { role: 'row' }, h('th', { role: 'columnheader' }, 'Cartera'), h('th', { class: 'num', role: 'columnheader' }, valor),
    NUMEROS.map(n => h('th', { class: 'num', role: 'columnheader' }, n())))),
  h('tbody', { role: 'rowgroup' }, lista.map(fila))));

function fila(c) {
  const g = c.estado === 'archivada', r = c.regla && JSON.parse(c.regla);
  const dato = (i, clase, ...x) => h('td', { class: `num ${clase}`, role: 'cell' }, h('span', { class: 'rotulo' }, NUMEROS[i]()), x);
  return h('tr', { class: c.tipo === cual() && !g ? 'tuya' : null, role: 'row' },
    h('td', { role: 'cell' }, h('i', { class: 'clave', style: `background:${COLOR[c.tipo]}` }), h('strong', {}, c.nombre), c.estado === 'pausada' && ' (parado)',
      r && h('small', {}, `${c.tipo === 'rapido' ? 'Decide cada hora. ' : ''}Regla de ejemplo, sin demostrar${g || r.corta !== 20 || r.larga !== 50 ? `: medias de ${r.corta} y ${r.larga}` : ''}`),
      c.tipo === 'periodica' && h('small', {}, c.hechas >= c.semanas ? 'Ya hizo sus 12 compras' : g ? `Hizo ${c.hechas} de ${c.semanas} compras` : `${c.hechas} de ${c.semanas} compras; la próxima, el ${dia(c.proxima)}`),
      g && h('small', {}, `Del ${diaAnio(c.creada)} al ${diaAnio(c.archivada)}`)),
    h('td', { class: 'num', role: 'cell' }, euros(c.valor)), dato(0, tono(c.resultado), h('strong', {}, euros(c.resultado, true)), h('small', {}, tanto(c.rendimiento, true))),
    dato(1, '', euros(c.comisiones)), dato(2, '', tanto(c.peor_caida)), dato(3, '', String(c.operaciones)));
}

// ---------- resumen semanal y empezar de nuevo ----------

async function resumen() {
  try {
    const { texto } = await pedir('resumen');
    const ok = await copiar(texto);
    // algunos móviles solo dejan copiar justo al pulsar; por eso hay otro botón cuando la primera vez no ha podido
    dialogo({ titulo: ok ? 'Resumen copiado' : 'Tu resumen semanal', ancho: 'ancha',
      cuerpo: [ok && h('p', {}, 'Ya puedes pegarlo donde quieras. Esto es lo que has copiado:'), h('pre', { tabindex: '0' }, texto)],
      acciones: [!ok && { texto: 'Copiar', hacer: async () => { if (!await copiar(texto)) throw new Error('No he podido copiarlo. Selecciona el texto y cópialo tú.'); mensaje('Resumen copiado'); } },
        navigator.share && matchMedia('(pointer: coarse)').matches && { texto: 'Compartir', hacer: () => navigator.share({ text: texto }).catch(() => false) }].filter(Boolean) });
    actualizar();
  } catch (e) {
    mensaje(e.message);
  }
}

function deNuevo() {
  dialogo({
    titulo: '¿Empezar una simulación nueva?', cerrar: 'Seguir con la mía',
    cuerpo: [h('p', {}, 'Todas las carteras vuelven a 300 € y los pasos para aprender empiezan desde el principio.'),
      h('p', {}, 'Las actuales no se borran: quedan guardadas en la Comparativa y en el Diario. Empezar otra vez cada vez que vas perdiendo es engañarse, así que hazlo solo si tienes un motivo.'), comoSeEnvia()],
    acciones: [{ texto: 'Empezar de nuevo', hacer: async () => {
      if (await enviar('empezar-de-nuevo', {}, 'Empezar una simulación nueva')) mensaje('Simulación nueva en marcha');
      await actualizar();
      location.hash = '#/cartera';
    } }],
  });
}

// ---------- el bot ----------

function bot() {
  const b = S.estado.bot;
  zona(z.bot, [b.estado, b.regla, b.corta, b.entrada, b.salida, b.proxima_vela, b.reglas_probadas, b.frenos, S.estado.carteras[3].monedas.length], () => {
    const r = b.regla;
    return [h('div', { class: 'estado-bot' }, h('h2', {}, 'Qué está haciendo el bot'), h('span', { class: 'sin-demostrar' }, 'Regla de ejemplo, sin demostrar')),
      h('p', { class: 'texto' }, fraseBot(b)),
      h('p', { class: 'texto suave' }, rico(`Mira [[vela|velas]] de 4 horas ya cerradas. Compra cuando la [[media]] de ${r.corta} [[cruce|cruza]] por encima de la de ${r.larga} y vende cuando cruza por debajo o si cae un ${tasa(r.caida)} desde la compra. Arriesga como mucho el ${tasa(r.riesgo)} por operación${S.estado.carteras[3].monedas.length ? '' : `: ahora compraría ${euros(b.compraria)}`}. Si el precio cae de golpe ${SITIO.golpe}, puede perder algo más. ${fraseFreno(r)}${b.estado === 'activa' && b.proxima_vela ? ` Volverá a mirar el ${diaHora(b.proxima_vela / 1000)}.` : ''}`)),
      h('div', { class: 'botonera' },
        b.estado === 'pausada' && h('button', { type: 'button', class: 'boton', 'data-foco': 'rea', onclick: reanudar }, 'Reanudar el bot'),
        h('button', { type: 'button', class: 'boton secundario', 'data-foco': 'regla', onclick: () => cambiarRegla(b) }, 'Cambiar la regla'))];
  });
  if (z.graficoBot._serie === b.ultima_vela && z.graficoBot._regla === b.regla.corta + '/' + b.regla.larga) return;
  z.graficoBot._serie = b.ultima_vela;
  z.graficoBot._regla = b.regla.corta + '/' + b.regla.larga;
  const s = k => b.serie.map(x => [x.t, Number(x[k])]);
  grafico(z.graficoBot, {
    series: [{ nombre: 'Precio de Bitcoin', color: COLOR.precio, puntos: s('p'), fina: true }, { nombre: `Media rápida (${b.regla.corta})`, color: COLOR.rapida, puntos: s('c') }, { nombre: `Media lenta (${b.regla.larga})`, color: COLOR.lenta, puntos: s('l') }],
    alto: 260, nombres: true, eje: n => numero(n, 0), valor: n => precio(Math.round(n)), vacio: 'Descargando las velas de Bitvavo…',
    descripcion: `Precio de Bitcoin y las dos medias que mira el bot, en velas de 4 horas.`,
  });
}

/** El experimento de operar más a menudo. Las cifras son de una prueba hecha aparte una sola vez, con la regla sin retocar. */
function rapido() {
  const b = S.estado.rapido;
  zona(z.rapido, [b.corta, b.entrada, b.salida, b.proxima_vela, b.frenos], () => [h('h2', {}, 'El bot rápido'),
    h('p', { class: 'texto' }, fraseBot(b), b.proxima_vela && ` Volverá a mirar a las ${hora(b.proxima_vela / 1000)}.`),
    h('p', { class: 'texto suave' }, 'Sirve para ver cuánto cuesta operar más a menudo. De enero de 2026 a enero de 2027, con precios reales y 300 €, esta regla habría acabado en 255 € decidiendo cada hora, con 51 € de comisiones. Decidiendo cada cuatro horas, en 288 €, con 13 €.')]);
}

function reanudar() {
  dialogo({
    titulo: '¿Reanudar el bot?', cerrar: 'Dejarlo parado',
    cuerpo: [h('p', {}, 'Se paró para no seguir perdiendo. Si lo reanudas, esperará al próximo cruce hacia arriba y contará la caída desde el valor que tiene ahora.'), comoSeEnvia()],
    acciones: [{ texto: 'Reanudar', hacer: async () => { if (await enviar('bot/reanudar', {}, 'Reanudar el bot')) mensaje('Bot en marcha'); await actualizar(); } }],
  });
}

function cambiarRegla(b) {
  const r = b.regla, cien = x => numero(Number(x) * 100, 1).replace(/,0$/, '');
  const c = (id, etiqueta, valor, unidad) => [h('label', { for: `r-${id}` }, etiqueta), h('span', { class: 'u' }, h('input', { type: 'text', inputmode: 'decimal', id: `r-${id}`, value: valor }), h('span', {}, unidad))];
  dialogo({
    titulo: 'Cambiar la regla del bot', cerrar: 'Dejarla como está',
    cuerpo: [h('p', {}, 'Con una regla nueva, el bot empieza de cero con 300 €. El de ahora queda guardado para que puedas comparar.'),
      b.reglas_probadas > 1 && h('p', { class: 'apunte' }, `Ya has probado ${b.reglas_probadas} reglas. Cuantas más pruebes, más fácil es que una salga bien por pura casualidad.`),
      h('div', { class: 'formula' }, c('corta', 'Media rápida', r.corta, 'velas'), c('larga', 'Media lenta', r.larga, 'velas'), c('caida', 'Vende si cae desde la compra', cien(r.caida), '%'),
        c('riesgo', 'Riesgo máximo por operación (hasta 2)', cien(r.riesgo), '%'), c('pausa', 'Freno: vende todo si su cartera cae', cien(r.pausa), '%')),
      h('label', { class: 'opcion' }, h('input', { type: 'checkbox', id: 'r-vuelve', checked: r.vuelve }), h('span', {}, h('strong', {}, 'Después del freno, sigue solo'), h('small', {}, 'Si lo quitas, se queda parado hasta que tú lo reanudes.'))), comoSeEnvia()],
    acciones: [{ texto: 'Usar esta regla', hacer: async () => {
      const d = Object.fromEntries(['corta', 'larga', 'caida', 'riesgo', 'pausa'].map(k => [k, document.getElementById(`r-${k}`).value]));
      d.vuelve = document.getElementById('r-vuelve').checked;
      if (await enviar('bot/regla', d, `Cambiar la regla del bot: medias de ${d.corta} y ${d.larga}`)) mensaje('El bot empieza de cero con la regla nueva');
      await actualizar();
    } }],
  });
}

// ---------- la regla, probada con precios antiguos ----------

async function traerPrueba() {
  clearTimeout(relojPrueba);
  if (!prueba) {
    if (!z.prueba.childNodes.length) poner(z.prueba, h('h2', {}, 'La regla del bot, probada con precios antiguos'), h('p', { class: 'cargando' }, 'Calculando con todos los precios antiguos…'));
    try {
      prueba = await pedir('historico');
    } catch (e) {
      if (!z) return;
      poner(z.prueba, h('h2', {}, 'La regla del bot, probada con precios antiguos'), h('p', { class: 'vacio' }, e.message));
      relojPrueba = setTimeout(traerPrueba, 6000);
      return;
    }
  }
  if (z) pintarPrueba(prueba);
}

const deFabrica = r => r.corta === 20 && r.larga === 50 && Number(r.caida) === 0.05 && Number(r.riesgo) === 0.02 && Number(r.pausa) === 0.15 && r.vuelve;

function pintarPrueba(d) {
  const lados = [['antiguo', 'El 70 % más antiguo'], ['reciente', 'El 30 % más reciente']];
  const cajas = Object.fromEntries(lados.map(([k]) => [k, h('div')]));
  poner(z.prueba, h('h2', {}, 'La regla del bot, probada con precios antiguos'),
    h('p', { class: 'texto' }, rico(`Esto es una [[pasado|prueba con datos pasados]]: qué habría hecho la regla del bot con 300 € en cada periodo, usando ${numero(d.velas, 0)} velas reales de Bitcoin. Incluye la comisión del ${tasa(d.tasa)} y un ${tasa(d.deslizamiento)} más por operación, porque del pasado no se conserva el libro de órdenes.`)),
    h('p', { class: 'veredicto' }, d.veredicto),
    h('div', { class: 'periodos' }, lados.map(([k, titulo]) => {
      const t = d[k], s = t.otro_freno;
      const f = (a, b, c, x) => h('tr', {}, h('td', {}, a), h('td', { class: 'num' }, b), h('td', { class: 'num' }, x), h('td', { class: 'num' }, c));
      return h('div', {}, h('h3', {}, titulo), h('p', { class: 'suave chico' }, `De ${mes(t.desde / 1000)} a ${mes(t.hasta / 1000)}`), cajas[k], h('p', {}, d.textos[k]),
        h('div', { class: 'desliza', style: 'margin-top:12px' }, h('table', { class: 'tabla chico' },
          h('thead', {}, h('tr', {}, h('th', {}, 'Con 300 €'), h('th', { class: 'num' }, 'Bot'), h('th', { class: 'num' }, d.regla.vuelve ? 'Si se quedara parado' : 'Bot, reanudándolo'), h('th', { class: 'num' }, 'Comprar y no tocar'))),
          h('tbody', {}, f('Acaba en', euros(t.final), euros(t.quieto_final), euros(s.final)), f('Comisiones', euros(t.comisiones), euros(t.quieto_comision), euros(s.comisiones)),
            f('Peor caída', tanto(t.peor_caida), tanto(t.quieto_peor_caida), tanto(s.peor_caida)), f('Operaciones', t.operaciones, 1, s.operaciones),
            f('Ventas con ganancia', `${t.ganadas} de ${t.ganadas + t.perdidas}`, '', `${s.ganadas} de ${s.ganadas + s.perdidas}`)))));
    })),
    h('p', { class: 'texto suave', style: 'margin-top:20px' }, 'Se enseñan los dos periodos por separado porque una regla puede salir bonita en uno por suerte. ',
      deFabrica(d.regla) ? 'La regla no se ha retocado para mejorar estos números, y que algo funcionara antes no garantiza nada.'
        : 'Esta regla la has elegido tú. Si pruebas muchas, alguna habría ganado en el pasado por casualidad, y eso no garantiza nada.'));
  for (const [k] of lados) {
    const t = d[k], pts = c => c.map(([a, b]) => [a, Number(b)]);
    grafico(cajas[k], { series: [{ nombre: 'Bot', color: COLOR.bot, puntos: pts(t.curva) }, { nombre: 'Comprar y no tocar', color: COLOR.mantener, puntos: pts(t.quieto_curva) }],
      alto: 230, conHora: false, eje: enEje, valor: n => euros(n), referencia: { valor: 300, texto: 'los 300 € del principio' },
      descripcion: `${k === 'antiguo' ? 'Periodo antiguo' : 'Periodo reciente'}. ${d.textos[k]}` });
  }
}

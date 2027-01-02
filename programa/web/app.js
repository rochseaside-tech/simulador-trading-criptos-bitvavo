// El marco: menú, precios en directo, avisos de que algo va mal, guía y glosario.
import { $, S, h, poner, zona, rico, precio, tanto, tono, numero, dialogo, mensaje, pegar } from './util.js';
import { pedir, Parado, SITIO, alarma, entrada, revision, pintarEnvios } from './conexion.js';
import { CARTERAS, COLOR, GLOSARIO, GUIA, MONEDAS, explicacion } from './textos.js';
import { chispa, grafico, v } from './graficos.js';
import * as cartera from './cartera.js';
import * as operar from './operar.js';
import * as comparativa from './comparativa.js';
import * as diario from './diario.js';
import * as aprender from './aprender.js';

const PAGINAS = {
  cartera: ['Mi cartera', cartera], operar: ['Operar', operar], comparativa: ['Comparativa', comparativa],
  diario: ['Diario', diario], aprender: ['Aprender', aprender],
};
// los dibujos solo se ven en el móvil, en la barra de abajo
const DIBUJOS = {
  cartera: 'M18 8V5.5H6.5a2.5 2.5 0 0 0 0 5M4 8v8.5A2.5 2.5 0 0 0 6.5 19H20V8.5H6.5M16.4 13.7h.2', operar: 'M7.5 19V5M4 8.5 7.5 5 11 8.5M16.5 5v14M13 15.5l3.5 3.5 3.5-3.5',
  comparativa: 'M4 19.5h16M7 16v-4.5M12 16V5.5M17 16V9', diario: 'M6 4h12v16H6zM9.3 8.5h5.4M9.3 12h5.4M9.3 15.5h3',
  aprender: 'M12 6.7C10.200 5.200 7.3 4.600 3.800 4.600v12.900c3.5 0 6.4.6 8.200 2.100 1.800-1.5 4.7-2.100 8.200-2.100V4.600c-3.5 0-6.4.6-8.200 2.100zM12 6.7v12.900',
};
const hoja = $('#hoja');
let puesta = null, apagado = false, espera;

const ruta = () => {
  const r = location.hash.replace(/^#\/?/, '');
  return PAGINAS[r] ? r : 'cartera';
};

// ---------- páginas ----------

function montar(conFoco) {
  const nueva = entrada.falta(S.estado), r = nueva ? 'bienvenida' : ruta();
  puesta?.pagina.desmontar?.();
  hoja.replaceChildren();
  poner($('#secciones'), !nueva && Object.entries(PAGINAS).map(([k, [nombre]]) =>
    h('a', { class: 'seccion', href: `#/${k}`, 'aria-current': k === r ? 'page' : null }, v('svg', { class: 'dibujo', viewBox: '0 0 24 24', 'aria-hidden': 'true' }, v('path', { d: DIBUJOS[k] })), nombre)));
  const pagina = r === 'bienvenida' ? bienvenida : PAGINAS[r][1];
  document.title = `${r === 'bienvenida' ? 'Bienvenida' : PAGINAS[r][0]}, simulador de criptos v${S.estado.version}`;
  puesta = { r, pagina };
  pagina.montar(hoja);
  if (conFoco) {
    scrollTo(0, 0);
    hoja.focus({ preventScroll: true });
  }
}

const bienvenida = {
  montar(sitio) {
    this.accion = h('div');
    const caja = h('div'), nota = h('p', { class: 'suave', style: 'margin-top:12px' });
    sitio.append(h('div', { class: 'bienvenida' },
      h('h1', {}, 'Un bot que compra y vende Bitcoin solo, sin arriesgar un euro'),
      h('p', { class: 'texto' }, rico('Trabaja con **300 € ficticios y los precios reales de Bitvavo**. Aquí ves qué hace, por qué lo hace y si gana o pierde, con las [[comision|comisiones]] descontadas.')),
      h('p', { class: 'texto' }, rico(entrada.texto)),
      h('ul', { class: 'cuatro' }, ['bot', 'rapido', 'mantener', 'periodica', 'manual'].map(k => [k, CARTERAS[k]]).map(([k, [nombre, que]]) =>
        h('li', {}, h('i', { class: 'clave', style: `background:${COLOR[k]}` }), h('h3', {}, nombre), h('p', {}, que)))),
      this.accion,
      h('p', { class: 'suave texto', style: 'margin-top:24px;font-size:16px' }, 'Nadie puede prometerte que vas a ganar dinero con esto, y este simulador tampoco lo hace. Sirve para que lo compruebes con tus propios números antes de arriesgar los tuyos.')),
    h('aside', { class: 'lateral', 'aria-label': 'Precio de Bitcoin' }, h('h2', {}, 'Bitcoin en el último mes'), caja, nota));
    pedir('velas?mercado=BTC-EUR&rango=mes').then(velas => {
      if (!caja.isConnected) return;
      const alto = Math.max(...velas.map(v => Number(v[2]))), bajo = Math.min(...velas.map(v => Number(v[3])));
      grafico(caja, { series: [{ nombre: 'Bitcoin', color: COLOR.precio, puntos: velas.map(v => [v[0], Number(v[4])]) }], alto: 230, derecha: true, tabla: false,
        eje: n => numero(n, 0), valor: n => precio(Math.round(n)), descripcion: `Precio de Bitcoin en el último mes, entre ${precio(Math.round(bajo))} y ${precio(Math.round(alto))}.` });
      nota.textContent = `Son los precios con los que trabaja el bot. Entre el más alto y el más bajo de este mes hay un ${tanto((alto - bajo) / alto)}: con dinero real, eso se nota.`;
    }).catch(() => { nota.textContent = 'El gráfico aparecerá cuando lleguen los precios de Bitvavo.'; });
    this.refrescar();
  },
  refrescar() {
    const texto = entrada.boton(S.estado);
    zona(this.accion, [texto], () => (texto ? h('button', { type: 'button', class: 'boton grande', onclick: entrar }, texto) : h('p', { class: 'texto', role: 'status' }, entrada.espera)));
  },
};

async function entrar(ev) {
  const boton = ev.currentTarget;
  boton.disabled = true;
  try {
    await entrada.entrar();
    location.hash = '#/cartera';
    await vuelta();
    scrollTo(0, 0);
  } catch (e) {
    mensaje(e.message);
    boton.disabled = false;
  }
}

// ---------- precios del menú ----------

const dias = {};                    // las últimas 24 horas de cada moneda, para la línea pequeña y el porcentaje

async function traerDias() {
  for (const m of document.hidden ? [] : Object.keys(MONEDAS)) {
    try {
      dias[m] = (await pedir(`velas?mercado=${m}&rango=dia`)).map(x => [Number(x[1]), Number(x[4])]);
    } catch { /* el precio se ve igual, sin la línea */ }
  }
  if (S.estado && !apagado) pintarPrecios();
  if (!apagado) setTimeout(traerDias, Object.keys(dias).length ? 120000 : 5000);
}

function pintarPrecios() {
  const e = S.estado, lista = Object.entries(e.mercados), vivo = !S.parado && !e.motivo && !e.conectando, dentro = !entrada.falta(e);
  zona($('#precios'), [lista.map(([, x]) => x.venta), Object.values(dias).map(d => d.at(-1)), vivo, S.parado, e.conectando, dentro], () => [
    lista.map(([k, x]) => {
      const d = dias[k], cambio = d && x.venta ? Number(x.venta) / d[0][0] - 1 : null;
      return h(dentro ? 'a' : 'div', { class: 'cotiza', href: dentro ? '#/operar' : null, 'data-foco': `p${k}`, onclick: dentro ? () => operar.elegir(k) : null },
        h('span', {}, x.nombre), d ? chispa(d.map(c => c[1])) : h('span'),
        h('strong', {}, x.venta ? precio(x.venta) : '…'), h('span', { class: `cotiza-cambio ${tono((cambio || 0) * 1000)}`, title: 'Cambio en 24 horas' }, cambio == null ? '' : tanto(cambio, true)));
    }),
    h('small', {}, S.parado ? 'El simulador está parado.' : e.conectando ? 'Pidiendo los precios a Bitvavo…' : e.motivo ? 'Precios sin actualizar.'
      : 'Precios reales de Bitvavo, en directo. El porcentaje es el cambio en 24 horas.')]);
}

function pintarMarco() {
  const e = S.estado, t = pegar(apagado ? '' : alarma(e, S.parado)), a = $('#alarma'), r = $('#revision');
  a.hidden = !t;
  if (a.textContent !== t) a.textContent = t;
  document.documentElement.style.setProperty('--aviso', `${a.offsetHeight}px`);     // para que el aviso no tape el ticket
  r.textContent = pegar(e ? revision(e) : '');
  r.hidden = !r.textContent;
  pintarEnvios();
}

// ---------- latido de la página ----------

async function vuelta() {
  clearTimeout(espera);
  if (apagado || (document.hidden && S.estado)) return;            // con la pantalla apagada no hace falta preguntar nada
  try {
    const e = await pedir('estado');
    if (apagado) return;                                           // se ha pulsado «Apagar» mientras llegaba la respuesta
    if (S.estado && S.estado.marcha !== e.marcha) { location.reload(); return; }
    S.estado = e;
    S.parado = false;
    if (!puesta || (puesta.r === 'bienvenida') !== entrada.falta(e)) montar();
    else puesta.pagina.refrescar?.();
  } catch (err) {
    if (apagado) return;
    S.parado = err instanceof Parado;
    if (!S.parado) console.error(err);
    if (!S.estado) poner(hoja, h('p', { class: 'cargando' }, S.parado ? SITIO.perdido : err.message));
    else puesta?.pagina.refrescar?.();
  }
  if (S.estado) pintarPrecios();
  pintarMarco();
  clearTimeout(espera);
  espera = setTimeout(vuelta, S.estado?.conectando ? 1000 : SITIO.cada);
}

document.addEventListener('actualizar', async ev => { await vuelta(); ev.detail?.(); });
document.addEventListener('visibilitychange', () => { if (!document.hidden) vuelta(); });
addEventListener('hashchange', () => S.estado && !entrada.falta(S.estado) && !apagado && montar(true));

// ---------- guía, modo claro u oscuro, apagar y glosario ----------

function guia() {
  dialogo({
    titulo: 'Guía de uso', ancho: 'ancha',
    cuerpo: h('div', { class: 'guia' }, [...GUIA.slice(0, 3), ...(SITIO.primero || []), ...GUIA.slice(3, -1), ...SITIO.guia, GUIA.at(-1)].map(([titulo, parrafos]) => [h('h3', {}, titulo), parrafos.map(p => h('p', {}, rico(p)))]),
      SITIO.enlace && h('p', { style: 'margin-top:20px' }, h('a', { href: SITIO.enlace[0], target: '_blank', rel: 'noopener noreferrer' }, SITIO.enlace[1])),
      h('p', { class: 'suave chico', style: 'margin-top:24px' }, `Simulador de criptos v${S.estado?.version || ''}`)),
  });
}

const nombreTema = () => { $('#tema').textContent = document.documentElement.dataset.tema === 'oscuro' ? 'Modo claro' : 'Modo oscuro'; };

function apagar() {
  dialogo({
    titulo: '¿Apagar el simulador?', cerrar: 'Dejarlo en marcha',
    cuerpo: h('p', {}, 'Tus carteras quedan guardadas. Mientras esté apagado, el bot no opera y tus órdenes esperan. Para volver, abre el archivo ARRANCAR.'),
    acciones: [{
      texto: 'Apagar', hacer: async () => {
        await pedir('apagar', {});
        apagado = true;
        clearTimeout(espera);
        puesta?.pagina.desmontar?.();
        poner($('#secciones'));
        poner($('#precios'));
        $('#ajustes').hidden = true;
        pintarMarco();
        document.title = 'Simulador apagado';
        poner(hoja, h('div', { class: 'bienvenida' }, h('h1', {}, 'Simulador apagado'),
          h('p', { class: 'texto' }, 'Ya puedes cerrar esta pestaña. Tus carteras están guardadas.'),
          h('p', { class: 'texto' }, 'Para volver, haz doble clic en ARRANCAR.')));
      },
    }],
  });
}

function abrirNota(boton) {
  const n = $('#nota'), clave = boton.dataset.termino, e = GLOSARIO[clave];
  if (!e) return;
  poner(n, h('strong', {}, e[0]), explicacion(clave), e[2] && h('small', {}, `En otros sitios lo verás como: ${e[2]}`));
  n.setAttribute('aria-label', e[0]);
  n.hidden = false;
  if (n.showPopover) {
    n.setAttribute('popover', 'auto');
    if (!n.matches(':popover-open')) n.showPopover();
  }
  const b = boton.getBoundingClientRect(), w = n.offsetWidth, alto = n.offsetHeight;
  n.style.left = `${Math.max(12, Math.min(b.left - 8, innerWidth - w - 12))}px`;
  n.style.top = `${b.bottom + alto + 10 < innerHeight ? b.bottom + 6 : Math.max(8, b.top - alto - 6)}px`;
}

function cerrarNota() {
  const n = $('#nota');
  if (n.hidePopover && n.matches(':popover-open')) n.hidePopover();
  n.hidden = true;
}

document.addEventListener('click', ev => {
  if (ev.target.closest('.saltar')) { ev.preventDefault(); hoja.focus(); return; }
  const t = ev.target.closest('[data-termino]'), a = ev.target.closest('[data-accion]')?.dataset.accion;
  if (t) { ev.preventDefault(); abrirNota(t); return; }
  if (!ev.target.closest('#nota')) cerrarNota();
  if (a === 'guia') guia();
  if (a === 'apagar') apagar();
  if (a === 'tema') { window.cambiarTema(); nombreTema(); }
});
document.addEventListener('keydown', ev => { if (ev.key === 'Escape') cerrarNota(); });
addEventListener('scroll', cerrarNota, { passive: true });
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', nombreTema);

nombreTema();
vuelta();
traerDias();

// Cómo habla la página con el simulador. Esta pieza es la del ordenador: el programa está detrás y contesta al momento.
// La versión de GitHub usa en su lugar movil/conexion.js, que ofrece lo mismo sin que haya ningún programa detrás.
import { $ } from './util.js';

export class Parado extends Error {}
const ficha = $('meta[name=ficha]').content;

export async function pedir(ruta, cuerpo) {
  let r;
  try {
    r = await fetch(`api/${ruta}`, cuerpo === undefined ? { cache: 'no-store' }
      : { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Ficha': ficha }, body: JSON.stringify(cuerpo) });
  } catch {
    throw new Parado('El simulador está parado.');
  }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || 'Algo ha fallado dentro del simulador.');
  return d;
}

/** Cambia algo: una orden, una nota, la regla del bot... Aquí se hace al momento y devuelve cómo ha quedado. */
export const enviar = (que, datos = {}) => pedir(que, datos);

/** Lo que recuerda este navegador. */
export const recordar = k => { try { return localStorage.getItem(k); } catch { return null; } };
export const apuntar = (k, x) => { try { localStorage.setItem(k, x); } catch { /* sin permiso para guardar */ } };

/** Dónde se descargan los archivos para Excel. */
export const archivo = que => `api/csv/${que}`;

/** Lo que va mal y hay que decir en rojo, arriba del todo. */
export function alarma(e, parado) {
  if (parado) return 'El simulador está parado. Abre otra vez el archivo ARRANCAR y esta página volverá sola.';
  if (!e || e.conectando) return '';
  return e.motivo ? `No se opera: ${e.motivo.trim()} Se arregla solo en cuanto vuelvan los precios.` : e.error_config || '';
}

/** La primera pantalla: se enseña hasta que empiezas. */
export const entrada = {
  falta: e => !e.empezado,
  texto: 'Para saber si lo hace bien compite con otras tres [[cartera|carteras]], también de 300 €. **No tienes que hacer nada**: basta con dejar este programa abierto.',
  boton: () => 'Empezar con 300 € ficticios',
  entrar: () => pedir('empezar', {}),
};

export const SITIO = {
  cada: 5000,
  perdido: 'No encuentro el simulador. Abre el archivo ARRANCAR.',
  boton: { compra: 'Confirmar la compra', venta: 'Confirmar la venta', espera: 'Dejar la orden puesta' },
  nota: 'Dinero ficticio. No se envía nada a Bitvavo.',
  solo: 'El bot mira los precios, compra y vende cuando toca, siempre que este programa esté abierto.',
  esperan: 'Se harán solas si el precio real llega, siempre que el simulador esté abierto. Mientras tanto, ese dinero queda apartado.',
  golpe: 'o con el simulador apagado',
  corte: 'El simulador estaba cerrado o el ordenador dormido.',
  guia: [
    ['Si apagas el ordenador', [
      'El simulador solo funciona mientras está abierto. Si lo cierras, el bot no opera y tus órdenes esperan.',
      'Al volver no se inventa nada de lo que pasó: actúa con el precio de ese momento y apunta las horas que estuvo parado. Si una de tus órdenes se habría hecho mientras tanto, te lo dice.',
      'Si se corta internet o los precios tienen más de 60 segundos, no se opera y verás un aviso rojo arriba.']],
    ['Cómo pararlo y volver', [
      'Pulsa «Apagar» en el menú, o cierra la ventana negra. No se pierde nada.',
      'Para volver, abre otra vez el archivo ARRANCAR.']],
    ['Tus datos', [
      'Se guardan en la carpeta «datos», junto al programa, con una copia de cada uno de los últimos catorce días. No salen de tu ordenador.',
      'Si mueves la carpeta entera, tus carteras se van con ella.']],
  ],
};

// Solo hacen falta cuando el simulador vive en GitHub.
export const revision = () => '';
export const comoSeEnvia = () => null;
export const pintarEnvios = () => {};

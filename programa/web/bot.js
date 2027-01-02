// Lo que se cuenta de los bots, igual en todas las pantallas.
import { S, dia, precio, tasa } from './util.js';
import { recordar } from './conexion.js';

/** Qué cartera quiere ver quien mira: el bot, el bot rápido o la que se lleva a mano. */
export const cual = () => (['rapido', 'manual'].includes(recordar('ver')) ? recordar('ver') : 'bot');

/** Qué está haciendo ahora mismo y a qué espera. */
export function fraseBot(b) {
  const c = S.estado.carteras.find(x => x.tipo === b.tipo), r = b.regla, tope = n => precio(Number(n).toFixed(0));
  if (b.estado === 'pausada') return `Está parado: su cartera cayó un ${tasa(r.pausa)} desde su máximo, vendió lo que tenía y no hará nada hasta que lo reanudes.`;
  if (b.corta == null) return 'Está esperando a tener suficientes velas para calcular las medias.';
  const arriba = Number(b.corta) > Number(b.larga);
  const medias = `La media rápida (${tope(b.corta)}) está por ${arriba ? 'encima' : 'debajo'} de la lenta (${tope(b.larga)}).`;
  if (c.monedas.length) return `Tiene ${c.monedas[0].cantidad_texto}, comprado a ${tope(b.entrada)}. ${medias} Venderá si se cruzan hacia abajo o si el precio baja a ${tope(b.salida)}.`;
  const freno = b.frenos ? ` Su freno ha saltado ${b.frenos === 1 ? 'una vez' : `${b.frenos} veces`}; la última, el ${dia(b.frenado_en)}.` : '';
  return (arriba ? `No tiene nada comprado. ${medias} No entra a mitad de camino: espera a que baje por debajo y vuelva a cruzar hacia arriba.`
    : `No tiene nada comprado. ${medias} Comprará cuando la rápida cruce por encima.`) + freno;
}

/** Qué pasa cuando su cartera cae demasiado. */
export const fraseFreno = r => `Si su cartera cae un ${tasa(r.pausa)} desde su máximo, salta el freno: vende todo y ${r.vuelve ? 'espera él solo la siguiente señal' : 'se queda parado hasta que lo reanudes'}.`;

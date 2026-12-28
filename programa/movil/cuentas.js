// Las cuentas del simulador, repetidas en el móvil para enseñarte el ticket y el valor de tus carteras en directo.
// Quien opera de verdad con el dinero ficticio es siempre el simulador, en GitHub: esto solo enseña. Son las mismas reglas que en
// simulador/libro.py y simulador/motor.py, y las pruebas comprueban que dan lo mismo hasta el último decimal.
import { D, CERO, UNO, CIEN, mas, menos, por, entre, compara, menor, mayor, cortar, texto } from './decimal.js';

export const MERCADOS = { 'BTC-EUR': ['BTC', 'Bitcoin'], 'ETH-EUR': ['ETH', 'Ethereum'] };

const abajo = x => cortar(x, 2, 'abajo'), arriba = x => cortar(x, 2, 'arriba'), cerca = x => cortar(x, 2, 'cerca');
const suma = xs => xs.reduce(mas, CERO);
const positivo = x => x && x.n > 0n;

// ---------- escribir y leer números en español ----------

function enEspanol(x, dec) {
  const q = cortar(x, dec, 'cerca'), [entero, resto] = texto(q).replace('-', '').split('.');
  return (q.n < 0n ? '−' : '') + entero.replace(/\B(?=(\d{3})+$)/g, '.') + (dec ? `,${resto}` : '');
}
const euros = x => `${enEspanol(x, 2)} €`;
const precio = x => `${enEspanol(x, compara(x, cortar(x, 0, 'abajo')) ? 2 : 0)} €`;
const tasa = x => `${enEspanol(por(x, CIEN), 4).replace(/0+$/, '').replace(/,$/, '')} %`;

/** 1.234,56 / 1234,56 / 1234.56 / 45.000 */
export function leerNumero(escrito) {
  let t = String(escrito).trim().replace(/[€%\s\u00a0]/g, '');
  if (t.includes(',')) t = t.replaceAll('.', '').replace(',', '.');
  else if (t.split('.').length > 2) t = t.replaceAll('.', '');
  else if (t.includes('.')) {
    const [a, b] = t.split('.');
    if (b.length === 3 && !['', '0'].includes(a.replace(/^-/, ''))) t = a + b;
  }
  return D(t.replace(/^[+-]?(?=\.)/, signo => `${signo}0`));
}

function campo(d, clave, que) {
  const v = d[clave];
  if (v == null || !String(v).trim()) return null;
  try {
    return leerNumero(v);
  } catch {
    throw new Error(`«${String(v).slice(0, 30)}» no es un número válido para ${que}.`);
  }
}

export function leerPedido(d) {
  return { ...d, importe: campo(d, 'importe', 'la cantidad'), precio: campo(d, 'precio', 'el precio'),
    salida_abajo: campo(d, 'salida_abajo', '«si va mal»'), salida_arriba: campo(d, 'salida_arriba', '«si va bien»') };
}

// ---------- cruzar una orden con el libro real, nivel a nivel ----------

const vacia = () => ({ cantidad: CERO, bruto: CERO, comision: CERO, total: CERO, niveles: 0, completa: false });
const tomar = (e, p, q) => { e.niveles += 1; e.cantidad = mas(e.cantidad, q); e.bruto = mas(e.bruto, por(p, q)); };

export function comprar(asks, presupuesto, t, decimales, limite = null) {
  const e = vacia();
  if (!positivo(presupuesto)) return e;
  let queda = entre(presupuesto, mas(UNO, t));
  for (const [p, hay] of asks) {
    if (limite && compara(p, limite) > 0) break;
    const cabe = cortar(entre(queda, p), decimales, 'abajo');
    if (!positivo(cabe)) { e.completa = true; break; }
    const toma = menor(cabe, hay);
    tomar(e, p, toma);
    queda = menos(queda, por(p, toma));
    if (!compara(toma, cabe)) { e.completa = true; break; }
  }
  if (positivo(e.cantidad)) {
    e.total = menor(presupuesto, arriba(por(e.bruto, mas(UNO, t))));
    e.comision = menos(e.total, e.bruto);
  }
  return e;
}

export function vender(bids, cantidad, t, limite = null) {
  const e = vacia();
  let queda = cantidad;
  for (const [p, hay] of bids) {
    if (!positivo(queda) || (limite && compara(p, limite) < 0)) break;
    const toma = menor(queda, hay);
    tomar(e, p, toma);
    queda = menos(queda, toma);
  }
  e.completa = positivo(cantidad) && !positivo(queda);
  if (positivo(e.cantidad)) {
    e.total = abajo(por(e.bruto, menos(UNO, t)));
    e.comision = menos(e.bruto, e.total);
  }
  return e;
}

function compraLimitada(cantidad, p, t, reservado) {
  const bruto = por(cantidad, p), total = menor(reservado, arriba(por(bruto, mas(UNO, t))));
  return { cantidad, bruto, total, comision: menos(total, bruto) };
}
function ventaLimitada(cantidad, p, t) {
  const bruto = por(cantidad, p), total = abajo(por(bruto, menos(UNO, t)));
  return { cantidad, bruto, total, comision: menos(bruto, total) };
}

/** Lo que te quedaría si lo vendieras todo ahora mismo, con la comisión descontada. */
export function valorDeVenta(libro, cantidad, t) {
  const e = vender(libro.bids, cantidad, t), resto = menos(cantidad, e.cantidad);
  return positivo(resto) ? mas(e.total, cerca(por(por(resto, libro.bids.at(-1)[0]), menos(UNO, t)))) : e.total;
}

/** Un precio poco fiable no sirve: libro vacío, desordenado o con los precios cruzados. */
export function leerLibro(d) {
  const lado = l => l.map(([p, q]) => [D(p), D(q)]), bids = lado(d.bids), asks = lado(d.asks);
  const bien = bids.length && asks.length && [...bids, ...asks].every(([p, q]) => positivo(p) && positivo(q))
    && bids.every((x, i) => !i || compara(bids[i - 1][0], x[0]) >= 0) && asks.every((x, i) => !i || compara(asks[i - 1][0], x[0]) <= 0)
    && compara(bids[0][0], asks[0][0]) < 0;
  if (!bien) throw new Error('Bitvavo ha enviado unos precios que no cuadran.');
  return { bids, asks, momento: Number(BigInt(d.timestamp) / 1000000n) / 1000 };
}

// ---------- reglas de Bitvavo ----------

const comision = e => D(e.comisiones.mercado);

export function minimo(e, libros, mercado, aPrecio = null) {
  const r = e.mercados[mercado].reglas;
  const bruto = mayor(D(r.min_euros), por(D(r.min_moneda), aPrecio || libros[mercado].asks[0][0]));
  return mas(arriba(por(bruto, mas(UNO, comision(e)))), D('0.01'));
}
const cumple = (r, cantidad, bruto) => compara(cantidad, D(r.min_moneda)) >= 0 && compara(bruto, D(r.min_euros)) >= 0;

function revisarPrecio(p, compra, libro, paso) {
  if (!positivo(p)) throw new Error('Escribe el precio al que quieres comprar o vender.');
  const x = positivo(paso) ? por(cortar(entre(p, paso), 0, 'cerca'), paso) : p;
  const medio = entre(mas(libro.bids[0][0], libro.asks[0][0]), D(2));
  const lejos = compra ? compara(x, entre(medio, D(5))) < 0 || compara(x, por(medio, D('1.8'))) > 0
    : compara(x, por(medio, D(5))) > 0 || compara(x, por(medio, D('0.2'))) < 0;
  if (lejos) throw new Error(`Ese precio queda lejísimos del actual (${precio(libro.asks[0][0])}). ¿Te falta o te sobra algún cero?`);
  return x;
}

// ---------- el ticket ----------

/** Qué pasaría con la orden: los mismos números y los mismos avisos que da el simulador. */
export function previa(pedido, e, libros) {
  const p = leerPedido(pedido), { mercado, tipo } = p, libro = libros[mercado], r = e.mercados[mercado].reglas, yo = e.carteras[0];
  const compra = p.lado === 'compra', tm = comision(e), tl = D(e.comisiones.limitada), nombre = MERCADOS[mercado][1];
  const tuyo = tipo === 'limitada' ? revisarPrecio(p.precio, compra, libro, D(r.paso)) : null;
  const min = minimo(e, libros, mercado, tuyo), ofrecen = libro.bids[0][0], piden = libro.asks[0][0];
  const mia = yo.monedas.find(m => m.mercado === mercado);
  let a = vacia(), en = null;
  if (compra) {
    const libres = D(yo.libres);
    let importe = p.todo ? libres : p.importe;
    if (!positivo(importe)) throw new Error('Escribe cuántos euros quieres gastar.');
    importe = abajo(importe);
    if (compara(importe, libres) > 0) throw new Error(`Solo tienes ${euros(libres)} libres en tu cartera.`);
    if (compara(importe, min) < 0) throw new Error(`El mínimo de Bitvavo para comprar ${nombre} es ahora de ${euros(min)}.`);
    if (!tuyo || compara(tuyo, piden) >= 0) {
      a = comprar(libro.asks, importe, tm, r.decimales, tuyo);
      if (!tuyo && !a.completa) throw new Error('Ahora mismo no hay suficiente gente vendiendo para esa cantidad.');
    }
    if (tuyo && !a.completa) {
      const resto = menos(importe, a.total), q = cortar(entre(entre(resto, mas(UNO, tl)), tuyo), r.decimales, 'abajo');
      if (cumple(r, q, por(q, tuyo))) en = compraLimitada(q, tuyo, tl, resto);
    }
  } else {
    const libre = mia ? D(mia.libre) : CERO, ref = tuyo || ofrecen;
    if (!positivo(libre)) throw new Error(`No tienes ${nombre} libre para vender en tu cartera.`);
    if (!p.todo && !positivo(p.importe)) throw new Error('Escribe por cuántos euros quieres vender.');
    const q = p.todo ? libre : cortar(entre(p.importe, ref), r.decimales, 'abajo');
    if (compara(q, libre) > 0) throw new Error(`Solo tienes ${euros(por(libre, ofrecen))} en ${nombre} para vender.`);
    if (!cumple(r, q, por(q, ref))) throw new Error(`El mínimo de Bitvavo para vender ${nombre} es ahora de ${euros(min)}.`);
    if (!tuyo || compara(tuyo, ofrecen) <= 0) {
      a = vender(libro.bids, q, tm, tuyo);
      if (!tuyo && !a.completa) throw new Error('Ahora mismo no hay suficiente gente comprando para esa cantidad.');
    }
    if (tuyo && !a.completa) en = ventaLimitada(menos(q, a.cantidad), tuyo, tl);
  }
  if (!positivo(a.cantidad) && !en) throw new Error('Con esos datos no se puede hacer la orden.');
  return explicar({ p, e, libro, r, compra, tuyo, a, en, tm, tl, mia, valor: valorDe(yo, libros, tm) || D(yo.valor) });
}

function explicar({ p, e, libro, r, compra, tuyo, a, en, tm, tl, mia, valor }) {
  const total2 = k => (en ? mas(a[k], en[k]) : a[k]), avisos = [];
  const cantidad = total2('cantidad'), total = total2('total'), bruto = total2('bruto'), medio = entre(bruto, cantidad);
  const alVender = x => abajo(por(por(cantidad, x), menos(UNO, tm))), parte = x => (valor.n ? entre(x, valor) : CERO);
  const s = { lado: p.lado, tipo: p.tipo, mercado: p.mercado, cantidad, bruto, comision: total2('comision'), total, precio_medio: medio, precio: tuyo,
    al_momento: positivo(a.cantidad), en_espera: !!en, parte_al_momento: a.total, niveles: a.niveles, comprador: libro.bids[0][0], vendedor: libro.asks[0][0],
    tasa_ahora: tm, tasa_espera: tl, valor_cartera: valor, avisos };
  if (tuyo && s.al_momento) {
    avisos.push(`Con ese precio se ${compra ? 'compra' : 'vende'} al momento, así que cuenta como orden al momento: comisión del ${tasa(tm)}, no del ${tasa(tl)}.`);
  }
  if (compra) {
    s.peso = parte(total);
    s.precio_empate = entre(total, por(cantidad, menos(UNO, tm)));
    s.subida_empate = menos(entre(s.precio_empate, medio), UNO);
    if (p.salida_abajo?.n) {
      if (compara(p.salida_abajo, medio) >= 0) throw new Error('El precio de «si va mal» tiene que ser más bajo que el de compra.');
      s.perdida = menos(total, alVender(p.salida_abajo));
      s.riesgo = parte(s.perdida);
      if (compara(s.riesgo, D('0.0205')) > 0) avisos.push('Una costumbre prudente es no arriesgar más del 2 % de la cartera en cada compra. Puedes comprar menos o poner la salida más cerca.');
    }
    if (p.salida_arriba?.n) {
      if (compara(p.salida_arriba, medio) <= 0) throw new Error('El precio de «si va bien» tiene que ser más alto que el de compra.');
      s.ganancia = menos(alVender(p.salida_arriba), total);
      if (!positivo(s.ganancia)) avisos.push('Aunque llegue a tu precio de «si va bien», las comisiones se comerían la ganancia.');
    }
    if (compara(s.peso, D('0.5')) > 0) avisos.push(`Vas a meter el ${enEspanol(por(s.peso, CIEN), 0)} % de tu cartera en una sola compra.`);
  } else {
    const tenia = D(mia.cantidad), quedan = menos(tenia, cantidad);
    s.resultado = menos(total, entre(por(D(mia.coste), cantidad), tenia));
    if (positivo(quedan) && !cumple(r, quedan, por(quedan, libro.bids[0][0]))) {
      avisos.push('Lo que te quede será tan poco que Bitvavo no te dejará venderlo. Quizá te convenga vender todo.');
    }
  }
  return enTexto(s);
}

/** Los decimales salen como texto, igual que los manda el simulador. */
const enTexto = o => Object.fromEntries(Object.entries(o).map(([k, x]) => [k, typeof x?.n === 'bigint' ? texto(x) : x]));

// ---------- las carteras, con el precio de ahora ----------

/** Valor de una cartera con estos libros, o nada si falta el precio de alguna de sus monedas. */
function valorDe(c, libros, t) {
  if (c.monedas.some(m => !libros[m.mercado])) return null;
  return suma([D(c.euros), ...c.monedas.map(m => valorDeVenta(libros[m.mercado], D(m.cantidad), t))]);
}

export function conPrecios(c, libros, e) {
  const t = comision(e), v = valorDe(c, libros, t);
  if (!v) return { ...c, de_ahora: false };
  const inicial = D(c.inicial), resultado = menos(v, inicial);
  return { ...c, valor: texto(v), de_ahora: true, resultado: texto(resultado), rendimiento: texto(entre(resultado, inicial)),
    monedas: c.monedas.map(m => { const x = valorDeVenta(libros[m.mercado], D(m.cantidad), t); return { ...m, valor: texto(x), resultado: texto(menos(x, D(m.coste))) }; }) };
}

// ---------- la regla del bot ----------

/** Las mismas comprobaciones que hace el simulador, para no tener que esperar a que conteste. */
export function revisarRegla(d) {
  const lee = (k, que) => {
    const x = campo(d, k, que);
    if (!x) throw new Error(`Falta ${que}.`);
    return x;
  };
  const entero = (k, que) => {
    const x = campo(d, k, que);
    if (!x || compara(x, cortar(x, 0, 'abajo'))) throw new Error(`Escribe un número entero en ${que}.`);
    return x;
  };
  const dentro = (x, a, b) => compara(x, D(a)) >= 0 && compara(x, D(b)) <= 0;
  const corta = entero('corta', 'la media rápida'), larga = entero('larga', 'la media lenta');
  const caida = lee('caida', 'la caída que hace vender'), riesgo = lee('riesgo', 'el riesgo por operación'), pausa = lee('pausa', 'la caída que hace saltar el freno');
  if (!(dentro(corta, 2, 200) && dentro(larga, 2, 200) && compara(corta, larga) < 0)) throw new Error('La media rápida debe tener menos velas que la lenta, y las dos entre 2 y 200.');
  if (!dentro(caida, '0.5', 50)) throw new Error('La caída que hace vender debe estar entre el 0,5 % y el 50 %.');
  if (!dentro(riesgo, '0.1', 2)) throw new Error('El riesgo por operación no puede pasar del 2 %.');
  if (!dentro(pausa, 1, 50)) throw new Error('La caída que hace saltar el freno debe estar entre el 1 % y el 50 %.');
}

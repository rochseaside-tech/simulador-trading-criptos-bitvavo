// Decimales exactos para el móvil, con las mismas reglas que usa el simulador: 28 cifras y, al dividir, redondeo al par.
// Un número es n × 10^e, con n entero. Así 0,1 + 0,2 da 0,3 y no 0,30000000000000004.
const CIFRAS = 28;

const abs = n => (n < 0n ? -n : n);
const largo = n => abs(n).toString().length;
const diez = k => 10n ** BigInt(k);

/** Se queda con 28 cifras. En un empate justo, hacia la cifra par. */
function ajustar(n, e) {
  const sobran = largo(n) - CIFRAS;
  if (sobran <= 0) return { n, e };
  const p = diez(sobran), a = abs(n), resto = a % p, medio = p / 2n;
  let q = a / p;
  if (resto > medio || (resto === medio && q % 2n)) q += 1n;
  return { n: n < 0n ? -q : q, e: e + sobran };
}

/** De texto («45107.50») o entero a decimal exacto. */
export function D(x) {
  if (typeof x === 'object' && x) return x;
  const m = /^([+-]?)(\d+)(?:\.(\d*))?(?:e([+-]?\d{1,3}))?$/i.exec(String(x).trim());
  if (!m || (typeof x === 'number' && !Number.isInteger(x))) throw new Error(`No es un número exacto: ${x}`);
  const n = BigInt(m[2] + (m[3] || ''));
  return { n: m[1] === '-' ? -n : n, e: Number(m[4] || 0) - (m[3] || '').length };
}

export const CERO = D(0), UNO = D(1), CIEN = D(100);

const igualar = (a, b) => {
  const e = Math.min(a.e, b.e);
  return [a.n * diez(a.e - e), b.n * diez(b.e - e), e];
};
export const mas = (a, b) => { const [x, y, e] = igualar(a, b); return ajustar(x + y, e); };
export const menos = (a, b) => { const [x, y, e] = igualar(a, b); return ajustar(x - y, e); };
export const por = (a, b) => ajustar(a.n * b.n, a.e + b.e);
export function entre(a, b) {
  if (!b.n) throw new Error('División por cero');
  if (!a.n) return CERO;
  const k = largo(b.n) - largo(a.n) + CIFRAS + 1;
  const x = k >= 0 ? abs(a.n) * diez(k) : abs(a.n), y = k >= 0 ? abs(b.n) : abs(b.n) * diez(-k);
  let q = x / y;
  if (x % y && q % 5n === 0n) q += 1n;                 // marca que quedaba algo, para que no parezca un empate justo
  return ajustar((a.n < 0n) !== (b.n < 0n) ? -q : q, a.e - b.e - k);
}
export const compara = (a, b) => { const [x, y] = igualar(a, b); return x < y ? -1 : x > y ? 1 : 0; };
export const menor = (a, b) => (compara(a, b) <= 0 ? a : b);
export const mayor = (a, b) => (compara(a, b) >= 0 ? a : b);

/** Deja `dec` decimales. modo: 'abajo' (hacia cero), 'arriba' (lejos de cero) o 'cerca' (el más próximo; el medio, hacia arriba). */
export function cortar(a, dec, modo) {
  if (a.e >= -dec) return { n: a.n * diez(a.e + dec), e: -dec };
  const p = diez(-dec - a.e), x = abs(a.n), resto = x % p;
  let q = x / p;
  if (modo === 'arriba' ? resto : modo === 'cerca' && resto * 2n >= p) q += 1n;
  return { n: a.n < 0n ? -q : q, e: -dec };
}

export function texto(a) {
  const t = abs(a.n).toString(), signo = a.n < 0n ? '-' : '';
  if (a.e >= 0) return signo + t + (a.n ? '0'.repeat(a.e) : '');
  const lleno = t.padStart(1 - a.e, '0');
  return `${signo}${lleno.slice(0, a.e)}.${lleno.slice(a.e)}`;
}

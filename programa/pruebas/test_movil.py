"""El móvil hace las cuentas él solo para enseñar el ticket y el valor en directo. Tienen que dar lo mismo que las del simulador."""
import json
import random
import shutil
import subprocess
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from comun import BTC, ETH, H, ConMotor
from simulador import panel, vista
from simulador.acciones import leer_pedido, leer_regla
from simulador.bitvavo import Libro
from simulador.carteras import ErrorUsuario
from simulador.dinero import D, leer_numero
from simulador.motor import Motor

MOVIL = Path(__file__).resolve().parent.parent / "movil"
GUION = """
import * as decimal from './decimal.js';
import * as cuentas from './cuentas.js';
const intenta = f => { try { return { bien: f() }; } catch (e) { return { mal: e.message }; } };
const { D, texto } = decimal;
const hacer = {
  suelta: ([op, a, b, ...c]) => texto(decimal[op](D(a), typeof b === 'string' ? D(b) : b, ...c)),
  leer: ([t]) => texto(cuentas.leerNumero(t)),
  regla: ([d]) => cuentas.revisarRegla(d) ?? 'vale',
  previa: ([pedido, estado, libros]) => cuentas.previa(pedido, estado, abrir(libros)),
  cartera: ([c, estado, libros]) => cuentas.conPrecios(c, abrir(libros), estado),
  minimo: ([mercado, estado, libros]) => texto(cuentas.minimo(estado, abrir(libros), mercado)),
};
const abrir = l => Object.fromEntries(Object.entries(l).map(([m, x]) => [m, cuentas.leerLibro(x)]));
let t = '';
for await (const x of process.stdin) t += x;
console.log(JSON.stringify(JSON.parse(t).map(([que, ...a]) => intenta(() => hacer[que](a)))));
"""


@unittest.skipUnless(shutil.which("node"), "hace falta Node para probar las cuentas del móvil")
class ConNode(unittest.TestCase):
    def node(self, casos):
        with tempfile.TemporaryDirectory() as t:
            for f in ("decimal.js", "cuentas.js"):
                shutil.copy(MOVIL / f, t)
            Path(t, "package.json").write_text('{"type":"module"}')
            Path(t, "guion.js").write_text(GUION, encoding="utf-8")
            r = subprocess.run(["node", "guion.js"], cwd=t, input=json.dumps(casos, default=str).encode(), capture_output=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr.decode()[-2000:])
        return json.loads(r.stdout)

    def comparar(self, casos, esperado):
        fallos = []
        obtenido = self.node(casos)
        self.assertTrue(len(casos) == len(obtenido) == len(esperado))
        for caso, mio, suyo in zip(casos, obtenido, esperado):
            if not igual(mio, suyo):
                fallos.append(f"{str(caso)[:300]}\n   móvil:     {mio}\n   simulador: {suyo}")
        self.assertFalse(fallos, f"{len(fallos)} distintos de {len(casos)}\n" + "\n".join(fallos[:4]))


def igual(a, b) -> bool:
    """Iguales de verdad: 1.50 y 1.5 son el mismo número; 1.5 y 1.50000001 no."""
    if isinstance(b, dict):
        return isinstance(a, dict) and a.keys() == b.keys() and all(igual(a[k], b[k]) for k in b)
    if isinstance(b, list):
        return isinstance(a, list) and len(a) == len(b) and all(map(igual, a, b))
    if isinstance(a, str) and isinstance(b, str) and a != b:
        try:
            return Decimal(a) == Decimal(b)
        except ArithmeticError:
            return False
    return a == b


def intenta(f):
    try:
        return {"bien": json.loads(vista.en_json(f()))}
    except (ErrorUsuario, ValueError) as e:
        return {"mal": str(e)}


class Decimales(ConNode):
    def test_las_cuatro_operaciones(self):
        azar, casos, esperado = random.Random(1), [], []
        for _ in range(1500):
            a, b = (Decimal(azar.randrange(-10 ** azar.randint(1, 30), 10 ** azar.randint(1, 30))).scaleb(-azar.randint(0, 20)) for _ in "ab")
            a, b = D(format(a, "f")) + 0, D(format(b, "f")) + 0
            for op, r in (("mas", a + b), ("menos", a - b), ("por", a * b), ("entre", a / b if b else None)):
                if r is not None:
                    casos.append(["suelta", op, format(a, "f"), format(b, "f")])
                    esperado.append({"bien": format(r, "f")})
        self.comparar(casos, esperado)

    def test_redondeos(self):
        azar, casos, esperado = random.Random(2), [], []
        for _ in range(1500):
            x = Decimal(azar.randrange(-10 ** 14, 10 ** 14)).scaleb(-azar.randint(0, 11))
            if azar.random() < 0.3:
                x = x.quantize(D("0.1")) + D(azar.choice(["0.005", "-0.005", "0.015", "0"]))        # empates justos
            dec = azar.choice([0, 2, 2, 8])
            for modo, regla in (("abajo", "ROUND_DOWN"), ("arriba", "ROUND_UP"), ("cerca", "ROUND_HALF_UP")):
                casos.append(["suelta", "cortar", format(x, "f"), dec, modo])
                esperado.append({"bien": format(x.quantize(Decimal(1).scaleb(-dec), rounding=regla), "f")})
        self.comparar(casos, esperado)

    def test_numeros_escritos_a_mano(self):
        for t in ("1.234,56", "1234,56", "1234.56", "45.000", "0.125", "1.234.567", "50 €", " 2,5 % ", ".5", ",5", "5,", "-3", "12.34", "0,001", "1e3", "3E-7"):
            self.comparar([["leer", t]], [{"bien": format(leer_numero(t), "f")}])
        for t in ("", "abc", "1,2,3", "--1", "1-2", "€"):
            with self.assertRaises(ValueError):
                leer_numero(t)
            self.assertIn("mal", self.node([["leer", t]])[0], t)


class Ticket(ConNode, ConMotor):
    def libro_al_azar(self, azar):
        """Con poca cantidad en cada precio, para que las órdenes tengan que repartirse. En el mismo instante, el mismo libro."""
        hechos = {}

        def libro(m, niveles=100):
            if (m, self.reloj.t) in hechos:
                return hechos[m, self.reloj.t]
            centro, paso = (D(45000), D(1)) if m == BTC else (D(1500), D("0.01"))
            p = centro + azar.randint(-300, 300) * paso
            lados = []
            for signo in (-1, 1):
                x, l = p + signo * paso * azar.randint(1, 3), []
                for _ in range(azar.randint(1, 25)):
                    l.append((x, D(azar.randint(1, 4000)).scaleb(-7 if m == BTC else -5)))
                    x += signo * paso * azar.randint(1, 4)
                lados.append(tuple(l))
            hechos[m, self.reloj.t] = Libro(m, *lados, self.reloj.t)
            return hechos[m, self.reloj.t]
        return libro

    @staticmethod
    def crudo(l):
        return {"bids": [[str(p), str(q)] for p, q in l.bids], "asks": [[str(p), str(q)] for p, q in l.asks], "timestamp": int(l.momento) * 10 ** 9}

    def pedido_al_azar(self, azar):
        m, lado, tipo = azar.choice([BTC, ETH]), azar.choice(["compra", "venta"]), azar.choice(["mercado", "limitada"])
        medio = 45000 if m == BTC else 1500
        cerca = lambda hueco: f"{medio * (1 + azar.uniform(-hueco, hueco)):.{azar.choice([0, 2, 3])}f}".replace(".", ",")
        d = {"mercado": m, "lado": lado, "tipo": tipo, "importe": azar.choice([f"{azar.uniform(0, 330):.2f}", str(azar.randint(1, 310)), "", "0", "abc"]
                                                                              if azar.random() < 0.3 else [f"{azar.uniform(5, 200):.2f}".replace(".", ",")]),
             "todo": azar.random() < 0.2, "precio": cerca(0.006) if tipo == "limitada" else "", "motivo": "x"}
        if azar.random() < 0.03 and tipo == "limitada":
            d["precio"] = azar.choice(["", "0", "4.500", "450000", "uno"])
        if lado == "compra" and azar.random() < 0.8:
            d["salida_abajo"] = cerca(0.1) if azar.random() < 0.3 else f"{medio * azar.uniform(0.8, 0.985):.0f}"
        if lado == "compra" and azar.random() < 0.6:
            d["salida_arriba"] = cerca(0.1) if azar.random() < 0.3 else f"{medio * azar.uniform(1.001, 1.2):.0f}"
        return d

    def test_mil_tickets_iguales_que_los_del_simulador(self):
        azar, casos, esperado = random.Random(3), [], []
        self.bolsa.libro = self.libro_al_azar(azar)
        self.empezar()
        # varias carteras distintas: recién empezada, con monedas compradas y con dinero apartado en órdenes
        preparar = [[], [self.pedido(importe="120", salida_abajo=D(40000))], [self.pedido(importe="60", mercado=ETH, salida_abajo=D(1000))],
                    [self.pedido(importe="40", tipo="limitada", precio="43000", salida_abajo=D(40000))],
                    [self.pedido("venta", "limitada", importe="30", precio="47000", sigue_plan=True)]]
        for pasos in preparar:
            for p in pasos:
                self.motor.ordenar(p)
            for _ in range(200):
                self.reloj.t += 10
                self.motor._leer_precios()
                e, d = json.loads(vista.en_json(panel.estado(self.motor))), self.pedido_al_azar(azar)
                libros = {m: self.crudo(l) for m, l in self.motor.libros.items()}
                casos.append(["previa", d, e, libros])
                esperado.append(intenta(lambda: self.motor.previa(leer_pedido(d))))
                if _ % 10 == 0:
                    for c in e["carteras"]:
                        casos.append(["cartera", {**c, "valor": "0", "resultado": "0", "rendimiento": "0"}, e, libros])
                        esperado.append({"bien": c})
                    casos.append(["minimo", d["mercado"], e, libros])
                    esperado.append({"bien": e["mercados"][d["mercado"]]["minimo"]})
        bien = sum("bien" in x for x in esperado)
        self.assertGreater(bien, 500)
        self.assertGreater(len({x["mal"][:40] for x in esperado if "mal" in x}), 10)       # y también los mensajes de «no se puede»
        self.comparar(casos, esperado)

    def test_la_regla_del_bot(self):
        azar, casos, esperado = random.Random(4), [], []
        buena = {"corta": "10", "larga": "30", "caida": "4", "riesgo": "1", "pausa": "10"}
        for _ in range(300):
            d = {**buena, **{azar.choice(list(buena)): azar.choice(["", "0", "1", "2", "2,5", "50", "51", "200", "201", "0,5", "0,1", "-1", "x"]) for _ in "ab"}}
            casos.append(["regla", d])
            esperado.append({"bien": "vale"} if "bien" in intenta(lambda: leer_regla(d)) else intenta(lambda: leer_regla(d)))
        self.comparar(casos, esperado)


if __name__ == "__main__":
    unittest.main()

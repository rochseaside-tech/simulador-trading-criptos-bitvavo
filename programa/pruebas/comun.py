"""Una bolsa ficticia para las pruebas: se comporta como Bitvavo con los precios que le digamos."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from simulador import base_datos                                              # noqa: E402
from simulador.bitvavo import Libro, Mercado, SinDatos, Vela                  # noqa: E402
from simulador.dinero import D                                                # noqa: E402
from simulador.motor import INTERVALO, Motor                                  # noqa: E402
from simulador.reloj import Reloj                                             # noqa: E402

BTC, ETH = "BTC-EUR", "ETH-EUR"
H = 3600
DIA = 24 * H
T0 = 1_798_459_200                  # 28/12/2026 12:00 UTC, justo al empezar una vela de 4 h
SEGUNDOS = {"1m": 60, "15m": 900, "1h": H, "4h": 4 * H, "1d": DIA}


class RelojFalso(Reloj):
    def __init__(self, t: float = T0):
        super().__init__()
        self.t = float(t)

    def local(self) -> float:
        return self.t


class BolsaFalsa:
    def __init__(self, reloj, btc="45000", eth="2500"):
        self.reloj = reloj
        self.camino = {BTC: [(0, D(btc))], ETH: [(0, D(eth))]}   # [(desde cuándo, precio), ...]
        self.margen = D("0")            # diferencia entre comprador y vendedor
        self.fallo = None               # texto: simula que Bitvavo no responde
        self.retraso = 0                # segundos de antigüedad de los datos
        self.estado = "trading"
        self.primera_vela = T0 - 400 * 4 * H
        self.consultas = []

    def poner(self, precio, mercado=BTC, desde=None):
        self.camino[mercado].append((self.reloj.t if desde is None else desde, D(precio)))
        self.camino[mercado].sort(key=lambda x: x[0])

    def precio_en(self, mercado, t):
        return [p for desde, p in self.camino[mercado] if desde <= t][-1]

    def _comprobar(self, que):
        self.consultas.append(que)
        if self.fallo:
            raise SinDatos(self.fallo)

    def mercado(self, m):
        self._comprobar("reglas")
        return Mercado(m, self.estado, D("0.00011192") if m == BTC else D("0.00347989"), D("5.00"), 8,
                       D("1.00") if m == BTC else D("0.010"), "A")

    def libro(self, m, niveles=100):
        self._comprobar("libro")
        p = self.precio_en(m, self.reloj.t)
        medio = self.margen / 2
        bids = tuple((p - medio - i, D("10")) for i in range(5))
        asks = tuple((p + medio + i, D("10")) for i in range(5))
        return Libro(m, bids, asks, self.reloj.t - self.retraso)

    def velas(self, m, intervalo, limite=200, desde=None, hasta=None):
        self._comprobar("velas " + intervalo)
        s = SEGUNDOS[intervalo]
        fin = int(self.reloj.t) if hasta is None else min(hasta // 1000, int(self.reloj.t))
        ini = desde // 1000 if desde is not None else fin - limite * s
        ini = max(ini, self.primera_vela)
        salida = []
        t = -(-ini // s) * s
        while t < fin and len(salida) < limite:
            dentro = [p for d, p in self.camino[m] if t < d < t + s]
            a = self.precio_en(m, t)
            c = self.precio_en(m, min(t + s - 1, int(self.reloj.t)))
            todos = [a, c, *dentro]
            salida.append(Vela(t * 1000, a, max(todos), min(todos), c, D("1")))
            t += s
        return salida


class ConMotor(unittest.TestCase):
    """Prepara un simulador completo con la bolsa ficticia."""
    btc = "45000"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.reloj = RelojFalso()
        self.bolsa = BolsaFalsa(self.reloj, self.btc)
        self.abrir()

    def abrir(self):
        self.bd = base_datos.abrir(self.dir / "prueba.db")
        self.bd.execute("PRAGMA synchronous = OFF")         # en las pruebas no hace falta esperar al disco
        self.motor = Motor(self.bd, self.bolsa, self.dir / "configuracion.txt", self.dir)

    def tearDown(self):
        self.bd.close()
        self.tmp.cleanup()

    # --- ayudas ---

    def empezar(self):
        self.motor.paso()
        self.motor.empezar()

    def pasar(self, segundos=INTERVALO, precio=None, mercado=BTC):
        """Avanza el reloj con el simulador en marcha y da una vuelta."""
        self.reloj.t += segundos
        if precio is not None:
            self.bolsa.poner(precio, mercado)
        self.motor.paso()

    def correr(self, segundos, cada=100):
        """Avanza mucho tiempo con el simulador siempre encendido."""
        fin = self.reloj.t + segundos
        while self.reloj.t < fin:
            self.pasar(min(cada, fin - self.reloj.t))

    def apagar(self, segundos):
        """El ordenador se apaga: pasa el tiempo sin que el simulador dé ninguna vuelta."""
        self.reloj.t += segundos

    def reiniciar(self):
        """Cierra y vuelve a abrir el programa con los mismos datos."""
        self.bd.close()
        self.abrir()

    def pedido(self, lado="compra", tipo="mercado", importe=None, precio=None, mercado=BTC, **extra):
        d = {"mercado": mercado, "lado": lado, "tipo": tipo, "importe": None if importe is None else D(importe),
             "precio": None if precio is None else D(precio), "motivo": "Motivo de prueba"}
        if lado == "compra":
            ref = D(precio) if precio is not None else self.bolsa.precio_en(mercado, self.reloj.t)
            d["salida_abajo"] = (ref * D("0.9")).quantize(D("1"))
        d.update(extra)
        return d

    def cartera(self, tipo):
        return self.bd.execute("SELECT * FROM carteras WHERE tipo = ? ORDER BY id DESC LIMIT 1", (tipo,)).fetchone()

    def ops(self, tipo):
        return self.bd.execute("SELECT o.* FROM operaciones o JOIN carteras c ON c.id = o.cartera WHERE c.tipo = ? ORDER BY o.id",
                               (tipo,)).fetchall()

    def avisos(self, trozo=""):
        return [a["texto"] for a in self.bd.execute("SELECT texto FROM avisos ORDER BY id") if trozo.lower() in a["texto"].lower()]

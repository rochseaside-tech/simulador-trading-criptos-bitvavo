import random
import unittest

import comun                                                                  # noqa: F401
from simulador import historico
from simulador.bitvavo import Vela
from simulador.dinero import CERO, D
from simulador.estrategia import H4, Regla, cruces, importe_de_compra, medias, perdida_si_salta

F = D("0.0025")


def velas_al_azar(n, semilla=1, inicio=20000.0):
    azar, p, salida = random.Random(semilla), inicio, []
    for i in range(n):
        a = p
        p = max(500.0, p * (1 + azar.gauss(0.0002, 0.012)))
        alto, bajo = max(a, p) * (1 + abs(azar.gauss(0, 0.004))), min(a, p) * (1 - abs(azar.gauss(0, 0.004)))
        salida.append(Vela(i * H4, *(D(str(round(x))) for x in (a, alto, bajo, p)), D("1")))
    return salida


class Medias(unittest.TestCase):
    def test_medias(self):
        self.assertEqual(medias([D(x) for x in (1, 2, 3, 4)], 2), [None, D("1.5"), D("2.5"), D("3.5")])

    def test_cruces(self):
        precios = [D(x) for x in [10, 9, 8, 7, 6, 9, 12, 15, 14, 10, 6, 3]]
        self.assertEqual(cruces(precios, Regla(corta=2, larga=3)), {5: "arriba", 9: "abajo"})

    def test_tocarse_no_es_cruzar(self):
        # la corta sube hasta igualar a la larga y vuelve a bajar: no hay cruce
        self.assertEqual(cruces([D(x) for x in (6, 5, 4, 4, 4, 3, 2)], Regla(corta=2, larga=3)), {})

    def test_tamano_de_la_compra(self):
        r = Regla()
        importe = importe_de_compra(D("300"), D("300"), r, F)
        self.assertEqual(importe, D("109.61"))
        self.assertLessEqual(importe * perdida_si_salta(r, F), D("6.00"))
        self.assertEqual(importe_de_compra(D("300"), D("50"), r, F), D("50"))


class Prueba(unittest.TestCase):
    def test_no_mira_el_futuro(self):
        """Cambiar lo que pasa después no puede cambiar lo que ya se había decidido."""
        v = velas_al_azar(900)
        a = historico.probar(v, 60, 600, Regla(), F, D("300"))
        futuro = v[:600] + [Vela(x.inicio, x.apertura * 9, x.maximo * 9, x.minimo * 9, x.cierre * 9, x.volumen) for x in v[600:]]
        b = historico.probar(futuro, 60, 600, Regla(), F, D("300"))
        self.assertEqual((a.final, a.operaciones, a.comisiones, a.curva), (b.final, b.operaciones, b.comisiones, b.curva))
        self.assertGreater(a.operaciones, 4)

    def test_compra_en_la_vela_siguiente_y_salta_la_emergencia(self):
        r = Regla(corta=2, larga=3)
        p = [10000, 9000, 8000, 7000, 6000, 9000, 12000, 12000]
        v = [Vela(i * H4, D(x), D(x), D(x), D(x), D(1)) for i, x in enumerate(p)]          # cruza al cerrar la vela 5
        v[7] = Vela(7 * H4, D(12000), D(12000), D(11000), D(11500), D(1))                  # compró a 12000 en la 6 y cae a 11000
        t = historico.probar(v, 3, 8, r, CERO, D("300"))
        entrada = D(12000) * D("1.0005")
        self.assertEqual((t.operaciones, t.emergencias, t.perdidas), (2, 1, 1))
        invertido = importe_de_compra(D(300), D(300), r, CERO)
        self.assertAlmostEqual(float(t.final), float(300 - invertido + invertido * D("0.95") * D("0.9995")), places=1)
        self.assertGreater(entrada, D(12000))

    def test_si_abre_por_debajo_vende_al_precio_peor(self):
        r = Regla(corta=2, larga=3)
        p = [10000, 9000, 8000, 7000, 6000, 9000, 12000, 12000, 9000]
        v = [Vela(i * H4, D(x), D(x), D(x), D(x), D(1)) for i, x in enumerate(p)]
        t = historico.probar(v, 3, 9, r, CERO, D("300"))
        self.assertEqual(t.emergencias, 1)
        self.assertAlmostEqual(float(t.final), 300 - 120 * (1 - 0.75 * 0.9995 / 1.0005), places=1)

    def test_las_comisiones_empeoran_el_resultado(self):
        v = velas_al_azar(3000, 5)
        con, sin = (historico.probar(v, 60, 3000, Regla(), f, D("300"), reanudar=True) for f in (F, CERO))
        self.assertLess(con.final, sin.final)
        self.assertGreater(con.comisiones, 1)
        self.assertLess(sin.comisiones, 1)            # sin comisión solo quedan los redondeos al céntimo

    def test_el_30_por_ciento_reciente_va_aparte(self):
        v = velas_al_azar(2000, 2)
        r = historico.prueba_completa(v, Regla(), F)
        a, b = r["antiguo"], r["reciente"]
        self.assertEqual(a.hasta, b.desde)
        total = b.hasta - a.desde
        self.assertAlmostEqual((b.hasta - b.desde) / total, 0.30, places=2)
        self.assertEqual(b.hasta, v[-1].inicio + H4)

    def test_coincide_con_otra_version_escrita_aparte(self):
        """Segunda versión, más simple y con float, para detectar errores en la primera."""
        for semilla in range(12):
            v = velas_al_azar(2500, semilla)
            r, f, d = Regla(pausa=D("0.5")), 0.0025, 0.0005
            c = [float(x.cierre) for x in v]
            euros, btc, salida, orden, ops = 300.0, 0.0, 0.0, None, 0
            m = lambda i, n: sum(c[i - n + 1:i + 1]) / n                                   # noqa: E731
            for i in range(60, 2500):
                x = v[i]
                if orden == 1 and not btc:
                    gasto = min(euros, 0.02 * euros / (1 - 0.95 * (1 - f) / (1 + f)))
                    pe = float(x.apertura) * (1 + d)
                    btc, euros, salida, ops = gasto / (1 + f) / pe, euros - gasto, pe * 0.95, ops + 1
                elif orden == -1 and btc:
                    euros, btc, ops = euros + btc * float(x.apertura) * (1 - d) * (1 - f), 0.0, ops + 1
                if btc and float(x.minimo) <= salida:
                    euros, btc, ops = euros + btc * min(float(x.apertura), salida) * (1 - d) * (1 - f), 0.0, ops + 1
                valor = euros + btc * c[i] * (1 - f)
                antes, ahora = m(i - 1, 20) - m(i - 1, 50), m(i, 20) - m(i, 50)
                orden = 1 if antes <= 0 < ahora else -1 if antes >= 0 > ahora else None
            t = historico.probar(v, 60, 2500, r, F, D("300"))
            self.assertEqual(t.operaciones, ops, semilla)
            self.assertAlmostEqual(float(t.final), valor, delta=0.02 * ops + 0.05)

    def test_la_pausa_para_el_bot(self):
        v = velas_al_azar(2500, 0)
        t = historico.probar(v, 60, 2500, Regla(), F, D("300"))
        self.assertIsNotNone(t.pausado)
        self.assertEqual(t.pausas, 1)
        despues = {valor for momento, valor in t.curva if momento > t.pausado}
        self.assertEqual(despues, {t.final})          # desde la pausa no se mueve ni un céntimo
        sigue = historico.probar(v, 60, 2500, Regla(), F, D("300"), reanudar=True)
        self.assertGreater(sigue.operaciones, t.operaciones)

    def test_se_prueba_el_freno_que_usa_el_bot_y_al_lado_el_otro(self):
        v = velas_al_azar(3000, 0)
        solo, parado = (historico.prueba_completa(v, Regla(pausa=D("0.05"), vuelve=x), F) for x in (True, False))
        for k in ("antiguo", "reciente"):
            self.assertEqual(solo[k].final, parado[k + "_otro_freno"].final)
            self.assertEqual(solo[k + "_otro_freno"].final, parado[k].final)
        self.assertGreater(solo["antiguo"].pausas, 1)
        self.assertEqual(parado["antiguo"].pausas, 1)


if __name__ == "__main__":
    unittest.main()

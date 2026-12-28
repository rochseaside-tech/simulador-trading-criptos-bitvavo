import random
import unittest

import comun                                                                  # noqa: F401
from simulador import libro
from simulador.dinero import D, al_paso, cantidad_es, euros, leer_numero, porcentaje, precio_es, recortar, texto

F = D("0.0025")


class Dinero(unittest.TestCase):
    def test_no_admite_float(self):
        with self.assertRaises(TypeError):
            D(0.1)

    def test_suma_exacta(self):
        self.assertEqual(D("0.1") + D("0.2"), D("0.3"))

    def test_numeros_escritos_a_la_espanola(self):
        for t, v in {"1.234,56": "1234.56", "1234,56": "1234.56", "45.000": "45000", "25": "25", "25 €": "25", "0,25 %": "0.25",
                     "0.500": "0.500", "1.000.000": "1000000", "12.5": "12.5", " 7,5 ": "7.5"}.items():
            self.assertEqual(leer_numero(t), D(v), t)

    def test_numeros_imposibles(self):
        for t in ("", "hola", "nan", "inf", "1,2,3", "--5"):
            with self.assertRaises(ValueError, msg=t):
                leer_numero(t)

    def test_formato(self):
        self.assertEqual(euros(D("1234.5")), "1.234,50 €")
        self.assertEqual(euros(D("-0.5"), True), "−0,50 €")
        self.assertEqual(euros(D("0.004"), True), "0,00 €")
        self.assertEqual(precio_es(D("45107")), "45.107 €")
        self.assertEqual(porcentaje(D("0.0025"), decimales=2), "0,25 %")
        self.assertEqual(cantidad_es(D("0.00221668"), "BTC"), "0,00221668 BTC")
        self.assertEqual(texto(D("1E+3")), "1000")

    def test_escalon_de_precio(self):
        self.assertEqual(al_paso(D("45106.4"), D("1.00")), D("45106"))
        self.assertEqual(al_paso(D("2345.678"), D("0.010")), D("2345.68"))


class Libro(unittest.TestCase):
    def test_OBLIGATORIA_comprar_100_y_vender_al_mismo_precio_pierde_50_centimos(self):
        for precio in ("45000", "45107", "2345.67", "13.37"):
            nivel = [(D(precio), D("1000"))]
            c = libro.comprar(nivel, D("100"), F, 8)
            v = libro.vender(nivel, c.cantidad, F)
            self.assertEqual(c.total, D("100.00"), precio)
            self.assertTrue(D("0.49") <= c.total - v.total <= D("0.52"), f"{precio}: pierde {c.total - v.total}")

    def test_compra_nivel_a_nivel(self):
        asks = [(D("100"), D("0.1")), (D("110"), D("0.2")), (D("120"), D("5"))]
        e = libro.comprar(asks, D("50"), D("0"), 8)
        # 10 € a 100, 22 € a 110 y los 18 € que quedan a 120
        self.assertEqual(e.niveles, [(D("100"), D("0.1")), (D("110"), D("0.2")), (D("120"), D("0.15"))])
        self.assertEqual((e.cantidad, e.bruto, e.total, e.completa), (D("0.45"), D("50.00"), D("50.00"), True))

    def test_venta_nivel_a_nivel(self):
        e = libro.vender([(D("100"), D("0.1")), (D("90"), D("0.3"))], D("0.25"), D("0.01"))
        self.assertEqual(e.bruto, D("23.5"))
        self.assertEqual(e.total, D("23.26"))            # 23,265 menos el medio céntimo que no existe
        self.assertEqual(e.comision, D("0.24"))

    def test_no_hay_bastante_en_el_libro(self):
        self.assertFalse(libro.comprar([(D("100"), D("0.1"))], D("50"), F, 8).completa)
        self.assertFalse(libro.vender([(D("100"), D("0.1"))], D("1"), F).completa)

    def test_respeta_el_precio_limite(self):
        e = libro.comprar([(D("100"), D("0.1")), (D("101"), D("9"))], D("50"), F, 8, limite=D("100"))
        self.assertEqual(e.cantidad, D("0.1"))
        self.assertFalse(e.completa)

    def test_mil_libros_al_azar_siempre_cuadran(self):
        azar = random.Random(7)
        for _ in range(1000):
            p, niveles, dec = azar.randint(1, 90000), [], azar.choice([2, 4, 8])
            for _ in range(azar.randint(1, 40)):
                p += azar.randint(1, 30)
                niveles.append((D(p) / 10, D(azar.randint(1, 10 ** dec)) / 10 ** dec))
            niveles.append((D(p + 1) / 10, D("1000000")))
            presupuesto = D(azar.randint(500, 30000)) / 100
            c = libro.comprar(niveles, presupuesto, F, dec)
            if not c.cantidad:
                continue
            self.assertLessEqual(c.total, presupuesto)
            self.assertEqual(c.bruto + c.comision, c.total)
            self.assertEqual(c.total, c.total.quantize(D("0.01")))
            self.assertEqual(c.cantidad, recortar(c.cantidad, dec))
            self.assertEqual(sum(a * b for a, b in c.niveles), c.bruto)
            self.assertTrue(c.bruto * F - D("0.01") <= c.comision <= c.bruto * F + D("0.01"))
            v = libro.vender([(x, y) for x, y in reversed(niveles)], c.cantidad, F)
            self.assertEqual(v.bruto - v.comision, v.total)
            self.assertGreaterEqual(v.comision, v.bruto * F)


if __name__ == "__main__":
    unittest.main()

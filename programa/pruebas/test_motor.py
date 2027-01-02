import json
import unittest

from comun import BTC, DIA, ETH, H, T0, ConMotor
from simulador import carteras as ct
from simulador.carteras import ErrorUsuario
from simulador.dinero import CERO, D
from simulador.estrategia import Regla


class Comienzo(ConMotor):
    def test_antes_de_empezar_no_hay_nada(self):
        self.motor.paso()
        self.assertFalse(self.motor.empezado)
        self.assertEqual(self.bd.execute("SELECT COUNT(*) FROM operaciones").fetchone()[0], 0)

    def test_cinco_carteras_separadas(self):
        self.empezar()
        self.assertEqual([c["tipo"] for c in ct.vivas(self.bd)], ["manual", "mantener", "periodica", "bot", "rapido"])
        self.assertTrue(all(c["inicial"] == "300" for c in ct.vivas(self.bd)))
        self.assertEqual(self.cartera("manual")["euros"], "300")
        self.assertEqual(self.cartera("mantener")["euros"], "0")          # todo en BTC el primer día
        self.assertEqual(self.cartera("periodica")["euros"], "275")       # 25 € la primera semana
        self.assertEqual(self.cartera("bot")["euros"], "300")             # espera a un cruce nuevo
        self.assertEqual(D(self.ops("mantener")[0]["total"]), D("300"))

    def test_si_no_hay_precios_al_empezar_espera_y_luego_compra(self):
        self.bolsa.fallo = "Sin conexión."
        self.motor.paso()
        self.motor.empezar()
        self.assertEqual(self.ops("mantener"), [])
        self.bolsa.fallo = None
        self.pasar()
        self.assertEqual(len(self.ops("mantener")), 1)

    def test_no_se_empieza_dos_veces(self):
        self.empezar()
        with self.assertRaises(ErrorUsuario):
            self.motor.empezar()

    def test_empezar_de_nuevo_guarda_lo_anterior(self):
        self.empezar()
        self.motor.ordenar(self.pedido(importe="50"))
        self.motor.ordenar(self.pedido(tipo="limitada", importe="50", precio="40000"))
        self.motor.empezar_de_nuevo()
        self.assertEqual(len(ct.vivas(self.bd)), 5)
        viejas = self.bd.execute("SELECT * FROM carteras WHERE estado = 'archivada'").fetchall()
        self.assertEqual(len(viejas), 5)
        self.assertEqual(D(viejas[0]["valor_final"]), D("299.75"))        # 50 € comprados y valorados con comisión
        self.assertEqual(self.bd.execute("SELECT COUNT(*) FROM ordenes WHERE estado = 'abierta'").fetchone()[0], 0)
        self.assertEqual(self.cartera("manual")["euros"], "300")

    def test_si_se_apaga_a_media_descarga_sigue_otro_dia_y_sin_huecos(self):
        self.bolsa.primera_vela = T0 - 5000 * 4 * H
        pedir, consultas = self.bolsa.velas, []

        def y_en_la_segunda_se_pulsa_apagar(*a, **k):
            consultas.append(a)
            if len(consultas) == 2:
                self.motor._parar.set()
            return pedir(*a, **k)
        self.bolsa.velas = y_en_la_segunda_se_pulsa_apagar
        self.motor._poner_velas_al_dia()
        self.assertEqual(len(consultas), 2)                      # no espera a tenerlo todo para cerrarse
        self.assertLess(len(self.motor.velas_guardadas()), 5000)
        self.bolsa.velas = pedir
        self.reiniciar()
        self.reloj.t += 5 * 60                                   # la última vela ya está cerrada del todo
        self.motor._poner_velas_al_dia()
        inicios = [v.inicio for v in self.motor.velas_guardadas()]
        self.assertEqual(inicios, list(range((T0 - 5000 * 4 * H) * 1000, T0 * 1000, 4 * H * 1000)))


class Manual(ConMotor):
    def setUp(self):
        super().setUp()
        self.empezar()

    def test_OBLIGATORIA_comprar_100_y_vender_al_mismo_precio(self):
        self.motor.ordenar(self.pedido(importe="100"))
        self.motor.ordenar(self.pedido("venta", todo=True, sigue_plan=True))
        self.assertEqual(D(self.cartera("manual")["euros"]), D("299.50"))
        self.assertEqual(D(self.ops("manual")[1]["resultado"]), D("-0.50"))

    def test_comision_de_mercado(self):
        self.motor.ordenar(self.pedido(importe="100"))
        o = self.ops("manual")[0]
        self.assertEqual((o["tipo"], o["tasa"]), ("mercado", "0.0025"))
        self.assertAlmostEqual(float(o["comision"]), 0.2494, places=3)

    def test_limitada_espera_y_se_hace_solo_si_el_precio_llega(self):
        self.motor.ordenar(self.pedido(tipo="limitada", importe="100", precio="44000"))
        self.assertEqual(self.ops("manual"), [])
        self.pasar(precio="44001")
        self.assertEqual(self.ops("manual"), [])
        self.pasar(precio="43990")
        o = self.ops("manual")[0]
        self.assertEqual((o["tipo"], o["tasa"], o["precio"]), ("limitada", "0.0015", "44000"))
        self.assertAlmostEqual(float(o["comision"]), 100 * 0.0015 / 1.0015, places=2)
        self.assertEqual(self.bd.execute("SELECT estado FROM ordenes").fetchone()["estado"], "ejecutada")

    def test_limitada_que_se_haria_al_instante_paga_como_mercado(self):
        r = self.motor.ordenar(self.pedido(tipo="limitada", importe="100", precio="46000"))
        o = self.ops("manual")[0]
        self.assertEqual((o["tipo"], o["tasa"], o["precio"]), ("mercado", "0.0025", "45000"))
        self.assertTrue(any("cuenta como orden al momento" in a for a in r["avisos"]))

    def test_vender_a_mi_precio(self):
        self.motor.ordenar(self.pedido(importe="100"))
        self.motor.ordenar(self.pedido("venta", "limitada", precio="50000", todo=True, sigue_plan=True))
        with self.assertRaises(ErrorUsuario):                             # ya está apartado: no se vende dos veces
            self.motor.ordenar(self.pedido("venta", todo=True, sigue_plan=True))
        self.pasar(precio="49999")
        self.assertEqual(len(self.ops("manual")), 1)
        self.pasar(precio="50010")
        o = self.ops("manual")[1]
        self.assertEqual((o["lado"], o["precio"], o["tasa"]), ("venta", "50000", "0.0015"))

    def test_la_orden_que_espera_aparta_el_dinero_y_al_cancelar_vuelve(self):
        self.motor.ordenar(self.pedido(tipo="limitada", importe="200", precio="44000"))
        cid = self.cartera("manual")["id"]
        self.assertTrue(D("99.99") <= ct.euros_libres(self.bd, cid) <= D("100.01"))
        with self.assertRaisesRegex(ErrorUsuario, "libres"):
            self.motor.ordenar(self.pedido(importe="150"))
        self.motor.cancelar(1)
        self.assertEqual(ct.euros_libres(self.bd, cid), D("300"))
        with self.assertRaises(ErrorUsuario):
            self.motor.cancelar(1)

    def test_minimos_de_bitvavo(self):
        with self.assertRaisesRegex(ErrorUsuario, "mínimo"):
            self.motor.ordenar(self.pedido(importe="5"))
        self.motor.ordenar(self.pedido(importe="5.10"))
        self.assertEqual(len(self.ops("manual")), 1)

    def test_sin_saldo_negativo_ni_ventas_en_corto(self):
        with self.assertRaises(ErrorUsuario):
            self.motor.ordenar(self.pedido(importe="300.01"))
        with self.assertRaises(ErrorUsuario):
            self.motor.ordenar(self.pedido("venta", importe="50"))
        self.motor.ordenar(self.pedido(importe="50"))
        with self.assertRaises(ErrorUsuario):
            self.motor.ordenar(self.pedido("venta", importe="60", sigue_plan=True))
        with self.assertRaises(ErrorUsuario):
            self.motor.ordenar(self.pedido("venta", importe="20", mercado=ETH))
        with self.assertRaises(Exception):                                # y la base de datos tampoco lo permitiría
            self.bd.execute("UPDATE carteras SET euros = '-1'")

    def test_precio_disparatado(self):
        for precio in ("450", "450000"):
            with self.assertRaisesRegex(ErrorUsuario, "cero"):
                self.motor.ordenar(self.pedido(tipo="limitada", importe="50", precio=precio, salida_abajo=D("100")))

    def test_obliga_a_pensar_antes(self):
        with self.assertRaisesRegex(ErrorUsuario, "por qué"):
            self.motor.ordenar(self.pedido(importe="50", motivo="  "))
        with self.assertRaisesRegex(ErrorUsuario, "si va mal"):
            self.motor.ordenar(self.pedido(importe="50", salida_abajo=None))
        with self.assertRaisesRegex(ErrorUsuario, "más bajo"):
            self.motor.ordenar(self.pedido(importe="50", salida_abajo=D("46000")))
        self.motor.ordenar(self.pedido(importe="50"))
        with self.assertRaisesRegex(ErrorUsuario, "sigue el plan"):
            self.motor.ordenar(self.pedido("venta", todo=True))

    def test_previa_no_cambia_nada_y_cuenta_la_verdad(self):
        r = self.motor.previa(self.pedido(importe="100", salida_abajo=D("42750"), salida_arriba=D("49500")))
        self.assertEqual(self.ops("manual"), [])
        self.assertEqual(r["total"], D("100.00"))
        self.assertAlmostEqual(float(r["comision"]), 0.25, places=2)
        self.assertAlmostEqual(float(r["perdida"]), 5.48, places=2)
        self.assertAlmostEqual(float(r["ganancia"]), 9.45, places=2)
        self.assertAlmostEqual(float(r["subida_empate"]), 0.00501, places=4)

    def test_si_el_precio_se_mueve_pide_confirmar_otra_vez(self):
        self.reloj.t += 3
        self.bolsa.poner("45500")
        with self.assertRaisesRegex(ErrorUsuario, "se ha movido"):
            self.motor.ordenar(self.pedido(importe="50", precio_visto=D("45000")))
        self.motor.ordenar(self.pedido(importe="50", precio_visto=D("45400")))

    def test_avisa_cuando_el_precio_llega_a_tu_plan_una_sola_vez(self):
        self.motor.ordenar(self.pedido(importe="50", salida_abajo=D("43000"), salida_arriba=D("48000")))
        for _ in range(3):
            self.pasar(precio="42900")
        self.assertEqual(len(self.avisos("tu plan decía vender si bajaba")), 1)
        for _ in range(3):
            self.pasar(precio="48100")
        self.assertEqual(len(self.avisos("tu plan decía vender si subía")), 1)
        self.motor.ordenar(self.pedido("venta", todo=True, sigue_plan=True))
        self.assertEqual(self.motor.planes_abiertos(), [])

    def test_ethereum_tambien(self):
        self.motor.ordenar(self.pedido(importe="80", mercado=ETH))
        self.pasar(precio="2750", mercado=ETH)
        self.motor.ordenar(self.pedido("venta", todo=True, sigue_plan=True, mercado=ETH))
        self.assertAlmostEqual(float(self.ops("manual")[1]["resultado"]), 80 / 1.0025 * 1.1 * 0.9975 - 80, places=1)

    def test_vender_una_parte_reparte_el_coste(self):
        self.motor.ordenar(self.pedido(importe="100"))
        self.motor.ordenar(self.pedido("venta", importe="40", sigue_plan=False))
        cid = self.cartera("manual")["id"]
        cantidad, coste = ct.saldo(self.bd, cid, "BTC")
        self.assertAlmostEqual(float(coste), 100 - 40 / 99.7506 * 100, places=2)
        self.assertGreater(cantidad, 0)
        self.assertTrue(ct.cuentas_cuadran(self.bd, cid))


class Datos(ConMotor):
    def setUp(self):
        super().setUp()
        self.empezar()

    def test_datos_de_mas_de_60_segundos_no_se_opera_y_avisa(self):
        self.bolsa.retraso = 61
        self.pasar()
        self.assertIn("60 segundos", self.motor.motivo_sin_datos(BTC))
        with self.assertRaisesRegex(ErrorUsuario, "No se ha hecho ninguna operación"):
            self.motor.ordenar(self.pedido(importe="50"))
        self.assertEqual(len(self.avisos("sin precios fiables")), 1)
        self.bolsa.retraso = 59
        self.pasar()
        self.assertIsNone(self.motor.motivo_sin_datos(BTC))
        self.assertEqual(len(self.avisos("Vuelven los precios")), 1)

    def test_sin_internet_nadie_opera(self):
        self.motor.ordenar(self.pedido(tipo="limitada", importe="50", precio="44000"))
        self.bolsa.fallo = "No consigo conectar con Bitvavo."
        self.bolsa.poner("30000", desde=self.reloj.t + 1)
        antes = self.bd.execute("SELECT COUNT(*) FROM operaciones").fetchone()[0]
        for _ in range(30):
            self.pasar(30)
        self.assertEqual(self.bd.execute("SELECT COUNT(*) FROM operaciones").fetchone()[0], antes)
        corte = self.bd.execute("SELECT * FROM cortes").fetchone()
        self.assertEqual((corte["tipo"], corte["fin"]), ("sin_datos", None))
        self.assertGreater(self.motor.segundos_parado()["sin_datos"], 800)

    def test_mercado_cerrado(self):
        self.bolsa.estado = "halted"
        self.pasar(70)
        self.assertIn("cerrado", self.motor.motivo_sin_datos(BTC))
        with self.assertRaises(ErrorUsuario):
            self.motor.ordenar(self.pedido(importe="50"))


class Apagado(ConMotor):
    def setUp(self):
        super().setUp()
        self.empezar()

    def test_no_inventa_operaciones_y_anota_las_horas(self):
        self.motor.ordenar(self.pedido(tipo="limitada", importe="100", precio="44000"))
        self.pasar()
        inicio = self.reloj.t
        self.bolsa.poner("43000", desde=inicio + 2 * H)                   # de madrugada llegó a tu precio...
        self.bolsa.poner("45500", desde=inicio + 5 * H)                   # ...y volvió a subir
        self.apagar(9 * H)
        self.reiniciar()
        self.motor.paso()
        self.assertEqual(self.ops("manual"), [])
        self.assertEqual(len(self.avisos("no invento operaciones pasadas")), 1)
        corte = self.bd.execute("SELECT * FROM cortes").fetchone()
        self.assertEqual((corte["tipo"], corte["fin"] - corte["inicio"]), ("apagado", 9 * H))
        self.assertEqual(self.motor.segundos_parado()["apagado"], 9 * H)

    def test_al_volver_actua_al_precio_actual(self):
        self.motor.ordenar(self.pedido(tipo="limitada", importe="100", precio="44000"))
        self.pasar()
        self.bolsa.poner("43500", desde=self.reloj.t + H)
        self.apagar(3 * H)
        self.motor.paso()                                                 # también vale si solo se durmió, sin reiniciar
        o = self.ops("manual")[0]
        self.assertEqual((o["momento"], o["precio"]), (int(self.reloj.t), "44000"))
        self.assertEqual(self.avisos("no invento operaciones pasadas"), [])

    def test_la_peor_caida_cuenta_lo_que_paso_con_el_ordenador_apagado(self):
        self.pasar()
        ini = self.reloj.t
        self.bolsa.poner("36000", desde=ini + 2 * H)
        self.bolsa.poner("45000", desde=ini + 6 * H)
        self.apagar(10 * H)
        self.motor.paso()
        self.assertAlmostEqual(float(self.cartera("mantener")["peor_caida"]), 1 - 0.8 * 0.995, places=2)
        self.assertGreater(self.bd.execute("SELECT COUNT(*) FROM valoraciones WHERE reconstruida = 1").fetchone()[0], 100)
        self.assertEqual(len(self.ops("mantener")), 1)

    def test_si_al_volver_aun_no_hay_internet_lo_repasa_despues(self):
        self.pasar()
        self.bolsa.poner("36000", desde=self.reloj.t + 2 * H)
        self.bolsa.poner("45000", desde=self.reloj.t + 6 * H)
        self.apagar(10 * H)
        self.bolsa.fallo = "Sin conexión."
        self.motor.paso()
        self.pasar()
        self.bolsa.fallo = None
        for _ in range(3):
            self.pasar()
        self.assertGreater(D(self.cartera("mantener")["peor_caida"]), D("0.19"))


class Periodica(ConMotor):
    def test_doce_semanas_de_25_euros_y_ni_un_centimo_mas(self):
        self.empezar()
        for _ in range(100):
            self.reloj.t += DIA - 50
            self.motor._guardar_latido()
            self.pasar(50)
        ops = self.ops("periodica")
        self.assertEqual(len(ops), 12)
        self.assertTrue(all(D(o["total"]) == D("25") for o in ops))
        self.assertEqual(self.cartera("periodica")["euros"], "0")
        dias = [(o["momento"] - ops[0]["momento"]) / DIA for o in ops]
        self.assertTrue(all(7 * i <= d < 7 * i + 1.1 for i, d in enumerate(dias)), dias)

    def test_si_faltan_semanas_compra_una_sola_vez(self):
        self.empezar()
        self.pasar()
        self.apagar(20 * DIA)                                             # se saltó dos compras
        self.motor.paso()
        self.pasar()
        ops = self.ops("periodica")
        self.assertEqual(len(ops), 2)
        self.assertIn("una sola vez", ops[1]["motivo"])
        self.assertEqual(json.loads(self.cartera("periodica")["datos"])["proxima"], T0 + 21 * DIA)


class Bot(ConMotor):
    def vela(self, precio):
        """Pasa una vela entera de 4 h a ese precio, con el simulador encendido."""
        self.bolsa.poner(precio, desde=self.reloj.t + 1)
        for _ in range(4):
            self.reloj.t += H - 100
            self.motor._guardar_latido()
            self.pasar(100)

    def preparar_subida(self, regla=None):
        """Baja un rato y luego sube hasta que la media rápida cruza por encima de la lenta."""
        self.reloj.t += 60
        self.empezar()
        if regla:
            self.motor.cambiar_regla(regla)
        for i in range(12):
            self.vela(45000 - 100 * i)
        self.assertEqual(self.ops("bot"), [])
        n = 0
        while not self.ops("bot"):
            self.vela(44500 + 150 * n)
            n += 1
            self.assertLess(n, 60)

    def test_compra_en_el_cruce_y_arriesga_como_mucho_el_2_por_ciento(self):
        self.preparar_subida()
        o = self.ops("bot")[0]
        self.assertEqual(o["lado"], "compra")
        self.assertTrue(D("105") < D(o["total"]) <= D("109.61"), o["total"])
        # si baja un 5 % justo, la pérdida no pasa de 6 € (el 2 % de 300)
        salida = D(o["precio"]) * D("0.95")
        pierde = D(o["total"]) - D(o["cantidad"]) * salida * D("0.9975")
        self.assertTrue(D("5.9") < pierde <= D("6.00"), pierde)

    def test_salida_de_emergencia_al_5_por_ciento(self):
        self.preparar_subida()
        entrada = D(self.ops("bot")[0]["precio"])
        self.pasar(precio=(entrada * D("0.951")).quantize(D(1)))
        self.assertEqual(len(self.ops("bot")), 1)
        self.pasar(precio=(entrada * D("0.949")).quantize(D(1)))
        v = self.ops("bot")[1]
        self.assertEqual(v["lado"], "venta")
        self.assertIn("emergencia", v["motivo"])
        self.pasar(precio=entrada)                                        # aunque rebote, espera a otro cruce
        self.assertEqual(len(self.ops("bot")), 2)

    def test_vende_cuando_cruza_por_debajo(self):
        self.preparar_subida()
        p = int(D(self.ops("bot")[0]["precio"]))
        for i in range(60):
            if len(self.ops("bot")) == 2:
                break
            self.vela(p - 60 * i if p - 60 * i > p * 0.96 else int(p * 0.96))
        self.assertIn("por debajo", self.ops("bot")[1]["motivo"])

    def test_no_mira_velas_sin_cerrar(self):
        self.preparar_subida()
        cerradas = self.bd.execute("SELECT MAX(inicio) FROM velas").fetchone()[0] / 1000
        self.assertLessEqual(cerradas + 4 * H, self.reloj.t)

    def test_cruce_con_el_ordenador_apagado(self):
        self.reloj.t += 60
        self.empezar()
        for i in range(12):
            self.vela(45000 - 100 * i)
        t = self.reloj.t
        for i in range(40):
            self.bolsa.poner(44500 + 150 * i, desde=t + i * 4 * H)
        self.apagar(40 * 4 * H)
        self.motor.paso()
        o = self.ops("bot")
        self.assertEqual(len(o), 1)
        self.assertEqual(o[0]["momento"], int(self.reloj.t))
        self.assertEqual(D(o[0]["precio"]), self.bolsa.precio_en(BTC, self.reloj.t))
        self.assertIn("con el simulador parado", o[0]["motivo"])

    def subir_y_desplomarse(self):
        p = D(self.ops("bot")[0]["precio"])
        self.pasar(precio=p * 4)
        self.pasar(precio=p * 2)

    def test_tras_el_freno_vende_y_vuelve_a_comprar_sin_que_nadie_haga_nada(self):
        self.preparar_subida()
        self.subir_y_desplomarse()
        self.assertEqual((self.cartera("bot")["estado"], self.ops("bot")[-1]["lado"]), ("activa", "venta"))
        aviso, = self.avisos("Ha saltado el freno del bot:")
        self.assertIn("volverá a comprar él solo en la próxima señal", aviso)
        n = len(self.ops("bot"))
        for _ in range(5):
            self.pasar()
        self.assertEqual((len(self.ops("bot")), len(self.avisos("Ha saltado el freno del bot:"))), (n, 1))        # una vez, y espera
        for i in range(45):
            self.vela(90000 - 300 * i)                                    # baja despacio, hasta cruzar hacia abajo...
        self.assertEqual(len(self.ops("bot")), n)
        for i in range(60):
            if len(self.ops("bot")) > n:
                break
            self.vela(76500 + 300 * i)                                    # ...y vuelve a subir
        self.assertEqual(self.ops("bot")[-1]["lado"], "compra")
        self.assertEqual(self.motor.situacion_bot()["frenos"], 1)

    def test_un_bot_de_antes_estrena_el_freno_solo_si_no_ha_operado(self):
        def vuelve():
            return Regla.de_json(self.cartera("bot")["regla"]).vuelve

        def regla_de_antes():
            d = json.loads(self.cartera("bot")["regla"])
            del d["vuelve"]
            self.bd.execute("UPDATE carteras SET regla = ? WHERE tipo = 'bot'", (json.dumps(d),))
            self.assertFalse(vuelve())
            self.reiniciar()
        self.reloj.t += 60
        self.empezar()
        regla_de_antes()
        self.assertTrue(vuelve())
        self.bd.execute("UPDATE operaciones SET cartera = ? WHERE id = (SELECT MIN(id) FROM operaciones)", (self.cartera("bot")["id"],))
        regla_de_antes()
        self.assertFalse(vuelve())                                        # ya operaba con la otra: no se le cambia a mitad

    def test_si_eliges_que_se_quede_parado_solo_vuelve_si_lo_reanudas(self):
        self.preparar_subida(Regla(vuelve=False))
        self.subir_y_desplomarse()
        c = self.cartera("bot")
        self.assertEqual(c["estado"], "pausada")
        self.assertEqual(self.ops("bot")[-1]["lado"], "venta")
        self.assertEqual(len(self.avisos("se ha pausado")), 1)
        n = len(self.ops("bot"))
        for i in range(30):
            self.vela(30000 + 2000 * i)
        self.assertEqual(len(self.ops("bot")), n)
        self.motor.reanudar_bot()
        self.pasar()
        self.assertEqual(self.cartera("bot")["estado"], "activa")
        self.assertEqual(len(self.ops("bot")), n)                         # los cruces de antes no cuentan
        with self.assertRaises(ErrorUsuario):
            self.motor.reanudar_bot()

    def test_cambiar_la_regla_crea_cartera_nueva_y_guarda_la_anterior(self):
        self.preparar_subida()
        vieja = self.cartera("bot")
        self.motor.cambiar_regla(Regla(corta=10, larga=30))
        nueva = self.cartera("bot")
        self.assertNotEqual(vieja["id"], nueva["id"])
        self.assertEqual((nueva["euros"], nueva["estado"]), ("300", "activa"))
        guardada = self.bd.execute("SELECT * FROM carteras WHERE id = ?", (vieja["id"],)).fetchone()
        self.assertEqual(guardada["estado"], "archivada")
        self.assertIsNotNone(guardada["valor_final"])
        n = len(self.ops("bot"))
        self.assertGreaterEqual(n, 1)
        self.pasar(precio="20000")
        self.assertEqual(len(self.ops("bot")), n)                         # la guardada ya no opera
        with self.assertRaises(ErrorUsuario):
            self.motor.cambiar_regla(Regla(corta=10, larga=30))

    def test_no_deja_arriesgar_mas_del_2_por_ciento(self):
        with self.assertRaises(ValueError):
            Regla(riesgo=D("0.03"))
        with self.assertRaises(ValueError):
            Regla(corta=50, larga=20)


class BotRapido(ConMotor):
    def hora(self, precio):
        """Pasa una vela entera de 1 h a ese precio, mirando cada diez minutos como en GitHub."""
        self.bolsa.poner(precio, desde=self.reloj.t + 1)
        for _ in range(6):
            self.reloj.t += 500
            self.motor._guardar_latido()
            self.pasar(100)

    def bajar_y_subir(self):
        self.reloj.t += 60
        self.empezar()
        for i in range(12):
            self.hora(45000 - 100 * i)
        self.assertEqual(self.ops("rapido"), [])
        for i in range(60):
            if self.ops("rapido"):
                return
            self.hora(44500 + 150 * i)

    def test_compra_antes_que_el_otro_y_con_el_mismo_limite_de_riesgo(self):
        self.bajar_y_subir()
        o, = self.ops("rapido")
        self.assertIn("La media de 20 velas de 1 hora cruzó por encima", o["motivo"])
        self.assertTrue(D("105") < D(o["total"]) <= D("109.61"), o["total"])
        self.assertEqual(self.ops("bot"), [])                             # cada uno con su dinero y su ritmo
        self.assertEqual(self.cartera("bot")["euros"], "300")

    def test_sale_de_emergencia_y_decide_con_velas_cerradas(self):
        self.bajar_y_subir()
        p = D(self.ops("rapido")[0]["precio"])
        self.assertLessEqual(self.motor._horas[-1].inicio / 1000 + H, self.reloj.t)
        self.pasar(precio=(p * D("0.94")).quantize(D(1)))
        self.assertIn("emergencia", self.ops("rapido")[1]["motivo"])

    def test_pide_las_velas_una_vez_por_hora(self):
        self.reloj.t += 60
        self.empezar()
        self.pasar()
        self.bolsa.consultas.clear()
        for _ in range(12):
            self.hora(45000)
        self.assertEqual(self.bolsa.consultas.count("velas 1h"), 12)

    def test_se_anade_a_unas_carteras_de_antes_sin_tocarlas(self):
        self.empezar()
        self.motor.ordenar(self.pedido(importe="50"))
        bd, rapido = self.bd, self.cartera("rapido")["id"]
        for t in ("valoraciones", "avisos"):
            bd.execute(f"DELETE FROM {t} WHERE cartera = ?", (rapido,))
        bd.execute("DELETE FROM carteras WHERE id = ?", (rapido,))
        viejo = bd.execute("SELECT sql FROM sqlite_master WHERE name = 'carteras'").fetchone()["sql"].replace(",'rapido'", "")
        bd.execute("PRAGMA foreign_keys = OFF")
        bd.execute(viejo.replace("carteras", "vieja", 1))
        bd.execute("INSERT INTO vieja SELECT * FROM carteras")
        bd.execute("DROP TABLE carteras")
        bd.execute("ALTER TABLE vieja RENAME TO carteras")
        with self.assertRaises(Exception):
            bd.execute("UPDATE carteras SET tipo = 'rapido'")
        foto = lambda: ([tuple(f) for f in self.bd.execute("SELECT * FROM carteras WHERE tipo <> 'rapido' ORDER BY id")],      # noqa: E731
                        [tuple(f) for f in self.bd.execute("SELECT * FROM operaciones ORDER BY id")])
        antes = foto()
        self.reiniciar()
        self.assertEqual(foto(), antes)
        self.assertEqual((self.cartera("rapido")["euros"], len(self.avisos("Se estrena el bot rápido"))), ("300", 1))
        self.assertEqual(self.bd.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        self.reiniciar()
        self.assertEqual(len(self.avisos("Se estrena el bot rápido")), 1)
        self.pasar()


class Configuracion(ConMotor):
    def cambiar(self, viejo, nuevo):
        r = self.dir / "configuracion.txt"
        r.write_text(r.read_text(encoding="utf-8").replace(viejo, nuevo), encoding="utf-8")
        import os
        st = r.stat()
        os.utime(r, ns=(st.st_atime_ns, st.st_mtime_ns + 10 ** 9))

    def test_cambiar_comisiones_solo_afecta_a_lo_nuevo(self):
        self.empezar()
        self.motor.ordenar(self.pedido(importe="100"))
        self.cambiar("orden_de_mercado = 0,25", "orden_de_mercado = 0,50")
        self.pasar()
        self.motor.ordenar(self.pedido(importe="100"))
        a, b = self.ops("manual")
        self.assertEqual((a["tasa"], b["tasa"]), ("0.0025", "0.005"))
        self.assertEqual(len(self.avisos("Comisiones cambiadas")), 1)

    def test_un_error_al_escribir_no_rompe_nada(self):
        self.empezar()
        for malo in ("orden_de_mercado = mucho", "orden_de_mercado = 25", "orden_de_mercado = -1"):
            self.cambiar("orden_de_mercado = 0,25", malo)
            self.pasar()
            self.assertIn("orden_de_mercado", self.motor.error_config)
            self.assertEqual(self.motor.config.comision_mercado, D("0.0025"))
            self.cambiar(malo, "orden_de_mercado = 0,25")
            self.pasar()
            self.assertIsNone(self.motor.error_config)


class Cuentas(ConMotor):
    def test_todo_cuadra_despues_de_tres_meses_movidos(self):
        import random
        azar = random.Random(3)
        self.reloj.t += 60
        self.empezar()
        p = 45000
        for i in range(540):                                              # 90 días de velas de 4 h
            p = max(9000, int(p * (1 + azar.gauss(0.0005, 0.015))))
            self.bolsa.poner(p, desde=self.reloj.t + 1)
            self.reloj.t += 4 * H - 100
            if azar.random() < 0.9:
                self.motor._guardar_latido()
            self.pasar(100)
            try:
                if azar.random() < 0.10:
                    self.motor.ordenar(self.pedido(importe=azar.randint(10, 90)))
                elif azar.random() < 0.10:
                    self.motor.ordenar(self.pedido(tipo="limitada", importe=azar.randint(10, 90), precio=int(p * 0.98)))
                elif azar.random() < 0.15:
                    self.motor.ordenar(self.pedido("venta", todo=True, sigue_plan=True))
            except ErrorUsuario:
                pass
        for c in ct.vivas(self.bd):
            self.assertTrue(ct.cuentas_cuadran(self.bd, c["id"]), c["tipo"])
            self.assertGreaterEqual(D(c["euros"]), CERO)
            self.assertEqual(D(c["euros"]), D(c["euros"]).quantize(D("0.01")))
        self.assertGreater(len(self.ops("manual")), 20)
        self.assertGreater(len(self.ops("bot")), 4)
        self.assertEqual(len(self.ops("periodica")), 12)
        self.assertEqual(len(self.ops("mantener")), 1)


if __name__ == "__main__":
    unittest.main()

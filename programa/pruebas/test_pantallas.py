"""La web y lo que enseña: quién puede entrar, el recorrido completo, la comparativa, el resumen y los CSV."""
import csv
import http.client
import io
import json
import re
import threading
import unittest
from pathlib import Path

from comun import BTC, DIA, H, T0, ConMotor
from simulador import VERSION, resumen, vista
from simulador.acciones import leer_pedido
from simulador.base_datos import aligerar
from simulador.carteras import ErrorUsuario
from simulador.dinero import D, euros, tasa_es
from simulador.estrategia import Regla
from simulador.servidor import CABECERAS, MAXIMO_PETICION, Servidor

WEB = Path(__file__).resolve().parent.parent / "web"


class ConWeb(ConMotor):
    """Arranca la web de verdad, en un puerto libre de este ordenador, y le habla como un navegador."""

    def setUp(self):
        super().setUp()
        self.web = Servidor(self.motor, WEB, 0)
        self.hilo = threading.Thread(target=self.web.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.hilo.start()

    def tearDown(self):
        self.web.shutdown()
        self.web.server_close()
        self.hilo.join()
        super().tearDown()

    def pedir(self, metodo, ruta, cuerpo=None, **cabeceras):
        con = http.client.HTTPConnection("127.0.0.1", self.web.server_port, timeout=10)
        try:
            con.request(metodo, ruta, cuerpo, {k.replace("_", "-"): v for k, v in cabeceras.items()})
            r = con.getresponse()
            return r.status, r.headers, r.read()
        finally:
            con.close()

    def ver(self, que):
        codigo, _, cuerpo = self.pedir("GET", "/api/" + que)
        self.assertEqual(codigo, 200, cuerpo[:300])
        return json.loads(cuerpo)

    def mandar(self, que, espera=200, **datos):
        codigo, _, cuerpo = self.pedir("POST", "/api/" + que, json.dumps(datos), X_Ficha=self.web.ficha)
        self.assertEqual(codigo, espera, cuerpo[:300])
        return json.loads(cuerpo)

    def comprar(self, importe="50", **extra):
        return self.mandar("orden", **{"mercado": BTC, "lado": "compra", "tipo": "mercado", "importe": importe, "motivo": "Lleva días subiendo",
                                       "salida_abajo": "42.750", **extra})

    def vender(self, **extra):
        return self.mandar("orden", **{"mercado": BTC, "lado": "venta", "tipo": "mercado", "todo": True, "motivo": "Ha llegado a mi salida",
                                       "sigue_plan": True, **extra})


class QuienEntra(ConWeb):
    def test_solo_escucha_en_este_ordenador(self):
        self.assertEqual(self.web.server_address[0], "127.0.0.1")
        self.assertTrue(self.web.url.startswith("http://127.0.0.1:"))

    def test_otra_pagina_web_no_puede_hablarle(self):
        mala = {"Host": "otra.com"}, {"Origin": "https://otra.com"}, {"Origin": "null"}, {"Host": "192.168.1.20:8790"}
        for c in mala:
            self.assertEqual(self.pedir("GET", "/api/estado", **c)[0], 403, c)
            self.assertEqual(self.pedir("POST", "/api/empezar", "{}", X_Ficha=self.web.ficha, **c)[0], 403, c)
        self.assertFalse(self.motor.empezado)

    def test_sin_la_ficha_de_la_pagina_no_se_puede_cambiar_nada(self):
        for ficha in ({}, {"X_Ficha": ""}, {"X_Ficha": "x" * len(self.web.ficha)}):
            codigo, _, cuerpo = self.pedir("POST", "/api/empezar", "{}", **ficha)
            self.assertEqual(codigo, 403)
            self.assertIn("Recárgala", cuerpo.decode())
        self.assertFalse(self.motor.empezado)

    def test_no_ensena_archivos_que_no_son_de_la_web(self):
        for ruta in ("/../arrancar.py", "/%2e%2e/arrancar.py", "/../../datos/simulador.db", "//etc/passwd", "/simulador.db", "/api/nada",
                     "/fuentes/", "/index.html/../../arrancar.py"):
            codigo, _, cuerpo = self.pedir("GET", ruta)
            self.assertEqual((codigo, json.loads(cuerpo)), (404, {"error": "No existe."}), ruta)

    def test_peticiones_que_no_se_entienden(self):
        f = {"X_Ficha": self.web.ficha}
        self.assertEqual(self.pedir("POST", "/api/empezar", None, Content_Length=str(MAXIMO_PETICION + 1), **f)[0], 413)
        self.assertEqual(self.pedir("POST", "/api/empezar", None, Content_Length="-5", **f)[0], 413)
        for raro in ("{", "[1]", '"hola"', "null"):
            self.assertEqual(self.pedir("POST", "/api/empezar", raro, **f)[0], 400, raro)
        self.assertEqual(self.pedir("POST", "/api/inventada", "{}", **f)[0], 404)
        for que, datos in (("cancelar", {"id": "uno"}), ("cancelar", {"id": [1]}), ("cancelar", {}), ("aprendido", {"id": 99, "texto": "x"}),
                           ("avisos-vistos", {"id": {"a": 1}}), ("orden", {}), ("previa", {"mercado": "XRP-EUR", "lado": "compra", "tipo": "mercado"}),
                           ("bot/regla", {"corta": "veinte"}), ("bot/regla", {}), ("bot/reanudar", {})):
            self.assertIn("error", self.mandar(que, 400, **datos))
        self.assertFalse((self.dir / "errores.txt").exists())
        self.assertFalse(self.motor.empezado)

    def test_la_pagina_solo_carga_cosas_de_este_ordenador(self):
        codigo, cabeceras, cuerpo = self.pedir("GET", "/")
        self.assertEqual(codigo, 200)
        self.assertIn("default-src 'none'", cabeceras["Content-Security-Policy"])
        self.assertNotIn("http", CABECERAS["Content-Security-Policy"])
        html = cuerpo.decode()
        self.assertNotIn("{{", html)
        self.assertIn(f"v{VERSION}, con dinero ficticio", html)
        self.assertIn(self.web.ficha, html)
        for f in WEB.rglob("*"):
            if f.suffix in (".js", ".css", ".html"):
                for u in re.findall(r"https?://[^\s'\"`)]+", f.read_text(encoding="utf-8")):
                    self.assertIn(u, ("http://www.w3.org/2000/svg", "https://www.bis.org/publ/work1049.htm"), f.name)

    def test_cada_archivo_de_la_web_se_sirve(self):
        for ruta in self.web.archivos:
            codigo, cabeceras, cuerpo = self.pedir("GET", ruta)
            self.assertEqual(codigo, 200, ruta)
            self.assertTrue(cuerpo, ruta)
            self.assertNotIn("octet-stream", cabeceras["Content-Type"], ruta)

    def test_boton_de_apagar(self):
        self.assertFalse(self.web.apagar.is_set())
        self.mandar("apagar")
        self.assertTrue(self.web.apagar.wait(2))


class Recorrido(ConWeb):
    """Los mismos pasos que daría una persona, pasando por la web."""

    def setUp(self):
        super().setUp()
        self.assertTrue(self.ver("estado")["conectando"])
        self.motor.paso()
        e = self.ver("estado")
        self.assertEqual((e["empezado"], e["conectando"], e["version"]), (False, False, VERSION))
        self.mandar("empezar")

    def hechos(self):
        return [k for k, v in self.ver("estado")["pasos"].items() if v["hecho"]]

    def test_de_la_primera_compra_al_diario(self):
        e = self.ver("estado")
        self.assertEqual([c["nombre"] for c in e["carteras"]], ["Tu cartera", "Comprar y no tocar", "Compra periódica", "Bot de tendencia", "Bot rápido"])
        self.assertEqual(self.hechos(), [])
        self.assertEqual(self.mandar("empezar", 400)["error"], "El simulador ya está en marcha.")

        pedido = {"mercado": BTC, "lado": "compra", "tipo": "mercado", "importe": "50"}
        v = self.mandar("previa", **pedido, salida_abajo="43.200", salida_arriba="50.000")
        self.assertEqual((v["total"], euros(D(v["comision"]))), ("50.00", "0,12 €"))   # la comisión se ve antes de confirmar
        self.assertEqual(euros(D(v["bruto"])), "49,88 €")                          # y las dos partes suman lo que pagas
        self.assertLess(D(v["perdida"]), D("2.4"))
        self.assertGreater(D(v["ganancia"]), D("5"))
        self.assertEqual(self.hechos(), [])                                        # mirar no es comprar
        self.assertIn("por qué", self.mandar("orden", 400, **pedido, salida_abajo="43.200")["error"])
        self.assertIn("si va mal", self.mandar("orden", 400, **pedido, motivo="Lleva días subiendo")["error"])

        self.comprar("50", salida_abajo="43.200", precio_visto=v["precio_medio"])
        self.assertEqual(self.hechos(), ["comprar", "riesgo"])
        e = self.ver("estado")
        self.assertEqual(e["carteras"][0]["monedas"][0]["coste"], "50")
        self.assertEqual(len(e["planes"]), 1)

        self.assertIn("sigue el plan", self.mandar("orden", 400, mercado=BTC, lado="venta", tipo="mercado", todo=True, motivo="Porque sí")["error"])
        self.vender()
        self.assertEqual(self.hechos(), ["comprar", "vender", "riesgo", "plan"])
        self.assertEqual(self.ver("estado")["planes"], [])

        espera = self.comprar("25", tipo="limitada", precio="44.000", salida_abajo="41.800")
        self.assertTrue(espera["en_espera"])
        self.assertIn("esperar", self.hechos())
        orden = self.ver("estado")["ordenes"][0]
        self.mandar("cancelar", id=orden["id"])
        self.assertEqual(self.ver("estado")["ordenes"], [])
        self.assertIn("ya no está esperando", self.mandar("cancelar", 400, id=orden["id"])["error"])

        self.comprar("25")
        for o in [o for o in self.ver("diario")["operaciones"] if o["cartera_tipo"] == "manual"]:
            self.assertNotIn("diario", self.hechos())
            self.mandar("aprendido", id=o["id"], texto="  No comprar   por impulso ")
        self.assertIn("diario", self.hechos())
        self.assertEqual(self.ver("diario")["operaciones"][0]["aprendido"], "No comprar por impulso")

    def test_el_precio_visto_lleva_punto_decimal(self):
        """«45212.123» son 45 mil, no 45 millones: así la protección contra saltos de precio funciona."""
        p = {"mercado": BTC, "lado": "compra", "tipo": "mercado"}
        self.assertEqual(leer_pedido({**p, "precio_visto": "45212.123"})["precio_visto"], D("45212.123"))
        self.assertEqual(leer_pedido({**p, "precio": "45.212"})["precio"], D("45212"))
        with self.assertRaises(ErrorUsuario):
            leer_pedido({**p, "precio_visto": "mucho"})
        self.bolsa.poner("45500")
        self.reloj.t += 6
        r = self.mandar("orden", 400, **p, importe="50", motivo="Lleva días subiendo", salida_abajo="42.750", precio_visto="45000.000")
        self.assertIn("se ha movido", r["error"])
        self.assertEqual(self.ops("manual"), [])

    def test_vender_para_probar_no_cuenta_en_tu_plan(self):
        self.comprar("50")
        self.vender(sigue_plan=None, practica=True)
        e = self.ver("estado")
        self.assertFalse(e["pasos"]["plan"]["hecho"])
        self.assertEqual(e["antes_de_real"][4], {"texto": "Has seguido tu plan de salida 8 de cada 10 veces", "hecho": False,
                                                 "detalle": "De momento solo has vendido para probar."})

    def test_avisos(self):
        e = self.ver("estado")
        self.assertEqual(e["avisos_total"], 3)
        self.mandar("avisos-vistos", id=e["avisos"][0]["id"])
        self.assertEqual(self.ver("estado")["avisos_total"], 2)
        self.mandar("avisos-vistos", hasta=e["avisos"][0]["id"])
        self.assertEqual(self.ver("estado")["avisos"], [])
        self.assertEqual(len(self.ver("diario")["avisos"]), 3)                     # en el Diario no se borran

    def test_cambiar_la_regla_del_bot(self):
        regla = {"corta": "10", "larga": "30", "caida": "4", "riesgo": "1,5", "pausa": "12"}
        for mal in ({"corta": "30"}, {"corta": "0"}, {"caida": "0"}, {"riesgo": ""}, {"pausa": "abc"}, {"larga": "20,5"}):
            self.assertIn("error", self.mandar("bot/regla", 400, **{**regla, **mal}))
        self.mandar("bot/regla", **regla)
        r = self.ver("estado")["bot"]["regla"]
        self.assertEqual((r["corta"], r["larga"], D(r["caida"]), D(r["riesgo"]), D(r["pausa"])), (10, 30, D("0.04"), D("0.015"), D("0.12")))
        self.assertIn("misma", self.mandar("bot/regla", 400, **regla)["error"])
        self.assertEqual([tasa_es(D(r[k])) for k in ("caida", "riesgo", "pausa")], ["4 %", "1,5 %", "12 %"])   # sin redondear lo que escribiste
        g = self.ver("comparativa")["guardadas"]
        self.assertEqual([(c["tipo"], json.loads(c["regla"])["corta"]) for c in g], [("bot", 20)])

    def test_empezar_de_nuevo(self):
        self.comprar("50")
        self.mandar("empezar-de-nuevo")
        e = self.ver("estado")
        self.assertEqual((e["carteras"][0]["valor"], e["hay_guardadas"]), ("300", True))
        self.assertEqual(self.hechos(), [])
        self.assertEqual(len(self.ver("comparativa")["guardadas"]), 5)

    def test_graficos_y_prueba_historica(self):
        for rango in ("dia", "semana", "mes", "anio"):
            velas = self.ver(f"velas?mercado={BTC}&rango={rango}")
            self.assertGreater(len(velas), 50, rango)
            self.assertEqual(len(velas[0]), 5)
        self.assertEqual(self.pedir("GET", f"/api/velas?mercado={BTC}&rango=siglo")[0], 400)
        self.assertEqual(self.pedir("GET", "/api/velas?mercado=XRP-EUR&rango=dia")[0], 400)
        r = self.ver("historico")
        self.assertLess(r["antiguo"]["hasta"], r["reciente"]["hasta"])
        self.assertTrue(r["veredicto"])

    def test_si_los_datos_fallan_la_pantalla_lo_dice_y_no_deja_operar(self):
        self.bolsa.fallo = "No hay conexión a internet."
        self.pasar(70)
        self.assertIn("60 segundos", self.ver("estado")["motivo"])
        r = self.mandar("orden", 400, mercado=BTC, lado="compra", tipo="mercado", importe="50", motivo="Lleva días subiendo", salida_abajo="42.750")
        self.assertIn("No se ha hecho ninguna operación", r["error"])
        self.assertEqual(self.ops("manual"), [])
        self.bolsa.fallo = None
        self.pasar()
        self.assertIsNone(self.ver("estado")["motivo"])


class Comparar(ConMotor):
    def setUp(self):
        super().setUp()
        self.empezar()

    def lista(self):
        return vista.estado(self.motor)["antes_de_real"]

    def test_las_cuatro_medidas_y_su_explicacion(self):
        self.motor.ordenar(self.pedido(importe="100"))
        self.pasar(precio="44000")
        self.pasar(3 * DIA)
        c = vista.comparativa(self.motor)
        yo, quieta, periodica, bot, _ = c["carteras"]
        self.assertEqual((yo["operaciones"], euros(yo["comisiones"])), (1, "0,25 €"))
        self.assertEqual(yo["resultado"], yo["valor"] - 300)
        self.assertLess(quieta["resultado"], yo["resultado"])                      # quien más tiene dentro, más cae
        self.assertGreater(quieta["peor_caida"], yo["peor_caida"])
        self.assertEqual(bot["resultado"], 0)
        texto = " ".join(c["explicacion"])
        self.assertIn("va primera «Bot de tendencia»", texto)
        self.assertIn("mejor que comprar y no tocar", texto)
        self.assertIn("0,25 € de comisiones en 1 operación.", texto)
        self.assertIn("Con 3 días de datos no se puede sacar ninguna conclusión", texto)
        for curva in c["curvas"].values():
            self.assertEqual(curva[0], [T0, D("300")])
            self.assertEqual([p[0] for p in curva], sorted(p[0] for p in curva))

    def test_si_cambias_la_regla_avisa_de_que_el_bot_lleva_menos(self):
        self.correr(2 * DIA, 1800)
        self.assertNotIn("empezó de cero", " ".join(vista.comparativa(self.motor)["explicacion"]))
        self.motor.cambiar_regla(Regla(10, 30))
        self.assertIn("El bot empezó de cero el", " ".join(vista.comparativa(self.motor)["explicacion"]))

    def test_la_lista_para_dinero_real_no_se_regala(self):
        self.assertEqual([x["hecho"] for x in self.lista()], [False] * 5)
        for i in range(10):                                                         # diez compras y diez ventas a mejor precio
            self.motor.ordenar(self.pedido(importe="50"))
            self.pasar(precio=str(45100 + i * 100))
            self.motor.ordenar(self.pedido("venta", todo=True, sigue_plan=i > 0))
        self.bolsa.poner("30000")
        self.pasar()
        self.assertEqual([x["hecho"] for x in self.lista()], [False, True, False, False, True])
        self.assertEqual(self.lista()[4]["detalle"], "Lo has seguido 9 de 10 veces.")
        self.assertIn("perdiendo", self.lista()[2]["detalle"])
        self.apagar(85 * DIA)
        self.motor.paso()
        l = self.lista()
        self.assertEqual(l[0], {"texto": "Llevas al menos 12 semanas practicando", "hecho": True, "detalle": "Llevas 85 días."})
        self.assertFalse(l[2]["hecho"])                                             # ha perdido dinero: no se marca
        self.assertTrue(l[3]["hecho"])                                              # pero ha perdido menos que comprar y no tocar

    def test_la_curva_no_pierde_el_final_ni_el_principio(self):
        cid = self.cartera("manual")["id"]
        self.bd.execute("DELETE FROM valoraciones")
        self.bd.executemany("INSERT INTO valoraciones (cartera, momento, valor) VALUES (?,?,?)", [(cid, T0 + i * 600, str(300 + i % 7)) for i in range(5000)])
        c = vista._curva(self.bd, cid)
        self.assertLess(len(c), 320)
        self.assertEqual((c[0][0], c[-1][0]), (T0, T0 + 4999 * 600))

    def test_aligerar_conserva_el_ultimo_valor_de_cada_hora(self):
        cid = self.cartera("manual")["id"]
        self.bd.execute("DELETE FROM valoraciones")
        self.bd.executemany("INSERT INTO valoraciones (cartera, momento, valor) VALUES (?,?,?)", [(cid, T0 + i * 600, str(300 + i)) for i in range(18)])
        aligerar(self.bd, T0 + 2 * H)
        quedan = [f["momento"] - T0 for f in self.bd.execute("SELECT momento FROM valoraciones ORDER BY momento")]
        self.assertEqual(quedan, [3000, 6600, *range(7200, 10800, 600)])


class LlevarseLosDatos(ConMotor):
    def setUp(self):
        super().setUp()
        self.empezar()

    def leer(self, crudo):
        self.assertTrue(crudo.startswith(b"\xef\xbb\xbf"))                          # así Excel entiende las tildes
        self.assertIn(b"\r\n", crudo)
        return list(csv.DictReader(io.StringIO(crudo.decode("utf-8-sig"), newline=""), delimiter=";"))

    def test_csv_de_operaciones(self):
        self.motor.ordenar(self.pedido(importe="100", motivo="=HYPERLINK(\"http://x\";\"y\")", salida="Si baja; o si \"me canso\""))
        self.motor.ordenar(self.pedido("venta", todo=True, practica=True, motivo="Estoy probando"))
        f = [x for x in self.leer(resumen.csv_operaciones(self.motor)) if x["Cartera"] == "Tu cartera"]
        self.assertEqual([x["Operación"] for x in f], ["compra", "venta"])
        self.assertEqual((f[0]["Total (€)"], f[0]["Comisión (€)"], f[0]["Comisión (%)"], f[0]["Precio medio (€)"]), ("100", "0,2494", "0,25", "45000,00"))
        self.assertEqual(f[1]["Resultado (€)"], "-0,5")
        self.assertEqual(f[0]["Por qué"][:2], "'=")                                 # Excel no debe tomarlo por una fórmula
        self.assertEqual(f[0]["Más sobre la salida"], 'Si baja; o si "me canso"')

    def test_csv_de_evolucion(self):
        self.correr(3 * DIA, 7200)
        f = self.leer(resumen.csv_evolucion(self.motor))
        self.assertEqual(len({x["Día"] for x in f}), 4)
        self.assertEqual(len(f), 20)
        self.assertEqual({x["Valor si vendiera todo (€)"] for x in f if x["Cartera"] == "Bot de tendencia"}, {"300"})

    def test_resumen_del_primer_dia(self):
        t = resumen.semanal(self.motor)
        self.assertIn(f"simulador de criptos v{VERSION} (dinero ficticio", t)
        self.assertIn("mi primer día simulando", t)
        self.assertIn("- Tu cartera: 300,00 €. En total 0,00 €", t)
        self.assertIn("regla de ejemplo, sin demostrar", t)
        self.assertIn("- Ninguna.", t)
        self.assertFalse(vista.estado(self.motor)["pasos"]["semana"]["hecho"])

    def test_resumen_de_la_segunda_semana(self):
        self.motor.ordenar(self.pedido(importe="100", motivo="Me lo creo"))
        self.correr(8 * DIA, 1800)
        self.bolsa.poner("49500")
        self.pasar()
        self.motor.ordenar(self.pedido("venta", todo=True, sigue_plan=False, motivo="Me da miedo que baje"))
        t = resumen.semanal(self.motor)
        self.assertIn("Llevo 8 días simulando.", t)
        self.assertNotIn("Me lo creo", t)                                           # la compra fue la semana anterior
        self.assertIn("Me da miedo que baje. Resultado: +9,", t)
        self.assertIn("No seguí mi plan.", t)
        self.assertRegex(t, r"Tu cartera: 309,\d\d €\. En total \+9,\d\d €; esta semana \+9,\d\d €")
        self.assertTrue(vista.estado(self.motor)["pasos"]["semana"]["hecho"])

    def test_sin_empezar_no_hay_resumen(self):
        self.bd.executescript("PRAGMA foreign_keys = OFF; DELETE FROM carteras;")
        with self.assertRaises(ErrorUsuario):
            resumen.semanal(self.motor)


if __name__ == "__main__":
    unittest.main()

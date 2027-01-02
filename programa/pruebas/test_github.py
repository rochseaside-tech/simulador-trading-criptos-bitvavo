"""La versión que funciona sola en GitHub: guarda y recupera las carteras, cumple lo que envías desde el móvil y te avisa.

Aquí GitHub es de mentira: un repositorio en una carpeta y un servidor que responde como el suyo.
"""
import base64
import contextlib
import heapq
import io
import json
import random
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
import unittest.mock
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from comun import BTC, DIA, ETH, H, T0, BolsaFalsa, RelojFalso
import en_github
from simulador import base_datos, carteras as ct, panel
from simulador.dinero import D
from simulador.motor import HUECO_POR_RATOS

DUENA, REPO, PERMISO = "Duena", "Duena/simulador-criptos", "permiso-de-prueba"
MINUTO = 60


class _Peticion(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _responder(self):
        gh, u = self.server, urlsplit(self.path)
        cuerpo = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"null")
        gh.peticiones.append((self.command, u.path, cuerpo))
        codigo, r = 500, {"message": "roto"}
        if self.headers.get("Authorization") != f"Bearer {PERMISO}":
            codigo, r = 401, {"message": "Bad credentials"}
        elif not gh.roto or self.command == "GET":
            codigo, r = gh.hacer(self.command, u.path, parse_qs(u.query), cuerpo)
        b = json.dumps(r).encode()
        self.send_response(codigo)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    do_GET = do_POST = do_PATCH = do_PUT = _responder


class GitHubFalso(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, reloj):
        super().__init__(("127.0.0.1", 0), _Peticion)
        self.reloj, self.issues, self.comentarios, self.archivos, self.peticiones, self.roto = reloj, [], [], {}, [], False
        self.revisiones, self.desactivada = [], False
        threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def nueva(self, quien, titulo, texto):
        self.issues.append({"number": len(self.issues) + 1, "title": titulo, "body": texto, "state": "open", "user": {"login": quien},
                            "created_at": datetime.fromtimestamp(self.reloj.t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
        return self.issues[-1]

    def revision(self, resultado=None):
        """GitHub pone en marcha la tarea. Las peticiones de otras personas también dejan una, pero saltada."""
        n = len(self.revisiones) + 1
        self.revisiones.append({"id": 1000 + n, "run_number": n, "conclusion": resultado,
                                "run_started_at": datetime.fromtimestamp(self.reloj.t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
        return 1000 + n

    def hacer(self, metodo, ruta, consulta, cuerpo):
        if not ruta.startswith(f"/repos/{REPO}/"):
            return 404, {"message": "Not Found"}
        ruta = ruta[len(f"/repos/{REPO}"):]
        if (metodo, ruta) == ("GET", "/issues"):
            return 200, [i for i in self.issues if i["state"] == consulta["state"][0] and i["user"]["login"].lower() == consulta["creator"][0].lower()]
        if (metodo, ruta) == ("POST", "/issues"):
            return 201, self.nueva(en_github.ROBOT["NAME"], cuerpo["title"], cuerpo["body"])
        m = re.fullmatch(r"/issues/(\d+)(/comments)?", ruta)
        if m and metodo == "POST" and m[2]:
            self.comentarios.append((int(m[1]), cuerpo["body"]))
            return 201, {}
        if m and metodo == "PATCH":
            self.issues[int(m[1]) - 1].update(cuerpo)
            return 200, {}
        m = re.fullmatch(r"/actions/runs/(\d+)", ruta)
        if m and metodo == "GET":
            return 200, self.revisiones[int(m[1]) - 1001]
        if (metodo, ruta) == ("GET", "/actions/workflows/simulador.yml/runs"):
            return 200, {"workflow_runs": self.revisiones[::-1][:int(consulta["per_page"][0])]}
        if (metodo, ruta, cuerpo) == ("POST", "/actions/workflows/simulador.yml/dispatches", {"ref": "main"}) and not self.desactivada:
            return 200, self.revision()
        if metodo == "PUT" and ruta.startswith("/contents/") and ruta not in self.archivos:
            self.archivos[ruta] = base64.b64decode(cuerpo["content"]).decode()
            return 201, {}
        return 422, {"message": "Invalid request"}


@unittest.skipUnless(shutil.which("git"), "hace falta git")
class ConGitHub(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.reloj = RelojFalso()
        self.bolsa = BolsaFalsa(self.reloj)
        self.remoto = self.dir / "remoto.git"
        self.config = self.dir / "configuracion.txt"
        self.git("init", "--quiet", "--bare", "--initial-branch=main", str(self.remoto), en=self.dir)
        semilla = self.dir / "semilla"
        self.git("clone", "--quiet", str(self.remoto), str(semilla), en=self.dir)
        (semilla / "LEEME.txt").write_text("programa", encoding="utf-8")
        self.git("add", ".", en=semilla)
        self.git("-c", "user.name=x", "-c", "user.email=x@example.com", "commit", "--quiet", "-m", "programa", en=semilla)
        self.git("push", "--quiet", "origin", "HEAD:main", en=semilla)
        self.gh = GitHubFalso(self.reloj)
        self.veces = 0

    def tearDown(self):
        self.gh.shutdown()
        self.gh.server_close()
        self._tmp.cleanup()

    def git(self, *orden, en):
        return subprocess.run(["git", *orden], cwd=en, check=True, capture_output=True).stdout.decode().strip()

    def vuelta(self, minutos=10, precio=None, mercado=BTC, antes=None):
        """Pasa el tiempo y GitHub da una vuelta en un ordenador recién estrenado: lo único que sobrevive es lo guardado."""
        self.reloj.t += minutos * MINUTO
        if precio is not None:
            self.bolsa.poner(precio, mercado)
        self.veces += 1
        maquina = self.dir / f"maquina{self.veces}"
        self.git("clone", "--quiet", "--depth=1", self.remoto.as_uri(), str(maquina), en=self.dir)
        gh = en_github.GitHub(f"http://127.0.0.1:{self.gh.server_port}", REPO, PERMISO)
        gh.esperas = ()
        almacen = en_github.Almacen(maquina, maquina / "estado")
        self.sitio, self.salida = maquina / "sitio", io.StringIO()
        if antes:
            antes(almacen)
        with contextlib.redirect_stdout(self.salida):
            en_github.vuelta(gh, almacen, self.bolsa, self.config, self.sitio, espera=0)

    def pedir(self, que, quien=DUENA, **datos):
        """Lo que hace el móvil: abrir una página de GitHub con la petición ya escrita."""
        return self.gh.nueva(quien, "Una petición", "Dinero ficticio.\n\n```json\n" + json.dumps({"que": que, "ref": f"r{len(self.gh.issues)}", **datos},
                                                                                              ensure_ascii=False) + "\n```\n")["number"]

    def comprar(self, importe="50", **extra):
        return self.pedir("orden", **{"mercado": BTC, "lado": "compra", "tipo": "mercado", "importe": importe, "motivo": "Lleva días subiendo",
                                      "salida_abajo": "42.750", **extra})

    def consulta(self, q, *p):
        """Mira en lo que ha quedado guardado en la rama, no en la memoria de nadie."""
        copia = self.dir / "mirar.db"
        copia.write_bytes(subprocess.run(["git", "show", f"{en_github.RAMA}:simulador.db"], cwd=self.remoto, check=True, capture_output=True).stdout)
        bd = base_datos.abrir(copia)
        try:
            return [dict(f) for f in bd.execute(q, p)]
        finally:
            bd.close()

    def ops(self, tipo="manual"):
        return self.consulta("SELECT o.* FROM operaciones o JOIN carteras c ON c.id = o.cartera WHERE c.tipo = ? ORDER BY o.id", tipo)

    def ver(self, que):
        return json.loads((self.sitio / "api" / f"{que}.json").read_text(encoding="utf-8"))

    def respuestas(self, numero):
        return [t for n, t in self.gh.comentarios if n == numero]


class Memoria(ConGitHub):
    def guardados(self):
        """Los archivos de la rama, con su huella y su tamaño."""
        return {x.split("\t")[1]: x.split()[2:4] for x in self.git("ls-tree", "-r", "-l", en_github.RAMA, en=self.remoto).splitlines()}

    def test_los_precios_antiguos_no_se_envian_en_cada_vuelta(self):
        self.vuelta()
        uno, velas = self.guardados(), self.ver("historico")["velas"]
        self.vuelta()
        dos = self.guardados()
        self.assertEqual(uno["velas.db"], dos["velas.db"])
        self.assertNotEqual(uno["simulador.db"], dos["simulador.db"])
        self.assertLess(int(dos["simulador.db"][1]), 150_000)
        self.assertEqual(self.consulta("SELECT COUNT(*) n FROM velas"), [{"n": 0}])
        self.assertEqual(self.ver("historico")["velas"], velas)
        self.vuelta(minutos=4 * 60)
        self.assertNotEqual(self.guardados()["velas.db"], dos["velas.db"])          # una vela nueva
        self.assertGreater(self.ver("historico")["velas"], velas)

    def test_si_se_pierden_los_precios_antiguos_los_vuelve_a_pedir(self):
        self.vuelta()
        velas = self.ver("historico")["velas"]
        aqui = self.dir / "sin-velas"
        self.git("clone", "--quiet", "--branch", en_github.RAMA, str(self.remoto), str(aqui), en=self.dir)
        self.git("rm", "--quiet", "velas.db", "historico.json", en=aqui)
        self.git("-c", "user.name=x", "-c", "user.email=x@example.com", "commit", "--quiet", "-m", "x", en=aqui)
        self.git("push", "--quiet", "origin", en_github.RAMA, en=aqui)
        for _ in range(3):
            self.vuelta()
        self.assertEqual(self.ver("historico")["velas"], velas)

    def test_una_copia_al_dia_y_como_mucho_catorce(self):
        for _ in range(17):
            self.vuelta(minutos=24 * 60)
        copias = {k: int(v[1]) for k, v in self.guardados().items() if k.startswith("copias/")}
        self.assertEqual(len(copias), 14)
        self.assertLess(max(copias.values()), 200_000)

    def test_empieza_sola_y_sigue_donde_estaba(self):
        self.vuelta()
        self.assertEqual([c["tipo"] for c in self.consulta("SELECT tipo FROM carteras")], ["manual", "mantener", "periodica", "bot", "rapido"])
        self.assertEqual((len(self.ops("mantener")), len(self.ops("periodica"))), (1, 1))
        for _ in range(3):
            self.vuelta()
        self.assertEqual((len(self.ops("mantener")), len(self.ops("periodica"))), (1, 1))
        self.assertEqual(self.consulta("SELECT COUNT(*) n FROM cortes")[0]["n"], 0)
        self.vuelta(minutos=7 * 24 * 60)
        self.assertEqual(len(self.ops("periodica")), 2)

    def test_la_rama_guarda_solo_la_ultima_foto_y_no_toca_el_programa(self):
        principal = self.git("rev-parse", "main", en=self.remoto)
        for _ in range(3):
            self.vuelta()
        self.assertEqual(self.git("rev-list", "--count", en_github.RAMA, en=self.remoto), "1")
        self.assertEqual(self.git("rev-parse", "main", en=self.remoto), principal)
        archivos = self.git("ls-tree", "-r", "--name-only", en_github.RAMA, en=self.remoto).split("\n")
        self.assertIn("simulador.db", archivos)
        self.assertNotIn("LEEME.txt", archivos)
        self.assertFalse([a for a in archivos if a.endswith(("-journal", "-wal", ".tmp"))])

    def test_sin_precios_no_empieza_ni_inventa(self):
        self.bolsa.fallo = "No consigo conectar con Bitvavo. Revisa tu conexión a internet."
        self.vuelta()
        self.assertEqual(self.consulta("SELECT * FROM carteras"), [])
        e = self.ver("estado")
        self.assertFalse(e["empezado"])
        self.assertNotIn("tu conexión", e["motivo"])
        self.bolsa.fallo = None
        self.vuelta()
        self.assertTrue(self.ver("estado")["empezado"])

    def test_si_no_puede_leer_las_carteras_no_empieza_de_cero(self):
        self.vuelta()
        foto = self.git("rev-parse", en_github.RAMA, en=self.remoto)

        def romper(almacen):
            almacen._git = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("sin conexión"))
        with self.assertRaises(RuntimeError):
            self.vuelta(antes=romper)
        self.assertEqual(self.git("rev-parse", en_github.RAMA, en=self.remoto), foto)

    def test_dos_vueltas_a_la_vez_no_se_pisan(self):
        self.vuelta()
        self.comprar()

        def otra_se_adelanta(almacen):
            traer = almacen.traer

            def despues():
                traer()
                almacen.anterior = "1" * 40         # como si otra vuelta hubiera guardado después de leer esta
            almacen.traer = despues
        with self.assertRaises(RuntimeError):
            self.vuelta(antes=otra_se_adelanta)
        self.assertEqual((self.ops(), self.gh.comentarios), ([], []))      # ni guardado ni contestado: lo hará la siguiente
        self.vuelta()
        self.assertEqual(len(self.ops()), 1)


class Peticiones(ConGitHub):
    def setUp(self):
        super().setUp()
        self.vuelta()

    def test_una_compra_se_hace_se_contesta_y_se_cierra(self):
        n = self.comprar(precio_visto="45000")
        self.vuelta(1)
        op, = self.ops()
        self.assertEqual((op["lado"], op["total"], op["motivo"]), ("compra", "50", "Lleva días subiendo"))
        t, = self.respuestas(n)
        self.assertRegex(t, r"^Compra hecha: 0,0011\d+ BTC a 45\.\d{3}.* €\. Has pagado 50,00 €, con 0,1[23] € de comisión\.$")
        self.assertEqual((self.gh.issues[n - 1]["state"], self.gh.issues[n - 1]["state_reason"]), ("closed", "completed"))
        p, = self.ver("estado")["pedidos"]
        self.assertEqual((p["numero"], p["ref"], p["ok"], p["texto"], p["resultado"]["total"]), (n, "r0", 1, t, "50.00"))

    def test_comprar_y_vender_al_mismo_precio_pierde_medio_euro(self):
        self.comprar("100")
        self.vuelta(1)
        self.pedir("orden", mercado=BTC, lado="venta", tipo="mercado", todo=True, motivo="Estoy probando", practica=True)
        self.vuelta(1)
        self.assertEqual([o["lado"] for o in self.ops()], ["compra", "venta"])
        self.assertAlmostEqual(float(self.ver("estado")["carteras"][0]["resultado"]), -0.5, delta=0.02)

    def test_nunca_se_hace_dos_veces(self):
        n = self.comprar()
        self.gh.roto = True                       # se hace y se guarda, pero no se puede contestar
        self.vuelta(1)
        self.assertEqual((len(self.ops()), self.gh.issues[n - 1]["state"]), (1, "open"))
        self.gh.roto = False
        self.vuelta()
        self.assertEqual((len(self.ops()), self.gh.issues[n - 1]["state"], len(self.respuestas(n))), (1, "closed", 1))

    def test_la_misma_enviada_dos_veces_solo_cuenta_una(self):
        a = self.comprar(ref="misma")
        b = self.comprar(ref="misma")
        self.vuelta(1)
        c = self.comprar(ref="misma")
        self.vuelta(1)
        self.assertEqual(len(self.ops()), 1)
        self.assertIn("Compra hecha", self.respuestas(a)[0])
        self.assertEqual([self.respuestas(x) for x in (b, c)], [["Esto ya me había llegado, así que no lo repito."]] * 2)
        self.assertEqual([p["numero"] for p in self.ver("estado")["pedidos"] if p["ref"] == "misma"], [a])

    def test_lo_que_escriben_otras_personas_no_cuenta(self):
        n = self.comprar(quien="alguien")
        self.vuelta(1)
        self.assertEqual((self.ops(), self.respuestas(n), self.gh.issues[n - 1]["state"]), ([], [], "open"))

    def test_varias_seguidas_en_orden(self):
        for importe in ("20", "30", "400", "40"):
            self.comprar(importe)
        self.vuelta(1)
        self.assertEqual([o["total"] for o in self.ops()], ["20", "30", "40"])
        self.assertEqual([i["state_reason"] for i in self.gh.issues], ["completed", "completed", "not_planned", "completed"])
        self.assertIn("Solo tienes 250,00 € libres", self.respuestas(3)[0])

    def test_una_orden_que_llega_tarde_no_se_hace(self):
        n = self.comprar()
        self.vuelta(61)
        self.assertEqual(self.ops(), [])
        self.assertIn("más de una hora", self.respuestas(n)[0])

    def test_si_el_precio_se_ha_movido_mucho_no_se_hace(self):
        n = self.comprar(precio_visto="45000")
        self.vuelta(1, precio="45600")
        self.assertEqual(self.ops(), [])
        self.assertIn("se movió más de un 1 %", self.respuestas(n)[0])
        self.comprar(precio_visto="45600")
        self.vuelta(1, precio="45900")            # un 0,7 % entra dentro de lo normal en un par de minutos
        self.assertEqual(len(self.ops()), 1)

    def test_sin_precios_fiables_no_se_opera(self):
        n = self.comprar()
        self.bolsa.fallo = "No consigo conectar con Bitvavo."
        self.vuelta(1)
        self.assertEqual(self.ops(), [])
        self.assertIn("No se ha hecho ninguna operación", self.respuestas(n)[0])

    def test_mensajes_que_no_son_para_el_simulador(self):
        raros = ("", None, "Hola", "```json\n{roto\n```", "```json\n[1]\n```", '```json\n{"x": 1}\n```', '```json\n{"que": 5}\n```')
        for t in raros:
            self.gh.nueva(DUENA, "Una nota mía", t)
        self.vuelta(1)
        self.assertEqual((self.gh.comentarios, {i["state"] for i in self.gh.issues}), ([], {"open"}))

    def test_peticiones_raras_reciben_una_explicacion(self):
        for que, datos in (("empezar", {}), ("apagar", {}), ("inventada", {}), ("orden", {}), ("cancelar", {"id": "x"}), ("bot/reanudar", {}),
                           ("bot/regla", {"corta": 50, "larga": 20, "caida": 5, "riesgo": 2, "pausa": 15}), ("aprendido", {"id": 99, "texto": "x"})):
            self.pedir(que, **datos)
        self.vuelta(1)
        self.assertEqual({i["state_reason"] for i in self.gh.issues}, {"not_planned"})
        self.assertEqual(len(self.gh.comentarios), 8)
        self.assertEqual(self.ops(), [])

    def test_lo_demas_que_se_puede_pedir(self):
        self.comprar()
        self.comprar(tipo="limitada", precio="40.000", salida_abajo="38.000")
        self.vuelta(1)
        orden = self.ver("estado")["ordenes"][0]
        self.assertIn("Orden puesta. Se hará si Bitcoin baja a 40.000 €", self.respuestas(2)[0])
        op, = self.ops()
        notas = [self.pedir("cancelar", id=orden["id"]), self.pedir("aprendido", id=op["id"], texto="Compré con prisa"),
                 self.pedir("bot/regla", corta="10", larga="30", caida="4", riesgo="1", pausa="10")]
        self.vuelta(1)
        self.assertEqual([self.respuestas(n) for n in notas], [[en_github.HECHO[q]] for q in ("cancelar", "aprendido", "bot/regla")])
        e = self.ver("estado")
        self.assertEqual((e["ordenes"], e["bot"]["regla"]["corta"]), ([], 10))
        self.assertEqual(self.ops()[0]["aprendido"], "Compré con prisa")
        self.pedir("empezar-de-nuevo")
        self.vuelta(1)
        self.assertEqual((self.ver("estado")["carteras"][0]["valor"], len(self.ver("comparativa")["guardadas"])), ("300", 6))

    def test_un_fallo_del_programa_no_atasca_las_demas(self):
        a, b = self.comprar(), self.comprar("20")
        hacer, veces = en_github.acciones.hacer, []

        def falla_la_primera(m, que, d):
            veces.append(que)
            if len(veces) == 1:
                m.bd.execute("UPDATE carteras SET euros = '1'")
                raise ZeroDivisionError
            return hacer(m, que, d)
        en_github.acciones.hacer = falla_la_primera
        try:
            self.vuelta(1)
        finally:
            en_github.acciones.hacer = hacer
        self.assertIn("no se ha hecho nada", self.respuestas(a)[0])
        self.assertIn("Compra hecha", self.respuestas(b)[0])
        self.assertEqual([o["total"] for o in self.ops()], ["20"])


class EntreVueltas(ConGitHub):
    """Lo que pasa mientras nadie mira se sabe por las velas reales de un minuto."""

    def setUp(self):
        super().setUp()
        self.vuelta()

    def poner_a_mi_precio(self, precio="44.000", **extra):
        self.comprar(tipo="limitada", precio=precio, salida_abajo="40.000", **extra)
        self.vuelta(1)

    def test_la_orden_se_hace_si_el_precio_paso_por_ahi(self):
        self.poner_a_mi_precio()
        self.bolsa.poner("43900", desde=self.reloj.t + 3 * MINUTO)
        self.bolsa.poner("45100", desde=self.reloj.t + 5 * MINUTO)
        self.vuelta()
        op, = self.ops()
        self.assertEqual((D(op["precio"]), op["tipo"], D(op["tasa"])), (D(44000), "limitada", D("0.0015")))
        self.assertLess(op["momento"], self.reloj.t - 5 * MINUTO)
        self.assertGreater(op["momento"], self.reloj.t - 8 * MINUTO)
        self.assertEqual(self.ver("estado")["ordenes"], [])

    def test_tocar_el_precio_justo_no_basta_si_ya_se_ha_ido(self):
        self.poner_a_mi_precio()
        self.bolsa.poner("44000", desde=self.reloj.t + 3 * MINUTO)
        self.bolsa.poner("45100", desde=self.reloj.t + 5 * MINUTO)
        self.vuelta()
        self.assertEqual(self.ops(), [])

    def test_lo_que_paso_antes_de_poner_la_orden_no_cuenta(self):
        self.bolsa.poner("43000", desde=self.reloj.t + 20)
        self.bolsa.poner("45000", desde=self.reloj.t + 40)
        self.poner_a_mi_precio()
        self.vuelta()
        self.assertEqual(self.ops(), [])

    def test_en_un_corte_largo_no_se_inventa_nada(self):
        self.poner_a_mi_precio()
        self.bolsa.poner("43000", desde=self.reloj.t + 30 * MINUTO)
        self.bolsa.poner("45100", desde=self.reloj.t + 60 * MINUTO)
        self.vuelta(120)
        self.assertEqual(self.ops(), [])
        textos = [a["texto"] for a in self.ver("estado")["avisos"]]
        self.assertTrue(any(t.startswith("GitHub ha estado sin revisar los precios 2 h") for t in textos), textos)
        self.assertTrue(any("tu orden de compra a 44.000 € se habría hecho; aquí no" in t for t in textos), textos)

    def test_un_retraso_normal_no_es_un_corte(self):
        self.vuelta(HUECO_POR_RATOS // MINUTO - 1)
        self.assertEqual(self.consulta("SELECT * FROM cortes"), [])

    def test_avisa_si_se_toco_la_salida_aunque_haya_vuelto(self):
        self.comprar()
        self.vuelta(1)
        self.bolsa.poner("42700", desde=self.reloj.t + 3 * MINUTO)
        self.bolsa.poner("44800", desde=self.reloj.t + 6 * MINUTO)
        self.vuelta()
        a = self.ver("estado")["avisos"][0]
        self.assertEqual(a["nivel"], "alerta")
        self.assertIn("Bitcoin llegó a 42.700 € hace unos minutos, aunque ahora está a 44.800 €, y tu plan decía vender si bajaba a 42.750 €", a["texto"])
        self.vuelta()
        self.assertEqual(self.ver("estado")["avisos"][0]["id"], a["id"])      # una sola vez

    def test_salida_de_emergencia_del_bot(self):
        def dentro(almacen):
            traer = almacen.traer

            def y_comprar():
                traer()
                bd = base_datos.abrir(almacen.carpeta / "simulador.db")
                c = ct.viva(bd, "bot")
                libro = self.bolsa.libro(BTC)
                ej = ct.cruce.comprar(libro.asks, D("100"), D("0.0025"), 8)
                ct.apuntar_compra(bd, c["id"], BTC, ej, D("0.0025"), "mercado", self.reloj.t - 60)
                ct.guardar_datos(bd, c["id"], {**ct.datos(c), "entrada": "45000", "salida": "42750"})
                bd.close()
            almacen.traer = y_comprar
        self.vuelta(1, antes=dentro)
        self.bolsa.poner("42500", desde=self.reloj.t + 2 * MINUTO)
        self.bolsa.poner("43500", desde=self.reloj.t + 7 * MINUTO)
        self.vuelta()
        compra, venta = self.ops("bot")
        self.assertEqual((venta["lado"], D(venta["precio"])), ("venta", D(43500)))         # al precio de ahora, no al que le habría gustado
        self.assertIn("Llegó a 42.500 € hace unos minutos; vendo al precio de ahora", venta["motivo"])


class Avisos(ConGitHub):
    def test_solo_llega_lo_que_importa_y_una_vez(self):
        self.vuelta()
        self.vuelta()
        self.assertEqual(self.gh.comentarios, [])                          # las compras de rutina no merecen un correo
        self.comprar(tipo="limitada", precio="44.000", salida_abajo="43.000")
        self.vuelta(1)
        self.gh.comentarios.clear()
        self.vuelta(precio="43900")
        (tablon, texto), = self.gh.comentarios
        self.assertTrue(texto.startswith(f"@{DUENA} Tu orden se ha hecho: has comprado Bitcoin"), texto)
        self.assertEqual(self.gh.issues[tablon - 1]["title"], en_github.TABLON)
        self.vuelta(precio="42900")
        self.assertEqual([n for n, _ in self.gh.comentarios], [tablon, tablon])          # siempre en el mismo sitio
        self.assertIn("tu plan decía vender si bajaba a 43.000 €", self.gh.comentarios[1][1])
        self.vuelta()
        self.assertEqual(len(self.gh.comentarios), 2)

    def test_quedarse_sin_precios_tambien_avisa(self):
        self.vuelta()
        self.vuelta()
        self.bolsa.fallo = "Bitvavo ha respondido con un error (503)."
        self.vuelta()
        self.vuelta()
        (_, texto), = self.gh.comentarios
        self.assertIn("Me he quedado sin precios fiables", texto)

    def test_resumen_de_cada_semana(self):
        self.vuelta()                                                      # lunes 28/12/2026
        for _ in range(3):
            self.vuelta(24 * 60)
        self.assertEqual(self.gh.archivos, {})
        self.vuelta(4 * 24 * 60)
        self.vuelta()
        (ruta, texto), = self.gh.archivos.items()
        self.assertEqual(ruta, "/contents/resumenes/2027-01-04.txt")
        self.assertIn("RESUMEN SEMANAL", texto)
        self.assertFalse(self.ver("estado")["pasos"]["semana"]["hecho"])   # que se escriba solo no cuenta como haberlo leído

    def test_las_comisiones_solo_avisan_si_cambian(self):
        self.vuelta()
        self.config.write_text(self.config.read_text(encoding="utf-8").replace("0,25", "0,20"), encoding="utf-8")
        for _ in range(3):
            self.vuelta()
        self.assertEqual(len(self.consulta("SELECT * FROM avisos WHERE texto LIKE 'Comisiones cambiadas%'")), 1)


class Publicado(ConGitHub):
    def test_lo_que_se_publica(self):
        self.vuelta()
        html = (self.sitio / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("{{", html)
        self.assertNotIn("ficha", html)
        self.assertNotIn("Apagar", html)
        self.assertIn(f'<meta name="repositorio" content="{REPO}">', html)
        self.assertIn(panel.POLITICA, html)
        self.assertEqual(sorted(f.name for f in (self.sitio / "api").iterdir()),
                         ["comparativa.json", "diario.json", "estado.json", "evolucion.csv", "historico.json", "operaciones.csv", "resumen.json"])
        for f in self.sitio.rglob("*"):
            if f.is_file():
                self.assertNotIn(PERMISO.encode(), f.read_bytes(), f.name)
        e = self.ver("estado")
        self.assertEqual(e["mercados"][ETH]["reglas"], {"min_moneda": "0.00347989", "min_euros": "5.00", "decimales": 8, "paso": "0.010", "abierto": True})
        self.assertEqual((e["ahora"], e["hueco"]), (self.reloj.t, HUECO_POR_RATOS))

    def test_todo_lo_que_carga_la_pagina_existe_y_va_por_su_cuenta(self):
        """GitHub la sirve dentro de una carpeta, así que ninguna dirección puede empezar por «/»."""
        self.vuelta()
        for f in [self.sitio / "index.html", *self.sitio.glob("*.js"), *self.sitio.glob("*.css"), self.sitio / "manifest.webmanifest"]:
            t = f.read_text(encoding="utf-8")
            for u in re.findall(r"""(?:href|src)="([^"#]+)"|from '([^']+)'|url\(([^)']+)\)|"src":\s*"([^"]+)\"""", t):
                u = next(x for x in u if x)
                if "${" in u:
                    continue
                self.assertFalse(u.startswith(("/", "http:")), f"{f.name}: {u}")
                self.assertTrue((self.sitio / u).exists(), f"{f.name}: {u}")

    def test_la_prueba_historica_solo_se_repite_si_hace_falta(self):
        self.vuelta()
        original, veces = panel.vista.prueba_historica, []
        panel.vista.prueba_historica = lambda m: veces.append(1) or original(m)
        try:
            self.vuelta()
            self.assertEqual(len(veces), 0)
            self.vuelta(4 * 60)                                            # hay una vela nueva
            self.vuelta()
            self.assertEqual(len(veces), 1)
            self.pedir("bot/regla", corta="10", larga="30", caida="4", riesgo="1", pausa="10")
            self.vuelta(1)
            self.assertEqual((len(veces), self.ver("historico")["regla"]["corta"]), (2, 10))
        finally:
            panel.vista.prueba_historica = original


class Marcha(unittest.TestCase):
    def test_si_algo_falla_no_llena_el_correo(self):
        """GitHub manda un correo por cada vuelta fallida, así que solo se da por fallida una al día."""
        original, fecha = en_github.vuelta, en_github.datetime
        entorno = {"GITHUB_REPOSITORY": REPO, "GITHUB_TOKEN": PERMISO}
        en_github.vuelta = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("algo"))
        try:
            with unittest.mock.patch.dict(en_github.os.environ, entorno), contextlib.redirect_stdout(io.StringIO()) as s, contextlib.redirect_stderr(io.StringIO()):
                for hora, espera in ((8, 0), (9, 1), (10, 0)):
                    en_github.datetime = unittest.mock.Mock(now=lambda h=hora: datetime(2026, 12, 28, h, 5))
                    self.assertEqual(en_github.main(), espera)
            self.assertIn("::error::Esta revisión no se ha podido hacer: algo", s.getvalue())
        finally:
            en_github.vuelta, en_github.datetime = original, fecha


class Reloj(unittest.TestCase):
    """Lo que lo mantiene en marcha: al acabar cada revisión se espera diez minutos y se pide la siguiente."""

    def setUp(self):
        self.hora = RelojFalso()
        self.gh = GitHubFalso(self.hora)
        self.addCleanup(self.gh.server_close)
        self.addCleanup(self.gh.shutdown)

    def suena(self, numero):
        """El reloj de esa revisión. Devuelve (cuántas revisiones nuevas pide, lo que cuenta)."""
        gh, antes, salida = en_github.GitHub(f"http://127.0.0.1:{self.gh.server_port}", REPO, PERMISO), len(self.gh.revisiones), io.StringIO()
        gh.esperas = ()
        with contextlib.redirect_stdout(salida):
            self.assertEqual(en_github.reloj(gh, numero, "main", self.hora.local), 0)
        return len(self.gh.revisiones) - antes, salida.getvalue()

    def test_pasados_diez_minutos_pide_la_siguiente(self):
        una = self.gh.revision()
        self.hora.t += 11 * MINUTO
        self.assertEqual(self.suena(una)[0], 1)

    def test_sin_temporizador_no_se_desboca(self):
        una = self.gh.revision()
        self.hora.t += MINUTO
        pedidas, texto = self.suena(una)
        self.assertEqual(pedidas, 0)
        self.assertIn("marca «Wait timer», escribe 10 y guarda", texto)

    def test_si_la_has_parado_a_proposito_no_insiste(self):
        una = self.gh.revision()
        self.gh.desactivada = True
        self.hora.t += 11 * MINUTO
        self.assertEqual(self.suena(una)[0], 0)

    def test_si_github_falla_no_se_calla(self):
        una = self.gh.revision()
        self.gh.roto = True
        self.hora.t += 11 * MINUTO
        with self.assertRaises(en_github.urllib.error.HTTPError):
            self.suena(una)

    def test_otra_persona_no_puede_pararlo(self):
        una = self.gh.revision()
        for _ in range(5):
            self.gh.revision("skipped")                                    # ha escrito alguien que no es quien creó el proyecto
        self.hora.t += 11 * MINUTO
        self.assertEqual(self.suena(una)[0], 1)

    def test_un_dia_entero_con_ordenes_sueltas_nunca_para_ni_se_duplica(self):
        azar, fin = random.Random(5), T0 + DIA
        ordenes = [(T0 + azar.uniform(0, DIA), "mía") for _ in range(30)] + [(T0 + azar.uniform(0, DIA), "ajena") for _ in range(30)]
        cola, empiezan, por_reloj = [(T0, "mía"), *ordenes], [], 0
        heapq.heapify(cola)
        while cola and cola[0][0] < fin:
            self.hora.t, que = heapq.heappop(cola)
            if que == "ajena":
                self.gh.revision("skipped")
                continue
            if que == "mía":
                nueva = self.gh.revision()
            elif self.suena(que)[0]:
                nueva, por_reloj = 1000 + len(self.gh.revisiones), por_reloj + 1
            else:
                continue
            empiezan.append(self.hora.t)
            heapq.heappush(cola, (self.hora.t + 11 * MINUTO, nueva))       # un minuto de trabajo y diez de espera
        self.assertLessEqual(max(b - a for a, b in zip(empiezan, empiezan[1:])), 11 * MINUTO + 1)
        self.assertLessEqual(por_reloj, DIA / (11 * MINUTO))               # un solo reloj, por muchas órdenes que haya habido
        self.assertGreater(por_reloj, 100)


if __name__ == "__main__":
    unittest.main()

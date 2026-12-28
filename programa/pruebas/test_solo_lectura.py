"""Los límites innegociables: nunca dinero real, solo consultas públicas permitidas."""
import io
import re
import unittest
import urllib.error
from email.message import Message
from pathlib import Path

import comun
from simulador import bitvavo
from simulador.bitvavo import Bitvavo, ConsultaProhibida, SinDatos

CODIGO = Path(bitvavo.__file__).resolve().parent
PROGRAMA = CODIGO.parent
PROHIBIDO = re.compile(r"bitvavo-access|hmac|api[_-]?key|api[_-]?secret|websocket|/v2/(order|balance|withdraw|deposit|account)", re.I)


class Respuesta(io.BytesIO):
    def __init__(self, cuerpo, cabeceras=None):
        super().__init__(cuerpo)
        self.headers = Message()
        for k, v in (cabeceras or {}).items():
            self.headers[k] = v


class RedFalsa:
    """Hace de internet: apunta cada petición y devuelve lo que se le diga."""

    def __init__(self, *respuestas):
        self.respuestas, self.peticiones = list(respuestas), []

    def open(self, peticion, timeout=None):
        self.peticiones.append(peticion)
        r = self.respuestas.pop(0) if len(self.respuestas) > 1 else self.respuestas[0]
        if isinstance(r, Exception):
            raise r
        return Respuesta(*r) if isinstance(r, tuple) else Respuesta(r)


LIBRO = b'{"market":"BTC-EUR","nonce":1,"bids":[["45106","0.39"],["45105","0.08"]],"asks":[["45107","0.05"]],"timestamp":1798459200000000000}'


def cliente(*respuestas):
    b = Bitvavo(comun.RelojFalso())
    b._abrir = RedFalsa(*respuestas)
    return b


class SoloLectura(unittest.TestCase):
    def test_solo_las_cuatro_consultas_permitidas(self):
        b = cliente(b"{}")
        for mala in ("/v2/order", "/v2/orders", "/v2/balance", "/v2/account", "/v2/withdrawal", "/v2/time", "/v2/BTC-EUR/trades",
                     "/v2/markets/../order", "/v2/markets?x=/v2/order", "/v2/XRP-EUR/book", "//otro.com/v2/markets", "/v2/markets\n", ""):
            with self.assertRaises(ConsultaProhibida, msg=mala):
                b._leer(mala)
        self.assertEqual(b._abrir.peticiones, [])

    def test_siempre_get_siempre_https_y_sin_claves(self):
        b = cliente(LIBRO)
        b.libro("BTC-EUR")
        p = b._abrir.peticiones[0]
        self.assertEqual((p.get_method(), p.data, p.type, p.host), ("GET", None, "https", "api.bitvavo.com"))
        self.assertEqual({k.lower() for k in p.headers}, {"user-agent", "accept"})

    def test_el_abridor_no_sigue_redirecciones_ni_usa_http(self):
        nombres = {type(h).__name__ for h in bitvavo._abridor().handlers}
        self.assertNotIn("HTTPHandler", nombres)
        self.assertNotIn("HTTPRedirectHandler", nombres)
        self.assertIn("_SinRedirecciones", nombres)

    def test_en_el_codigo_no_hay_nada_para_operar_de_verdad(self):
        salidas = re.compile(r"\burlopen\b|http\.client|\brequests\b|socket\.create_connection|smtplib|ftplib")
        for f in [*CODIGO.glob("*.py"), CODIGO.parent / "arrancar.py"]:
            if not f.exists():
                continue
            t = f.read_text(encoding="utf-8")
            self.assertIsNone(PROHIBIDO.search(t), f.name)
            if f.name not in ("arrancar.py",):
                self.assertIsNone(salidas.search(t), f.name)
            if f.name != "bitvavo.py":
                self.assertNotIn("urllib.request", t.replace("import urllib.request  # solo para mirar en 127.0.0.1", ""), f.name)
        for f in (PROGRAMA / "web").glob("*.js"):
            self.assertNotIn("api.bitvavo.com", f.read_text(encoding="utf-8"), f.name)


@unittest.skipUnless((PROGRAMA / "en_github.py").exists(), "la versión de GitHub no va en el paquete del ordenador")
class VersionDeGitHub(unittest.TestCase):
    def test_el_movil_solo_pide_el_libro_y_las_velas(self):
        for f in (PROGRAMA / "movil").glob("*.js"):
            t = f.read_text(encoding="utf-8")
            self.assertIsNone(PROHIBIDO.search(t), f.name)
            self.assertIsNone(re.search(r"XMLHttpRequest|sendBeacon|EventSource|authorization|importScripts|\beval\b", t, re.I), f.name)
            if f.name != "conexion.js":
                self.assertIsNone(re.search(r"fetch|https?://", t), f.name)
        t = (PROGRAMA / "movil" / "conexion.js").read_text(encoding="utf-8")
        self.assertEqual(set(re.findall(r"https?://[\w.-]+", t)), {"https://github.com", "https://api.bitvavo.com"})
        self.assertEqual(len(re.findall(r"\bfetch\(", t)), 2)                      # lo publicado y los precios
        self.assertIn(r"PERMITIDAS = /^\/(BTC-EUR|ETH-EUR)\/(book|candles)$/", t)
        self.assertIn("if (!PERMITIDAS.test(ruta)) throw", t)
        self.assertIn("{ method: 'GET', credentials: 'omit'", t)
        self.assertNotRegex(t, r"method: '(?!GET')")

    def test_la_pagina_publicada_solo_puede_hablar_con_bitvavo(self):
        t = (CODIGO / "panel.py").read_text(encoding="utf-8")
        self.assertIn("connect-src 'self' https://api.bitvavo.com", t)
        self.assertIn("default-src 'none'", t)

    def test_en_github_solo_se_toca_este_repositorio(self):
        t = (PROGRAMA / "en_github.py").read_text(encoding="utf-8")
        self.assertIsNone(PROHIBIDO.search(t))
        self.assertEqual(set(re.findall(r"https?://[\w.-]+", t)), {"https://api.github.com"})
        self.assertEqual(len(re.findall(r"\burlopen\(", t)), 1)
        self.assertIn('f"{api.rstrip(\'/\')}/repos/{repo}"', t)

    def test_la_tarea_de_github_no_tiene_claves_ni_ejecuta_lo_que_le_escriban(self):
        f = PROGRAMA.parent / ".github" / "workflows" / "simulador.yml"
        if not f.exists():
            self.skipTest("esta copia no trae la tarea")
        t = f.read_text(encoding="utf-8")
        self.assertNotIn("secrets.", t)
        self.assertIn("github.event.issue.user.login == github.repository_owner", t)
        self.assertIsNone(re.search(r"event\.issue\.(title|body)|event\.comment|pull_request", t))
        self.assertEqual(re.findall(r"^\s+run: (.*)$", t, re.M), [
            "python3 -B -m unittest discover -s programa/pruebas", "python3 -B programa/en_github.py", "python3 -B programa/en_github.py reloj"])
        self.assertIn("if: ${{ !cancelled() && needs.revisar.result != 'skipped' }}", t)          # nadie de fuera pone en hora el reloj
        self.assertTrue(all(u.startswith("actions/") for u in re.findall(r"uses: (\S+)", t)))


class Limites(unittest.TestCase):
    def test_muy_por_debajo_de_mil_puntos(self):
        b = cliente(LIBRO)
        for _ in range(bitvavo.PUNTOS_POR_MINUTO):
            b.libro("BTC-EUR")
        with self.assertRaisesRegex(SinDatos, "Demasiadas consultas"):
            b.libro("BTC-EUR")
        self.assertLess(bitvavo.PUNTOS_POR_MINUTO, 1000)
        b.reloj.t += 61
        b.libro("BTC-EUR")

    def test_si_bitvavo_dice_basta_para_15_minutos(self):
        b = cliente(urllib.error.HTTPError("u", 429, "x", Message(), io.BytesIO()), LIBRO)
        with self.assertRaisesRegex(SinDatos, "15 minutos"):
            b.libro("BTC-EUR")
        for _ in range(5):
            with self.assertRaises(SinDatos):
                b.libro("BTC-EUR")
        self.assertEqual(len(b._abrir.peticiones), 1)
        b.reloj.t += 15 * 60 + 1
        b.libro("BTC-EUR")

    def test_se_frena_si_quedan_pocos_puntos(self):
        t = comun.T0
        b = cliente((LIBRO, {"bitvavo-ratelimit-remaining": "50", "bitvavo-ratelimit-resetat": str((t + 30) * 1000)}), LIBRO)
        b.libro("BTC-EUR")
        with self.assertRaises(SinDatos):
            b.libro("BTC-EUR")
        b.reloj.t += 32
        b.libro("BTC-EUR")


class DatosRaros(unittest.TestCase):
    def test_libros_en_los_que_no_se_puede_confiar(self):
        for malo in (b"", b"<html>", b"[]", b"{}", b'{"bids":[],"asks":[],"timestamp":1}',
                     LIBRO.replace(b'"45107"', b'"45000"'), LIBRO.replace(b'"45107"', b'"-1"'), LIBRO.replace(b'"45107"', b'"NaN"'),
                     LIBRO.replace(b'"45105","0.08"', b'"45200","0.08"'), LIBRO.replace(b',"timestamp":1798459200000000000', b"")):
            with self.assertRaises(SinDatos, msg=malo):
                cliente(malo).libro("BTC-EUR")

    def test_errores_de_red_en_lenguaje_normal(self):
        for e, texto in ((urllib.error.URLError("x"), "conexión a internet"), (TimeoutError(), "conexión a internet"),
                         (urllib.error.HTTPError("u", 503, "x", Message(), io.BytesIO()), "error"),
                         (urllib.error.HTTPError("u", 409, "x", Message(), io.BytesIO()), "cerrado"),
                         (urllib.error.HTTPError("u", 302, "x", Message(), io.BytesIO()), "error")):
            with self.assertRaisesRegex(SinDatos, texto):
                cliente(e).libro("BTC-EUR")

    def test_reloj_del_ordenador_equivocado(self):
        """Si el PC va una hora adelantado, se corrige con la hora de Bitvavo."""
        b = cliente((LIBRO, {"Date": "Mon, 28 Dec 2026 12:00:00 GMT"}))
        b.reloj.t += 3600
        l = b.libro("BTC-EUR")
        self.assertLess(abs(b.reloj.ahora() - l.momento), 2)


if __name__ == "__main__":
    unittest.main()

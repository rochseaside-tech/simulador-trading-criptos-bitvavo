"""La web del simulador. Solo escucha en 127.0.0.1: nadie más puede entrar, ni en tu misma wifi."""
import json
import os
import secrets
import threading
import traceback
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import VERSION, resumen, vista
from .acciones import NoExiste, hacer, leer_pedido
from .bitvavo import MERCADOS
from .carteras import ErrorUsuario

DIRECCION = "127.0.0.1"
NOMBRE = "simulador-criptos"
TIPOS = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".svg": "image/svg+xml", ".woff2": "font/woff2", ".png": "image/png", ".ico": "image/x-icon", ".txt": "text/plain; charset=utf-8"}
CABECERAS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                               "font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}
MAXIMO_PETICION = 20_000


class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"       # en Windows, reutilizar dejaría entrar a dos programas a la vez

    def __init__(self, motor, web: Path, puerto: int):
        self.motor, self.web = motor, web
        self.ficha = secrets.token_urlsafe(24)  # solo la página que servimos conoce esta clave de un solo uso
        self.marcha = secrets.token_hex(4)      # cambia en cada arranque, para que la página se recargue sola
        self.apagar = threading.Event()
        self.archivos = {"/" + f.relative_to(web).as_posix(): f for f in web.rglob("*") if f.is_file()}
        super().__init__((DIRECCION, puerto), Peticion)

    @property
    def url(self) -> str:
        return f"http://{DIRECCION}:{self.server_port}/"


class Peticion(BaseHTTPRequestHandler):
    server: Servidor
    server_version = "Simulador"
    sys_version = ""
    timeout = 30

    def log_message(self, *_):
        pass

    # ---------- respuestas ----------

    def _enviar(self, codigo: int, cuerpo: bytes, tipo: str, **extra):
        self.send_response(codigo)
        for k, v in CABECERAS.items():
            self.send_header(k, v)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        for k, v in extra.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(cuerpo)

    def _json(self, dato, codigo: int = 200):
        self._enviar(codigo, vista.en_json(dato), "application/json; charset=utf-8")

    def _de_casa(self) -> bool:
        """Rechaza páginas de internet que intenten hablar con el simulador a través de tu navegador."""
        puerto = self.server.server_port
        if self.headers.get("Host") not in (f"127.0.0.1:{puerto}", f"localhost:{puerto}"):
            return False
        origen = self.headers.get("Origin")
        return origen is None or origen in (f"http://127.0.0.1:{puerto}", f"http://localhost:{puerto}")

    def _atender(self, hacer):
        try:
            if not self._de_casa():
                return self._json({"error": "Esta web solo se abre desde tu ordenador."}, 403)
            hacer()
        except ErrorUsuario as e:
            self._json({"error": str(e)}, 400)
        except (ConnectionError, TimeoutError):
            pass
        except Exception:
            self.server.motor._registrar_error()
            traceback_corto = traceback.format_exc(limit=1).strip().splitlines()[-1]
            try:
                self._json({"error": f"Algo ha fallado dentro del simulador ({traceback_corto[:120]}). Está apuntado en datos/errores.txt."}, 500)
            except OSError:
                pass

    # ---------- GET ----------

    def do_GET(self):
        self._atender(self._get)

    do_HEAD = do_GET

    def _get(self):
        u = urlsplit(self.path)
        m, q = self.server.motor, {k: v[0] for k, v in parse_qs(u.query).items()}
        hoy = datetime.now().strftime("%Y-%m-%d")
        if u.path == "/api/hola":
            return self._json({"programa": NOMBRE, "version": VERSION})
        if u.path == "/api/estado":
            return self._json({**vista.estado(m), "marcha": self.server.marcha})
        if u.path == "/api/comparativa":
            return self._json(vista.comparativa(m))
        if u.path == "/api/historico":
            return self._json(vista.prueba_historica(m))
        if u.path == "/api/diario":
            return self._json(vista.diario(m))
        if u.path == "/api/resumen":
            return self._json({"texto": resumen.semanal(m)})
        if u.path == "/api/velas":
            if q.get("mercado") not in MERCADOS or q.get("rango") not in m.RANGOS:
                raise ErrorUsuario("Ese gráfico no existe.")
            return self._json([[v.inicio, v.apertura, v.maximo, v.minimo, v.cierre] for v in m.grafico(q["mercado"], q["rango"])])
        if u.path == "/api/csv/operaciones":
            return self._enviar(200, resumen.csv_operaciones(m), "text/csv; charset=utf-8",
                                Content_Disposition=f'attachment; filename="operaciones-{hoy}.csv"')
        if u.path == "/api/csv/evolucion":
            return self._enviar(200, resumen.csv_evolucion(m), "text/csv; charset=utf-8",
                                Content_Disposition=f'attachment; filename="evolucion-{hoy}.csv"')
        ruta = "/index.html" if u.path == "/" else u.path
        archivo = self.server.archivos.get(ruta)
        if not archivo:
            return self._json({"error": "No existe."}, 404)
        cuerpo = archivo.read_bytes()
        if ruta == "/index.html":
            cuerpo = cuerpo.replace(b"{{FICHA}}", self.server.ficha.encode()).replace(b"{{VERSION}}", VERSION.encode())
        self._enviar(200, cuerpo, TIPOS.get(archivo.suffix, "application/octet-stream"))

    # ---------- POST ----------

    def do_POST(self):
        self._atender(self._post)

    def _post(self):
        largo = self.headers.get("Content-Length") or "0"
        largo = int(largo) if largo.isascii() and largo.isdigit() else MAXIMO_PETICION + 1
        if largo > MAXIMO_PETICION:
            self.close_connection = True
            return self._json({"error": "Demasiado texto."}, 413)
        crudo = self.rfile.read(largo)
        if not secrets.compare_digest(self.headers.get("X-Ficha", ""), self.server.ficha):
            return self._json({"error": "La página se ha quedado antigua. Recárgala."}, 403)
        try:
            d = json.loads(crudo or b"{}")
            assert isinstance(d, dict)
        except (ValueError, AssertionError):
            return self._json({"error": "No se entiende la petición."}, 400)
        m, ruta = self.server.motor, urlsplit(self.path).path

        if ruta == "/api/previa":
            return self._json(m.previa(leer_pedido(d)))
        if ruta == "/api/apagar":
            self._json({"ok": True})
            self.server.apagar.set()
            return
        try:
            self._json(hacer(m, ruta[len("/api/"):] if ruta.startswith("/api/") else "", d) or {"ok": True})
        except NoExiste:
            self._json({"error": "No existe."}, 404)

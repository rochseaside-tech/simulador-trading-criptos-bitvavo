"""Una vuelta del simulador en los ordenadores de GitHub, sin que haga falta ningún aparato encendido.

Cada pocos minutos: trae las carteras, mira los precios públicos de Bitvavo, hace trabajar a las carteras ficticias,
cumple lo que hayas enviado desde el móvil, lo guarda todo y deja preparado el panel para publicarlo. Diez minutos después,
el reloj (`en_github.py reloj`) pide la revisión siguiente.

LÍMITES, A PROPÓSITO:
  - Con Bitvavo solo habla `simulador/bitvavo.py`: consultas públicas, sin claves y sin forma de enviar órdenes.
  - Con GitHub solo se habla de este repositorio: leer tus peticiones, contestarlas, avisarte y guardar las carteras. El permiso
    lo da GitHub en cada vuelta y caduca al terminar.
  - Solo se cumplen las peticiones de la persona dueña del repositorio, aunque cualquiera pueda verlo.
"""
from __future__ import annotations
import base64
import contextlib
import http.client
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import tarfile
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

PROGRAMA = Path(__file__).resolve().parent
BASE = PROGRAMA.parent
sys.path.insert(0, str(PROGRAMA))

from simulador import acciones, base_datos, carteras as ct, panel, resumen, vista          # noqa: E402
from simulador.base_datos import copia_diaria, guardar_ajuste, leer_ajuste, transaccion     # noqa: E402
from simulador.bitvavo import MERCADOS, Bitvavo                                              # noqa: E402
from simulador.carteras import ErrorUsuario                                                  # noqa: E402
from simulador.dinero import D, cantidad_es, euros, precio_es                                # noqa: E402
from simulador.motor import Motor, fecha                                                     # noqa: E402

RAMA = "carteras"                       # aquí se guardan, aparte del programa
CADUCA = 3600                           # una orden que llega más tarde ya no refleja lo que querías
MAXIMO_PETICION = 20_000
TABLON = "Avisos del simulador"
TAREA = "simulador.yml"                 # la tarea de GitHub que el reloj vuelve a pedir
ESPERA_MINIMA = 4 * 60                  # si el reloj suena antes, es que nadie le ha puesto el temporizador
ROBOT = {"NAME": "github-actions[bot]", "EMAIL": "41898282+github-actions[bot]@users.noreply.github.com"}


def di(texto: str):
    print(texto, flush=True)


# ---------- guardar las carteras ----------

class Almacen:
    """Las carteras viven en una rama propia. Cada vez se cambia la foto anterior por la nueva, para que no crezca sin fin.

    Los precios antiguos pesan veinte veces más que las carteras y solo cambian cada cuatro horas: van en un archivo aparte,
    así cada vuelta envía a GitHub lo justo.
    """

    def __init__(self, repositorio: Path, carpeta: Path):
        self.repositorio, self.carpeta, self.anterior = repositorio, carpeta, ""

    def _git(self, *orden, texto: bool = True, **entorno):
        r = subprocess.run(["git", *orden], cwd=self.repositorio, capture_output=True, env={**os.environ, **entorno}, timeout=120)
        if r.returncode:
            raise RuntimeError(f"git {orden[0]}: {r.stderr.decode(errors='replace').strip()[-400:]}")
        return r.stdout.decode().strip() if texto else r.stdout

    def traer(self) -> bool:
        """Si no se pueden leer, se para todo: empezar de cero por un fallo de conexión borraría tus carteras."""
        self.carpeta.mkdir(parents=True, exist_ok=True)
        self.anterior = self._git("ls-remote", "origin", f"refs/heads/{RAMA}").split("\t")[0]
        if not self.anterior:
            return False
        self._git("fetch", "--quiet", "--depth=1", "origin", self.anterior)
        with tarfile.open(fileobj=io.BytesIO(self._git("archive", "--format=tar", self.anterior, texto=False))) as t:
            t.extractall(self.carpeta, filter="data") if hasattr(tarfile, "data_filter") else t.extractall(self.carpeta)
        if not (self.carpeta / "simulador.db").exists():
            raise RuntimeError("La rama de las carteras existe, pero le falta simulador.db")
        with self._con_velas() as bd:
            bd.execute("INSERT OR IGNORE INTO main.velas SELECT * FROM aparte.velas")
            if not bd.execute("SELECT 1 FROM main.velas LIMIT 1").fetchone():        # se han perdido: que los vuelva a descargar
                bd.execute("DELETE FROM ajustes WHERE clave = 'historico_completo'")
        return True

    @contextlib.contextmanager
    def _con_velas(self):
        bd = sqlite3.connect(str(self.carpeta / "simulador.db"), isolation_level=None)
        try:
            bd.execute("ATTACH ? AS aparte", (str(self.carpeta / "velas.db"),))
            tabla = bd.execute("SELECT sql FROM main.sqlite_master WHERE name = 'velas'").fetchone()[0]
            bd.execute(tabla.replace("CREATE TABLE velas", "CREATE TABLE IF NOT EXISTS aparte.velas"))
            yield bd
        finally:
            bd.close()

    def guardar(self, mensaje: str, dia: str):
        with self._con_velas() as bd:
            bd.execute("INSERT OR REPLACE INTO aparte.velas SELECT * FROM main.velas EXCEPT SELECT * FROM aparte.velas")
            bd.execute("DELETE FROM main.velas")
            bd.execute("VACUUM main")
            copia_diaria(bd, self.carpeta / "copias", dia)
        indice = self.repositorio / ".git" / "indice-carteras"
        indice.unlink(missing_ok=True)
        aparte = {"GIT_INDEX_FILE": str(indice), "GIT_WORK_TREE": str(self.carpeta)}
        self._git("add", "--all", "--force", ".", **aparte)
        quien = {f"GIT_{papel}_{k}": v for papel in ("AUTHOR", "COMMITTER") for k, v in ROBOT.items()}
        foto = self._git("commit-tree", self._git("write-tree", **aparte), "-m", mensaje, **quien)
        # solo sustituye la foto que trajimos: si alguien ha guardado otra mientras tanto, falla en vez de pisarla
        self._git("push", "--quiet", f"--force-with-lease=refs/heads/{RAMA}:{self.anterior}", "origin", f"{foto}:refs/heads/{RAMA}")
        self.anterior = foto


# ---------- hablar con GitHub ----------

class GitHub:
    esperas = (2, 6)                    # segundos antes de volver a intentarlo, si GitHub tropieza

    def __init__(self, api: str, repo: str, permiso: str):
        self.raiz, self.repo, self._permiso = f"{api.rstrip('/')}/repos/{repo}", repo, permiso
        self.duena = repo.split("/")[0]

    def _pedir(self, metodo: str, ruta: str, cuerpo: dict | None = None):
        p = urllib.request.Request(self.raiz + ruta, method=metodo, data=None if cuerpo is None else json.dumps(cuerpo).encode(), headers={
            "Authorization": f"Bearer {self._permiso}", "Accept": "application/vnd.github+json", "User-Agent": "simulador-criptos",
            "Content-Type": "application/json"})
        for espera in (*self.esperas, None):
            try:
                with urllib.request.urlopen(p, timeout=20) as r:
                    return json.loads(r.read() or b"null")
            except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
                if espera is None or getattr(e, "code", 500) < 500:      # un «no» de GitHub no cambia por insistir
                    raise
                time.sleep(espera)

    def _abiertas(self, autor: str) -> list:
        lista = self._pedir("GET", "/issues?" + urllib.parse.urlencode(
            {"state": "open", "creator": autor, "sort": "created", "direction": "asc", "per_page": 100}))
        return [i for i in lista if "pull_request" not in i]

    def peticiones(self) -> list:
        """Lo que has enviado desde el móvil y aún no está contestado, por orden de llegada. Lo de otras personas no cuenta."""
        return [i for i in self._abiertas(self.duena) if i["user"]["login"].lower() == self.duena.lower()]

    def contestar(self, numero: int, texto: str, bien: bool):
        self._pedir("POST", f"/issues/{numero}/comments", {"body": texto})
        self._pedir("PATCH", f"/issues/{numero}", {"state": "closed", "state_reason": "completed" if bien else "not_planned"})

    def avisar(self, texto: str):
        """Escribe en el tablón de avisos, nombrándote para que GitHub te lo notifique."""
        tablon = next((i for i in self._abiertas(ROBOT["NAME"]) if i["title"] == TABLON), None) or self._pedir("POST", "/issues", {
            "title": TABLON, "body": "Aquí te escribe el simulador cuando pasa algo que te interesa: una de tus órdenes se hace, el precio "
                                     "llega a una de tus salidas o el bot compra, vende o se pausa. Todo con dinero ficticio.\n\n"
                                     "Si no quieres más avisos, pulsa «Unsubscribe» en esta página."})
        self._pedir("POST", f"/issues/{tablon['number']}/comments", {"body": f"@{self.duena} {texto}"})

    def revision(self, numero: int) -> dict:
        return self._pedir("GET", f"/actions/runs/{numero}")

    def revisiones(self) -> list:
        """Las cien últimas, de la más nueva a la más antigua."""
        return self._pedir("GET", f"/actions/workflows/{TAREA}/runs?per_page=100")["workflow_runs"]

    def pedir_otra(self, rama: str):
        self._pedir("POST", f"/actions/workflows/{TAREA}/dispatches", {"ref": rama})

    def guardar_texto(self, ruta: str, texto: str, mensaje: str):
        self._pedir("PUT", f"/contents/{ruta}", {"message": mensaje, "content": base64.b64encode(texto.encode()).decode()})


# ---------- cumplir lo que envías desde el móvil ----------

def _leer(issue: dict) -> dict | None:
    """La petición va en un trozo de texto con formato, dentro del mensaje. Si no lo hay, no es para el simulador."""
    m = re.search(r"```json\s*(\{.*\})\s*```", (issue.get("body") or "")[:MAXIMO_PETICION], re.S)
    try:
        d = json.loads(m[1]) if m else None
    except ValueError:
        return None
    return d if isinstance(d, dict) and isinstance(d.get("que"), str) else None


def _contado(r: dict) -> str:
    compra, moneda = r["lado"] == "compra", ct.MONEDA[r["mercado"]]
    precio = precio_es(D(r["precio_medio"]).quantize(D("0.01")))
    if not r["al_momento"]:
        return (f"Orden puesta. Se hará si {ct.NOMBRE[r['mercado']]} {'baja' if compra else 'sube'} a {precio_es(D(r['precio']))}"
                + (f"; mientras, quedan apartados {euros(r['total'])}." if compra else "."))
    t = f"{'Compra hecha' if compra else 'Venta hecha'}: {cantidad_es(r['cantidad'], moneda)} a {precio}. " \
        f"{'Has pagado' if compra else 'Te quedan'} {euros(r['total'])}, con {euros(r['comision'])} de comisión."
    return t + (" Una parte se queda esperando a tu precio." if r["en_espera"] else "")


HECHO = {"cancelar": "Orden cancelada.", "aprendido": "Nota guardada en tu Diario.", "bot/reanudar": "Bot en marcha otra vez.",
         "bot/regla": "Regla cambiada. El bot empieza de cero y la cartera anterior queda guardada.",
         "empezar-de-nuevo": "Simulación nueva en marcha. La anterior queda guardada."}


class Repetida(ErrorUsuario):
    """La misma petición, enviada dos veces desde el móvil."""


def atender(motor: Motor, issues: list) -> list:
    """Cumple cada petición una sola vez y devuelve [(número, respuesta, ¿bien?)]."""
    bd, salida = motor.bd, []
    for i in issues:
        n, d = i["number"], _leer(i)
        if d is None:
            continue
        ya = bd.execute("SELECT ok, texto FROM pedidos WHERE numero = ?", (n,)).fetchone()
        if ya:                                   # se hizo en una vuelta anterior, pero no se llegó a contestar
            salida.append((n, ya["texto"], bool(ya["ok"])))
            continue
        que, ref, r, bien = d["que"], str(d.get("ref") or "")[:40], None, False
        tarda = motor.reloj.ahora() - datetime.strptime(i["created_at"], "%Y-%m-%dT%H:%M:%S%z").timestamp()
        try:
            with transaccion(bd):
                if ref and bd.execute("SELECT 1 FROM pedidos WHERE ref = ?", (ref,)).fetchone():
                    raise Repetida("Esto ya me había llegado, así que no lo repito.")
                if que == "orden" and tarda > CADUCA:
                    raise ErrorUsuario("Tu orden ha tardado más de una hora en llegar, así que no la he hecho. Si sigues queriendo, envíala otra vez.")
                if que not in HECHO and que != "orden":
                    raise ErrorUsuario("No sé hacer lo que pide este mensaje.")
                r = acciones.hacer(motor, que, d)
            texto, bien = (_contado(r) if r else HECHO[que]), True
        except Repetida as e:
            texto, ref = str(e), ""              # en el panel manda la respuesta de la primera
        except ErrorUsuario as e:
            texto = str(e)
        except Exception:                        # una petición rara no puede dejar el simulador atascado
            motor._registrar_error()
            texto = "Algo ha fallado dentro del simulador y no se ha hecho nada. Está apuntado en la rama «carteras», en errores.txt."
        bd.execute("INSERT INTO pedidos (numero, ref, momento, que, ok, texto, resultado) VALUES (?,?,?,?,?,?,?)",
                   (n, ref, int(motor.reloj.ahora()), que[:40], int(bien), texto, vista.en_json(r).decode() if r else None))
        di(f"Petición {n} ({que[:40]}): {texto}")
        salida.append((n, texto, bien))
    return salida


# ---------- avisos y resumen de la semana ----------

def novedades(motor: Motor) -> list:
    """Avisos que merecen una notificación y no se han enviado. Lo rutinario se queda en el panel."""
    bd = motor.bd
    hasta = int(leer_ajuste(bd, "notificado", "-1"))
    ultimo = bd.execute("SELECT COALESCE(MAX(id), 0) n FROM avisos").fetchone()["n"]
    guardar_ajuste(bd, "notificado", ultimo)
    if hasta < 0:
        return []
    return [a["texto"] for a in bd.execute(
        "SELECT a.texto FROM avisos a LEFT JOIN carteras c ON c.id = a.cartera WHERE a.id > ? AND (a.nivel <> 'info' OR c.tipo IN ('manual','bot','rapido')) "
        "ORDER BY a.id", (hasta,))]


def resumen_pendiente(motor: Motor) -> tuple | None:
    """Los lunes, el resumen de la semana. Además mantiene vivo el repositorio: GitHub para las tareas tras 60 días sin cambios."""
    hoy = datetime.fromtimestamp(motor.reloj.ahora())
    semana = "{0}-{1:02d}".format(*hoy.isocalendar()[:2])
    antes = leer_ajuste(motor.bd, "semana_resumida")
    guardar_ajuste(motor.bd, "semana_resumida", semana)
    return (f"resumenes/{hoy:%Y-%m-%d}.txt", resumen.semanal(motor, leido=False)) if antes and antes != semana else None


def sin_estropear_nada(hacer, *a):
    """Contestar o avisar puede fallar sin que importe: las carteras ya están guardadas y todo sale también en el panel."""
    try:
        hacer(*a)
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError, KeyError) as e:
        di(f"::warning::GitHub no ha respondido ({type(e).__name__} {getattr(e, 'code', '')}).")


# ---------- la vuelta ----------

def con_precios(motor: Motor, intentos: int = 4, espera: float = 8) -> bool:
    """Un fallo suelto de conexión no debe contar como quedarse sin precios."""
    for i in range(intentos):
        motor._leer_precios()
        if not any(motor.motivo_sin_datos(m) for m in MERCADOS):
            return True
        if i < intentos - 1:
            time.sleep(espera)
    return False


def vuelta(gh: GitHub, almacen: Almacen, fuente, config: Path, sitio: Path, espera: float = 8):
    almacen.traer()
    bd = base_datos.abrir(almacen.carpeta / "simulador.db")
    try:
        motor = Motor(bd, fuente, config, almacen.carpeta, por_ratos=True)
        hay = con_precios(motor, espera=espera)
        motor.paso()
        if hay and not motor.empezado:
            motor.empezar()
        respuestas = atender(motor, gh.peticiones()) if motor.empezado else []
        avisos, semanal = (novedades(motor), resumen_pendiente(motor)) if motor.empezado else ([], None)
        panel.preparar(motor, PROGRAMA, sitio, gh.repo)
        di("; ".join(f"{c['nombre']}: {euros(vista._valor(motor, c)[0])}" for c in ct.vivas(bd)) or "Aún sin empezar: faltan los precios.")
        ahora = motor.reloj.ahora()
    finally:
        bd.close()
    momento = fecha(ahora)
    almacen.guardar(f"Carteras a las {momento[-5:]} del {momento[:10]}", f"{datetime.fromtimestamp(ahora):%Y-%m-%d}")   # antes de contestar, para no repetir nunca una orden
    for r in respuestas:
        sin_estropear_nada(gh.contestar, *r)
    if avisos:
        sin_estropear_nada(gh.avisar, "\n\n".join(avisos))
    if semanal:
        sin_estropear_nada(gh.guardar_texto, *semanal, f"Resumen semanal del {momento[:10]}")


# ---------- el reloj ----------

def por_que_no(esta: dict, todas: list, ahora: float) -> str | None:
    """Nada si toca pedir otra revisión. Si no, el motivo.

    Solo sigue la revisión más nueva. Si siguieran todas, cada orden enviada desde el móvil añadiría un reloj más, sin fin.
    """
    if ahora - datetime.strptime(esta["run_started_at"], "%Y-%m-%dT%H:%M:%S%z").timestamp() < ESPERA_MINIMA:
        return "Falta el temporizador. Ponlo una sola vez: en Settings, Environments, «reloj», marca «Wait timer», escribe 10 y guarda."
    # las saltadas son peticiones de otras personas, que no se atienden: no deben parar el reloj
    if any(r["run_number"] > esta["run_number"] and r["conclusion"] not in ("skipped", "cancelled", "startup_failure") for r in todas):
        return "Ya hay una revisión más nueva, y su reloj es el que cuenta."
    return None


def reloj(gh: GitHub, numero: int, rama: str, ahora=time.time) -> int:
    no = por_que_no(gh.revision(numero), gh.revisiones(), ahora())
    if no:
        di(f"::notice::{no}")
        return 0
    try:
        gh.pedir_otra(rama)
    except urllib.error.HTTPError as e:
        if e.code != 422:
            raise                       # que GitHub avise por correo: el reloj se ha parado
        di("::warning::La tarea está desactivada, así que no se pide otra revisión.")
        return 0
    di("Pedida la siguiente revisión.")
    return 0


def main() -> int:
    salidas = os.environ.get("GITHUB_OUTPUT")
    if sys.argv[1:] == ["reloj"]:
        gh = GitHub(os.environ.get("GITHUB_API_URL", "https://api.github.com"), os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"])
        gh.esperas = (5, 20, 60, 90)    # con calma: si esto falla, no hay siguiente revisión
        return reloj(gh, int(os.environ["GITHUB_RUN_ID"]), os.environ["GITHUB_REF_NAME"])
    try:
        gh = GitHub(os.environ.get("GITHUB_API_URL", "https://api.github.com"), os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"])
        vuelta(gh, Almacen(BASE, BASE / "estado"), Bitvavo(), BASE / "configuracion.txt", BASE / "sitio")
    except Exception as e:
        traceback.print_exc()
        di(f"::error::Esta revisión no se ha podido hacer: {e}")
        # GitHub manda un correo por cada vuelta fallida. Con uno al día basta: el panel ya avisa de que no se actualiza.
        ahora = datetime.now()
        return 1 if ahora.hour == 9 and ahora.minute < 15 else 0
    if salidas:
        with open(salidas, "a", encoding="utf-8") as f:
            f.write("publicar=si\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

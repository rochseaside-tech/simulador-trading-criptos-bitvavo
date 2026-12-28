"""Pone en marcha el simulador y abre la web en tu ordenador."""
from __future__ import annotations
import json
import os
import sqlite3
import sys
import time
import webbrowser
from pathlib import Path

PROGRAMA = Path(__file__).resolve().parent
BASE = PROGRAMA.parent
sys.path.insert(0, str(PROGRAMA))

from simulador import VERSION, base_datos, configuracion          # noqa: E402
from simulador.bitvavo import Bitvavo                              # noqa: E402
from simulador.motor import Motor                                  # noqa: E402
from simulador.servidor import Servidor                            # noqa: E402

DATOS = Path(os.environ.get("SIMULADOR_DATOS") or BASE / "datos")
CONFIG = Path(os.environ.get("SIMULADOR_CONFIG") or BASE / "configuracion.txt")


def di(texto: str = ""):
    try:
        print(texto, flush=True)
    except (OSError, UnicodeError):
        pass


def esperar_y_salir(mensaje: str, codigo: int = 3):      # con 3, ARRANCAR.bat sabe que la explicación ya se ha dado
    di()
    di(mensaje)
    di()
    if sys.stdin and sys.stdin.isatty():
        try:
            input("Pulsa Intro para cerrar esta ventana.")
        except (EOFError, KeyboardInterrupt):
            pass
    sys.exit(codigo)


def no_congelar_ventana():
    """En Windows, un clic dentro de la ventana negra congela el programa. Esto lo evita."""
    if os.name != "nt":
        return
    try:
        import ctypes
        k = ctypes.windll.kernel32
        entrada, modo = k.GetStdHandle(-10), ctypes.c_uint32()
        if k.GetConsoleMode(entrada, ctypes.byref(modo)):
            k.SetConsoleMode(entrada, (modo.value & ~0x0040) | 0x0080)
        k.SetConsoleTitleW(f"Simulador de criptos v{VERSION} - no cierres esta ventana")
    except Exception:
        pass


class UnaSolaVez:
    """Impide abrir dos simuladores a la vez con las mismas carteras."""

    def __init__(self, carpeta: Path):
        self.ruta = carpeta / "en_marcha.lock"
        self.puerto = carpeta / "en_marcha.json"
        self.archivo = None

    def tomar(self) -> bool:
        self.archivo = open(self.ruta, "a+")
        try:
            if os.name == "nt":
                import msvcrt
                self.archivo.seek(0)
                msvcrt.locking(self.archivo.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.archivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            self.archivo.close()
            return False

    def url_del_otro(self) -> str | None:
        try:
            return json.loads(self.puerto.read_text())["url"]
        except (OSError, ValueError, KeyError):
            return None

    def esperar(self, limite: float = 40) -> str | None:
        """Nada cuando llega el turno, o la dirección del que ya está en marcha. Si el otro se está cerrando, se le espera."""
        fin = time.monotonic() + limite
        while not self.tomar():
            url = self.url_del_otro()
            if url or time.monotonic() > fin:
                return url or "la otra ventana"
            time.sleep(0.3)
        return None

    def soltar(self):
        """Lo primero al cerrar: así nadie se va a una página que está a punto de desaparecer."""
        self.puerto.unlink(missing_ok=True)


def abrir_navegador(url: str):
    if os.environ.get("SIMULADOR_SIN_NAVEGADOR"):
        return
    try:
        webbrowser.open(url)
    except Exception:
        pass


def main():
    no_congelar_ventana()
    di(f"Simulador de criptos v{VERSION}")
    di("Dinero ficticio con precios reales. No puede tocar tu cuenta de Bitvavo.")
    di()
    try:
        DATOS.mkdir(parents=True, exist_ok=True)
        prueba = DATOS / "prueba.tmp"
        prueba.write_text("ok")
        prueba.unlink()
    except OSError:
        esperar_y_salir("No puedo guardar datos en esta carpeta. Muévela a Documentos o al Escritorio y vuelve a abrir ARRANCAR.")

    turno = UnaSolaVez(DATOS)
    otro = turno.esperar()
    if otro:
        if otro.startswith("http"):
            abrir_navegador(otro)
        di(f"El simulador ya estaba abierto. Lo tienes en {otro}")
        time.sleep(4)
        return

    try:
        bd = base_datos.abrir(DATOS / "simulador.db")
        if bd.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("dañada")
    except sqlite3.DatabaseError:
        esperar_y_salir("El archivo de tus carteras (datos/simulador.db) está dañado.\n"
                        "Tienes copias de los últimos días en datos/copias: renombra la más reciente a simulador.db y ponla en datos.")

    motor = Motor(bd, Bitvavo(), CONFIG, DATOS)
    if motor.error_config:
        di("AVISO: " + motor.error_config)
    servidor = None
    for puerto in range(motor.config.puerto, motor.config.puerto + 20):
        try:
            servidor = Servidor(motor, PROGRAMA / "web", puerto)
            break
        except OSError:
            continue
    if servidor is None:
        esperar_y_salir("No encuentro un puerto libre. Reinicia el ordenador y prueba otra vez.")

    import threading
    threading.Thread(target=servidor.serve_forever, name="web", daemon=True).start()
    turno.puerto.write_text(json.dumps({"url": servidor.url}))
    motor.arrancar()

    di(f"En marcha. Si no se abre solo, escribe esto en tu navegador:  {servidor.url}")
    di()
    di("Deja esta ventana abierta: mientras esté abierta, el simulador vigila los precios.")
    di("Para pararlo, pulsa «Apagar» dentro de la web o cierra esta ventana. No se pierde nada.")
    if motor.config.abrir_navegador:
        abrir_navegador(servidor.url)

    try:
        while not servidor.apagar.wait(0.5):
            pass
    except KeyboardInterrupt:
        pass
    di()
    di("Parando y guardando...")
    turno.soltar()
    motor.parar()
    servidor.shutdown()
    bd.close()
    di("Parado. Ya puedes cerrar esta ventana.")


if __name__ == "__main__":
    main()

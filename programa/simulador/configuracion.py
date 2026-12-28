"""Lee configuracion.txt. Si algo está mal escrito, avisa y sigue con lo anterior."""
import configparser
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from .dinero import CIEN, D, leer_numero

PLANTILLA = """\
; ============================================================
;  CONFIGURACIÓN DEL SIMULADOR
;
;  Cambia solo lo que hay detrás del signo =
;  Guarda el archivo y ya está: el simulador lo nota solo.
;  Las operaciones que ya hiciste conservan su comisión.
; ============================================================

[comisiones]
; Lo que cobra Bitvavo por comprar o vender al momento, en %
orden_de_mercado = 0,25

; Lo que cobra Bitvavo si pones tu precio y esperas, en %
orden_limitada = 0,15

[programa]
; ¿Abrir el navegador al arrancar? Escribe si o no
abrir_navegador = si

; Solo hay que tocarlo si otro programa ya usa este número
puerto = 8790
"""


@dataclass(frozen=True)
class Configuracion:
    comision_mercado: Decimal = D("0.0025")     # en tanto por uno
    comision_limitada: Decimal = D("0.0015")
    abrir_navegador: bool = True
    puerto: int = 8790


class ErrorConfiguracion(Exception):
    pass


def _leer_texto(ruta: Path) -> str:
    crudo = ruta.read_bytes()
    for cod in ("utf-8-sig", "cp1252"):
        try:
            return crudo.decode(cod)
        except UnicodeDecodeError:
            continue
    raise ErrorConfiguracion("No puedo leer configuracion.txt.")


def _comision(cp, clave: str) -> Decimal:
    crudo = cp.get("comisiones", clave)
    try:
        v = leer_numero(crudo)
    except ValueError:
        raise ErrorConfiguracion(f"En configuracion.txt, «{clave}» debe ser un número y pone «{crudo}».")
    if not (0 <= v <= 5):
        raise ErrorConfiguracion(f"En configuracion.txt, «{clave}» es un porcentaje, entre 0 y 5, y pone «{crudo}».")
    return v / CIEN


def cargar(ruta: Path) -> Configuracion:
    if not ruta.exists():
        ruta.write_bytes(PLANTILLA.replace("\n", "\r\n").encode("utf-8"))      # con saltos de línea de Windows
    cp = configparser.ConfigParser(interpolation=None)
    try:
        cp.read_string(_leer_texto(ruta))
        abrir = cp.get("programa", "abrir_navegador", fallback="si").strip().lower() not in ("no", "n", "0", "false")
        try:
            puerto = int(cp.get("programa", "puerto", fallback="8790"))
        except ValueError:
            raise ErrorConfiguracion("En configuracion.txt, «puerto» debe ser un número entero.")
        if not (1024 <= puerto <= 65000):
            raise ErrorConfiguracion("En configuracion.txt, «puerto» debe estar entre 1024 y 65000.")
        return Configuracion(_comision(cp, "orden_de_mercado"), _comision(cp, "orden_limitada"), abrir, puerto)
    except configparser.Error:
        raise ErrorConfiguracion("configuracion.txt no se entiende. Bórralo y se creará uno nuevo con los valores normales.")

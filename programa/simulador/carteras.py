"""Las cuentas de cada cartera: saldos, compras, ventas y valor."""
from __future__ import annotations
import json
from decimal import Decimal

from . import libro as cruce
from .base_datos import transaccion
from .bitvavo import SinDatos
from .dinero import CERO, D, UNO, cent, texto
from .estrategia import Regla

INICIAL = D("300")
MONEDA = {"BTC-EUR": "BTC", "ETH-EUR": "ETH"}
NOMBRE = {"BTC-EUR": "Bitcoin", "ETH-EUR": "Ethereum"}
MERCADO = {v: k for k, v in MONEDA.items()}
TIPOS = ("manual", "mantener", "periodica", "bot", "rapido")
BOTS = ("bot", "rapido")
NOMBRES = {
    "manual": "Tu cartera",
    "mantener": "Comprar y no tocar",
    "periodica": "Compra periódica",
    "bot": "Bot de tendencia",
    "rapido": "Bot rápido",
}


class ErrorUsuario(Exception):
    """Algo que la persona puede arreglar. El texto se enseña tal cual."""


def crear(bd, ronda: int, tipo: str, ahora: float, datos: dict | None = None, regla: Regla | None = None) -> int:
    c = bd.execute(
        "INSERT INTO carteras (ronda, tipo, nombre, creada, inicial, euros, maximo, regla, datos) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (ronda, tipo, NOMBRES[tipo], int(ahora), INICIAL, INICIAL, INICIAL,
         regla.a_json() if regla else None, json.dumps(datos or {})))
    return c.lastrowid


def una(bd, cid: int):
    f = bd.execute("SELECT * FROM carteras WHERE id = ?", (cid,)).fetchone()
    if not f:
        raise ErrorUsuario("Esa cartera no existe.")
    return f


def vivas(bd) -> list:
    """Las carteras en marcha, en su orden de siempre."""
    f = bd.execute("SELECT * FROM carteras WHERE estado <> 'archivada'").fetchall()
    return sorted(f, key=lambda c: TIPOS.index(c["tipo"]))


def viva(bd, tipo: str):
    return bd.execute("SELECT * FROM carteras WHERE tipo = ? AND estado <> 'archivada'", (tipo,)).fetchone()


def datos(cartera) -> dict:
    return json.loads(cartera["datos"])


def guardar_datos(bd, cid: int, d: dict) -> None:
    bd.execute("UPDATE carteras SET datos = ? WHERE id = ?", (json.dumps(d), cid))


# ---------- saldos ----------

def saldo(bd, cid: int, moneda: str) -> tuple[Decimal, Decimal]:
    """(cantidad, lo que costó en euros)"""
    f = bd.execute("SELECT cantidad, coste FROM saldos WHERE cartera = ? AND moneda = ?", (cid, moneda)).fetchone()
    return (D(f["cantidad"]), D(f["coste"])) if f else (CERO, CERO)


def saldos(bd, cid: int) -> dict:
    return {f["moneda"]: (D(f["cantidad"]), D(f["coste"]))
            for f in bd.execute("SELECT * FROM saldos WHERE cartera = ? ORDER BY moneda", (cid,)) if D(f["cantidad"]) > 0}


def euros(bd, cid: int) -> Decimal:
    return D(una(bd, cid)["euros"])


def _reservado(bd, cid: int, lado: str, mercado: str | None = None) -> Decimal:
    q = "SELECT reservado FROM ordenes WHERE cartera = ? AND estado = 'abierta' AND lado = ?"
    p = [cid, lado]
    if mercado:
        q += " AND mercado = ?"
        p.append(mercado)
    return sum((D(f["reservado"]) for f in bd.execute(q, p)), CERO)


def euros_libres(bd, cid: int) -> Decimal:
    """Euros que no están apartados para una orden que espera."""
    return euros(bd, cid) - _reservado(bd, cid, "compra")


def moneda_libre(bd, cid: int, mercado: str) -> Decimal:
    return saldo(bd, cid, MONEDA[mercado])[0] - _reservado(bd, cid, "venta", mercado)


def saldos_en(bd, cid: int, momento: float) -> tuple[Decimal, dict]:
    """Euros y monedas que había en un momento pasado, rehechos a partir de las operaciones."""
    e, m = D(una(bd, cid)["inicial"]), {}
    for o in bd.execute("SELECT * FROM operaciones WHERE cartera = ? AND momento <= ? ORDER BY id", (cid, momento)):
        signo = 1 if o["lado"] == "compra" else -1
        e -= signo * D(o["total"])
        m[o["mercado"]] = m.get(o["mercado"], CERO) + signo * D(o["cantidad"])
    return e, {k: v for k, v in m.items() if v > 0}


# ---------- apuntar compras y ventas ----------

def _apuntar(bd, cid, mercado, lado, ej, tasa, tipo, momento, orden, motivo, resultado) -> int:
    return bd.execute(
        "INSERT INTO operaciones (orden, cartera, momento, mercado, lado, tipo, cantidad, precio, mejor_precio, bruto, "
        "tasa, comision, total, resultado, niveles, motivo) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (orden, cid, int(momento), mercado, lado, tipo, ej.cantidad, ej.precio_medio, ej.mejor_precio, ej.bruto,
         tasa, ej.comision, ej.total, resultado, len(ej.niveles), motivo)).lastrowid


def apuntar_compra(bd, cid: int, mercado: str, ej: cruce.Ejecucion, tasa: Decimal, tipo: str, momento: float,
                   orden: int | None = None, motivo: str = "") -> int:
    if ej.cantidad <= 0 or ej.total <= 0:
        raise ErrorUsuario("No se ha podido comprar nada.")
    with transaccion(bd):
        e = euros(bd, cid)
        if ej.total > e:
            raise ErrorUsuario("No tienes suficientes euros en esta cartera.")
        cantidad, coste = saldo(bd, cid, MONEDA[mercado])
        bd.execute("UPDATE carteras SET euros = ? WHERE id = ?", (e - ej.total, cid))
        bd.execute("INSERT INTO saldos (cartera, moneda, cantidad, coste) VALUES (?,?,?,?) "
                   "ON CONFLICT (cartera, moneda) DO UPDATE SET cantidad = excluded.cantidad, coste = excluded.coste",
                   (cid, MONEDA[mercado], cantidad + ej.cantidad, coste + ej.total))
        return _apuntar(bd, cid, mercado, "compra", ej, tasa, tipo, momento, orden, motivo, None)


def apuntar_venta(bd, cid: int, mercado: str, ej: cruce.Ejecucion, tasa: Decimal, tipo: str, momento: float,
                  orden: int | None = None, motivo: str = "") -> int:
    if ej.cantidad <= 0:
        raise ErrorUsuario("No se ha podido vender nada.")
    with transaccion(bd):
        cantidad, coste = saldo(bd, cid, MONEDA[mercado])
        if ej.cantidad > cantidad:
            raise ErrorUsuario("No tienes tanta cantidad para vender.")
        queda = cantidad - ej.cantidad
        coste_vendido = coste if queda == 0 else (coste * ej.cantidad / cantidad).quantize(D("0.00000001"))
        resultado = ej.total - coste_vendido
        bd.execute("UPDATE carteras SET euros = ? WHERE id = ?", (euros(bd, cid) + ej.total, cid))
        bd.execute("UPDATE saldos SET cantidad = ?, coste = ? WHERE cartera = ? AND moneda = ?",
                   (queda, coste - coste_vendido, cid, MONEDA[mercado]))
        if queda == 0:
            bd.execute("UPDATE ordenes SET plan_cerrado = 1 WHERE cartera = ? AND mercado = ? AND lado = 'compra' "
                       "AND estado <> 'abierta'", (cid, mercado))
        return _apuntar(bd, cid, mercado, "venta", ej, tasa, tipo, momento, orden, motivo, resultado)


# ---------- valor ----------

def valor_de_venta(libro, cantidad: Decimal, tasa: Decimal) -> Decimal:
    """Euros que te quedarían si lo vendieras todo ahora mismo, ya descontada la comisión."""
    ej = cruce.vender(libro.bids, cantidad, tasa)
    resto = cantidad - ej.cantidad
    extra = cent(resto * libro.bids[-1][0] * (UNO - tasa)) if resto > 0 else CERO
    return ej.total + extra


def valor(bd, cid: int, libros: dict, tasa: Decimal) -> Decimal:
    total = euros(bd, cid)
    for moneda, (cantidad, _) in saldos(bd, cid).items():
        libro = libros.get(MERCADO[moneda])
        if libro is None:
            raise SinDatos(f"No tengo un precio fiable de {moneda}.")
        total += valor_de_venta(libro, cantidad, tasa)
    return total


def anotar_valor(bd, cartera, v: Decimal, momento: float, guardar: bool, reconstruida: bool = False) -> None:
    """Actualiza el máximo y la peor caída. La peor caída se mide desde el valor más alto alcanzado."""
    maximo, peor = D(cartera["maximo"]), D(cartera["peor_caida"])
    nuevo_maximo = max(maximo, v)
    caida = (nuevo_maximo - v) / nuevo_maximo if nuevo_maximo > 0 else CERO
    if nuevo_maximo != maximo or caida > peor:
        bd.execute("UPDATE carteras SET maximo = ?, peor_caida = ? WHERE id = ?",
                   (nuevo_maximo, max(peor, caida).quantize(D("0.000001")), cartera["id"]))
    if guardar:
        bd.execute("INSERT OR REPLACE INTO valoraciones (cartera, momento, valor, reconstruida) VALUES (?,?,?,?)",
                   (cartera["id"], int(momento), v, int(reconstruida)))


def cuentas_cuadran(bd, cid: int) -> bool:
    """Rehace la cartera desde cero con sus operaciones y comprueba que da lo mismo."""
    e, monedas = saldos_en(bd, cid, 1e18)
    guardadas = {MERCADO[m]: c for m, (c, _) in saldos(bd, cid).items()}
    return e == euros(bd, cid) and monedas == guardadas


def totales(bd, cid: int, desde: float = 0) -> dict:
    f = bd.execute("SELECT lado, comision, total FROM operaciones WHERE cartera = ? AND momento >= ?", (cid, desde)).fetchall()
    return {"operaciones": len(f), "comisiones": sum((D(x["comision"]) for x in f), CERO)}

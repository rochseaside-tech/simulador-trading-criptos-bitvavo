"""Lo que puede pedir una persona desde la pantalla: ordenar, cancelar, apuntar una nota...

Lo usan las dos versiones, la que funciona en tu ordenador y la que funciona sola en GitHub.
Aquí se lee lo que llega y se comprueba; hacerlo o no, lo decide el motor.
"""
from __future__ import annotations

from .bitvavo import MERCADOS
from .carteras import ErrorUsuario
from .dinero import CIEN, D, leer_numero
from .estrategia import Regla


class NoExiste(Exception):
    """Se ha pedido algo que el simulador no sabe hacer."""


def _numero(d: dict, clave: str, que: str):
    v = d.get(clave)
    if v is None or str(v).strip() == "":
        return None
    try:
        return leer_numero(v)
    except (ValueError, TypeError):
        raise ErrorUsuario(f"«{str(v)[:30]}» no es un número válido para {que}.")


def _texto(d: dict, clave: str, maximo: int = 600) -> str:
    return " ".join(str(d.get(clave) or "").split())[:maximo]


def _numero_de(d: dict, clave: str = "id") -> int:
    """El número de una operación, orden o aviso."""
    try:
        return int(d.get(clave) or 0)
    except (ValueError, TypeError, OverflowError):
        raise ErrorUsuario("No se entiende a cuál te refieres. Recarga la página.")


def _precio_visto(d: dict):
    """Lo manda la página, no una persona: viene con punto decimal («45212.123»), no con puntos de millar."""
    try:
        return D(str(d["precio_visto"])) if d.get("precio_visto") else None
    except ValueError:
        raise ErrorUsuario("No se entiende el precio que viste. Recarga la página.")


def leer_pedido(d: dict) -> dict:
    if d.get("mercado") not in MERCADOS or d.get("lado") not in ("compra", "venta") or d.get("tipo") not in ("mercado", "limitada"):
        raise ErrorUsuario("Falta elegir la moneda, si compras o vendes, y cómo.")
    return {
        "mercado": d["mercado"], "lado": d["lado"], "tipo": d["tipo"], "todo": d.get("todo") is True,
        "importe": _numero(d, "importe", "la cantidad"), "precio": _numero(d, "precio", "el precio"),
        "salida_abajo": _numero(d, "salida_abajo", "«si va mal»"), "salida_arriba": _numero(d, "salida_arriba", "«si va bien»"),
        "motivo": _texto(d, "motivo"), "salida": _texto(d, "salida"),
        "sigue_plan": d["sigue_plan"] if isinstance(d.get("sigue_plan"), bool) else None, "practica": d.get("practica") is True,
        "precio_visto": _precio_visto(d),
    }


def leer_regla(d: dict) -> Regla:
    def entero(c, que):
        v = _numero(d, c, que)
        if v is None or v != v.to_integral_value():
            raise ErrorUsuario(f"Escribe un número entero en {que}.")
        return int(v)

    def tanto(c, que):
        v = _numero(d, c, que)
        if v is None:
            raise ErrorUsuario(f"Falta {que}.")
        return v / CIEN
    try:
        return Regla(entero("corta", "la media rápida"), entero("larga", "la media lenta"), tanto("caida", "la caída que hace vender"),
                     tanto("riesgo", "el riesgo por operación"), tanto("pausa", "la caída que hace saltar el freno"), d.get("vuelve") is not False)
    except ValueError as e:
        raise ErrorUsuario(str(e))


def _aprendido(m, d: dict):
    with m.cerrojo:
        n = m.bd.execute("UPDATE operaciones SET aprendido = ? WHERE id = ?", (_texto(d, "texto"), _numero_de(d))).rowcount
    if not n:
        raise ErrorUsuario("Esa operación no existe.")


def _avisos_vistos(m, d: dict):
    with m.cerrojo:
        if d.get("id"):
            m.bd.execute("UPDATE avisos SET visto = 1 WHERE id = ?", (_numero_de(d),))
        else:
            m.bd.execute("UPDATE avisos SET visto = 1 WHERE id <= ?", (_numero_de(d, "hasta"),))


ACCIONES = {
    "orden": lambda m, d: m.ordenar(leer_pedido(d)),
    "cancelar": lambda m, d: m.cancelar(_numero_de(d)),
    "empezar": lambda m, d: m.empezar(),
    "empezar-de-nuevo": lambda m, d: m.empezar_de_nuevo(),
    "bot/regla": lambda m, d: m.cambiar_regla(leer_regla(d)),
    "bot/reanudar": lambda m, d: m.reanudar_bot(),
    "aprendido": _aprendido,
    "avisos-vistos": _avisos_vistos,
}


def hacer(m, que: str, d: dict) -> dict | None:
    """Cumple lo pedido. De una orden devuelve sus números; de lo demás, nada. Si no se puede, ErrorUsuario lo explica."""
    if que not in ACCIONES:
        raise NoExiste(que)
    return ACCIONES[que](m, d)

"""Dinero con decimales exactos.

Todo el dinero se calcula con Decimal, nunca con float. Los euros de la cuenta son
siempre céntimos enteros. La documentación de Bitvavo no explica cómo redondea, así que
el redondeo va siempre en contra de quien opera: es la opción más prudente.
"""
from decimal import Decimal, ROUND_DOWN, ROUND_UP, ROUND_HALF_UP, InvalidOperation

CENTIMO = Decimal("0.01")
CERO = Decimal("0")
UNO = Decimal("1")
CIEN = Decimal("100")


def D(valor) -> Decimal:
    """Convierte texto o enteros a Decimal. Rechaza float para no colar errores de redondeo."""
    if isinstance(valor, Decimal):
        return valor
    if isinstance(valor, float):
        raise TypeError("No se permite float para dinero: usa texto o Decimal")
    try:
        d = Decimal(str(valor))
    except InvalidOperation as e:
        raise ValueError(f"No es un número: {valor!r}") from e
    if not d.is_finite():
        raise ValueError(f"No es un número válido: {valor!r}")
    return d


def leer_numero(texto) -> Decimal:
    """Lee un número escrito a mano en español: 1.234,56 / 1234,56 / 1234.56 / 45.000"""
    if isinstance(texto, (int, Decimal)) and not isinstance(texto, bool):
        return D(texto)
    t = str(texto).strip().replace("€", "").replace("%", "").replace(" ", "").replace("\u00a0", "")
    if not t:
        raise ValueError("Falta un número")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif t.count(".") > 1:
        t = t.replace(".", "")
    elif "." in t:
        entero, resto = t.split(".")
        # «45.000» en España son cuarenta y cinco mil, no cuarenta y cinco
        if len(resto) == 3 and entero.lstrip("-") not in ("", "0"):
            t = entero + resto
    return D(t)


def cent_abajo(x: Decimal) -> Decimal:
    return x.quantize(CENTIMO, rounding=ROUND_DOWN)


def cent_arriba(x: Decimal) -> Decimal:
    return x.quantize(CENTIMO, rounding=ROUND_UP)


def cent(x: Decimal) -> Decimal:
    return x.quantize(CENTIMO, rounding=ROUND_HALF_UP)


def recortar(x: Decimal, decimales: int) -> Decimal:
    """Corta hacia abajo al número de decimales que admite el mercado."""
    return x.quantize(Decimal(1).scaleb(-decimales), rounding=ROUND_DOWN)


def es_multiplo(precio: Decimal, paso: Decimal) -> bool:
    return paso <= 0 or (precio % paso) == 0


def al_paso(precio: Decimal, paso: Decimal) -> Decimal:
    """Ajusta un precio al escalón más cercano que admite el mercado."""
    if paso <= 0:
        return precio
    n = (precio / paso).quantize(UNO, rounding=ROUND_HALF_UP)
    return (n * paso).quantize(paso.normalize() if paso.normalize().as_tuple().exponent < 0 else UNO)


def texto(x: Decimal) -> str:
    """Texto sin notación científica ni ceros de más, para guardar en la base de datos."""
    x = x.normalize()
    return format(x, "f") if x != 0 else "0"


# ---------- Formato en español ----------

def _miles(entero: str) -> str:
    grupos = []
    while len(entero) > 3:
        grupos.insert(0, entero[-3:])
        entero = entero[:-3]
    grupos.insert(0, entero)
    return ".".join(grupos)


def numero_es(x: Decimal, decimales: int = 2, signo: bool = False) -> str:
    q = x.quantize(Decimal(1).scaleb(-decimales), rounding=ROUND_HALF_UP)
    neg = q < 0
    s = format(abs(q), "f")
    entero, _, dec = s.partition(".")
    cuerpo = _miles(entero) + ("," + dec if dec else "")
    if neg:
        return "−" + cuerpo
    if signo and q > 0:
        return "+" + cuerpo
    return cuerpo


def euros(x: Decimal, signo: bool = False) -> str:
    return numero_es(x, 2, signo) + " €"


def precio_es(x: Decimal) -> str:
    """Precio de una moneda: sin decimales si es entero (45.107 €), con ellos si los tiene."""
    dec = 0 if x == x.to_integral_value() else 2
    return numero_es(x, dec) + " €"


def porcentaje(x: Decimal, signo: bool = False, decimales: int = 1) -> str:
    """x en tanto por uno: 0.05 -> 5,0 %"""
    return numero_es(x * 100, decimales, signo) + " %"


def tasa_es(x: Decimal) -> str:
    """Un tanto por uno que alguien ha escrito, sin redondearlo ni añadir ceros: 0.015 -> 1,5 %"""
    return numero_es(x * 100, 4).rstrip("0").rstrip(",") + " %"


def cantidad_es(x: Decimal, moneda: str) -> str:
    return f"{numero_es(x, 8).rstrip('0').rstrip(',')} {moneda}"

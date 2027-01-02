"""Prepara lo que se enseña en pantalla, con explicaciones en lenguaje normal."""
from __future__ import annotations
import json
from dataclasses import asdict, is_dataclass
from decimal import Decimal

from . import VERSION
from . import carteras as ct
from .base_datos import leer_ajuste
from .bitvavo import MERCADOS, SinDatos
from .dinero import CERO, D, cantidad_es, euros, porcentaje
from .motor import SEMANAS_PERIODICA, duracion, fecha

NOMBRE_MONEDA = {ct.MONEDA[m]: ct.NOMBRE[m] for m in MERCADOS}
DIA = 86400
META_DIAS, META_OPERACIONES, META_PLAN = 84, 20, D("0.8")


def _suelto(x):
    if isinstance(x, Decimal):
        return format(x, "f")
    if is_dataclass(x):
        return asdict(x)
    raise TypeError(type(x))


def en_json(dato) -> bytes:
    """Los decimales viajan como texto, para que no pierdan exactitud por el camino."""
    return json.dumps(dato, default=_suelto, ensure_ascii=False, separators=(",", ":")).encode()


def _valor(motor, c) -> tuple[Decimal, bool]:
    """(valor, ¿es de ahora mismo?)"""
    if c["estado"] == "archivada":
        return D(c["valor_final"]), False
    try:
        return ct.valor(motor.bd, c["id"], motor.libros_buenos(), motor.config.comision_mercado), True
    except SinDatos:
        return motor._ultimo_valor(c), False


def cartera(motor, c) -> dict:
    bd, tasa = motor.bd, motor.config.comision_mercado
    v, de_ahora = _valor(motor, c)
    inicial, tot = D(c["inicial"]), ct.totales(bd, c["id"])
    monedas = []
    for m, (cantidad, coste) in ct.saldos(bd, c["id"]).items():
        libro = motor.libros.get(ct.MERCADO[m])
        ahora = ct.valor_de_venta(libro, cantidad, tasa) if libro else None
        monedas.append({"moneda": m, "nombre": NOMBRE_MONEDA[m], "mercado": ct.MERCADO[m], "cantidad": cantidad,
                        "cantidad_texto": cantidad_es(cantidad, m), "libre": ct.moneda_libre(bd, c["id"], ct.MERCADO[m]),
                        "coste": coste, "valor": ahora, "resultado": ahora - coste if ahora is not None else None})
    d = ct.datos(c)
    return {"id": c["id"], "tipo": c["tipo"], "nombre": c["nombre"], "estado": c["estado"], "ronda": c["ronda"], "creada": c["creada"],
            "archivada": c["archivada"], "inicial": inicial, "euros": D(c["euros"]), "libres": ct.euros_libres(bd, c["id"]),
            "monedas": monedas, "valor": v, "de_ahora": de_ahora, "resultado": v - inicial, "rendimiento": (v - inicial) / inicial,
            "comisiones": tot["comisiones"], "operaciones": tot["operaciones"], "peor_caida": D(c["peor_caida"]),
            "regla": c["regla"], "hechas": d.get("hechas"), "proxima": d.get("proxima"), "semanas": SEMANAS_PERIODICA}


def orden(o) -> dict:
    r = {k: o[k] for k in ("id", "mercado", "lado", "tipo", "creada", "precio", "cantidad", "reservado", "motivo", "salida",
                           "salida_abajo", "salida_arriba", "plan_avisado")}
    r["moneda"] = ct.MONEDA[o["mercado"]]
    r["cantidad_texto"] = cantidad_es(D(o["cantidad"]), r["moneda"]) if o["cantidad"] else ""
    if o["lado"] == "venta" and o["cantidad"] and o["precio"]:
        r["importe"] = D(o["cantidad"]) * D(o["precio"])
    else:
        r["importe"] = D(o["reservado"])
    return r


def _precio_compra(bd, oid: int) -> Decimal:
    """Precio medio al que se hizo de verdad una compra, sin comisión."""
    f = bd.execute("SELECT bruto, cantidad FROM operaciones WHERE orden = ?", (oid,)).fetchall()
    return (sum((D(x["bruto"]) for x in f), CERO) / sum((D(x["cantidad"]) for x in f), CERO)).quantize(D("0.01"))


def estado(motor) -> dict:
    with motor.cerrojo:
        bd, ahora = motor.bd, motor.reloj.ahora()
        mercados = {}
        for m in MERCADOS:
            libro, motivo = motor.libros.get(m), motor.motivo_sin_datos(m)
            moneda = ct.MONEDA[m]
            mercados[m] = {"moneda": moneda, "nombre": NOMBRE_MONEDA[moneda], "motivo": motivo, "edad": motor.edad(m),
                           "compra": libro.compra if libro else None, "venta": libro.venta if libro else None,
                           "minimo": motor.minimo(m) if libro and m in motor.mercados else None,
                           "paso": motor.mercados[m].paso if m in motor.mercados else None}
        r = {"version": VERSION, "ahora": ahora, "empezado": motor.empezado, "mercados": mercados,
             "comisiones": {"mercado": motor.config.comision_mercado, "limitada": motor.config.comision_limitada},
             "conectando": any(m not in motor.libros and m not in motor.fallos for m in MERCADOS),
             "error_config": motor.error_config, "motivo": next((x["motivo"] for x in mercados.values() if x["motivo"]), None),
             "hay_guardadas": bd.execute("SELECT 1 FROM carteras WHERE estado = 'archivada' LIMIT 1").fetchone() is not None}
        if not r["empezado"]:
            return r
        vivas = ct.vivas(bd)
        manual = vivas[0]
        inicio = manual["creada"]
        r |= {
            "inicio": inicio, "dias": int((ahora - inicio) // DIA), "carteras": [cartera(motor, c) for c in vivas],
            "ordenes": [orden(o) for o in bd.execute("SELECT * FROM ordenes WHERE cartera = ? AND estado = 'abierta' ORDER BY id",
                                                     (manual["id"],))],
            "planes": [{**orden(o), "precio_compra": _precio_compra(bd, o["id"])} for o in motor.planes_abiertos()],
            "avisos": [dict(a) for a in bd.execute("SELECT id, momento, nivel, texto FROM avisos WHERE visto = 0 ORDER BY id DESC LIMIT 6")],
            "avisos_total": bd.execute("SELECT COUNT(*) n FROM avisos WHERE visto = 0").fetchone()["n"],
            "bot": motor.situacion_bot(), "rapido": motor.situacion_bot("rapido"), "parado": motor.segundos_parado(inicio), "pasos": pasos(motor, manual, ahora),
            "antes_de_real": antes_de_real(motor, manual, ahora),
        }
        return r


# ---------- aprender ----------

def pasos(motor, manual, ahora: float) -> dict:
    """Qué pasos para aprender están hechos. Se comprueban solos, mirando lo que hay en tu cartera."""
    bd, cid = motor.bd, manual["id"]

    def cuenta(q, *p):
        return bd.execute(q, (cid, *p)).fetchone()[0]

    dias = int((ahora - manual["creada"]) // DIA)
    ops = cuenta("SELECT COUNT(*) FROM operaciones WHERE cartera = ?")
    notas = cuenta("SELECT COUNT(*) FROM operaciones WHERE cartera = ? AND aprendido <> ''")
    riesgo = any(o["riesgo"] and D(o["riesgo"]) <= D("0.02") for o in bd.execute(
        "SELECT o.riesgo FROM ordenes o JOIN operaciones x ON x.orden = o.id WHERE o.cartera = ? AND o.lado = 'compra' "
        "AND CAST(x.total AS REAL) >= 50", (cid,)))
    return {
        "comprar": {"hecho": cuenta("SELECT COUNT(*) FROM operaciones WHERE cartera = ? AND lado = 'compra'") > 0},
        "vender": {"hecho": cuenta("SELECT COUNT(*) FROM operaciones WHERE cartera = ? AND lado = 'venta'") > 0},
        "esperar": {"hecho": cuenta("SELECT COUNT(*) FROM ordenes WHERE cartera = ? AND tipo = 'limitada' "
                                    "AND (cerrada IS NULL OR cerrada > creada)") > 0},
        "riesgo": {"hecho": riesgo},
        "plan": {"hecho": cuenta("SELECT COUNT(*) FROM ordenes WHERE cartera = ? AND lado = 'venta' AND sigue_plan = 1 "
                                 "AND estado = 'ejecutada'") > 0},
        "diario": {"hecho": notas >= 3, "progreso": f"{min(notas, 3)} de 3 notas"},
        "semana": {"hecho": leer_ajuste(bd, f"resumen_ronda_{manual['ronda']}") == "1", "progreso": f"{min(dias, 7)} de 7 días"},
        "doce": {"hecho": dias >= META_DIAS and ops >= META_OPERACIONES,
                 "progreso": f"{min(dias, META_DIAS)} de {META_DIAS} días y {min(ops, META_OPERACIONES)} de {META_OPERACIONES} operaciones"},
    }


def antes_de_real(motor, manual, ahora: float) -> list:
    """Lista para decidir con datos. Cumplirla no garantiza ganar."""
    bd, cid = motor.bd, manual["id"]
    dias, ops = int((ahora - manual["creada"]) // DIA), ct.totales(bd, cid)["operaciones"]
    mia, _ = _valor(motor, manual)
    quieta, _ = _valor(motor, ct.viva(bd, "mantener"))
    f = bd.execute("SELECT COUNT(*) n, COALESCE(SUM(sigue_plan), 0) s FROM ordenes WHERE cartera = ? AND lado = 'venta' "
                   "AND estado = 'ejecutada' AND sigue_plan IS NOT NULL", (cid,)).fetchone()
    parte = D(f["s"]) / f["n"] if f["n"] else CERO
    dif, gana = mia - quieta, mia - D(manual["inicial"])
    pruebas = bd.execute("SELECT 1 FROM ordenes WHERE cartera = ? AND lado = 'venta' AND estado = 'ejecutada'", (cid,)).fetchone()
    return [
        {"texto": "Llevas al menos 12 semanas practicando", "hecho": dias >= META_DIAS, "detalle": f"Llevas {dias} de {META_DIAS} días." if dias < META_DIAS else f"Llevas {dias} días."},
        {"texto": "Has hecho al menos 20 operaciones", "hecho": ops >= META_OPERACIONES, "detalle": f"Llevas {ops}."},
        {"texto": "Tu cartera ha ganado dinero después de comisiones", "hecho": dias >= META_DIAS and gana > 0,
         "detalle": f"Ahora mismo vas {'ganando' if gana > 0 else 'perdiendo'} {euros(abs(gana))}." if gana else "Ahora mismo no ganas ni pierdes."},
        {"texto": "Y además gana a «Comprar y no tocar»", "hecho": dias >= META_DIAS and dif > 0,
         "detalle": f"Ahora mismo vas {euros(abs(dif))} por {'encima' if dif > 0 else 'debajo'}." if dif else "Ahora mismo vais iguales."},
        {"texto": "Has seguido tu plan de salida 8 de cada 10 veces", "hecho": f["n"] >= 5 and parte >= META_PLAN,
         "detalle": f"Lo has seguido {f['s']} de {f['n']} veces." if f["n"]
         else "De momento solo has vendido para probar." if pruebas else "Todavía no has cerrado ninguna compra."},
    ]


# ---------- comparativa ----------

def _curva(bd, cid: int, maximo: int = 300) -> list:
    """El primer valor de cada tramo, con tramos de igual duración, y el último de todos."""
    f = bd.execute("SELECT momento, valor FROM valoraciones WHERE cartera = ? ORDER BY momento", (cid,)).fetchall()
    if not f:
        return []
    tramo = max(1, (f[-1]["momento"] - f[0]["momento"]) // maximo + 1)
    puntos = {}
    for p in f:
        puntos.setdefault((p["momento"] - f[0]["momento"]) // tramo, p)
    puntos["final"] = f[-1]
    return [[p["momento"], p["valor"]] for p in {p["momento"]: p for p in puntos.values()}.values()]


def explicacion(cs: list, dias: int, parado: dict, transcurrido: float) -> list:
    por = {c["tipo"]: c for c in cs}
    yo, quieta, periodica, bot = por["manual"], por["mantener"], por["periodica"], por["bot"]
    rapido = por["rapido"]

    def frente_a_no_tocar(quien: str, c: dict):
        dif = c["resultado"] - quieta["resultado"]
        if dias >= 1:                              # el primer día la diferencia es solo comisión: no dice nada
            t.append(f"Por ahora, {quien} va " + ("igual" if not dif else f"{euros(abs(dif))} {'mejor' if dif > 0 else 'peor'}") + " que comprar y no tocar.")

    def comisiones(c: dict) -> str:
        return f"{euros(c['comisiones'])} de comisiones en {c['operaciones']} {'operación' if c['operaciones'] == 1 else 'operaciones'}"
    orden_ = sorted(cs, key=lambda c: c["resultado"], reverse=True)
    t = []
    if dias < 1:
        t.append("Acabas de empezar. Nada más comprar, una cartera sale un poco en negativo, y es normal: es la comisión de "
                 "comprar y la que pagarían al vender.")
    else:
        t.append(f"Ahora mismo va primera «{orden_[0]['nombre']}» ({euros(orden_[0]['resultado'], True)}) y última «{orden_[-1]['nombre']}» "
                 f"({euros(orden_[-1]['resultado'], True)}).")
    if bot["operaciones"] == 0:
        t.append("El bot aún no ha comprado nada, así que sigue en 300 €. Solo compra cuando se da su señal, y suelen pasar unas dos semanas entre una y otra.")
    else:
        frente_a_no_tocar("el bot", bot)
        t.append(f"El bot ha pagado {comisiones(bot)}.")
    if rapido["operaciones"]:
        t.append(f"El bot rápido ha pagado {comisiones(rapido)}. Sin ellas, su resultado sería {euros(rapido['resultado'] + rapido['comisiones'], True)}.")
    else:
        t.append("El bot rápido aún no ha comprado nada, así que sigue en 300 €.")
    if yo["operaciones"] == 0:
        t.append("Tu cartera sigue en 300 € porque no has operado con ella. Es opcional.")
    else:
        frente_a_no_tocar("decidir tú", yo)
        if yo["resultado"] < 0:
            t.append(f"Si hubieras dejado los 300 € quietos, sin comprar nada, ahora tendrías {euros(-yo['resultado'])} más.")
        elif yo["resultado"] > 0:
            t.append(f"Y tienes {euros(yo['resultado'])} más que si hubieras dejado los 300 € quietos.")
        t.append(f"Has pagado {comisiones(yo)}. Sin ellas, tu resultado sería {euros(yo['resultado'] + yo['comisiones'], True)}.")
    invertido = sum((m["coste"] for m in periodica["monedas"]), CERO)
    en_bot = sum((m["coste"] for m in bot["monedas"]), CERO)
    t.append(f"Ojo al comparar: «Comprar y no tocar» lo tiene todo en Bitcoin, «Compra periódica» lleva {euros(invertido)} y el bot "
             f"{euros(en_bot) if en_bot else 'nada'} ahora mismo. Quien más tiene dentro, más sube y más baja.")
    if bot["creada"] - yo["creada"] > 3600:
        t.append(f"El bot empezó de cero el {fecha(bot['creada'], False)}, al cambiar su regla: lleva menos tiempo que las demás.")
    if rapido["creada"] - yo["creada"] > 3600:
        t.append(f"El bot rápido empezó el {fecha(rapido['creada'], False)}: lleva menos tiempo que las demás.")
    if dias < 1:
        t.append("Vuelve dentro de unos días: con tan pocas horas no se puede sacar ninguna conclusión.")
    elif dias < META_DIAS:
        t.append(f"Con {dias} {'día' if dias == 1 else 'días'} de datos no se puede sacar ninguna conclusión. En pocas semanas manda la suerte.")
    else:
        t.append("Aun con 12 semanas, una diferencia pequeña puede ser suerte. Fíjate en si se repite, no en quién gana hoy.")
    total_parado = parado["apagado"] + parado["sin_datos"]
    if transcurrido > 3600 and total_parado / transcurrido > 0.2:
        t.append(f"El simulador ha estado sin funcionar {duracion(total_parado)}, el {porcentaje(D(int(total_parado)) / D(int(transcurrido)), decimales=0)} "
                 "del tiempo. En esas horas el bot no pudo comprar ni vender.")
    return t


def comparativa(motor) -> dict:
    with motor.cerrojo:
        bd, ahora = motor.bd, motor.reloj.ahora()
        vivas = ct.vivas(bd)
        if not vivas:
            return {"empezado": False}
        cs = [cartera(motor, c) for c in vivas]
        inicio = vivas[0]["creada"]
        curvas = {}
        for c in cs:
            curvas[c["tipo"]] = [[c["creada"], c["inicial"]], *_curva(bd, c["id"]), [int(ahora), c["valor"]]]
        guardadas = [cartera(motor, c) for c in bd.execute("SELECT * FROM carteras WHERE estado = 'archivada' ORDER BY archivada DESC, id")]
        parado = motor.segundos_parado(inicio)
        return {"empezado": True, "carteras": cs, "curvas": curvas, "guardadas": guardadas, "parado": parado, "inicio": inicio,
                "explicacion": explicacion(cs, int((ahora - inicio) // DIA), parado, ahora - inicio)}


def _tramo(t) -> dict:
    return {"desde": t.desde, "hasta": t.hasta, "final": t.final, "comisiones": t.comisiones, "operaciones": t.operaciones,
            "ganadas": t.ganadas, "perdidas": t.perdidas, "emergencias": t.emergencias, "peor_caida": t.peor_caida, "pausado": t.pausado,
            "pausas": t.pausas, "curva": t.curva, "quieto_final": t.quieto_final, "quieto_peor_caida": t.quieto_peor_caida,
            "quieto_comision": t.quieto_comision, "quieto_curva": t.quieto_curva}


def prueba_historica(motor) -> dict:
    r = motor.historico()
    salida = {"inicial": r["inicial"], "velas": r["velas"], "tasa": r["tasa"], "deslizamiento": r["deslizamiento"], "regla": r["regla"]}
    textos = {}
    for nombre in ("antiguo", "reciente"):
        t, s = r[nombre], r[nombre + "_otro_freno"]
        salida[nombre] = _tramo(t)
        salida[nombre]["otro_freno"] = {"final": s.final, "operaciones": s.operaciones, "comisiones": s.comisiones, "pausas": s.pausas,
                                        "peor_caida": s.peor_caida, "ganadas": s.ganadas, "perdidas": s.perdidas}
        gana, quieto = t.final - r["inicial"], t.quieto_final - r["inicial"]
        frase = f"El bot habría {'ganado' if gana > 0 else 'perdido'} {euros(abs(gana))} y comprar y no tocar habría " \
                f"{'ganado' if quieto > 0 else 'perdido'} {euros(abs(quieto))}."
        if t.pausado and r["regla"].vuelve:
            frase += f" Su freno habría saltado {t.pausas} {'vez' if t.pausas == 1 else 'veces'}, la primera el {fecha(t.pausado / 1000, False)}." \
                     f" Si se hubiera quedado parado desde entonces, habría acabado en {euros(s.final)}."
        elif t.pausado:
            frase += f" Se habría pausado el {fecha(t.pausado / 1000, False)}; desde ahí la línea es plana porque nadie lo reanudó."
            frase += f" Reanudándolo cada vez habría acabado en {euros(s.final)}, con {euros(s.comisiones)} de comisiones."
        textos[nombre] = frase
    ta, tr = r["antiguo"], r["reciente"]
    if tr.final <= r["inicial"]:
        veredicto = "En la parte más reciente, que es la que mejor se parece a hoy, esta regla pierde dinero."
    elif tr.final <= tr.quieto_final:
        veredicto = "En la parte más reciente gana algo, pero menos que comprar y no tocar."
    elif ta.final <= ta.quieto_final:
        veredicto = "En la parte más reciente gana a comprar y no tocar, pero en la antigua no. No es una prueba de que funcione."
    else:
        veredicto = "Gana en las dos partes, pero el pasado no garantiza nada: sigue siendo una regla de ejemplo."
    salida["textos"], salida["veredicto"] = textos, veredicto
    return salida


# ---------- diario ----------

def diario(motor) -> dict:
    with motor.cerrojo:
        bd = motor.bd
        ops = bd.execute(
            "SELECT x.*, c.tipo AS cartera_tipo, c.nombre AS cartera_nombre, c.estado AS cartera_estado, o.salida, o.salida_abajo, "
            "o.salida_arriba, o.sigue_plan FROM operaciones x JOIN carteras c ON c.id = x.cartera LEFT JOIN ordenes o ON o.id = x.orden "
            "ORDER BY x.momento DESC, x.id DESC LIMIT 400").fetchall()
        salida = []
        for o in ops:
            d = {k: o[k] for k in ("id", "momento", "mercado", "lado", "tipo", "cantidad", "precio", "bruto", "tasa", "comision", "total",
                                   "resultado", "motivo", "aprendido", "cartera_tipo", "cartera_nombre", "salida", "salida_abajo",
                                   "salida_arriba", "sigue_plan")}
            d["moneda"] = ct.MONEDA[o["mercado"]]
            d["nombre_moneda"] = NOMBRE_MONEDA[d["moneda"]]
            d["cantidad_texto"] = cantidad_es(D(o["cantidad"]), d["moneda"])
            d["guardada"] = o["cartera_estado"] == "archivada"
            salida.append(d)
        return {
            "operaciones": salida,
            "avisos": [dict(a) for a in bd.execute("SELECT id, momento, nivel, texto FROM avisos ORDER BY id DESC LIMIT 200")],
            "cortes": [{**dict(c), "duracion": duracion((c["fin"] or motor.reloj.ahora()) - c["inicio"])}
                       for c in bd.execute("SELECT id, tipo, inicio, fin, detalle FROM cortes ORDER BY id DESC LIMIT 200")],
        }

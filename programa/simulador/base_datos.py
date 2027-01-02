"""SQLite. El dinero se guarda como texto para no perder ni un decimal."""
from __future__ import annotations
import sqlite3
from decimal import Decimal
from pathlib import Path

from .dinero import texto

sqlite3.register_adapter(Decimal, texto)

ESQUEMA = """
CREATE TABLE IF NOT EXISTS ajustes (clave TEXT PRIMARY KEY, valor TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS carteras (
  id          INTEGER PRIMARY KEY,
  ronda       INTEGER NOT NULL,
  tipo        TEXT NOT NULL CHECK (tipo IN ('manual','mantener','periodica','bot','rapido')),
  nombre      TEXT NOT NULL,
  estado      TEXT NOT NULL DEFAULT 'activa' CHECK (estado IN ('activa','pausada','archivada')),
  creada      INTEGER NOT NULL,
  archivada   INTEGER,
  inicial     TEXT NOT NULL,
  euros       TEXT NOT NULL CHECK (euros NOT LIKE '-%'),
  maximo      TEXT NOT NULL,
  peor_caida  TEXT NOT NULL DEFAULT '0',
  valor_final TEXT,
  regla       TEXT,
  datos       TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS saldos (
  cartera  INTEGER NOT NULL REFERENCES carteras(id),
  moneda   TEXT NOT NULL CHECK (moneda IN ('BTC','ETH')),
  cantidad TEXT NOT NULL CHECK (cantidad NOT LIKE '-%'),
  coste    TEXT NOT NULL CHECK (coste NOT LIKE '-%'),
  PRIMARY KEY (cartera, moneda)
);

CREATE TABLE IF NOT EXISTS ordenes (
  id            INTEGER PRIMARY KEY,
  cartera       INTEGER NOT NULL REFERENCES carteras(id),
  mercado       TEXT NOT NULL,
  lado          TEXT NOT NULL CHECK (lado IN ('compra','venta')),
  tipo          TEXT NOT NULL CHECK (tipo IN ('mercado','limitada')),
  estado        TEXT NOT NULL CHECK (estado IN ('abierta','ejecutada','cancelada')),
  creada        INTEGER NOT NULL,
  cerrada       INTEGER,
  precio        TEXT,
  cantidad      TEXT,
  reservado     TEXT NOT NULL DEFAULT '0',
  tasa          TEXT NOT NULL DEFAULT '0',
  motivo        TEXT NOT NULL DEFAULT '',
  salida        TEXT NOT NULL DEFAULT '',
  salida_abajo  TEXT,
  salida_arriba TEXT,
  riesgo        TEXT,
  sigue_plan    INTEGER,
  plan_avisado  TEXT NOT NULL DEFAULT '',
  plan_cerrado  INTEGER NOT NULL DEFAULT 0,
  nota          TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS operaciones (
  id           INTEGER PRIMARY KEY,
  orden        INTEGER REFERENCES ordenes(id),
  cartera      INTEGER NOT NULL REFERENCES carteras(id),
  momento      INTEGER NOT NULL,
  mercado      TEXT NOT NULL,
  lado         TEXT NOT NULL CHECK (lado IN ('compra','venta')),
  tipo         TEXT NOT NULL CHECK (tipo IN ('mercado','limitada')),
  cantidad     TEXT NOT NULL,
  precio       TEXT NOT NULL,
  mejor_precio TEXT NOT NULL,
  bruto        TEXT NOT NULL,
  tasa         TEXT NOT NULL,
  comision     TEXT NOT NULL,
  total        TEXT NOT NULL,
  resultado    TEXT,
  niveles      INTEGER NOT NULL DEFAULT 1,
  motivo       TEXT NOT NULL DEFAULT '',
  aprendido    TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS valoraciones (
  cartera       INTEGER NOT NULL REFERENCES carteras(id),
  momento       INTEGER NOT NULL,
  valor         TEXT NOT NULL,
  reconstruida  INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (cartera, momento)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS velas (
  mercado   TEXT NOT NULL,
  inicio    INTEGER NOT NULL,
  apertura  TEXT NOT NULL,
  maximo    TEXT NOT NULL,
  minimo    TEXT NOT NULL,
  cierre    TEXT NOT NULL,
  volumen   TEXT NOT NULL,
  PRIMARY KEY (mercado, inicio)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS cortes (
  id      INTEGER PRIMARY KEY,
  tipo    TEXT NOT NULL CHECK (tipo IN ('apagado','sin_datos')),
  inicio  INTEGER NOT NULL,
  fin     INTEGER,
  detalle TEXT NOT NULL DEFAULT '',
  repasado INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS avisos (
  id      INTEGER PRIMARY KEY,
  momento INTEGER NOT NULL,
  nivel   TEXT NOT NULL CHECK (nivel IN ('info','aviso','alerta')),
  cartera INTEGER REFERENCES carteras(id),
  texto   TEXT NOT NULL,
  visto   INTEGER NOT NULL DEFAULT 0
);

-- Solo en GitHub: lo que has enviado desde el móvil y qué se respondió. Evita hacer dos veces la misma orden.
CREATE TABLE IF NOT EXISTS pedidos (
  numero    INTEGER PRIMARY KEY,
  ref       TEXT NOT NULL DEFAULT '',
  momento   INTEGER NOT NULL,
  que       TEXT NOT NULL,
  ok        INTEGER NOT NULL,
  texto     TEXT NOT NULL,
  resultado TEXT
);

CREATE INDEX IF NOT EXISTS i_operaciones ON operaciones (cartera, momento);
CREATE INDEX IF NOT EXISTS i_ordenes ON ordenes (cartera, estado);
"""


def abrir(ruta: Path | str) -> sqlite3.Connection:
    bd = sqlite3.connect(str(ruta), check_same_thread=False, isolation_level=None, timeout=10)
    bd.row_factory = sqlite3.Row
    bd.execute("PRAGMA foreign_keys = ON")
    bd.execute("PRAGMA synchronous = FULL")
    bd.executescript(ESQUEMA)
    _admitir_bot_rapido(bd)
    return bd


def _admitir_bot_rapido(bd) -> None:
    """Las carteras guardadas antes de que existiera el bot rápido no lo admiten: se copia la tabla tal cual a una que sí."""
    if "'rapido'" in bd.execute("SELECT sql FROM sqlite_master WHERE name = 'carteras'").fetchone()["sql"]:
        return
    nueva = ESQUEMA[ESQUEMA.index("CREATE TABLE IF NOT EXISTS carteras"):].split(";")[0].replace("IF NOT EXISTS carteras", "carteras_nueva")
    columnas = ", ".join(f["name"] for f in bd.execute("PRAGMA table_info(carteras)"))
    bd.execute("PRAGMA foreign_keys = OFF")
    try:
        with transaccion(bd):
            bd.execute(nueva)
            bd.execute(f"INSERT INTO carteras_nueva ({columnas}) SELECT {columnas} FROM carteras")
            bd.execute("DROP TABLE carteras")
            bd.execute("ALTER TABLE carteras_nueva RENAME TO carteras")
            if bd.execute("PRAGMA foreign_key_check").fetchone():
                raise sqlite3.IntegrityError("la copia de las carteras no cuadra")
    finally:
        bd.execute("PRAGMA foreign_keys = ON")


def leer_ajuste(bd, clave: str, defecto: str = "") -> str:
    f = bd.execute("SELECT valor FROM ajustes WHERE clave = ?", (clave,)).fetchone()
    return f["valor"] if f else defecto


def guardar_ajuste(bd, clave: str, valor) -> None:
    bd.execute("INSERT INTO ajustes (clave, valor) VALUES (?, ?) "
               "ON CONFLICT (clave) DO UPDATE SET valor = excluded.valor", (clave, str(valor)))


class transaccion:
    """Todo o nada: si algo falla a medias, la base de datos queda como estaba."""

    def __init__(self, bd):
        self.bd = bd
        self.propia = False

    def __enter__(self):
        self.propia = not self.bd.in_transaction
        if self.propia:
            self.bd.execute("BEGIN IMMEDIATE")
        return self.bd

    def __exit__(self, tipo, *_):
        if self.propia and self.bd.in_transaction:
            self.bd.execute("ROLLBACK" if tipo else "COMMIT")
        return False


def copia_diaria(bd, carpeta: Path, dia: str, conservar: int = 14) -> None:
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"copia-{dia}.db"
    if destino.exists():
        return
    provisional = destino.with_suffix(".tmp")
    copia = sqlite3.connect(str(provisional))
    try:
        bd.backup(copia)
    finally:
        copia.close()
    provisional.replace(destino)
    for vieja in sorted(carpeta.glob("copia-*.db"))[:-conservar]:
        vieja.unlink(missing_ok=True)


def aligerar(bd, antes_de: float) -> int:
    """De los valores antiguos basta con el último de cada hora. La peor caída se guarda aparte y no cambia."""
    return bd.execute(
        "DELETE FROM valoraciones WHERE momento < ? AND EXISTS (SELECT 1 FROM valoraciones v WHERE v.cartera = valoraciones.cartera "
        "AND v.momento > valoraciones.momento AND v.momento < (valoraciones.momento / 3600 + 1) * 3600)", (int(antes_de),)).rowcount

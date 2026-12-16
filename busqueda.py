"""Búsqueda sin tildes ni mayúsculas: 'munoz' encuentra 'MUÑOZ'."""
import re
import unicodedata


def limpiar(texto):
    t = "".join(c for c in unicodedata.normalize("NFD", str(texto)) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^A-Z0-9]+", " ", t.upper()).strip()


def _v(x):
    return "" if x is None or str(x).strip().lower() in ("none", "nan") else str(x)


def asegurar_busqueda(engine):
    """Crea la columna `busqueda` y los índices si faltan."""
    with engine.begin() as con:
        cols = [r[1] for r in con.execute("PRAGMA table_info(pagos)").fetchall()]
        if not cols:
            return 0
        if "busqueda" not in cols:
            con.execute("ALTER TABLE pagos ADD COLUMN busqueda TEXT")
        filas = con.execute("SELECT rowid, nombre, participante FROM pagos WHERE busqueda IS NULL").fetchall()
        if filas:
            con.executemany(
                "UPDATE pagos SET busqueda = ? WHERE rowid = ?",
                [(limpiar(f"{_v(n)} {_v(p)}"), i) for i, n, p in filas],
            )
        for campo in ("nro_deposito", "fecha", "monto"):
            con.execute(f"CREATE INDEX IF NOT EXISTS ix_pagos_{campo} ON pagos({campo})")
    return len(filas)

"""Búsqueda sin tildes ni mayúsculas: 'munoz' encuentra 'MUÑOZ'.

Mantiene en la tabla `pagos` una columna `busqueda` con el nombre y el participante
en mayúsculas y sin tildes.
"""
import re
import unicodedata


def limpiar(texto):
    t = "".join(c for c in unicodedata.normalize("NFD", str(texto)) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^A-Z0-9]+", " ", t.upper()).strip()


def _v(x):
    return "" if x is None or str(x).strip().lower() in ("none", "nan") else str(x)


def asegurar_busqueda(engine):
    """Crea la columna `busqueda` si falta y completa los registros que no la tienen."""
    schema = getattr(engine, "schema", "public") or "public"
    with engine.begin() as con:
        cols = [
            r[0]
            for r in con.exec_driver_sql(
                "SELECT column_name FROM information_schema.columns WHERE table_schema = ? AND table_name = 'pagos'",
                (schema,),
            ).fetchall()
        ]
        if not cols:
            return 0
        if "busqueda" not in cols:
            con.exec_driver_sql("ALTER TABLE pagos ADD COLUMN busqueda TEXT")
        pendientes = con.exec_driver_sql(
            "SELECT ctid, nombre, participante FROM pagos WHERE busqueda IS NULL"
        ).fetchall()
        if pendientes:
            datos = [(limpiar(f"{_v(n)} {_v(p)}"), ctid) for ctid, n, p in pendientes]
            con.executemany("UPDATE pagos SET busqueda = ? WHERE ctid = ?", datos)
    return len(pendientes)
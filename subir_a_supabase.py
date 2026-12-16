import os
import sqlite3
from supabase_db import MotorSupabase

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

BASES = [
    {
        "db_name": "db_cuenta_33",
        "archivo_local": "db_cuenta_33.db",
        "tabla": "pagos",
        "ddl": """
            CREATE TABLE IF NOT EXISTS pagos (
                fecha TEXT,
                nro_deposito TEXT,
                nombre TEXT,
                participante TEXT,
                monto DOUBLE PRECISION,
                hoja_de_ruta TEXT,
                programa_descripcion TEXT,
                mes_declaracion TEXT,
                fecha_canje TEXT,
                obs TEXT,
                busqueda TEXT
            )
        """,
        "indices": [
            "CREATE INDEX IF NOT EXISTS ix_pagos_nro ON pagos(nro_deposito)",
            "CREATE INDEX IF NOT EXISTS ix_pagos_fecha ON pagos(fecha)",
            "CREATE INDEX IF NOT EXISTS ix_pagos_busqueda ON pagos(busqueda)",
        ],
    },
    {
        "db_name": "db_cuenta_14",
        "archivo_local": "db_cuenta_14.db",
        "tabla": "pagos",
        "ddl": """
            CREATE TABLE IF NOT EXISTS pagos (
                fecha TEXT,
                nro_deposito TEXT,
                nombre TEXT,
                participante TEXT,
                monto DOUBLE PRECISION,
                hoja_de_ruta TEXT,
                programa_descripcion TEXT,
                mes_declaracion TEXT,
                fecha_canje TEXT,
                obs TEXT,
                busqueda TEXT
            )
        """,
        "indices": [
            "CREATE INDEX IF NOT EXISTS ix_pagos_nro ON pagos(nro_deposito)",
            "CREATE INDEX IF NOT EXISTS ix_pagos_fecha ON pagos(fecha)",
            "CREATE INDEX IF NOT EXISTS ix_pagos_busqueda ON pagos(busqueda)",
        ],
    },
    {
        "db_name": "db_cpt",
        "archivo_local": "db_cpt.db",
        "tabla": "cpt",
        "ddl": """
            CREATE TABLE IF NOT EXISTS cpt (
                fecha TEXT,
                descripcion TEXT,
                metodo TEXT,
                canal TEXT,
                codigo_seguimiento TEXT,
                codigo_transaccion TEXT,
                nombre TEXT,
                monto DOUBLE PRECISION,
                programa TEXT,
                sede TEXT,
                departamento TEXT
            )
        """,
        "indices": [
            "CREATE INDEX IF NOT EXISTS ix_cpt_seg ON cpt(codigo_seguimiento)",
            "CREATE INDEX IF NOT EXISTS ix_cpt_tra ON cpt(codigo_transaccion)",
        ],
    },
]


def migrar_base(cfg: dict):
    ruta_db = os.path.join(BASE_DIR, cfg["archivo_local"])
    if not os.path.exists(ruta_db):
        print(f"⚠️ Omitido {cfg['archivo_local']}: no existe localmente.")
        return

    con_local = sqlite3.connect(ruta_db)
    con_local.row_factory = sqlite3.Row
    tabla = cfg["tabla"]
    filas = con_local.execute(f"SELECT * FROM {tabla}").fetchall()
    con_local.close()

    if not filas:
        print(f"ℹ️ {cfg['archivo_local']} no tiene filas en '{tabla}'.")
        return

    columnas = list(filas[0].keys())
    placeholders = ", ".join(["?"] * len(columnas))
    sql_insert = f"INSERT INTO {tabla} ({', '.join(columnas)}) VALUES ({placeholders})"

    motor = MotorSupabase(cfg["db_name"])
    with motor.begin() as con_pg:
        con_pg.execute(cfg["ddl"])
        for idx_sql in cfg["indices"]:
            con_pg.execute(idx_sql)
        con_pg.execute(f"DELETE FROM {tabla}")
        con_pg.executemany(sql_insert, [[fila[col] for col in columnas] for fila in filas])

    print(f"✅ Listo: {cfg['archivo_local']} -> esquema '{motor.schema}.{tabla}' ({len(filas):,} filas).")


def main():
    for cfg in BASES:
        migrar_base(cfg)


if __name__ == "__main__":
    main()
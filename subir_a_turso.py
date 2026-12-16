import os
import sqlite3
import tomllib
import libsql_client

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SECRETS_PATH = os.path.join(BASE_DIR, ".streamlit", "secrets.toml")

BASES = [
    {
        "archivo_local": "db_cuenta_33.db",
        "clave_url": "url_cuenta_33",
        "clave_token": "token_cuenta_33",
        "tabla": "pagos",
        "ddl": """
            CREATE TABLE IF NOT EXISTS pagos (
                fecha TEXT,
                nro_deposito TEXT,
                nombre TEXT,
                participante TEXT,
                monto REAL,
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
        "archivo_local": "db_cuenta_14.db",
        "clave_url": "url_cuenta_14",
        "clave_token": "token_cuenta_14",
        "tabla": "pagos",
        "ddl": """
            CREATE TABLE IF NOT EXISTS pagos (
                fecha TEXT,
                nro_deposito TEXT,
                nombre TEXT,
                participante TEXT,
                monto REAL,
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
        "archivo_local": "db_cpt.db",
        "clave_url": "url_cpt",
        "clave_token": "token_cpt",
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
                monto REAL,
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


def _url_http(url: str) -> str:
    url = url.strip()
    if url.startswith("libsql://"):
        return "https://" + url[len("libsql://"):]
    return url


def cargar_secrets() -> dict:
    if not os.path.exists(SECRETS_PATH):
        raise FileNotFoundError(f"No se encontró {SECRETS_PATH}")
    with open(SECRETS_PATH, "rb") as f:
        data = tomllib.load(f)
    return data.get("turso", {})


def migrar_base(cfg: dict, secrets_turso: dict):
    ruta_db = os.path.join(BASE_DIR, cfg["archivo_local"])
    if not os.path.exists(ruta_db):
        print(f"⚠️ Omitido {cfg['archivo_local']}: no existe localmente.")
        return

    url = secrets_turso.get(cfg["clave_url"], "").strip()
    token = secrets_turso.get(cfg["clave_token"], "").strip()
    if not url or not token or "TU_" in url or "TU_" in token:
        print(f"⚠️ Omitido {cfg['archivo_local']}: falta configurar {cfg['clave_url']} o {cfg['clave_token']} en secrets.toml.")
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

    cliente = libsql_client.create_client_sync(url=_url_http(url), auth_token=token)
    try:
        cliente.execute(cfg["ddl"])
        for idx_sql in cfg["indices"]:
            cliente.execute(idx_sql)

        # Limpia antes de insertar para evitar duplicados si corres el script más de una vez
        cliente.execute(f"DELETE FROM {tabla}")

        tam_lote = 250
        total = len(filas)
        for i in range(0, total, tam_lote):
            lote = filas[i : i + tam_lote]
            sentencias = [
                libsql_client.Statement(sql_insert, [fila[col] for col in columnas])
                for fila in lote
            ]
            cliente.batch(sentencias)
            if (i + tam_lote) % 2500 == 0 or (i + tam_lote) >= total:
                print(f"   {cfg['archivo_local']} -> {min(i + tam_lote, total):,}/{total:,} filas subidas")

        print(f"✅ Listo: {cfg['archivo_local']} migrada a Turso ({total:,} filas).")
    finally:
        cliente.close()


def main():
    secrets_turso = cargar_secrets()
    for cfg in BASES:
        migrar_base(cfg, secrets_turso)


if __name__ == "__main__":
    main()
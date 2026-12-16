import os
import tomllib
import pandas as pd
import psycopg2
from psycopg2.extras import execute_batch
import streamlit as st

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SECRETS_PATH = os.path.join(BASE_DIR, ".streamlit", "secrets.toml")


def _obtener_url_supabase() -> str:
    sec = None
    try:
        if "supabase" in st.secrets:
            sec = st.secrets["supabase"]
    except Exception:
        sec = None

    if not sec and os.path.exists(SECRETS_PATH):
        with open(SECRETS_PATH, "rb") as f:
            sec = tomllib.load(f).get("supabase", {})

    if not sec:
        raise RuntimeError(
            "No se encontró la sección [supabase] en st.secrets ni en .streamlit/secrets.toml."
        )

    db_url = str(sec.get("db_url") or sec.get("url") or "").strip()
    if not db_url:
        raise RuntimeError("Falta 'db_url' en la sección [supabase] de secrets.toml.")
    return db_url


def _adaptar_sql(sql: str) -> str:
    """Convierte marcadores '?' de estilo SQLite a '%s' para PostgreSQL."""
    return sql.replace("?", "%s")


class _ResultadoPG:
    def __init__(self, rows, columns):
        self.rows = [list(r) for r in (rows or [])]
        self.columns = list(columns or [])

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class _ConexionPG:
    def __init__(self, db_url: str):
        self._conn = psycopg2.connect(db_url)

    def execute(self, sql: str, params=None):
        sql_pg = _adaptar_sql(sql)
        with self._conn.cursor() as cur:
            if params is None:
                cur.execute(sql_pg)
            else:
                cur.execute(sql_pg, tuple(params) if not isinstance(params, (list, tuple, dict)) else params)
            cols = [d[0] for d in cur.description] if cur.description else []
            rows = cur.fetchall() if cur.description else []
        return _ResultadoPG(rows, cols)

    exec_driver_sql = execute

    def executemany(self, sql: str, seq_of_params):
        sql_pg = _adaptar_sql(sql)
        datos = [tuple(p) if not isinstance(p, (list, tuple)) else tuple(p) for p in seq_of_params]
        if not datos:
            return
        with self._conn.cursor() as cur:
            execute_batch(cur, sql_pg, datos, page_size=500)

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        try:
            self._conn.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            if exc_type is None:
                self._conn.commit()
            else:
                self._conn.rollback()
        finally:
            self.close()


class MotorSupabase:
    """Conexión a Supabase (PostgreSQL) usando una base con esquemas o tablas separadas."""

    ESQUEMAS = {
        "db_cuenta_33": "cuenta_33",
        "db_cuenta_14": "cuenta_14",
        "db_cpt": "pagos_cpt",
    }

    def __init__(self, db_name: str):
        self.db_name = db_name
        self.schema = self.ESQUEMAS.get(db_name, "public")
        self.db_url = _obtener_url_supabase()

    def _abrir(self):
        con = _ConexionPG(self.db_url)
        if self.schema and self.schema != "public":
            con.execute(f"CREATE SCHEMA IF NOT EXISTS {self.schema}")
            con.execute(f"SET search_path TO {self.schema}, public")
        return con

    def connect(self):
        return self._abrir()

    begin = connect


def leer_sql_df(sql: str, con, params=None) -> pd.DataFrame:
    if hasattr(con, "_conn"):
        res = con.execute(sql, params)
        return pd.DataFrame(res.rows, columns=res.columns)
    return pd.read_sql(_adaptar_sql(sql), con=con, params=tuple(params) if params else None)


def existe_base_supabase(db_name: str) -> bool:
    try:
        motor = MotorSupabase(db_name)
        with motor.connect() as con:
            tabla = "cpt" if db_name == "db_cpt" else "pagos"
            r = con.execute(
                "SELECT 1 FROM information_schema.tables WHERE table_schema = ? AND table_name = ?",
                (motor.schema, tabla),
            ).fetchone()
            return bool(r)
    except Exception:
        return False

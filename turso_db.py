import os
import tomllib
import libsql_client
import pandas as pd
import streamlit as st

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SECRETS_PATH = os.path.join(BASE_DIR, ".streamlit", "secrets.toml")

CLAVES_DB = {
    "db_cuenta_33": ("url_cuenta_33", "token_cuenta_33"),
    "db_cuenta_14": ("url_cuenta_14", "token_cuenta_14"),
    "db_cpt": ("url_cpt", "token_cpt"),
}


def _url_http(url: str) -> str:
    url = (url or "").strip()
    if url.startswith("libsql://"):
        return "https://" + url[len("libsql://"):]
    return url


def _obtener_credenciales(db_name: str):
    turso_sec = None
    try:
        if "turso" in st.secrets:
            turso_sec = st.secrets["turso"]
    except Exception:
        turso_sec = None

    if not turso_sec and os.path.exists(SECRETS_PATH):
        with open(SECRETS_PATH, "rb") as f:
            turso_sec = tomllib.load(f).get("turso", {})

    if not turso_sec:
        raise RuntimeError("No se encontró la sección [turso] en st.secrets ni en .streamlit/secrets.toml.")

    clave_url, clave_tok = CLAVES_DB.get(db_name, (f"url_{db_name}", f"token_{db_name}"))
    url = str(turso_sec.get(clave_url, "")).strip()
    token = str(turso_sec.get(clave_tok, "")).strip()
    if not url or not token:
        raise RuntimeError(f"Faltan credenciales para '{db_name}' ({clave_url} / {clave_tok}).")
    return _url_http(url), token


class _ResultadoTurso:
    def __init__(self, rs):
        self.columns = list(rs.columns or [])
        self.rows = [list(r) for r in (rs.rows or [])]

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class _ConexionTurso:
    def __init__(self, url: str, token: str):
        self.url = url
        self.token = token
        self._cliente = libsql_client.create_client_sync(url=url, auth_token=token)

    def execute(self, sql: str, params=None):
        if params is None:
            rs = self._cliente.execute(sql)
        elif isinstance(params, dict):
            rs = self._cliente.execute(sql, params)
        else:
            rs = self._cliente.execute(sql, list(params))
        return _ResultadoTurso(rs)

    exec_driver_sql = execute

    def executemany(self, sql: str, seq_of_params):
        lote = [
            libsql_client.Statement(sql, list(p) if not isinstance(p, dict) else p)
            for p in seq_of_params
        ]
        tam = 250
        for i in range(0, len(lote), tam):
            self._cliente.batch(lote[i : i + tam])

    def close(self):
        try:
            self._cliente.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()


class MotorTurso:
    """Adaptador para conectarse a Turso usando la misma interfaz que SQLAlchemy engine."""
    def __init__(self, db_name: str):
        self.db_name = db_name
        self.url, self.token = _obtener_credenciales(db_name)

    def connect(self):
        return _ConexionTurso(self.url, self.token)

    begin = connect


def leer_sql_df(sql: str, con, params=None) -> pd.DataFrame:
    if hasattr(con, "execute") and not hasattr(con, "exec_driver_sql"):
        # Conexión SQLAlchemy estándar
        return pd.read_sql(sql, con=con, params=tuple(params) if params else None)
    res = con.execute(sql, params)
    return pd.DataFrame(res.rows, columns=res.columns)


def existe_base_turso(db_name: str) -> bool:
    try:
        _obtener_credenciales(db_name)
        return True
    except Exception:
        return False
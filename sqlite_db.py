"""Acceso a las bases SQLite que están junto al proyecto."""
import os
import sqlite3

import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def ruta_base(db_name):
    return os.path.join(BASE_DIR, f"{db_name}.db")


def existe_base(db_name):
    return os.path.exists(ruta_base(db_name))


class _Conexion:
    def __init__(self, ruta):
        self._conn = sqlite3.connect(ruta, timeout=30)

    def execute(self, sql, params=None):
        return self._conn.execute(sql, tuple(params or ()))

    exec_driver_sql = execute

    def executemany(self, sql, filas):
        self._conn.executemany(sql, filas)

    def __enter__(self):
        return self

    def __exit__(self, tipo, valor, traza):
        try:
            if tipo is None:
                self._conn.commit()
            else:
                self._conn.rollback()
        finally:
            self._conn.close()


class MotorSQLite:
    def __init__(self, db_name):
        if not existe_base(db_name):
            raise FileNotFoundError(f"No se encontró el archivo {db_name}.db")
        self.ruta = ruta_base(db_name)

    def connect(self):
        return _Conexion(self.ruta)

    begin = connect


def leer_sql_df(sql, con, params=None):
    cur = con.execute(sql, params)
    return pd.DataFrame(cur.fetchall(), columns=[d[0] for d in cur.description])

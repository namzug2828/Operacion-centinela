"""Motor SQLite para las pruebas: ejecuta el MISMO SQL que DuckDB, con la librería estándar.

Sirve para comprobar que las consultas son SQL estándar (portables) y para poder correr las
pruebas sin instalar DuckDB. El pipeline usa DuckDB (centinela.integracion.MotorDuckDB).
"""
import sqlite3

import pandas as pd


class MotorSQLite:
    def __init__(self):
        self.con = sqlite3.connect(":memory:")

    def registrar(self, nombre: str, df: pd.DataFrame) -> None:
        d = df.copy()
        for c in d.columns:
            t = d[c].dtype
            if isinstance(t, pd.CategoricalDtype) or str(t) in ("string", "str"):
                d[c] = d[c].astype(object)
            elif str(t) == "Int8":
                d[c] = d[c].astype("float64")
            elif t == bool or str(t) == "boolean":
                d[c] = d[c].astype("int64")
        d.to_sql(nombre, self.con, index=False, if_exists="replace")
        cols = set(d.columns)
        if {"id_orden", "posicion"} <= cols:
            self.con.execute(f"CREATE INDEX IF NOT EXISTS ix_{nombre}_op ON {nombre}(id_orden, posicion)")
        if "id_factura" in cols:
            self.con.execute(f"CREATE INDEX IF NOT EXISTS ix_{nombre}_f ON {nombre}(id_factura)")
        if "id_orden" in cols:
            self.con.execute(f"CREATE INDEX IF NOT EXISTS ix_{nombre}_o ON {nombre}(id_orden)")

    def consultar(self, sql: str) -> pd.DataFrame:
        return pd.read_sql_query(sql, self.con)

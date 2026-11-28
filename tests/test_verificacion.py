"""Pruebas de las verificaciones con DataFrames pequeños construidos a mano."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from centinela import verificacion as v  # noqa: E402


def test_llaves_duplicadas_detecta_duplicado_exacto():
    dfs = {"proveedores": pd.DataFrame({
        "id_proveedor": ["P1", "P1", "P2"], "nombre_proveedor": ["a", "a", "b"]})}
    r = v.llaves_duplicadas(dfs).set_index("fuente").loc["proveedores"]
    assert r["repetidas_por_llave"] == 1
    assert r["duplicados_exactos"] == 1


def test_integridad_detecta_huerfanos_y_excluye_nulos():
    dfs = {
        "proveedores": pd.DataFrame({"id_proveedor": ["P1"]}),
        "facturas": pd.DataFrame({"id_proveedor": ["P1", "P9999999", None]}),
    }
    r = v.integridad_referencial(dfs)
    fila = r[r["relación"].str.startswith("facturas.id_proveedor")].iloc[0]
    assert fila["huérfanas"] == 1
    assert fila["filas_evaluadas"] == 2
    assert fila["valores_huérfanos"] == ["P9999999"]


def test_integridad_con_llave_compuesta():
    dfs = {
        "posiciones_orden": pd.DataFrame({"id_orden": ["O1", "O1"], "posicion": [10, 20]}),
        "recepciones": pd.DataFrame({"id_orden": ["O1", "O1"], "posicion": [10, 30]}),
    }
    r = v.integridad_referencial(dfs)
    fila = r[r["relación"].str.startswith("recepciones.id_orden+posicion")].iloc[0]
    assert fila["huérfanas"] == 1


def test_fuera_de_dominio_detecta_moneda_invalida():
    dfs = {"ordenes_compra": pd.DataFrame({"moneda": ["COP", "USD", "XXX"]})}
    r = v.fuera_de_dominio(dfs)
    assert len(r) == 1 and r.iloc[0]["valores"] == ["XXX"]


def test_dimensiones_incluye_total():
    dfs = {"a": pd.DataFrame({"x": [1, 2]}), "b": pd.DataFrame({"y": [1]})}
    r = v.resumen_dimensiones(dfs)
    assert r.iloc[-1]["fuente"] == "TOTAL" and r.iloc[-1]["filas"] == 3

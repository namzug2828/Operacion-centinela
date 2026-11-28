"""Pruebas de los tratamientos de calidad con DataFrames pequeños."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from centinela import calidad as q  # noqa: E402
from centinela import validaciones as val  # noqa: E402


def _dfs():
    s = "string"
    return {
        "proveedores": pd.DataFrame({"id_proveedor": pd.array(["P1", "P1", "P2"], dtype=s)}),
        "ordenes_compra": pd.DataFrame({
            "id_orden": pd.array(["O1", " O2", "O3"], dtype=s),
            "id_proveedor": pd.array(["P1", "P2", "P9999999"], dtype=s),
            "fecha_orden": pd.to_datetime(["2026-01-01", None, "2026-01-03"])}),
        "facturas": pd.DataFrame({"id_proveedor": pd.array(["P1", "P9999999"], dtype=s)}),
        "posiciones_orden": pd.DataFrame({
            "id_orden": pd.array(["O1", "O1", "O1"], dtype=s), "posicion": [10, 10, 20]}),
        "recepciones": pd.DataFrame({
            "id_recepcion": pd.array(["R1", "R1", "R2"], dtype=s),
            "cantidad_recibida": [5.0, 5.0, -2.0]}),
        "incidencias_historicas": pd.DataFrame({
            "id_orden": pd.array(["O1", "O2"], dtype=s),
            "tuvo_incidencia": pd.array([1, None], dtype="Int8"),
            "tipo_incidencia": pd.array(["SOBREFACTURACION", "SIN_INCIDENCIA"], dtype=s)}),
        "detalle_facturas": pd.DataFrame({
            "id_factura": pd.array(["F1", "F1", "F2"], dtype=s),
            "id_orden": pd.array(["O1", "O1", None], dtype=s)}),
    }


def test_strip_de_ids():
    rep = []
    out = q.normalizar_texto(_dfs(), rep)
    assert " O2" not in set(out["ordenes_compra"]["id_orden"])
    assert any(r["fuente"] == "ordenes_compra" and r["filas_afectadas"] == 1 for r in rep)


def test_no_modifica_los_datos_de_entrada():
    d = _dfs()
    q.limpiar(d)
    assert " O2" in set(d["ordenes_compra"]["id_orden"])
    assert len(d["proveedores"]) == 3


def test_elimina_duplicados_exactos_pero_no_en_detalle():
    out, _ = q.limpiar(_dfs())
    assert len(out["proveedores"]) == 2
    assert len(out["posiciones_orden"]) == 2
    assert len(out["recepciones"]) == 2
    assert len(out["detalle_facturas"]) == 3  # el detalle conserva sus filas repetidas


def test_marca_sin_borrar():
    out, _ = q.limpiar(_dfs())
    o = out["ordenes_compra"]
    assert len(o) == 3
    assert o["fecha_invalida"].tolist() == [False, True, False]
    assert o["proveedor_desconocido"].tolist() == [False, False, True]
    assert out["facturas"]["proveedor_desconocido"].tolist() == [False, True]
    assert out["recepciones"]["cantidad_no_positiva"].tolist() == [False, True]
    assert out["detalle_facturas"]["sin_orden"].tolist() == [False, False, True]


def test_imputa_etiqueta_nula_solo_si_sin_incidencia():
    out, _ = q.limpiar(_dfs())
    i = out["incidencias_historicas"]
    assert i["tuvo_incidencia"].tolist() == [1, 0]
    assert i["tuvo_incidencia_imputada"].tolist() == [False, True]


def test_reporte_tiene_una_fila_por_tratamiento():
    _, rep = q.limpiar(_dfs())
    assert {"etapa", "fuente", "columna", "filas_afectadas", "tratamiento"} <= set(rep.columns)
    assert rep["filas_afectadas"].sum() > 0


def test_facturas_que_no_cuadran():
    fac = pd.DataFrame({"id_factura": ["F1", "F2"], "valor_factura": [100.0, 50.0]})
    det = pd.DataFrame({"id_factura": ["F1", "F1", "F2"], "valor_linea": [60.0, 40.0, 10.0]})
    r = val.facturas_que_no_cuadran(fac, det)
    assert r["id_factura"].tolist() == ["F2"]


def test_valor_posicion_incoherente():
    pos = pd.DataFrame({"id_orden": ["O1", "O2"], "posicion": [10, 10],
                        "cantidad_pedida": [2.0, 2.0], "valor_unitario": [10.0, 10.0],
                        "valor_posicion": [20.0, 25.0]})
    assert val.valor_posicion_incoherente(pos)["id_orden"].tolist() == ["O2"]


def test_sobrerrecepcion():
    pos = pd.DataFrame({"id_orden": ["O1"], "posicion": [10], "cantidad_pedida": [5.0]})
    rec = pd.DataFrame({"id_orden": ["O1", "O1"], "posicion": [10, 10], "cantidad_recibida": [3.0, 3.0]})
    assert len(val.recibido_mayor_que_pedido(pos, rec)) == 1

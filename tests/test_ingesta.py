"""Pruebas de la ingesta con CSV sintéticos mínimos (no dependen de los datos reales)."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from centinela.ingesta import cargar_fuente  # noqa: E402


def _escribir(tmp_path, nombre, texto):
    (tmp_path / f"{nombre}.csv").write_text(texto, encoding="utf-8")


ORDENES = (
    "id_orden,fecha_orden,id_proveedor,id_usuario_solicitante,moneda,estado_orden,sociedad\n"
    "OC00000001,2026-06-28,P0000001,U00001,COP,CERRADA,1000\n"
    " OC00000002,2026-13-05,P0000002,U00002,USD,ABIERTA,1100\n"
)


def test_sociedad_se_trata_como_texto(tmp_path):
    _escribir(tmp_path, "ordenes_compra", ORDENES)
    df = cargar_fuente("ordenes_compra", tmp_path)
    assert set(df["sociedad"].astype(str)) == {"1000", "1100"}


def test_fecha_invalida_queda_nat_y_no_se_pierde_la_fila(tmp_path):
    _escribir(tmp_path, "ordenes_compra", ORDENES)
    df = cargar_fuente("ordenes_compra", tmp_path)
    assert len(df) == 2
    assert df["fecha_orden"].isna().sum() == 1
    assert pd.api.types.is_datetime64_any_dtype(df["fecha_orden"])


def test_la_ingesta_no_limpia_los_ids(tmp_path):
    # La limpieza es responsabilidad de calidad.py; la ingesta debe dejar el dato tal cual.
    _escribir(tmp_path, "ordenes_compra", ORDENES)
    df = cargar_fuente("ordenes_compra", tmp_path)
    assert " OC00000002" in set(df["id_orden"])


def test_columnas_faltantes_lanzan_error(tmp_path):
    _escribir(tmp_path, "ordenes_compra", "id_orden,fecha_orden\nOC1,2026-01-01\n")
    with pytest.raises(ValueError, match="faltan"):
        cargar_fuente("ordenes_compra", tmp_path)


def test_archivo_inexistente_lanza_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        cargar_fuente("ordenes_compra", tmp_path)


DETALLE = (
    "id_factura,id_orden,posicion,valor_linea,cantidad_facturada\n"
    "F1,OC1,10.0,100.5,2.5\n"
    "F2,,,50.0,1.0\n"
)


def test_posicion_decimal_con_nulos_pasa_a_entero_nullable(tmp_path):
    _escribir(tmp_path, "detalle_facturas", DETALLE)
    df = cargar_fuente("detalle_facturas", tmp_path)
    assert str(df["posicion"].dtype) == "Int8"
    assert df["posicion"].tolist()[0] == 10
    assert df["posicion"].isna().sum() == 1
    assert df["id_orden"].isna().sum() == 1


def test_posicion_no_entera_falla_en_lugar_de_truncar(tmp_path):
    _escribir(tmp_path, "detalle_facturas",
              "id_factura,id_orden,posicion,valor_linea,cantidad_facturada\nF1,OC1,10.5,1.0,1.0\n")
    with pytest.raises(ValueError, match="no enteros"):
        cargar_fuente("detalle_facturas", tmp_path)

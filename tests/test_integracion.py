"""Pruebas del motor real DuckDB con resultados esperados calculados a mano."""
import sys
from pathlib import Path
from decimal import Decimal
import pandas as pd
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from centinela.integracion import construir_tablas, validar, exportar
from centinela.config import parametros_temporales


def cfg(corte='2026-03-31', inicio='2026-02-01', fin='2026-03-31'):
    return {'fecha_corte':corte, 'poblacion':{'inicio_historico':'2026-01-01','inicio_objetivo':inicio,'fin_objetivo':fin}}

def _dfs():
    d = lambda *f: pd.to_datetime(list(f))
    datos = {
        "ordenes_compra": pd.DataFrame({
            "id_orden": ["O1", "O2"], "fecha_orden": d("2026-01-05", "2026-02-05"),
            "id_proveedor": ["P1", "P9999999"], "id_usuario_solicitante": ["U1", "U2"],
            "moneda": ["COP", "USD"], "estado_orden": ["CERRADA", "ABIERTA"], "sociedad": ["1000", "1100"],
            "fecha_invalida": [False, False], "proveedor_desconocido": [False, True]}),
        "posiciones_orden": pd.DataFrame({
            "id_orden": ["O1", "O1", "O2"], "posicion": [10, 20, 10],
            "cuenta_contable": ["510100"] * 3, "centro_costo": ["CC1"] * 3,
            "cantidad_pedida": [10.0, 5.0, 4.0], "valor_unitario": [100.0, 200.0, 50.0],
            "valor_posicion": [1000.0, 1000.0, 200.0],
            "fecha_entrega_prevista": d("2026-02-01", "2026-02-01", "2026-03-01")}),
        # O1/10 tiene DOS recepciones: un JOIN directo duplicaría su valor
        "recepciones": pd.DataFrame({
            "id_recepcion": ["R1", "R2", "R3"], "id_orden": ["O1", "O1", "O2"], "posicion": [10, 10, 10],
            "fecha_recepcion": d("2026-01-20", "2026-01-25", "2026-02-20"),
            "cantidad_recibida": [4.0, 3.0, 2.0]}),
        "facturas": pd.DataFrame({
            "id_factura": ["F1", "F2", "F3"], "id_proveedor": ["P1", "P1", "P1"],
            "proveedor_desconocido": [False, False, False],
            "estado_factura": ["REGISTRADA", "ANULADA", "PAGADA"], "moneda": ["COP"] * 3,
            "valor_factura": [700.0, 700.0, 50.0],
            "fecha_documento": d("2026-01-30", "2026-01-31", "2026-02-02"),
            "fecha_registro": d("2026-02-01", "2026-02-02", "2026-02-03"),
            "fecha_carga_sistema": d("2026-02-02", "2026-02-03", "2026-02-04")}),
        # F2 (anulada) repite la línea de F1; F3 no tiene orden
        "detalle_facturas": pd.DataFrame({
            "id_factura": ["F1", "F2", "F3"], "id_orden": ["O1", "O1", None], "posicion": [10, 10, None],
            "valor_linea": [700.0, 700.0, 50.0], "cantidad_facturada": [7.0, 7.0, 1.0]}),
        "movimientos_contables": pd.DataFrame({
            "id_movimiento": ["M1", "M2", "M3", "M4"], "id_factura": ["F1", "F2", "F2", "F3"],
            "tipo_movimiento": ["REGISTRO", "REGISTRO", "REVERSO", "REGISTRO"],
            "importe": [700.0, 700.0, -700.0, 50.0],
            "fecha_contabilizacion": d("2026-02-01", "2026-02-02", "2026-02-10", "2026-02-03"),
            "fecha_extraccion": d("2026-02-02", "2026-02-03", "2026-03-12", "2026-03-05")}),
        "incidencias_historicas": pd.DataFrame({"id_orden": ["O1"], "tuvo_incidencia": [1]}),
    }


    datos.update({
        'proveedores': pd.DataFrame({'id_proveedor':['P1'], 'pais':['CO'], 'segmento':['A'], 'estado':['ACTIVO'], 'riesgo_maestro':['BAJO'], 'fecha_alta':d('2025-01-01')}),
        'usuarios_areas': pd.DataFrame({'id_usuario':['U1','U2'], 'area_id':['A','A'], 'area_nombre':['Compras','Compras'], 'nivel_experiencia':['ALTA','BAJA'], 'activo':[1,1]}),
        'catalogo_cuentas': pd.DataFrame({'cuenta_contable':['510100'], 'tipo_cuenta':['GASTO'], 'naturaleza':['BIEN'], 'admite_recepcion':[1]}),
    })
    return datos


def abrir(datos=None, config=None):
    pytest.importorskip('duckdb')
    return construir_tablas(_dfs() if datos is None else datos, cfg() if config is None else config)


def test_config_valida_limites():
    assert str(parametros_temporales(cfg())['corte']) == '2026-03-31'
    with pytest.raises(ValueError):
        parametros_temporales(cfg(corte='2026-02-02'))
    with pytest.raises(ValueError):
        parametros_temporales(cfg(inicio='2026-04-01'))


def test_posiciones_y_ordenes_sin_multiplicacion():
    with abrir() as (con, controles, conciliacion):
        assert con.execute('SELECT COUNT(*), SUM(valor_posicion) FROM posiciones_agg').fetchall()[0] == (3, Decimal('2200.00'))
        assert con.execute("SELECT n_recepciones,cantidad_recibida,n_facturas,cantidad_facturada,valor_facturado_vigente FROM posiciones_agg WHERE id_orden='O1' AND posicion=10").fetchall()[0] == (2,7,2,14,Decimal('700.00'))
        assert con.execute("SELECT n_posiciones,valor_orden,n_facturas_atribuidas,n_facturas_anuladas,neto_contable FROM ordenes_agg WHERE id_orden='O1'").fetchall()[0] == (2,Decimal('2000.00'),2,1,Decimal('700.00'))
        assert controles.ok.all()
        assert conciliacion.filter(like='diferencia_').eq(0).all().all()


def test_facturas_reversos_y_no_atribucion():
    with abrir() as (con, _, _):
        assert con.execute("SELECT n_reversos,neto_contable FROM facturas_agg WHERE id_factura='F2'").fetchall()[0] == (1,Decimal('0.00'))
        assert con.execute("SELECT id_orden,vinculacion FROM facturas_agg WHERE id_factura='F3'").fetchall()[0] == (None,'SIN_ORDEN')
        assert con.execute("SELECT n_facturas_atribuidas,neto_contable FROM ordenes_agg WHERE id_orden='O2'").fetchall()[0] == (0,None)


def test_foto_excluye_por_ambas_fechas_de_disponibilidad():
    datos = _dfs()
    # F1 tiene carga dentro del corte pero fecha de registro futura.
    datos['facturas'].loc[0,'fecha_registro'] = pd.Timestamp('2026-02-03')
    with abrir(datos,cfg(corte='2026-02-02',fin='2026-02-02')) as (con, _, _):
        assert con.execute('SELECT COUNT(*) FROM s_facturas').fetchall()[0][0] == 0
        assert con.execute('SELECT COUNT(*) FROM s_ordenes').fetchall()[0][0] == 1
        assert con.execute('SELECT COUNT(*) FROM posiciones_agg').fetchall()[0][0] == 2
    datos = _dfs()
    datos['movimientos_contables'].loc[0,'fecha_contabilizacion'] = pd.Timestamp('2026-02-03')
    with abrir(datos,cfg(corte='2026-02-02',fin='2026-02-02')) as (con, _, _):
        assert con.execute('SELECT id_factura FROM s_facturas').fetchall() == [('F1',)]
        assert con.execute('SELECT COUNT(*) FROM s_movimientos').fetchall()[0][0] == 0
    with abrir(_dfs(),cfg(corte='2026-02-10',fin='2026-02-10')) as (con, _, _):
        assert con.execute('SELECT id_movimiento FROM s_movimientos ORDER BY 1').fetchall() == [('M1',),('M2',)]


def test_poblacion_parametrizada_y_etiqueta_separada():
    with abrir() as (con, _, _):

        assert con.execute(
            'SELECT * FROM poblacion ORDER BY id_orden'
        ).fetchall() == [('O1', 'HISTORICA'), ('O2', 'CANDIDATA')]

        assert con.execute(
            'SELECT * FROM etiquetas'
        ).fetchall() == [('O1', 1)]

        # Obtener el esquema y consumir el resultado.
        cursor = con.execute(
            'SELECT * FROM ordenes_agg LIMIT 0'
        )

        columnas = [c[0] for c in cursor.description]
        cursor.fetchall()

        # Verificar que no haya etiquetas en los predictores.
        assert 'etiqueta_incidencia' not in columnas

    with abrir(config=cfg(inicio='2026-01-01')) as (con, _, _):

        assert con.execute("""
            SELECT COUNT(*)
            FROM poblacion
            WHERE poblacion = 'CANDIDATA'
        """).fetchall()[0][0] == 2


def test_multiorden_y_moneda_distinta():
    datos = _dfs()
    datos['detalle_facturas'] = pd.concat([datos['detalle_facturas'],pd.DataFrame({'id_factura':['F1'],'id_orden':['O2'],'posicion':[10],'valor_linea':[50.0],'cantidad_facturada':[1.0]})],ignore_index=True)
    with abrir(datos) as (con, _, _):
        assert con.execute("SELECT id_orden,vinculacion FROM facturas_agg WHERE id_factura='F1'").fetchall()[0] == (None,'MULTIORDEN')
        assert con.execute("SELECT n_lineas_moneda_distinta,valor_facturado FROM posiciones_agg WHERE id_orden='O2'").fetchall()[0] == (1,Decimal('0.00'))


def test_control_detecta_un_centavo_y_clave_duplicada():

    # Comprobar que los controles detectan diferencias monetarias.
    with abrir() as (con, _, _):

        con.execute("""
            UPDATE ordenes_agg
            SET valor_orden = valor_orden + 0.01
            WHERE id_orden = 'O1'
        """).fetchall()

        with pytest.raises(
            ValueError,
            match='Controles de integración'
        ):
            validar(con)

    # Comprobar que se detectan claves primarias duplicadas.
    datos = _dfs()

    datos['proveedores'] = pd.concat(
        [datos['proveedores']] * 2,
        ignore_index=True
    )

    with pytest.raises(
        ValueError,
        match='Clave nula o duplicada'
    ):
        with abrir(datos):
            pass


def test_exporta_parquet_decimal(tmp_path):
    with abrir() as (con, controles, conciliacion):
        exportar(con,tmp_path,controles,conciliacion)
        assert (tmp_path/'ordenes.parquet').exists()
        tipo=con.execute('DESCRIBE SELECT valor_orden FROM read_parquet(?)',[str(tmp_path/'ordenes.parquet')]).fetchall()[0][1]
        assert tipo.startswith('DECIMAL')

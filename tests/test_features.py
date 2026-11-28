"""Pruebas de señales y agregación, independientes del motor SQL."""
import sys
from pathlib import Path
from decimal import Decimal
import pandas as pd
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from centinela.features import (construir_posiciones, construir_facturas, consolidar,
                                validar_features, resumen_alertas, diagnostico_etiquetas)

CORTE = pd.Timestamp('2026-03-31')
D = Decimal


def posiciones():
    return pd.DataFrame(dict(id_orden=['O1']*3, posicion=[10,20,30], moneda=['COP']*3,
        cantidad_pedida=[10.,10.,10.], cantidad_recibida=[12.,0.,2.],
        cantidad_facturada_vigente=[12.,0.,0.], valor_posicion=[D('100.00')]*3,
        valor_facturado_vigente=[D('120.01'),D('0.00'),D('0.00')],
        n_lineas_moneda_distinta=[0,1,0], n_lineas_estado_desconocido=[0,0,0],
        n_facturas_vigentes=[1,1,0], n_recepciones=[1,0,1], n_recepciones_no_positivas=[0,0,0],
        fecha_entrega_prevista=pd.to_datetime(['2026-03-01','2026-04-01','2026-03-01']),
        admite_recepcion=[1,1,0]))


def facturas():
    return pd.DataFrame(dict(id_factura=['F1','F2','F3'],id_orden=['O1','O1','O1'],
        vinculacion=['ASIGNABLE','ASIGNABLE','MULTIORDEN'],moneda=['COP']*3,
        estado_factura=['REGISTRADA','ANULADA','REGISTRADA'],valor_factura=[D('120.00')]*3,
        valor_detalle=[D('120.01'),D('120.00'),D('1.00')],neto_contable=[D('100.00'),D('0.00'),None],
        n_movimientos=[1,2,0],n_reversos=[0,1,0],n_recontabilizaciones=[0,0,0],n_lineas=[1]*3,
        fecha_registro=pd.to_datetime(['2026-03-01']*3),fecha_carga_sistema=pd.to_datetime(['2026-03-02']*3),id_proveedor=['P1']*3))


def base():
    return pd.DataFrame(dict(id_orden=['O1','O2'],poblacion=['CANDIDATA','HISTORICA'],
        fecha_orden=pd.to_datetime(['2026-03-01','2026-01-01']),moneda=['COP']*2,
        valor_orden=[D('300.00'),None],n_posiciones=[3,0],n_facturas_vinculadas=[3,0],
        n_facturas_atribuidas=[2,0],n_facturas_proveedor_distinto=[0,0],n_facturas_moneda_distinta=[0,0],
        n_pos_cuenta_desconocida=[0,0],proveedor_desconocido=[False,False],usuario_desconocido=[False,False]))


def excepciones():
    return pd.DataFrame(dict(id_orden=['O1','O1'],id_factura=['F3','F3'],vinculacion=['MULTIORDEN']*2))


def test_posiciones_alertas_y_no_evaluable():
    p = construir_posiciones(posiciones(),CORTE)
    assert p.sobrerrecepcion.tolist() == [True,False,False]
    assert p.loc[0,'exceso_facturado'] == D('20.01')
    assert pd.isna(p.loc[1,'sobrefacturacion_importe'])
    assert not p.loc[1,'entrega_vencida_incompleta']
    assert p.loc[1,'factura_sin_recepcion_admitida']
    assert pd.isna(p.loc[2,'entrega_vencida_incompleta'])


def test_tolerancia_tecnica_configurable():
    p = posiciones()
    p.loc[0,'cantidad_recibida'] = 10.00001
    assert construir_posiciones(p,CORTE,1e-6).loc[0,'sobrerrecepcion']
    assert not construir_posiciones(p,CORTE,1e-4).loc[0,'sobrerrecepcion']


def test_facturas_alertas_reverso_y_anulacion():
    f = construir_facturas(facturas())
    assert f.loc[0,'descuadre_detalle'] and f.loc[0,'descuadre_contable']
    assert f.loc[1,'con_reversos'] and not f.loc[1,'anulada_saldo_pendiente']
    assert pd.isna(f.loc[1,'descuadre_detalle'])
    assert f.loc[2,'vigente_sin_movimientos'] and pd.isna(f.loc[2,'descuadre_contable'])


def test_consolidacion_y_excepciones():
    x = consolidar(base(),construir_posiciones(posiciones(),CORTE),construir_facturas(facturas()),excepciones(),CORTE).set_index('id_orden')
    assert len(x)==2 and x.index.is_unique
    assert x.loc['O1','n_pos_sobrerrecepcion']==1
    assert x.loc['O1','n_fac_descuadre_detalle']==1
    assert x.loc['O1','eval_fac_descuadre_detalle']==1
    assert x.loc['O1','n_facturas_lineas_no_asignables']==1
    assert x.loc['O2','eval_fac_descuadre_detalle']==0
    assert pd.isna(x.loc['O2','n_fac_descuadre_detalle'])
    assert 'etiqueta_incidencia' not in x.columns
    r = resumen_alertas(x.loc[x.poblacion.eq('CANDIDATA')]).set_index('regla')
    assert r.loc['pos_sobrerrecepcion','frecuencia_evaluable']==1
    x.loc['O1','n_pos_sobrerrecepcion']=99
    with pytest.raises(ValueError,match='Conteos incoherentes'):
        validar_features(x)


def test_etiquetas_desconocidas_no_son_negativas():
    h = diagnostico_etiquetas(base(),pd.DataFrame({'id_orden':['O2'],'etiqueta_incidencia':[None]}))
    assert h.loc['2026-01','ordenes']==1 and h.loc['2026-01','etiquetadas']==0
    assert pd.isna(h.loc['2026-01','incidencias'])

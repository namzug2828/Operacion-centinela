"""Pruebas de la política V2 y del detector real, sin motor SQL."""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from test_features import base, posiciones, facturas, excepciones, CORTE
from centinela.features import consolidar, construir_posiciones, construir_facturas
from centinela.priorizacion import puntuar, ordenar, combinar, enriquecer_antiguedad
from centinela.anomalias import detectar, ML, matriz_ml, TAMANIO, percentil_estricto
from centinela.scoring import calcular_ranking, resultado_final, configuracion_scoring, COLUMNAS_SALIDA


def datos():
    return consolidar(base(), construir_posiciones(posiciones(), CORTE),
                       construir_facturas(facturas()), excepciones(), CORTE)


def test_reglas_gracia_y_saturacion():
    x = enriquecer_antiguedad(datos(), facturas(), CORTE)
    x = pd.concat([x.iloc[[0]]]*3, ignore_index=True)
    x['id_orden'] = ['A','B','C']
    x['n_pos_entrega_vencida_incompleta'] = 1
    x['eval_pos_entrega_vencida_incompleta'] = 1
    x['max_dias_vencimiento'] = [7,8,60]
    x['n_pos_factura_sin_recepcion_admitida'] = 0
    x['n_pos_sobrerrecepcion'] = 0
    b = puntuar(x).set_index('id_orden')
    assert b.riesgo_recepcion.tolist() == [0,7.13,14]
    assert b.n_alertas_en_gracia.loc['A'] >= 1
    assert b.puntaje_prioridad.between(0,100).all()


def test_hibrido_limites_y_no_evaluable():
    x = enriquecer_antiguedad(datos(), facturas(), CORTE)
    b = pd.concat([ordenar(puntuar(x)).iloc[[0]]]*5, ignore_index=True)
    b['id_orden'] = list('ABCDE')
    b['puntaje_prioridad'] = [0.,45.,100.,20.,0.]
    s = pd.DataFrame({'id_orden':list('ABCDE'), 'percentil_if':[1.,.975,1.,np.nan,.95], 'evidencia_if':['x']*5})
    z = combinar(b,s,beta_sin_reglas=.10,explicar=False).set_index('id_orden').reindex(b.id_orden)
    assert z.puntaje_prioridad.tolist() == [10.,50.5,100.,20.,0.]
    assert z.nivel_prioridad.iloc[0] == 'MEDIA'
    assert percentil_estricto([1,1,2],[1,2,3]).tolist() == [0.,2/3,1.]


def test_configuracion_y_umbrales_invalidos():
    assert configuracion_scoring({})[0] == 'hibrido_proceso_condicionado'
    with pytest.raises(ValueError,match='prioridad ALTA'):
        configuracion_scoring({'priorizacion':{'isolation_forest':{'beta_sin_reglas':.20}}})
    with pytest.raises(ValueError,match='gravedad'):
        configuracion_scoring({'priorizacion':{'parametros_reglas':{'gracia_entrega_dias':70}}})
    with pytest.raises(ValueError,match='Pesos inválidos'):
        configuracion_scoring({'priorizacion':{'pesos_reglas':{'n_fac_anulada_saldo_pendiente':100}}})


def test_detector_real_proceso_reproducible_y_grupos_pequenos():
    x = enriquecer_antiguedad(datos(),facturas(),CORTE)
    x = pd.concat([x.iloc[[0]]]*151,ignore_index=True)
    x['id_orden'] = [f'O{i:03}' for i in range(len(x))]
    x['max_dias_vencimiento'] = np.arange(len(x))%30
    x.loc[150,'moneda'] = 'USD'
    conf = {**ML,'n_estimators':20,'n_jobs':1}
    a,_=detectar(x,conf,incluir_tamanio=False)
    b,_=detectar(x.sample(frac=1,random_state=8),conf,incluir_tamanio=False)
    pd.testing.assert_frame_equal(a,b)
    assert a.percentil_if.notna().sum()==150
    assert a.iloc[-1].estado_if=='GRUPO_PEQUENO'
    assert pd.isna(a.iloc[-1].percentil_if)
    assert not set(TAMANIO)&set(matriz_ml(x,False))


def test_ranking_poblacion_y_esquema():
    x=datos()
    h,b,c,m=calcular_ranking(x,facturas(),CORTE,{})
    assert h.id_orden.tolist()==['O1']
    assert h.puntaje_prioridad.tolist()==b.puntaje_prioridad.tolist()
    assert m['n_evaluadas_if']==0
    assert list(resultado_final(h,'2026-04-01'))==COLUMNAS_SALIDA
    r,_,_,_=calcular_ranking(x,facturas(),CORTE,{'priorizacion':{'modelo':'reglas_v2'}})
    pd.testing.assert_frame_equal(r,b)
    x['etiqueta_incidencia']=1
    with pytest.raises(ValueError,match='Etiquetas presentes'):
        calcular_ranking(x,facturas(),CORTE,{})


def test_sin_candidatas():
    x=datos(); x['poblacion']='HISTORICA'
    r,_,_,_=calcular_ranking(x,facturas(),CORTE,{})
    assert resultado_final(r).empty


def test_exportacion_real_parquet_csv(tmp_path):
    pytest.importorskip('pyarrow')
    import json
    from centinela.scoring import generar_priorizacion
    foto=tmp_path/'foto'; (foto/'exploracion').mkdir(parents=True)
    params={'corte':CORTE.date(),'inicio_historico':pd.Timestamp('2026-01-01').date(),
            'inicio_objetivo':pd.Timestamp('2026-02-01').date(),'fin_objetivo':CORTE.date()}
    (foto/'parametros.json').write_text(json.dumps(params,default=str))
    datos().to_parquet(foto/'exploracion/features_ordenes.parquet',index=False)
    facturas().to_parquet(foto/'facturas.parquet',index=False)
    cfg={'rutas':{'salida':tmp_path/'output'}}
    csv=generar_priorizacion(foto,params,cfg)
    df=pd.read_csv(csv)
    assert list(df)==COLUMNAS_SALIDA and df.id_orden.tolist()==['O1']
    assert (foto/'priorizacion/ranking_auditoria.parquet').exists()
    assert (foto/'priorizacion/parametros_priorizacion.json').exists()

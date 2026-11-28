"""Ejecución de scoring de cierre, sin utilizar etiquetas de incidencias."""
from pathlib import Path
from datetime import datetime, timezone, timedelta
import json
import math
import pandas as pd
import numpy as np
import sklearn
from centinela.features import validar_features
from centinela.priorizacion import (PARAM, POLITICA, NIVELES, puntuar, ordenar,
                                   enriquecer_antiguedad, combinar)
from centinela.anomalias import ML, detectar, matriz_ml

COLUMNAS_SALIDA = ['id_orden','puntaje_prioridad','nivel_prioridad','razon_principal',
                   'explicacion_para_negocio','fecha_generacion']
COLUMNAS_FACTURA = ['id_orden','vinculacion','estado_factura','n_movimientos',
                    'fecha_registro','fecha_carga_sistema']
PROHIBIDAS = {'etiqueta_incidencia','tuvo_incidencia','tipo_incidencia','severidad',
              'estado_gestion','fecha_cierre_incidencia','tuvo_incidencia_imputada'}


def configuracion_scoring(cfg):
    conf = cfg.get('priorizacion', {})
    modo = conf.get('modelo', 'hibrido_proceso_condicionado')
    if modo not in {'reglas_v2','hibrido_proceso_condicionado'}:
        raise ValueError('Modelo de priorización desconocido')
    p = {**PARAM, **conf.get('parametros_reglas', {})}
    m = {**ML, **conf.get('isolation_forest', {})}
    if set(p) != set(PARAM) or set(m) != set(ML):
        raise ValueError('Parámetro de scoring desconocido')
    if not all(isinstance(v, (int,float)) and not isinstance(v,bool) and math.isfinite(v) for v in p.values()):
        raise ValueError('Parámetros de reglas no numéricos o no finitos')
    if not (0 <= p['gracia_entrega_dias'] < p['entrega_saturacion_dias'] and
            0 <= p['gracia_contable_dias'] < p['contable_saturacion_dias'] and p['exceso_relativo_saturacion'] > 0):
        raise ValueError('Parámetros de gravedad inválidos')
    for k in ['semilla','n_estimators','max_samples','min_grupo','n_jobs']:
        if not isinstance(m[k], int) or isinstance(m[k], bool):
            raise ValueError(f'{k} debe ser entero')
    if not (0 <= m['semilla'] <= 2**32-3 and m['n_estimators'] >= 1 and m['max_samples'] >= 2 and m['min_grupo'] >= 9 and m['n_jobs'] >= 1):
        raise ValueError('Parámetros de Isolation Forest inválidos')
    if not (0 < m['percentil_alerta'] < 1 and 0 <= m['beta_sin_reglas'] <= m['beta'] <= 1):
        raise ValueError('Umbral o aporte de ML inválido')
    limites = m['limites_edad']
    if len(limites)<2 or limites[0]!=0 or not all(math.isfinite(v) for v in limites) or not all(a<b for a,b in zip(limites,limites[1:])):
        raise ValueError('Cohortes de edad inválidas')
    niveles = conf.get('niveles', NIVELES)
    if len(niveles)!=6 or niveles[0]!=0 or niveles[-1]<=100 or niveles[-2]>100 or not all(math.isfinite(v) for v in niveles) or not all(a<b for a,b in zip(niveles,niveles[1:])):
        raise ValueError('Niveles de prioridad inválidos')
    if modo == 'hibrido_proceso_condicionado' and round(100*m['beta_sin_reglas'],2)>=niveles[2]:
        raise ValueError('ML sin puntos de reglas no debe alcanzar prioridad ALTA')
    politica = POLITICA.copy()
    pesos = conf.get('pesos_reglas', {})
    if set(pesos)-set(politica.columna):
        raise ValueError('Regla desconocida en pesos_reglas')
    politica['puntos'] = [pesos.get(c,v) for c,v in zip(politica.columna,politica.puntos)]
    if not politica.puntos.map(lambda v: isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) and v>=0).all() or abs(politica.groupby('dimension').puntos.max().sum()-100)>1e-9:
        raise ValueError('Pesos inválidos: máximos por dimensión deben sumar 100')
    return modo,p,m,niveles,politica


def calcular_ranking(features, facturas, corte, cfg):
    """Devuelve ranking, baseline, cobertura y parámetros; no lee etiquetas."""
    if PROHIBIDAS & set(features):
        raise ValueError('Etiquetas presentes en características')
    validar_features(features)
    modo,p,m,niveles,politica = configuracion_scoring(cfg)
    x = features.loc[features.poblacion.eq('CANDIDATA')].copy()
    x = enriquecer_antiguedad(x,facturas,corte)
    if x.empty:
        b = pd.DataFrame(columns=COLUMNAS_SALIDA[:-1])
        ranking = b.copy()
        cobertura = pd.DataFrame(columns=['grupo','n','n_puntuadas'])
    else:
        b = ordenar(puntuar(x,politica=politica,niveles=niveles,parametros=p))
        if modo == 'hibrido_proceso_condicionado':
            scores,cobertura = detectar(x,m,explicar=True,incluir_tamanio=False)
            ranking = combinar(b,scores,beta=m['beta'],q=m['percentil_alerta'],
                               beta_sin_reglas=m['beta_sin_reglas'],niveles=niveles)
        else:
            ranking = b.copy()
            cobertura = pd.DataFrame(columns=['grupo','n','n_puntuadas'])
    meta = {'modelo':modo,'fecha_corte':str(corte),'reglas':p,'niveles':list(niveles),
            'pesos_reglas':dict(zip(politica.columna,politica.puntos)), 'isolation_forest':m,
            'variables_if':list(matriz_ml(x,incluir_tamanio=False).columns) if modo!='reglas_v2' else [],
            'versiones':{'sklearn':sklearn.__version__,'pandas':pd.__version__,'numpy':np.__version__},
            'n_candidatas':len(x),'n_evaluadas_if':int(ranking['percentil_if'].notna().sum()) if 'percentil_if' in ranking else 0,
            'etiquetas_en_ajuste':False,'evaluacion_predictiva':False}
    if set(ranking.id_orden)!=set(x.id_orden) or not ranking.id_orden.is_unique:
        raise ValueError('Ranking no conserva población candidata')
    return ranking,b,cobertura,meta


def resultado_final(ranking, fecha_generacion=None):
    fecha = fecha_generacion or datetime.now(timezone(timedelta(hours=-5))).date().isoformat()
    final = ranking.assign(fecha_generacion=fecha)[COLUMNAS_SALIDA].copy()
    if not (final.id_orden.is_unique and final.notna().all().all() and
            final.puntaje_prioridad.between(0,100).all() and final.puntaje_prioridad.is_monotonic_decreasing):
        raise ValueError('Resultado final inválido')
    return final


def generar_priorizacion(ruta, params, cfg):
    ruta = Path(ruta)
    esperado = {k:str(v) if v is not None else None for k,v in params.items()}
    if params['corte'] is None or json.loads((ruta/'parametros.json').read_text(encoding='utf8')) != esperado:
        raise ValueError('Se requiere una foto consistente con el corte')
    x = pd.read_parquet(ruta/'exploracion/features_ordenes.parquet')
    f = pd.read_parquet(ruta/'facturas.parquet', columns=COLUMNAS_FACTURA)
    ranking,baseline,cobertura,meta = calcular_ranking(x,f,params['corte'],cfg)
    final = resultado_final(ranking)
    auditoria = ruta/'priorizacion'; auditoria.mkdir(exist_ok=True)
    ranking.to_parquet(auditoria/'ranking_auditoria.parquet',index=False)
    baseline.to_parquet(auditoria/'ranking_reglas_v2.parquet',index=False)
    cobertura.to_csv(auditoria/'cobertura_if.csv',index=False)
    niveles = pd.concat([baseline.nivel_prioridad.value_counts().rename('reglas_v2'),
                         ranking.nivel_prioridad.value_counts().rename('modelo_final')],axis=1).fillna(0).astype(int)
    niveles.to_csv(auditoria/'comparacion_niveles.csv',index_label='nivel_prioridad')
    meta['poblacion']=esperado
    meta['fecha_generacion']=final.fecha_generacion.iloc[0] if len(final) else datetime.now(timezone(timedelta(hours=-5))).date().isoformat()
    (auditoria/'parametros_priorizacion.json').write_text(json.dumps(meta,indent=2,ensure_ascii=False,default=str),encoding='utf8')
    salida=Path(cfg['rutas']['salida']); salida.mkdir(parents=True,exist_ok=True)
    destino=salida/'resultado_priorizacion.csv'
    tmp=salida/'resultado_priorizacion.csv.tmp'
    final.to_csv(tmp,index=False,encoding='utf-8')
    tmp.replace(destino)
    return destino

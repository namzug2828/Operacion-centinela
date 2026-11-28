"""Indicadores validados en notebook 04; no calcula puntajes ni entrena modelos."""
from pathlib import Path
from decimal import Decimal
import json
import math
import pandas as pd
import numpy as np

# Leer únicamente las columnas necesarias de las tablas grandes.
pos_cols = ['id_orden','posicion','moneda','cantidad_pedida','cantidad_recibida','cantidad_facturada_vigente','valor_posicion','valor_facturado_vigente','n_lineas_moneda_distinta','n_lineas_estado_desconocido','n_facturas_vigentes','n_recepciones','n_recepciones_no_positivas','fecha_entrega_prevista','admite_recepcion']
fac_cols = ['id_factura','id_orden','vinculacion','moneda','estado_factura','valor_factura','valor_detalle','neto_contable','n_movimientos','n_reversos','n_recontabilizaciones','n_lineas','fecha_registro','fecha_carga_sistema','id_proveedor']

EPS_CANT = 1e-6
CERO = Decimal('0.00')
def alerta(condicion, evaluable):
    return condicion.astype('boolean').where(evaluable.fillna(False), pd.NA)

def construir_posiciones(p, corte, eps_cant=EPS_CANT):
    p = p.copy()
    ped, rec, facq = p.cantidad_pedida, p.cantidad_recibida, p.cantidad_facturada_vigente
    entrega = pd.to_datetime(p.fecha_entrega_prevista)
    cant_ok = ped.notna() & rec.notna() & ped.gt(0)
    admite = p.admite_recepcion.eq(1)
    recep_ok = cant_ok & admite
    factura_ok = p.n_lineas_estado_desconocido.eq(0)
    comparables = factura_ok & p.n_lineas_moneda_distinta.eq(0) & p.moneda.notna() & p.valor_posicion.notna() & p.valor_facturado_vigente.notna() & p.valor_posicion.gt(CERO)
    p['sobrerrecepcion'] = alerta(rec-ped > eps_cant, cant_ok)
    p['entrega_vencida_incompleta'] = alerta((entrega<corte) & (ped-rec>eps_cant), recep_ok & entrega.notna())
    p['factura_sin_recepcion_admitida'] = alerta(p.n_facturas_vigentes.gt(0) & p.n_recepciones.eq(0), admite & factura_ok)
    p['cantidad_sobrefacturada'] = alerta(facq-ped>eps_cant, factura_ok & ped.notna() & ped.gt(0) & facq.notna())
    p['sobrefacturacion_importe'] = alerta(p.valor_facturado_vigente.fillna(CERO).gt(p.valor_posicion.fillna(CERO)), comparables)
    p['recepcion_no_positiva'] = alerta(p.n_recepciones_no_positivas.gt(0), p.n_recepciones_no_positivas.notna())
    p['moneda_distinta_linea'] = alerta(p.n_lineas_moneda_distinta.gt(0), p.n_lineas_moneda_distinta.notna())
    p['estado_factura_desconocido'] = alerta(p.n_lineas_estado_desconocido.gt(0), p.n_lineas_estado_desconocido.notna())
    p['exceso_facturado'] = (p.valor_facturado_vigente.fillna(CERO)-p.valor_posicion.fillna(CERO)).clip(lower=CERO).where(comparables)
    p['dias_vencimiento'] = (corte-entrega).dt.days.clip(lower=0).where(recep_ok & entrega.notna() & (ped-rec>eps_cant))
    return p


def construir_facturas(f):
    f = f.copy()
    vigente = f.estado_factura.notna() & f.estado_factura.ne('ANULADA')
    anulada = f.estado_factura.eq('ANULADA')
    con_mov = f.n_movimientos.gt(0)
    comparable = f.valor_factura.notna() & f.neto_contable.notna() & f.moneda.notna() & con_mov
    f['descuadre_detalle'] = alerta(f.valor_factura.ne(f.valor_detalle), vigente & f.n_lineas.gt(0) & f.valor_factura.notna() & f.valor_detalle.notna())
    f['vigente_sin_movimientos'] = alerta(vigente & ~con_mov, f.estado_factura.notna() & f.n_movimientos.notna())
    f['descuadre_contable'] = alerta(f.valor_factura.ne(f.neto_contable), vigente & comparable)
    f['anulada_saldo_pendiente'] = alerta(f.neto_contable.ne(CERO), anulada & f.neto_contable.notna() & con_mov)
    f['con_reversos'] = alerta(f.n_reversos.gt(0), f.n_reversos.notna())
    f['con_recontabilizaciones'] = alerta(f.n_recontabilizaciones.gt(0), f.n_recontabilizaciones.notna())
    f['dias_carga'] = (pd.to_datetime(f.fecha_carga_sistema)-pd.to_datetime(f.fecha_registro)).dt.days
    return f


reglas_pos = ['sobrerrecepcion','entrega_vencida_incompleta','factura_sin_recepcion_admitida','cantidad_sobrefacturada','sobrefacturacion_importe','recepcion_no_positiva','moneda_distinta_linea','estado_factura_desconocido']
reglas_fac = ['descuadre_detalle','vigente_sin_movimientos','descuadre_contable','anulada_saldo_pendiente','con_reversos','con_recontabilizaciones']

def agregar_alertas(df, reglas, prefijo):
    g = df.groupby('id_orden', observed=True, sort=False)
    positivos = g[reglas].sum(min_count=1).add_prefix(f'n_{prefijo}_')
    evaluables = g[reglas].count().add_prefix(f'eval_{prefijo}_')
    return positivos.join(evaluables).reset_index()


def consolidar(base, p, f, ex, corte):
    p_agg = agregar_alertas(p, reglas_pos, 'pos')
    p_extra = p.groupby('id_orden',observed=True).agg(exceso_facturado=('exceso_facturado',lambda s:s.sum(min_count=1)), max_dias_vencimiento=('dias_vencimiento','max')).reset_index()
    f_asig = f.loc[f.vinculacion.eq('ASIGNABLE') & f.id_orden.notna()]
    f_agg = agregar_alertas(f_asig, reglas_fac, 'fac')
    ex_agg = (ex.loc[ex.vinculacion.ne('ASIGNABLE') & ex.id_orden.notna()].groupby('id_orden',observed=True).id_factura.nunique().rename('n_facturas_lineas_no_asignables').reset_index())
    # Selección explícita: no introducir estados actuales de maestros como predictores históricos.
    cols_base = ['id_orden','poblacion','fecha_orden','moneda','valor_orden','n_posiciones','n_facturas_vinculadas','n_facturas_atribuidas','n_facturas_proveedor_distinto','n_facturas_moneda_distinta','n_pos_cuenta_desconocida','proveedor_desconocido','usuario_desconocido']
    features = base[cols_base].copy()
    for tabla in [p_agg,p_extra,f_agg,ex_agg]:
        features = features.merge(tabla,on='id_orden',how='left',validate='one_to_one')
    for col in features.filter(regex='^(n_pos_|n_fac_|eval_)').columns:
        if col.startswith('eval_'):
            features[col] = features[col].fillna(0).astype('Int64')
        elif col in p_agg.columns or col in f_agg.columns:
            features[col] = features[col].astype('Int64')
    features['n_facturas_lineas_no_asignables'] = features.n_facturas_lineas_no_asignables.fillna(0).astype('Int64')
    features['antiguedad_dias'] = (corte-pd.to_datetime(features.fecha_orden)).dt.days
    if len(features)!=len(base) or not features.id_orden.is_unique:
        raise ValueError("Granularidad de features incorrecta")
    if {'etiqueta_incidencia','tuvo_incidencia','tipo_incidencia','severidad','estado_gestion','fecha_cierre_incidencia'} & set(features.columns):
        raise ValueError('Etiquetas en features')
    validar_features(features)
    return features

reglas = [f"pos_{r}" for r in reglas_pos]+[f"fac_{r}" for r in reglas_fac]

def validar_features(features):
    for r in reglas:
        n, e = features[f'n_{r}'], features[f'eval_{r}']
        if not ((n.dropna()>=0).all() and (n.fillna(0)<=e).all()):
            raise ValueError(f"Conteos incoherentes: {r}")
        if not n[e.eq(0)].isna().all():
            raise ValueError(f"Alerta sin evaluables: {r}")
    if not features.antiguedad_dias.dropna().ge(0).all():
        raise ValueError("Antigüedad negativa")

def resumen_alertas(df):
    filas=[]
    for r in reglas:
        evaluable = df[f'eval_{r}'].gt(0)
        positiva = df[f'n_{r}'].gt(0).fillna(False)
        ne, np_ = int(evaluable.sum()), int(positiva.sum())
        filas.append({'regla':r,'ordenes_positivas':np_,'ordenes_evaluables':ne,'cobertura':ne/len(df) if len(df) else np.nan,'frecuencia_evaluable':np_/ne if ne else np.nan})
    return pd.DataFrame(filas).sort_values('ordenes_positivas',ascending=False)

def diagnostico_etiquetas(base, etiquetas):
    hist = base.loc[base.poblacion.eq('HISTORICA'),['id_orden','fecha_orden']].merge(etiquetas,on='id_orden',how='left',validate='one_to_one')
    if not hist.etiqueta_incidencia.dropna().isin([0,1]).all():
        raise ValueError("Etiqueta inválida")
    hist['mes'] = pd.to_datetime(hist.fecha_orden).dt.to_period('M').astype(str)
    hist['etiqueta_incidencia'] = hist.etiqueta_incidencia.astype('Int64')
    res_hist = hist.groupby('mes').etiqueta_incidencia.agg(ordenes='size',etiquetadas='count',incidencias=lambda s:s.sum(min_count=1))
    res_hist['tasa_entre_etiquetadas'] = res_hist.incidencias/res_hist.etiquetadas.replace(0,np.nan)
    return res_hist


def cargar_foto(ruta, params):
    ruta = Path(ruta)
    esperado = {k: str(v) if v is not None else None for k,v in params.items()}
    if json.loads((ruta/'parametros.json').read_text(encoding='utf-8')) != esperado:
        raise ValueError('La foto no corresponde a la configuración actual')
    ordenes = pd.read_parquet(ruta/'ordenes.parquet')
    pos = pd.read_parquet(ruta/'posiciones.parquet', columns=pos_cols)
    fac = pd.read_parquet(ruta/'facturas.parquet', columns=fac_cols)
    poblacion = pd.read_parquet(ruta/'poblacion.parquet')
    etiquetas = pd.read_parquet(ruta/'etiquetas.parquet')
    ex = pd.read_parquet(ruta/'detalle_no_atribuible.parquet', columns=['id_orden','id_factura','vinculacion'])
    for df, keys in [(ordenes,['id_orden']), (pos,['id_orden','posicion']), (fac,['id_factura']), (poblacion,['id_orden']), (etiquetas,['id_orden'])]:
        if df.duplicated(keys).any() or not df[keys].notna().all().all():
            raise ValueError(f'Clave inválida: {keys}')
    if set(poblacion.id_orden) != set(ordenes.id_orden):
        raise ValueError('Población y órdenes no coinciden')
    return ordenes.merge(poblacion,on='id_orden',validate='one_to_one'), pos, fac, etiquetas, ex


def generar_features(ruta, params, eps_cant=EPS_CANT):
    if params['corte'] is None:
        raise ValueError('Se requiere fecha de corte para generar características')
    if not math.isfinite(eps_cant) or eps_cant < 0:
        raise ValueError('Tolerancia técnica inválida')
    corte = pd.Timestamp(params['corte'])
    base, pos, fac, etiquetas, ex = cargar_foto(ruta, params)
    p = construir_posiciones(pos, corte, eps_cant)
    f = construir_facturas(fac)
    features = consolidar(base,p,f,ex,corte)
    resumen = resumen_alertas(features.loc[features.poblacion.eq('CANDIDATA')])
    res_hist = diagnostico_etiquetas(base, etiquetas)
    return exportar_features(ruta, corte, eps_cant, features, resumen, res_hist)


def exportar_features(ruta, corte, eps_cant, features, resumen, res_hist):
    validar_features(features)
    destino = Path(ruta)/'exploracion'
    destino.mkdir(exist_ok=True)
    features.to_parquet(destino/'features_ordenes.parquet',index=False)
    resumen.to_csv(destino/'resumen_alertas.csv',index=False)
    res_hist.to_csv(destino/'diagnostico_etiquetas.csv')
    (destino/'supuestos_features.json').write_text(json.dumps({'fecha_corte':str(corte.date()),'tolerancia_tecnica_cantidad':eps_cant,'admite_recepcion_es_proxy':True,'moneda_contable_asumida':True,'foto_historica_apta_entrenamiento':False},indent=2),encoding='utf-8')
    return destino

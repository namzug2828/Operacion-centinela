"""Scoring V2 y combinación condicionada, extraídos del notebook 06 V2."""
import numpy as np
import pandas as pd
from centinela.features import reglas

REGLAS = [
 ('contable','n_fac_anulada_saldo_pendiente',30,'Factura anulada con saldo contable','facturas'),
 ('contable','n_fac_descuadre_contable',25,'Descuadre entre factura y neto contable','facturas'),
 ('contable','n_fac_vigente_sin_movimientos',20,'Factura vigente sin movimientos contables','facturas'),
 ('facturacion','n_pos_sobrefacturacion_importe',25,'Facturación superior al pedido','posiciones'),
 ('facturacion','n_pos_cantidad_sobrefacturada',20,'Cantidad facturada superior al pedido','posiciones'),
 ('recepcion','n_pos_factura_sin_recepcion_admitida',20,'Factura sin recepción en cuenta que la admite','posiciones'),
 ('recepcion','n_pos_sobrerrecepcion',15,'Recepción superior al pedido','posiciones'),
 ('recepcion','n_pos_entrega_vencida_incompleta',12,'Entrega vencida e incompleta','posiciones'),
 ('datos','n_facturas_proveedor_distinto',20,'Proveedor de factura distinto al de orden','facturas'),
 ('datos','n_facturas_lineas_no_asignables',20,'Facturas con líneas no asignables','facturas'),
 ('datos','n_fac_descuadre_detalle',18,'Descuadre entre cabecera y detalle','facturas'),
 ('datos','n_pos_moneda_distinta_linea',16,'Moneda de línea distinta a la orden','posiciones'),
 ('datos','n_facturas_moneda_distinta',16,'Moneda de factura distinta a la orden','facturas'),
 ('datos','n_pos_estado_factura_desconocido',12,'Estado de factura desconocido','posiciones'),
 ('datos','n_pos_cuenta_desconocida',10,'Cuenta contable desconocida','posiciones'),
 ('datos','proveedor_desconocido',10,'Proveedor desconocido','flag'),
 ('datos','usuario_desconocido',8,'Usuario desconocido','flag'),
 ('reproceso','n_fac_con_recontabilizaciones',5,'Recontabilizaciones','facturas'),
 ('reproceso','n_fac_con_reversos',4,'Reversos contables','facturas'),
 ('reproceso','n_pos_recepcion_no_positiva',3,'Recepciones no positivas','posiciones'),
]

POLITICA_V1 = pd.DataFrame(REGLAS,columns=['dimension','columna','puntos','razon','unidad'])

NIVELES_V1 = [0, 15, 35, 60, 80, 101]

ETIQUETAS = ['BAJA','MEDIA','ALTA','MUY_ALTA','CRITICA']

PESOS_V2 = [25,20,12,30,28,25,18,14,15,15,14,12,12,9,8,8,6,5,4,3]

POLITICA = POLITICA_V1.assign(puntos=PESOS_V2)

NIVELES = [0,5,20,40,65,101]

PARAM = {
    'gracia_entrega_dias': 7,
    'entrega_saturacion_dias': 60,
    'gracia_contable_dias': 7,
    'contable_saturacion_dias': 30,
    'exceso_relativo_saturacion': 0.20,
}

def enriquecer_antiguedad(X, fac, corte):
    cols = ['id_orden','vinculacion','estado_factura','n_movimientos','fecha_registro','fecha_carga_sistema']
    f = fac[cols].copy()
    f = f.loc[f.vinculacion.eq('ASIGNABLE') & f.id_orden.notna() &
              f.estado_factura.notna() & f.estado_factura.ne('ANULADA') & f.n_movimientos.eq(0)].copy()
    fechas = f[['fecha_registro','fecha_carga_sistema']].apply(pd.to_datetime)
    disponible = fechas.max(axis=1).where(fechas.notna().all(axis=1))
    f['dias'] = (pd.Timestamp(corte)-disponible).dt.days
    assert f.dias.dropna().ge(0).all()
    edad = f.groupby('id_orden',observed=True).dias.max().rename('max_dias_factura_sin_mov')
    return X.merge(edad,on='id_orden',how='left',validate='one_to_one')

def numero(s):
    return pd.to_numeric(s,errors='raise').astype(float)

def proporcion(n,e):
    return numero(n).div(numero(e).where(numero(e)>0)).clip(0,1)

def rampa(dias,gracia,saturacion):
    return ((numero(dias)-gracia)/(saturacion-gracia)).clip(0,1)

def puntuar(df, politica=POLITICA, niveles=NIVELES, parametros=PARAM, graduado=True, explicar=True):
    d=df.reset_index(drop=True)
    if d.id_orden.isna().any() or not d.id_orden.is_unique: raise ValueError('Clave inválida')
    vals=pd.DataFrame({col:numero(d[col]) for col in politica.columna})
    if vals.lt(0).any().any(): raise ValueError('Conteos negativos')
    activos=vals.gt(0)
    pesos=politica.set_index('columna').puntos
    factores=activos.astype(float)
    entrega='n_pos_entrega_vencida_incompleta'; sinmov='n_fac_vigente_sin_movimientos'
    importe='n_pos_sobrefacturacion_importe'; cantidad='n_pos_cantidad_sobrefacturada'
    exceso=numero(d.exceso_facturado).div(numero(d.valor_orden).where(numero(d.valor_orden)>0)).clip(lower=0)
    exceso=exceso.where(activos[importe])
    fr_ent=proporcion(d[entrega],d.eval_pos_entrega_vencida_incompleta)
    fr_cant=proporcion(d[cantidad],d.eval_pos_cantidad_sobrefacturada)
    edad_ent=numero(d.max_dias_vencimiento); edad_fac=numero(d.max_dias_factura_sin_mov)
    if graduado:
        # Gracia estricta: al día 7 aún no puntúa; a partir del día 8 aumenta.
        ramp=rampa(edad_ent,parametros['gracia_entrega_dias'],parametros['entrega_saturacion_dias'])
        factores[entrega]=(activos[entrega]*(0.25+0.50*ramp+0.25*fr_ent.fillna(0)).where(edad_ent.gt(parametros['gracia_entrega_dias']),0)).where(edad_ent.notna(),activos[entrega]*0.5)
        ramp=rampa(edad_fac,parametros['gracia_contable_dias'],parametros['contable_saturacion_dias'])
        factores[sinmov]=(activos[sinmov]*(0.35+0.65*ramp).where(edad_fac.gt(parametros['gracia_contable_dias']),0)).where(edad_fac.notna(),activos[sinmov]*0.5)
        factores[importe]=activos[importe]*(0.7+0.3*(exceso/parametros['exceso_relativo_saturacion']).clip(0,1).fillna(0))
        factores[cantidad]=activos[cantidad]*(0.7+0.3*fr_cant.fillna(0))
    puntos=factores.mul(pesos).round(2)
    grupos=list(politica.groupby('dimension',sort=False))
    dim=pd.DataFrame({g:puntos[t.columna.tolist()].max(axis=1) for g,t in grupos})
    score=dim.sum(axis=1).round(2)
    info=politica.set_index('columna')
    principal=puntos.idxmax(axis=1)
    out=pd.DataFrame({'id_orden':d.id_orden,'puntaje_prioridad':score})
    out['nivel_prioridad']=pd.cut(score,bins=niveles,labels=ETIQUETAS,right=False).astype('string')
    out['razon_principal']=principal.map(info.razon).where(score.gt(0),'Sin alertas positivas detectadas')
    en_gracia=activos & puntos.eq(0)
    out.loc[score.eq(0)&activos.any(axis=1),'razon_principal']='Alertas dentro del margen de gracia'
    out['reglas_evaluables']=d[[f'eval_{r}' for r in reglas]].gt(0).sum(axis=1)
    out['n_alertas_activas']=activos.sum(axis=1)
    out['n_alertas_en_gracia']=en_gracia.sum(axis=1)
    out['exceso_relativo']=exceso
    out['dias_atraso']=edad_ent.where(activos[entrega])
    out['dias_sin_contabilizar']=edad_fac.where(activos[sinmov])
    out['n_posiciones_dominantes']=0
    out['n_facturas_dominantes']=0
    ganadoras={g:puntos[t.columna.tolist()].idxmax(axis=1) for g,t in grupos}
    for g,_ in grupos:
        gan=ganadoras[g]
        for col in info.index:
            unidad=info.at[col,'unidad']; m=gan.eq(col)&dim[g].gt(0)
            if unidad in ['posiciones','facturas']:
                out.loc[m,'n_'+unidad+'_dominantes']+=vals.loc[m,col].astype(int)
    # Los conteos dominantes son sumas de evidencias, no número de objetos únicos.
    if explicar:
        textos=[]
        for i in range(len(d)):
            evid=[]
            for g,_ in grupos:
                pts=dim.at[i,g]
                if pts<=0: continue
                col=ganadoras[g].iat[i]; r=info.loc[col]
                detalle='' if r.unidad=='flag' else f' ({int(vals.at[i,col])} {r.unidad})'
                extra=''
                if graduado and col==entrega: extra=f'; atraso máximo {edad_ent.iat[i]:.0f} días' if pd.notna(edad_ent.iat[i]) else '; antigüedad desconocida'
                if graduado and col==sinmov: extra=f'; disponible hace {edad_fac.iat[i]:.0f} días' if pd.notna(edad_fac.iat[i]) else '; antigüedad desconocida'
                if graduado and col==importe: extra=f'; exceso/valor de orden {exceso.iat[i]:.1%}' if pd.notna(exceso.iat[i]) else '; exceso relativo no evaluable'
                evid.append(f'{r.razon}{detalle}{extra}: {pts:.2f} puntos')
            texto='; '.join(evid) or 'Sin señales puntuadas'
            if en_gracia.iloc[i].any(): texto+='; señales sin puntos por gracia: '+', '.join(info.loc[en_gracia.columns[en_gracia.iloc[i]],'razon'])
            texto+=f'. Señales principales evaluables: {out.reglas_evaluables.iat[i]}/{len(reglas)}; no evaluable no confirma normalidad.'
            textos.append(texto)
        out['explicacion_para_negocio']=textos
    assert out.puntaje_prioridad.between(0,100).all()
    assert out.nivel_prioridad.notna().all()
    return pd.concat([out,dim.add_prefix('riesgo_')],axis=1)

DESEMPATE=['puntaje_prioridad','exceso_relativo','n_alertas_activas','n_facturas_dominantes','n_posiciones_dominantes','dias_atraso','dias_sin_contabilizar']

def ordenar(p, negocio=True):
    p=p.copy()
    # Sin señales positivas no hay criterio de riesgo para separar observaciones.
    sin_alertas = p.n_alertas_activas.eq(0)
    for col in DESEMPATE[1:]:
        if col != "n_alertas_activas": p.loc[sin_alertas,col]=np.nan
    claves=DESEMPATE if negocio else ['puntaje_prioridad']
    return p.sort_values(claves+['id_orden'],ascending=[False]*len(claves)+[True],na_position='last').reset_index(drop=True)

def combinar(base, scores, beta=0.20, q=0.95, explicar=True, beta_sin_reglas=None, niveles=NIVELES):
    if not (0<=beta<=1 and 0<q<1): raise ValueError('Parámetros híbridos inválidos')
    if beta_sin_reglas is None: beta_sin_reglas=beta
    if not 0<=beta_sin_reglas<=beta: raise ValueError('Límite sin reglas inválido')
    assert set(base.id_orden)==set(scores.id_orden)
    r=base.merge(scores,on='id_orden',validate='one_to_one')
    r['puntaje_reglas']=r.puntaje_prioridad
    r['nivel_reglas']=r.nivel_prioridad
    r['intensidad_if']=((r.percentil_if-q)/(1-q)).clip(0,1).fillna(0)
    r['beta_aplicado']=np.where(r.puntaje_reglas.gt(0),beta,beta_sin_reglas)
    r['puntaje_prioridad']=(r.puntaje_reglas+r.beta_aplicado*(100-r.puntaje_reglas)*r.intensidad_if).round(2)
    r['aporte_if']=(r.puntaje_prioridad-r.puntaje_reglas).round(2)
    r['nivel_prioridad']=pd.cut(r.puntaje_prioridad,bins=niveles,labels=ETIQUETAS,right=False).astype('string')
    if explicar:
        aumenta=r.aporte_if.gt(0)
        solo=aumenta & r.puntaje_reglas.eq(0)
        r.loc[solo,'razon_principal']='Patrón atípico multivariado (revisión exploratoria)'
        for i in r.index[aumenta]:
            evidencia=r.at[i,'evidencia_if']
            if pd.isna(evidencia): evidencia='Sin evidencia marginal disponible'
            r.at[i,'explicacion_para_negocio']+=f" Rareza frente a órdenes comparables: percentil {r.at[i,'percentil_if']:.1%}; aporte adicional {r.at[i,'aporte_if']:.2f} puntos. Evidencia descriptiva: {evidencia}. No confirma incidencia."
        noeval=r.percentil_if.isna()
        r.loc[noeval,'explicacion_para_negocio']+=' IF no evaluable; se conserva el puntaje de reglas.'
    assert r.puntaje_prioridad.between(0,100).all() and r.aporte_if.ge(0).all()
    assert r.loc[r.percentil_if.isna(),'aporte_if'].eq(0).all()
    assert r.loc[r.puntaje_reglas.eq(0),'puntaje_prioridad'].le(round(100*beta_sin_reglas,2)).all()
    assert r.loc[r.percentil_if.fillna(0).le(q),'aporte_if'].eq(0).all()
    return r.sort_values(DESEMPATE+['percentil_if','id_orden'],ascending=[False]*(len(DESEMPATE)+1)+[True],na_position='last').reset_index(drop=True)

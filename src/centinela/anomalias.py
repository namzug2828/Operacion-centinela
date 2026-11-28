"""Isolation Forest contemporáneo con ajuste cruzado y calibración por cohortes."""
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.model_selection import KFold
from centinela.features import reglas
from centinela.priorizacion import numero, proporcion

ML = {
    'semilla': 42, 'n_estimators': 100, 'max_samples': 256,
    'min_grupo': 150, 'percentil_alerta': 0.95, 'beta': 0.20,
    'limites_edad': [0,31,61,91,181,366,1000000],
    'n_jobs': 2, 'beta_sin_reglas': 0.10,
}

TAMANIO = ['log_valor_orden','log_n_posiciones','log_n_facturas_atribuidas','log_n_facturas_vinculadas']

def matriz_ml(d, incluir_tamanio=True):
    m = pd.DataFrame(index=d.index)
    for c in ['valor_orden','n_posiciones','n_facturas_atribuidas','n_facturas_vinculadas']:
        s = numero(d[c]); m['log_'+c] = np.log1p(s.where(s.ge(0)))
    for r in reglas:
        m['fr_'+r] = proporcion(d[f'n_{r}'],d[f'eval_{r}'])
    for c,den in [('n_facturas_proveedor_distinto','n_facturas_atribuidas'),('n_facturas_moneda_distinta','n_facturas_atribuidas'),('n_facturas_lineas_no_asignables','n_facturas_vinculadas'),('n_pos_cuenta_desconocida','n_posiciones')]:
        # No recortar aquí: una razón >1 amerita diagnóstico, no ocultarla.
        m['fr_'+c] = numero(d[c]).div(numero(d[den]).where(numero(d[den]).gt(0)))
    m['exceso_relativo'] = numero(d.exceso_facturado).div(numero(d.valor_orden).where(numero(d.valor_orden).gt(0))).clip(lower=0)
    for c in ['max_dias_vencimiento','max_dias_factura_sin_mov']:
        s=numero(d[c]); m['log_'+c]=np.log1p(s.where(s.ge(0)))
    return (m if incluir_tamanio else m.drop(columns=TAMANIO)).replace([np.inf,-np.inf],np.nan)

def grupos_ml(d, conf=ML):
    edad=pd.cut(numero(d.antiguedad_dias),bins=conf['limites_edad'],right=False)
    n=numero(d.n_facturas_vinculadas)
    etapa=pd.Series(np.where(n.gt(0),'CON_FACTURA','SIN_FACTURA'),index=d.index).where(n.notna() & n.ge(0))
    moneda=d.moneda.astype('string').where(d.moneda.isin(['COP','USD','EUR']))
    return pd.DataFrame({'moneda':moneda,'edad':edad.astype('string'),'etapa':etapa},index=d.index)

def preparar_fold(train, cal, test):
    # Ajuste de imputación solo con el conjunto de entrenamiento.
    columnas=train.columns[train.notna().any()]
    med=train[columnas].median()
    def transformar(d):
        z=d[columnas]
        return pd.concat([z.fillna(med),z.isna().astype(float).add_prefix('na_')],axis=1)
    a,b,c=map(transformar,(train,cal,test))
    utiles=a.columns[a.nunique().gt(1)]
    return a[utiles],b[utiles],c[utiles]

def percentil_estricto(ref, x):
    ref=np.sort(np.asarray(ref,dtype=float))
    if not len(ref): raise ValueError('Calibración vacía')
    return np.searchsorted(ref,np.asarray(x,dtype=float),side='left')/len(ref)

def evidencias_descriptivas(train, test, nombres):
    # Desviación marginal observada vs ajuste. NO atribución causal ni SHAP.
    # Los NA se omiten en la evidencia marginal; no se rellenan con valores ficticios.
    colas=[]; textos=[]
    for col in nombres:
        a=train[col].dropna().to_numpy(float); x=test[col].to_numpy(float)
        if len(a)<10: continue
        a.sort(); valid=np.isfinite(x)
        inferior=np.searchsorted(a,x,side='right')/len(a)
        superior=(len(a)-np.searchsorted(a,x,side='left'))/len(a)
        cola=np.minimum(inferior,superior)
        direccion=np.where(inferior<superior,'bajo','alto')
        # Empates centrales/constantes no se presentan como extremos.
        cola=np.where(valid,cola,1.0)
        colas.append(cola)
        textos.append([f'{col}={v:.4g} ({dr}; cola {p:.1%})' if ok else '' for v,dr,p,ok in zip(x,direccion,cola,valid)])
    if not colas: return ['Sin extremos marginales identificados']*len(test)
    a=np.asarray(colas).T
    res=[]
    for i in range(len(test)):
        idx=np.argsort(a[i],kind='stable')[:2]
        res.append('; '.join(textos[j][i] for j in idx if a[i,j]<=0.10) or 'Sin extremos marginales identificados; patrón posiblemente multivariado')
    return res

def detectar(d, conf=ML, explicar=True, incluir_tamanio=True):
    assert d.id_orden.notna().all() and d.id_orden.is_unique
    d=d.sort_values('id_orden').reset_index(drop=True)
    m=matriz_ml(d, incluir_tamanio=incluir_tamanio); grupos=grupos_ml(d,conf)
    out=pd.DataFrame({'id_orden':d.id_orden,'score_if_crudo':np.nan,'percentil_if':np.nan,'estado_if':'SIN_GRUPO_VALIDO','grupo_if':pd.Series(pd.NA,index=d.index,dtype='string'),'fold_if':pd.Series(pd.NA,index=d.index,dtype='Int64'),'evidencia_if':pd.Series(pd.NA,index=d.index,dtype='string')})
    resumen=[]
    for clave, idx in grupos.dropna().groupby(['moneda','edad','etapa'],observed=True,sort=True).groups.items():
        idx=np.asarray(idx); nombre=' | '.join(map(str,clave))
        out.loc[idx,'grupo_if']=nombre
        if len(idx)<conf['min_grupo']:
            out.loc[idx,'estado_if']='GRUPO_PEQUENO'; resumen.append({'grupo':nombre,'n':len(idx),'n_puntuadas':0}); continue
        bloques=[idx[test] for _,test in KFold(3,shuffle=True,random_state=conf['semilla']).split(idx)]
        for i in range(3):
            test, cal, train=bloques[i],bloques[(i+1)%3],bloques[(i+2)%3]
            assert not (set(test)&set(cal) or set(test)&set(train) or set(cal)&set(train))
            a,b,c=preparar_fold(m.loc[train],m.loc[cal],m.loc[test])
            if a.shape[1]==0:
                out.loc[test,'estado_if']='SIN_VARIACION'; continue
            model=IsolationForest(n_estimators=conf['n_estimators'],max_samples=min(conf['max_samples'],len(a)),contamination='auto',random_state=conf['semilla']+i,n_jobs=conf['n_jobs'])
            model.fit(a)
            ref=-model.score_samples(b); raw=-model.score_samples(c)
            if not np.isfinite(ref).all() or not np.isfinite(raw).all(): raise ValueError('Score IF no finito')
            if np.ptp(ref)<=1e-12:
                out.loc[test,'estado_if']='CALIBRACION_SIN_VARIACION'; continue
            out.loc[test,'score_if_crudo']=raw
            out.loc[test,'percentil_if']=percentil_estricto(ref,raw)
            out.loc[test,'estado_if']='EVALUADA'; out.loc[test,'fold_if']=i
            if explicar:
                extremos=test[out.loc[test,'percentil_if'].to_numpy()>conf['percentil_alerta']]
                if len(extremos): out.loc[extremos,'evidencia_if']=evidencias_descriptivas(m.loc[train],m.loc[extremos],[x for x in a if not x.startswith('na_')])
        resumen.append({'grupo':nombre,'n':len(idx),'n_puntuadas':int(out.loc[idx,'percentil_if'].notna().sum())})
    assert out.percentil_if.dropna().between(0,1).all() and out.id_orden.is_unique
    return out,pd.DataFrame(resumen,columns=['grupo','n','n_puntuadas'])

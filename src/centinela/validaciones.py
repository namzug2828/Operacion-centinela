"""Controles de coherencia entre fuentes. Cada función devuelve las filas que FALLAN
(vacío = el control pasa), de modo que se puedan usar en notebooks, pipeline y pruebas."""
from __future__ import annotations

import numpy as np
import pandas as pd


def valor_posicion_incoherente(posiciones: pd.DataFrame, tolerancia: float = 1.0) -> pd.DataFrame:
    """Posiciones donde valor_posicion != cantidad_pedida * valor_unitario."""
    esperado = posiciones["cantidad_pedida"] * posiciones["valor_unitario"]
    dif = (posiciones["valor_posicion"] - esperado).abs()
    return posiciones.loc[dif > tolerancia, ["id_orden", "posicion", "valor_posicion"]].assign(
        esperado=esperado[dif > tolerancia], diferencia=dif[dif > tolerancia])


def facturas_que_no_cuadran(facturas: pd.DataFrame, detalle: pd.DataFrame,
                            tolerancia: float = 1.0) -> pd.DataFrame:
    """Facturas cuyo valor de cabecera no coincide con la suma de sus líneas de detalle."""
    suma = detalle.groupby("id_factura", observed=True)["valor_linea"].sum().rename("suma_detalle")
    m = facturas[["id_factura", "valor_factura"]].merge(suma, on="id_factura", how="left")
    m["suma_detalle"] = m["suma_detalle"].fillna(0.0)
    m["diferencia"] = (m["valor_factura"] - m["suma_detalle"]).abs()
    return m[m["diferencia"] > tolerancia].reset_index(drop=True)


def lineas_con_moneda_distinta(ordenes: pd.DataFrame, facturas: pd.DataFrame,
                               detalle: pd.DataFrame) -> pd.DataFrame:
    """Líneas de detalle cuya factura está en una moneda distinta a la de su orden."""
    d = detalle.dropna(subset=["id_orden"])[["id_factura", "id_orden"]].drop_duplicates()
    d = d.merge(ordenes[["id_orden", "moneda"]], on="id_orden").merge(
        facturas[["id_factura", "moneda"]], on="id_factura", suffixes=("_orden", "_factura"))
    return d[d["moneda_orden"].astype(str) != d["moneda_factura"].astype(str)]


def recibido_mayor_que_pedido(posiciones: pd.DataFrame, recepciones: pd.DataFrame) -> pd.DataFrame:
    """Posiciones donde la suma recibida supera lo pedido (sobrerrecepción)."""
    rec = recepciones.groupby(["id_orden", "posicion"], observed=True)["cantidad_recibida"].sum().rename(
        "recibida").reset_index()
    m = posiciones[["id_orden", "posicion", "cantidad_pedida"]].merge(rec, on=["id_orden", "posicion"])
    return m[m["recibida"] > m["cantidad_pedida"] + 1e-6]


def controles_integracion(con) -> pd.DataFrame:
    """Controles por clave sobre las tablas DuckDB, sin materializar datos en Pandas."""
    controles = []
    def control(nombre, sql):
        errores = int(con.execute(sql).fetchall()[0][0])
    
        controles.append({
            "control": nombre,
            "errores": errores,
            "ok": errores == 0
        })
    for tabla, fuente, clave in [("posiciones_agg", "s_posiciones", "id_orden, posicion"),
                                 ("facturas_agg", "s_facturas", "id_factura"),
                                 ("ordenes_agg", "s_ordenes", "id_orden")]:
        control(f"{tabla}: diferencia de filas", f"SELECT ABS((SELECT COUNT(*) FROM {tabla})-(SELECT COUNT(*) FROM {fuente}))")
        control(f"{tabla}: claves repetidas", f"SELECT COUNT(*) FROM (SELECT {clave} FROM {tabla} GROUP BY {clave} HAVING COUNT(*)>1) s")
        control(f"{tabla}: claves perdidas", f"SELECT COUNT(*) FROM (SELECT {clave} FROM {fuente} EXCEPT SELECT {clave} FROM {tabla}) s")

    control("posición: pedido y valor original por clave", """SELECT COUNT(*) FROM s_posiciones s JOIN posiciones_agg p
     ON s.id_orden=p.id_orden AND s.posicion=p.posicion
     WHERE s.cantidad_pedida IS DISTINCT FROM p.cantidad_pedida OR s.valor_posicion IS DISTINCT FROM p.valor_posicion""")
    control("posición: recepción por clave", """WITH a AS (SELECT id_orden,posicion,COUNT(*) n,SUM(cantidad_recibida) v
     FROM s_recepciones GROUP BY id_orden,posicion)
     SELECT COUNT(*) FROM posiciones_agg p LEFT JOIN a ON p.id_orden=a.id_orden AND p.posicion=a.posicion
     WHERE p.n_recepciones<>COALESCE(a.n,0) OR
           ABS(p.cantidad_recibida-COALESCE(a.v,0))>0.000001 OR
           (a.n IS NOT NULL AND (p.cantidad_recibida IS NULL)<>(a.v IS NULL))""")
    control("posición: líneas y facturado por clave", """WITH a AS (SELECT id_orden,posicion,COUNT(*) n,
     SUM(cantidad_facturada) cant,SUM(CASE WHEN moneda_factura=moneda_orden THEN valor_linea ELSE 0 END) val,
     SUM(CASE WHEN estado_factura<>'ANULADA' THEN cantidad_facturada ELSE 0 END) cant_vig,
     SUM(CASE WHEN moneda_factura=moneda_orden AND estado_factura<>'ANULADA' THEN valor_linea ELSE 0 END) val_vig
     FROM puente_detalle WHERE vinculacion='ASIGNABLE' GROUP BY id_orden,posicion)
     SELECT COUNT(*) FROM posiciones_agg p LEFT JOIN a ON p.id_orden=a.id_orden AND p.posicion=a.posicion
     WHERE p.n_lineas_factura<>COALESCE(a.n,0) OR ABS(p.cantidad_facturada-COALESCE(a.cant,0))>0.000001
     OR ABS(p.valor_facturado-COALESCE(a.val,0))>0 OR ABS(p.cantidad_facturada_vigente-COALESCE(a.cant_vig,0))>0.000001
     OR ABS(p.valor_facturado_vigente-COALESCE(a.val_vig,0))>0
     OR (a.n IS NOT NULL AND ((p.cantidad_facturada IS NULL)<>(a.cant IS NULL) OR (p.valor_facturado IS NULL)<>(a.val IS NULL)
     OR (p.cantidad_facturada_vigente IS NULL)<>(a.cant_vig IS NULL) OR (p.valor_facturado_vigente IS NULL)<>(a.val_vig IS NULL)))""")
    control("factura: líneas y detalle por clave", """WITH a AS (SELECT id_factura,COUNT(*) n,SUM(valor_linea) v FROM s_detalle GROUP BY id_factura)
     SELECT COUNT(*) FROM facturas_agg f LEFT JOIN a ON f.id_factura=a.id_factura
     WHERE f.n_lineas<>COALESCE(a.n,0) OR ABS(f.valor_detalle-a.v)>0 OR (f.valor_detalle IS NULL)<>(a.v IS NULL)""")
    control("factura: movimientos y neto por clave", """WITH a AS (SELECT id_factura,COUNT(*) n,SUM(importe) v FROM s_movimientos GROUP BY id_factura)
     SELECT COUNT(*) FROM facturas_agg f LEFT JOIN a ON f.id_factura=a.id_factura
     WHERE f.n_movimientos<>COALESCE(a.n,0) OR ABS(f.neto_contable-a.v)>0 OR (f.neto_contable IS NULL)<>(a.v IS NULL)""")
    control("factura: valor cabecera por clave", """SELECT COUNT(*) FROM s_facturas s JOIN facturas_agg f ON s.id_factura=f.id_factura
     WHERE s.valor_factura IS DISTINCT FROM f.valor_factura""")
    control("orden: valor pedido y facturado por clave", """WITH a AS (SELECT id_orden,COUNT(*) n,SUM(valor_posicion) v,SUM(valor_facturado) f,
     SUM(valor_facturado_vigente) fv,SUM(n_recepciones) r FROM posiciones_agg GROUP BY id_orden)
     SELECT COUNT(*) FROM ordenes_agg o LEFT JOIN a ON o.id_orden=a.id_orden
     WHERE o.n_posiciones<>COALESCE(a.n,0) OR o.n_recepciones<>COALESCE(a.r,0) OR ABS(o.valor_orden-a.v)>0
     OR ABS(o.valor_facturado-a.f)>0 OR ABS(o.valor_facturado_vigente-a.fv)>0
     OR (o.valor_orden IS NULL)<>(a.v IS NULL) OR (o.valor_facturado IS NULL)<>(a.f IS NULL)
     OR (o.valor_facturado_vigente IS NULL)<>(a.fv IS NULL)""")
    control("orden: facturas y contabilidad por clave", """WITH a AS (SELECT f.id_orden,COUNT(*) n,SUM(f.n_movimientos) mov,
     SUM(CASE WHEN f.moneda=o.moneda THEN f.neto_contable END) v,
     SUM(CASE WHEN f.moneda=o.moneda THEN f.valor_factura END) vf
     FROM facturas_agg f JOIN s_ordenes o ON f.id_orden=o.id_orden GROUP BY f.id_orden)
     SELECT COUNT(*) FROM ordenes_agg o LEFT JOIN a ON o.id_orden=a.id_orden
     WHERE o.n_facturas_atribuidas<>COALESCE(a.n,0) OR o.n_movimientos<>COALESCE(a.mov,0)
     OR ABS(o.neto_contable-a.v)>0 OR ABS(o.valor_cabeceras_facturas-a.vf)>0
     OR (o.neto_contable IS NULL)<>(a.v IS NULL) OR (o.valor_cabeceras_facturas IS NULL)<>(a.vf IS NULL)""")
    control("detalle: líneas conservadas en el puente", "SELECT ABS((SELECT COUNT(*) FROM s_detalle)-(SELECT COUNT(*) FROM puente_detalle))")
    control("movimientos: filas conservadas", "SELECT ABS((SELECT COUNT(*) FROM s_movimientos)-(SELECT COALESCE(SUM(n_movimientos),0) FROM facturas_agg))")
    control("recepciones: atribuibles conservadas", """SELECT ABS((SELECT COUNT(*) FROM s_recepciones r JOIN s_posiciones p ON r.id_orden=p.id_orden AND r.posicion=p.posicion)-(SELECT COALESCE(SUM(n_recepciones),0) FROM posiciones_agg))""")
    return pd.DataFrame(controles)

def conciliacion_monedas(con, consulta: str) -> pd.DataFrame:
    """Conserva Decimal: .df() convertiría los importes a float64."""
    cursor = con.execute(consulta)
    columnas = [c[0] for c in cursor.description]
    return pd.DataFrame(cursor.fetchall(), columns=columnas)


def exigir_controles(controles, conciliacion):
    fallos = controles.loc[~controles.ok]
    if not fallos.empty:
        raise ValueError("Controles de integración fallidos:\n" + fallos.to_string(index=False))
    diferencias = ["diferencia_pedido", "diferencia_facturado", "diferencia_neto"]
    if not conciliacion[diferencias].eq(0).all().all():
        raise ValueError("Conciliación monetaria fallida:\n" + conciliacion.to_string(index=False))

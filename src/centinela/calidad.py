"""Calidad de datos: limpia lo que es seguro limpiar y MARCA lo demás.

Principios:
- Solo se eliminan duplicados exactos de fuentes cuya llave primaria no admite repetición.
- Todo lo dudoso se conserva y se marca con una columna booleana, para que las reglas
  posteriores decidan qué hacer y el dato original no se pierda.
- Cada tratamiento queda en un reporte (fuente, columna, filas afectadas) para auditar.
"""
from __future__ import annotations

import logging

import pandas as pd

log = logging.getLogger(__name__)

# Fuentes cuya llave primaria no admite repetición y donde los duplicados son filas idénticas.
# detalle_facturas NO está aquí: no tiene llave y sus filas repetidas suman al total de la factura.
FUENTES_CON_DUPLICADOS = ["proveedores", "posiciones_orden", "recepciones", "incidencias_historicas"]


def _anotar(reporte: list, etapa: str, fuente: str, columna: str, filas: int, tratamiento: str):
    reporte.append({"etapa": etapa, "fuente": fuente, "columna": columna,
                    "filas_afectadas": int(filas), "tratamiento": tratamiento})


def _es_texto(serie: pd.Series) -> bool:
    return pd.api.types.is_string_dtype(serie) and not isinstance(serie.dtype, pd.CategoricalDtype)


def normalizar_texto(dfs: dict[str, pd.DataFrame], reporte: list) -> dict[str, pd.DataFrame]:
    """Quita espacios al inicio y al final de todas las columnas de texto (ids y códigos)."""
    salida = dict(dfs)
    for nombre, df in dfs.items():
        copia = None
        for c in df.columns:
            if not _es_texto(df[c]):
                continue
            limpio = df[c].str.strip()
            cambiados = int((df[c].notna() & (df[c] != limpio)).sum())
            if cambiados:
                copia = df.copy() if copia is None else copia
                copia[c] = limpio
                _anotar(reporte, "normalizar", nombre, c, cambiados, "strip de espacios")
        if copia is not None:
            salida[nombre] = copia
    return salida


def eliminar_duplicados_exactos(dfs: dict[str, pd.DataFrame], reporte: list,
                                fuentes: list[str] = FUENTES_CON_DUPLICADOS) -> dict[str, pd.DataFrame]:
    """Elimina filas completamente repetidas en las fuentes indicadas (deja la primera)."""
    salida = dict(dfs)
    for nombre in fuentes:
        df = dfs[nombre]
        repetidas = int(df.duplicated().sum())
        if repetidas:
            salida[nombre] = df.drop_duplicates().reset_index(drop=True)
            _anotar(reporte, "duplicados", nombre, "(fila completa)", repetidas,
                    "eliminar duplicado exacto")
    return salida


def marcar_problemas(dfs: dict[str, pd.DataFrame], reporte: list) -> dict[str, pd.DataFrame]:
    """Agrega columnas booleanas que señalan filas problemáticas, sin eliminarlas."""
    salida = dict(dfs)
    maestro = set(dfs["proveedores"]["id_proveedor"].dropna())

    # Fecha de orden imposible: queda NaT (ya lo hizo la ingesta) y se marca.
    o = dfs["ordenes_compra"].copy()
    o["fecha_invalida"] = o["fecha_orden"].isna()
    o["proveedor_desconocido"] = ~o["id_proveedor"].isin(maestro)
    salida["ordenes_compra"] = o
    _anotar(reporte, "marcar", "ordenes_compra", "fecha_invalida", o["fecha_invalida"].sum(),
            "marcar fecha imposible (queda nula)")
    _anotar(reporte, "marcar", "ordenes_compra", "proveedor_desconocido",
            o["proveedor_desconocido"].sum(), "marcar proveedor ausente del maestro")

    f = dfs["facturas"].copy()
    f["proveedor_desconocido"] = ~f["id_proveedor"].isin(maestro)
    salida["facturas"] = f
    _anotar(reporte, "marcar", "facturas", "proveedor_desconocido",
            f["proveedor_desconocido"].sum(), "marcar proveedor ausente del maestro")

    # Recepciones con cantidad <= 0: se conservan con su signo (puede ser un ajuste) y se marcan.
    r = dfs["recepciones"].copy()
    r["cantidad_no_positiva"] = r["cantidad_recibida"] <= 0
    salida["recepciones"] = r
    _anotar(reporte, "marcar", "recepciones", "cantidad_no_positiva",
            r["cantidad_no_positiva"].sum(), "marcar cantidad recibida <= 0")

    # Etiqueta nula con tipo SIN_INCIDENCIA: se asume 0 y se deja constancia de la imputación.
    i = dfs["incidencias_historicas"].copy()
    nula_sin_inc = i["tuvo_incidencia"].isna() & (i["tipo_incidencia"] == "SIN_INCIDENCIA")
    i["tuvo_incidencia_imputada"] = nula_sin_inc
    i.loc[nula_sin_inc, "tuvo_incidencia"] = 0
    salida["incidencias_historicas"] = i
    _anotar(reporte, "marcar", "incidencias_historicas", "tuvo_incidencia", nula_sin_inc.sum(),
            "imputar 0 si el tipo es SIN_INCIDENCIA y marcar")

    # Líneas de factura sin orden: no se pueden atribuir a ninguna orden.
    d = dfs["detalle_facturas"].copy()
    d["sin_orden"] = d["id_orden"].isna()
    salida["detalle_facturas"] = d
    _anotar(reporte, "marcar", "detalle_facturas", "sin_orden", d["sin_orden"].sum(),
            "marcar línea sin orden (no atribuible)")
    return salida


def limpiar(dfs: dict[str, pd.DataFrame]) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    """Aplica todos los tratamientos en orden. Devuelve (fuentes limpias, reporte de trazabilidad).

    El orden importa: primero se normaliza el texto, porque un espacio puede ocultar
    duplicados o romper cruces.
    """
    reporte: list = []
    dfs = normalizar_texto(dfs, reporte)
    dfs = eliminar_duplicados_exactos(dfs, reporte)
    dfs = marcar_problemas(dfs, reporte)
    resumen = pd.DataFrame(reporte, columns=["etapa", "fuente", "columna", "filas_afectadas", "tratamiento"])
    for _, r in resumen[resumen["filas_afectadas"] > 0].iterrows():
        log.info("%s | %s.%s: %d filas -> %s", r["etapa"], r["fuente"], r["columna"],
                 r["filas_afectadas"], r["tratamiento"])
    return dfs, resumen

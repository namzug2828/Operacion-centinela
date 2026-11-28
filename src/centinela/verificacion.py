"""Verificaciones de carga: dimensiones, tipos, contraste con el diccionario, llaves e integridad.

Cada función recibe el diccionario {fuente: DataFrame} y devuelve un DataFrame de resultados,
de modo que se puedan usar tanto en el notebook como en el pipeline y en las pruebas.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from centinela.ingesta import ESQUEMAS

# Relaciones FK -> PK según el diccionario: (hija, columnas hija, padre, columnas padre)
RELACIONES = [
    ("ordenes_compra", ["id_proveedor"], "proveedores", ["id_proveedor"]),
    ("ordenes_compra", ["id_usuario_solicitante"], "usuarios_areas", ["id_usuario"]),
    ("posiciones_orden", ["id_orden"], "ordenes_compra", ["id_orden"]),
    ("posiciones_orden", ["cuenta_contable"], "catalogo_cuentas", ["cuenta_contable"]),
    ("recepciones", ["id_orden", "posicion"], "posiciones_orden", ["id_orden", "posicion"]),
    ("recepciones", ["usuario_recepcion"], "usuarios_areas", ["id_usuario"]),
    ("facturas", ["id_proveedor"], "proveedores", ["id_proveedor"]),
    ("detalle_facturas", ["id_factura"], "facturas", ["id_factura"]),
    ("detalle_facturas", ["id_orden", "posicion"], "posiciones_orden", ["id_orden", "posicion"]),
    ("movimientos_contables", ["id_factura"], "facturas", ["id_factura"]),
    ("movimientos_contables", ["cuenta_contable"], "catalogo_cuentas", ["cuenta_contable"]),
    ("movimientos_contables", ["referencia_movimiento"], "movimientos_contables", ["id_movimiento"]),
    ("incidencias_historicas", ["id_orden"], "ordenes_compra", ["id_orden"]),
]

# Dominios que el diccionario declara explícitamente.
DOMINIOS = {
    ("ordenes_compra", "moneda"): {"COP", "USD", "EUR"},
    ("facturas", "moneda"): {"COP", "USD", "EUR"},
    ("movimientos_contables", "tipo_movimiento"): {"REGISTRO", "REVERSO", "RECONTABILIZACION"},
    ("usuarios_areas", "activo"): {0, 1},
    ("catalogo_cuentas", "admite_recepcion"): {0, 1},
    ("incidencias_historicas", "tuvo_incidencia"): {0, 1},
}

# Equivalencia entre el "Tipo esperado" del diccionario y el tipo en pandas.
_TIPOS_OK = {
    "texto": lambda s: pd.api.types.is_string_dtype(s) or isinstance(s.dtype, pd.CategoricalDtype),
    "fecha": pd.api.types.is_datetime64_any_dtype,
    "entero": pd.api.types.is_integer_dtype,
    "entero 0/1": pd.api.types.is_integer_dtype,
    "decimal": pd.api.types.is_float_dtype,
}


def resumen_dimensiones(dfs: dict[str, pd.DataFrame]) -> pd.DataFrame:
    filas = [{"fuente": n, "filas": len(d), "columnas": d.shape[1],
              "memoria_mb": round(d.memory_usage(deep=True).sum() / 1e6, 1)}
             for n, d in dfs.items()]
    out = pd.DataFrame(filas)
    out.loc[len(out)] = ["TOTAL", out["filas"].sum(), None, round(out["memoria_mb"].sum(), 1)]
    return out


def resumen_tipos(dfs: dict[str, pd.DataFrame]) -> pd.DataFrame:
    filas = []
    for n, d in dfs.items():
        for c in d.columns:
            filas.append({"fuente": n, "columna": c, "dtype": str(d[c].dtype),
                          "nulos": int(d[c].isna().sum()),
                          "pct_nulos": round(d[c].isna().mean() * 100, 2),
                          "unicos": int(d[c].nunique())})
    return pd.DataFrame(filas)


def leer_diccionario(ruta: Path | str) -> pd.DataFrame:
    dic = pd.read_excel(ruta, sheet_name="Diccionario", dtype=str)
    dic["fuente"] = dic["Archivo"].str.replace(".csv", "", regex=False)
    return dic


def columnas_vs_diccionario(dfs: dict[str, pd.DataFrame], dic: pd.DataFrame) -> pd.DataFrame:
    """Compara las columnas cargadas con las del diccionario. Vacío = todo coincide."""
    filas = []
    for n, d in dfs.items():
        en_dic = set(dic.loc[dic["fuente"] == n, "Campo"])
        faltan, sobran = en_dic - set(d.columns), set(d.columns) - en_dic
        if faltan or sobran:
            filas.append({"fuente": n, "faltan_en_datos": sorted(faltan),
                          "sobran_en_datos": sorted(sobran)})
    return pd.DataFrame(filas, columns=["fuente", "faltan_en_datos", "sobran_en_datos"])


def tipos_vs_diccionario(dfs: dict[str, pd.DataFrame], dic: pd.DataFrame) -> pd.DataFrame:
    """Lista las columnas cuyo tipo cargado no corresponde al 'Tipo esperado'. Vacío = todo OK."""
    filas = []
    for n, d in dfs.items():
        for _, r in dic[dic["fuente"] == n].iterrows():
            if r["Campo"] not in d.columns:
                continue
            ok = _TIPOS_OK.get(r["Tipo esperado"])
            if ok is not None and not ok(d[r["Campo"]]):
                filas.append({"fuente": n, "columna": r["Campo"],
                              "esperado": r["Tipo esperado"], "cargado": str(d[r["Campo"]].dtype)})
    return pd.DataFrame(filas, columns=["fuente", "columna", "esperado", "cargado"])


def llaves_duplicadas(dfs: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Filas que repiten la llave primaria, y cuántas de ellas son duplicados exactos."""
    filas = []
    for n, d in dfs.items():
        llave = ESQUEMAS[n]["llave"]
        if llave is None:
            filas.append({"fuente": n, "llave": "(sin llave)",
                          "repetidas_por_llave": None,
                          "duplicados_exactos": int(d.duplicated().sum())})
        else:
            filas.append({"fuente": n, "llave": "+".join(llave),
                          "repetidas_por_llave": int(d.duplicated(llave).sum()),
                          "duplicados_exactos": int(d.duplicated().sum())})
    return pd.DataFrame(filas)


def fuera_de_dominio(dfs: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Valores no nulos fuera del dominio declarado en el diccionario. Vacío = todo OK."""
    filas = []
    for (n, c), permitido in DOMINIOS.items():
        if n not in dfs:
            continue
        serie = dfs[n][c].dropna()
        malos = serie[~serie.astype(object).isin(permitido)]
        if len(malos):
            filas.append({"fuente": n, "columna": c, "filas": len(malos),
                          "valores": sorted(malos.astype(str).unique())[:5]})
    return pd.DataFrame(filas, columns=["fuente", "columna", "filas", "valores"])


def integridad_referencial(dfs: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Filas hijas cuya llave foránea no existe en el padre (nulos de la FK se excluyen)."""
    filas = []
    for hija, cols_h, padre, cols_p in RELACIONES:
        if hija not in dfs or padre not in dfs:
            continue
        h = dfs[hija][cols_h].dropna()
        p = dfs[padre][cols_p].dropna()
        if len(cols_h) == 1:
            existe = h[cols_h[0]].isin(set(p[cols_p[0]]))
        else:
            existe = pd.MultiIndex.from_frame(h).isin(pd.MultiIndex.from_frame(p))
        huerfanas = int((~existe).sum())
        filas.append({"relación": f"{hija}.{'+'.join(cols_h)} -> {padre}.{'+'.join(cols_p)}",
                      "filas_evaluadas": len(h), "huérfanas": huerfanas,
                      "valores_huérfanos": h.loc[~existe, cols_h[0]].astype(str).unique()[:3].tolist(),
                      "nulos_en_fk": int(dfs[hija][cols_h].isna().any(axis=1).sum())})
    return pd.DataFrame(filas)


def rangos_fechas(dfs: dict[str, pd.DataFrame]) -> pd.DataFrame:
    filas = []
    for n, d in dfs.items():
        for c in ESQUEMAS[n]["fechas"]:
            filas.append({"fuente": n, "columna": c, "minimo": d[c].min().date(),
                          "maximo": d[c].max().date(), "nulos_o_invalidas": int(d[c].isna().sum())})
    return pd.DataFrame(filas)

"""Ingesta: lee los CSV originales con tipos explícitos.

Esta etapa NO limpia ni corrige datos: solo los carga con el tipo correcto y deja
constancia de lo que no se pudo convertir. La limpieza vive en calidad.py.
"""
from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

log = logging.getLogger(__name__)

TXT, CAT, DEC = "string", "category", "float64"

# dtypes: tipo con el que se lee cada columna.
# enteros: columnas que pueden venir como "10.0" o con nulos; se leen como decimal y luego
#          se convierten a entero nullable (Int8), validando que realmente sean enteros.
# fechas: columnas que se convierten a datetime; lo que no se pueda convertir queda NaT.
# llave: llave primaria según el diccionario (None si no tiene).
ESQUEMAS: dict[str, dict] = {
    "proveedores": {
        "dtypes": {"id_proveedor": TXT, "nombre_proveedor": TXT, "pais": CAT,
                   "segmento": CAT, "estado": CAT, "riesgo_maestro": CAT},
        "fechas": ["fecha_alta"], "enteros": [], "llave": ["id_proveedor"],
    },
    "usuarios_areas": {
        "dtypes": {"id_usuario": TXT, "area_id": CAT, "area_nombre": CAT,
                   "nivel_experiencia": CAT, "activo": "int8"},
        "fechas": [], "enteros": [], "llave": ["id_usuario"],
    },
    "catalogo_cuentas": {
        "dtypes": {"cuenta_contable": TXT, "nombre_cuenta": TXT, "tipo_cuenta": CAT,
                   "naturaleza": CAT, "admite_recepcion": "int8"},
        "fechas": [], "enteros": [], "llave": ["cuenta_contable"],
    },
    "ordenes_compra": {
        "dtypes": {"id_orden": TXT, "id_proveedor": TXT, "id_usuario_solicitante": TXT,
                   "moneda": CAT, "estado_orden": CAT, "sociedad": CAT},  # sociedad = texto
        "fechas": ["fecha_orden"], "enteros": [], "llave": ["id_orden"],
    },
    "posiciones_orden": {
        "dtypes": {"id_orden": TXT, "cuenta_contable": TXT, "cantidad_pedida": DEC,
                   "valor_unitario": DEC, "valor_posicion": DEC, "centro_costo": CAT},
        "fechas": ["fecha_entrega_prevista"], "enteros": ["posicion"],
        "llave": ["id_orden", "posicion"],
    },
    "recepciones": {
        "dtypes": {"id_recepcion": TXT, "id_orden": TXT, "cantidad_recibida": DEC,
                   "usuario_recepcion": TXT, "estado_recepcion": CAT},
        "fechas": ["fecha_recepcion"], "enteros": ["posicion"], "llave": ["id_recepcion"],
    },
    "facturas": {
        "dtypes": {"id_factura": TXT, "id_proveedor": TXT, "moneda": CAT,
                   "valor_factura": DEC, "estado_factura": CAT},
        "fechas": ["fecha_documento", "fecha_registro", "fecha_carga_sistema"],
        "enteros": [], "llave": ["id_factura"],
    },
    "detalle_facturas": {
        "dtypes": {"id_factura": TXT, "id_orden": TXT, "valor_linea": DEC,
                   "cantidad_facturada": DEC},
        "fechas": [], "enteros": ["posicion"], "llave": None,
    },
    "movimientos_contables": {
        "dtypes": {"id_movimiento": TXT, "documento_contable": TXT, "id_factura": TXT,
                   "cuenta_contable": TXT, "importe": DEC, "tipo_movimiento": CAT,
                   "referencia_movimiento": TXT},
        "fechas": ["fecha_contabilizacion", "fecha_extraccion"], "enteros": [],
        "llave": ["id_movimiento"],
    },
    "incidencias_historicas": {
        "dtypes": {"id_orden": TXT, "tipo_incidencia": CAT, "severidad": CAT,
                   "estado_gestion": CAT},
        "fechas": ["fecha_cierre_incidencia"], "enteros": ["tuvo_incidencia"],
        "llave": ["id_orden"],
    },
}


def columnas_esperadas(nombre: str) -> list[str]:
    e = ESQUEMAS[nombre]
    return list(e["dtypes"]) + e["fechas"] + e["enteros"]


def _a_entero_nullable(serie: pd.Series, etiqueta: str) -> pd.Series:
    """Convierte a Int8 comprobando que no se pierda información (p. ej. 10.5 -> 10)."""
    valores = serie.dropna()
    if (valores % 1 != 0).any():
        raise ValueError(f"{etiqueta}: contiene valores no enteros")
    if len(valores) and (valores.abs().max() > 127):
        raise ValueError(f"{etiqueta}: valores fuera del rango de Int8")
    return serie.astype("Int8")


def _a_fecha(serie: pd.Series, etiqueta: str) -> pd.Series:
    """Convierte a fecha (AAAA-MM-DD). Lo no convertible queda NaT y se registra."""
    fecha = pd.to_datetime(serie, format="%Y-%m-%d", errors="coerce")
    invalidas = serie.notna() & fecha.isna()
    if invalidas.any():
        ejemplos = serie[invalidas].head(3).tolist()
        log.warning("%s: %d fecha(s) no válidas, quedan como NaT. Ejemplos: %s",
                    etiqueta, int(invalidas.sum()), ejemplos)
    return fecha


def cargar_fuente(nombre: str, directorio: Path | str) -> pd.DataFrame:
    """Carga un CSV con su esquema. Falla si las columnas no coinciden con lo esperado."""
    esquema = ESQUEMAS[nombre]
    ruta = Path(directorio) / f"{nombre}.csv"
    if not ruta.exists():
        raise FileNotFoundError(f"No se encontró {ruta}")

    encabezado = list(pd.read_csv(ruta, nrows=0).columns)
    esperadas = columnas_esperadas(nombre)
    faltan, sobran = set(esperadas) - set(encabezado), set(encabezado) - set(esperadas)
    if faltan or sobran:
        raise ValueError(f"{nombre}: faltan {sorted(faltan)} | sobran {sorted(sobran)}")

    dtypes = dict(esquema["dtypes"])
    dtypes.update({c: DEC for c in esquema["enteros"]})
    # Las fechas se leen como texto y se convierten después, para poder registrar las inválidas.
    df = pd.read_csv(ruta, dtype=dtypes)

    for c in esquema["enteros"]:
        df[c] = _a_entero_nullable(df[c], f"{nombre}.{c}")
    for c in esquema["fechas"]:
        df[c] = _a_fecha(df[c], f"{nombre}.{c}")

    log.info("%s: %d filas x %d columnas", nombre, *df.shape)
    return df[esperadas]


def cargar_todo(directorio: Path | str) -> dict[str, pd.DataFrame]:
    """Carga las 10 fuentes y devuelve {nombre: DataFrame}."""
    return {nombre: cargar_fuente(nombre, directorio) for nombre in ESQUEMAS}

"""Integración validada en el notebook 03: DuckDB, precisión fija y foto temporal."""
from __future__ import annotations
from contextlib import contextmanager
from pathlib import Path
import pandas as pd
from centinela.config import RAIZ, parametros_temporales
from centinela.ingesta import ESQUEMAS
from centinela.validaciones import controles_integracion, conciliacion_monedas, exigir_controles

DIR_SQL = RAIZ / 'sql'
MONETARIAS = {'posiciones_orden': ['valor_unitario', 'valor_posicion'],
              'facturas': ['valor_factura'], 'detalle_facturas': ['valor_linea'],
              'movimientos_contables': ['importe']}
EXPORTACIONES = {
    'posiciones': 'SELECT * FROM posiciones_agg',
    'facturas': 'SELECT * FROM facturas_agg',
    'ordenes': 'SELECT * FROM ordenes_agg',
    'etiquetas': 'SELECT * FROM etiquetas',
    'poblacion': 'SELECT * FROM poblacion',
    'detalle_no_atribuible': "SELECT * FROM puente_detalle WHERE vinculacion <> 'ASIGNABLE' OR moneda_factura IS DISTINCT FROM moneda_orden",
    'facturas_no_atribuibles': "SELECT * FROM facturas_agg WHERE vinculacion <> 'ASIGNABLE'",
    'recepciones_fuera_foto': 'SELECT r.* FROM s_recepciones r LEFT JOIN s_posiciones p ON r.id_orden=p.id_orden AND r.posicion=p.posicion WHERE p.id_orden IS NULL',
}


def leer_sql(nombre):
    return (DIR_SQL / f'{nombre}.sql').read_text(encoding='utf-8')


def registrar_fuentes(con, dfs):
    faltan = set(ESQUEMAS) - set(dfs)

    if faltan:
        raise KeyError(f'Faltan fuentes: {sorted(faltan)}')

    for nombre in ESQUEMAS:
        con.register(f'raw_{nombre}', dfs[nombre])

        conversiones = ', '.join(
            f'CAST({c} AS DECIMAL(20,2)) AS {c}'
            for c in MONETARIAS.get(nombre, [])
        )

        reemplazo = (
            f' REPLACE ({conversiones})'
            if conversiones else ''
        )

        con.execute(f"""
            CREATE VIEW {nombre} AS
            SELECT *{reemplazo}
            FROM raw_{nombre}
        """).fetchall()

        clave = ESQUEMAS[nombre]['llave']

        if clave:
            cols = ', '.join(clave)
            nulos = ' OR '.join(
                f'{c} IS NULL' for c in clave
            )

            n_nulos = con.execute(f"""
                SELECT COUNT(*)
                FROM {nombre}
                WHERE {nulos}
            """).fetchall()[0][0]

            n_duplicados = con.execute(f"""
                SELECT COUNT(*)
                FROM (
                    SELECT {cols}
                    FROM {nombre}
                    GROUP BY {cols}
                    HAVING COUNT(*) > 1
                ) s
            """).fetchall()[0][0]

            if n_nulos or n_duplicados:
                raise ValueError(
                    f'Clave nula o duplicada: {nombre}'
                )

    for hija, padre, condicion in [
        (
            'posiciones_orden',
            'ordenes_compra',
            'h.id_orden=p.id_orden'
        ),
        (
            'recepciones',
            'posiciones_orden',
            'h.id_orden=p.id_orden AND h.posicion=p.posicion'
        ),
        (
            'detalle_facturas',
            'facturas',
            'h.id_factura=p.id_factura'
        ),
        (
            'movimientos_contables',
            'facturas',
            'h.id_factura=p.id_factura'
        )
    ]:
        n = con.execute(f"""
            SELECT COUNT(*)
            FROM {hija} h
            WHERE NOT EXISTS (
                SELECT 1
                FROM {padre} p
                WHERE {condicion}
            )
        """).fetchall()[0][0]

        if n:
            raise ValueError(
                f'{hija}: {n} referencias estructurales '
                f'sin padre en {padre}'
            )

def preparar_foto(con, cfg):
    params = parametros_temporales(cfg)

    con.execute("""
        CREATE OR REPLACE TABLE parametros AS
        SELECT
            CAST(? AS DATE) AS corte,
            CAST(? AS DATE) AS inicio_historico,
            CAST(? AS DATE) AS inicio_objetivo,
            CAST(? AS DATE) AS fin_objetivo
    """, [
        params[k] for k in (
            'corte',
            'inicio_historico',
            'inicio_objetivo',
            'fin_objetivo'
        )
    ]).fetchall()

    con.execute(leer_sql('00_foto')).fetchall()


def materializar(con, tabla, archivo):
    con.execute(
        f'CREATE OR REPLACE TABLE {tabla} AS '
        + leer_sql(archivo)
    ).fetchall()


def validar(con):
    controles = controles_integracion(con)

    conciliacion = conciliacion_monedas(
        con, leer_sql('06_conciliacion')
    )

    exigir_controles(controles, conciliacion)

    prohibidas = {
        'etiqueta_incidencia',
        'tuvo_incidencia',
        'tipo_incidencia',
        'severidad',
        'estado_gestion',
        'fecha_cierre_incidencia',
        'tuvo_incidencia_imputada'
    }

    cursor = con.execute(
        'SELECT * FROM ordenes_agg LIMIT 0'
    )

    columnas = {c[0] for c in cursor.description}
    cursor.fetchall()

    if prohibidas & columnas:
        raise ValueError(
            'Etiquetas presentes en predictores'
        )

    return controles, conciliacion


@contextmanager
def construir_tablas(dfs, cfg):
    """Abre una sesión validada; mantiene intermedios en DuckDB hasta exportar."""
    import duckdb
    parametros_temporales(cfg)
    con = duckdb.connect(':memory:')
    try:
        registrar_fuentes(con, dfs)
        preparar_foto(con, cfg)
        for tabla, archivo in [('puente_detalle','00_puente'), ('posiciones_agg','01_posiciones'), ('facturas_agg','02_facturas'), ('ordenes_agg','03_ordenes'), ('etiquetas','04_etiquetas'), ('poblacion','05_poblacion')]:
            materializar(con, tabla, archivo)
        controles, conciliacion = validar(con)
        yield con, controles, conciliacion
    finally:
        con.close()


def exportar(con, destino, controles, conciliacion):
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)

    for nombre, consulta in EXPORTACIONES.items():

        ruta = (
            destino / f'{nombre}.parquet'
        ).as_posix().replace("'", "''")

        con.execute(f"""
            COPY ({consulta})
            TO '{ruta}'
            (FORMAT PARQUET, COMPRESSION ZSTD)
        """).fetchall()

    controles.to_csv(
        destino / 'controles_integracion.csv',
        index=False
    )

    conciliacion.to_csv(
        destino / 'conciliacion_monedas.csv',
        index=False
    )

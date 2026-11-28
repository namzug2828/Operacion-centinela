WITH det AS (
    SELECT id_factura, COUNT(*) AS n_lineas, COUNT(DISTINCT id_orden) AS n_ordenes,
           MIN(id_orden) AS orden_candidata, SUM(valor_linea) AS valor_detalle,
           SUM(CASE WHEN vinculacion <> 'ASIGNABLE' THEN 1 ELSE 0 END) AS n_lineas_no_asignables,
           SUM(CASE WHEN id_orden IS NULL THEN 1 ELSE 0 END) AS n_lineas_sin_orden
    FROM puente_detalle GROUP BY id_factura
), mov AS (
    SELECT id_factura, COUNT(*) AS n_movimientos, SUM(importe) AS neto_contable,
           SUM(CASE WHEN tipo_movimiento='REVERSO' THEN 1 ELSE 0 END) AS n_reversos,
           SUM(CASE WHEN tipo_movimiento='RECONTABILIZACION' THEN 1 ELSE 0 END) AS n_recontabilizaciones,
           MAX(fecha_contabilizacion) AS ultima_contabilizacion
    FROM s_movimientos GROUP BY id_factura
)
SELECT f.*, COALESCE(d.n_lineas, 0) AS n_lineas, COALESCE(d.n_ordenes, 0) AS n_ordenes,
       d.valor_detalle, COALESCE(d.n_lineas_no_asignables, 0) AS n_lineas_no_asignables,
       CASE WHEN d.n_ordenes=1 AND d.n_lineas_no_asignables=0 THEN d.orden_candidata END AS id_orden,
       CASE WHEN d.n_lineas IS NULL THEN 'SIN_DETALLE'
            WHEN d.n_ordenes=0 THEN 'SIN_ORDEN'
            WHEN d.n_ordenes>1 THEN 'MULTIORDEN'
            WHEN d.n_lineas_no_asignables>0 THEN 'VINCULACION_INCOMPLETA'
            ELSE 'ASIGNABLE' END AS vinculacion,
       COALESCE(m.n_movimientos, 0) AS n_movimientos,
       m.neto_contable, COALESCE(m.n_reversos, 0) AS n_reversos,
       COALESCE(m.n_recontabilizaciones, 0) AS n_recontabilizaciones,
       m.ultima_contabilizacion
FROM s_facturas f LEFT JOIN det d ON f.id_factura=d.id_factura
LEFT JOIN mov m ON f.id_factura=m.id_factura

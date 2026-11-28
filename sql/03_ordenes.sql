WITH pos AS (
    SELECT id_orden, COUNT(*) AS n_posiciones, SUM(valor_posicion) AS valor_orden,
           SUM(n_recepciones) AS n_recepciones, SUM(n_recepciones_no_positivas) AS n_recepciones_no_positivas,
           SUM(valor_facturado) AS valor_facturado, SUM(valor_facturado_vigente) AS valor_facturado_vigente,
           SUM(n_lineas_moneda_distinta) AS n_lineas_moneda_distinta,
           SUM(n_lineas_estado_desconocido) AS n_lineas_estado_desconocido,
           SUM(CASE WHEN n_recepciones=0 THEN 1 ELSE 0 END) AS n_pos_sin_recepcion,
           SUM(CASE WHEN n_facturas_vigentes=0 THEN 1 ELSE 0 END) AS n_pos_sin_factura_vigente,
           SUM(CASE WHEN admite_recepcion=1 THEN 1 ELSE 0 END) AS n_pos_admite_recepcion,
           SUM(CASE WHEN admite_recepcion IS NULL THEN 1 ELSE 0 END) AS n_pos_cuenta_desconocida,
           MIN(primera_recepcion) AS primera_recepcion, MAX(ultima_recepcion) AS ultima_recepcion,
           MAX(fecha_entrega_prevista) AS ultima_entrega_prevista
    FROM posiciones_agg GROUP BY id_orden
), fac AS (
    SELECT f.id_orden, COUNT(*) AS n_facturas_atribuidas,
           SUM(CASE WHEN f.estado_factura='ANULADA' THEN 1 ELSE 0 END) AS n_facturas_anuladas,
           SUM(CASE WHEN f.id_proveedor=o.id_proveedor THEN 0 ELSE 1 END) AS n_facturas_proveedor_distinto,
           SUM(CASE WHEN f.moneda=o.moneda THEN 0 ELSE 1 END) AS n_facturas_moneda_distinta,
           SUM(CASE WHEN f.moneda=o.moneda THEN f.valor_factura END) AS valor_cabeceras_facturas,
           SUM(CASE WHEN f.moneda=o.moneda THEN f.neto_contable END) AS neto_contable,
           SUM(f.n_movimientos) AS n_movimientos, SUM(f.n_reversos) AS n_reversos,
           SUM(f.n_recontabilizaciones) AS n_recontabilizaciones,
           SUM(CASE WHEN f.n_movimientos=0 THEN 1 ELSE 0 END) AS n_facturas_sin_movimientos,
           MIN(f.fecha_registro) AS primera_fecha_registro, MAX(f.fecha_registro) AS ultima_fecha_registro,
           MAX(f.fecha_carga_sistema) AS ultima_carga_sistema
    FROM facturas_agg f JOIN s_ordenes o ON f.id_orden=o.id_orden GROUP BY f.id_orden
), vinc AS (
    SELECT id_orden, COUNT(DISTINCT id_factura) AS n_facturas_vinculadas
    FROM puente_detalle WHERE vinculacion='ASIGNABLE' GROUP BY id_orden
)
SELECT o.*, pr.pais, pr.segmento, pr.estado AS estado_proveedor, pr.riesgo_maestro, pr.fecha_alta,
       u.area_id, u.area_nombre, u.nivel_experiencia, u.activo AS usuario_activo,
       CASE WHEN u.id_usuario IS NULL THEN 1 ELSE 0 END AS usuario_desconocido,
       COALESCE(p.n_posiciones,0) AS n_posiciones, p.valor_orden,
       COALESCE(p.n_recepciones,0) AS n_recepciones,
       COALESCE(p.n_recepciones_no_positivas,0) AS n_recepciones_no_positivas,
       p.valor_facturado, p.valor_facturado_vigente,
       COALESCE(p.n_lineas_moneda_distinta,0) AS n_lineas_moneda_distinta,
       COALESCE(p.n_lineas_estado_desconocido,0) AS n_lineas_estado_desconocido,
       COALESCE(p.n_pos_sin_recepcion,0) AS n_pos_sin_recepcion,
       COALESCE(p.n_pos_sin_factura_vigente,0) AS n_pos_sin_factura_vigente,
       COALESCE(p.n_pos_admite_recepcion,0) AS n_pos_admite_recepcion,
       COALESCE(p.n_pos_cuenta_desconocida,0) AS n_pos_cuenta_desconocida,
       p.primera_recepcion, p.ultima_recepcion, p.ultima_entrega_prevista,
       COALESCE(v.n_facturas_vinculadas,0) AS n_facturas_vinculadas,
       COALESCE(f.n_facturas_atribuidas,0) AS n_facturas_atribuidas,
       COALESCE(f.n_facturas_anuladas,0) AS n_facturas_anuladas,
       COALESCE(f.n_facturas_proveedor_distinto,0) AS n_facturas_proveedor_distinto,
       COALESCE(f.n_facturas_moneda_distinta,0) AS n_facturas_moneda_distinta,
       f.valor_cabeceras_facturas, f.neto_contable,
       COALESCE(f.n_movimientos,0) AS n_movimientos, COALESCE(f.n_reversos,0) AS n_reversos,
       COALESCE(f.n_recontabilizaciones,0) AS n_recontabilizaciones,
       COALESCE(f.n_facturas_sin_movimientos,0) AS n_facturas_sin_movimientos,
       f.primera_fecha_registro, f.ultima_fecha_registro, f.ultima_carga_sistema
FROM s_ordenes o LEFT JOIN pos p ON o.id_orden=p.id_orden
LEFT JOIN fac f ON o.id_orden=f.id_orden
LEFT JOIN vinc v ON o.id_orden=v.id_orden
LEFT JOIN proveedores pr ON o.id_proveedor=pr.id_proveedor
LEFT JOIN usuarios_areas u ON o.id_usuario_solicitante=u.id_usuario

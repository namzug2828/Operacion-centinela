WITH rec AS (
    SELECT r.id_orden, r.posicion, COUNT(*) AS n_recepciones,
           SUM(r.cantidad_recibida) AS cantidad_recibida,
           SUM(CASE WHEN r.cantidad_recibida <= 0 THEN 1 ELSE 0 END) AS n_recepciones_no_positivas,
           MIN(r.fecha_recepcion) AS primera_recepcion, MAX(r.fecha_recepcion) AS ultima_recepcion
    FROM s_recepciones r JOIN s_posiciones p ON r.id_orden=p.id_orden AND r.posicion=p.posicion
    GROUP BY r.id_orden, r.posicion
), fac AS (
    SELECT id_orden, posicion, COUNT(*) AS n_lineas_factura,
           COUNT(DISTINCT id_factura) AS n_facturas,
           COUNT(DISTINCT CASE WHEN estado_factura <> 'ANULADA' THEN id_factura END) AS n_facturas_vigentes,
           SUM(cantidad_facturada) AS cantidad_facturada,
           SUM(CASE WHEN estado_factura <> 'ANULADA' THEN cantidad_facturada ELSE 0 END) AS cantidad_facturada_vigente,
           SUM(CASE WHEN moneda_factura = moneda_orden THEN valor_linea ELSE 0 END) AS valor_facturado,
           SUM(CASE WHEN moneda_factura = moneda_orden AND estado_factura <> 'ANULADA' THEN valor_linea ELSE 0 END) AS valor_facturado_vigente,
           SUM(CASE WHEN moneda_factura = moneda_orden THEN 0 ELSE 1 END) AS n_lineas_moneda_distinta,
           SUM(CASE WHEN estado_factura IS NULL THEN 1 ELSE 0 END) AS n_lineas_estado_desconocido
    FROM puente_detalle WHERE vinculacion = 'ASIGNABLE' GROUP BY id_orden, posicion
)
SELECT p.*, o.moneda, c.tipo_cuenta, c.naturaleza, c.admite_recepcion,
       COALESCE(r.n_recepciones, 0) AS n_recepciones,
       CASE WHEN r.n_recepciones IS NULL THEN 0 ELSE r.cantidad_recibida END AS cantidad_recibida,
       COALESCE(r.n_recepciones_no_positivas, 0) AS n_recepciones_no_positivas,
       r.primera_recepcion, r.ultima_recepcion,
       COALESCE(f.n_lineas_factura, 0) AS n_lineas_factura,
       COALESCE(f.n_facturas, 0) AS n_facturas,
       COALESCE(f.n_facturas_vigentes, 0) AS n_facturas_vigentes,
       CASE WHEN f.n_lineas_factura IS NULL THEN 0 ELSE f.cantidad_facturada END AS cantidad_facturada,
       CASE WHEN f.n_lineas_factura IS NULL THEN 0 ELSE f.cantidad_facturada_vigente END AS cantidad_facturada_vigente,
       CASE WHEN f.n_lineas_factura IS NULL THEN 0 ELSE f.valor_facturado END AS valor_facturado,
       CASE WHEN f.n_lineas_factura IS NULL THEN 0 ELSE f.valor_facturado_vigente END AS valor_facturado_vigente,
       COALESCE(f.n_lineas_moneda_distinta, 0) AS n_lineas_moneda_distinta,
       COALESCE(f.n_lineas_estado_desconocido, 0) AS n_lineas_estado_desconocido
FROM s_posiciones p JOIN s_ordenes o ON p.id_orden = o.id_orden
LEFT JOIN catalogo_cuentas c ON p.cuenta_contable = c.cuenta_contable
LEFT JOIN rec r ON p.id_orden=r.id_orden AND p.posicion=r.posicion
LEFT JOIN fac f ON p.id_orden=f.id_orden AND p.posicion=f.posicion

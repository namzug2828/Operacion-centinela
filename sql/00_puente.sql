SELECT d.*, f.moneda AS moneda_factura, f.estado_factura,
       o.moneda AS moneda_orden,
       CASE WHEN d.id_orden IS NULL THEN 'SIN_ORDEN'
            WHEN oc.id_orden IS NULL THEN 'ORDEN_INEXISTENTE'
            WHEN o.id_orden IS NULL THEN 'ORDEN_FUERA_CORTE'
            WHEN p.id_orden IS NULL THEN 'POSICION_INEXISTENTE'
            ELSE 'ASIGNABLE' END AS vinculacion
FROM s_detalle d JOIN s_facturas f ON d.id_factura = f.id_factura
LEFT JOIN ordenes_compra oc ON d.id_orden = oc.id_orden
LEFT JOIN s_ordenes o ON d.id_orden = o.id_orden
LEFT JOIN s_posiciones p ON d.id_orden = p.id_orden AND d.posicion = p.posicion

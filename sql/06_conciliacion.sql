WITH ped AS (
 SELECT o.moneda, SUM(p.valor_posicion) v FROM s_posiciones p JOIN s_ordenes o ON p.id_orden=o.id_orden GROUP BY o.moneda
), lin AS (
 SELECT moneda_orden AS moneda, SUM(valor_linea) v FROM puente_detalle
 WHERE vinculacion='ASIGNABLE' AND moneda_factura=moneda_orden GROUP BY moneda_orden
), mov AS (
 SELECT o.moneda, SUM(f.neto_contable) v FROM facturas_agg f JOIN s_ordenes o ON f.id_orden=o.id_orden
 WHERE f.moneda=o.moneda GROUP BY o.moneda
), salida AS (
 SELECT moneda,SUM(valor_orden) pedido,SUM(valor_facturado) facturado,SUM(neto_contable) neto
 FROM ordenes_agg GROUP BY moneda
)
SELECT s.moneda, p.v AS pedido_entrada, s.pedido AS pedido_salida,
       l.v AS facturado_entrada, s.facturado AS facturado_salida,
       m.v AS neto_atribuible, s.neto AS neto_salida,
       COALESCE(p.v,0)-COALESCE(s.pedido,0) AS diferencia_pedido,
       COALESCE(l.v,0)-COALESCE(s.facturado,0) AS diferencia_facturado,
       COALESCE(m.v,0)-COALESCE(s.neto,0) AS diferencia_neto
FROM salida s LEFT JOIN ped p ON s.moneda IS NOT DISTINCT FROM p.moneda
LEFT JOIN lin l ON s.moneda IS NOT DISTINCT FROM l.moneda LEFT JOIN mov m ON s.moneda IS NOT DISTINCT FROM m.moneda ORDER BY s.moneda

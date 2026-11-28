SELECT o.id_orden, CASE
    WHEN o.fecha_orden IS NULL THEN 'REVISAR_FECHA_INVALIDA'
    WHEN o.fecha_orden BETWEEN t.inicio_objetivo AND t.fin_objetivo THEN 'CANDIDATA'
    WHEN o.fecha_orden >= t.inicio_historico AND o.fecha_orden < t.inicio_objetivo THEN 'HISTORICA'
    ELSE 'OTRO_PERIODO' END AS poblacion
FROM ordenes_agg o CROSS JOIN parametros t

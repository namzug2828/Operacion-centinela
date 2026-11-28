SELECT i.id_orden, i.tuvo_incidencia AS etiqueta_incidencia
FROM incidencias_historicas i JOIN s_ordenes o ON i.id_orden=o.id_orden

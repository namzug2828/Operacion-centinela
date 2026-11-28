CREATE OR REPLACE VIEW s_ordenes AS
SELECT o.* FROM ordenes_compra o CROSS JOIN parametros t
        WHERE t.corte IS NULL OR o.fecha_orden IS NULL OR o.fecha_orden <= t.corte;

CREATE OR REPLACE VIEW s_posiciones AS
SELECT p.* FROM posiciones_orden p
        JOIN s_ordenes o ON p.id_orden = o.id_orden;

CREATE OR REPLACE VIEW s_recepciones AS
SELECT r.* FROM recepciones r CROSS JOIN parametros t
        WHERE t.corte IS NULL OR r.fecha_recepcion <= t.corte;

CREATE OR REPLACE VIEW s_facturas AS
SELECT f.* FROM facturas f CROSS JOIN parametros t
        WHERE t.corte IS NULL OR (f.fecha_carga_sistema <= t.corte AND f.fecha_registro <= t.corte);

CREATE OR REPLACE VIEW s_detalle AS
SELECT d.* FROM detalle_facturas d JOIN s_facturas f ON d.id_factura = f.id_factura;

CREATE OR REPLACE VIEW s_movimientos AS
SELECT m.* FROM movimientos_contables m JOIN s_facturas f ON m.id_factura = f.id_factura
        CROSS JOIN parametros t WHERE t.corte IS NULL OR
        (m.fecha_extraccion <= t.corte AND m.fecha_contabilizacion <= t.corte);

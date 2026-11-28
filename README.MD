# Operación Centinela

**Estado:** integración e ingeniería de variables implementadas; priorización y evaluación pendientes. Este README es una base de trabajo, no el entregable definitivo.

## Problema y arquitectura

Priorizar órdenes de compra que requieren revisión antes del cierre. Python carga y limpia las diez fuentes CSV; DuckDB ejecuta consultas SQL versionadas para construir la foto temporal, agregar y cruzar sin duplicar importes. La unidad final es la orden (`id_orden`); se conservan posiciones y facturas como evidencia. La etiqueta histórica se exporta por separado. Los notebooks permiten explorar y comprobar decisiones; el pipeline ejecuta las mismas consultas sin depender de Jupyter.

## Ejecución

Desde la raíz, con Python y los diez CSV originales en `data/raw/`:

```bash
python -m pip install -r requirements.txt
python -m pytest -q
python ejecutar.py
```

Para probar otro escenario, copiar y modificar `config/config.yaml`, y ejecutar `python ejecutar.py --config config/otro_escenario.yaml`. Las rutas relativas se resuelven desde la raíz. La salida está en `data/interim/integracion_<fecha_corte>/`: posiciones, facturas, órdenes, etiquetas, población, excepciones en Parquet, controles, conciliación monetaria, reporte de calidad y parámetros efectivos. Una nueva ejecución para el mismo corte reemplaza la salida de ese escenario; conservar una copia si se necesita comparar poblaciones.

## Decisiones y supuestos por confirmar

- **Corte**: 30/11/2026, inclusivo, configurable. Facturas requieren registro y carga al sistema hasta el corte; movimientos requieren contabilización y extracción hasta el corte, además de factura disponible. Las órdenes sin fecha válida quedan separadas para revisión; fechas de disponibilidad nulas no pasan el filtro. `fecha_corte: null` permite diagnóstico completo, no una simulación histórica ni priorización de cierre.
- **Población objetivo**: órdenes de octubre–noviembre de 2026, histórico desde enero hasta antes del inicio objetivo; los límites se cambian en YAML. Confirmar si órdenes anteriores pendientes también deben revisarse. La población no elimina órdenes de la foto; las clasifica.
- **Disponibilidad**: confirmar significado de fecha de extracción y estados de recepción/factura. Posiciones y detalle no tienen fecha propia de disponibilidad; se supone que heredan la de la cabecera. Los estados y maestros no tienen historial de versiones, por lo que no se garantiza una foto histórica perfecta.
- **Monedas**: no hay tipos de cambio. Se concilian importes por moneda, sin sumar monedas diferentes. Se supone que el importe contable está en moneda de factura. Los importes se convierten a `DECIMAL(20,2)` antes de agregarlos (fuentes con dos decimales).
- **Atribución**: líneas asociables por posición; cabeceras y netos contables únicamente a facturas de asignación inequívoca a una orden. Excepciones conservadas aparte. Facturas anuladas excluidas de los montos vigentes, no del historial total. Recepciones negativas conservadas con signo hasta confirmar su naturaleza. Etiquetas imputadas por calidad solo cuando el tipo es SIN_INCIDENCIA; no usar etiquetas ni gestión posterior como predictores.

## Controles

Esquemas de entrada, unicidad y claves nulas, referencias estructurales, granularidad de salida, conservación por clave y conciliación exacta por moneda. Las cantidades usan tolerancia de 1e-6; los importes monetarios usan igualdad decimal. Si falla un control no se exporta una nueva integración. Las diferencias de negocio (por ejemplo cabecera frente a detalle) se conservan para análisis, no se corrigen arbitrariamente.

## Ingeniería de variables

`features.py` reutiliza la lógica del notebook 04 y exporta `exploracion/features_ordenes.parquet`, `resumen_alertas.csv`, `diagnostico_etiquetas.csv` y `supuestos_features.json`. Una fila por orden, alertas positivas y evaluables por separado; NA no equivale a normalidad. `admite_recepcion=1` se usa como proxy de recepción esperada; confirmar con negocio. La equivalencia de neto contable y factura y los estados vigentes son supuestos. La tolerancia técnica de cantidades es configurable; no se han definido pesos ni umbrales comerciales. Con corte nulo solo se genera integración. Las etiquetas permanecen fuera de la matriz; la foto actual no es apta directamente para entrenamiento histórico.

## Siguiente incremento

Notebook 05: priorización explicable, evaluación temporal si es viable y comparación con baseline de reglas. Luego automatizar la generación de `resultado_priorizacion.csv` y preparar la presentación. No hay modelo entrenado todavía. El entrenamiento histórico requerirá fotos comparables y revisión de disponibilidad de etiquetas.

## Uso de IA y validación

ChatGPT apoyó el diseño de SQL, la revisión de precisión monetaria, la migración a módulos y las pruebas. La integración exploratoria fue ejecutada por el autor con los CSV originales, incluyendo conciliaciones. La versión modular debe ejecutarse localmente con DuckDB y contrastarse con dichas salidas; las pruebas no deben darse por aprobadas antes de ejecutarlas.

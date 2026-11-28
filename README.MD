# Operación Centinela

## 1. Problema y resultado

Priorizar órdenes de compra para revisión antes del cierre mensual, integrando 10 fuentes sintéticas (1.320.698 registros). El puntaje no representa una probabilidad de incidencia ni una decisión automática.

**Recomendación:** revisar primero las 120 órdenes críticas y muy altas, seguidas de las 835 altas (955 órdenes; 3,51 % de las candidatas). En 790 de ellas, la razón principal es facturación sin recepción en una cuenta que la admite; debe confirmarse su exigibilidad.

| Prioridad | Puntaje | Órdenes |
|---|---:|---:|
| CRITICA | 65–100 | 5 |
| MUY_ALTA | 40–<65 | 115 |
| ALTA | 20–<40 | 835 |
| MEDIA | 5–<20 | 8.392 |
| BAJA | 0–<5 | 17.836 |
| **Total** | | **27.183** |

## 2. Arquitectura, calidad y controles

`CSV → ingesta/calidad (Python) → integración (DuckDB/SQL) → features (Pandas) → scoring (reglas + ML) → CSV`

- **Granularidad:** posición (`id_orden`, `posicion`), factura (`id_factura`) y orden (`id_orden`, unidad final). `detalle_facturas` es el puente. Se agrega antes de cruzar: un JOIN directo posiciones–recepciones inflaba el pedido un 17,2 %. Cabeceras y netos solo se atribuyen a órdenes inequívocas.
- **Calidad:** normalización de IDs, eliminación de 1.051 duplicados exactos en fuentes con clave y conservación de 18.243 líneas de factura repetidas necesarias para conciliar. Se marcan proveedores desconocidos, recepciones no positivas y fechas inválidas; las facturas sin orden se reportan aparte. Etiqueta nula imputada a 0 solo si el tipo es `SIN_INCIDENCIA`.
- **Controles:** esquema, unicidad, referencias, conservación por clave, importes `DECIMAL(20,2)` por moneda y cantidades con tolerancia 1e-6. Anulaciones excluidas de facturación vigente, no del neto contable. DuckDB mantiene agregaciones internas; se exporta Parquet y se liberan fuentes antes de generar características. NA no equivale a normalidad.

## 3. Modelo y evaluación

**Reglas V2:** 20 señales en cinco dimensiones: facturación (30 puntos), recepción (25), contabilidad (25), datos (15) y reprocesos (5). Máximo por dimensión para limitar doble conteo; gravedad por magnitud, proporción y antigüedad, con periodos de gracia. Pesos heurísticos orientados por negocio e histórico. Desempates por evidencia y finalmente ID.

**Isolation Forest de proceso:** 21 características base, sin etiquetas, puntajes de reglas ni cuatro variables de tamaño directo. Ajuste por moneda, antigüedad y etapa de facturación; tres bloques rotan ajuste, calibración y puntuación. Imputación y selección solo en ajuste. Semilla 42, 100 árboles, hasta 256 muestras; grupos menores de 150 o sin variación suficiente conservan V2.

**Híbrido condicionado:** `S = R + β(100−R) max(0,(p−0.95)/0.05)`, con R=V2 y p=percentil calibrado de rareza. β=0,20 si R>0 y 0,10 si R=0. Nunca disminuye R ni asigna prioridad alta solo por rareza si R=0. Las explicaciones incluyen evidencias y extremos marginales descriptivos, no atribuciones causales de ML.

**Diagnóstico retrospectivo** (122.816 históricas, tasa 17,57 %; notebook 06 V2):

| Top-K estricto | Incidencias V2 / híbrido | Lift V2 / híbrido |
|---|---:|---:|
| 100 | 47 / 48 | 2,676 / 2,733 |
| 500 | 226 / 234 | 2,573 / 2,664 |
| 1.000 | 519 / 506 | 2,955 / 2,881 |
| 5.000 | 1.558 / 1.580 | 1,774 / 1,799 |

IF puro fue inferior a V2 sobre cobertura común. Se elige el híbrido por control operativo: cobertura IF 99,16 %, 1.224 aumentos, coincidencia Top 1.000 de 98,2 % con V2, Spearman 0,985 entre semillas y ningún escalamiento de cero a alta. Mejora marginal, no consistente ni predictivamente demostrada.

## 4. Ejecución reproducible

Desde la raíz, con los 10 CSV originales en `data/raw/` (no incluidos en el repositorio):

```bash
python -m pip install -r requirements.txt
python -m pytest -q
python ejecutar.py
```

`src/centinela/`: módulos; `sql/`: consultas; `tests/`: pruebas; `notebooks/`: experimentos 01–06; `docs/`: perfilado y diccionario. No requiere ejecutar Jupyter.

`config/config.yaml`: corte, población, pesos, umbrales e IF. Para usar solo reglas, definir `priorizacion.modelo: reglas_v2`. Otro escenario: `python ejecutar.py --config config/otro_escenario.yaml`.

Salida: `output/resultado_priorizacion.csv` (ID, puntaje, nivel, razón, explicación y fecha de generación). Auditoría: `data/interim/integracion_<corte>/` (Parquet, excepciones, controles, rankings, cobertura y parámetros). Una ejecución fallida o con corte nulo puede dejar el CSV anterior. Usar rutas distintas para conservar escenarios. Fijar versiones con `python -m pip freeze > requirements-lock.txt` (notebook 06: scikit-learn 1.9.1).

**CSV final, 28/11/2026:** 27.183 IDs únicos, iguales a los originales del periodo objetivo; seis columnas correctas, sin nulos ni vacíos, puntajes descendentes de 75,70 a 0 y niveles coherentes. Distribución, 1.224 aportes ML y primeras diez órdenes coinciden con notebook 06 V2. No se comprobó igualdad fila a fila contra el CSV experimental completo.

## 5. Supuestos y limitaciones

- Corte simulado inclusivo 30/11/2026 (generado el 28/11), objetivo octubre–noviembre e histórico enero–septiembre. Una fecha inválida queda separada. Confirmar inclusión de órdenes anteriores pendientes y capacidad de revisión.
- Facturas: registro y carga hasta corte. Movimientos: contabilización y extracción hasta corte, con factura disponible. Posiciones/detalles heredan disponibilidad. Confirmar significado de extracción. Sin historial de estados/maestros ni fecha de detección/horizonte de incidencias, no se garantiza validación supervisada temporal. El histórico orientó pesos; no es evaluación independiente.
- Sin tasas de cambio: no sumar monedas; se supone moneda contable igual a factura. Confirmar líneas repetidas, compras sin orden, recepciones negativas, estados, significado de `admite_recepcion` (proxy de recepción esperada) y periodos de gracia.
- Rareza no equivale a riesgo; cero puntos no confirma normalidad. Falta revisión funcional individual de entradas/salidas del Top-K. V2 queda como respaldo.

## 6. Evolución y uso de IA

Programar ejecución mensual, versionar entradas y parámetros, monitorear cobertura y alertas, registrar revisión humana y fechas de detección/resolución. Con etiquetas temporalmente confiables, comparar supervisado con reglas e híbrido en cortes independientes.

ChatGPT apoyó SQL, notebooks, módulos y pruebas. El autor ejecutó experimentos y pipeline con datos originales, corrigió gestión de resultados DuckDB y verificó conciliaciones. El CSV final se contrastó con plantilla, órdenes originales y notebook; pruebas sintéticas complementan la validación. No se afirma que todas las pruebas finales pasaron sin su registro. Explicaciones generadas por código, sin servicios externos de IA.

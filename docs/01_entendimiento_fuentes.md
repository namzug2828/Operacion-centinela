# 01. Entendimiento de las fuentes de datos

> Operación Centinela · Priorización de órdenes de compra a revisar antes del cierre
> Estado: borrador. Los supuestos y preguntas de las secciones 6 y 7 están pendientes de validación con el dueño funcional.
> Cifras obtenidas con perfilado automático sobre los 10 CSV entregados (≈1,32 millones de filas).

## 1. Qué representa una fila en cada tabla

| Archivo | Filas | Una fila = | Llave |
|---|---|---|---|
| `proveedores` | 8.001 | un proveedor | `id_proveedor` |
| `usuarios_areas` | 500 | un usuario | `id_usuario` |
| `catalogo_cuentas` | 10 | una cuenta contable | `cuenta_contable` |
| `ordenes_compra` | 150.000 | una orden (cabecera) | `id_orden` |
| `posiciones_orden` | 383.775 | una posición de una orden (1 a 4 por orden) | `id_orden` + `posicion` |
| `recepciones` | 365.424 | una recepción, posiblemente parcial, de una posición (1 o 2 por posición) | `id_recepcion` |
| `facturas` | 75.000 | cabecera de factura | `id_factura` |
| `detalle_facturas` | 130.862 | una línea de factura imputada a una orden-posición | sin llave propia |
| `movimientos_contables` | 83.810 | un asiento: REGISTRO (75.000), REVERSO (6.101) o RECONTABILIZACION (2.709) | `id_movimiento` |
| `incidencias_historicas` | 123.316 | la etiqueta histórica de una orden (solo ene–sep) | `id_orden` |

Una misma combinación (factura, orden, posición) aparece hasta 4 veces en `detalle_facturas`.

## 2. Relaciones entre tablas

```
proveedores, usuarios ──► ordenes_compra ──► posiciones_orden ──► recepciones
                               │                    ▲
                               │                    │ (id_orden + posicion)
                               └► incidencias   detalle_facturas ──► facturas ──► movimientos_contables
```

- La cabecera de `facturas` no trae `id_orden`. El único puente entre orden y factura es `detalle_facturas`.
- Cada factura apunta a una sola orden (ninguna de las 73.800 facturas con orden mezcla varias). El importe de una factura se puede asignar a su orden sin ambigüedad.
- `movimientos_contables` se une a la factura, no a la orden. Para llegar a la orden se pasa por el detalle.
- `movimientos_contables.referencia_movimiento` es autorreferenciada: REVERSO apunta a un REGISTRO y RECONTABILIZACION apunta a un REVERSO, siempre de la misma factura.
- No hay huérfanos en ninguna relación, salvo el proveedor `P9999999` (sección 3).
- **Granularidad de trabajo:** las reglas se calculan por posición (pedido vs. recibido vs. facturado) y se agregan a orden para el resultado final.

## 3. Hallazgos de calidad de datos

| Hallazgo | Magnitud | Tratamiento propuesto |
|---|---|---|
| `id_orden` con espacio inicial | `" OC00000445"` | `strip()` al cargar; sin esto no cruza con sus posiciones |
| Fecha imposible | `OC00000334`: `2026-13-05` | convertir a nulo y marcar; la orden no se descarta |
| Duplicados exactos | posiciones 250, recepciones 300 (mismo `id_recepcion`), incidencias 500, proveedores 1 | `drop_duplicates()`; los de posiciones inflaban el valor total en 0,06% |
| Proveedor `P9999999` inexistente en el maestro | 40 órdenes y 23 facturas | conservar y marcar como "proveedor desconocido" |
| Recepción negativa | `R000000091`: -2 | marcar y preguntar; no sumarla sin revisión |
| Nulos puntuales | `tuvo_incidencia` en `OC00000067` (su tipo es SIN_INCIDENCIA); `pais` en 1 proveedor | asumir 0 en el primero y documentarlo |
| Facturas sin orden | 2.094 líneas, equivalentes a 1.200 facturas completas | no atribuibles a una orden; reportar aparte |
| Recepciones sobre órdenes CANCELADAS | 21.628 | candidato a señal de riesgo |
| Cuenta contable única en movimientos | todos usan `240800` | no sirve para clasificar |

### Señales de negocio observadas (candidatas a reglas)

- Cantidad facturada mayor que la pedida: 3,2% de las posiciones.
- Cantidad facturada mayor que la recibida: cerca de 7,5% de las posiciones.
- Valor facturado más de 1% por encima del valor de la posición: 11.983 posiciones.
- Neto contable distinto del valor de la factura: 1.020 facturas pagadas y 355 registradas. Las anuladas siempre tienen reverso, como se espera.
- Nunca se recibió más de lo pedido.
- Las cuentas con `admite_recepcion = 0` reciben recepciones al mismo ritmo (78%) que las que sí la admiten.

## 4. Trampas de cruce

1. **Multiplicación de filas.** Un JOIN directo entre posiciones y recepciones pasa de 383.525 a 449.381 filas e infla el valor de las posiciones en 17,2%. Se debe agregar cada fuente al nivel de posición antes de cruzar.
2. **Duplicados en `detalle_facturas`.** Hay 18.243 filas exactamente iguales, pero la suma del detalle cuadra con `valor_factura` en las 75.000 facturas solo si se incluyen. Sin ellas, 16.550 facturas dejan de cuadrar. Se tratan como líneas legítimas hasta que el dueño funcional diga lo contrario.
3. **Monedas.** Orden y factura siempre coinciden en moneda (COP, USD o EUR), pero no hay tasas de cambio. Los importes no se suman entre monedas.
4. **Contabilidad.** Una factura puede tener hasta 3 movimientos. El valor vigente es el neto de los movimientos, no el REGISTRO.

## 5. Tiempo y fuga de información

- Las incidencias cubren el 100% de las órdenes de enero a septiembre de 2026 y el 0% de octubre y noviembre. Esas 27.184 órdenes sin etiqueta son las candidatas a priorizar. La tasa histórica de incidencia es 17,6%.
- Tipos de incidencia históricos: `REGISTRO_TARDIO`, `RECEPCION_INCOMPLETA` y `SOBREFACTURACION`. Orientan las reglas de negocio.
- **No usar como predictoras** (son consecuencia o resultado de la incidencia): `estado_gestion`, `fecha_cierre_incidencia`, `tipo_incidencia`, `severidad`.
- **Disponibilidad técnica.** `fecha_carga_sistema` (facturas) y `fecha_extraccion` (movimientos) indican cuándo estaba disponible el dato. El 60% de las facturas se carga después de su fecha de registro.
- Hay fechas hasta mayo de 2027. Sin una fecha de corte definida es fácil usar información futura.
- `riesgo_maestro` es una clasificación administrativa y, según el diccionario, no equivale al riesgo del caso.

## 6. Supuestos

1. Las órdenes de octubre y noviembre son las que se priorizan; enero a septiembre sirve como historia.
2. Los duplicados exactos en posiciones, recepciones, incidencias y proveedores son errores de carga. Los de `detalle_facturas` son líneas reales.
3. Una factura pertenece a una sola orden.
4. `P9999999` es un proveedor no registrado y se trata como señal de riesgo, no como dato a descartar.
5. Un `tuvo_incidencia` nulo con tipo SIN_INCIDENCIA equivale a 0.
6. Los importes se analizan por moneda, sin conversión.

## 7. Preguntas para el dueño funcional

1. ¿Cuál es la fecha de corte o momento de decisión? Hay datos hasta mayo de 2027.
2. ¿Las órdenes de octubre y noviembre son las que hay que priorizar? ¿Cuántas órdenes puede revisar el equipo? Esto define el tamaño del top y los niveles.
3. ¿Qué significa el proveedor `P9999999`?
4. ¿Las líneas idénticas en `detalle_facturas` son legítimas o un error de carga?
5. ¿En qué moneda vienen los importes contables y existen tasas de cambio?
6. Las 1.200 facturas sin orden, ¿son compras permitidas sin orden o incumplimientos?
7. ¿Son esperables las recepciones sobre órdenes canceladas y la recepción negativa?
8. ¿Es normal que cuentas con `admite_recepcion = 0` tengan recepciones?
9. ¿Cuándo una factura reversada y recontabilizada debería quedar con un neto distinto de su valor?

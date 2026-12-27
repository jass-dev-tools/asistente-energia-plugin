# Modelo de comparación de tarifas 2.0TD

El [simulador local](../../src/tools/simulador/comparar_tarifas.py) recibe un JSON por entrada estándar. Usa el [ejemplo de dos meses](../../tests/fixtures/comparar-tarifas.json) como guía de estructura. Sus tarifas, promociones y tipos fiscales son ficticios.

## Perfil de lectura

`--perfil` convierte la salida de [analizar-factura](../../skills/analizar-factura/SKILL.md) en un borrador de un periodo. Omite los identificadores y el histórico. Revisa las lecturas e importes del documento antes de usarlo. Un QR sin excedentes declarados no acredita por sí solo que sean cero.

La raíz contiene `periodos`, `actual` y `ofertas`. Los periodos son consecutivos, de hasta un mes por el límite del [modelo de compensación](autoconsumo.md). Usa las fechas de lectura, con inicio excluido y fin incluido. Los parámetros siguientes son comunes a todas las opciones.

| Campo por periodo | Valor |
|---|---|
| `inicio`, `fin` | Fechas AAAA-MM-DD. |
| `kwh`, `potencia_kw` | Tres consumos de red P1/P2/P3 y dos potencias contratadas P1/P2. No redondear a kWh enteros ni restar los vertidos. |
| `excedentes_kwh` | Energía vertida en ese intervalo. Usar cero si se confirma que no hubo vertidos. |
| `alquiler_eur` | Alquiler del contador antes del IVA. |
| `iee_pct`, `minimo_iee_eur_mwh`, `iva_pct` | Tipos porcentuales y mínimo del impuesto eléctrico por MWh. Verificar los aplicables en el periodo y territorio. |

## Opciones

`actual` puede ser nulo, una tarifa simulada o un objeto con `nombre`, `inicio`, `fin` y `facturado_eur` para contrastar un único periodo pasado. Ese total ya incorpora los descuentos cobrados. Si contiene ajustes ajenos al periodo, acláralos antes de utilizarlo.

Para [varias facturas](asesor-energetico.md#varias-facturas), usa `actual.nombre` y `actual.facturas`. Cada elemento de la lista incluye `inicio`, `fin` y `facturado_eur` del periodo correspondiente y sigue el orden de las lecturas. El simulador valida los intervalos y suma los importes pagados. Si falta algún pago, se pueden ordenar las ofertas sin cuantificar ahorro.

Cada tarifa simulada tiene un `nombre` comercial, una `bateria` y una lista de `condiciones` en el mismo orden y con el mismo `inicio` y `fin` que cada periodo. Cada alternativa de `ofertas` incluye además `cambio_eur`, importe final de alta y salida aplicable una sola vez. Confirma los ceros explícitamente. Las mediciones y los impuestos se establecen solo en el perfil común.

| Campo de condiciones | Interpretación |
|---|---|
| `energia_eur_kwh` | Precio único o precios P1/P2/P3 de compra antes de impuestos. En una [ficha revisada](../../skills/analizar-oferta/SKILL.md), usar los precios normalizados en €/kWh de punta, llano y valle respectivamente. |
| `descuento_energia_pct` | Porcentaje sobre el término de energía de ese periodo. Cero al acabar la promoción. |
| `descuento_final_eur` | Opcional. Descuento en euros sobre el total tras impuestos y batería. Incluirlo solo en las facturas que correspondan. Si supera el total, confirmar qué ocurre con la diferencia. |
| `potencia` | Para cada P1 y P2, indicar `eur_kw_dia` o bien `eur_kw_anio` con `dias_anio` contractual de 365 o 366. Precios antes de impuestos. |
| `precio_excedentes_eur_kwh` | Precio fijo de excedentes si hubo vertidos. Usar cero solo si está confirmado y la oferta es compatible. |
| `cargos_suministro_eur` | Otros cargos del suministro incluidos en la base del impuesto eléctrico que aún no estén en los precios. |
| `servicios_eur` | Servicios y cuotas adicionales del periodo, con sus impuestos incluidos. Excluye la batería. |

Para una tarifa sin batería, `bateria` vale `false`. En otro caso indica las [reglas de batería](autoconsumo.md) y añade a cada periodo de condiciones `cuota_bateria_eur` y `aplicable_bateria_eur`, ambos en euros finales. Este modelo cubre saldos que se descuentan tras impuestos, hasta el menor entre el límite contractual y la factura antes de la cuota de batería.

## Orden del cálculo

1. Calcula la energía por franja o a precio único, resta el descuento sobre energía y limita la compensación a ese importe neto. Suma la potencia diaria de cada franja por sus kW y días de lectura.
2. En este modelo, la energía tras la compensación, la potencia y los cargos de suministro forman la base del impuesto eléctrico. Se toma el mayor entre el cálculo porcentual y el mínimo por MWh de red. El IVA se aplica a esa base más el impuesto eléctrico y el alquiler. Consulta los [artículos 97 a 99 de la Ley 38/1992](https://www.boe.es/buscar/act.php?id=BOE-A-1992-28741#a97) y el [artículo 78 de la Ley 37/1992](https://www.boe.es/eli/es/l/1992/12/28/37/con). El simulador no determina tipos ni exenciones.
3. Suma los servicios y la cuota de batería. Resta solo el saldo aplicado. Acumula los periodos y añade el gasto único de cambio. Se usa `Decimal` y se redondean los importes por concepto al céntimo, con los empates hacia arriba. El redondeo por línea de una factura puede diferir.
4. Ordena las alternativas por coste. Calcula el ahorro como referencia menos alternativa y el porcentaje sobre la referencia positiva. Una diferencia negativa indica sobrecoste. Las opciones incompletas se muestran en `pendientes`.

Para indexadas y PVPC sigue la [guía de tarifas horarias](tarifas-horarias.md). Si hay una promoción parcial sin desglose, bases fiscales distintas, cuotas no documentadas o condiciones ajenas al modelo, aparta la opción o utiliza un presupuesto final comparable verificado. El motor no comprueba por sí solo la vigencia, la elegibilidad ni las cláusulas de una ficha comercial.

## Simular con Datadis

La opción `--simular` del [perfil horario](../../src/agent/perfil_consumo.py) lee la base local en modo de solo lectura y recibe las condiciones económicas por entrada estándar. La [adaptación](../../src/agent/simulacion_datadis.py) crea un periodo por mes natural y utiliza el mismo comparador que las facturas. Funciona sin red ni llavero.

```sh
./energia src.agent.perfil_consumo --desde 2026-04 --hasta 2026-05 --territorio peninsula --simular < tests/fixtures/simular-datadis.json
```

El comando requiere lecturas locales de esos meses. Las potencias, los precios y los impuestos del [ejemplo](../../tests/fixtures/simular-datadis.json) son ficticios. Los resultados dependen del suministro.

### Entradas del escenario

| Campo | Uso |
|---|---|
| `comunes` | Campos compartidos por todas las tarifas y meses. Indica `potencia_kw` con P1 y P2, `alquiler_eur`, `iee_pct`, `minimo_iee_eur_mwh` e `iva_pct`. |
| `por_mes` | Objeto opcional con claves AAAA-MM. Completa o sustituye campos de `comunes` para ese mes. Si cambia la potencia aporta ambos valores. El alquiler es el importe del mes. |
| `sin_excedentes` | Solo usa `true` si se confirma que no hubo vertidos durante todo el intervalo. La herramienta rechaza esa declaración ante cualquier vertido positivo medido. |
| `actual` | Contrato simulado, importes pagados de las mismas fechas o nulo. Sin referencia solo se ordenan ofertas. |
| `ofertas` | Lista de alternativas con costes de cambio y condiciones. Se usa el modelo de opciones de esta guía. |
| `sin_permanencia` | Preferencia opcional que se entrega a la etapa de recomendación. |

Cada tarifa puede utilizar `condiciones_comunes` si los precios, descuentos porcentuales y cuotas se aplican de forma idéntica en cada mes. Omite las fechas en ese objeto. Para una promoción temporal, descuentos finales en euros o cambios de precios, usa en su lugar la lista `condiciones` con fechas exactas. El periodo de abril va de la lectura del 31 de marzo (excluida) a la del 30 de abril (incluida). El coste de cambio va fuera de las condiciones y se cobra una vez.

### Cobertura y resultado

- Sin fechas se solicita todo el histórico del suministro. Con solo `--desde` se solicita un mes. Si hay varios suministros utiliza `--suministro`. Revisa el [territorio y el calendario](periodos-2-0td.md).
- Se requieren meses consecutivos y completos. Ante un hueco, una medida inválida o un mes sin calendario, la comparación señala el bloqueo. `--solo-reales` también detiene la simulación si algún mes solicitado contiene estimaciones o lecturas de método desconocido. Así se conserva la secuencia de promociones y saldos.
- `perfil_datadis` conserva la cobertura y las entradas mensuales del simulador. Los kWh de cada franja proceden de las compras de red. El indicador `provisional` señala estimaciones, método desconocido o territorio supuesto. La compensación usa los vertidos del mismo mes y se limita por separado para cada tarifa. Las entradas de precios no pueden cambiar las lecturas.
- Revisa `actual`, `comparables` y `pendientes`. La salida se puede entregar al módulo de recomendación. El objetivo es el periodo histórico. No se estiman meses ausentes ni se comprueba la vigencia comercial. El modelo fiscal se mantiene. Con precios horarios, la simulación utiliza las lecturas originales de cada mes.

Para incorporar fichas normalizadas y revisiones independientes además de ofertas manuales, sigue la [guía de la CNMC con Datadis](cnmc-datadis.md).

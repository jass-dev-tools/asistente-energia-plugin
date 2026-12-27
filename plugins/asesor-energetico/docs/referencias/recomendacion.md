# Cómo se toma la decisión de cambio

El [motor local](../../src/agent/recomendar.py) recibe JSON por entrada estándar. No contacta con compañías. Usa [presupuestos ficticios](../../tests/fixtures/recomendacion.json), un [escenario del simulador](comparar-tarifas.md) o la salida de una comparación. El siguiente ejemplo encadena ambos módulos.

```sh
./energia src.tools.simulador.comparar_tarifas < tests/fixtures/comparar-tarifas.json |
  ./energia src.agent.recomendar
```

## Contexto común

- `inicio` y `fin` son fechas de lectura, con inicio excluido y fin incluido. En un escenario las determina la secuencia de periodos. `objetivo` vale `anual` por defecto. Usa `periodo` si la persona pide decidir para otro intervalo concreto.
- Se emplea la fecha de hoy. Usa `fecha_decision` solo para reproducir un escenario fechado. No alteres la fecha para presentar un resultado pasado como una oferta futura.
- Pon `condiciones_confirmadas` a `true` solo tras comprobar que los importes cubren el mismo perfil, impuestos y horizonte y que las condiciones están vigentes y son aplicables. Puede bastar la información explícita de la persona si solo compara sus presupuestos. No reutilices el total de una factura como coste de renovación.
- `sin_permanencia` vale `true` si es un requisito. Para cada alternativa indica `permanencia` como verdadero, falso o nulo si falta confirmación. Usa `apta: false` para incompatibilidades comprobadas y `apta: null` para dudas sobre requisitos o elegibilidad. Si se omite, la alternativa pasa el filtro de requisitos. Explica las exclusiones con la evidencia comercial original.

## Presupuestos aportados

La raíz incluye una referencia `actual` si se conoce y una lista `presupuestos`. Cada objeto lleva un `nombre` comercial distinto. Las fechas comunes pueden repetirse en cada opción, pero deben coincidir. Expresa los importes finales en euros para todo el horizonte.

| Campo | Qué incluye |
|---|---|
| `coste_eur` | Importe con impuestos, antes de los descuentos temporales y costes puntuales que se vayan a desglosar. |
| `servicios_eur` | Solo los servicios obligatorios aún sin incluir. Por ejemplo, 15 € mensuales durante doce meses son 180 €. |
| `promocion_eur` | Rebaja temporal confirmada que aún se debe restar. Aplica solo las mensualidades elegibles. |
| `cambio_eur` | Gastos de salida y alta de la alternativa, una sola vez. Usa cero si se confirma que el cambio es gratuito. Si se omite o es nulo, el motor pide el dato. |

Omitir servicios o promoción indica que no hay ajustes adicionales. Si quedan conceptos desconocidos, deja la oferta pendiente. No dupliques importes incluidos en el presupuesto. Si un total ya incorpora una promoción y se desconoce el precio sin ella, explica que no se conoce su coste recurrente y no confirmes ese escenario.

## Interpretar los resultados

- `mejores` incluye todas las opciones de menor coste, incluido el contrato de referencia cuando corresponda. Se recomienda cambiar si las alternativas ganadoras mejoran el coste actual. Si empatan con el contrato, no hay ventaja económica. Si ninguna lo mejora ni lo iguala, conviene mantenerlo.
- `ventaja_sobre_segunda_eur` mide la diferencia entre las dos opciones elegibles más económicas, contando también el contrato actual si se conoce. `segundas` identifica la segunda opción o todas las que ocupan esa posición. Si empatan las primeras, la ventaja es cero y se enumeran en `mejores`. Con una única opción la ventaja es nula.
- Para el [histórico de Datadis](cnmc-datadis.md#selección-automática-y-recomendación) el resultado siempre se limita al intervalo disponible, incluso con doce meses. La clasificación distingue las incompatibilidades confirmadas de los datos pendientes.
- `ahorro_eur` es el coste de quedarse menos el de la alternativa. El porcentaje usa el coste de quedarse si es positivo. Con gasto de cambio desconocido, `umbral_cambio_eur` indica el coste que igualaría ambas opciones. Si es nulo, la oferta ya resulta más cara antes de cambiar.
- `mejores_sin_promociones_ni_cambio` mantiene el mismo perfil y precios sin ventajas temporales ni costes de entrada o salida. En la simulación se retiran los descuentos explícitos sobre energía y factura y se recalculan compensación, saldo e impuestos. Es un escenario de contraste, no una previsión de renovación. No se infieren rebajas ocultas en precios unitarios.
- La confianza es **alta** para el horizonte con datos confirmados y resultado estable. Es **media** si el grupo de opciones más económicas cambia al retirar promociones y gastos de cambio. Es **limitada** cuando faltan datos o condiciones, solo hay un periodo pasado o la muestra no cubre el año solicitado. Son criterios cualitativos, no probabilidades.
- `solo_periodo` limita la respuesta al intervalo. `solo_orden` permite ordenar alternativas sin cuantificar cuánto se ahorra frente al contrato actual. `pendiente` requiere aclarar condiciones antes de decidir y `sin_alternativas` indica que no quedan ofertas elegibles. Las opciones pendientes impiden cerrar la decisión global.

## Explicar la selección histórica

Con Datadis, `seleccion.cnmc` recoge la cobertura cuando se aporta la preselección. Distingue las fichas recibidas de las revisadas. `seleccion.simuladas` y `seleccion.elegibles` cuentan las alternativas, incluidas las manuales y sin sumar el contrato de referencia. `simuladas_fuera_de_clasificacion` identifica cada alternativa que se pudo calcular y quedó fuera por las condiciones o preferencias. Estas incidencias ya figuran en `pendientes` o `excluidas`. Evita contarlas dos veces.

En `solo_periodo` abre con `conclusion_historica`. Una renovación requiere comprobar precios y condiciones para el horizonte futuro. Para explicar el coste, cada opción simulada conserva `desglose_eur` en la comparación. Los gastos suman y los abonos restan. La batería refleja el efecto neto de cuota y saldo aplicado. La suma coincide con el total, incluido el cambio una sola vez.

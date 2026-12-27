# Modelo de potencia contratada

El [simulador](../../src/tools/simulador/optimizar_potencia.py) estudia posibles reducciones en el mismo contrato doméstico 2.0TD. Calcula únicamente la variación del término de potencia a precios constantes y antes de impuestos. Mantiene el consumo y la tarifa. No calcula una factura futura completa.

## Fuentes y unidades

La [guía de potencia contratada de la CNMC](https://www.cnmc.es/sites/default/files/editor_contenidos/Energia/Consumidores/3.3.%20La%20potencia%20contratada.pdf) explica la consulta de las máximas del último año y los pasos de 0,1 kW. La [resolución de la CNMC sobre el QR](https://www.boe.es/buscar/doc.php?id=BOE-A-2022-16989) define las máximas anuales en kW en los campos 24 y 25, y los precios de potencia antes de descuentos e impuestos en €/kW al año en los campos 33 y 34.

El último año de máximas es independiente del periodo de energía facturada y del histórico de kWh. P1 corresponde a punta y P2 a valle en potencia. El lector conserva por separado las filas de la tabla anual impresa y divide los W entre 1.000. Si el perfil coincide con el redondeo a una décima del valor impreso, el simulador utiliza el mayor. Si aparecen etiquetas adicionales, no convierte P3 en P2. Muestra las lecturas pendientes de comprobar con la distribuidora.

## Entrada local

Se puede usar directamente la salida del [lector de facturas](parametros-qr.md) o el [escenario ficticio](../../tests/fixtures/potencia.json). Dentro de `contrato` se necesitan `peaje` igual a `2.0TD` y `potencia_kw` con P1 y P2. Añade `maxima_kw` y `periodo_maximas` igual a `ultimo_anio` si la cobertura está documentada. Indica `precio_potencia_eur_kw_anio` para cada periodo que se quiera modificar. Antes de aplicar un precio del QR confirma que no faltan descuentos u otras condiciones del contrato.

Campos opcionales que se pueden añadir en la raíz del JSON.

| Campo | Función |
|---|---|
| `uso_representativo` | Verdadero solo si se han confirmado la cobertura y los usos simultáneos previstos. |
| `margen_kw` | Reserva positiva elegida para el escenario. Se aplica a cada máxima por separado. |
| `coste_cambio_eur` | Gasto único antes de impuestos, común a las variantes. Si varía, simular por separado. |
| `escenarios` | Lista de pares P1 y P2 en kW. Permite conservar un periodo sin cambios y probar una reducción en el otro. |

## Cálculo y límites

- La holgura es la potencia contratada menos la máxima observada. Una diferencia negativa requiere revisar los picos. No implica que sea obligatorio aumentar potencia.
- Si se confirma el uso y hay una máxima anual positiva y coherente, se suma el margen y se redondea hacia arriba a la siguiente décima de kW, manteniendo las décimas exactas. Si el resultado no permite reducir, se conserva la potencia del periodo. Es un criterio prudente para estudiar alternativas, sin garantía frente a cortes.
- El ahorro bruto anual suma los kW reducidos por el precio anual de su periodo. El primer año se resta una vez el coste del cambio. La recuperación simple divide ese coste entre el ahorro bruto anual y multiplica por doce, redondeando al mes completo superior. Solo se calcula con ahorro positivo.
- Una opción con riesgo queda marcada como `no_aconsejable`, incluso si ahorraría más. Una opción `pendiente` necesita información adicional. Una opción `sin_ahorro_primer_anio` puede tardar más de un año en compensar. Una opción `para_valorar` requiere comprobar la viabilidad del cambio y las condiciones del contrato.
- El modelo no cubre subidas, cuotas fijas, regularizaciones, contratos con facturación especial por excesos ni cambios de precios ligados a la nueva potencia. No hay un margen universal. Las máximas históricas no permiten calcular la probabilidad de interrupciones.

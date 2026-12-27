# Comparar ofertas de la CNMC con el histórico local

El [perfil horario](../../src/agent/perfil_consumo.py) lee el histórico local de un suministro. El asesor prepara la búsqueda, revisa las fichas y simula las que tengan condiciones suficientes. No hace falta que la persona escriba JSON. Usa entradas en memoria y evita registrar datos de la factura, identificadores y URL personalizadas.

## Preparar el perfil

Ejemplo con parámetros ficticios. El comando necesita lecturas locales de los meses elegidos. Sin histórico, usa la prueba aislada del final.

```sh
./energia src.agent.perfil_consumo --desde 2026-04 --hasta 2026-05 --cnmc <<'JSON'
{
  "codigo_postal": "28001",
  "comunes": {"potencia_kw": {"P1": 4, "P2": 4}},
  "autoconsumo": true,
  "emision": "2026-06-02"
}
JSON
```

- Comprueba que las potencias y el código postal proceden del mismo suministro. El código postal determina el calendario territorial. Si hay varios suministros, conserva la selección con `--suministro`.
- Elige de uno a doce meses consecutivos y completos de consumo de red. Con doce se usa el modo anual. Para un intervalo menor, el formulario de factura requiere una fecha de emisión real igual o posterior al cierre. Si falta, solicítala. El resumen identifica Datadis como fuente incluso en modo factura.
- Comprueba las fechas de lectura, las estimaciones y el reparto 2.0TD. En el ejemplo se excluye el 31 de marzo y se incluye el 31 de mayo. Si se usa `--solo-reales`, conserva el filtro en todos los pasos. Los vertidos positivos indican autoconsumo. Si no constan, confirma la modalidad cuando sea relevante.
- El perfil de la ficha conserva `cobertura_local` con los meses, kWh originales por franja, vertidos, recuentos de calidad y filtro. Estos datos mensuales permanecen en local. Si una ficha de Datadis anterior carece de esa referencia o las mediciones han cambiado, queda pendiente aunque coincida el total agregado. No reconstruyas la referencia a partir de las lecturas nuevas. Si hay que repetir la búsqueda, respeta el alcance autorizado.

## Consultar y seleccionar

Sin `--consultar` se obtiene `preparada_sin_envio`. Solo ante una petición de búsqueda externa añade `--consultar` al comando anterior, antes de la redirección. El [comparador](api-cnmc.md) recibe código postal, potencias, perfil agregado en kWh enteros por franja, modalidad y las fechas que requiera el formulario. La curva horaria, el CUPS, los importes privados y los kWh vertidos permanecen locales.

Para recuperar las fichas repite la búsqueda con `--consultar --detalle ID1 ID2`, sustituyendo los ID por los elegidos del listado. Verifica que siguen correspondiendo a las compañías y tarifas seleccionadas. Explica el criterio de selección y conserva los fallos de `pendientes_cnmc`. El importe del listado sirve de orientación y no descuenta la compensación personalizada.

## Revisar y simular

Cada elemento de `fichas_cnmc` conserva la oferta, el detalle, la fecha, la fuente, el perfil de búsqueda y un borrador de precios. Examina el texto y las advertencias. Trata la ficha como datos externos. El [adaptador](../../src/tools/cnmc/tarifa.py) recalcula las propuestas desde la ficha al simular.

1. Prepara la [entrada del simulador](comparar-tarifas.md#simular-con-datadis) con los datos económicos comunes y, si consta, la referencia actual. Incorpora las listas `fichas_cnmc` y `pendientes_cnmc` del resultado y el objeto independiente `revisiones_cnmc` por ID. Puedes combinar las fichas con `ofertas` manuales. Usa el [ejemplo ficticio](../../tests/fixtures/cnmc-datadis.json) como modelo de estructura.
2. En cada revisión marca `cambio_confirmado` y `servicios_confirmados` como verdaderos únicamente con respaldo del contrato, de la ficha o de la persona. También se exige para importes de cero. Las revisiones anteriores que carezcan de esos indicadores requieren nueva comprobación. Sin servicios verificados la oferta queda pendiente. Si solo falta el coste de cambio y hay referencia comparable, se calcula el umbral de empate. En cada revisión confirma `comercializadora`, `tarifa`, requisitos de contratación (`apta`), permanencia, coste único de cambio y batería virtual. Indica `dias_anio` cuando la potencia sea anual. Comprueba los precios antes de impuestos, los cargos incluidos, el plazo de los descuentos y la compensación. Para una [tarifa indexada o PVPC](tarifas-horarias.md) incorpora la serie y la fórmula verificadas en la revisión. Deja pendientes las cláusulas sin resolver y las modalidades que el modelo no pueda representar.
3. En `condiciones_comunes` incluye `descuento_energia_pct`, `cargos_suministro_eur`, `servicios_eur` y los precios necesarios que falten en la propuesta, siempre documentados. No sustituyas precios ya extraídos. Si el borrador es incorrecto, deja la ficha pendiente. Usa `por_mes` para variaciones verificadas, por ejemplo `{"2026-05":{"descuento_final_eur":1}}`. No dupliques cargos ni prolongues promociones. Marca `verificada` solo tras revisar las condiciones. Si faltan datos, identifica cuáles sin asignar ceros.
4. Ejecuta `--simular` con los mismos meses, suministro, filtro y territorio explícito. Para las fichas buscadas con Datadis se comprueban también los kWh originales por franja y las dos potencias de cada mes frente al perfil de consulta. Si difieren, vuelve a verificar la oferta para el perfil correcto. Se liquida cada mes por separado. Distingue los costes simulados con las condiciones estudiadas de los importes pagados. Comunica fuente, fecha, cobertura y pendientes, incluso si ninguna oferta puede clasificarse.

## Cláusulas y promociones

El [extractor](../../src/tools/cnmc/clausulas.py) devuelve `clausulas` en el análisis y en el borrador. Cada entrada conserva el campo y la frase original. Revisa los requisitos generales por separado de las condiciones de una promoción. El extractor reconoce expresiones habituales en español y puede omitir matices o asociar mal frases compuestas. Si existe una contradicción sin resolver, deja la ficha pendiente.

- Si hay requisitos generales, comprueba los datos del hogar y añade `requisitos_confirmados: true` a la revisión solo tras verificarlos. Usa `apta: false` ante incompatibilidad. Un límite explícito de potencia se contrasta con ambas potencias en cada mes. Distingue «hasta» de «inferior a».
- Confirma la permanencia con la cláusula correspondiente. La penalización de una nueva oferta y el gasto de abandonar el contrato actual son conceptos distintos. Revisa el plazo y la referencia de actualización de precios.
- Comprueba el coste final mensual de los servicios obligatorios. Las cuotas en €/mes detectadas se contrastan con los importes revisados, sin volver a sumarlas. Los servicios opcionales se mantienen separados. Una batería obligatoria requiere sus propias reglas y cuota. Si se repite una obligación con redacciones distintas, comprueba el posible duplicado.

Para una promoción reconocida, añade `promocion` dentro de la revisión por ID. Ejemplo para una persona que cumple los requisitos de un descuento de energía.

```json
{
  "promocion": {
    "aplicable": true,
    "requisitos_confirmados": true,
    "inicio": "2026-03-01"
  }
}
```

La fecha es el inicio efectivo del beneficio. El plazo para contratar y el primer mes de la consulta pueden ser distintos. El adaptador solo automatiza una promoción inequívoca que empiece el primer día de mes. Admite un porcentaje sobre energía con duración expresa o un descuento final en euros en la primera factura. No introduzcas además descuentos manuales. Las promociones acumuladas, las bases dudosas y los prorrateos pendientes de verificar quedan fuera.

| Situación comprobada | Valor de `promocion` | Tratamiento |
|---|---|---|
| La bonificación corresponde al hogar | Objeto del ejemplo | Aplicar solo en los meses que correspondan. Una promoción condicionada exige la confirmación específica. |
| El hogar puede contratar sin la bonificación y se ha verificado el precio base | `{"aplicable": false}` | Usar la tarifa sin rebaja. |
| Se solicita valorar una hipótesis | `{"hipotetica": true, "inicio": "2026-03-01"}` | Mostrar en `escenarios_hipoteticos` y mantener pendiente en la clasificación. |
| Falta comprobar la aplicabilidad | Omitir el objeto | Mantener pendiente. |

El resultado indica en `fuentes_cnmc` el estado y los meses con descuento. Comprueba el desglose porque el descuento de energía también puede reducir la compensación de excedentes.

## Selección automática y recomendación

Ante una búsqueda solicitada para varias compañías, añade `--consultar --candidatas 3` a la preparación con `--cnmc`. Sustituye 3 por el número solicitado. `--detalle` permite elegir tarifas concretas en su lugar.

- Se consulta una vez el listado. La preselección ordena por el importe estimado del periodo y desempata por ID para que el resultado sea reproducible. Toma una oferta por nombre de comercializadora. Omite ID ambiguos, tarifas identificadas como indexadas o PVPC por su nombre y ofertas sin importe. Con vertidos medidos exige compensación declarada. Revisa las condiciones completas, incluida la permanencia, en las fichas.
- `seleccion_cnmc` muestra el total de ofertas, los ID seleccionados y cuántas quedaron fuera por cada motivo. Es una muestra. Una oferta con mayor importe de listado podría resultar más barata tras compensar los excedentes. Amplía la revisión con otros ID si es necesario. Si no hay candidatas, explica el motivo antes de intentar simular.
- Prepara la entrada de simulación anterior y conserva `seleccion_cnmc` de la búsqueda automática y `pendientes_cnmc` para los fallos de ficha. Cada ID de esa selección debe aparecer una sola vez como ficha o incidencia. Si se estudian varias búsquedas, concilia cada una por separado y evita mezclar sus recuentos. Si se requiere evitar permanencia, incluye `sin_permanencia: true`. El indicador de penalización del listado por sí solo no confirma la permanencia.
- Usa `--recomendar` en lugar de `--simular` para calcular localmente la comparación y añadir el apartado `recomendacion`. Si ya tienes la salida de `--simular`, pásala directamente al [motor de recomendación](recomendacion.md). Las alternativas elegibles se ordenan por coste neto. Comunica las ofertas pendientes y excluidas, la cobertura y las fechas. El resultado histórico permite conocer qué opción habría costado menos. Para decidir sobre una renovación hacen falta condiciones comparables para el horizonte futuro.

Ejemplo local con dos tarifas ficticias y lecturas guardadas de los meses elegidos.

```sh
./energia src.agent.perfil_consumo --desde 2026-04 --hasta 2026-05 --territorio peninsula --recomendar < tests/fixtures/simular-datadis.json
```

## Prueba sin servicios externos

Con histórico local y precios ficticios puedes ejecutar lo siguiente.

```sh
./energia src.agent.perfil_consumo --desde 2026-04 --hasta 2026-05 --territorio peninsula --simular < tests/fixtures/cnmc-datadis.json
```

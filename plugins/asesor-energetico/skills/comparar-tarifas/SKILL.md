---
name: comparar-tarifas
description: Simula el coste de tarifas eléctricas domésticas españolas 2.0TD para el mismo consumo y potencia. Úsala para comparar cuánto habría costado una factura o el consumo guardado de Datadis o estimar diferencias entre contratos con precios fijos, por franjas, indexados o PVPC, con o sin excedentes.
---

# Comparar tarifas

Ejecuta los ejemplos desde la carpeta que contiene [plugin.json](../../plugin.json), dos niveles por encima de este archivo. Resuelve antes las rutas de usuario a rutas absolutas. Para la instalación y las limitaciones de esta beta consulta la [guía local](../../README.md).

Aplica las [instrucciones del asesor](../../src/prompts/asesor-energetico.md). Si ya hay presupuestos finales comparables, basta comprobar las sumas y los costes de cambio en Python. Para reconstruir facturas usa el [modelo de cálculo y sus campos](../../docs/referencias/comparar-tarifas.md).

## Preparar el perfil común

- Para «¿cuánto habría pagado?», usa las fechas y el total de la [factura](../analizar-factura/SKILL.md) ya revisada. Para un horizonte futuro, simula también el contrato actual con sus condiciones aplicables. No proyectes una factura aislada a doce meses.
- Con una factura local puedes preparar el escenario desde la raíz. Revisa los avisos del lector. Si discrepan los consumos, añade `--fuente impreso` cuando las líneas cuadren con el total impreso o `--fuente perfil` tras confirmar la lectura del perfil. Confirma los campos nulos antes del cálculo.

```sh
./energia src.tools.facturas "$HOME/Documents/factura.pdf" |
  ./energia src.tools.simulador.comparar_tarifas --perfil
```

## Comparar con Datadis

Si se pide usar Datadis, revisa el [perfil horario](../analizar-perfil-consumo/SKILL.md) del suministro y territorio. Usa la [simulación con Datadis](../../docs/referencias/comparar-tarifas.md#simular-con-datadis) con las condiciones verificadas por entrada estándar. Por ejemplo, para dos meses concretos ejecuta `./energia src.agent.perfil_consumo --desde 2026-04 --hasta 2026-05 --territorio peninsula --simular` y proporciona el JSON sin identificadores. No sustituyas potencias, precios ni impuestos desconocidos por los de ejemplo.

- Para un intervalo explícito, respeta sus meses. Si hay huecos, señala qué falta y ofrece tramos completos. No juntes tramos separados. Si se piden los últimos meses completos, indica la selección y menciona los extremos parciales excluidos.
- Usa los kWh de las tres franjas y los vertidos de cada mes que entrega la herramienta. No sumes las facturas a estas medidas. Usa importes pagados solo si se verifica el suministro y coinciden las fechas. Si no consta el vertido, usa `sin_excedentes` únicamente con confirmación de ausencia de vertidos.
- Explica si la comparación es provisional por estimaciones, método desconocido o territorio supuesto. Identifica los meses, los supuestos y la procedencia de los precios. Para una prueba con datos ficticios etiqueta el resultado como ejemplo. Limita la conclusión a los meses simulados.

Si se piden ofertas del mercado para estas lecturas, sigue la [guía de la CNMC con Datadis](../../docs/referencias/cnmc-datadis.md). Si ya hay fichas, reutilízalas sin buscar de nuevo. Pasa `fichas_cnmc` y las `revisiones_cnmc` comprobadas por [analizar-oferta](../analizar-oferta/SKILL.md) a `--simular`. Mantén meses, territorio, suministro y filtro de lecturas. Explica las exclusiones de la búsqueda y la simulación. Clasifica solo los costes recalculados y limita el resultado a las ofertas estudiadas.

Si se pregunta qué compañía elegir, sigue [recomendar-comercializadora](../recomendar-comercializadora/SKILL.md#elegir-con-el-histórico-de-datadis). El modo local `--recomendar` incluye la simulación. Para explicar la decisión usa el apartado `recomendacion`, que tiene en cuenta las preferencias.

Para fichas de la CNMC verifica por separado el coste de cambio y los servicios obligatorios. Sigue la [guía de revisión](../../docs/referencias/cnmc-datadis.md#revisar-y-simular). Usa `desglose_eur` para explicar diferencias. Suma los apuntes con su signo y conserva los redondeos mensuales.

Conserva `perfil.cobertura_local` de la búsqueda y explica cualquier diferencia mensual. Para [promociones](../../docs/referencias/cnmc-datadis.md#cláusulas-y-promociones) usa la fecha efectiva y las confirmaciones de la revisión. Comprueba los meses de aplicación en `fuentes_cnmc` y evita duplicar descuentos. Separa `escenarios_hipoteticos` de `comparables`.

## Indexadas y PVPC

Usa la [guía horaria](../../docs/referencias/tarifas-horarias.md) con los mismos meses completos de Datadis, territorio y filtro. Comprueba los precios de todas las horas, incluidos los dos intervalos del cambio de otoño, y su unidad y fuente. Si solo hay totales por franja, pide la curva. Para una indexada confirma factor, margen y componentes incluidos. Para PVPC revisa elegibilidad, potencia y término de energía sin duplicar peajes ni cargos.

Usa `--consultar-pvpc` solo si se solicita consultar los precios públicos. Sin conexión trabaja con series aportadas. Con vertidos en PVPC verifica también el TCU y el precio horario de compensación. Explica la cobertura, la media ponderada, los componentes que faltan y el alcance histórico. Evita prometer precios futuros.

Para validar una fija solar frente al PVPC de 2026 con facturas y Datadis, sigue la [guía de validación](../../docs/referencias/tarifas-horarias.md#validación-con-facturas). Distingue el documento de cada mes de las extrapolaciones y el devengo confirmado del estimado. Identifica la fuente del indicador 1739. Muestra las hipótesis de saldo negativo fuera de la clasificación.

## Simular las opciones

1. Si se pide buscar candidatas, usa [la consulta de la CNMC](../consultar-ofertas-cnmc/SKILL.md). Revisa [cada oferta](../analizar-oferta/SKILL.md), su vigencia, requisitos, unidades, impuestos, promociones y cargos. El total del listado no sustituye al desglose. Si persiste una discrepancia relevante, aparta la oferta.
2. Usa las mismas lecturas originales y potencias para todas. Traduce las condiciones verificadas al modelo. Confirma precios sin impuestos, tipos fiscales aplicables, servicios obligatorios, coste de salida y [reglas de batería](../analizar-autoconsumo/SKILL.md). No dupliques el descuento de excedentes ni la cuota. No transfieras el saldo de un proveedor a otro.
3. Ejecuta el simulador local por entrada estándar con los campos necesarios, sin identificadores. El archivo de ejemplo y sus impuestos ficticios solo sirven para demostraciones. Para variantes cambia la entrada en memoria.

```sh
./energia src.tools.simulador.comparar_tarifas < tests/fixtures/comparar-tarifas.json
```

Presenta el intervalo, las fuentes y una tabla de costes finales, gasto de cambio ya incluido, ahorro o sobrecoste en euros y porcentaje sobre la referencia positiva. Explica qué concepto cambia el orden. Distingue empates, saldo sin gastar y ofertas pendientes. Sin referencia comparable, limita la respuesta al orden por coste. Si faltan condiciones, indica qué dato desbloquea el cálculo. No atribuyas a todo el mercado un resultado de la selección.

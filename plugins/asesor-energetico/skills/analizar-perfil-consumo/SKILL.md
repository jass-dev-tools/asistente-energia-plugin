---
name: analizar-perfil-consumo
description: Analiza hábitos por hora, día de la semana, mes, estación y año a partir del histórico local de Datadis. Úsala para comparar consumo y vertidos, revisar cobertura y estimaciones, obtener el reparto en punta, llano y valle 2.0TD e identificar posibles cambios de horario.
---

# Analizar el perfil de consumo

Ejecuta los ejemplos desde la carpeta que contiene [plugin.json](../../plugin.json), dos niveles por encima de este archivo. Resuelve antes las rutas de usuario a rutas absolutas. Para la instalación y las limitaciones de esta beta consulta la [guía local](../../README.md).

Sigue las [instrucciones del asesor](../../src/prompts/asesor-energetico.md). Ejecuta desde la raíz `./energia src.agent.perfil_consumo`. Si se especifica un intervalo, usa `--desde AAAA-MM --hasta AAAA-MM` con ambos extremos incluidos. Con solo `--desde` se analiza ese mes. Si aparecen varios suministros, pide seleccionar una referencia y añade `--suministro`. No muestres la referencia en el informe.

## Validar y presentar el perfil

- Indica fechas, cobertura y calidad. Revisa `meses_sin_datos` y los meses incluidos por magnitud. Separa los subtotales parciales. Si hay estimaciones o método desconocido, contrasta con `--solo-reales` y explica qué meses enteros se excluyen y si cambia la conclusión. Sin histórico ofrece [consultar Datadis](../consultar-datadis/SKILL.md). No descargues lecturas sin petición.
- Para un perfil general, identifica la hora de mayor media, su porcentaje de kWh dentro del grupo y las diferencias entre lunes a viernes y fin de semana. `hora_inicio` indica el comienzo del intervalo local. Si hay varios meses completos, compara al menos dos mediante `media_diaria_consumo_kwh` y, si consta, `media_diaria_excedentes_kwh`. Omite las medias nulas por falta de datos y conserva los ceros medidos. Evita inferir estacionalidad recurrente de un solo año.
- Usa [coincidencias](../../docs/casos-de-uso/analizar-perfil-consumo.md) para describir la frecuencia de vertido y consumo en la misma fecha. Indica ambas ventanas, umbral por hora, recuento y denominador. Redondea al presentar, después de calcular con las cantidades originales. No extrapoles coincidencias entre días a partir de medias horarias. Para cualquier recuento adicional exige un cálculo reproducible con fechas, umbral, agregación y base explícitos. Si falta, omite la cifra.
- Distingue los datos medidos de las hipótesis. Una coincidencia indica una posibilidad que comprobar. El contador no identifica el aparato ni cuánta energía se podría desplazar. No deduzcas producción, autoconsumo total, potencia máxima ni ahorro económico de las lecturas. No confundas horas del reloj con periodos tarifarios.

## Estaciones y año

- Para [comparar estaciones](../../docs/casos-de-uso/analizar-perfil-consumo.md#estaciones-y-años), muestra fechas, días cubiertos de los esperados, kWh y kWh/día por magnitud. Usa `comparacion_estacional` para los extremos entre estaciones completas. Las fechas identifican el mes de inicio. Si hay menos de dos completas, describe solo lo observado. Respeta los empates.
- El invierno va de diciembre a febrero. No unas enero y febrero al diciembre posterior. Para cuatro estaciones completas puedes usar de diciembre a noviembre si la persona no ha fijado otras fechas. Indica el intervalo elegido.
- Para un año concreto usa `anios_naturales`. Para los doce meses que terminan en el último mes consultado usa `ultimos_doce_meses`. Si el periodo está completo para esa magnitud, da el total y los meses con mayor y menor media diaria de `comparacion_mensual`. Si está incompleto, da solo el subtotal disponible, los meses que cubre y los huecos. Evita anualizar o sumar ventanas solapadas.
- Si hay estimaciones o métodos desconocidos, repite el mismo intervalo con `--solo-reales`. Explica qué meses salen, cómo cambian los días y la media y qué comparaciones siguen siendo posibles. La energía de los meses excluidos no mide el error de estimación.

## Punta, llano y valle

Incluye el reparto de energía [2.0TD](../../docs/referencias/periodos-2-0td.md) al analizar el perfil general o cuando se pida. Con territorio conocido usa `--territorio` seguido de `peninsula`, `baleares`, `canarias`, `ceuta` o `melilla`. Si `calendario_2_0td.territorio_supuesto` es verdadero, explicita el supuesto peninsular y comprueba el territorio antes de simular precios si hay dudas.

Usa `consumo_red.periodos_2_0td` para mostrar P1 punta, P2 llano y P3 valle en kWh y porcentaje. Comprueba que suman el consumo de los meses incluidos antes de redondear. Separa el desglose de `vertidos`. Ante un desglose nulo revisa la cobertura, los filtros y `meses_sin_calendario`. No asignes a estas franjas precios comerciales ni potencias contratadas por defecto.

Si piden comparar precios sobre este histórico, sigue [comparar-tarifas](../comparar-tarifas/SKILL.md#comparar-con-datadis). Usa `--simular` con las condiciones aportadas. Si piden buscar ofertas, prepara [la consulta con Datadis](../../docs/referencias/cnmc-datadis.md) mediante `--cnmc`. Para preguntas sobre hábitos conserva el perfil en kWh.

## Recomendación y seguimiento

Propón una prueba concreta, reversible y compatible con los requisitos conocidos. Antes de priorizar un equipo o fijar horarios, comprueba cuándo está disponible y qué permite su programación. Si la persona añade un dato, responde al cambio sin repetir el informe. Conserva sus restricciones y pregunta solo por la información que cambiaría la recomendación. Para una petición de hábitos, mantén el análisis en kWh. Si se solicita valorar el ahorro o una inversión, sigue el flujo del asesor con precios y condiciones verificados.

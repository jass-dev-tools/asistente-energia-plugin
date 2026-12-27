---
name: recomendar-comercializadora
description: Ayuda a decidir si conviene seguir con la compañía eléctrica o cambiar de tarifa doméstica en España. Úsala cuando se pida una recomendación a partir de presupuestos, facturas o tarifas comparadas, considerando promociones, penalizaciones, preferencias y confianza en el ahorro.
---

# Recomendar comercializadora

Ejecuta los ejemplos desde la carpeta que contiene [plugin.json](../../plugin.json), dos niveles por encima de este archivo. Resuelve antes las rutas de usuario a rutas absolutas. Para la instalación y las limitaciones de esta beta consulta la [guía local](../../README.md).

Aplica las [instrucciones del asesor](../../src/prompts/asesor-energetico.md). Si solo se solicitan importes, utiliza [comparar-tarifas](../comparar-tarifas/SKILL.md).

## Preparar la decisión

- Para decidir un cambio usa los próximos doce meses salvo que la persona elija otro horizonte. Comprueba perfil, fechas, vigencia de precios y coste de renovar. Una factura pasada solo permite explicar el periodo observado.
- Aprovecha los presupuestos comparables aportados. Si se solicita buscar candidatas, usa [la CNMC](../consultar-ofertas-cnmc/SKILL.md) y contrasta [las condiciones](../analizar-oferta/SKILL.md). Con excedentes verifica [la compensación y los saldos](../analizar-autoconsumo/SKILL.md) por periodo. No abras enlaces de clientes ni contrates.
- Recoge las restricciones expresas, incluida la permanencia. Separa las opciones incompatibles de las que requieren confirmación. Si una penalización es desconocida, conserva la incertidumbre y comunica el umbral que cambiaría la decisión.

## Elegir con el histórico de Datadis

Sigue la [guía de selección y recomendación](../../docs/referencias/cnmc-datadis.md#selección-automática-y-recomendación). Si se pide consultar el mercado, usa `--cnmc --consultar --candidatas N` con el número de compañías solicitado. Si no se especifica, empieza con tres y explica el alcance. Para una comparación ya hecha, reutiliza la salida del simulador sin repetir consultas.

Con las fichas revisadas o las tarifas aportadas, usa `--recomendar` en el perfil local. Conserva las fichas pendientes de consulta. Aplica las preferencias antes de indicar la mejor opción. Compara el coste neto con el contrato actual y la segunda opción, explica empates o cambios de ganadora sin promociones. Limita la conclusión a los meses y las candidatas estudiados. Si se pide decidir para el futuro, comprueba los presupuestos de renovación y contratación del mismo horizonte.

En `solo_periodo`, usa `conclusion_historica` para abrir con el resultado del intervalo, incluso cuando gane la tarifa actual. Reserva «mantener» o «cambiar» para una decisión futura respaldada por el motor. Respeta la confianza limitada si el perfil es provisional o falta conocer la renovación.

Si una promoción depende de un requisito sin confirmar, explica cuál es. Si se pidió una hipótesis, presenta `escenarios_hipoteticos` aparte, tras la clasificación verificada. Excluye esas cifras al identificar la ganadora, el ahorro verificado y el margen sobre la segunda.

Revisa `seleccion`, `pendientes` y `excluidas`. Separa las fichas que faltan de las simuladas que incumplen requisitos. Identifica cada tarifa simulada ausente de la tabla final y su motivo. Si solo resumes las más económicas, indica cuáles siguen siendo elegibles y su posición. No deduzcas que una oferta no seleccionada es más cara tras compensar excedentes.

## Ejecutar y explicar

Lee [el formato y las reglas de decisión](../../docs/referencias/recomendacion.md). Desde la raíz, pasa al motor local un escenario, el JSON de salida del comparador o presupuestos normalizados. Usa solo datos económicos, fechas y nombres comerciales. El ejemplo ficticio se ejecuta así.

```sh
./energia src.agent.recomendar < tests/fixtures/recomendacion.json
```

Abre con la decisión para el horizonte solicitado o el dato que la impide. Explica el coste de quedarse, la mejor alternativa elegible, la diferencia en euros y el porcentaje si procede. Menciona empates y condiciones decisivas, incluso la permanencia de la ganadora. Si la promoción cambia el resultado, explica qué opción gana al retirarla y cuánto costaría mantener el mismo perfil sin descuentos ni gastos puntuales.

Indica el grado de confianza y la razón concreta. Limita la conclusión a las ofertas estudiadas, identifica las fuentes y deja claro si son presupuestos aportados. Ante un histórico parcial, ofrece el resultado del intervalo disponible y pide solo lo que falte para cubrir el horizonte. No conviertas una comparación pasada en una recomendación anual.

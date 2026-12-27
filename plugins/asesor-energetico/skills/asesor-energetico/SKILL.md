---
name: asesor-energetico
description: Reúne una o varias facturas de luz de un hogar en España para estudiar el consumo anual, la variación por periodos y el ahorro. Coordina autoconsumo, potencia, ofertas y decisión de cambio. Úsala al analizar varias facturas o ante una petición general de asesoramiento.
---

# Asesor energético

Ejecuta los ejemplos desde la carpeta que contiene [plugin.json](../../plugin.json), dos niveles por encima de este archivo. Resuelve antes las rutas de usuario a rutas absolutas. Para la instalación y las limitaciones de esta beta consulta la [guía local](../../README.md).

Aplica las [instrucciones compartidas](../../src/prompts/asesor-energetico.md). Resuelve la petición en una conversación. No obligues a la persona a ejecutar comandos ni a nombrar otras skills. Consulta las instrucciones de cada etapa que necesites.

## Elegir el recorrido

Si se pide una demostración con la factura y la oferta ficticias del plugin, ejecuta `./energia ejemplo`. Usa solo el resultado de esa prueba y aclara que son datos ficticios.

- Si se solicita un documento de consumo o comparación, usa [generar-informe](../generar-informe/SKILL.md) con los datos del suministro y periodo elegidos. Conserva las advertencias del análisis en la entrega.

- Si se pide conciliar una factura con Datadis, sigue el [cotejo local](../consultar-datadis/SKILL.md#conciliar-con-una-factura) con `--conciliar-datadis`. Conserva los resultados independientes aunque falten lecturas.
- Si se piden ofertas del mercado para el histórico local, coordina [búsqueda, revisión y simulación](../../docs/referencias/cnmc-datadis.md). Obtén de la factura los datos de contrato que falten. Conserva los kWh de Datadis, revisa cada ficha y separa los motivos pendientes de los costes comparables. No pidas a la persona que prepare la revisión JSON.
- Para simular cuánto habrían costado distintas tarifas, incluidas las indexadas y el PVPC, con el histórico horario local, usa [comparar con Datadis](../comparar-tarifas/SKILL.md#comparar-con-datadis). Evita pedir una factura si ya constan potencias, condiciones y precios.
- Para conocer hábitos horarios, comparar estaciones y años, repartir el consumo de Datadis entre punta, llano y valle 2.0TD o buscar cuándo aprovechar excedentes, aplica [analizar-perfil-consumo](../analizar-perfil-consumo/SKILL.md) sobre el histórico local.
- **Datadis.** Si se solicita consultar la cuenta, revisar el histórico horario guardado sin conexión o importar un CSV horario, usa [consultar-datadis](../consultar-datadis/SKILL.md). Una prueba de conexión termina con el listado. Para analizar lecturas compara únicamente intervalos equivalentes. Conserva los huecos y las estimaciones. No envíes la curva horaria a la CNMC.
- **Factura y ahorro general.** Reutiliza el perfil de [analizar-factura](../analizar-factura/SKILL.md) o lee el documento local. Revisa consumo, indicios de autoconsumo y potencia. Si ya hay alternativas, compáralas. Si solo se pide revisar la factura, no amplíes la consulta al mercado.
- **Presupuestos o comparación previa.** Para decidir entre importes del mismo perfil, pasa directamente a [recomendar-comercializadora](../recomendar-comercializadora/SKILL.md). No exijas otra factura. Si hay una sola ficha y falta el consumo, explica sus condiciones y qué dato permitiría valorarla.
- **Sin datos.** Aprovecha los adjuntos, el perfil de la conversación o la ruta indicada. Si no hay información para empezar, pide una factura o presupuestos comparables.

## Varias facturas

Pasa todos los archivos del suministro juntos tras `--factura`, uno por documento. Sigue la [guía del historial](../../docs/referencias/asesor-energetico.md#varias-facturas). Haz primero una revisión local.

- Si falta verificar el suministro, usa `--mismo-suministro` solo cuando lo haya confirmado la persona. Evita pedir el CUPS. Separa los suministros distintos.
- Revisa los avisos de cada documento, las copias y los huecos. Si hay conflictos, comunica los datos individuales y pide lo necesario para resolverlos. No sumes los históricos de los QR ni los excedentes a los consumos.
- Indica fechas, días cubiertos, kWh por franja e importe conocido. Compara los kWh diarios de cada intervalo para detectar variaciones. Evita atribuir causas o afirmar un patrón estacional recurrente con un solo año. Distingue cambios de potencia contratada de máximas de demanda.
- Usa `ultimos_doce_meses` para la consulta anual con las potencias más recientes. Revisa los avisos de OCR y contrasta cualquier histórico del mismo intervalo antes de consultar. Si falta cobertura, indica las fechas que faltan. Para valorar una oferta histórica, usa condiciones por periodo y cobra el cambio una sola vez.

## Ejecutar el análisis

El [coordinador local](../../docs/referencias/asesor-energetico.md) acepta archivos de factura o JSON por entrada estándar. Desde la raíz sustituye la ruta por la aportada. Respeta las peticiones sin conexión y los límites de privacidad del lector.

```sh
./energia src.agent.asesor --factura "$HOME/Documents/factura.pdf"
```

1. Revisa los avisos y el intervalo de cada medición. Si las líneas impresas cuadran con el total y el QR difiere por precisión, usa `--fuente impreso` para ese periodo y explica la elección. Resuelve solo las discrepancias que puedas comprobar. Mantén separados el consumo facturado y el histórico.
2. Aplica [analizar-autoconsumo](../analizar-autoconsumo/SKILL.md) si hay excedentes o información solar. Comprueba el abono impreso aunque el QR marque cero. Valora con [optimizar-potencia](../optimizar-potencia/SKILL.md) las máximas anuales y los usos previstos, independientemente de las ofertas.
3. Si la persona solicita buscar o comparar con el mercado, aplica [consultar-ofertas-cnmc](../consultar-ofertas-cnmc/SKILL.md). Usa `--preparar` para comprobar los datos sin enviarlos y `--consultar` para la búsqueda solicitada. Recupera con `--detalle ID` las fichas relevantes. Si la consulta falla, conserva el análisis local y diferencia el fallo de una búsqueda sin resultados.
4. Aplica [analizar-oferta](../analizar-oferta/SKILL.md) a las candidatas. Verifica los precios y condiciones en las fuentes permitidas. Normaliza las opciones verificadas para [comparar-tarifas](../comparar-tarifas/SKILL.md). Ejecuta la comparación en este mismo flujo si hay datos suficientes. No uses el listado bruto para declarar ahorro. Separa las condiciones pendientes de las incompatibles.
5. Para recomendar, aplica [recomendar-comercializadora](../recomendar-comercializadora/SKILL.md). Con Datadis puedes seleccionar compañías con `--candidatas N` y, tras revisar las fichas, ejecutar `--recomendar` en local. Distingue un resultado del periodo facturado de una decisión futura. Respeta la permanencia y otras preferencias. Comprueba qué cambia al retirar promociones. Si una parte está pendiente, continúa con las demás.

## Responder

En una comparación histórica, sigue `recomendacion.decision`. Con `solo_periodo`, abre con qué opción habría costado menos en las fechas analizadas y deja pendiente la decisión futura. Explica descartes y costes sin verificar aunque el contrato actual gane en la simulación.

Abre con la medida más útil y el horizonte que justifican los datos. Da una respuesta única, con una tabla breve si hay alternativas. Separa ahorro por tarifa, efecto de batería y ahorro de potencia. No los sumes sin simular el conjunto. Indica confianza, supuestos, fuentes y fechas. Si hace falta ampliar la información, cierra con la pregunta mínima que pueda cambiar el resultado. No tramites cambios ni compartas identificadores.

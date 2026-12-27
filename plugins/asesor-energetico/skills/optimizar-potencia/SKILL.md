---
name: optimizar-potencia
description: Estudia si conviene reducir la potencia contratada de un suministro eléctrico doméstico 2.0TD en España. Úsala para revisar máximas de demanda, valorar cambios en punta y valle o calcular el ahorro del término fijo sin cambiar de compañía.
---

# Optimizar potencia

Ejecuta los ejemplos desde la carpeta que contiene [plugin.json](../../plugin.json), dos niveles por encima de este archivo. Resuelve antes las rutas de usuario a rutas absolutas. Para la instalación y las limitaciones de esta beta consulta la [guía local](../../README.md).

Aplica las [instrucciones del asesor](../../src/prompts/asesor-energetico.md). Mantén este análisis separado de la [comparación de tarifas](../comparar-tarifas/SKILL.md), que fija las mismas potencias para cada opción.

## Comprobar las mediciones

Usa el perfil de [analizar-factura](../analizar-factura/SKILL.md) y revisa sus avisos. Desde la raíz sustituye la ruta por la del documento local.

```sh
./energia src.tools.facturas "$HOME/Documents/factura.pdf" |
  ./energia src.tools.simulador.optimizar_potencia
```

- Distingue los kW contratados, la máxima demandada del último año y los kWh consumidos. Conserva P1 y P2 de potencia. No deduzcas picos a partir del consumo medio, paneles o excedentes.
- Ante una etiqueta dudosa, muestra ambos datos y pide el registro de la distribuidora de ese periodo. Si falta una máxima o supera la contratada, evita sugerir una bajada ahí. Averigua si hubo cortes, cargas puntuales o cambios de hábitos antes de valorar una subida.
- Comprueba que las mediciones sean representativas, incluyendo climatización, recarga de vehículo o cambios previstos. No presupongas que la generación solar estará disponible durante el pico.

## Valorar escenarios

Consulta el [modelo y los campos](../../docs/referencias/optimizar-potencia.md). Si hay una propuesta concreta, simúlala aun cuando solo se pueda calcular su efecto económico. Para generar una alternativa pide la reserva deseada si no se ha indicado. Distingue todo supuesto hipotético. Usa los datos mínimos por entrada estándar y no guardes el perfil privado.

```sh
./energia src.tools.simulador.optimizar_potencia < tests/fixtures/potencia.json
```

Resume por periodo la potencia contratada, máxima, holgura y alternativa si procede. Distingue el ahorro bruto anual antes de impuestos, el gasto puntual y la recuperación. Si faltan precios o costes, indica cuáles. Explica las dudas de medición y el riesgo de cortes antes de destacar el escenario de mayor ahorro. No garantices continuidad ni tramites cambios.

---
name: generar-informe
description: Genera un informe energético local en PDF o HTML con el histórico de Datadis de un hogar en España. Úsala cuando se pida un documento de consumo, autoconsumo, potencia o comparación de tarifas para consultar, imprimir o compartir.
---

# Generar un informe energético

Ejecuta los ejemplos desde la carpeta que contiene [plugin.json](../../plugin.json), dos niveles por encima de este archivo. Resuelve antes las rutas de usuario a rutas absolutas. Para la instalación y las limitaciones de esta beta consulta la [guía local](../../README.md).

Sigue las [instrucciones del asesor](../../src/prompts/asesor-energetico.md) y la [guía del generador](../../docs/referencias/informes.md). Ejecuta el generador desde la raíz y entrega los archivos locales solicitados.

1. Reutiliza el intervalo, suministro y territorio de la conversación. Comprueba los meses disponibles con [el perfil de consumo](../analizar-perfil-consumo/SKILL.md). Si hay varios puntos, identifica uno sin exponer referencias. Explica los periodos parciales. Conserva el año solicitado al mostrar cobertura y delimita las comparaciones al tramo completo que corresponda.
2. Para presentar hábitos basta Datadis local. Para ofertas usa [comparar tarifas](../comparar-tarifas/SKILL.md) y pasa las condiciones a `--simular`. Para la fija solar frente a PVPC usa `--factura` y la serie verificada. Extrapola solo con una referencia elegida expresamente. Distingue el devengo confirmado de una estimación. Consulta precios externos solo si se han pedido. Si falla la comparación, conserva el informe del perfil y explica qué falta.
3. Genera HTML y PDF salvo que se elija un formato. Usa `--salida` con una carpeta nueva y privada fuera del plugin, por ejemplo en `~/Library/Application Support/asistente-energia/informes/`. Si falta el motor de impresión, entrega el HTML y explica la limitación.
4. Comprueba los totales, las unidades y la cobertura. Revisa las páginas del PDF, la ausencia de identificadores y la separación de hipótesis. Si las ofertas aparecen numeradas, indica en la conversación qué tarifa comercial corresponde a cada número siempre que se conozca. Limita la conclusión al periodo observado. No envíes los archivos a terceros.

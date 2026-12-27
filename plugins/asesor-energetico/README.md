# Asesor Energético para macOS

Versión 1.0.0-beta.1 para pruebas. Las once skills comparten un motor Python local. En esta carpeta se encuentra el archivo `plugin.json`. Usa esta carpeta como directorio de trabajo de los ejemplos y especifica rutas absolutas para tus documentos.

## Preparación

Si usaste el instalador del catálogo, el entorno ya está preparado. Para una instalación manual con [uv](https://docs.astral.sh/uv/), ejecuta una vez `./energia preparar`. Este paso puede descargar Python 3.12 y las dependencias de `uv.lock`. Las llamadas posteriores a `./energia` usan el entorno de tu cuenta de macOS sin instalar paquetes.

## Prueba sin servicios externos

Ejecuta `./energia ejemplo`. La [factura ficticia](tests/fixtures/factura.txt) incluye 200 kWh facturados y 3.000 kWh de histórico. Para los mismos 30 días, la [alternativa](tests/fixtures/asesor.json) cuesta 53,17 € frente a 65,00 €. La diferencia es de 11,83 €.

Para revisar las opciones disponibles ejecuta `./energia src.agent.asesor --help`. Consulta el [flujo de análisis](docs/referencias/asesor-energetico.md), el [acceso opcional a Datadis](docs/referencias/datadis.md) y la [guía de informes](docs/referencias/informes.md).

## Límites de la beta

Contrasta con la factura y el contrato los importes, la vigencia, las franjas, las cuotas obligatorias y la compensación de excedentes. Hay errores conocidos que pueden alterar el orden de las tarifas. Revisa las condiciones antes de tomar decisiones. El asesor no realiza trámites.

## Privacidad

La conversación puede incluir los datos que compartas con el modelo y los resultados de herramientas. Usa ejemplos ficticios para probar el plugin. Evita compartir identificadores, enlaces QR completos o contraseñas en el chat. La búsqueda de ofertas transmite datos del perfil a la CNMC. La consulta de precios públicos y la conexión a Datadis son opcionales.

Las lecturas de Datadis y el llavero se comparten con otras instalaciones del asesor de la misma cuenta de macOS. Usa `./energia src.tools.datadis configurar` en la Terminal solo si deseas configurar o sustituir esa cuenta. Guarda los documentos personales fuera del plugin.

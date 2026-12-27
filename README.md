# Asesor Energético

Plugin local para Codex en macOS, disponible también en las sesiones locales de Codex de la aplicación de escritorio de ChatGPT. Incluye 11 skills para interpretar facturas de luz en España, estudiar el consumo, comparar tarifas y preparar informes.

**1.0.0-beta.1 · Para pruebas.** Hay errores conocidos que pueden cambiar la tarifa ganadora. Empieza por la demostración ficticia y contrasta los cálculos antes de tomar decisiones.

## Instalar desde un ZIP o un clon de Git

[**Descargar el ZIP para macOS**](https://github.com/jass-dev-tools/asistente-energia-plugin/releases/download/v1.0.0-beta.1/asistente-energia-plugin-1.0.0-beta.1.zip) · [Notas de la beta y suma de verificación](https://github.com/jass-dev-tools/asistente-energia-plugin/releases/tag/v1.0.0-beta.1)

1. Necesitas [Codex](https://developers.openai.com/codex/cli/) con el comando `codex plugin add` y [uv](https://docs.astral.sh/uv/getting-started/installation/). Si ya usas Homebrew puedes instalar uv con `brew install uv`. Chrome o Chromium solo son necesarios para imprimir PDF.
2. Descomprime **la carpeta completa** o clona el repositorio en una ubicación permanente. Conserva la carpeta oculta `.agents`, que contiene el catálogo. Mover la carpeta tras instalarla rompe la referencia del catálogo.
3. En Terminal, entra en la carpeta que contiene este README. Revisa el [instalador](instalar.command) y ejecuta el siguiente comando.

```sh
bash instalar.command
```

El instalador prepara Python 3.12 y las dependencias con uv, prueba una comparación ficticia y registra `asesor-energetico@energia` en Codex. La primera instalación puede requerir internet. No solicita credenciales de Datadis. Si tienes otro catálogo llamado `energia`, comprueba su origen con `codex plugin marketplace list` antes de instalar.

## Primera consulta

Reinicia la aplicación de escritorio o abre una sesión nueva en Codex. Selecciona **Asesor Energético** en el directorio de plugins locales y prueba esta petición.

> Analiza sin internet la factura y la oferta ficticias del plugin. ¿Cuánto habría ahorrado durante el periodo facturado?

Deberías ver 200 kWh facturados en 30 días y 3.000 kWh de histórico anual. Frente a los 65,00 € de la factura, la otra tarifa habría costado 53,17 €. El ahorro de 11,83 € corresponde a esos 30 días.

También puedes comprobar el motor directamente desde la raíz de la descarga.

```sh
./plugins/asesor-energetico/energia ejemplo
```

## Qué puedes consultar

- [Facturas y contratos](plugins/asesor-energetico/docs/referencias/asesor-energetico.md) para separar periodos, consumos e importes.
- [Comparación de tarifas](plugins/asesor-energetico/docs/referencias/comparar-tarifas.md), [autoconsumo](plugins/asesor-energetico/docs/referencias/autoconsumo.md) y [potencia](plugins/asesor-energetico/docs/referencias/optimizar-potencia.md).
- [Datos horarios de Datadis](plugins/asesor-energetico/docs/referencias/datadis.md) desde un CSV, el histórico local o tu cuenta.
- [Informes en HTML y PDF](plugins/asesor-energetico/docs/referencias/informes.md).

Para ejecutar los comandos de estas guías, entra primero en `plugins/asesor-energetico`.

## Privacidad y límites

Usa una sesión con ejecución local. El plugin necesita acceso a tu equipo y no funciona desde una conversación exclusivamente en la nube. El motor calcula en el Mac. Los documentos que adjuntes y los resultados de herramientas pueden formar parte del contexto de la conversación. Evita compartir credenciales, CUPS y enlaces QR completos.

La consulta al comparador de la CNMC transmite datos del perfil. Las consultas a Datadis y ESIOS también requieren conexión. El ejemplo incluido se ejecuta sin esos servicios. El histórico de Datadis y los informes se guardan fuera del plugin, bajo `~/Library/Application Support/asistente-energia/`. Consulta la [guía local](plugins/asesor-energetico/README.md) para configurar el llavero.

**Limitaciones conocidas de la beta**

- Comprueba cuotas simultáneas, franjas sin precio, promociones restringidas y condiciones de permanencia o renovación. El asesor puede omitir costes y recomendar una opción más cara.
- Revisa las facturas rectificadas, las líneas repetidas y las lecturas estimadas antes de agregar consumos o excedentes.
- Contrasta los nombres de las tarifas en los informes cuando haya ofertas homónimas. Verifica los periodos parciales y su cobertura.

## Actualizar o desinstalar

Para actualizar, usa la misma ruta de instalación. Con un clon de Git ejecuta `git pull --ff-only`. Con un ZIP sustituye la carpeta de distribución por la nueva versión completa. Vuelve a ejecutar `bash instalar.command` y abre una sesión nueva.

Para desinstalar, ejecuta desde otra carpeta los comandos siguientes. Retira el catálogo solo si corresponde a esta instalación.

```sh
codex plugin remove asesor-energetico@energia
codex plugin marketplace remove energia
```

La desinstalación conserva tus informes, el histórico, el entorno Python y las credenciales del llavero. Pueden estar en uso por otras instalaciones del asesor.

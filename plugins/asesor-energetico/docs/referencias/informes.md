# Informes energéticos privados

La [skill de informes](../../skills/generar-informe/SKILL.md) usa un único histórico local de Datadis. El [coordinador](../../src/agent/informe.py) calcula el perfil del intervalo y proporciona agregados al [generador](../../src/tools/informes/). Los importes proceden del [simulador](../../src/tools/simulador/). Un documento de consumo no necesita cuenta, internet ni llavero.

## Formatos y entrega

La salida predeterminada incluye `informe.html` e `informe.pdf` en `~/Library/Application Support/asistente-energia/informes/`. Usa `--salida` para elegir otra carpeta privada y `--formato html` o `--formato pdf` para obtener solo uno. Si los archivos ya existen, elige otra carpeta. La herramienta conserva los originales. Revisa la privacidad de la carpeta de destino, sobre todo si está sincronizada.

El HTML lleva estilos y gráficos SVG incorporados. Al abrirlo no se solicitan recursos remotos. El PDF se obtiene imprimiendo ese mismo documento con Chrome o Chromium local, con un perfil temporal separado y sin cabeceras de ruta. El generador comprueba el número de páginas y la presencia de texto antes de publicar. Si falla la impresión, se puede generar el HTML de forma independiente. Los archivos tienen permisos de lectura y escritura para el propietario. Contienen datos de consumo privados aunque se omitan identificadores.

## Solo consumo

Ejemplo para un histórico ya guardado. Indica el territorio real y las fechas inclusivas. Si hay varios suministros se selecciona uno mediante `--suministro` y la referencia local.

```sh
./energia src.agent.informe --desde 2026-04 --hasta 2026-05 \
  --territorio peninsula --salida "$HOME/Library/Application Support/asistente-energia/informes/perfil"
```

El [perfil](../casos-de-uso/analizar-perfil-consumo.md) conserva la cobertura de cada flujo. Los totales y medias incluyen los meses completos del intervalo por magnitud. La curva de vertido medio se representa junto a la de compra solo si coinciden los meses. La coincidencia diaria de vertidos y consumo nocturno es una pista para ensayar cambios. Sin producción medida no se calcula el porcentaje de autoconsumo directo.

## Mercado libre y PVPC

Usa `--simular` y el mismo objeto por entrada estándar que en [simular con Datadis](comparar-tarifas.md#simular-con-datadis). El ejemplo usa precios ficticios sobre el histórico local que exista en esas fechas. No lo uses como oferta real.

```sh
./energia src.agent.informe --desde 2026-04 --hasta 2026-05 \
  --territorio peninsula --simular --salida "$HOME/Library/Application Support/asistente-energia/informes/ejemplo" \
  < tests/fixtures/simular-datadis.json
```

Se admiten ofertas libres, indexadas, PVPC y [fichas revisadas de la CNMC](cnmc-datadis.md). Para preservar la privacidad, las ofertas directas se identifican por su posición original desde 1. Las fichas adicionales reciben números consecutivos después, por coste simulado. La tabla se ordena según el [motor de recomendación](recomendacion.md). El ahorro es el coste de la referencia menos el de cada oferta, con el gasto de cambio incluido una vez. Si falta la referencia solo se ordenan opciones. Las alternativas incompatibles, pendientes y las hipótesis se contabilizan aparte. La clasificación es histórica.

## Facturas solares y validación del PVPC

Para la [validación de meses naturales de 2026](tarifas-horarias.md#validación-con-facturas), pasa los documentos juntos. El llavero local permite comprobar que corresponden al mismo suministro de Datadis. Ejemplo con rutas ficticias y una serie local que contiene el objeto `horaria` completo.

```sh
./energia src.agent.informe --desde 2026-04 --hasta 2026-05 \
  --territorio peninsula --factura "$HOME/Documents/abril.pdf" --referencia 2026-04 \
  --devengo 2026-04 2026-05-10 --dias-hasta-devengo 3 --serie-local \
  --salida "$HOME/Library/Application Support/asistente-energia/informes/validacion" < "$HOME/Documents/serie.json"
```

Si se solicita consultar los precios, sustituye `--serie-local` y la redirección por `--consultar-pvpc`. La [guía de precios](tarifas-horarias.md#consulta-pública-opcional) explica la clave de ESIOS y la elección explícita de la copia pública con `--excedentes-luzfija`. Sin precios se conserva la reconstrucción de la fija cuando hay datos suficientes. No uses simultáneamente `--simular` y `--factura`.

La columna «PVPC menos fija» es positiva cuando el PVPC resulta más caro. Ante un saldo mensual de venta negativo se presentan dos hipótesis, primero con abono cero y después con repercusión del cargo. El contraste con lecturas reales usa el tramo continuo final sin horas estimadas, sin método desconocido ni liquidaciones pendientes. Las máximas anuales proceden del documento más reciente y requieren revisar los usos simultáneos antes de plantear una bajada.

Si el intervalo contiene huecos, genera el perfil para mostrar la cobertura y limita cada comparación a meses consecutivos completos. No combines facturas de suministros distintos.

### Facturas parciales, copias y rectificaciones

El informe admite una factura parcial dentro de un mes natural si hay curva completa, al menos una factura mensual y una referencia explícita para los meses sin documento completo. La simulación mensual conserva la referencia. Para el contraste documental se recortan las lecturas y los precios en hora local, se excluye la primera fecha de lectura y se incluye la última. Se recalculan la potencia, los impuestos y el límite de compensación para esos días. La columna «PVPC menos factura» se calcula frente al importe neto de la factura, sin usar la reconstrucción como base. No se totalizan periodos discontinuos ni se atribuye ahorro a liquidaciones pendientes.

Se descartan copias idénticas con el mismo número en ficheros distintos. Para aceptar una sustitución hacen falta original, abono íntegro y rectificativa con referencias impresas inequívocas al original, del mismo suministro, empresa e intervalo. Los identificadores se cotejan en memoria. Si las referencias son ambiguas o no se reconoce la cabecera, separa los documentos y comprueba la corrección antes de acumularlos. La fecha de cargo solo aproxima el devengo y cede ante una fecha explícita.

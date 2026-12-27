# Flujo del asesor energético

La [skill principal](../../skills/asesor-energetico/SKILL.md) interpreta la petición y revisa las condiciones comerciales. El [coordinador Python](../../src/agent/asesor.py) conecta los módulos existentes. Recibe una o varias facturas o un objeto JSON del proyecto y escribe resultados estructurados. Solo la opción de línea de comandos `--consultar` inicia una petición de red desde el coordinador.

## Revisión local

```sh
./energia src.agent.asesor --factura tests/fixtures/factura.txt
```

Acepta PDF, imagen o archivo de texto con el enlace QR. Si ya existe un perfil en memoria, también se puede pasar por entrada estándar. No registres el enlace personalizado ni guardes el perfil del cliente en el repositorio.

La salida separa `factura`, `historico`, `contrato`, `potencia` y, si hay indicios, `autoconsumo`. Revisa `avisos` y `pendientes`. La falta de una máxima de demanda se indica dentro de `potencia`. El bloque `periodo_facturado` conserva la fuente seleccionada para simular. El resumen original permite explicar las discrepancias. No deduzcas que faltan vertidos por la ausencia del bloque solar.

## Varias facturas

Pasa las rutas tras `--factura` o repite la opción. Cada archivo contiene una factura. En este ejemplo ficticio sabemos que todos los documentos pertenecen al mismo suministro.

```sh
./energia src.agent.asesor --factura tests/fixtures/facturas-2025/*.txt --mismo-suministro --preparar --periodo anual
```

El lector coteja localmente los CUPS detectados en el QR o en líneas identificadas del documento. Los descarta al terminar la lectura. Si no puede comprobar la coincidencia de todos, pide confirmación del suministro antes de usar `--mismo-suministro`. Esta opción mantiene el bloqueo cuando aparecen identificadores o códigos postales distintos. Los identificadores coincidentes no acreditan por sí solos la autenticidad del documento.

- `documentos` conserva la revisión individual en el orden de entrada. Las referencias empiezan en 1. Si una factura es ilegible, está rectificada, se solapa con otra o presenta lecturas dudosas, revisa `pendientes.historial` y los avisos individuales.
- `historial.periodos` ordena las lecturas. `duplicados` identifica perfiles idénticos contados una vez. `huecos` enumera las fechas y los días sin factura. `cambios_potencia` indica desde qué lectura se observa una potencia distinta.
- `observado` suma exclusivamente los días cubiertos y sus kWh. La media global divide el consumo por los días cubiertos. Los extremos de consumo diario se refieren a promedios de factura. Si falta algún importe, `importe_eur` queda vacío y `subtotal_eur` recoge los importes disponibles.
- `ultimos_doce_meses` exige lecturas consecutivas hasta la última fecha y un inicio exactamente doce meses antes. Con más de un año se conservan ambos resúmenes. Sin esa cobertura el asesor omite la consulta anual. Con varias facturas la consulta usa por defecto este intervalo, las últimas potencias y los indicios solares del año. Valida la vigencia del contrato antes de decidir.

Si el histórico de un QR abarca exactamente las mismas fechas, `discrepancias_anuales` indica qué franjas difieren. Antes de consultar el mercado, aclara la diferencia. Una vez revisada, `--fuente perfil` confirma las franjas facturadas del perfil y `--fuente impreso` selecciona los desgloses impresos. La elección se aplica a todos los documentos del conjunto.

Para comparar los dos primeros meses con la [oferta ficticia](../../tests/fixtures/oferta-dos-meses.json), ejecuta desde la raíz el siguiente comando.

```sh
./energia src.agent.asesor --factura tests/fixtures/facturas-2025/01.txt tests/fixtures/facturas-2025/02.txt --mismo-suministro --con-ofertas < tests/fixtures/oferta-dos-meses.json
```

Con varios periodos, organiza `completar` por fecha final de lectura en formato `AAAA-MM-DD`. La oferta debe cubrir en orden todos los intervalos observados, incluso si hay más de un año. El selector `--periodo` solo afecta a la CNMC. El [simulador](comparar-tarifas.md) admite periodos consecutivos de hasta un mes cada uno. Una factura más larga puede contribuir al historial de consumo. Para simularla hacen falta lecturas intermedias.

## Ofertas del mercado

Añade `--preparar` para verificar el perfil sin enviarlo. Si se ha solicitado una búsqueda, usa `--consultar` en su lugar. Las opciones de [la integración de la CNMC](api-cnmc.md) son compatibles con este flujo.

- `--periodo factura` utiliza la factura. `--periodo anual` exige un histórico de doce meses con fechas verificables. El selector solo se refiere a la consulta del mercado.
- `--fuente impreso` selecciona las tres líneas de consumo del documento. `--fuente perfil` permite confirmar la lectura del perfil tras revisar una discrepancia. No mezcles el detalle impreso mensual con la consulta anual.
- `--autoconsumo si` permite declarar la instalación si el perfil no lo indica. Usa `--autoconsumo no` solo si se ha confirmado que no hay instalación. En ese caso el simulador utiliza cero kWh vertidos, salvo que haya indicios contradictorios.
- `--consultar --detalle ID` valida una oferta del listado y analiza su ficha. Verifica el resultado con la [skill de ofertas](../../skills/analizar-oferta/SKILL.md). El analizador extrae evidencias y la persona que evalúa la oferta o el asesor en Codex revisa la aplicación de cada cláusula.

`mercado.estado` distingue `sin_consulta`, `preparada_sin_envio`, `consultada` y `error`. Una consulta con cero ofertas tiene estado `consultada` y total cero. Un error de una etapa se comunica en `pendientes` cuando se puede conservar el resto del análisis.

## Comparar en el periodo de la factura

```sh
./energia src.agent.asesor --factura tests/fixtures/factura.txt --con-ofertas < tests/fixtures/asesor.json
```

El [ejemplo](../../tests/fixtures/asesor.json) aporta ofertas revisadas y datos fiscales ficticios para la [factura de prueba](../../tests/fixtures/factura.txt). Para casos reales, pasa por entrada estándar los campos normalizados en memoria. Nunca uses las cifras del ejemplo como valores predeterminados.

- `completar` permite incorporar únicamente datos pendientes de alquiler, tipos fiscales, mínimo del impuesto eléctrico y excedentes en kWh. No sustituye fechas, potencias, consumos ni importes conocidos.
- `ofertas` sigue el [formato del comparador](comparar-tarifas.md). Cada tarifa debe cubrir las mismas fechas y explicitar servicios, costes de cambio, descuentos y batería. `sin_permanencia` permite filtrar la decisión.
- La referencia es el total facturado, con los descuentos ya aplicados. El resultado histórico no permite prometer ahorro futuro. Revisa las alternativas excluidas y pendientes de la recomendación antes de explicar el orden.

## Otras entradas

Sin `--factura`, proporciona un único JSON por entrada estándar. El coordinador reconoce perfiles del lector, fichas individuales con detalle, escenarios de [autoconsumo](autoconsumo.md) o [potencia](optimizar-potencia.md), escenarios de comparación, resultados del comparador y [presupuestos para decidir](recomendacion.md).

```sh
./energia src.agent.asesor < tests/fixtures/recomendacion.json
./energia src.agent.asesor < tests/fixtures/comparar-tarifas.json
```

Las consultas específicas que no requieren un diagnóstico completo pueden ir directamente a la skill correspondiente.

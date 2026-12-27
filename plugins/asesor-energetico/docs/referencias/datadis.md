# Consultar Datadis desde el asesor

La [skill](../../skills/consultar-datadis/SKILL.md) utiliza el [cliente local](../../src/tools/datadis/) para acceder a suministros propios. Ejecuta los ejemplos desde la raíz con las [dependencias instaladas](../../README.md).

## Acceso personal en macOS

```sh
./energia src.tools.datadis configurar
./energia src.tools.datadis probar
```

Si ya tienes la cuenta del asesor configurada, basta con `probar`. Para crear o sustituir la entrada, ejecuta `configurar` en tu terminal. Introduce usuario y contraseña cuando se soliciten. Ambos quedan ocultos. El comando realiza una prueba y, tras recibir una respuesta válida, guarda la cuenta en el llavero de macOS bajo el servicio `asistente-energia.datadis` y la cuenta `personal`. Puedes eliminar la entrada desde Acceso a Llaveros.

La prueba solicita un token y lista los suministros propios. El token solo se usa en memoria. Si el listado es parcial, el número de suministros visibles puede ser inferior al real. Un fallo de una distribuidora no invalida por sí solo la autenticación. Revisa los permisos del llavero o el acceso en [Datadis](https://datadis.es/login) si la conexión falla. Evita reintentos seguidos.

## Consultar medidas

```sh
./energia src.tools.datadis consumos 2025-01
./energia src.tools.datadis consumos 2025-01 --hasta 2025-03 --zona canarias
```

Los dos meses extremos están incluidos. Si aparecen varios suministros, añade `--suministro` seguido de una referencia local de `probar`. Al cambiar la contraseña del mismo usuario se conserva la referencia. Al configurar otro usuario o borrar la entrada del llavero y crearla de nuevo se genera un espacio distinto. Las lecturas antiguas siguen disponibles en el histórico local.

`consumos` siempre comprueba la cuenta y los suministros actuales. Consulta los meses en orden y se detiene ante un error. Cada mes se guarda en una transacción independiente. Los datos de los meses anteriores siguen disponibles.

1. Durante 24 horas se reutiliza la caché privada de `~/Library/Caches/asistente-energia/datadis/`, incluso para meses parciales.
2. Una vez caducada, se reutiliza el histórico si hay consumo válido para todas las horas, sin estimaciones ni incidencias. Si constan vertidos solo para algunas horas, se revisa el mes. La ausencia de toda la serie de vertidos deja ese dato desconocido.
3. Para los demás meses se solicita la curva a Datadis y se incorporan las horas nuevas. Se admiten correcciones de igual o mejor calidad. Una estimación o una medida ausente conserva la lectura real previa. La salida indica si se combinan fuentes.

Añade `--actualizar` para revisar también meses completos una vez caducada la caché. Para una consulta puntual sin leer ni escribir caché ni histórico usa `--sin-cache`. La duración de la caché es una decisión local. Ante HTTP 429 el cliente se detiene y muestra la espera de `Retry-After` cuando se puede interpretar. Si no consta el plazo, evita repetir la petición y usa el histórico o un CSV local.

## Histórico local sin conexión

```sh
./energia src.tools.datadis historial
./energia src.tools.datadis historial 2025-01 --hasta 2025-03
./energia src.tools.datadis importar-cache
```

`historial` lee SQLite sin usar red, caché ni llavero. Sin fechas abarca del primer mes guardado al último. Con una fecha muestra ese mes. Si aparecen varias referencias locales, repite la consulta con `--suministro` y la referencia elegida. La salida distingue `meses_sin_datos` de los meses con lecturas parciales. Puedes añadir `--detalle` para revisar horas.

`importar-cache` copia los archivos locales válidos, incluso caducados. Respeta los originales y solo completa huecos al repetir la importación. Las cachés antiguas carecen de zona. Por defecto se usa horario peninsular. Si hay suministros en zonas distintas, importa por separado con `--suministro` y añade `--zona canarias` cuando corresponda. Cada suministro conserva su zona. Un archivo inválido se cuenta como rechazado.

El archivo `~/Library/Application Support/asistente-energia/datadis/historial.sqlite3` contiene hábitos de consumo. Se guarda sin caducidad, con permisos privados del usuario de macOS y sin cifrado propio. Conserva una referencia local, fechas, horas, medidas decimales en kWh, método e incidencias. Omite CUPS, direcciones y credenciales. Cualquier proceso de esa cuenta de macOS con acceso al archivo puede leerlo. Para eliminar el histórico, cierra las consultas y borra la base desde Finder. Borra también la caché si quieres evitar que se vuelvan a incorporar esas copias.

## CSV local

```sh
./energia src.tools.datadis csv tests/fixtures/datadis.csv --detalle
```

Este recorrido funciona sin red, llavero ni caché. Las lecturas del CSV quedan fuera del histórico. Lee archivos UTF-8 o Windows-1252 separados por punto y coma, coma o tabulador. Usa un archivo por suministro. Las columnas mínimas son `Fecha`, `Hora` y `Consumo_kWh`. El [ejemplo ficticio](../../tests/fixtures/datadis.csv) incluye `CUPS`, `Metodo_obtencion` y `Excedentes_kWh`. Si hay columna CUPS, se comprueba que sea única y se omite de la salida.

## Interpretar la cobertura

- Usa fechas locales y horas de cierre de 1 a 24, también con formato `HH:00`. Por defecto se usa Europe/Madrid. Para Atlantic/Canary añade `--zona canarias`. El calendario tiene en cuenta días de 23 y 25 horas. En el cambio de otoño se admiten las dos apariciones de la hora repetida. Sin desfase UTC la etiqueta por sí sola no identifica cuál es la primera.
- `--detalle` incluye la curva horaria normalizada. Las horas estimadas y las de método desconocido se contabilizan aparte. Un mes completo puede contener estimaciones. Si faltan lecturas se devuelve un subtotal, sin completar huecos ni descontar los excedentes.
- Se rechazan horas duplicadas fuera del cambio horario y tramos de quince minutos. Revisa la convención horaria del archivo antes de adaptar otro formato.
- La API admite las variantes `consumptionKWh` y `consumptionkWh`, así como `surplusEnergyKWh` y `surplusEnergykWh`. El lector acepta decimales y notación científica. Los campos duplicados con valores iguales cuentan una sola vez. Si se contradicen o la cifra es inválida, la medida queda pendiente sin afectar a la otra magnitud.
- `horas_recibidas` cuenta filas y `horas_faltantes` cuenta intervalos ausentes. Revisa también `horas_con_consumo_medido` y `horas_con_excedentes_medidos`, que incluyen estimaciones identificadas por separado. `incidencias_medidas` cuenta los errores y `primeras_incidencias` conserva hasta cinco diagnósticos sin el valor original. Los CSV con valores inválidos requieren corregir el dato local antes de importarlos.
- La integración proporciona medidas de energía en kWh. La prueba de cuenta no comprueba la disponibilidad de curvas de cada distribuidora. La [simulación de tarifas horarias](tarifas-horarias.md) se activa por separado con las condiciones del contrato.

## Conciliar una factura

```sh
./energia src.agent.asesor --factura "$HOME/Documents/factura.pdf" --conciliar-datadis
```

El [coordinador](../../src/agent/conciliacion.py) contrasta cada archivo indicado tras `--factura` con SQLite en modo de lectura. La opción es explícita. No descarga medidas ni inicia sesión en Datadis. Usa el llavero local para derivar la referencia del suministro. El lector compara en memoria el código de la factura y las variantes de 20 caracteres y sufijo `0F`. Exige una única coincidencia almacenada. Otros sufijos permanecen separados. `--mismo-suministro` solo confirma la relación entre facturas.

- Las fechas de `conciliacion.desde` y `hasta` son los días de consumo incluidos. El día inicial del QR se excluye y el final se incluye. Se comprueban las horas en la zona del suministro, aunque el intervalo cruce meses o cambios horarios.
- Para consumo se prefiere el desglose de tres franjas si suma el total declarado. Si falta alguna franja en el perfil y solo hay un total impreso coherente, se puede contrastar el total. En caso de conflicto revisa los originales antes de elegir `--fuente impreso` o `--fuente perfil`. Esta selección también afecta a otras etapas del asesor.
- Para excedentes se comparan kWh compensados y vertidos. Revisa las condiciones y límites de compensación antes de interpretar una diferencia. Se mantienen independientes las dos magnitudes y nunca se convierten euros a kWh.
- `diferencia_kwh` se calcula restando Datadis a la factura sin redondear. `coincide` exige igualdad. `compatible_con_redondeo` exige que Datadis redondeado a dos decimales coincida con la factura. Si la cantidad facturada tiene más decimales se respetan. Los empates se redondean hacia arriba. El resto se marca como `diferencia`.
- `pendiente` indica datos insuficientes para esa magnitud. Revisa las horas válidas, los subtotales, las incidencias y los meses sin datos. Si hay estimaciones o método desconocido, el resultado es provisional. Si no se puede identificar el suministro o validar el periodo, consulta `pendientes.conciliacion`.
- Con varias facturas se genera un resultado por documento. Evita sumar las diferencias de copias o intervalos solapados. La conciliación no modifica los cálculos de ahorro.

## Referencias

El [manual de Datadis, apartados 2 y 4](https://icaen.gencat.cat/web/.content/20_Energia/210_auditoriesenergetiques/enllacos/MANUAL-API-PRIVADA-Y-AGREGADA.pdf) documenta la autenticación y las consultas propias. Para las [respuestas de la versión 2](https://ctr-datadis.readthedocs.io/es/latest/_modules/datadis_python/models/responses.html) el cliente lee `supplies`, `timeCurve` y `distributorError`.

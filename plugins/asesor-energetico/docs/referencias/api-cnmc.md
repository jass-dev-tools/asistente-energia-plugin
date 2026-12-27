# Comparador de electricidad de la CNMC

El [cliente Python](../../src/tools/cnmc/) usa las consultas GET del [comparador público](https://comparador.cnmc.gob.es/). Las rutas y los campos se comprobaron con perfiles ficticios. El formato puede cambiar.

| Operación | Ruta |
|---|---|
| Listado | `/api/publico/ofertas/electricidad` |
| Ficha de un ID del listado | `/api/publico/oferta` |

## Entrada y privacidad

El nombre de la tarifa debe coincidir entre listado y detalle. Cuando la ficha identifica una empresa distinta de la marca del listado, el cliente solo admite parejas verificadas con el dominio HTTPS esperado. La primera corresponde a [niba y su titular FASTLIGHT](https://niba.es/aviso-legal). El campo `empresa_ficha` conserva la denominación de la ficha.

La entrada estándar recibe el JSON del [lector de facturas](parametros-qr.md). Por defecto, la salida indica `preparada_sin_envio`. Con `--consultar` se envían el código postal, las dos potencias contratadas, los kWh de las tres franjas, el indicador de autoconsumo y parámetros del formulario doméstico (tarifa 4 y perfil estándar 13). En modo factura se incluyen las fechas de lectura y emisión. Para el detalle se añade el ID de la oferta y se ajustan los filtros de servicios y permanencia.

El cliente no transmite el PDF, su enlace personalizado, el CUPS, los importes del contrato ni datos bancarios. No guarda las respuestas, no sigue redirecciones y omite la URL de los mensajes de error.

## Periodos y redondeo

| Opción | Consumos de referencia | Lectura del importe |
|---|---|---|
| `--periodo factura` (predeterminado) | Franjas de una factura ordinaria, inicio de lectura excluido y fin incluido | Estimación para ese intervalo. La fecha de emisión es necesaria para evitar listas vacías. |
| `--periodo anual` | Franjas del histórico con 365 o 366 días comprobados | Estimación de doce meses. El segundo año solo se muestra si el servicio aporta una estimación positiva. |

El formulario usa `consumoAnualE` e `importePrimerAnio` en ambos modos. El cliente conserva el modo, las fechas de referencia y los días. Valida las tres franjas devueltas por el servicio antes de aceptar el listado.

El servicio requiere kWh enteros. Se redondea el total al entero más cercano y se reparten las unidades restantes entre las franjas con mayor parte decimal. El resumen mantiene las mediciones originales y los enteros enviados. Si difieren el QR y el desglose, `--fuente impreso` selecciona las tres líneas impresas verificadas y `--fuente perfil` selecciona las franjas del perfil. La selección de consumo no resuelve discrepancias de potencia o fechas.

## Autoconsumo

El perfil detecta excedentes en las líneas impresas o en el abono del QR. También se puede indicar `--autoconsumo si` o `--autoconsumo no`. Sin indicios, el resumen conserva el estado desconocido y la consulta usa el formulario general.

El indicador de autoconsumo no filtra por sí solo el listado. Se distingue cada oferta con `compensa_excedentes` verdadero, falso o sin confirmar. Los parámetros técnicos `energiaAutoconsumo` y `potenciaAutoconsumo` se envían a cero para obtener una referencia sin valorar la instalación. Estos ceros no representan mediciones. La potencia contratada y la potencia de los paneles son datos distintos.

Para una comparación solar todavía hay que valorar la energía vertida de cada periodo, los límites del abono y las posibles cuotas y reglas de batería virtual. El listado proporciona candidatos y condiciones. La [simulación con Datadis](cnmc-datadis.md) calcula el coste local de las fichas revisadas.

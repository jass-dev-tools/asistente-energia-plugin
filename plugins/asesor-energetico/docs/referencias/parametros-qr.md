# Parámetros del QR de la factura

El [lector local](../../src/tools/facturas/) distingue las variantes de la [resolución de 2021](https://www.boe.es/buscar/doc.php?id=BOE-A-2021-11035) y su [modificación de 2022](https://www.boe.es/diario_boe/txt.php?id=BOE-A-2022-16989). Lee el enlace HTTPS de `comparador.cnmc.gob.es/comparador/QRE` sin abrirlo.

| Campos | Interpretación |
|---|---|
| `iniF`, `finF`, `cfP1` a `cfP3` | Fechas y kWh facturados en punta, llano y valle. El inicio del QR queda excluido y el final incluido. |
| `iniA`, `finA` si figura, `caP1` a `caP3` | kWh históricos. El intervalo puede ser inferior al año. Si falta el final, se deja sin confirmar. |
| `cp`, `com`, `peaje` | Código postal, código de comercializadora y peaje. El lector está orientado a 2.0TD (18). |
| `tc`, `finContrato`, `finPen` | Modalidad, fin de contrato y fin de penalización. El segundo carácter de los códigos modernos indica cuota mensual fija. |
| `pP1`, `pP2`, `pmaxP1`, `pmaxP2` | Potencia contratada y máximas demandadas en kW. P1 y P2 de potencia son punta y valle. |
| `prP1`, `prP2`, `prE1` a `prE3` | Precios de potencia en €/kW al año y energía en €/kWh antes de impuestos y descuentos. |
| `imp`, `fFact`, `tf` | Total de factura en euros con impuestos, emisión y tipo de factura. |
| `impPot`, `impEner`, `impSA`, `exc`, `dtoBS` | Importes en euros de potencia, energía o cuota, servicios, compensación y descuento de bono social. Se conservan separados del total. |

## Perfil y límites

Los campos `pmaxP1` y `pmaxP2` corresponden al último año de demanda. Se indica en `contrato.periodo_maximas` con `ultimo_anio`. El lector conserva por separado `factura.maximas_anuales_impresas_kw` cuando reconoce la tabla de máximas del documento. Mantiene sus etiquetas originales incluso si aparece P3. Consulta el [modelo de potencia](optimizar-potencia.md) antes de interpretar una discrepancia.

El lector incorpora a `factura.gastos_impresos` el alquiler del contador y los tipos de impuesto eléctrico e IVA identificados en el detalle. Verifica los porcentajes frente a la base y cuota impresas, y deja los conceptos ambiguos o duplicados pendientes. El [comparador](comparar-tarifas.md) los usa para preparar el periodo original. El mínimo fiscal por MWh requiere comprobación independiente.

La salida contiene `origen`, `contrato`, `factura`, `historico` y `avisos`. Las fechas se expresan como AAAA-MM-DD. Un valor desconocido aparece como `null`. Solo se calcula `total_kwh` con las tres franjas presentes. En otro caso, `subtotal_kwh` recoge la suma disponible y `faltan` enumera las franjas ausentes. El total que figure impreso se conserva en `total_declarado_kwh`.

El lector reconoce campos impresos con etiquetas explícitas como «Consumo facturado», «Total factura» o «Potencia contratada P1». Puede recuperar la razón social cuando el texto indique expresamente la comercializadora. Un código R2 por sí solo no identifica el nombre de la oferta. Ante discrepancias, confirma los datos con el original antes de simular.

Cuando reconoce líneas de energía o compensación por autoconsumo, conserva sus cantidades en `factura.detalle_impreso`, por concepto y franja. Los kWh de excedentes se expresan como magnitud positiva y el importe en euros mantiene el signo impreso. El campo `excedentes_eur` del QR sigue separado para detectar discrepancias. Las lecturas del contador no sustituyen al desglose facturado.

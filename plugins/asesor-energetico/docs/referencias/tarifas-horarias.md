# Simular tarifas indexadas y PVPC

Usa el [perfil de Datadis](../../src/agent/perfil_consumo.py) con `--simular` o `--recomendar`. Cada tarifa se liquida sobre las mismas horas de los mismos meses completos. Se pueden comparar una fija, una indexada y el PVPC, incluso si la tarifa actual es variable. Una factura con tres totales P1/P2/P3 por sí sola no permite reconstruir el coste horario.

## Datos comunes

El [modelo de comparación](comparar-tarifas.md) sigue determinando potencia, impuestos, contador, servicios, compensación y gasto de cambio. Verifica los importes de cada periodo. Una oferta horaria necesita `apta: true` tras comprobar sus requisitos y una serie `horaria` al nivel del nombre de la tarifa. Omite `energia_eur_kwh` en sus condiciones. La serie se aporta por entrada estándar y solo se utiliza en memoria.

En una ficha concreta de la CNMC, incluye `horaria` dentro de la revisión por ID, separada del documento externo. Si la ficha propone también un precio fijo de compra, aclara la discrepancia antes de simular. La preselección automática de la CNMC sigue reservada a las tarifas que puede revisar sin una serie externa.

## Indexada

Ejemplo parcial con las dos primeras horas de abril de 2025 en la Península. Para ejecutar la comparación se necesitan las 720 horas del mes, incluidas las horas sin consumo.

```json
{
  "modalidad": "indexada",
  "territorio": "peninsula",
  "fuente": "Serie contractual ficticia de abril de 2025",
  "unidad": "€/MWh",
  "factor": "1.1",
  "margen_eur_kwh": "0.02",
  "precios": [
    {"inicio": "2025-04-01T00:00:00+02:00", "precio": "-100"},
    {"inicio": "2025-04-01T01:00:00+02:00", "precio": "300"}
  ]
}
```

El [motor horario](../../src/tools/simulador/horaria.py) convierte el índice a €/kWh, lo multiplica por el factor contractual y añade el margen en €/kWh. El margen admite un valor único o un objeto con P1, P2 y P3 según el calendario local 2.0TD. Si la serie ya expresa todo el precio de compra antes de impuestos, usa factor 1 y margen 0 tras verificarlo. Si la fórmula exige otros componentes, aporta la serie final verificada o deja la tarifa pendiente. Una cotización mayorista aislada no determina el precio minorista.

Con vertidos, indica el precio final de venta en la columna `excedentes` de cada hora o un precio fijo `precio_excedentes_eur_kwh` en las condiciones, según el contrato. El factor y el margen afectan solo a la compra. Se admiten horas con precio negativo. Si el agregado mensual de compra o de venta resulta negativo, se requiere verificar la liquidación antes de clasificar.

## PVPC

Comprueba la elegibilidad del suministro y las condiciones aplicables en el [Real Decreto 216/2014](https://www.boe.es/buscar/act.php?id=BOE-A-2014-3376). El motor comprueba el límite de 10 kW en cada periodo de potencia. Quedan fuera de este modelo los descuentos comerciales, el bono social como descuento y la batería virtual.

La columna `precio` corresponde al término de facturación de energía activa (FEU) antes de impuestos. La [curva de Red Eléctrica](https://www.ree.es/es/operacion/sistema-electrico/pvpc) incluye peajes y cargos de energía. Evita duplicarlos. Aporta por separado precios de potencia, financiación del bono social cuando corresponda y demás importes aplicables.

Con autoconsumo acogido a compensación simplificada, el [artículo 14 del Real Decreto 244/2019](https://www.boe.es/buscar/act.php?id=BOE-A-2019-5089#a14) distingue la energía comprada a efectos del límite de compensación y el precio de los vertidos. Añade el coste horario de energía `tcu` y la remuneración horaria de excedentes `excedentes` en las mismas unidades. El abono del mes se limita a la suma de kWh de red por su TCU. Los peajes y cargos de energía quedan fuera de ese límite.

Ejemplo de una fila ficticia de la serie PVPC de un suministro con vertidos.

```json
{"inicio":"2025-04-01T00:00:00+02:00", "precio":"100", "tcu":"50", "excedentes":"80"}
```

Indica `modalidad: "pvpc"`, territorio, fuente, unidad y precios. Omite factor y margen. El precio de excedentes debe ser el de compensación verificado, con los ajustes aplicables.

## Consulta pública opcional

Solo si se solicita obtener precios públicos, usa `--consultar-pvpc` y una tarifa con `"horaria": {"modalidad": "pvpc"}`. El [cliente de ESIOS](../../src/tools/esios.py) solicita el [archivo 70](https://api.esios.ree.es/archives/70/download_json?locale=es&date=2025-04-01) una vez por día. Envía la fecha y el idioma. Las lecturas, el código postal y los identificadores permanecen en local. Sin la opción de consulta, el cálculo funciona con las series aportadas sin red ni llavero.

El archivo de compra aporta PCB para Península y Baleares y CYM para Ceuta y Melilla. Para Canarias aporta una serie con los desfases verificados. Con vertidos se resta el término de peajes y cargos de energía (TEUPCB o TEUCYM) al precio de compra para obtener el TCU. Se comprueba el [indicador 1739](https://www.esios.ree.es/es/analisis/1739) por instante UTC, incluidos los cambios de hora. Si falla la descarga, se conservan las demás tarifas evaluables.

- Por defecto la [consulta histórica del indicador](https://api.esios.ree.es/doc/indicator/getting_a_specific_indicator_filtering_values_by_a_date_range.html) usa la clave de entorno `ESIOS_API_KEY` solo en la cabecera de ESIOS. No incluyas esa clave en el JSON, los argumentos, el repositorio ni los registros.
- Con `--excedentes-luzfija` se elige expresamente la [copia pública del indicador nacional](https://github.com/almax-es/luzfija.es/blob/main/PVPC-SCHEMA.md) en luzfija.es. Se consulta el mes del calendario de Madrid sin enviar la clave. Se comprueban indicador, calendario, unidades y cobertura. Los precios en €/kWh se convierten a €/MWh. La fuente consta en el resultado.
- Un precio negativo por hora conserva su signo. Si el agregado mensual de venta del PVPC resulta negativo, la oferta queda pendiente. En `escenarios_hipoteticos`, `cero` anula ese saldo y `repercutir` lo incluye como cargo antes de impuestos. Ambos conservan el valor mensual original y el límite de cada mes. Si se desconoce el coste de cambio se indica expresamente. Ninguna variante participa en la clasificación.

Ejemplo de uso con histórico local sin vertidos. La [plantilla ficticia](../../tests/fixtures/pvpc.json) deja a cero la potencia en euros, los impuestos y otros importes para aislar el término de energía. Sustituye sus condiciones por las verificadas para calcular una factura.

```sh
./energia src.agent.perfil_consumo --desde 2025-04 --territorio peninsula --simular --consultar-pvpc < tests/fixtures/pvpc.json
```

## Cobertura y resultado

- `inicio` representa el comienzo del intervalo. Usa ISO 8601 con desfase o UTC. El cierre 1 de Datadis corresponde a las 00 h locales. Se conserva el orden de las dos observaciones durante el cambio de otoño y se omite la hora inexistente en primavera.
- Las unidades admitidas son €/kWh y €/MWh. La serie debe cubrir exactamente el intervalo. Una hora ausente, duplicada o ajena al periodo deja pendiente la tarifa. Si faltan lecturas del perfil común, corrige el intervalo antes de comparar.
- Cada mes informa del número de horas, coste de compra, precio medio ponderado por los kWh de red y, cuando proceda, valor vertido y límite TCU. Sin consumo de red, el precio medio queda nulo. Se redondea el importe mensual al céntimo tras sumar los productos horarios.
- Conserva las advertencias de estimaciones y el filtro `--solo-reales`. La recomendación se limita al intervalo observado. Los resultados históricos no garantizan precios futuros.

## Validación con facturas

El [validador](../../src/agent/validacion_pvpc.py) compara una tarifa fija solar con el PVPC para meses naturales completos de 2026 en Península y Baleares. Comprueba antes que el hogar puede acceder al PVPC y que se aplica compensación simplificada. La simulación excluye batería, servicios, descuentos, bono social como descuento y gastos de cambio. El lote requiere QR, seis líneas de energía y excedentes, potencia y precios de compra, alquiler y total. El llavero vincula los documentos al histórico local. El lector conserva los importes de los impuestos solo cuando la línea de liquidación es coherente.

Ejemplo con rutas ficticias. En este supuesto hay una factura de abril, se pide extrapolarla a mayo y se conoce el devengo de abril. Para mayo se usa una hipótesis de tres días después del cierre.

```sh
./energia src.agent.validacion_pvpc "$HOME/Documents/abril.pdf" \
  --desde 2026-04 --hasta 2026-05 --territorio peninsula --referencia 2026-04 \
  --devengo 2026-04 2026-05-10 --dias-hasta-devengo 3 \
  --consultar-pvpc --excedentes-luzfija
```

Para trabajar sin red sustituye las dos últimas opciones por `--serie-local` y pasa por entrada estándar el objeto `horaria` completo. Con varias facturas, enumera sus rutas y repite `--devengo` para cada fecha conocida. Cada documento prevalece sobre la referencia en su mes. Si hay un mes sin documento y se omite `--referencia`, se interrumpe el cálculo. El alquiler se prorratea por los días de la factura usada.

### Parámetros de 2026

- La fecha en que es exigible el precio determina el [devengo del IVA](https://sede.agenciatributaria.gob.es/Sede/iva/calculo-iva-repercutido-clientes/que-momento-tengo-que-repercutir-iva.html) y del [impuesto eléctrico](https://www.boe.es/buscar/act.php?id=BOE-A-1992-28741#a95). Si falta el devengo explícito se toma como estimación la fecha de cargo reconocida en la cabecera, siempre que sea del mismo año y no anterior al cierre. En su defecto se usa el plazo indicado en `--dias-hasta-devengo`. Ambas aproximaciones se marcan como estimadas. Verifica las fechas de exigibilidad si el resultado cambia cerca de un límite fiscal.
- Para este modelo doméstico hasta 10 kW, los devengos del 22 de marzo al 31 de mayo incluidos llevan [IVA del 10 %](https://sede.agenciatributaria.gob.es/Sede/ayuda/manuales-videos-folletos/manuales-practicos/manual-iva-2026/capitulo-01-novedades-destacar-2026/tipos-impositivos.html) e [IEE del 0,5 %](https://sede.agenciatributaria.gob.es/Sede/impuestos-especiales-medioambientales/impuesto-especial-sobre-electricidad/medidas-tributarias-combatir-crisis-energetica-electricidad.html). El resto del año se aplican el 21 % y el 5,11269632 %. Se comprueba el [mínimo doméstico de 1 €/MWh](https://www.boe.es/buscar/act.php?id=BOE-A-1992-28741#a99).
- Para potencia se suman los [peajes](https://www.boe.es/buscar/doc.php?id=BOE-A-2025-26348) y [cargos](https://www.boe.es/buscar/doc.php?id=BOE-A-2025-26705) anuales de cada periodo y el [coste fijo de comercialización](https://www.boe.es/eli/es/o/2016/12/22/etu1948) de 3,113 €/kW año en [punta](https://www.boe.es/buscar/act.php?id=BOE-A-2014-3376). El divisor es 365.
- La financiación del bono social se modela como repercusión diaria para ambas tarifas, de 6,979247 a 9,011295 €/año desde el 26 de junio. La [orden de actualización](https://www.boe.es/eli/es/o/2026/06/17/ted634) distingue efectos y liquidación 7. El traslado al cliente se contrasta con cada factura.

En `cotejos`, las diferencias son simulación menos documento. La compensación aparece con signo de abono. `redondeo_por_franja` multiplica la cantidad por el precio impresos de cada línea y redondea a céntimos. Comprueba también el total, los tipos impresos, los conceptos ausentes y `sin_explicar_eur`. Dos diferencias de signo opuesto pueden cancelarse. Limita la conclusión a la cobertura observada.

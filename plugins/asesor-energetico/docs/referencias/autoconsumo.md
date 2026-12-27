# Modelo de compensación y batería virtual

El [módulo de autoconsumo](../../src/tools/simulador/autoconsumo.py) trabaja sin conexión. Recibe un perfil del lector o un [escenario con periodos](../../tests/fixtures/autoconsumo.json) por la entrada estándar. Devuelve un JSON con cantidades decimales en texto. Calcula en euros con `Decimal` y redondea al céntimo más cercano, con los empates hacia arriba.

## Compensación simplificada

El [artículo 14.3 del Real Decreto 244/2019](https://www.boe.es/buscar/act.php?id=BOE-A-2019-5089#a1-6) establece un límite económico por periodo de facturación de hasta un mes. Se calculan por separado el valor de los excedentes y el de la energía consumida de la red. La compensación ordinaria es el menor de ambos. El remanente resulta de restar esa compensación al valor de los excedentes.

En un ejemplo ficticio con 600 kWh vertidos a 0,05 €/kWh hay 30 € de valor. Si la energía de red cuesta 20 €, se aplican 20 € y quedan 10 € de remanente. No se descuentan esos 10 € de potencia o impuestos por defecto.

En modo factura, se revisan las tres franjas de excedentes del detalle impreso. Se suman sus valoraciones sin redondear hasta el final. El abono de la factura se conserva por separado porque puede haber ajustes por línea. Se toma como referencia el término de energía impreso, o el del perfil si no hay tres líneas de energía. Si difieren, se pide confirmación. El importe final de la factura ya recoge sus descuentos.

## Construir un escenario

Cada elemento de `periodos` utiliza estos campos.

| Campo | Significado |
|---|---|
| `inicio`, `fin` | Fechas de lectura AAAA-MM-DD. Inicio excluido y fin incluido, como en el QR. |
| `energia_red_eur` | Valor compensable de la energía adquirida en ese periodo para esa tarifa antes de impuestos. Excluye la potencia y la compensación. |
| `excedentes_kwh` | Energía vertida, positiva o cero. |
| `precio_excedentes_eur_kwh` | Precio fijo en €/kWh, necesario si hay vertidos y no se adjunta una oferta analizada. |
| `aplicable_bateria_eur` | Máximo que el contrato permite pagar con saldo en ese periodo tras la compensación ordinaria. |
| `cuota_bateria_eur` | Cuota efectivamente devengada por el periodo. Debe estar en la misma base fiscal que el descuento comercial. |

Los dos últimos campos solo se usan con batería. Opcionalmente se puede incorporar el JSON de [análisis de oferta](../../skills/analizar-oferta/SKILL.md) como `oferta_analizada` en la raíz, tras verificar que la compensación es fija. El simulador solo toma su precio único en €/kWh. No importa cuotas, promociones o precios de consumo de forma automática. Para tarifas variables sin desglose horario no se puede sustituir el precio por una media arbitraria.

## Batería virtual

El bloque opcional `bateria` modela un contrato de un solo suministro con las siguientes reglas explícitas. Son hipótesis comerciales del escenario.

- `abono` admite `remanente_integro`. Se convierte en saldo el importe que excede el límite mensual.
- `uso` admite `mismo_periodo` o `siguiente_periodo`. El crédito nuevo solo puede aplicarse según esa regla.
- `caducidad_meses` es un entero positivo o `"sin_caducidad"`. Se cuentan meses desde el cierre, conservando el fin de mes. Cada lote se puede gastar hasta el día de su vencimiento inclusive. Se gastan antes los que vencen primero.
- `saldos_iniciales` contiene lotes con `saldo_eur` y, si caducan, `valido_hasta`. Una lista vacía confirma saldo inicial cero. Los periodos deben ser consecutivos para evitar omitir cuotas y movimientos.

El efecto realizado es el saldo aplicado menos las cuotas. Puede ser negativo. El saldo pendiente y el caducado nunca se contabilizan como ahorro realizado. Si faltan condiciones, se informa del motivo y se conserva la simulación ordinaria. Quedan fuera el reparto entre contratos, liquidaciones por baja, otras reglas de conversión y la reconstrucción fiscal de la factura completa.

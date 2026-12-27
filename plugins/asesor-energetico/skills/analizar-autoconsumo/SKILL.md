---
name: analizar-autoconsumo
description: Revisa la compensación de excedentes solares de una factura española o simula por periodos el descuento y los saldos de una batería virtual. Úsala cuando se pregunte por el abono solar, el límite de compensación, la caducidad o el efecto de las cuotas.
---

# Analizar autoconsumo

Ejecuta los ejemplos desde la carpeta que contiene [plugin.json](../../plugin.json), dos niveles por encima de este archivo. Resuelve antes las rutas de usuario a rutas absolutas. Para la instalación y las limitaciones de esta beta consulta la [guía local](../../README.md).

Aplica las [instrucciones del asesor](../../src/prompts/asesor-energetico.md). El cálculo es local. Distingue la revisión de una factura de la simulación de otro contrato.

## Revisar una factura

Desde la raíz, pasa el perfil de [analizar-factura](../analizar-factura/SKILL.md) al simulador. Sustituye la ruta por la del documento aportado.

```sh
./energia src.tools.facturas "$HOME/Documents/factura.pdf" |
  ./energia src.tools.simulador.autoconsumo
```

Para explicar lo cobrado, usa el abono impreso y conserva el cálculo estimado como contraste. Señala diferencias y evita descontar de nuevo el abono. Si el desglose está incompleto, revisa el documento y pide solo lo que falte. El QR puede omitir la compensación. Distingue kWh de red, vertidos y generación. Sin datos de generación no se puede deducir el porcentaje de autoconsumo directo.

## Simular una tarifa o batería

Lee el [modelo y los campos](../../docs/referencias/autoconsumo.md). Usa el escenario ficticio solo para demostraciones. Para simulaciones del usuario, pasa únicamente las mediciones y condiciones necesarias por entrada estándar.

```sh
./energia src.tools.simulador.autoconsumo < tests/fixtures/autoconsumo.json
```

- Comprueba que se aplica compensación simplificada. Usa el valor de energía compensable de cada tarifa y periodo. No uses el importe total de la CNMC ni el término de energía del contrato anterior para valorar una oferta distinta.
- Revisa la [oferta](../analizar-oferta/SKILL.md) antes de usar su precio. Si es indexado, promocional, ambiguo o requiere datos horarios que faltan, explica la limitación. No apliques el tope a un año agregado.
- Con PVPC y vertidos usa la [comparación horaria](../../docs/referencias/tarifas-horarias.md#pvpc). Distingue la compra a FEU del límite mensual calculado con el TCU. Comprueba la remuneración de excedentes por separado.
- Solo simula batería cuando conozcas la regla de abono, cuota, uso, saldo inicial, gasto admisible y vencimientos. Si faltan condiciones, conserva el análisis ordinario. Etiqueta los escenarios hipotéticos y separa los supuestos de los hechos.
- Explica por periodo el valor vertido, el descuento ordinario y el remanente. Para batería muestra crédito generado, utilizado, caducado, pendiente y cuotas. El efecto realizado descuenta las cuotas del saldo utilizado. No trates el saldo disponible como dinero cobrado ni prometas ahorro anual.
- Si no quedó remanente, explica que una batería basada en ese remanente no habría generado crédito nuevo en ese intervalo. Evita generalizar a otros meses o descartar beneficios de saldo anterior.

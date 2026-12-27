# Periodos de energía 2.0TD

El [clasificador](../../src/tools/simulador/periodos_2_0td.py) aplica el [artículo 7.3 de la Circular 3/2020 de la CNMC](https://www.boe.es/buscar/act.php?id=BOE-A-2020-1066#a7) a cada intervalo de energía. El precio que cobra una oferta puede seguir otro horario. Para potencia se aplican dos periodos distintos, según el apartado 4.

| Hora civil del suministro de lunes a viernes ordinarios | P1 · Punta | P2 · Llano | P3 · Valle |
|---|---|---|---|
| Península, Baleares y Canarias | 10–14 y 18–22 | 08–10, 14–18 y 22–24 | 00–08 |
| Ceuta y Melilla | 11–15 y 19–23 | 08–11, 15–19 y 23–24 | 00–08 |

El inicio de cada tramo está incluido. Datadis indica la hora de cierre. Por ejemplo, la lectura 10 cubre de 09:00 a 10:00 y la 24 pertenece al día indicado. En primavera se cuentan 23 horas y en otoño 25, con ambas lecturas de la hora repetida.

Los sábados, domingos y el 6 de enero son valle todo el día. También se incluyen los festivos nacionales de fecha fija no sustituibles. En los calendarios revisados corresponden al 1 de enero, 1 de mayo, 15 de agosto, 12 de octubre, 1 de noviembre y 6, 8 y 25 de diciembre. Los festivos móviles, traslados, días autonómicos y locales no añaden días valle por sí mismos.

## Uso local

```sh
./energia src.agent.perfil_consumo --desde 2025-01 --hasta 2025-02 --territorio peninsula
```

- El histórico usa hora local. Para `Atlantic/Canary` se selecciona `canarias`. Con `Europe/Madrid` se supone `peninsula` y se marca `territorio_supuesto`. La opción `--territorio` admite también `baleares`, `ceuta` y `melilla`. Si la zona es incompatible se detiene el cálculo.
- El acumulado figura en `consumo_red.periodos_2_0td` y `vertidos.periodos_2_0td`. El detalle mensual figura en `meses[].periodos_2_0td` por magnitud. Cada desglose contiene `horas`, `kwh` y `porcentaje_kwh` para P1, P2 y P3. El denominador son los kWh de la misma magnitud y selección de meses. Con total cero, el porcentaje es nulo.
- Solo entran meses completos por cada magnitud. Los meses parciales conservan sus subtotales sin reparto. `--solo-reales` excluye meses con estimaciones o método desconocido. Comprueba los meses incluidos antes de cotejar dos series. Los vertidos se agrupan como información horaria sin presuponer compensación.
- Si un mes completo cae fuera del calendario validado, se omite el acumulado por periodos de esa magnitud. Se conservan el perfil por horas, los desgloses mensuales disponibles y la lista `calendario_2_0td.meses_sin_calendario`.

## Vigencia

Desde el [1 de junio de 2021](https://www.boe.es/buscar/doc.php?id=BOE-A-2021-4518) hasta diciembre de 2027. Calendarios laborales publicados en el BOE para [2021](https://www.boe.es/buscar/doc.php?id=BOE-A-2020-13343), [2022](https://www.boe.es/buscar/doc.php?id=BOE-A-2021-17113), [2023](https://www.boe.es/buscar/doc.php?id=BOE-A-2022-16755), [2024](https://www.boe.es/buscar/doc.php?id=BOE-A-2023-22014), [2025](https://www.boe.es/buscar/doc.php?id=BOE-A-2024-21316), [2026](https://www.boe.es/buscar/doc.php?id=BOE-A-2025-21667) y [2027](https://www.boe.es/buscar/doc.php?id=BOE-A-2026-21254). Para ampliar la cobertura, revisa el artículo 7 y el calendario del año nuevo antes de actualizar la vigencia y las pruebas.

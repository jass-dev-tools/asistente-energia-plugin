# Conocer mis hábitos de consumo

## Consulta y objetivo

> ¿A qué horas uso más energía de la red? ¿Cuándo podría aprovechar mejor los excedentes?

> ¿En qué estación consumí más al día? ¿Cuánto compré y vertí en 2024? ¿Qué cambia si retiro las estimaciones?

Analizar un suministro del histórico local sin abrir el llavero ni consultar servicios externos. La [herramienta](../../src/agent/perfil_consumo.py) resume cada mes y compara las horas de lunes a viernes con sábado y domingo, sin reclasificar festivos en esa comparación de hábitos. Para el reparto en punta, llano y valle usa por separado el [calendario de energía 2.0TD](../referencias/periodos-2-0td.md).

## Datos necesarios

| Dato | Fuente | Unidad o periodo | Qué hacer si falta |
| --- | --- | --- | --- |
| Suministro | Histórico local de Datadis | Una referencia local | Pedir selección si hay varias. |
| Consumo y vertidos | Medidas horarias independientes | kWh por intervalo de cierre 1 a 24 | Separar los meses completos por magnitud. Mantener el subtotal de meses parciales fuera de las medias. |
| Territorio | Zona del histórico o territorio indicado por la persona | Hora civil | Explicitar si se supone horario peninsular. Para Ceuta y Melilla seleccionar su calendario. |
| Calendario y método | Zona y lecturas guardadas | Hora local y días naturales | Contar las dos observaciones de la hora repetida. Marcar estimaciones y método desconocido. |

La media diaria divide la energía por los días de cada grupo. La media horaria divide por las observaciones disponibles de esa hora del reloj, incluidas las estimaciones admitidas. El porcentaje utiliza los kWh de la misma magnitud y grupo. Si la suma es cero, el porcentaje queda sin definir. El filtro `--solo-reales` excluye de las medias todos los meses con alguna estimación o método desconocido y conserva los resúmenes para revisar cobertura.

Como indicio de flexibilidad, cuenta una vez cada fecha con al menos una hora de vertido de 1 kWh o más entre 12:00 y 16:00 y otra de consumo de red de 1 kWh o más entre 20:00 y 24:00. Los extremos finales se excluyen. La base incluye solo meses completos en ambas magnitudes. Estas ventanas son una hipótesis de uso doméstico. La comprobación no demuestra que esa energía se pueda desplazar.

## Estaciones y años

El [resumen estacional](../../src/agent/estacionalidad.py) agrupa meses consecutivos. El invierno abarca diciembre, enero y febrero. La primavera va de marzo a mayo, el verano de junio a agosto y el otoño de septiembre a noviembre. Una consulta de enero a diciembre incluye dos inviernos parciales. Para comparar cuatro estaciones completas, selecciona de diciembre a noviembre.

- `anios_naturales` separa los años de enero a diciembre. `ultimos_doce_meses` termina en el último mes del intervalo consultado, incluso si hay huecos. Si la consulta cubre menos de doce meses, queda nulo. Ambos resúmenes pueden solaparse y se interpretan por separado.
- Cada periodo indica los meses fuera del intervalo, los ausentes y los excluidos por calidad. Para cada magnitud distingue los meses incluidos de los incompletos. Compara los días incluidos con los naturales esperados. Una hora estimada o de método desconocido excluye el mes entero al repetir con `--solo-reales`.
- `kwh` exige el periodo completo. Si falta algún mes, `subtotal_kwh` recoge solo los meses completos admitidos. La media diaria divide su energía por sus días naturales, incluso en años bisiestos o con cambios de hora. Sin meses válidos, subtotal y media quedan nulos. Los kWh de meses incompletos se consultan aparte en el detalle mensual.
- `comparacion_estacional` compara las medias diarias de al menos dos estaciones completas por magnitud. Identifica cada estación por su mes de inicio. Para cada año completo, `comparacion_mensual` identifica los meses de mayor y menor media diaria. Ambas conservan los empates y calculan la diferencia en kWh/día antes de redondear. Un solo ciclo permite describir lo observado sin atribuir causas ni afirmar que se repetirá.

## Criterios de aceptación

| Escenario | Entrada ficticia | Resultado comprobable |
| --- | --- | --- |
| Completo | Enero de 2025, 1 kWh de red de 20 a 21 h y 2 kWh vertidos de 12 a 13 h a diario, resto cero | 31 kWh de red, 62 kWh de vertidos y 31 coincidencias. |
| Reparto 2.0TD | Misma curva ficticia de enero, Península | 21 kWh de red en P1, 0 en P2 y 10 en P3. Vertidos de 42, 0 y 20 kWh respectivamente. Los porcentajes se calculan sobre 31 y 62 kWh por separado. |
| Cobertura parcial | Se pierde una medida de consumo | El desglose de red del mes queda pendiente. Si los vertidos están completos se mantiene su distribución. |
| Incompleto | Falta una medida de vertido | Mantener el perfil de red. Excluir el mes de vertidos y coincidencias. |
| Sin datos | Mes ausente entre dos meses guardados | Mostrar el hueco y evitar extrapolaciones anuales. |
| Hora repetida | Octubre de 2025 en la Península | 32 observaciones entre las 02:00 y las 03:00. |
| Meses desiguales | 31 kWh en enero y 29 kWh en febrero de 2025 | La media sube de 1 a 1,0357 kWh/día aunque el total disminuya. |
| Estaciones completas | De diciembre de 2023 a noviembre de 2024, con 3, 2, 1 y 2 kWh/día por estación | El invierno suma 273 kWh en 91 días. Supera al verano en 2 kWh/día. Los doce meses suman 731 kWh en 366 días. |
| Año natural | Misma curva y 6 kWh/día en diciembre de 2024. Vertidos de 2 kWh/día con una medida ausente en abril | En 2024, 824 kWh de red y 2,2514 kWh/día. Vertidos parciales de 672 kWh en 336 días. |
| Calidad | En 2024, una hora de método desconocido en febrero y otra estimada en julio | Con `--solo-reales` quedan 706 kWh de red en 306 días. El total anual y la comparación entre invierno y verano quedan pendientes. |
| Recuento adicional | Se pregunta por vertido un día y consumo al siguiente | Exigir lecturas de pares de fechas consecutivas y criterios explícitos. Las coincidencias del mismo día no sirven para calcularlo. |
| Equipo confirmado | Un equipo debe estar listo por la mañana y no consta su disponibilidad al mediodía | Conservar el requisito, explicar qué falta y evitar asignarle el consumo del hogar. |

## Decisiones pendientes

Para verificar ahorros hacen falta cargas desplazables, precios de compra y condiciones de compensación. Para comparar contratos con este reparto y precios verificados usa la [simulación con Datadis](../referencias/comparar-tarifas.md#simular-con-datadis).

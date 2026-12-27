"""Comparación de estaciones y años a partir de meses validados de Datadis."""

from calendar import monthrange
from decimal import Decimal

from src.tools.datadis import curva

_ESTACIONES = {12: "invierno", 3: "primavera", 6: "verano", 9: "otoño"}


def _estacion(mes):
    # Enero y febrero cierran el invierno iniciado en diciembre del año anterior.
    inicio = mes.month - mes.month % 3
    return (mes.year, inicio) if inicio else (mes.year - 1, 12)


def _meses(anio, inicio, cantidad):
    for indice in range(inicio - 1, inicio - 1 + cantidad):
        salto, mes = divmod(indice, 12)
        yield f"{anio + salto:04d}-{mes + 1:02d}"


def _dias(mes):
    anio, numero = map(int, mes.split("-"))
    return monthrange(anio, numero)[1]


def _extremos(medias):
    """Usar las medias sin redondear y conservar los empates."""
    if len(medias) < 2:
        return None
    mayor, menor = max(medias.values()), min(medias.values())
    return {
        "mayor_media": [m for m, v in medias.items() if v == mayor],
        "menor_media": [m for m, v in medias.items() if v == menor],
        "diferencia_kwh_dia": (mayor - menor).quantize(Decimal("0.0001")),
    }


def _energia(meses, campo, esperados):
    incluidos = [m for m in meses if m[campo] is not None]
    dias = sum(_dias(m["mes"]) for m in incluidos)
    total = sum(m[campo] for m in incluidos) if incluidos else None
    completo = len(incluidos) == esperados
    resultado = {
        "completo": completo,
        "meses": [m["mes"] for m in incluidos],
        "meses_incompletos": [m["mes"] for m in meses if m[campo] is None],
        "dias": dias,
        "kwh": total if completo else None,
        "subtotal_kwh": None if completo else total,
        "media_diaria_kwh": (total / dias).quantize(Decimal("0.0001")) if dias else None,
        "horas_estimadas": sum(m["horas_estimadas"] for m in incluidos),
        "horas_metodo_desconocido": sum(m["horas_metodo_desconocido"] for m in incluidos),
    }
    if completo and esperados == 12:
        resultado["comparacion_mensual"] = _extremos(
            {m["mes"]: m[campo] / _dias(m["mes"]) for m in incluidos}
        )
    return resultado


def _periodo(esperados, historial):
    guardados = [historial[m] for m in esperados if historial.get(m) is not None]
    admitidos = [m for m in guardados if not m["excluido_por_calidad"]]
    return {
        "desde": esperados[0],
        "hasta": esperados[-1],
        "dias_esperados": sum(map(_dias, esperados)),
        "meses_fuera_del_intervalo": [m for m in esperados if m not in historial],
        "meses_sin_datos": [m for m in esperados if m in historial and historial[m] is None],
        "meses_excluidos_por_calidad": [m["mes"] for m in guardados if m["excluido_por_calidad"]],
        "consumo_red": _energia(admitidos, "consumo_kwh", len(esperados)),
        "vertidos": _energia(admitidos, "excedentes_kwh", len(esperados)),
    }


def resumir(meses, ausentes):
    """Conservar el intervalo solicitado, incluidos los huecos y los meses filtrados."""
    historial = dict.fromkeys(ausentes)
    historial.update({m["mes"]: m for m in meses})
    intervalo = sorted(historial)
    fechas = [curva.primer_dia(m) for m in intervalo]
    estaciones = [
        {"estacion": _ESTACIONES[inicio], **_periodo(list(_meses(anio, inicio, 3)), historial)}
        for anio, inicio in sorted({_estacion(fecha) for fecha in fechas})
    ]
    anios = sorted({fecha.year for fecha in fechas})
    return {
        "estaciones": estaciones,
        "comparacion_estacional": {
            serie: _extremos(
                {
                    e["desde"]: e[serie]["kwh"] / e[serie]["dias"]
                    for e in estaciones
                    if e[serie]["completo"]
                }
            )
            for serie in ("consumo_red", "vertidos")
        },
        "anios_naturales": [_periodo(list(_meses(anio, 1, 12)), historial) for anio in anios],
        "ultimos_doce_meses": _periodo(intervalo[-12:], historial)
        if len(intervalo) >= 12
        else None,
    }

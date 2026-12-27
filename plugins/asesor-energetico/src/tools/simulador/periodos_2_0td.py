"""Calendario local del término de energía 2.0TD. Circular 3/2020, art. 7.3."""

from datetime import date
from decimal import Decimal

TERRITORIOS = ("peninsula", "baleares", "canarias", "ceuta", "melilla")
PERIODOS = ("P1", "P2", "P3")
DESDE = date(2021, 6, 1)
HASTA = date(2027, 12, 31)

# Festivos nacionales fijos no sustituibles de los calendarios revisados.
# El 6 de enero se incluye expresamente. Los traslados no se heredan.
_FESTIVOS = {
    (1, 1),
    (1, 6),
    (5, 1),
    (8, 15),
    (10, 12),
    (11, 1),
    (12, 6),
    (12, 8),
    (12, 25),
}


def periodo(dia, hora_inicio, territorio):
    """Hora civil de inicio (0 a 23) en el territorio del suministro."""
    if not DESDE <= dia <= HASTA:
        raise ValueError("Fecha fuera del calendario 2.0TD verificado.")
    if territorio not in TERRITORIOS or not 0 <= hora_inicio < 24:
        raise ValueError("Revisa el territorio y la hora local de inicio.")
    if dia.weekday() >= 5 or (dia.month, dia.day) in _FESTIVOS or hora_inicio < 8:
        return "P3"
    desfase = 1 if territorio in ("ceuta", "melilla") else 0
    hora = hora_inicio - desfase
    if 10 <= hora < 14 or 18 <= hora < 22:
        return "P1"
    return "P2"


def distribuir(lecturas, campo, territorio):
    """Agrupar una serie completa de Datadis sin redondear la energía."""
    energia = dict.fromkeys(PERIODOS, Decimal(0))
    horas = dict.fromkeys(PERIODOS, 0)
    for fila in lecturas:
        # El cierre 24 identifica 23:00–24:00 del mismo día, incluso en viernes.
        p = periodo(date.fromisoformat(fila["date"]), fila["time"] - 1, territorio)
        energia[p] += fila[campo]
        horas[p] += 1
    total = sum(energia.values())
    porcentajes = {
        p: (kwh * 100 / total).quantize(Decimal("0.0001")) if total else None
        for p, kwh in energia.items()
    }
    return {"kwh": energia, "horas": horas, "porcentaje_kwh": porcentajes}

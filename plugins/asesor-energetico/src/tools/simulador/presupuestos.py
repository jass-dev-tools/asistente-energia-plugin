"""Costes finales del mismo horizonte y diferencias sobre el contrato de referencia."""

from .autoconsumo import CERO, ErrorSolar, euros, numero


def diferencia(base, coste):
    ahorro = base - coste
    return {
        "ahorro_eur": ahorro,
        "ahorro_pct": euros(100 * ahorro / base) if base else None,
    }


def presupuesto(opcion, actual=False):
    """Los servicios son del periodo completo y se añaden solo si se facturan aparte."""
    recurrente = euros(numero(opcion, "coste_eur"))
    if "servicios_eur" in opcion:
        recurrente += euros(numero(opcion, "servicios_eur"))
    promocion = euros(numero(opcion, "promocion_eur")) if "promocion_eur" in opcion else CERO
    if promocion > recurrente:
        raise ErrorSolar("Confirma el descuento que excede el coste del periodo.")
    if actual and "cambio_eur" in opcion and numero(opcion, "cambio_eur"):
        raise ErrorSolar("Comprueba los gastos de cambio en el contrato actual.")
    cambio = CERO if actual else None
    if not actual and opcion.get("cambio_eur") is not None:
        cambio = euros(numero(opcion, "cambio_eur"))
    return {
        "recurrente_eur": recurrente,
        "promocion_eur": promocion,
        "cambio_eur": cambio,
        "total_eur": recurrente - promocion + cambio if cambio is not None else None,
    }


def umbral_cambio(base, coste, promocion=CERO):
    """Gasto único con el que ambas opciones empatan, si existe."""
    margen = base - (coste - promocion)
    return margen if margen >= 0 else None

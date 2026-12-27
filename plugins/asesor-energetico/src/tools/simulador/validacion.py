"""Contraste mensual del suministro doméstico 2.0TD sin descuentos ni batería."""

from calendar import monthrange
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from .autoconsumo import FRANJAS, euros, intervalo, numero
from .comparar_tarifas import ErrorComparacion, preparar_perfil, serie


def impuestos_2026(devengo, potencia, territorio):
    """IVA e IEE domésticos sin bonificaciones. Fechas y fuentes en la guía horaria."""
    if devengo.year != 2026 or territorio not in ("peninsula", "baleares"):
        raise ErrorComparacion("Fiscalidad automática solo para Península y Baleares en 2026.")
    if not all(0 < numero(potencia, p) <= 10 for p in ("P1", "P2")):
        raise ErrorComparacion("Verifica el límite de potencia del PVPC en P1 y P2.")
    reducido = date(2026, 3, 22) <= devengo <= date(2026, 5, 31)
    return {
        "iee_pct": Decimal("0.5" if reducido else "5.11269632"),
        "minimo_iee_eur_mwh": 1,
        "iva_pct": 10 if reducido else 21,
    }


def _potencia(precios):
    return {p: {"eur_kw_anio": precio, "dias_anio": 365} for p, precio in precios.items()}


def comprobar_anulacion(original, abono, nueva):
    if (
        original["tipo"] != "N"
        or abono["tipo"] not in ("N", "A")
        or nueva["tipo"] != "R"
        or not all(
            f.get("emision") and f.get("importe_eur") is not None for f in (original, abono, nueva)
        )
        or min(abono["emision"], nueva["emision"]) < original["emision"]
        or original["importe_eur"] <= 0
        or nueva["importe_eur"] < 0
        or original["importe_eur"] + abono["importe_eur"] != 0
    ):
        raise ErrorComparacion("La factura original no queda anulada íntegramente.")


def condiciones_fijas(perfil):
    f, contrato = perfil["factura"], perfil["contrato"]
    control = perfil
    if "diferencia_franjas_kwh" in f:
        # El total ya se ha cotejado con Datadis en el lote. Aquí se validan los precios.
        control = {**perfil, "factura": {**f, "total_declarado_kwh": None}}
    preparar_perfil(control, "impreso")
    if (
        contrato.get("tc") not in ("E0", "F0", "0")
        or f.get("descuento_bono_social_eur")
        or numero(f, "servicios_eur")
        or f.get("importe_eur") is None
    ):
        raise ErrorComparacion(
            "Revisa la modalidad fija, los servicios, descuentos y total de la factura."
        )
    energia = serie(contrato, "precio_energia_eur_kwh")
    potencia = serie(contrato, "precio_potencia_eur_kw_anio", FRANJAS[:2])
    detalle = f.get("detalle_impreso", {})
    if any(set(detalle.get(k, {})) != set(FRANJAS) for k in ("energia", "excedentes")):
        raise ErrorComparacion("Se necesitan las seis líneas impresas de energía y excedentes.")
    if any(energia[p] != detalle["energia"][p]["precio_eur_kwh"] for p in FRANJAS):
        raise ErrorComparacion("Los precios de energía del QR y el desglose discrepan.")
    precios = {numero(v, "precio_eur_kwh") for v in detalle["excedentes"].values()}
    if any(v["importe_eur"] > 0 for v in detalle["excedentes"].values()):
        raise ErrorComparacion("Revisa el signo del abono de excedentes.")
    if len(precios) != 1:
        raise ErrorComparacion("Confirma el precio fijo de excedentes.")
    return {
        "potencia": _potencia(potencia),
        "energia_eur_kwh": energia,
        "precio_excedentes_eur_kwh": precios.pop(),
    }


def condiciones_mes(mes, perfil, devengo, territorio, *, parcial=False):
    f = perfil["factura"]
    primero = date.fromisoformat(mes + "-01")
    inicio = primero - timedelta(days=1)
    fin = primero.replace(day=monthrange(primero.year, primero.month)[1])
    if parcial:
        inicio, fin = intervalo(f)
        primero = inicio + timedelta(days=1)
    if primero.year != 2026 or devengo < fin:
        raise ErrorComparacion("Revisa el mes de consumo de 2026 y su fecha de devengo.")
    dias = (fin - inicio).days
    kw = serie(perfil["contrato"], "potencia_kw", FRANJAS[:2])
    gastos = f.get("gastos_impresos", {})
    base, cierre = intervalo(f)
    parametros = {
        "potencia_kw": kw,
        "alquiler_eur": euros(numero(gastos, "alquiler_eur") * dias / (cierre - base).days),
        **impuestos_2026(devengo, kw, territorio),
    }
    # Hipótesis de repercusión diaria desde la fecha de efectos de la Orden TED/634.
    anteriores = min(dias, max(0, (date(2026, 6, 26) - primero).days))
    bono = euros(
        (Decimal("6.979247") * anteriores + Decimal("9.011295") * (dias - anteriores)) / 365
    )
    comun = {
        "inicio": inicio.isoformat(),
        "fin": fin.isoformat(),
        "cargos_suministro_eur": bono,
        "servicios_eur": 0,
        "descuento_energia_pct": 0,
    }
    fija = {**comun, **condiciones_fijas(perfil)}
    regulada = {
        **comun,
        "potencia": _potencia(
            {
                "P1": Decimal("23.324952") + Decimal("4.379461") + Decimal("3.113"),
                "P2": Decimal("0.443770") + Decimal("0.281653"),
            }
        ),
    }
    return parametros, fija, regulada


def cotejar_importes(factura, periodo, parametros):
    if intervalo(factura) != intervalo(periodo):
        raise ErrorComparacion("Las fechas de la factura y la simulación deben coincidir.")
    gastos = factura.get("gastos_impresos", {})
    detalle = factura["detalle_impreso"]
    impreso = {
        "energia_bruta_eur": sum(v["importe_eur"] for v in detalle["energia"].values()),
        "compensacion_eur": sum(v["importe_eur"] for v in detalle["excedentes"].values()),
        "potencia_eur": factura.get("potencia_eur"),
        **{
            k: gastos.get(k)
            for k in ("cargos_suministro_eur", "alquiler_eur", "iee_eur", "iva_eur")
        },
    }
    lineas = {}
    for campo, importe in impreso.items():
        coste = -periodo[campo] if campo == "compensacion_eur" else periodo[campo]
        lineas[campo] = {
            "documento": importe,
            "simulado": coste,
            "diferencia": coste - importe if importe is not None else None,
        }
    diferencia = periodo["total_eur"] - factura["importe_eur"]
    por_franja = {}
    for concepto, signo in (("energia", 1), ("excedentes", -1)):
        lineas_impresas = detalle[concepto]
        importes = {
            k: signo * euros(v["kwh"] * v["precio_eur_kwh"]) for k, v in lineas_impresas.items()
        }
        por_franja[concepto] = {
            "suma_redondeada_eur": sum(importes.values()),
            "diferencia_con_impreso_eur": {
                k: importe - lineas_impresas[k]["importe_eur"] for k, importe in importes.items()
            },
        }
    tipos = {}
    for clave in ("iee_pct", "iva_pct"):
        valor = gastos.get(clave)
        aplicado = Decimal(parametros[clave])
        tipos[clave] = {
            "documento": valor,
            "simulado": aplicado,
            "coincide": None if valor is None else aplicado.quantize(valor) == valor,
        }
    return {
        "discrepancias_qr": [
            concepto
            for concepto, clave in (
                ("energia", "energia_bruta_eur"),
                ("excedentes", "compensacion_eur"),
            )
            if factura.get(concepto + "_eur") not in (None, abs(impreso[clave]))
        ],
        "tipos": tipos,
        "redondeo_por_franja": por_franja,
        "facturado_eur": factura["importe_eur"],
        "simulado_eur": periodo["total_eur"],
        "diferencia_eur": diferencia,
        "conceptos_eur": lineas,
        "faltan": [k for k, v in impreso.items() if v is None],
        "sin_explicar_eur": diferencia
        - sum(v["diferencia"] for v in lineas.values() if v["diferencia"] is not None),
    }


def contrastar_kwh(facturado, medido, subtotal, motivo=None):
    resultado = {
        "factura_kwh": facturado,
        "datadis_kwh": medido,
        "subtotal_datadis_kwh": subtotal,
        "diferencia_kwh": None,
    }
    if facturado is None or medido is None:
        return {
            **resultado,
            "estado": "pendiente",
            "motivo": motivo or "Faltan medidas de Datadis para completar el periodo.",
        }
    diferencia = facturado - medido
    # Nunca tolerar desviaciones de kWh enteros por la baja precisión de un QR.
    precision = Decimal(1).scaleb(min(-2, facturado.as_tuple().exponent))
    if diferencia == 0:
        estado = "coincide"
    elif medido.quantize(precision, rounding=ROUND_HALF_UP) == facturado:
        estado = "compatible_con_redondeo"
    else:
        estado = "diferencia"
    return {**resultado, "estado": estado, "diferencia_kwh": diferencia}


def cotejar_periodo(factura, periodo, franjas, parametros):
    resultado = cotejar_importes(factura, periodo, parametros)
    resultado["rectificada"] = factura.get("rectificada", False)
    resultado["diferencia_franjas_kwh"] = factura.get("diferencia_franjas_kwh")
    resultado["franjas"] = {}
    for concepto, flujo in (("energia", "consumo_red"), ("excedentes", "vertidos")):
        impreso = factura["detalle_impreso"][concepto]
        kwh = franjas[flujo]["kwh"]
        resultado["franjas"][concepto] = {
            p: contrastar_kwh(impreso[p]["kwh"], kwh[p], kwh[p]) for p in FRANJAS
        }
    resultado["requiere_revision"] = bool(
        resultado["discrepancias_qr"]
        or resultado["faltan"]
        or resultado["diferencia_eur"]
        or any(tipo["coincide"] is not True for tipo in resultado["tipos"].values())
        or any(
            f["estado"] not in ("coincide", "compatible_con_redondeo")
            for grupo in resultado["franjas"].values()
            for f in grupo.values()
        )
    )
    return resultado

"""Preparar una consulta 2.0TD sin transmitir el documento ni identificadores."""

import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from zoneinfo import ZoneInfo

FRANJAS = ("Primera", "Segunda", "Tercera", "Cuarta", "Quinta", "Sexta")
PERIODOS = ("P1", "P2", "P3")


class ErrorConsulta(ValueError):
    """Diagnóstico sin datos personales ni URL de consulta."""


def cantidad(valor, campo, minimo=0, maximo=999999):
    try:
        n = Decimal(str(valor))
        if n.is_finite() and minimo <= n <= maximo:
            return n
    except InvalidOperation:
        pass
    raise ErrorConsulta(f"Falta o no es válido el dato de {campo}.")


def fecha(valor, campo):
    try:
        return date.fromisoformat(str(valor))
    except ValueError:
        raise ErrorConsulta(f"Falta o no es válida la fecha de {campo}.") from None


def milisegundos(dia, cp):
    zona = ZoneInfo("Atlantic/Canary" if cp[:2] in ("35", "38") else "Europe/Madrid")
    return int(datetime.combine(dia, datetime.min.time(), zona).timestamp() * 1000)


def enteros(kwh):
    """Repartir los kWh enteros restantes sin alterar la suma redondeada."""
    base = [int(x) for x in kwh]
    resto = int(sum(kwh).to_integral_value(rounding=ROUND_HALF_UP)) - sum(base)
    orden = sorted(range(3), key=lambda i: kwh[i] - base[i], reverse=True)
    for i in orden[:resto]:
        base[i] += 1
    return base


def preparar(perfil, periodo="factura", autoconsumo=None, fuente=None):
    if periodo not in ("factura", "anual"):
        raise ErrorConsulta("Elige factura o anual.")
    contrato = perfil["contrato"]
    factura = perfil["factura"]
    cp = contrato.get("codigo_postal")
    if not isinstance(cp, str) or not re.fullmatch(r"[0-9]{5}", cp) or not 1 <= int(cp[:2]) <= 52:
        raise ErrorConsulta("Falta un código postal español válido.")
    if contrato.get("peaje") != "2.0TD":
        raise ErrorConsulta("Confirma el peaje doméstico 2.0TD.")
    potencias = [
        cantidad(contrato["potencia_kw"].get(p), f"potencia {p} en kW", Decimal("0.001"), 15)
        for p in PERIODOS[:2]
    ]
    anual = periodo == "anual"
    bloque = perfil["historico"] if anual else factura
    inicio = fecha(bloque.get("inicio"), f"inicio del periodo {periodo}")
    fin = fecha(bloque.get("fin"), f"fin del periodo {periodo}")
    dias = (fin - inicio).days
    if dias <= 0 or dias > 366 or (anual and dias not in (365, 366)):
        raise ErrorConsulta(
            "Comprueba las fechas. El modo anual requiere un histórico de 365 o 366 días."
        )
    avisos = perfil.get("avisos", [])
    if not anual and (
        factura.get("tipo") not in ("N", None) or any("Factura especial" in a for a in avisos)
    ):
        raise ErrorConsulta("Confirma el consumo con una factura ordinaria antes de consultar.")
    if any(
        a.startswith(("Discrepancia en pp", "Discrepancia en inif", "Discrepancia en finf"))
        for a in avisos
    ):
        raise ErrorConsulta("Confirma las potencias y las fechas del perfil antes de consultar.")

    detalle = factura.get("detalle_impreso", {})
    solar = bool(detalle.get("excedentes")) or bool(factura.get("excedentes_eur"))
    if autoconsumo is None and solar:
        autoconsumo = True

    if fuente == "impreso":
        if anual:
            raise ErrorConsulta("El desglose impreso de una factura no es un histórico anual.")
        franjas = {p: v["kwh"] for p, v in detalle.get("energia", {}).items()}
    else:
        franjas = bloque["kwh"]
    kwh = [cantidad(franjas.get(p), f"consumo {p} en kWh del periodo {periodo}") for p in PERIODOS]
    if not anual:
        declarado = factura.get("total_declarado_kwh")
        if (
            declarado is not None
            and sum(kwh) != cantidad(declarado, "total impreso")
            and fuente != "perfil"
        ):
            raise ErrorConsulta(
                "El total impreso no coincide. Revisa las franjas y confirma la fuente."
            )
        if not fuente and any(
            a.startswith(("Discrepancia en cfp", "El detalle de energía", "El desglose de energía"))
            for a in avisos
        ):
            raise ErrorConsulta("Revisa las discrepancias y selecciona la fuente de consumo.")
    consulta = enteros(kwh)
    if not 0 < sum(consulta) <= 999999:
        raise ErrorConsulta("Se requiere un consumo total entre 1 y 999999 kWh.")

    # La interfaz del comparador usa el mismo formulario para facturas y años.
    # No se envían CUPS, precios privados, importes ni otros datos del contrato.
    params = {
        "tipoSuministro": "E",
        "codigoPostal": cp,
        "tarifa": 4,
        "vivienda": "true",
        "perfilConsumo": 13,
        "potencia": str(potencias[0]),
        "factura": "false" if anual else "true",
        "consumoAnualE": sum(consulta),
        "consumoAnualEOrig": sum(consulta) if anual else 0,
        "consumoAnualG": 0,
        "consumoAnualGOrig": 0,
        "idAuditoriaQR": 0,
        "permanencia": 2,
        "serviciosAdicionales": 2,
        "revisionPrecios": 2,
        "rev": 9,
        "autoconsumo": "true" if autoconsumo else "false",
        "potenciaAutoconsumo": 0,
        "energiaAutoconsumo": 0,
    }
    for i, nombre in enumerate(FRANJAS):
        params[f"potencia{nombre}Franja"] = str(potencias[i]) if i < 2 else 0
        params[f"consumo{nombre}Franja"] = consulta[i] if i < 3 else 0
    for sufijo in ("Qr", "PQr"):
        params["consumoAnualE" + sufijo] = 0
        for nombre in FRANJAS:
            params[f"consumo{nombre}Franja{sufijo}"] = 0
    if not anual:
        emision = fecha(factura.get("emision"), "emisión de la factura")
        if emision < fin:
            raise ErrorConsulta("La emisión de la factura es anterior al fin del periodo.")
        params.update(
            dateInicio=milisegundos(inicio, cp),
            dateFin=milisegundos(fin, cp),
            fFact=milisegundos(emision, cp),
        )
    resumen = {
        "periodo": periodo,
        "inicio_referencia": inicio.isoformat(),
        "fin_referencia": fin.isoformat(),
        "dias": dias,
        "fuente_consumo": fuente or "perfil",
        "kwh_originales": dict(zip(PERIODOS, map(float, kwh))),
        "kwh_consulta": dict(zip(PERIODOS, consulta)),
        "total_kwh_consulta": sum(consulta),
        "potencia_kw": dict(zip(PERIODOS, map(float, potencias))),
        "autoconsumo": autoconsumo,
        "compensacion_valorada": False,
        "avisos": list(avisos),
    }
    if kwh != consulta:
        resumen["avisos"].append("La CNMC requiere kWh enteros. Se conserva el total redondeado.")
    if autoconsumo is not False:
        resumen["avisos"].append("Los importes no valoran los excedentes ni la batería virtual.")
    return params, resumen

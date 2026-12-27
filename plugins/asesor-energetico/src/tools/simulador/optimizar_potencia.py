"""Potencia 2.0TD por periodo y efecto en el término fijo antes de impuestos."""

import json
import sys
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal, DecimalException

from .autoconsumo import CERO, ErrorSolar, euros, numero

PERIODOS = ("P1", "P2")
PASO = Decimal("0.1")


class ErrorPotencia(ValueError):
    """Diagnóstico sin incluir la entrada privada."""


def opcional(datos, campo):
    return numero(datos, campo) if datos.get(campo) is not None else None


def potencia(datos, periodo):
    valor = opcional(datos, periodo)
    if valor is None or not 0 < valor <= 15:
        raise ErrorPotencia(f"Comprueba los kW de potencia de {periodo} para 2.0TD.")
    return valor


def analizar_periodo(datos, periodo, margen, avisos):
    contrato = datos["contrato"]
    actual = potencia(contrato.get("potencia_kw", {}), periodo)
    maxima = opcional(contrato.get("maxima_kw", {}), periodo)
    precio = opcional(contrato.get("precio_potencia_eur_kw_anio", {}), periodo)
    tabla = datos.get("factura", {}).get("maximas_anuales_impresas_kw", {})
    impresa = opcional(tabla, periodo)
    anual = contrato.get("periodo_maximas") == "ultimo_anio"
    conflicto = False
    if impresa is not None and maxima is not None:
        if not anual or (
            maxima != impresa and impresa.quantize(PASO, rounding=ROUND_HALF_UP) != maxima
        ):
            conflicto = True
            avisos.append(f"Confirma las máximas de {periodo} del perfil y del detalle impreso.")
        elif maxima != impresa:
            avisos.append(
                f"Los valores de {periodo} son compatibles por redondeo. Se usa el mayor por prudencia."
            )
    if periodo in tabla and impresa is None and maxima is not None:
        conflicto = True
        avisos.append(f"El documento deja {periodo} sin datos aunque el perfil incluye una máxima.")
    if periodo == "P2" and any(v is not None for k, v in tabla.items() if k not in PERIODOS):
        conflicto = True
        avisos.append("Confirma el valle con la distribuidora. No se asigna P3 a P2.")
    valores = [v for v in (maxima, impresa) if v is not None]
    pico = max(valores) if valores else None
    if any(
        a.startswith(
            ("Máximas anuales", "Confirma los campos visibles reconocidos por OCR", "Sin QR.")
        )
        for a in datos.get("avisos", [])
    ):
        conflicto = True
        avisos.append(f"Confirma la lectura de {periodo} antes de valorar una bajada.")
    if conflicto:
        estado = "verificar_lectura"
    elif not pico or not (anual or impresa is not None):
        estado = "faltan_maximas_anuales"
        avisos.append(f"Confirma la máxima demandada en {periodo} del último año.")
    elif pico >= actual:
        estado = "sin_margen"
    else:
        estado = "con_margen"
    minimo = None
    if estado == "con_margen" and margen is not None and datos.get("uso_representativo") is True:
        minimo = (pico + margen).quantize(PASO, rounding=ROUND_CEILING)
        if minimo >= actual:
            estado = "sin_reduccion_con_reserva"
    return {
        "contratada_kw": actual,
        "maxima_perfil_kw": maxima,
        "maxima_impresa_kw": impresa,
        "maxima_observada_kw": pico,
        "periodo_maximas": "ultimo_anio" if anual or impresa is not None else None,
        "holgura_kw": actual - pico if pico is not None else None,
        "precio_eur_kw_anio": precio,
        "estado": estado,
        "objetivo_kw": minimo if minimo is not None and minimo < actual else None,
    }


def evaluar(propuesta, periodos, datos, origen):
    cambios = {}
    riesgos, pendientes = [], []
    ahorro = CERO
    faltan_precios = []
    for p, r in periodos.items():
        actual = r["contratada_kw"]
        nueva = potencia(propuesta, p)
        if nueva > actual or (nueva != actual and nueva % PASO):
            raise ErrorPotencia(
                f"En {p} conserva la potencia actual o indica una reducción en pasos de 0,1 kW."
            )
        cambios[p] = nueva
        if nueva == actual:
            continue
        precio = r["precio_eur_kw_anio"]
        if precio is None:
            faltan_precios.append(p)
        else:
            ahorro += (actual - nueva) * precio
        if r["maxima_observada_kw"] is not None and nueva <= r["maxima_observada_kw"]:
            riesgos.append(f"La propuesta de {p} no deja margen sobre la máxima observada.")
        elif (
            r["estado"] in ("verificar_lectura", "faltan_maximas_anuales")
            or datos.get("uso_representativo") is not True
        ):
            pendientes.append(f"Confirma las máximas y los usos simultáneos previstos en {p}.")
        elif r["objetivo_kw"] is None or nueva < r["objetivo_kw"]:
            if datos.get("margen_kw") is None:
                pendientes.append(f"Falta decidir el margen en kW de {p}.")
            else:
                riesgos.append(f"La reserva en {p} es inferior al margen elegido.")
    if all(cambios[p] == r["contratada_kw"] for p, r in periodos.items()):
        raise ErrorPotencia("El escenario debe reducir al menos una potencia.")
    resultado = {
        "origen": origen,
        "potencia_kw": cambios,
        "riesgos": riesgos,
        "pendientes": pendientes,
    }
    if faltan_precios:
        pendientes.append("Falta precio anual en €/kW de " + ", ".join(faltan_precios) + ".")
    else:
        ahorro = euros(ahorro)
        resultado["ahorro_bruto_anual_eur"] = ahorro
        coste = opcional(datos, "coste_cambio_eur")
        if coste is None:
            pendientes.append("Falta el coste único del cambio antes de impuestos.")
        else:
            coste = euros(coste)
            resultado.update(coste_cambio_eur=coste, ahorro_primer_anio_eur=ahorro - coste)
            if ahorro > 0:
                resultado["meses_recuperacion"] = int(
                    (12 * coste / ahorro).to_integral_value(rounding=ROUND_CEILING)
                )
        if ahorro <= 0:
            riesgos.append("La reducción no genera ahorro en el término de potencia.")
    if riesgos:
        resultado["estado"] = "no_aconsejable"
    elif pendientes:
        resultado["estado"] = "pendiente"
    elif resultado["ahorro_primer_anio_eur"] <= 0:
        resultado["estado"] = "sin_ahorro_primer_anio"
    else:
        resultado["estado"] = "para_valorar"
    return resultado


def analizar(datos):
    contrato = datos.get("contrato", {})
    if contrato.get("peaje") != "2.0TD":
        raise ErrorPotencia("Confirma el peaje doméstico 2.0TD.")
    if any(a.startswith("Discrepancia en pp") for a in datos.get("avisos", [])):
        raise ErrorPotencia("Confirma las potencias contratadas del perfil y del documento.")
    if (
        contrato.get("cuota_fija") is True
        or datos.get("factura", {}).get("tipo") not in (None, "N")
        or any(a.startswith("Factura especial") for a in datos.get("avisos", []))
    ):
        raise ErrorPotencia(
            "Revisa la cuota fija o regularización antes de usar precios unitarios."
        )
    margen = opcional(datos, "margen_kw")
    if margen == 0:
        raise ErrorPotencia("El margen de reserva debe ser positivo.")
    avisos = []
    periodos = {p: analizar_periodo(datos, p, margen, avisos) for p in PERIODOS}
    if any(r["estado"] == "con_margen" for r in periodos.values()):
        if margen is None:
            avisos.append("Indica el margen que quieres conservar en kW.")
        if datos.get("uso_representativo") is not True:
            avisos.append("Confirma si el último año refleja los usos simultáneos futuros.")
    escenarios = []
    if any(r["objetivo_kw"] is not None for r in periodos.values()):
        propuesta = {p: r["objetivo_kw"] or r["contratada_kw"] for p, r in periodos.items()}
        escenarios.append(evaluar(propuesta, periodos, datos, "margen"))
    propuestas = datos.get("escenarios", [])
    if not isinstance(propuestas, list):
        raise ErrorPotencia("Indica una lista de escenarios de potencia.")
    for propuesta in propuestas:
        escenarios.append(evaluar(propuesta, periodos, datos, "usuario"))
    tabla = datos.get("factura", {}).get("maximas_anuales_impresas_kw", {})
    return {
        "periodos": periodos,
        "otras_maximas_impresas_kw": {
            p: numero(tabla, p) for p in ("P3", "P4", "P5", "P6") if tabla.get(p) is not None
        },
        "escenarios": escenarios,
        "avisos": avisos,
        "base": "Término de potencia antes de impuestos, con precios anuales constantes.",
    }


def main():
    try:
        datos = json.load(sys.stdin, parse_float=Decimal)
        print(json.dumps(analizar(datos), ensure_ascii=False, indent=2, default=str))
        return 0
    except (ErrorPotencia, ErrorSolar) as error:
        mensaje = str(error)
    except (ValueError, TypeError, AttributeError, KeyError, DecimalException, OverflowError):
        mensaje = "Revisa los campos y las unidades del perfil de potencia."
    print(json.dumps({"error": mensaje}, ensure_ascii=False), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

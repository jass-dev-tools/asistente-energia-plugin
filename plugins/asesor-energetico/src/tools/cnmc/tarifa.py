"""Traducir evidencias de la ficha a precios del simulador tras su revisión."""

import re
from collections import defaultdict
from decimal import Decimal

from src.tools.simulador.autoconsumo import ErrorSolar
from src.tools.simulador.comparar_tarifas import (
    ErrorComparacion,
    comprobar_cuotas_mensuales,
)

from .analizar_oferta import analizar
from .cliente import validar_empresa
from .consulta import ErrorConsulta, cantidad, fecha

_ENERGIA = {"PUNTA": "P1", "LLANO": "P2", "VALLE": "P3"}
_POTENCIA = {"PUNTA": "P1", "VALLE": "P2"}


class OfertaIncompatible(ErrorConsulta):
    """La revisión confirma una incompatibilidad con el suministro."""


def _precios(precios):
    """Descartar series parciales, contradictorias o con unidades ambiguas."""
    energia, potencia, excedentes = defaultdict(set), defaultdict(set), set()
    for precio in precios:
        franja = precio["franja"]
        concepto = precio["concepto"]
        if concepto == "energia":
            energia[_ENERGIA.get(franja, franja)].add(Decimal(precio["eur_kwh"]))
        elif concepto == "excedentes":
            excedentes.add((franja, Decimal(precio["eur_kwh"])))
        elif concepto == "potencia":
            unidad = re.sub(r"[\s/·x]", "", precio["unidad"].lower()).replace("dia", "día")
            potencia[_POTENCIA.get(franja, franja)].add((unidad, Decimal(precio["valor"])))

    salida = {}
    if all(len(v) == 1 for v in energia.values()):
        if set(energia) == {None}:
            salida["energia_eur_kwh"] = next(iter(energia[None]))
        elif set(energia) == {"P1", "P2", "P3"}:
            salida["energia_eur_kwh"] = {p: next(iter(v)) for p, v in energia.items()}
    if len(excedentes) == 1:
        franja, precio = next(iter(excedentes))
        if franja is None:
            salida["precio_excedentes_eur_kwh"] = precio
    unidades = {"€kwdía": "eur_kw_dia", "€kwaño": "eur_kw_anio"}
    if set(potencia) == {"P1", "P2"} and all(len(v) == 1 for v in potencia.values()):
        importes = {}
        for franja, valores in potencia.items():
            unidad, precio = next(iter(valores))
            if unidad in unidades:
                importes[franja] = {unidades[unidad]: precio}
        if len(importes) == 2:
            salida["potencia"] = importes
    return salida


def borrador(ficha):
    analisis = analizar(ficha)
    validar_empresa(analisis["oferta"], analisis["empresa_ficha"], analisis["web_oferta"])
    precios = analisis["precios_detectados"]
    condiciones = _precios(precios)
    # Ni el importe agregado ni una base con cargos dudosos son precios finales.
    if any(p["concepto"] in ("energia_con_cargo", "cargo") for p in precios):
        condiciones.pop("energia_eur_kwh", None)
    if ficha["oferta"].get("compensa_excedentes") is False:
        condiciones.pop("precio_excedentes_eur_kwh", None)
    return {
        "vigencia": analisis["vigencia"],
        "discrepancia_total": analisis["estimacion"]["discrepancia_total"],
        "avisos": analisis["avisos"],
        "clausulas": analisis["clausulas"],
        "precios_detectados": precios,
        "precios_propuestos": condiciones,
    }


def es_variable(oferta):
    return bool(re.search(r"\b(?:pvpc|indexad[ao]s?)\b", oferta["tarifa"], re.IGNORECASE))


def _revisar_requisitos(clausulas, revision, periodos):
    for requisito in clausulas["requisitos"]:
        if "potencia_limite_kw" in requisito:
            limite = Decimal(requisito["potencia_limite_kw"])
            for periodo in periodos:
                kw = max(cantidad(v, "potencia") for v in periodo["potencia_kw"].values())
                if kw > limite or (kw == limite and not requisito["limite_inclusivo"]):
                    raise OfertaIncompatible("Potencia incompatible con el límite de contratación.")
    if clausulas["requisitos"] and revision.get("requisitos_confirmados") is not True:
        raise ErrorConsulta("Confirma los requisitos específicos de contratación de la ficha.")
    for compromiso in clausulas["permanencia"]:
        if (
            compromiso["exige"] is not None
            and revision.get("permanencia") is not compromiso["exige"]
        ):
            raise ErrorConsulta("La permanencia revisada no coincide con la ficha.")
    for servicio in clausulas["servicios"]:
        if (
            servicio["modalidad"] == "obligatorio"
            and servicio["bateria"]
            and not isinstance(revision.get("bateria"), dict)
        ):
            raise ErrorConsulta("La ficha exige batería virtual. Confirma su cuota y reglas.")


def _promocion(clausulas, revision):
    promociones = clausulas["promociones"]
    if not promociones:
        if "promocion" in revision:
            raise ErrorConsulta("No se ha identificado la promoción en la ficha.")
        return None
    decision = revision.get("promocion")
    if not isinstance(decision, dict):
        raise ErrorConsulta("Falta confirmar si la promoción es aplicable y sus requisitos.")
    hipotetica = decision.get("hipotetica", False)
    if type(hipotetica) is not bool or (hipotetica and "aplicable" in decision):
        raise ErrorConsulta("Separa la hipótesis de promoción de la aplicación confirmada.")
    if not hipotetica and type(decision.get("aplicable")) is not bool:
        raise ErrorConsulta("Confirma si se cumplen los requisitos de la promoción.")
    if decision.get("aplicable") is False:
        return {"aplicable": False}
    if len(promociones) != 1 or not promociones[0]["tipo_automatico"]:
        raise ErrorConsulta("Promoción ambigua o no modelable. Revisa cuantía, base y plazo.")
    if (
        promociones[0]["condicionada"]
        and not hipotetica
        and decision.get("requisitos_confirmados") is not True
    ):
        raise ErrorConsulta("Falta confirmar los requisitos específicos de la promoción.")
    inicio = fecha(decision.get("inicio"), "inicio de la promoción")
    if inicio.day != 1:
        raise ErrorConsulta("La promoción empieza a mitad de mes. Falta verificar el prorrateo.")
    return {**promociones[0], "inicio": inicio, "hipotetica": hipotetica, "aplicable": True}


def _aplicar_promocion(promo, mes, campos):
    if "descuento_final_eur" in campos or cantidad(
        campos.get("descuento_energia_pct", 0), "descuento"
    ):
        raise ErrorConsulta("No combines la promoción de la ficha con descuentos manuales.")
    campos["descuento_energia_pct"] = 0
    if not promo["aplicable"]:
        return
    alta = promo["inicio"]
    transcurridos = (mes.year - alta.year) * 12 + mes.month - alta.month
    if promo["tipo_automatico"] == "energia_pct":
        if 0 <= transcurridos < promo["duracion_meses"]:
            campos["descuento_energia_pct"] = promo["porcentaje"]
    elif transcurridos == 0:
        campos["descuento_final_eur"] = promo["importe_eur"]


def convertir(ficha, revision, periodos):
    """La revisión se recibe por separado. Nunca confiar en un borrador de entrada."""
    oferta = ficha["oferta"]
    propuesta = borrador(ficha)
    vigencia = propuesta["vigencia"]
    if not vigencia or vigencia["estado"] != "en_plazo":
        raise ErrorConsulta("Vigencia de contratación ausente, futura o caducada.")
    if propuesta["discrepancia_total"]:
        raise ErrorConsulta("Discrepancia entre los totales del listado y la ficha.")
    if not isinstance(revision, dict) or revision.get("verificada") is not True:
        raise ErrorConsulta("Falta revisar la ficha, los requisitos, precios y cargos aplicables.")
    if any(revision.get(k) != oferta[k] for k in ("comercializadora", "tarifa")):
        raise ErrorConsulta("La identidad de la ficha no coincide con la revisión.")
    if revision.get("apta") is False:
        raise OfertaIncompatible("Requisitos de contratación incompatibles.")
    if revision.get("apta") is not True:
        raise ErrorConsulta("Requisitos de contratación pendientes.")
    if any(p["excedentes_kwh"] for p in periodos) and oferta.get("compensa_excedentes") is not True:
        raise ErrorConsulta("La ficha no confirma compensación para este perfil con vertidos.")

    if es_variable(oferta) and not revision.get("horaria"):
        raise ErrorConsulta("La ficha variable requiere precios horarios y fórmula verificada.")
    if revision.get("servicios_confirmados") is not True:
        raise ErrorConsulta("Confirma los servicios obligatorios y su coste, incluso si es cero.")
    clausulas = propuesta["clausulas"]
    _revisar_requisitos(clausulas, revision, periodos)
    promo = _promocion(clausulas, revision)
    precios = propuesta["precios_propuestos"]
    if "potencia" in precios:
        for precio in precios["potencia"].values():
            if "eur_kw_anio" in precio:
                precio["dias_anio"] = revision.get("dias_anio")
    nombre = f"{oferta['comercializadora']} · {oferta['tarifa']}"
    tarifa = {
        "nombre": nombre,
        # Sin confirmación, el simulador solo puede calcular el umbral de empate.
        "cambio_eur": revision.get("cambio_eur")
        if revision.get("cambio_confirmado") is True
        else None,
        "bateria": revision.get("bateria"),
        "apta": True,
        "permanencia": revision.get("permanencia"),
    }
    if "horaria" in revision:
        tarifa["horaria"] = revision["horaria"]
    comunes = revision.get("condiciones_comunes", {})
    ajustes = revision.get("por_mes", {})
    if (
        not isinstance(comunes, dict)
        or not isinstance(ajustes, dict)
        or ajustes.keys() - {p["fin"][:7] for p in periodos}
    ):
        raise ErrorConsulta("Revisa las condiciones y meses de la propuesta.")
    if "descuento_final_eur" in comunes:
        raise ErrorConsulta("Asigna los descuentos en euros al mes correspondiente.")
    condiciones = []
    for p in periodos:
        mes = ajustes.get(p["fin"][:7], {})
        if not isinstance(mes, dict) or {"inicio", "fin"} & (mes.keys() | comunes.keys()):
            raise ErrorConsulta("Las fechas proceden del histórico de Datadis.")
        campos = {**comunes, **mes}
        try:
            comprobar_cuotas_mensuales(clausulas["servicios"], campos)
        except (ErrorComparacion, ErrorSolar) as error:
            raise ErrorConsulta(str(error)) from None
        if promo:
            _aplicar_promocion(promo, fecha(p["fin"], "fin del periodo"), campos)
        if precios.keys() & campos.keys():
            raise ErrorConsulta("La revisión intenta sustituir precios detectados en la ficha.")
        condiciones.append({"inicio": p["inicio"], "fin": p["fin"], **precios, **campos})
    if promo:
        meses = [
            c["fin"][:7]
            for c in condiciones
            if c.get("descuento_final_eur") or c["descuento_energia_pct"]
        ]
        estado = "aplicada" if meses else "fuera_del_periodo"
        if promo.get("hipotetica"):
            estado = "hipotetica"
        elif not promo["aplicable"]:
            estado = "no_aplicable"
        tarifa["promocion"] = {"estado": estado, "meses": meses}
    return {**tarifa, "condiciones": condiciones}

"""Evidencias comerciales de la ficha. La elegibilidad se verifica por separado."""

import re
from decimal import Decimal

_NUMERO = r"\d+(?:[.,]\d+)?"
_PLAZO = re.compile(
    r"\b(\d{1,3}|primer|un|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce)\s+"
    r"(?:primeros\s+)?"
    r"(mes(?:es)?|años?)\b"
)
_NUMEROS = [
    "cero",
    "uno",
    "dos",
    "tres",
    "cuatro",
    "cinco",
    "seis",
    "siete",
    "ocho",
    "nueve",
    "diez",
    "once",
    "doce",
]
_PROMO = re.compile(
    r"\b(?:promoci[oó]n|descuentos?|bonificaci[oó]n|bienvenida|rebaja)\b|\d\s*%\s+(?:en|sobre)\b"
)
_REQUISITOS = {
    "nuevo_cliente": r"\bnuev[oa]s? (?:clientes?|altas?)\b|\bclientes? nuev[oa]s?\b",
    "autoconsumo": r"\b(?:con|de|requiere) autoconsumo\b",
    "factura_electronica": r"\bfactura (?:electr[oó]nica|digital)\b",
    "domiciliacion": r"\bdomicilia(?:ci[oó]n|r)\b",
    "contratacion_online": r"\b(?:contrataci[oó]n|contratar|exclusiva) (?:online|web)\b",
}


def _decimal(valor):
    return valor.replace(",", ".")


def _meses(texto):
    plazos = _PLAZO.findall(texto)
    if len(plazos) != 1:
        return None
    numero, unidad = plazos[0]
    if numero in ("un", "primer"):
        numero = "uno"
    n = int(numero) if numero.isdigit() else _NUMEROS.index(numero)
    return n * 12 if unidad.startswith("año") else n


def _promocion(texto):
    porcentajes = re.findall(rf"({_NUMERO})\s*%", texto)
    euros = re.findall(rf"({_NUMERO})\s*(?:€|euros?\b)", texto)
    conceptos = re.sub(
        r"factura (?:electr[oó]nica|digital)", "", texto.replace("energia", "energía")
    )
    bases = [b for b in ("energía", "potencia", "factura") if b in conceptos]
    porcentaje = _decimal(porcentajes[0]) if len(porcentajes) == 1 else None
    importe = _decimal(euros[0]) if len(euros) == 1 else None
    meses = _meses(texto)
    base = bases[0] if len(bases) == 1 else None
    tipo = None
    # Solo automatizar fórmulas inequívocas. El plazo de contratación no fija el alta.
    if not re.search(
        r"\bhasta\b|\bincluid|\baplicad|\bsin descuento|"
        r"\bm[aá]ximo|\bl[ií]mite|\bdesde\s+\d|\bsaldo\b|\bregalo\b|\bpor cada\b|"
        r"\b(?:punta|llano|valle|p[123]|excedentes?|no|excepto|solo en|s[oó]lo los)\b|"
        r"\b\d+\s*(?:d[ií]as?|kw|kwh|horas?)\b|\d+\s*[-–]\s*\d+|\d+[.,]\d+\s*mes",
        texto,
    ):
        if (
            porcentaje
            and 0 < Decimal(porcentaje) <= 100
            and not euros
            and base == "energía"
            and meses
            and re.search(r"durante|primer|por \d+ meses", texto)
            and re.search(
                r"(?:sobre|en|de|del|al) (?:el |la |t[eé]rmino de |el t[eé]rmino de )?energ[ií]a\b",
                texto,
            )
        ):
            tipo = "energia_pct"
        elif (
            importe
            and not porcentajes
            and not _PLAZO.search(texto)
            and base == "factura"
            and re.search(r"primera factura", texto)
            and not re.search(r"/|por mes", texto)
        ):
            tipo = "primera_factura_eur"
    return {
        "porcentaje": porcentaje,
        "importe_eur": importe,
        "base": base,
        "duracion_meses": meses,
        "tipo_automatico": tipo,
    }


def _servicio(texto, campo):
    bateria = bool(re.search(r"bater[ií]a|monedero", texto))
    if not (
        campo.startswith("servicios_") or bateria or re.search(r"servicio|mantenimiento", texto)
    ):
        return None
    if re.search(r"sin servicios? obligatorios?|no (?:hay|requiere) servicios?|^ninguno?\b", texto):
        modalidad = "ninguno"
    elif re.search(r"opcional|voluntari|no (?:es )?obligatori", texto):
        modalidad = "opcional"
    elif "obligatori" in texto:
        modalidad = "obligatorio"
    else:
        modalidad = {
            "servicios_obligatorios": "obligatorio",
            "servicios_opcionales": "opcional",
        }.get(campo)
    cuotas = re.findall(rf"({_NUMERO})\s*(?:€|euros?)\s*(?:/|por\s+)\s*mes\b", texto)
    return {
        "modalidad": modalidad,
        "bateria": bateria,
        "cuota_eur_mes": _decimal(cuotas[0]) if len(cuotas) == 1 else None,
    }


def extraer(condiciones):
    resultado = {
        k: []
        for k in (
            "promociones",
            "requisitos",
            "servicios",
            "permanencia",
            "penalizaciones",
            "revision",
        )
    }
    for campo, valor in condiciones.items():
        if not isinstance(valor, str):
            continue
        for frase in re.split(r"\n|(?<=[.!?;])\s+", valor):
            original = " ".join(frase.split())
            if not original:
                continue
            texto = original.lower()
            evidencia = {"campo": campo, "texto": original}
            requisitos = [k for k, patron in _REQUISITOS.items() if re.search(patron, texto)]
            limite = re.search(
                rf"potencias?(?: contratadas?)? (?:de )?(hasta|m[aá]xima de|inferior a|≤|<)\s*({_NUMERO})\s*kw\b",
                texto,
            )
            if limite:
                requisitos.append("potencia")
            if _PROMO.search(texto) and not re.fullmatch(
                r"sin (?:promoci[oó]n|descuentos?)[.;]?", texto
            ):
                resultado["promociones"].append(
                    {
                        **evidencia,
                        **_promocion(texto),
                        "requisitos": requisitos,
                        "condicionada": bool(
                            requisitos
                            or re.search(
                                r"\b(?:si|sujeto|sujeta|requiere|al contratar|condicionad[ao]|exclusiv[ao])\b",
                                texto,
                            )
                        ),
                    }
                )
            elif requisitos or campo == "limitaciones":
                requisito = {**evidencia, "tipos": requisitos}
                if limite:
                    requisito["potencia_limite_kw"] = _decimal(limite[2])
                    requisito["limite_inclusivo"] = limite[1] not in ("inferior a", "<")
                resultado["requisitos"].append(requisito)
            servicio = _servicio(texto, campo)
            if servicio:
                resultado["servicios"].append({**evidencia, **servicio})
            if "permanencia" in texto:
                exige = None
                if re.search(
                    r"(?:sin|no (?:hay|exige|tiene)) (?:compromiso de )?permanencia", texto
                ):
                    exige = False
                elif re.search(
                    r"(?:con|exige) permanencia|permanencia (?:m[ií]nima |de |obligatoria|\d)",
                    texto,
                ):
                    exige = True
                resultado["permanencia"].append(
                    {**evidencia, "exige": exige, "meses": _meses(texto)}
                )
            if "penalizaci" in texto:
                importes = re.findall(rf"({_NUMERO})\s*(?:€|euros?)", texto)
                resultado["penalizaciones"].append(
                    {
                        **evidencia,
                        "importe_eur": _decimal(importes[0]) if len(importes) == 1 else None,
                    }
                )
            if campo in ("revision", "periodicidad_revision") or re.search(
                r"revisi[oó]n|actualizaci[oó]n|\bipc\b", texto
            ):
                resultado["revision"].append(
                    {
                        **evidencia,
                        "periodicidad_meses": 12
                        if re.search(r"\banual\b", texto)
                        else _meses(texto),
                        "menciona_ipc": bool(re.search(r"\bipc\b", texto)),
                    }
                )
    return resultado

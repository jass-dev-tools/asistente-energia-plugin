"""Extraer evidencias de una ficha de --detalle, sin red ni simulación de costes."""

import json
import re
import sys
from datetime import date
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

from .clausulas import extraer
from .consulta import ErrorConsulta

PRECIO = re.compile(
    r"(?<![\d.,])(?P<valor>-?\d+(?:[.,]\d+)?)\s*(?:€|euros?|eur)\s*(?:/|por\s+)\s*"
    r"(?P<unidad>mwh|kwh|kw(?:\s*(?:/|·|x)?\s*(?:año|día|dia|mes))?|mes|año|día|dia|cups)\b",
    re.IGNORECASE,
)
FRANJA = re.compile(r"\b(p[123]|punta|llano|valle)\b", re.IGNORECASE)
SOLAR = re.compile(r"excedent|vertid|compensaci[oó]n simplificada", re.IGNORECASE)
BATERIA = re.compile(r"bater[ií]a|monedero|saldo virtual", re.IGNORECASE)
TEMAS = {
    "promociones": r"promoci[oó]n|descuento|bonificaci[oó]n|primeros? \d+ meses",
    "impuestos_y_cargos": r"\biva\b|impuesto|tribut|fnee|fondo nacional|bono social|peajes",
    "bateria_virtual": r"bater[ií]a|monedero|saldo",
    "excedentes": SOLAR.pattern,
    "permanencia": r"permanencia|penalizaci|rescisi[oó]n",
    "servicios": r"servicio|mantenimiento|contrataci[oó]n obligatoria",
    "revision": r"revisi[oó]n|actualizaci[oó]n|\bipc\b|renova",
    "requisitos": r"nuevos clientes|potencia contratada|solo para|exclusiv|requisito",
}
CAMPOS = (
    "condiciones",
    "informacion_adicional",
    "limitaciones",
    "validez",
    "penalizacion",
    "revision",
    "servicios_obligatorios",
    "servicios_opcionales",
    "periodicidad_revision",
)
TEMA_POR_CAMPO = {
    "servicios_obligatorios": "servicios",
    "servicios_opcionales": "servicios",
    "limitaciones": "requisitos",
    "validez_listado": "requisitos",
    "penalizacion": "permanencia",
    "revision": "revision",
    "periodicidad_revision": "revision",
}
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def vigencia(texto, hoy):
    fechas = re.findall(r"\b(\d{1,2})[-/](sept|[a-z]{3}|\d{1,2})[-/](\d{4})\b", texto.lower())
    if len(fechas) != 2:
        return None
    try:
        inicio, fin = [
            date(int(a), MESES.index(m[:3]) + 1 if m.isalpha() else int(m), int(d))
            for d, m, a in fechas
        ]
    except ValueError:
        return None
    if fin < inicio:
        return None
    return {
        "desde": inicio.isoformat(),
        "hasta": fin.isoformat(),
        "estado": "caducada" if hoy > fin else "futura" if hoy < inicio else "en_plazo",
    }


def extraer_precios(linea, campo):
    anterior = 0
    for m in PRECIO.finditer(linea):
        contexto = re.split(r"[.;!?]\s+", linea[anterior : m.start()].lower())[-1]
        anterior = m.end()
        unidad = re.sub(r"[\s/·x]", "", m["unidad"].lower()).replace("dia", "día")
        valor = Decimal(m["valor"].replace(",", "."))
        if unidad in ("mwh", "kwh"):
            if SOLAR.search(contexto):
                concepto = "excedentes"
            elif re.search("fnee|fondo nacional", contexto):
                concepto = "energia_con_cargo" if "incluid" in contexto else "cargo"
            elif re.search(r"descuento|bonificaci[oó]n", contexto):
                concepto = "descuento"
            elif re.search(r"energ[ií]a|consumo|precio [uú]nico", contexto) or FRANJA.search(
                contexto
            ):
                concepto = "energia"
            else:
                concepto = "sin_clasificar"
        elif unidad.startswith("kw"):
            concepto = "potencia"
        elif BATERIA.search(contexto):
            concepto = "bateria"
        elif re.search(r"descuento|promoci[oó]n", contexto):
            concepto = "descuento"
        else:
            concepto = "cuota"
        franjas = FRANJA.findall(contexto)
        precio = {
            "concepto": concepto,
            "valor": str(valor),
            "unidad": "€/" + m["unidad"],
            "franja": franjas[-1].upper() if len(franjas) == 1 else None,
            "campo": campo,
            "texto": linea,
        }
        if unidad in ("mwh", "kwh"):
            precio["eur_kwh"] = str(valor / 1000 if unidad == "mwh" else valor)
        yield precio


def total_detalle(filas):
    for fila in filas or []:
        if str(fila.get("cabecera", "")).strip().lower() in ("total", "total primer año"):
            return fila.get("valor")
    return None


def revisar_precios(precios, avisos):
    por_franja = {}
    for precio in precios:
        if "eur_kwh" in precio:
            clave = (precio["concepto"], precio["franja"])
            por_franja.setdefault(clave, set()).add(Decimal(precio["eur_kwh"]))
    for (concepto, franja), valores in por_franja.items():
        if len(valores) > 1:
            avisos.append(
                f"Hay varios precios de {concepto} para la misma franja o sin identificar. Revisa las condiciones."
            )
        if concepto != "energia_con_cargo" or len(valores) != 1:
            continue
        base = por_franja.get(("energia", franja), set())
        cargo = por_franja.get(("cargo", franja), set())
        if len(base) == len(cargo) == 1:
            suma = next(iter(base)) + next(iter(cargo))
            if abs(suma - next(iter(valores))) > Decimal("0.000001"):
                avisos.append(
                    "El precio base más el cargo indicado no coincide con el precio que lo incluye. Confirma los conceptos antes de simular."
                )


def analizar(datos, hoy=None):
    oferta, detalle = datos.get("oferta"), datos.get("detalle")
    if not isinstance(oferta, dict) or not isinstance(detalle, dict) or not detalle:
        raise ErrorConsulta(
            "Se necesita una ficha individual con oferta y detalle. Usa --detalle ID."
        )
    if not oferta.get("tarifa") or not oferta.get("comercializadora"):
        raise ErrorConsulta("Falta identificar la tarifa o la comercializadora.")
    hoy = hoy or date.today()
    avisos = []
    precios = []
    evidencias = {tema: [] for tema in TEMAS}
    condiciones = {k: detalle.get(k) for k in CAMPOS}
    condiciones["validez_listado"] = oferta.get("validez")
    for campo, valor in condiciones.items():
        if not isinstance(valor, str):
            continue
        for linea in valor.splitlines():
            linea = " ".join(linea.split())
            if not linea:
                continue
            for tema, patron in TEMAS.items():
                if TEMA_POR_CAMPO.get(campo) == tema or re.search(patron, linea, re.IGNORECASE):
                    evidencias[tema].append({"campo": campo, "texto": linea})
            precios.extend(extraer_precios(linea, campo))

    por_tipo = {p["concepto"] for p in precios}
    for clave, etiqueta in (("energia", "energía"), ("potencia", "potencia")):
        if clave not in por_tipo:
            avisos.append(f"Precio de {etiqueta} sin confirmar.")
    if "energia_con_cargo" in por_tipo:
        avisos.append("Distingue el precio base del que incluye el cargo. Evita sumarlo dos veces.")
    revisar_precios(precios, avisos)
    if any(p["unidad"].lower() == "€/kw" for p in precios):
        avisos.append("Falta la base temporal de un precio de potencia.")
    if oferta.get("compensa_excedentes") is True and "excedentes" not in por_tipo:
        avisos.append("Se indica compensación, pero falta confirmar el precio de los excedentes.")
    if oferta.get("compensa_excedentes") is False and "excedentes" in por_tipo:
        avisos.append("La ficha y el listado discrepan sobre la compensación de excedentes.")
    if evidencias["bateria_virtual"] and "bateria" not in por_tipo:
        avisos.append("Revisa si la batería tiene cuota. Una mención no acredita gratuidad.")
    if "sin_clasificar" in por_tipo:
        avisos.append("Hay precios sin concepto inequívoco. Comprueba el texto original.")
    plazo = vigencia(detalle.get("validez") or "", hoy)
    if not plazo:
        avisos.append("Vigencia sin confirmar.")
    elif plazo["estado"] != "en_plazo":
        avisos.append("La fecha de análisis queda fuera del plazo de contratación indicado.")

    perfil = datos.get("perfil") or {}
    listado = oferta.get("importe_periodo_eur")
    total = total_detalle(detalle.get("desglose_total"))
    discrepancia_total = (
        listado is not None
        and total is not None
        and (Decimal(str(listado).replace(",", ".")) != Decimal(str(total).replace(",", ".")))
    )
    if discrepancia_total:
        avisos.append("El total del detalle y el importe del listado no coinciden.")
    if perfil.get("periodo") not in ("factura", "anual"):
        avisos.append("Periodo de la estimación sin confirmar.")
    enlace = detalle.get("web_oferta") or ""
    url = urlsplit(enlace)
    clausulas = extraer(condiciones)
    promociones = clausulas["promociones"]
    if len(promociones) > 1 or any(not p["tipo_automatico"] for p in promociones):
        avisos.append("Revisa la base, cuantía, compatibilidad y plazo de las promociones.")
    if any(p["condicionada"] for p in promociones):
        avisos.append("La promoción está sujeta a requisitos. Confirma su aplicación.")
    return {
        "fuente": datos.get("fuente"),
        "consultado_utc": datos.get("consultado_utc"),
        "fecha_analisis": hoy.isoformat(),
        "empresa_ficha": detalle.get("empresa_ficha"),
        "web_oferta": enlace
        if url.scheme == "https" and url.hostname and url.username is None
        else None,
        "oferta": {
            k: oferta.get(k)
            for k in (
                "id",
                "comercializadora",
                "tarifa",
                "tipo",
                "validez",
                "penalizacion",
                "compensa_excedentes",
                "servicios_adicionales",
            )
        },
        "estimacion": {
            "periodo": perfil.get("periodo"),
            "dias": perfil.get("dias"),
            "inicio_referencia": perfil.get("inicio_referencia"),
            "fin_referencia": perfil.get("fin_referencia"),
            "total_kwh_consulta": perfil.get("total_kwh_consulta"),
            "desglose_electricidad": detalle.get("desglose_electricidad"),
            "desglose_total": detalle.get("desglose_total"),
            "listado_eur": listado,
            "discrepancia_total": discrepancia_total,
            "detalle_eur": total,
            "segundo_anio_eur": oferta.get("segundo_anio_eur")
            if perfil.get("periodo") == "anual"
            else None,
            "compensacion_valorada": perfil.get("compensacion_valorada"),
        },
        "vigencia": plazo,
        "precios_detectados": precios,
        "condiciones": condiciones,
        "clausulas": clausulas,
        "evidencias": evidencias,
        "avisos": avisos,
    }


def main():
    try:
        resultado = analizar(json.load(sys.stdin))
        print(json.dumps(resultado, indent=2, ensure_ascii=False, allow_nan=False))
        return 0
    except ErrorConsulta as error:
        mensaje = str(error)
    except (ValueError, TypeError, AttributeError, InvalidOperation):
        mensaje = "Ficha de oferta no válida. Comprueba la salida de --detalle ID."
    print(json.dumps({"error": mensaje}, ensure_ascii=False), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

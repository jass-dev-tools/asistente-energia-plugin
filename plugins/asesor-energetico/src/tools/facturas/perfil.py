"""Perfil de una factura doméstica. Los datos ausentes se conservan como None."""

import re
from datetime import date
from decimal import Decimal
from urllib.parse import parse_qsl, urlsplit


class ErrorFactura(ValueError):
    """Mensaje apto para devolver al usuario sin incluir la entrada."""


MODALIDADES = {
    "A": "PVPC",
    "B": "Indexada horaria",
    "C": "Indexada de precio único",
    "D": "Indexada por periodos",
    "E": "Tres precios por periodos",
    "F": "Precio único",
    "G": "Flexible",
    "H": "Plana",
    "0": "Precio fijo",
    "1": "Periodos distintos del peaje",
    "2": "Variable",
}
FRANJAS = ("punta", "llano", "valle")
UNIDADES = {
    "kwh": r"kwh",
    "kw": r"kw",
    "eur": r"eur|€",
    "energia": r"(?:eur|€)/kwh",
    "potencia": r"(?:eur|€)/kw(?:/|\s+)año",
}


def es_enlace_cnmc(url: str) -> bool:
    try:
        uri = urlsplit(url)
    except ValueError:
        return False
    return (
        uri.scheme == "https"
        and uri.netloc.lower() == "comparador.cnmc.gob.es"
        and uri.path.lower() in ("/comparador/qre", "/comparador/qre/")
    )


def parametros_qr(url: str) -> dict[str, str]:
    if not es_enlace_cnmc(url) or len(url) > 16384:
        raise ErrorFactura("Se necesita un enlace HTTPS del QR de electricidad de la CNMC.")
    datos = {}
    for clave, valor in parse_qsl(urlsplit(url).query, keep_blank_values=True):
        clave, valor = clave.lower(), valor.strip()
        if clave in ("cups", "iban", "dni", "total", "empresa") or not valor:
            continue
        if clave in datos and datos[clave] != valor:
            raise ErrorFactura("Hay valores contradictorios en el QR. Revisa el original.")
        datos[clave] = valor
    if datos.get("peaje", "18").upper() not in ("18", "2.0TD") or any(
        re.fullmatch(r"(?:cfp|cap|pp)[4-6]", k) for k in datos
    ):
        raise ErrorFactura("Este lector admite facturas domésticas 2.0TD de tres franjas.")
    return datos


def numero(texto: str, unidad: str) -> Decimal:
    patron = rf"(-?[0-9]{{1,9}}(?:[.,][0-9]{{1,8}})?)\s*(?:{UNIDADES[unidad]})?"
    m = re.fullmatch(patron, texto, re.IGNORECASE)
    if not m:
        raise ValueError
    valor = Decimal(m[1].replace(",", "."))
    if (unidad in ("kw", "kwh") and valor < 0) or (unidad == "potencia" and abs(valor) >= 100):
        raise ValueError
    return valor


def perfil(datos: dict[str, str], origen: str) -> dict:
    avisos = []

    def leer(clave, convertir):
        valor = datos.get(clave)
        if not valor or valor == "0000-00-00":
            return None
        try:
            return convertir(valor)
        except ValueError:
            avisos.append(f"Revisa el formato o la unidad de {clave}.")
            return None

    def codigo(clave, patron):
        def validar(valor):
            if not re.fullmatch(patron, valor.upper()):
                raise ValueError
            return valor.upper()

        return leer(clave, validar)

    def cantidad(clave, unidad):
        return leer(clave, lambda v: numero(v, unidad))

    def serie(prefijo, unidad, n):
        return {f"P{i}": cantidad(f"{prefijo}{i}", unidad) for i in range(1, n + 1)}

    def periodo(sufijo, etiqueta):
        inicio = leer("ini" + sufijo, date.fromisoformat)
        fin = leer("fin" + sufijo, date.fromisoformat)
        dias = None
        if inicio and fin:
            if fin > inicio:
                dias = (fin - inicio).days
            else:
                avisos.append(f"{etiqueta} con fechas incoherentes. Confirma el intervalo.")
        consumos = serie("c" + sufijo + "p", "kwh", 3)
        conocidos = [x for x in consumos.values() if x is not None]
        faltan = [nombre for nombre, x in zip(FRANJAS, consumos.values()) if x is None]
        suma = sum(conocidos) if conocidos else None
        if conocidos and dias is None and not (inicio and fin):
            avisos.append(f"{etiqueta} sin intervalo completo. Confirma las fechas.")
        if faltan:
            avisos.append(f"{etiqueta} sin datos de consumo de {', '.join(faltan)}.")
        return {
            "inicio": inicio,
            "fin": fin,
            "dias": dias,
            "kwh": consumos,
            "faltan": faltan,
            "subtotal_kwh": suma if faltan else None,
            "total_kwh": None if faltan else suma,
        }

    factura = periodo("f", "Factura")
    historico = periodo("a", "Histórico")
    if historico["dias"] and historico["dias"] not in (365, 366):
        avisos.append("El histórico cubre el intervalo indicado. No lo extrapoles a un año.")
    factura.update(
        {
            "total_declarado_kwh": cantidad("total", "kwh"),
            "emision": leer("ffact", date.fromisoformat),
            "tipo": codigo("tf", "[ANRCG]"),
            "importe_eur": cantidad("imp", "eur"),
            "servicios_eur": cantidad("impsa", "eur"),
            "energia_eur": cantidad("impener", "eur"),
            "potencia_eur": cantidad("imppot", "eur"),
            "excedentes_eur": cantidad("exc", "eur"),
            "descuento_bono_social_eur": cantidad("dtobs", "eur"),
        }
    )
    if factura["tipo"] not in (None, "N") or datos.get("reg") == "1":
        avisos.append("Factura especial. Comprueba qué periodos o facturas corrige.")
    tc = codigo("tc", r"[A-H][01]|[012]")
    contrato = {
        "codigo_postal": codigo("cp", r"[0-9]{5}"),
        "comercializadora_nombre": None,
        "comercializadora_codigo": codigo("com", r"R2-[A-Z0-9]{3,4}"),
        "peaje": "2.0TD" if "peaje" in datos else None,
        "tc": tc,
        "modalidad": MODALIDADES[tc[0]] if tc else None,
        "cuota_fija": tc[1] == "1" if tc and len(tc) == 2 else None,
        "bono_social_codigo": codigo("bs", "[012]"),
        "fin_contrato": leer("fincontrato", date.fromisoformat),
        "fin_penalizacion": leer("finpen", date.fromisoformat),
        "potencia_kw": serie("pp", "kw", 2),
        "maxima_kw": serie("pmaxp", "kw", 2),
        "periodo_maximas": "ultimo_anio" if "pmaxp1" in datos or "pmaxp2" in datos else None,
        "precio_potencia_eur_kw_anio": serie("prp", "potencia", 2),
        "precio_energia_eur_kwh": serie("pre", "energia", 3),
    }
    if None in contrato["potencia_kw"].values():
        avisos.append("Falta potencia contratada. Comprueba P1 y P2 antes de simular.")
    if not any(
        x is not None
        for x in (
            *factura["kwh"].values(),
            *historico["kwh"].values(),
            factura["importe_eur"],
            *contrato["potencia_kw"].values(),
            factura["total_declarado_kwh"],
        )
    ):
        raise ErrorFactura(
            "Sin mediciones o importe legibles. Facilita el QR o la factura original."
        )
    return {
        "origen": origen,
        "contrato": contrato,
        "factura": factura,
        "historico": historico,
        "avisos": avisos,
    }

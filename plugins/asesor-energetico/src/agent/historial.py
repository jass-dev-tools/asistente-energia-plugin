"""Cobertura y consumo de las lecturas facturadas de un único suministro."""

import itertools
from decimal import Decimal

from src.tools.facturas.perfil import ErrorFactura
from src.tools.simulador.autoconsumo import FRANJAS, ErrorSolar, fecha, sumar_meses
from src.tools.simulador.comparar_tarifas import (
    ErrorComparacion,
    consumo_facturado,
    importes_facturados,
)


def resumen(filas):
    dias = sum(f["dias"] for f in filas)
    kwh = {p: sum(f["kwh"][p] for f in filas) for p in FRANJAS}
    total = sum(kwh.values())
    medias = [f["total_kwh"] / f["dias"] for f in filas]
    mayor, menor = max(medias), min(medias)
    return {
        "inicio": filas[0]["inicio"],
        "fin": filas[-1]["fin"],
        "dias": dias,
        "kwh": kwh,
        "total_kwh": total,
        "kwh_dia": media(total, dias),
        "mayor_consumo_diario": [f["documento"] for f, m in zip(filas, medias) if m == mayor],
        "menor_consumo_diario": [f["documento"] for f, m in zip(filas, medias) if m == menor],
        **importes_facturados(filas),
    }


def media(total, dias):
    return (total / dias).quantize(Decimal("0.001"))


def intervalo_factura(perfil):
    f, avisos = perfil["factura"], perfil["avisos"]
    if f.get("tipo") not in (None, "N") or any(
        a.startswith(("Factura especial", "Revisa el formato o la unidad de tf.")) for a in avisos
    ):
        raise ErrorFactura("Revisa el tipo de factura y las posibles regularizaciones.")
    if any(a.startswith(("Discrepancia en inif", "Discrepancia en finf")) for a in avisos):
        raise ErrorFactura("Confirma las fechas de lectura.")
    inicio, fin = fecha(f, "inicio"), fecha(f, "fin")
    dias = (fin - inicio).days
    if dias <= 0:
        raise ErrorFactura("Revisa el intervalo de lectura.")
    return inicio, fin


def lectura(perfil, indice, fuente):
    f, avisos = perfil["factura"], perfil["avisos"]
    inicio, fin = intervalo_factura(perfil)
    dias = (fin - inicio).days
    kwh = consumo_facturado(perfil, fuente)
    total = sum(kwh.values())
    importe = f["importe_eur"]
    if any(a.startswith("Discrepancia en imp.") for a in avisos):
        importe = None
    return {
        "documento": indice,
        "inicio": inicio,
        "fin": fin,
        "dias": dias,
        "kwh": kwh,
        "total_kwh": total,
        "kwh_dia": media(total, dias),
        "importe_eur": importe,
        "potencia_kw": perfil["contrato"]["potencia_kw"],
    }


def discrepancias_anuales(perfiles, anual):
    diferencias = []
    if anual is None:
        return diferencias
    for i, perfil in enumerate(perfiles, 1):
        anterior = perfil["historico"]
        if any(anterior[c] != anual[c] for c in ("inicio", "fin")):
            continue
        franjas = [
            p
            for p in FRANJAS
            if anterior["kwh"][p] is not None and anterior["kwh"][p] != anual["kwh"][p]
        ]
        if franjas:
            diferencias.append({"documento": i, "franjas": franjas})
    return diferencias


def consolidar(perfiles, suministro, fuente=None):
    """Los índices de documento son de base uno y remiten al orden de entrada."""
    if not perfiles:
        raise ErrorFactura("Faltan facturas para calcular el historial.")
    codigos = {p["contrato"].get("codigo_postal") for p in perfiles if p}
    if suministro == "distintos" or len(codigos - {None}) > 1:
        raise ErrorFactura("Hay datos de suministros distintos. Separa las facturas.")
    if suministro not in ("coinciden", "confirmado"):
        raise ErrorFactura("Confirma que todas las facturas son del mismo suministro.")
    filas, copias, huecos = [], [], []
    for i, perfil in enumerate(perfiles, 1):
        if perfil is None:
            raise ErrorFactura(f"Documento {i} ilegible. Revisa el archivo antes de sumar.")
        try:
            fila = lectura(perfil, i, fuente)
        except (ErrorFactura, ErrorComparacion, ErrorSolar) as error:
            raise ErrorFactura(f"Documento {i}. {error}") from None
        filas.append(fila)

    ordenadas = []
    for fila in sorted(filas, key=lambda f: f["inicio"]):
        if ordenadas:
            anterior = ordenadas[-1]
            a, b = anterior["documento"], fila["documento"]
            if perfiles[a - 1] == perfiles[b - 1]:
                copias.append({"documento": b, "copia_de": a})
                continue
            dias = (fila["inicio"] - anterior["fin"]).days
            if dias < 0:
                raise ErrorFactura(f"Los documentos {a} y {b} se solapan. Revisa las lecturas.")
            if dias:
                huecos.append({"inicio": anterior["fin"], "fin": fila["inicio"], "dias": dias})
        ordenadas.append(fila)

    # Una ventana anual solo puede empezar y terminar en lecturas reales.
    anual = None
    fin = ordenadas[-1]["fin"]
    for i, fila in enumerate(ordenadas):
        inicio = fila["inicio"]
        if (fin - inicio).days in (365, 366) and sumar_meses(inicio, 12) == fin:
            if not huecos or huecos[-1]["fin"] <= inicio:
                anual = resumen(ordenadas[i:])
            break
    return {
        "suministro": suministro,
        "periodos": ordenadas,
        "duplicados": copias,
        "huecos": huecos,
        "observado": resumen(ordenadas),
        "ultimos_doce_meses": anual,
        "discrepancias_anuales": discrepancias_anuales(perfiles, anual),
        "cambios_potencia": [
            b["inicio"]
            for a, b in itertools.pairwise(ordenadas)
            if a["potencia_kw"] != b["potencia_kw"]
            and None not in (*a["potencia_kw"].values(), *b["potencia_kw"].values())
        ],
    }

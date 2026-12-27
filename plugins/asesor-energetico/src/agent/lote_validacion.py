"""Elegir documentos efectivos sin sumar copias ni facturar dos veces una corrección."""

from calendar import monthrange
from collections import defaultdict
from decimal import Decimal
from filecmp import cmp

from src.tools.facturas.perfil import ErrorFactura
from src.tools.simulador.autoconsumo import FRANJAS
from src.tools.simulador.validacion import comprobar_anulacion, contrastar_kwh

from .conciliacion import conciliar, leer_facturas


def _resolver(grupo):
    if len(grupo) == 1 and not ({"abono", "rectifica"} & grupo[0][1].keys()):
        return grupo[0]
    originales = [p for p in grupo if not ({"abono", "rectifica"} & p[1].keys())]
    abonos = [p for p in grupo if "abono" in p[1]]
    correcciones = [p for p in grupo if "rectifica" in p[1]]
    if len(grupo) != 3 or not len(originales) == len(abonos) == len(correcciones) == 1:
        raise ErrorFactura("Revisa los solapamientos, abonos y rectificativas.")
    original, rel = originales[0]
    abono, ra = abonos[0]
    nueva, rn = correcciones[0]
    empresas = {p["contrato"].get("comercializadora_codigo") for p, _ in grupo}
    if (
        len(empresas) != 1
        or not all(empresas)
        or any("id" not in r for _, r in grupo)
        or len({r["id"] for _, r in grupo}) != 3
        or not ra["abono"] == rn["rectifica"] == rel["id"]
        or any(
            p["origen"] != "qr_o_enlace"
            or any(
                "OCR" in a
                or a.startswith(
                    ("Discrepancia en imp.", "Discrepancia en inif", "Discrepancia en finf")
                )
                for a in p["avisos"]
            )
            for p, _ in grupo
        )
    ):
        raise ErrorFactura("No se acredita la sustitución de la factura original.")
    comprobar_anulacion(original["factura"], abono["factura"], nueva["factura"])
    # Solo el perfil de cálculo representa la factura neta. El original sigue siendo R.
    return {
        **nueva,
        "factura": {**nueva["factura"], "tipo": "N", "rectificada": True},
        "avisos": [a for a in nueva["avisos"] if not a.startswith("Factura especial.")],
    }, rn


def _verificar_total(perfil, cotejo):
    f = perfil["factura"]
    total = f.get("total_declarado_kwh")
    franjas = f.get("detalle_impreso", {}).get("energia", {})
    if total is None or set(franjas) != set(FRANJAS):
        return
    suma = sum(x["kwh"] for x in franjas.values())
    if total == suma:
        return
    medido = cotejo["consumo"]["datadis_kwh"]
    if (
        abs(suma - total) != Decimal("0.01")
        or medido is None
        or contrastar_kwh(total, medido, medido)["estado"]
        not in ("coincide", "compatible_con_redondeo")
    ):
        raise ErrorFactura("No se ha podido validar el total impreso frente a Datadis.")
    # El simulador utiliza la curva íntegra. Conservar ambas cantidades en el cotejo.
    f["diferencia_franjas_kwh"] = suma - total


def preparar_lote(rutas):
    rutas = list(rutas)
    relaciones = []
    perfiles, estado, refs, motivo = leer_facturas(rutas, relaciones=relaciones)
    if motivo or estado != "coinciden" or not refs or not perfiles or None in perfiles:
        raise ErrorFactura("Se necesitan facturas legibles vinculadas a un único suministro.")
    grupos = defaultdict(list)
    vistos = {}
    copias = []
    for ruta, p, rel in zip(rutas, perfiles, relaciones, strict=True):
        f = p["factura"]
        if "id" in rel:
            if rel["id"] in vistos:
                previa = vistos[rel["id"]]
                if previa == ruta or not cmp(previa, ruta, shallow=False):
                    raise ErrorFactura("Hay solapamientos o números de factura repetidos.")
                copias.append(f["fin"])
                continue
            vistos[rel["id"]] = ruta
        grupos[(f["inicio"], f["fin"])].append((p, rel))
    completas, parciales = {}, {}
    for grupo in grupos.values():
        p, rel = _resolver(grupo)
        cotejo = conciliar(p, refs)
        _verificar_total(p, cotejo)
        inicio, fin = cotejo["desde"], cotejo["hasta"]
        mes = fin.isoformat()[:7]
        if mes in completas or mes in parciales or inicio.isoformat()[:7] != mes:
            raise ErrorFactura("Revisa los solapamientos y los intervalos entre meses.")
        f = p["factura"]
        if rel.get("cargo") and rel["cargo"] >= fin and rel["cargo"].year == fin.year:
            f["fecha_cargo"] = rel["cargo"]
        if inicio.day == 1 and fin.day == monthrange(fin.year, fin.month)[1]:
            completas[mes] = p
        else:
            parciales[mes] = p
    return completas, refs, parciales, copias

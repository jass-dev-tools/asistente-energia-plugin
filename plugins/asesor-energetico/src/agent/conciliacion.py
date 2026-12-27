"""Contraste local de energía facturada y medidas horarias del mismo suministro."""

from datetime import date, timedelta

from src.tools.datadis import ErrorDatadis, cache, historial, llavero
from src.tools.facturas.documentos import leer_lote
from src.tools.facturas.perfil import ErrorFactura
from src.tools.simulador.autoconsumo import FRANJAS, ErrorSolar
from src.tools.simulador.comparar_tarifas import ErrorComparacion, consumo_facturado
from src.tools.simulador.validacion import contrastar_kwh

from .historial import intervalo_factura


def referencias_locales(codigo):
    """Comparar en memoria las representaciones corta y terminada en 0F."""
    espacio = llavero.leer()[2]
    variantes = {codigo}
    if len(codigo) == 20:
        variantes.add(codigo + "0F")
    return {cache.referencia(espacio, v) for v in variantes}


def leer_facturas(rutas, *, relaciones=None):
    referencias = set()
    motivo = None

    def vincular(codigo):
        nonlocal motivo
        try:
            referencias.update(referencias_locales(codigo))
        except ErrorDatadis as error:
            motivo = str(error)

    perfiles, suministro = leer_lote(rutas, al_identificar=vincular, relaciones=relaciones)
    if suministro == "distintos":
        motivo = "Hay suministros distintos. Separa las facturas antes de conciliar."
    return perfiles, suministro, referencias, motivo


def _consumo(perfil, fuente):
    factura = perfil["factura"]
    impreso = factura.get("detalle_impreso", {}).get("energia", {})
    total = factura.get("total_declarado_kwh")
    if fuente is None and total is not None:
        if set(impreso) == set(FRANJAS) and sum(f["kwh"] for f in impreso.values()) == total:
            fuente = "impreso"
        elif (
            not impreso and factura["total_kwh"] is None and (factura["subtotal_kwh"] or 0) <= total
        ):
            return total, "total_declarado"
    return sum(consumo_facturado(perfil, fuente).values()), fuente or "perfil"


def conciliar(perfil, referencias, fuente=None):
    """Un resultado por factura, sin acumular periodos ni modificar el perfil."""
    if not referencias:
        raise ErrorFactura("Falta identificar el suministro de la factura para cotejarlo.")
    if perfil["origen"] not in ("qr_o_enlace", "enlace") or any(
        "OCR" in a for a in perfil["avisos"]
    ):
        raise ErrorFactura("Confirma el intervalo y las lecturas del documento sin QR o con OCR.")
    if any(a.startswith(("Hay ajustes de consumo", "Hay varias líneas")) for a in perfil["avisos"]):
        raise ErrorFactura("Revisa las líneas de ajuste o repetidas antes de conciliar.")
    inicial, fin = intervalo_factura(perfil)
    inicio = inicial + timedelta(days=1)
    if fin == date.max:
        raise ErrorFactura("Revisa las fechas de la factura antes de conciliar.")
    cobertura = historial.intervalo(referencias, inicio, fin)
    razon = None
    try:
        facturado, origen = _consumo(perfil, fuente)
    except ErrorComparacion as error:
        facturado, origen, razon = None, None, str(error)
    lineas = perfil["factura"].get("detalle_impreso", {}).get("excedentes", {})
    compensado = sum(f["kwh"] for f in lineas.values()) if set(lineas) == set(FRANJAS) else None
    consumo = contrastar_kwh(
        facturado, cobertura.pop("consumo_kwh"), cobertura.pop("subtotal_kwh"), razon
    )
    excedentes = contrastar_kwh(
        compensado,
        cobertura.pop("excedentes_kwh"),
        cobertura.pop("subtotal_excedentes_kwh"),
        "Faltan los kWh compensados de las tres franjas." if compensado is None else None,
    )
    return {
        "desde": inicio,
        "hasta": fin,
        "suministro": "verificado",
        "fuente_consumo": origen,
        "cobertura": cobertura,
        "provisional": bool(cobertura["horas_estimadas"] or cobertura["horas_metodo_desconocido"]),
        "consumo": consumo,
        "excedentes": excedentes,
    }


def incorporar(salida, perfil, referencias, fuente, motivo):
    if perfil is None:
        return
    try:
        if motivo:
            raise ErrorFactura(motivo)
        salida["conciliacion"] = conciliar(perfil, referencias, fuente)
    except (ErrorDatadis, ErrorFactura, ErrorSolar) as error:
        salida["pendientes"]["conciliacion"] = str(error)

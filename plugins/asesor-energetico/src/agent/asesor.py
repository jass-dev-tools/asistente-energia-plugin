"""Coordina la revisión local de un suministro y las consultas solicitadas a la CNMC."""

import argparse
import json
import logging
import sys
import warnings
from decimal import Decimal, DecimalException
from pathlib import Path

from src.tools.cnmc.analizar_oferta import analizar as analizar_oferta
from src.tools.cnmc.cliente import consultar
from src.tools.cnmc.consulta import ErrorConsulta, preparar
from src.tools.facturas.documentos import analizar_archivo, leer_lote
from src.tools.facturas.perfil import ErrorFactura
from src.tools.simulador import autoconsumo, optimizar_potencia
from src.tools.simulador.comparar_tarifas import (
    ErrorComparacion,
    comparar,
    preparar_perfil,
)

from . import conciliacion
from .historial import consolidar
from .recomendar import recomendar

ERRORES = (
    ErrorFactura,
    ErrorConsulta,
    ErrorComparacion,
    autoconsumo.ErrorSolar,
    optimizar_potencia.ErrorPotencia,
)
ERRORES_FORMATO = (ValueError, TypeError, KeyError, AttributeError, DecimalException, OverflowError)
CAMPOS_CONSUMO = ("inicio", "fin", "dias", "kwh", "total_kwh", "subtotal_kwh", "faltan")
COMPLETABLES = {"alquiler_eur", "iee_pct", "iva_pct", "minimo_iee_eur_mwh", "excedentes_kwh"}


def seleccionar(datos, campos):
    return {k: datos[k] for k in campos if k in datos}


def decidir(datos):
    if "periodos" in datos:
        comparacion = comparar(datos)
        return {"comparacion": comparacion, "recomendacion": recomendar(comparacion)}
    return {"recomendacion": recomendar(datos)}


def completar_periodo(periodo, completar, factura, autoconsumo_declarado):
    """Solo completar huecos. Nunca sustituir lecturas o importes de la factura."""
    periodo = periodo.copy()
    if not isinstance(completar, dict) or completar.keys() - COMPLETABLES:
        raise ErrorComparacion("Revisa los campos que se pueden completar en el periodo.")
    for campo in completar:
        valor = autoconsumo.numero(completar, campo)
        if periodo[campo] is not None and autoconsumo.numero(periodo, campo) != valor:
            raise ErrorComparacion(f"El dato {campo} contradice el documento.")
        periodo[campo] = valor
    vertidos = periodo["excedentes_kwh"]
    filas = factura.get("detalle_impreso", {}).get("excedentes", {})
    if autoconsumo_declarado is False:
        if filas or factura.get("excedentes_eur") or vertidos:
            raise ErrorComparacion(
                "Hay indicios de excedentes. Confirma la modalidad de autoconsumo."
            )
        periodo["excedentes_kwh"] = 0
    elif vertidos is not None:
        conocidos = sum(autoconsumo.numero(fila, "kwh") for fila in filas.values())
        if vertidos < conocidos or (not vertidos and factura.get("excedentes_eur")):
            raise ErrorComparacion("Los vertidos indicados contradicen el detalle de la factura.")
    faltan = sorted(k for k in COMPLETABLES if periodo[k] is None)
    if faltan:
        raise ErrorComparacion("Falta confirmar " + ", ".join(faltan) + " para este periodo.")
    return periodo


def contrastar(borradores, condiciones, facturas, autoconsumo_declarado):
    if not isinstance(condiciones, dict):
        raise ErrorComparacion("Facilita las condiciones revisadas en un objeto JSON.")
    periodos = []
    varios = len(borradores) > 1
    campos = condiciones.get("completar", {})
    if varios:
        finales = {b["periodos"][0]["fin"] for b in borradores}
        if not isinstance(campos, dict) or campos.keys() - finales:
            raise ErrorComparacion("Agrupa los datos que faltan por fecha final de cada factura.")
    for borrador, factura in zip(borradores, facturas, strict=True):
        periodo = borrador["periodos"][0]
        completar = campos.get(periodo["fin"], {}) if varios else campos
        try:
            periodos.append(completar_periodo(periodo, completar, factura, autoconsumo_declarado))
        except ERRORES as error:
            raise ErrorComparacion(f"Periodo hasta {periodo['fin']}. {error}") from None
    actual = borradores[0]["actual"]
    if varios:
        pagos = [b["actual"] for b in borradores]
        actual = {"nombre": "Facturas pagadas", "facturas": pagos} if all(pagos) else None
    return decidir(
        {
            "periodos": periodos,
            "actual": actual,
            "ofertas": condiciones.get("ofertas"),
            "sin_permanencia": condiciones.get("sin_permanencia", False),
            "objetivo": "periodo",
        }
    )


def asesorar(
    datos,
    *,
    mercado="local",
    periodo="factura",
    fuente=None,
    detalle=None,
    autoconsumo_declarado=None,
    condiciones=None,
):
    """El acceso a la red depende solo del argumento externo, nunca del documento."""
    if mercado not in ("local", "preparar", "consultar") or (
        detalle is not None and mercado != "consultar"
    ):
        raise ErrorConsulta("Para consultar una ficha se requiere --consultar.")
    if not isinstance(datos, dict):
        raise ErrorComparacion("Se necesita un objeto JSON del proyecto.")
    if "factura" not in datos:
        if mercado != "local" or condiciones is not None:
            raise ErrorConsulta("Se necesita el perfil de una factura para esta operación.")
        if "oferta" in datos and "detalle" in datos:
            return {"ficha": analizar_oferta(datos)}
        if "periodos" in datos and "ofertas" not in datos and "actual" not in datos:
            return {"autoconsumo": autoconsumo.analizar(datos)}
        if "contrato" in datos:
            return {"potencia": optimizar_potencia.analizar(datos)}
        return decidir(datos)

    factura = datos["factura"]
    contrato = datos["contrato"]
    resumen = seleccionar(
        factura, (*CAMPOS_CONSUMO, "importe_eur", "total_declarado_kwh", "excedentes_eur")
    )
    salida = {
        "factura": resumen,
        "historico": seleccionar(datos.get("historico", {}), CAMPOS_CONSUMO),
        "contrato": seleccionar(
            contrato,
            ("comercializadora_nombre", "peaje", "potencia_kw", "fin_contrato", "fin_penalizacion"),
        ),
        "avisos": list(datos.get("avisos", [])),
        "pendientes": {},
        "mercado": {"estado": "sin_consulta"},
    }
    pendientes = salida["pendientes"]
    try:
        salida["potencia"] = optimizar_potencia.analizar(datos)
    except ERRORES as error:
        pendientes["potencia"] = str(error)

    indicios = bool(
        factura.get("detalle_impreso", {}).get("excedentes") or factura.get("excedentes_eur")
    )
    solar = indicios or autoconsumo_declarado is True
    if solar:
        try:
            salida["autoconsumo"] = autoconsumo.revisar_factura(datos)
        except ERRORES as error:
            pendientes["autoconsumo"] = str(error)
    try:
        borrador = preparar_perfil(datos, fuente)
        salida["periodo_facturado"] = borrador["periodos"][0]
        if condiciones is not None:
            salida.update(contrastar([borrador], condiciones, [factura], autoconsumo_declarado))
    except ERRORES as error:
        pendientes["comparacion"] = str(error)

    revisar_mercado(
        salida, datos, mercado, periodo, fuente, detalle, indicios, autoconsumo_declarado
    )
    return salida


def revisar_mercado(
    salida, datos, mercado, periodo, fuente, detalle, indicios, autoconsumo_declarado
):
    pendientes = salida["pendientes"]
    if mercado != "local":
        try:
            if mercado not in ("preparar", "consultar"):
                raise ErrorConsulta("Revisa el modo de consulta.")
            if indicios and autoconsumo_declarado is False:
                raise ErrorConsulta(
                    "Hay indicios de excedentes. Confirma la modalidad de autoconsumo."
                )
            params, perfil = preparar(datos, periodo, autoconsumo_declarado, fuente)
            if datos.get("origen") == "facturas_consolidadas":
                perfil["fuente_consumo"] = "facturas_consolidadas"
            if mercado == "preparar":
                salida["mercado"] = {"estado": "preparada_sin_envio", "perfil": perfil}
            else:
                resultado = consultar(params, perfil, detalle)
                salida["mercado"] = {"estado": "consultada", **resultado}
                if detalle is not None:
                    salida["ficha"] = analizar_oferta(resultado)
        except ErrorConsulta as error:
            pendientes["mercado"] = str(error)
            salida["mercado"] = {"estado": "error"}
        except ERRORES_FORMATO:
            pendientes["mercado"] = "No se pudo interpretar el perfil o la respuesta de la CNMC."
            salida["mercado"] = {"estado": "error"}


def asesorar_varias(
    perfiles,
    suministro,
    *,
    mercado="local",
    periodo="anual",
    fuente=None,
    detalle=None,
    autoconsumo_declarado=None,
    condiciones=None,
):
    """Conservar la revisión de cada documento aunque el conjunto no sea comparable."""
    documentos = [
        asesorar(p, fuente=fuente, autoconsumo_declarado=autoconsumo_declarado)
        if p
        else {"error": "No se pudo leer el documento."}
        for p in perfiles
    ]
    pendientes = {}
    salida = {
        "documentos": documentos,
        "pendientes": pendientes,
        "mercado": {"estado": "sin_consulta"},
    }
    try:
        historial = consolidar(perfiles, suministro, fuente)
    except ErrorFactura as error:
        pendientes["historial"] = str(error)
        return salida
    salida["historial"] = historial
    if historial["discrepancias_anuales"] and fuente is None:
        pendientes["historico"] = (
            "El histórico del QR y las facturas difieren para las mismas fechas. "
            "Revisa las franjas y confirma la fuente antes de consultar."
        )
    orden = [f["documento"] - 1 for f in historial["periodos"]]
    if condiciones is not None:
        try:
            if historial["huecos"]:
                raise ErrorComparacion("Faltan periodos intermedios para comparar el conjunto.")
            borradores = [preparar_perfil(perfiles[i], fuente) for i in orden]
            facturas = [perfiles[i]["factura"] for i in orden]
            salida.update(contrastar(borradores, condiciones, facturas, autoconsumo_declarado))
        except ERRORES as error:
            pendientes["comparacion"] = str(error)
    if mercado != "local":
        anual = historial["ultimos_doce_meses"]
        if "historico" in pendientes:
            pendientes["mercado"] = "La consulta anual queda pendiente de confirmar el consumo."
            return salida
        if periodo != "anual" or anual is None:
            pendientes["mercado"] = (
                "Para varias facturas se necesitan doce meses consecutivos y --periodo anual."
            )
            return salida
        ultimo = perfiles[orden[-1]]
        datos = {**ultimo, "historico": anual, "origen": "facturas_consolidadas"}
        indicios = any(
            "autoconsumo" in documentos[i] or "autoconsumo" in documentos[i]["pendientes"]
            for i in orden
            if perfiles[i]["factura"]["fin"] > anual["inicio"]
        )
        if indicios and autoconsumo_declarado is None:
            autoconsumo_declarado = True
        revisar_mercado(
            salida, datos, mercado, periodo, None, detalle, indicios, autoconsumo_declarado
        )
    return salida


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--factura",
        type=Path,
        nargs="+",
        action="extend",
        help="Uno o varios documentos locales. Sin esta opción se lee JSON por stdin.",
    )
    parser.add_argument(
        "--conciliar-datadis",
        action="store_true",
        help="Contrastar los kWh de cada factura con el histórico local de Datadis.",
    )
    parser.add_argument(
        "--mismo-suministro",
        action="store_true",
        help="La persona confirma un único suministro para todas las facturas.",
    )
    parser.add_argument(
        "--con-ofertas",
        action="store_true",
        help="Leer condiciones revisadas por stdin junto con --factura.",
    )
    grupo = parser.add_mutually_exclusive_group()
    grupo.add_argument("--preparar", action="store_true", help="Preparar sin enviar a la CNMC.")
    grupo.add_argument("--consultar", action="store_true", help="Consultar ofertas en la CNMC.")
    parser.add_argument("--periodo", choices=("factura", "anual"))
    parser.add_argument("--fuente", choices=("perfil", "impreso"))
    parser.add_argument("--autoconsumo", choices=("si", "no"))
    parser.add_argument("--detalle", type=int)
    args = parser.parse_args()
    if args.conciliar_datadis and not args.factura:
        parser.error("--conciliar-datadis requiere --factura")
    if args.con_ofertas and not args.factura:
        parser.error("--con-ofertas requiere --factura")
    if args.detalle is not None and not args.consultar:
        parser.error("--detalle requiere --consultar")
    mercado = "consultar" if args.consultar else "preparar" if args.preparar else "local"
    logging.disable(logging.CRITICAL)
    warnings.simplefilter("ignore")
    try:
        condiciones = json.load(sys.stdin, parse_float=Decimal) if args.con_ofertas else None
        if args.con_ofertas and condiciones is None:
            raise ErrorComparacion("Facilita las condiciones revisadas en un objeto JSON.")
        varias = args.factura and len(args.factura) > 1
        opciones = {
            "mercado": mercado,
            "periodo": args.periodo or ("anual" if varias else "factura"),
            "fuente": args.fuente,
            "detalle": args.detalle,
            "autoconsumo_declarado": {"si": True, "no": False}.get(args.autoconsumo),
            "condiciones": condiciones,
        }
        if args.conciliar_datadis:
            perfiles, suministro, referencias, motivo = conciliacion.leer_facturas(args.factura)
        elif varias:
            perfiles, suministro = leer_lote(args.factura)
        if varias:
            if args.mismo_suministro and suministro == "sin_verificar":
                suministro = "confirmado"
            salida = asesorar_varias(perfiles, suministro, **opciones)
        else:
            if args.conciliar_datadis:
                datos = perfiles[0]
                if datos is None:
                    raise ErrorFactura("No se pudo leer la factura para conciliar.")
            elif args.factura:
                datos = analizar_archivo(args.factura[0])
            else:
                datos = json.load(sys.stdin, parse_float=Decimal)
            salida = asesorar(datos, **opciones)
        if args.conciliar_datadis:
            documentos = salida["documentos"] if varias else [salida]
            for documento, perfil in zip(documentos, perfiles, strict=True):
                conciliacion.incorporar(documento, perfil, referencias, args.fuente, motivo)
        print(json.dumps(salida, ensure_ascii=False, indent=2, default=str, allow_nan=False))
        return 0
    except ERRORES as error:
        mensaje = str(error)
    except ERRORES_FORMATO:
        mensaje = "Revisa el formato y los datos de entrada del asesor."
    except Exception:  # noqa: BLE001
        # Los decodificadores pueden incluir el nombre del archivo o datos privados.
        mensaje = "No se pudo procesar el documento o la respuesta del servicio."
    print(json.dumps({"error": mensaje}, ensure_ascii=False), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

"""Crear un informe histórico local de un único suministro."""

import argparse
import json
import sys
from calendar import monthrange
from datetime import date
from decimal import Decimal, DecimalException
from pathlib import Path

from src.tools import esios
from src.tools.datadis import ErrorDatadis
from src.tools.facturas.perfil import ErrorFactura
from src.tools.informes import ErrorInforme, publicar
from src.tools.simulador import optimizar_potencia
from src.tools.simulador.autoconsumo import ErrorSolar
from src.tools.simulador.comparar_tarifas import ErrorComparacion
from src.tools.simulador.periodos_2_0td import TERRITORIOS
from src.tools.simulador.resumen_informe import balance_facturas, contraste

from .lote_validacion import preparar_lote
from .perfil_consumo import analizar
from .recomendar import recomendar
from .simulacion_datadis import simular
from .validacion_pvpc import validar_perfil


def _consumo(perfil):
    if perfil.get("pendiente"):
        raise ErrorInforme("Selecciona un suministro local antes de generar el informe.")
    if not perfil.get("consumo_red"):
        raise ErrorInforme("Falta al menos un mes completo de consumo de red.")
    grupos = {}
    for clave in ("consumo_red", "vertidos"):
        serie = perfil[clave]
        if serie:
            grupos[clave] = {
                **serie["todos"],
                "meses": serie["meses"],
                "franjas": serie["periodos_2_0td"],
            }
    campos = (
        "mes",
        "consumo_kwh",
        "excedentes_kwh",
        "horas_estimadas",
        "horas_metodo_desconocido",
        "horas_esperadas",
        "horas_faltantes",
    )
    return {
        "meses": [{k: m[k] for k in campos} for m in perfil["meses"]],
        "ausentes": perfil["meses_sin_datos"],
        "coincidencias": perfil["coincidencias"],
        "grupos": grupos,
    }


def _mercado(perfil, datos, consultar_pvpc, luzfija):
    r = simular(perfil, datos, consultar_pvpc=consultar_pvpc, luzfija=luzfija)
    decision = recomendar(r)
    # No publicar nombres libres de una oferta, ni motivos que puedan contener datos externos.
    orden = [x.get("nombre") for x in datos.get("ofertas", []) if isinstance(x, dict)]
    orden.extend(x["nombre"] for x in r["comparables"] if x["nombre"] not in orden)
    filas = []
    for fila in decision["alternativas"]:
        oferta = next(x for x in r["comparables"] if x["nombre"] == fila["nombre"])
        modalidad = oferta.get("horaria", {}).get("modalidad")
        tipo = {"pvpc": "PVPC", "indexada": "Indexada"}.get(modalidad, "Libre")
        filas.append(
            (
                f"{tipo} · {orden.index(fila['nombre']) + 1}",
                fila["total_eur"],
                fila["cambio_eur"],
                fila.get("ahorro_eur"),
                fila.get("ahorro_recurrente_eur"),
            )
        )
    actual = decision["actual"]
    return {
        "actual": actual["total_eur"] if actual else None,
        "filas": filas,
        "pendientes": len(decision["pendientes"]),
        "excluidas": len(decision["excluidas"]),
        "hipotesis": len(r.get("escenarios_hipoteticos", [])),
        "cnmc": bool(datos.get("fichas_cnmc")),
        "compensacion": (
            r["actual"].get("desglose_eur", {}).get("compensacion_eur") if actual else None
        ),
    }


def preparar(
    desde,
    hasta,
    territorio,
    *,
    suministro=None,
    facturas=(),
    condiciones=None,
    horaria=None,
    consultar_pvpc=False,
    luzfija=False,
    referencia=None,
    dias=None,
    devengos=None,
):
    if facturas and (suministro or condiciones is not None):
        raise ErrorInforme("La validación obtiene el suministro y las condiciones de las facturas.")
    if not facturas and (horaria is not None or referencia or dias is not None or devengos):
        raise ErrorInforme("Se necesitan facturas para validar la referencia y el devengo.")
    if luzfija and not consultar_pvpc or consultar_pvpc and horaria is not None:
        raise ErrorInforme("Elige una sola fuente de precios horarios.")
    if consultar_pvpc and not facturas and condiciones is None:
        raise ErrorInforme("Indica facturas o condiciones para simular el PVPC.")
    if facturas:
        documentos, suministro, parciales, copias = preparar_lote(facturas)
        if not documentos or any(not desde <= k <= hasta for k in parciales):
            raise ErrorInforme(
                "Se necesita una factura mensual y todas las parciales en el intervalo."
            )
    perfil = analizar(desde, hasta, suministro, territorio=territorio, con_lecturas=True)
    informe = {
        "desde": desde,
        "hasta": hasta,
        "territorio": territorio,
        "fecha": date.today(),
        "consumo": _consumo(perfil),
    }
    if facturas:
        # Una única consulta pública para el mes entero y el intervalo parcial.
        if parciales and consultar_pvpc:
            fin = date.fromisoformat(hasta + "-01")
            try:
                horaria = esios.consultar(
                    date.fromisoformat(desde + "-01"),
                    fin.replace(day=monthrange(fin.year, fin.month)[1]),
                    territorio,
                    con_vertidos=any(m["excedentes_kwh"] for m in perfil["meses"]),
                    luzfija=luzfija,
                )
            except esios.ErrorPrecios:
                horaria = None
        r = validar_perfil(
            documentos,
            perfil,
            territorio,
            referencia=referencia,
            devengos=devengos,
            dias=dias,
            horaria=horaria,
            consultar_pvpc=consultar_pvpc and not parciales,
            luzfija=luzfija,
        )
        opciones = r["escenarios_pvpc"]
        mes = max(documentos)
        try:
            potencia = optimizar_potencia.analizar(documentos[mes])["periodos"]
        except (optimizar_potencia.ErrorPotencia, ErrorSolar):
            potencia = None
        informe["validacion"] = {
            "meses": r["meses"],
            "cotejos": r["cotejos"],
            "copias": sorted(copias),
            "balance": balance_facturas(
                r, perfil, parciales, territorio, horaria, devengos or {}, dias
            ),
            "potencia": potencia,
            "mes_potencia": mes,
            "fija": r["fija"]["total_eur"],
            "dias": dias,
            "comparacion": contraste(r["fija"], opciones[0], r["meses"]) if opciones else None,
            "escenarios": [
                (o.get("saldo_negativo"), o["total_eur"], o["ahorro_eur"]) for o in opciones
            ],
            "negativos": [
                (p["fin"][:7], p["horario"]["valor_original_eur"])
                for p in opciones[0]["periodos"]
                if p["horario"].get("saldo_negativo")
            ]
            if opciones
            else [],
            "origen": ("ESIOS y LuzFija" if luzfija else "ESIOS")
            if consultar_pvpc
            else "Serie local aportada",
        }
    elif condiciones is not None:
        informe["mercado"] = _mercado(perfil, condiciones, consultar_pvpc, luzfija)
    return informe


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--desde", required=True, metavar="AAAA-MM")
    parser.add_argument("--hasta", required=True, metavar="AAAA-MM")
    parser.add_argument("--territorio", required=True, choices=TERRITORIOS)
    parser.add_argument("--suministro")
    parser.add_argument("--factura", nargs="+", type=Path, default=[])
    parser.add_argument("--referencia", metavar="AAAA-MM")
    parser.add_argument("--dias-hasta-devengo", type=int)
    parser.add_argument("--devengo", nargs=2, action="append", default=[])
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument(
        "--serie-local", action="store_true", help="Serie PVPC para facturas por stdin."
    )
    modo.add_argument(
        "--simular", action="store_true", help="Condiciones de comparación por stdin."
    )
    parser.add_argument("--consultar-pvpc", action="store_true")
    parser.add_argument("--excedentes-luzfija", action="store_true")
    informes = Path.home() / "Library" / "Application Support" / "asistente-energia" / "informes"
    parser.add_argument("--salida", type=Path, default=informes)
    parser.add_argument("--formato", choices=("ambos", "html", "pdf"), default="ambos")
    args = parser.parse_args()
    try:
        if len(dict(args.devengo)) != len(args.devengo):
            raise ErrorInforme("Hay varios devengos para el mismo mes.")
        datos = (
            json.load(sys.stdin, parse_float=Decimal) if args.simular or args.serie_local else {}
        )
        if not isinstance(datos, dict):
            raise ErrorInforme("La entrada debe ser un objeto JSON.")
        modelo = preparar(
            args.desde,
            args.hasta,
            args.territorio,
            suministro=args.suministro,
            facturas=args.factura,
            condiciones=datos if args.simular else None,
            horaria=datos if args.serie_local else None,
            consultar_pvpc=args.consultar_pvpc,
            luzfija=args.excedentes_luzfija,
            referencia=args.referencia,
            dias=args.dias_hasta_devengo,
            devengos=dict(args.devengo),
        )
        archivos = publicar(modelo, args.salida, args.formato)
        print("Generados " + " y ".join(p.name for p in archivos))
        return 0
    except ErrorInforme as error:
        mensaje = str(error)
    except (ErrorDatadis, ErrorFactura, ErrorComparacion, ErrorSolar):
        mensaje = (
            "Revisa la vinculación, la cobertura de meses completos y las condiciones del cálculo."
        )
    except (
        TypeError,
        KeyError,
        AttributeError,
        ValueError,
        DecimalException,
        OverflowError,
        OSError,
    ):
        mensaje = "Revisa el intervalo, los datos de entrada y la carpeta de salida."
    print(mensaje, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

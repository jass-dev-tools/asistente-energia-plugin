"""Validar meses naturales de una tarifa fija solar frente al PVPC doméstico en 2026."""

import argparse
import json
import sys
from calendar import monthrange
from datetime import date, timedelta
from decimal import DecimalException
from pathlib import Path

from src.tools.datadis import ErrorDatadis
from src.tools.facturas.perfil import ErrorFactura
from src.tools.simulador.autoconsumo import ErrorSolar
from src.tools.simulador.comparar_tarifas import ErrorComparacion
from src.tools.simulador.presupuestos import diferencia
from src.tools.simulador.validacion import condiciones_mes, cotejar_periodo

from .lote_validacion import preparar_lote
from .perfil_consumo import analizar
from .simulacion_datadis import simular


def _documentos(rutas):
    facturas, referencias, parciales, _ = preparar_lote(rutas)
    if parciales:
        raise ErrorFactura(
            "Usa el informe para separar las facturas parciales de los meses completos."
        )
    return facturas, referencias


def validar(
    rutas,
    desde,
    hasta,
    territorio,
    *,
    referencia=None,
    devengos=None,
    dias=None,
    consultar_pvpc=False,
    luzfija=False,
    horaria=None,
):
    """Solo extrapolar si se elige expresamente un mes de referencia."""
    documentos, referencias = _documentos(rutas)
    perfil = analizar(desde, hasta, referencias, territorio=territorio, con_lecturas=True)
    return validar_perfil(
        documentos,
        perfil,
        territorio,
        referencia=referencia,
        devengos=devengos,
        dias=dias,
        consultar_pvpc=consultar_pvpc,
        luzfija=luzfija,
        horaria=horaria,
    )


def validar_perfil(
    documentos,
    perfil,
    territorio,
    *,
    referencia=None,
    devengos=None,
    dias=None,
    consultar_pvpc=False,
    luzfija=False,
    horaria=None,
):
    """Simular sobre el mismo perfil ya vinculado a los documentos."""
    meses = {m["mes"]: m for m in perfil["meses"]}
    devengos = devengos or {}
    if not meses or perfil["meses_sin_datos"]:
        raise ErrorComparacion("Faltan meses de Datadis en el intervalo.")
    if documentos.keys() - meses.keys() or devengos.keys() - meses.keys():
        raise ErrorComparacion("Hay documentos o devengos fuera del intervalo.")
    if referencia is not None and referencia not in documentos:
        raise ErrorComparacion("Falta la factura del mes de referencia.")
    if dias is not None and not 0 <= dias <= 31:
        raise ErrorComparacion("Revisa los días hasta el devengo estimado.")
    fija, pvpc, parametros, cobertura = [], [], {}, {}
    for mes, datos in meses.items():
        origen = mes if mes in documentos else referencia
        if origen is None:
            raise ErrorComparacion(f"Falta factura de {mes}. Indica una referencia para estimar.")
        if mes in devengos:
            devengo = date.fromisoformat(devengos[mes])
        elif mes in documentos and documentos[mes]["factura"].get("fecha_cargo"):
            devengo = documentos[mes]["factura"]["fecha_cargo"]
        elif dias is not None:
            primero = date.fromisoformat(mes + "-01")
            devengo = primero.replace(day=monthrange(primero.year, primero.month)[1]) + timedelta(
                days=dias
            )
        else:
            raise ErrorComparacion(f"Falta la fecha de devengo de {mes}.")
        comunes, libre, regulada = condiciones_mes(mes, documentos[origen], devengo, territorio)
        parametros[mes] = comunes
        fija.append(libre)
        pvpc.append(regulada)
        cobertura[mes] = {
            "condiciones_de": origen,
            "precios_aplicados": {
                clave: libre[clave]
                for clave in ("energia_eur_kwh", "potencia", "precio_excedentes_eur_kwh")
            },
            "extrapoladas": origen != mes,
            "devengo": devengo,
            "cargo_como_estimacion": mes not in devengos
            and mes in documentos
            and bool(documentos[mes]["factura"].get("fecha_cargo")),
            "devengo_estimado": mes not in devengos,
            "horas_estimadas": datos["horas_estimadas"],
            "horas_metodo_desconocido": datos["horas_metodo_desconocido"],
        }
    escenario = {
        "por_mes": parametros,
        "actual": {"nombre": "Fija solar", "bateria": False, "condiciones": fija},
        "ofertas": [
            {
                "nombre": "PVPC",
                "apta": True,
                "bateria": False,
                "cambio_eur": 0,
                "condiciones": pvpc,
                "horaria": horaria if horaria is not None else {"modalidad": "pvpc"},
            }
        ],
    }
    resultado = simular(perfil, escenario, consultar_pvpc=consultar_pvpc, luzfija=luzfija)
    actual = resultado["actual"]
    if not actual:
        raise ErrorComparacion("No se pudo reconstruir la tarifa de referencia.")
    cotejos = {}
    for periodo in actual["periodos"]:
        mes = periodo["fin"][:7]
        if mes in documentos:
            cotejos[mes] = cotejar_periodo(
                documentos[mes]["factura"], periodo, meses[mes]["periodos_2_0td"], parametros[mes]
            )
    alternativas = resultado["comparables"] + resultado.get("escenarios_hipoteticos", [])
    for alternativa in alternativas:
        alternativa.update(diferencia(actual["total_eur"], alternativa["total_eur"]))
    return {
        "alcance": "Simulación histórica doméstica sin batería, descuentos ni costes de cambio.",
        "provisional": any(
            m["extrapoladas"]
            or m["devengo_estimado"]
            or m["horas_estimadas"]
            or m["horas_metodo_desconocido"]
            for m in cobertura.values()
        )
        or any(c["requiere_revision"] for c in cotejos.values())
        or bool(resultado["pendientes"]),
        "meses": cobertura,
        "cotejos": cotejos,
        "fija": actual,
        "escenarios_pvpc": alternativas,
        "pendientes": resultado["pendientes"],
        "perfil_datadis": resultado["perfil_datadis"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("facturas", nargs="+", type=Path)
    parser.add_argument("--desde", required=True)
    parser.add_argument("--hasta", required=True)
    parser.add_argument("--territorio", required=True, choices=("peninsula", "baleares"))
    parser.add_argument(
        "--referencia", metavar="AAAA-MM", help="Extrapolar esta factura a meses sin documento."
    )
    parser.add_argument(
        "--dias-hasta-devengo", type=int, help="Estimación desde el último día de consumo."
    )
    parser.add_argument("--devengo", nargs=2, action="append", metavar=("AAAA-MM", "AAAA-MM-DD"))
    origen = parser.add_mutually_exclusive_group(required=True)
    origen.add_argument("--consultar-pvpc", action="store_true")
    origen.add_argument(
        "--serie-local", action="store_true", help="Leer el objeto horaria de stdin."
    )
    parser.add_argument("--excedentes-luzfija", action="store_true")
    args = parser.parse_args()
    if args.excedentes_luzfija and not args.consultar_pvpc:
        parser.error("--excedentes-luzfija requiere --consultar-pvpc")
    try:
        devengos = dict(args.devengo or [])
        if len(devengos) != len(args.devengo or []):
            raise ErrorComparacion("Hay varios devengos para el mismo mes.")
        resultado = validar(
            args.facturas,
            args.desde,
            args.hasta,
            args.territorio,
            referencia=args.referencia,
            devengos=devengos,
            dias=args.dias_hasta_devengo,
            consultar_pvpc=args.consultar_pvpc,
            luzfija=args.excedentes_luzfija,
            horaria=json.load(sys.stdin) if args.serie_local else None,
        )
        print(json.dumps(resultado, ensure_ascii=False, default=str, indent=2, allow_nan=False))
        return 0
    except (ErrorFactura, ErrorDatadis, ErrorSolar, ErrorComparacion) as error:
        mensaje = str(error)
    except (ValueError, KeyError, TypeError, DecimalException, OverflowError):
        mensaje = "Revisa las fechas, los importes y la serie horaria."
    print(json.dumps({"error": mensaje}, ensure_ascii=False), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

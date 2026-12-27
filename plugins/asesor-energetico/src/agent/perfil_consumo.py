"""Perfil horario, estacional y anual del histórico local de Datadis."""

import argparse
import json
import sys
from collections import defaultdict
from datetime import date
from decimal import Decimal, DecimalException

from src.tools.cnmc.consulta import ErrorConsulta
from src.tools.datadis import ErrorDatadis, historial
from src.tools.simulador import periodos_2_0td as td
from src.tools.simulador.autoconsumo import ErrorSolar
from src.tools.simulador.comparar_tarifas import ErrorComparacion

from . import estacionalidad
from .ofertas_datadis import buscar, territorio_postal
from .recomendar import recomendar
from .simulacion_datadis import simular


def _media(total, n):
    return (total / n).quantize(Decimal("0.0001")) if n else None


def _horas(filas, campo):
    grupos = defaultdict(list)
    for fila in filas:
        # Datadis etiqueta cada hora por su cierre, de 1 a 24.
        grupos[fila["time"] - 1].append(fila[campo])
    total = sum(f[campo] for f in filas)
    return [
        {
            "hora_inicio": h,
            "porcentaje_kwh": _media(sum(valores) * 100, total),
            "observaciones": len(valores),
            "kwh": sum(valores),
            "media_kwh": _media(sum(valores), len(valores)),
        }
        for h, valores in sorted(grupos.items())
    ]


def _grupo(filas, campo):
    dias = len({f["date"] for f in filas})
    total = sum(f[campo] for f in filas)
    return {
        "dias": dias,
        "kwh": total,
        "media_diaria_kwh": _media(total, dias),
        "horas": _horas(filas, campo),
    }


def _con_calendario(mes):
    inicio = date.fromisoformat(mes["mes"] + "-01")
    return td.DESDE <= inicio <= td.HASTA


def _perfil(meses, campo, territorio):
    if not meses:
        return None
    filas = [f for m in meses for f in m["lecturas"]]
    semana, fin = [], []
    for fila in filas:
        grupo = semana if date.fromisoformat(fila["date"]).weekday() < 5 else fin
        grupo.append(fila)
    return {
        "meses": [m["mes"] for m in meses],
        "horas_estimadas": sum(m["horas_estimadas"] for m in meses),
        "horas_metodo_desconocido": sum(m["horas_metodo_desconocido"] for m in meses),
        "periodos_2_0td": td.distribuir(filas, campo, territorio)
        if all(_con_calendario(m) for m in meses)
        else None,
        "todos": _grupo(filas, campo),
        "lunes_a_viernes": _grupo(semana, campo),
        "fin_de_semana": _grupo(fin, campo),
    }


def _coincidencias(meses):
    """Una hora con ≥1 kWh vertido y otra con ≥1 kWh importado en la misma fecha."""
    if not meses:
        return None
    dias = defaultdict(list)
    for mes in meses:
        for fila in mes["lecturas"]:
            dias[fila["date"]].append(fila)
    coincidencias = 0
    for filas in dias.values():
        mediodia = any(12 < f["time"] <= 16 and f["surplusEnergykWh"] >= 1 for f in filas)
        noche = any(20 < f["time"] <= 24 and f["consumptionkWh"] >= 1 for f in filas)
        if mediodia and noche:
            coincidencias += 1
    return {
        "meses": [m["mes"] for m in meses],
        "dias_evaluados": len(dias),
        "vertido_horas": [12, 16],
        "consumo_horas": [20, 24],
        "umbral_kwh_por_hora": 1,
        "dias_con_coincidencia": coincidencias,
        "porcentaje_dias": _media(Decimal(coincidencias) * 100, len(dias)),
    }


def _resumen_mensual(mes, admitido, territorio):
    """Conservar la cobertura aunque el mes quede fuera de una o ambas series."""
    resumen = {k: v for k, v in mes.items() if k != "lecturas"}
    dias = len({fila["date"] for fila in mes["lecturas"]})
    resumen["excluido_por_calidad"] = not admitido
    resumen["periodos_2_0td"] = {}
    for concepto, nombre, campo in (
        ("consumo", "consumo_red", "consumptionkWh"),
        ("excedentes", "vertidos", "surplusEnergykWh"),
    ):
        total = mes[f"{concepto}_kwh"]
        resumen[f"media_diaria_{concepto}_kwh"] = (
            _media(total, dias) if admitido and total is not None else None
        )
        resumen["periodos_2_0td"][nombre] = (
            td.distribuir(mes["lecturas"], campo, territorio)
            if admitido and total is not None and _con_calendario(mes)
            else None
        )
    return resumen


def _territorio(zona, territorio):
    canarias = zona == "Atlantic/Canary"
    if territorio is None:
        return "canarias" if canarias else "peninsula"
    if territorio not in td.TERRITORIOS or (territorio == "canarias") != canarias:
        raise ErrorDatadis("El territorio 2.0TD no corresponde a la zona del histórico.")
    return territorio


def analizar(
    desde=None,
    hasta=None,
    suministro=None,
    *,
    solo_reales=False,
    territorio=None,
    con_lecturas=False,
):
    datos = historial.consultar(suministro, desde, hasta, detalle=True)
    if not datos.get("meses"):
        if datos.get("meses_sin_datos"):
            datos.update(estacionalidad.resumir([], datos["meses_sin_datos"]))
            datos["solo_meses_con_lecturas_reales"] = solo_reales
        return datos
    zona = datos["meses"][0]["zona"]
    region = _territorio(zona, territorio)
    resumen, consumos, excedentes, comunes = [], [], [], []
    for mes in datos["meses"]:
        admitido = not solo_reales or not (
            mes["horas_estimadas"] or mes["horas_metodo_desconocido"]
        )
        resumen.append(_resumen_mensual(mes, admitido, region))
        if not admitido:
            continue
        if con_lecturas:
            resumen[-1]["lecturas"] = mes["lecturas"]
        if mes["consumo_kwh"] is not None:
            consumos.append(mes)
        if mes["excedentes_kwh"] is not None:
            excedentes.append(mes)
        if mes["consumo_kwh"] is not None and mes["excedentes_kwh"] is not None:
            comunes.append(mes)
    return {
        "fuente": datos["fuente"],
        "calendario_2_0td": {
            "territorio": region,
            "territorio_supuesto": territorio is None and zona == "Europe/Madrid",
            "periodos": {"P1": "punta", "P2": "llano", "P3": "valle"},
            "meses_sin_calendario": [m["mes"] for m in datos["meses"] if not _con_calendario(m)],
        },
        "meses_sin_datos": datos["meses_sin_datos"],
        "meses": resumen,
        "solo_meses_con_lecturas_reales": solo_reales,
        **estacionalidad.resumir(resumen, datos["meses_sin_datos"]),
        "consumo_red": _perfil(consumos, "consumptionkWh", region),
        "vertidos": _perfil(excedentes, "surplusEnergykWh", region),
        "coincidencias": _coincidencias(comunes),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--desde", metavar="AAAA-MM", help="Sin --hasta se analiza solo ese mes.")
    parser.add_argument("--hasta", metavar="AAAA-MM")
    parser.add_argument(
        "--territorio", choices=td.TERRITORIOS, help="Calendario de energía 2.0TD del suministro."
    )
    parser.add_argument("--suministro", help="Referencia local para elegir entre varios puntos.")
    parser.add_argument(
        "--solo-reales",
        action="store_true",
        help="Excluir del perfil los meses con estimaciones o método desconocido.",
    )
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument(
        "--cnmc", action="store_true", help="Preparar el perfil de búsqueda sin enviarlo."
    )
    parser.add_argument(
        "--consultar", action="store_true", help="Enviar el perfil agregado a la CNMC."
    )
    seleccion = parser.add_mutually_exclusive_group()
    seleccion.add_argument(
        "--detalle", type=int, nargs="+", help="Identificadores del listado de la CNMC."
    )
    seleccion.add_argument(
        "--candidatas", type=int, metavar="N", help="Revisar hasta N comercializadoras distintas."
    )
    modo.add_argument(
        "--simular", action="store_true", help="Comparar tarifas con las condiciones JSON de stdin."
    )
    modo.add_argument(
        "--recomendar", action="store_true", help="Simular y señalar la mejor opción del periodo."
    )
    parser.add_argument(
        "--consultar-pvpc",
        action="store_true",
        help="Descargar de ESIOS los precios del PVPC y, con vertidos, el indicador 1739.",
    )
    parser.add_argument(
        "--excedentes-luzfija",
        action="store_true",
        help="Usar la copia pública del indicador 1739 de luzfija.es.",
    )
    args = parser.parse_args()
    if args.excedentes_luzfija and not args.consultar_pvpc:
        parser.error("--excedentes-luzfija requiere --consultar-pvpc")
    if args.consultar_pvpc and not (args.simular or args.recomendar):
        parser.error("--consultar-pvpc requiere --simular o --recomendar")
    if args.consultar and not args.cnmc:
        parser.error("--consultar requiere --cnmc")
    if args.detalle and not args.consultar:
        parser.error("--detalle requiere --cnmc --consultar")
    if args.candidatas is not None and (not args.consultar or args.candidatas < 1):
        parser.error("--candidatas requiere un entero positivo y --cnmc --consultar")
    try:
        if args.cnmc:
            datos = json.load(sys.stdin, parse_float=Decimal)
            if args.territorio is None:
                args.territorio = territorio_postal(datos)
        resultado = analizar(
            args.desde,
            args.hasta,
            args.suministro,
            solo_reales=args.solo_reales,
            territorio=args.territorio,
            con_lecturas=args.simular or args.recomendar,
        )
        if (args.simular or args.recomendar) and not resultado.get("pendiente"):
            resultado = simular(
                resultado,
                json.load(sys.stdin, parse_float=Decimal),
                consultar_pvpc=args.consultar_pvpc,
                luzfija=args.excedentes_luzfija,
            )
            if args.recomendar:
                resultado["recomendacion"] = recomendar(resultado)
        if args.cnmc and not resultado.get("pendiente"):
            resultado = buscar(
                resultado,
                datos,
                consultar=args.consultar,
                ids=args.detalle or (),
                candidatas=args.candidatas,
            )
        print(json.dumps(resultado, ensure_ascii=False, default=str, indent=2, allow_nan=False))
        return 0
    except (ErrorDatadis, ErrorComparacion, ErrorSolar, ErrorConsulta) as error:
        mensaje = str(error)
    except (ValueError, KeyError, AttributeError, TypeError, DecimalException, OverflowError):
        mensaje = "Comprueba la estructura y los importes del escenario JSON."
    print(json.dumps({"error": mensaje}, ensure_ascii=False), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

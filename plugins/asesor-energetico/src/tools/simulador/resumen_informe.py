"""Diferencias sobre importes liquidados, sin volver a redondear las facturas."""

from datetime import date, timedelta
from itertools import pairwise
from zoneinfo import ZoneInfo

from .autoconsumo import intervalo
from .comparar_tarifas import ErrorComparacion, comparar
from .horaria import _serie
from .periodos_2_0td import distribuir
from .presupuestos import diferencia
from .validacion import condiciones_mes, cotejar_periodo


def contraste(actual, alternativa, cobertura):
    meses = []
    for a, b in zip(actual["periodos"], alternativa["periodos"], strict=True):
        if (a["inicio"], a["fin"]) != (b["inicio"], b["fin"]):
            raise ValueError("Periodos no comparables.")
        meses.append(
            (
                a["fin"][:7],
                a["total_eur"],
                b["total_eur"],
                b["total_eur"] - a["total_eur"],
            )
        )
    conceptos = [
        (
            campo,
            importe,
            alternativa["desglose_eur"][campo],
            alternativa["desglose_eur"][campo] - importe,
        )
        for campo, importe in actual["desglose_eur"].items()
        if importe or alternativa["desglose_eur"][campo]
    ]
    # Solo el último tramo continuo, sin estimaciones ni liquidaciones pendientes.
    tramo = []
    for (_, _, _, delta), periodo in zip(
        reversed(meses), reversed(alternativa["periodos"]), strict=True
    ):
        mes = periodo["fin"][:7]
        datos = cobertura[mes]
        if (
            datos["horas_estimadas"]
            or datos["horas_metodo_desconocido"]
            or periodo["horario"]["saldo_negativo"]
        ):
            break
        tramo.append((mes, delta))
    return {
        "tramo_real": (tramo[-1][0], tramo[0][0], sum(d for _, d in tramo))
        if 0 < len(tramo) < len(meses)
        else None,
        "meses": meses,
        "conceptos": conceptos,
        "delta": alternativa["total_eur"] - actual["total_eur"],
        "actual": actual["total_eur"],
        "alternativa": alternativa["total_eur"],
        **diferencia(actual["total_eur"], alternativa["total_eur"]),
    }


def _parcial(doc, datos, territorio, horaria, devengos, dias):
    """Recortar por fecha civil antes de volver a aplicar el límite de compensación."""
    mes = datos["mes"]
    f = doc["factura"]
    inicio, fin = intervalo(f)
    devengo = (
        date.fromisoformat(devengos[mes])
        if mes in devengos
        else f.get("fecha_cargo") or fin + timedelta(days=dias)
    )
    parametros, fija, pvpc = condiciones_mes(mes, doc, devengo, territorio, parcial=True)
    filas = [fila for fila in datos["lecturas"] if fija["inicio"] < fila["date"] <= fija["fin"]]
    franjas = {
        "consumo_red": distribuir(filas, "consumptionkWh", territorio),
        "vertidos": distribuir(filas, "surplusEnergykWh", territorio),
    }
    periodo = {
        **parametros,
        "inicio": fija["inicio"],
        "fin": fija["fin"],
        "kwh": franjas["consumo_red"]["kwh"],
        "excedentes_kwh": sum(fila["surplusEnergykWh"] for fila in filas),
    }
    serie = {"modalidad": "pvpc"}
    if horaria:
        zona = ZoneInfo("Europe/Madrid")
        precios = [
            valor
            for t, valor in _serie(horaria["precios"]).items()
            if inicio < t.astimezone(zona).date() <= fin
        ]
        serie = {**horaria, "precios": precios}
    ofertas = [
        {
            "nombre": "PVPC",
            "apta": True,
            "bateria": False,
            "cambio_eur": 0,
            "condiciones": [pvpc],
            "horaria": serie,
        }
    ]
    resultado = comparar(
        {
            "objetivo": "periodo",
            "periodos": [periodo],
            "actual": {"nombre": "Fija solar", "bateria": False, "condiciones": [fija]},
            "ofertas": ofertas,
        },
        lecturas={mes: filas},
        territorio=territorio,
    )
    if not resultado["actual"]:
        raise ErrorComparacion("No se pudo reconstruir el intervalo parcial.")
    cotejo = cotejar_periodo(f, resultado["actual"]["periodos"][0], franjas, parametros)
    regulada = resultado["comparables"]
    return inicio, fin, cotejo, regulada[0]["total_eur"] if regulada else None


def _totales(filas):
    if not filas or any(a["hasta"] + timedelta(days=1) != b["desde"] for a, b in pairwise(filas)):
        return None
    campos = ("facturado", "simulado", "pvpc", "delta")
    return {
        "desde": filas[0]["desde"],
        "hasta": filas[-1]["hasta"],
        **{
            k: sum(f[k] for f in filas) if all(f[k] is not None for f in filas) else None
            for k in campos
        },
    }


def balance_facturas(r, perfil, parciales, territorio, horaria, devengos, dias):
    opciones = r["escenarios_pvpc"]
    precios = (
        {
            p["fin"][:7]: p["total_eur"]
            for p in opciones[0]["periodos"]
            if not p["horario"].get("saldo_negativo")
        }
        if opciones
        else {}
    )
    filas = []
    ajustes = {}
    diferencias = []
    for datos in perfil["meses"]:
        mes = datos["mes"]
        if mes in parciales:
            inicio, fin, c, pvpc = _parcial(
                parciales[mes], datos, territorio, horaria if opciones else None, devengos, dias
            )
        elif mes in r["cotejos"]:
            inicio, fin = intervalo(next(p for p in r["fija"]["periodos"] if p["fin"][:7] == mes))
            c = r["cotejos"][mes]
            pvpc = precios.get(mes)
        else:
            continue
        for concepto, linea in c["conceptos_eur"].items():
            if linea["diferencia"] is not None:
                ajustes[concepto] = ajustes.get(concepto, 0) + linea["diferencia"]
        for concepto, grupo in c["franjas"].items():
            for franja, medida in grupo.items():
                if medida["estado"] == "diferencia":
                    diferencias.append((mes, concepto, franja, medida["diferencia_kwh"]))
        filas.append(
            {
                "desde": inicio + timedelta(days=1),
                "hasta": fin,
                "parcial": mes in parciales,
                "facturado": c["facturado_eur"],
                "simulado": c["simulado_eur"],
                "pvpc": pvpc,
                "delta": pvpc - c["facturado_eur"] if pvpc is not None else None,
                "rectificada": c["rectificada"],
                "diferencia_franjas_kwh": c["diferencia_franjas_kwh"],
                "qr": c["discrepancias_qr"],
                "revisar": bool(
                    c["faltan"]
                    or c["sin_explicar_eur"]
                    or any(t["coincide"] is not True for t in c["tipos"].values())
                ),
            }
        )
    total = _totales(filas)
    if not total or any(f["revisar"] for f in filas):
        ajustes = {}
    return {
        "filas": filas,
        "total": total,
        "ajustes": ajustes,
        "desviacion": sum(ajustes.values()),
        "diferencias": diferencias,
        "completas": _totales([f for f in filas if not f["parcial"]]),
    }

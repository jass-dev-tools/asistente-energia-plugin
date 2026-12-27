"""Comparación local de tarifas 2.0TD sobre los mismos periodos de lectura."""

import argparse
import json
import sys
from decimal import Decimal, DecimalException

from . import autoconsumo as solar
from . import horaria
from .autoconsumo import CERO, FRANJAS, euros, numero
from .presupuestos import diferencia, umbral_cambio


class ErrorComparacion(ValueError):
    """Diagnóstico sin reproducir el contenido privado de la entrada."""


def comprobar_cuotas_mensuales(servicios, condiciones):
    """Comprobar el mínimo documentado sin volver a cargar las cuotas revisadas."""
    for bateria, campo in ((False, "servicios_eur"), (True, "cuota_bateria_eur")):
        cuotas = {
            s["texto"].casefold().rstrip(".;"): Decimal(s["cuota_eur_mes"])
            for s in servicios
            if s["modalidad"] == "obligatorio" and s["bateria"] == bateria and s["cuota_eur_mes"]
        }
        if cuotas and numero(condiciones, campo) < sum(cuotas.values()):
            raise ErrorComparacion("El coste revisado omite una cuota mensual obligatoria.")


def serie(datos, campo, franjas=FRANJAS):
    valores = datos.get(campo)
    if not isinstance(valores, dict):
        raise ErrorComparacion(f"Falta el desglose de {campo}.")
    try:
        return {p: numero(valores, p) for p in franjas}
    except solar.ErrorSolar as error:
        raise ErrorComparacion(f"{campo}. {error}") from None


def importes_facturados(filas):
    pagos = [euros(f["importe_eur"]) for f in filas if f["importe_eur"] is not None]
    return {
        "importe_eur": sum(pagos) if len(pagos) == len(filas) else None,
        "subtotal_eur": sum(pagos) if 0 < len(pagos) < len(filas) else None,
    }


def consumo_facturado(perfil, fuente=None):
    """Seleccionar las franjas sin exigir datos económicos ni una duración mensual."""
    f, avisos = perfil["factura"], perfil.get("avisos", [])
    detalle = f.get("detalle_impreso", {})
    energia = detalle.get("energia", {})
    if fuente == "impreso":
        kwh = serie({"kwh": {p: fila.get("kwh") for p, fila in energia.items()}}, "kwh")
    else:
        kwh = serie(f, "kwh")
    if fuente is None and (
        any(p in kwh and numero(fila, "kwh") != kwh[p] for p, fila in energia.items())
        or any(a.startswith("Discrepancia en cfp") for a in avisos)
    ):
        raise ErrorComparacion(
            "Revisa la discrepancia de consumo y elige --fuente impreso o perfil."
        )
    if (
        fuente != "perfil"
        and f.get("total_declarado_kwh") is not None
        and sum(kwh.values()) != numero(f, "total_declarado_kwh")
    ):
        raise ErrorComparacion("Las franjas no coinciden con el total impreso. Revisa la fuente.")
    return kwh


def preparar_perfil(perfil, fuente=None):
    """Extraer solo las lecturas y la referencia histórica del lector local."""
    f, contrato = perfil["factura"], perfil["contrato"]
    avisos = perfil.get("avisos", [])
    if contrato.get("peaje") != "2.0TD":
        raise ErrorComparacion("Confirma el peaje doméstico 2.0TD.")
    if f.get("tipo") not in (None, "N") or any("Factura especial" in a for a in avisos):
        raise ErrorComparacion("Revisa la regularización antes de comparar.")
    if any(
        a.startswith(
            (
                "Discrepancia en pp",
                "Discrepancia en inif",
                "Discrepancia en finf",
                "Discrepancia en imp.",
            )
        )
        for a in avisos
    ):
        raise ErrorComparacion("Confirma fechas, potencia e importe de la factura.")
    inicio, fin = solar.intervalo(f)
    kwh = consumo_facturado(perfil, fuente)
    detalle = f.get("detalle_impreso", {})
    vertidos = detalle.get("excedentes", {})
    gastos = f.get("gastos_impresos", {})
    fechas = {"inicio": inicio.isoformat(), "fin": fin.isoformat()}
    periodo = {
        **fechas,
        "kwh": kwh,
        "potencia_kw": serie(contrato, "potencia_kw", FRANJAS[:2]),
        "excedentes_kwh": sum(numero(v, "kwh") for v in vertidos.values())
        if set(vertidos) == set(FRANJAS)
        else None,
        "alquiler_eur": gastos.get("alquiler_eur"),
        "iee_pct": gastos.get("iee_pct"),
        "minimo_iee_eur_mwh": None,
        "iva_pct": gastos.get("iva_pct"),
    }
    actual = None
    if f.get("importe_eur") is not None:
        actual = {**fechas, "nombre": "Factura pagada", "facturado_eur": numero(f, "importe_eur")}
    return {"periodos": [periodo], "actual": actual, "ofertas": []}


def porcentaje(datos, campo):
    valor = numero(datos, campo)
    if valor > 100:
        raise ErrorComparacion(f"{campo} supera el 100 %.")
    return valor / 100


def validar_periodos(periodos):
    if not isinstance(periodos, list) or not periodos:
        raise ErrorComparacion("Faltan los periodos de lectura.")
    anterior = None
    for p in periodos:
        inicio, fin = solar.intervalo(p)
        if anterior and inicio != anterior:
            raise ErrorComparacion("Los periodos deben ser consecutivos y sin solaparse.")
        anterior = fin
        serie(p, "kwh")
        if not all(0 < kw <= 15 for kw in serie(p, "potencia_kw", FRANJAS[:2]).values()):
            raise ErrorComparacion("Comprueba las potencias contratadas de 2.0TD.")
        for campo in ("excedentes_kwh", "alquiler_eur", "minimo_iee_eur_mwh"):
            numero(p, campo)
        for campo in ("iee_pct", "iva_pct"):
            porcentaje(p, campo)


def coste_potencia(p, condiciones, dias):
    precios = condiciones.get("potencia")
    total = CERO
    for franja, kw in serie(p, "potencia_kw", FRANJAS[:2]).items():
        precio = precios.get(franja) if isinstance(precios, dict) else None
        if not isinstance(precio, dict) or ("eur_kw_dia" in precio) == ("eur_kw_anio" in precio):
            raise ErrorComparacion(f"Indica un precio de potencia {franja} por día o año.")
        if "eur_kw_dia" in precio:
            diario = numero(precio, "eur_kw_dia")
        else:
            divisor = numero(precio, "dias_anio")
            if divisor not in (365, 366):
                raise ErrorComparacion("Confirma el divisor anual de la potencia.")
            diario = numero(precio, "eur_kw_anio") / divisor
        total += kw * diario * dias
    return euros(total)


def comprobar_fechas(p, c):
    fechas = solar.intervalo(p)
    if fechas != solar.intervalo(c):
        raise ErrorComparacion("Las fechas de la tarifa no coinciden con el periodo comparado.")
    return fechas


def calcular_periodo(p, c, horario=None):
    if not isinstance(c, dict):
        raise ErrorComparacion("Faltan las condiciones del periodo.")
    if (p.keys() - {"inicio", "fin"}) & c.keys():
        raise ErrorComparacion("Las mediciones, impuestos y alquiler corresponden al perfil común.")
    inicio, fin = comprobar_fechas(p, c)
    kwh = serie(p, "kwh")
    if "horaria" in c:
        raise ErrorComparacion("La serie horaria se indica en la tarifa, fuera de condiciones.")
    if horario is not None:
        if "energia_eur_kwh" in c:
            raise ErrorComparacion("No combines precios fijos y horarios de compra.")
        bruto = horario["energia_eur"]
    elif isinstance(c.get("energia_eur_kwh"), dict):
        precios = serie(c, "energia_eur_kwh")
        bruto = euros(sum(kwh[i] * precios[i] for i in FRANJAS))
    else:
        bruto = euros(sum(kwh.values()) * numero(c, "energia_eur_kwh"))
    descuento = euros(bruto * porcentaje(c, "descuento_energia_pct"))
    vertidos = numero(p, "excedentes_kwh")
    if horario is not None and horario["valor_excedentes_eur"] is not None:
        if "precio_excedentes_eur_kwh" in c:
            raise ErrorComparacion("No combines compensación fija y horaria.")
        valor = horario["valor_excedentes_eur"]
    else:
        valor = vertidos * numero(c, "precio_excedentes_eur_kwh") if vertidos else CERO
    r = solar.compensar(
        inicio,
        fin,
        bruto - descuento,
        vertidos,
        valor,
        limite=horario["limite_tcu_eur"] if horario else None,
    )
    if horario:
        r["horario"] = horario
    potencia = coste_potencia(p, c, r["dias"])
    cargos = euros(numero(c, "cargos_suministro_eur"))
    base_iee = r["energia_tras_compensacion_eur"] + potencia + cargos
    minimo = sum(kwh.values()) * numero(p, "minimo_iee_eur_mwh") / 1000
    iee = euros(max(base_iee * porcentaje(p, "iee_pct"), minimo))
    alquiler = euros(numero(p, "alquiler_eur"))
    base_iva = base_iee + iee + alquiler
    iva = euros(base_iva * porcentaje(p, "iva_pct"))
    servicios = euros(numero(c, "servicios_eur"))
    return {
        **r,
        "energia_bruta_eur": bruto,
        "descuento_energia_eur": descuento,
        "potencia_eur": potencia,
        "cargos_suministro_eur": cargos,
        "base_iee_eur": base_iee,
        "iee_eur": iee,
        "alquiler_eur": alquiler,
        "base_iva_eur": base_iva,
        "iva_eur": iva,
        "servicios_eur": servicios,
        "total_eur": base_iva + iva + servicios,
    }


def _desglose(resultados, cambio):
    """Sumar los apuntes mensuales ya redondeados, con signo de gasto o abono."""
    cargos = (
        "energia_bruta_eur",
        "potencia_eur",
        "cargos_suministro_eur",
        "iee_eur",
        "alquiler_eur",
        "iva_eur",
        "servicios_eur",
    )
    abonos = ("descuento_energia_eur", "compensacion_eur", "descuento_final_eur")
    return {
        **{campo: sum(r[campo] for r in resultados) for campo in cargos},
        **{campo: -sum(r.get(campo, CERO) for r in resultados) for campo in abonos},
        "bateria_neta_eur": -sum(
            r.get("bateria", {}).get("efecto_periodo_eur", CERO) for r in resultados
        ),
        "cambio_eur": cambio,
    }


def simular(tarifa, periodos, es_actual=False, *, horarios=None):
    if "horaria" in tarifa and (
        horarios is None or "facturas" in tarifa or "facturado_eur" in tarifa
    ):
        raise ErrorComparacion("Separa la simulación horaria de los importes facturados.")
    if es_actual and "cambio_eur" in tarifa and numero(tarifa, "cambio_eur"):
        raise ErrorComparacion("Asigna los gastos de cambio solo a las alternativas.")
    if es_actual and "facturas" in tarifa:
        facturas = tarifa["facturas"]
        if (
            not isinstance(facturas, list)
            or len(facturas) != len(periodos)
            or "condiciones" in tarifa
            or "facturado_eur" in tarifa
        ):
            raise ErrorComparacion("Aporta un único importe facturado por cada periodo.")
        importes = []
        for p, factura in zip(periodos, facturas):
            if not isinstance(factura, dict):
                raise ErrorComparacion("Falta el importe o el intervalo de una factura.")
            comprobar_fechas(p, factura)
            importes.append(euros(numero(factura, "facturado_eur")))
        return {"origen": "factura", "total_eur": sum(importes)}
    if es_actual and "facturado_eur" in tarifa:
        if len(periodos) != 1 or "condiciones" in tarifa:
            raise ErrorComparacion("El importe facturado solo sirve para su propio periodo.")
        comprobar_fechas(periodos[0], tarifa)
        return {"origen": "factura", "total_eur": euros(numero(tarifa, "facturado_eur"))}
    condiciones = tarifa.get("condiciones")
    if not isinstance(condiciones, list) or len(condiciones) != len(periodos):
        raise ErrorComparacion("Faltan condiciones para cada periodo del perfil.")
    cambio = CERO if es_actual else euros(numero(tarifa, "cambio_eur"))
    resultados = []
    for i, (p, c) in enumerate(zip(periodos, condiciones)):
        try:
            if (
                horarios
                and tarifa["horaria"]["modalidad"] == "pvpc"
                and (
                    not isinstance(c, dict)
                    or numero(c, "descuento_energia_pct")
                    or ("descuento_final_eur" in c and numero(c, "descuento_final_eur"))
                )
            ):
                raise ErrorComparacion("El modelo PVPC no admite descuentos comerciales.")
            resultados.append(calcular_periodo(p, c, horarios[i] if horarios else None))
        except (ErrorComparacion, solar.ErrorSolar) as error:
            raise ErrorComparacion(f"Periodo hasta {p['fin']}. {error}") from None
    salida = {"origen": "simulacion", "periodos": resultados, "cambio_eur": cambio}
    if horarios:
        salida["horaria"] = {k: v for k, v in tarifa["horaria"].items() if k != "precios"}
    reglas = tarifa.get("bateria")
    if isinstance(reglas, dict):
        entradas = []
        for c, r in zip(condiciones, resultados):
            limite = min(numero(c, "aplicable_bateria_eur"), r["total_eur"])
            entradas.append({**c, "aplicable_bateria_eur": limite})
        movimientos, pendientes = solar.aplicar_bateria(reglas, entradas, resultados)
        for r, m in zip(resultados, movimientos):
            r["bateria"] = m
            r["total_eur"] -= m["efecto_periodo_eur"]
        salida["saldos_pendientes"] = pendientes
    elif reglas is not False:
        raise ErrorComparacion("Confirma si hay batería y sus condiciones.")
    elif any("cuota_bateria_eur" in c or "aplicable_bateria_eur" in c for c in condiciones):
        raise ErrorComparacion("Hay importes de batería en una tarifa sin batería.")
    for c, r in zip(condiciones, resultados):
        if "descuento_final_eur" in c:
            descuento = euros(numero(c, "descuento_final_eur"))
            if descuento > r["total_eur"]:
                raise ErrorComparacion(
                    "Confirma el tratamiento del descuento que excede la factura."
                )
            r["descuento_final_eur"] = descuento
            r["total_eur"] -= descuento
    salida["total_eur"] = sum(r["total_eur"] for r in resultados) + cambio
    salida["desglose_eur"] = _desglose(resultados, cambio)
    if sum(salida["desglose_eur"].values()) != salida["total_eur"]:
        raise ErrorComparacion("El desglose mensual no coincide con el coste total.")
    return salida


def coste_recurrente(tarifa, periodos, resultado, horarios=None):
    """Recalcular límites, impuestos y batería sin descuentos temporales ni alta."""
    if resultado["origen"] == "factura":
        return None
    if not any(
        p["descuento_energia_eur"] or p.get("descuento_final_eur") for p in resultado["periodos"]
    ):
        return resultado["total_eur"] - resultado["cambio_eur"]
    condiciones = [
        {**c, "descuento_energia_pct": 0, "descuento_final_eur": 0} for c in tarifa["condiciones"]
    ]
    sin_descuentos = {**tarifa, "condiciones": condiciones, "cambio_eur": 0}
    return simular(sin_descuentos, periodos, horarios=horarios)["total_eur"]


def _expandir_condiciones(tarifa, periodos):
    """Expandir solo las condiciones declaradas iguales para todos los meses."""
    if "condiciones_comunes" not in tarifa:
        return tarifa
    comunes = tarifa["condiciones_comunes"]
    if (
        not isinstance(comunes, dict)
        or {"inicio", "fin", "descuento_final_eur"} & comunes.keys()
        or {"condiciones", "facturas", "facturado_eur"} & tarifa.keys()
    ):
        raise ErrorComparacion(
            "Usa condiciones por fecha para importes puntuales o precios variables. "
            "No combines condiciones_comunes con otras condiciones o facturas."
        )
    resultado = tarifa.copy()
    del resultado["condiciones_comunes"]
    resultado["condiciones"] = [
        {"inicio": p["inicio"], "fin": p["fin"], **comunes} for p in periodos
    ]
    return resultado


def _escenarios_saldo(tarifa, periodos, horarios):
    """El valor de venta se ajusta después de agregar todas las horas del mes."""
    sin_cambio = tarifa.get("cambio_eur") is None
    oferta = {**tarifa, "cambio_eur": 0} if sin_cambio else tarifa
    variantes = []
    for regla in ("cero", "repercutir"):
        ajustados = []
        for h in horarios:
            if h["saldo_negativo"]:
                valor = h["valor_excedentes_eur"]
                h = {
                    **h,
                    "valor_original_eur": valor,
                    "valor_excedentes_eur": CERO if regla == "cero" else valor,
                }
            ajustados.append(h)
        variantes.append(
            {
                "nombre": tarifa["nombre"],
                "saldo_negativo": regla,
                "coste_cambio_pendiente": sin_cambio,
                **simular(oferta, periodos, horarios=ajustados),
            }
        )
    return variantes


def comparar(datos, *, pendientes=(), lecturas=None, territorio=None):
    periodos = datos.get("periodos")
    validar_periodos(periodos)
    ofertas = datos.get("ofertas")
    if not isinstance(ofertas, list) or not (ofertas or pendientes):
        raise ErrorComparacion("Facilita las ofertas que deseas comparar.")
    salida = {
        "inicio": periodos[0]["inicio"],
        "fin": periodos[-1]["fin"],
        "actual": None,
        "comparables": [],
        "pendientes": list(pendientes),
    }
    for campo in ("objetivo", "condiciones_confirmadas", "sin_permanencia", "fecha_decision"):
        if campo in datos:
            salida[campo] = datos[campo]

    def evaluar(tarifa, es_actual, etiqueta):
        nombre = tarifa.get("nombre") if isinstance(tarifa, dict) else None
        if not isinstance(nombre, str) or not nombre.strip():
            salida["pendientes"].append(
                {"nombre": etiqueta, "motivo": "Falta el nombre comercial."}
            )
            return None
        try:
            tarifa = _expandir_condiciones(tarifa, periodos)
            horarios = horaria.valorar(tarifa, periodos, lecturas, territorio)
            if horarios and any(h["saldo_negativo"] for h in horarios):
                meses = [p["fin"][:7] for p, h in zip(periodos, horarios) if h["saldo_negativo"]]
                if not es_actual:
                    variantes = _escenarios_saldo(tarifa, periodos, horarios)
                    salida.setdefault("escenarios_hipoteticos", []).extend(variantes)
                raise ErrorComparacion(
                    "Confirma la liquidación del saldo mensual negativo de excedentes en "
                    + ", ".join(meses)
                    + "."
                )
            if not es_actual and tarifa.get("cambio_eur") is None:
                # El importe sin cambio sirve solo para hallar el umbral de empate.
                falta = {"nombre": nombre, "motivo": "Confirma el coste único de cambiar."}
                if salida["actual"]:
                    previo = simular({**tarifa, "cambio_eur": 0}, periodos, horarios=horarios)
                    falta["umbral_cambio_eur"] = umbral_cambio(
                        salida["actual"]["total_eur"], previo["total_eur"]
                    )
                salida["pendientes"].append(falta)
                return None
            resultado = simular(tarifa, periodos, es_actual, horarios=horarios)
            resultado["recurrente_eur"] = coste_recurrente(tarifa, periodos, resultado, horarios)
            for campo in ("apta", "permanencia"):
                if campo in tarifa:
                    resultado[campo] = tarifa[campo]
            return {"nombre": nombre, **resultado}
        except (ErrorComparacion, solar.ErrorSolar) as error:
            salida["pendientes"].append({"nombre": nombre, "motivo": str(error)})
            return None

    if datos.get("actual") is not None:
        salida["actual"] = evaluar(datos["actual"], True, "Contrato actual")
    for i, tarifa in enumerate(ofertas, 1):
        resultado = evaluar(tarifa, False, f"Oferta {i}")
        if not resultado:
            continue
        if salida["actual"]:
            base = salida["actual"]["total_eur"]
            resultado.update(diferencia(base, resultado["total_eur"]))
        salida["comparables"].append(resultado)
    salida["comparables"].sort(key=lambda r: r["total_eur"])
    return salida


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--perfil", action="store_true", help="Preparar un escenario desde el lector."
    )
    parser.add_argument("--fuente", choices=["impreso", "perfil"])
    args = parser.parse_args()
    if args.fuente and not args.perfil:
        parser.error("--fuente requiere --perfil")
    try:
        datos = json.load(sys.stdin, parse_float=Decimal)
        salida = preparar_perfil(datos, args.fuente) if args.perfil else comparar(datos)
        print(json.dumps(salida, ensure_ascii=False, indent=2, default=str))
        return 0
    except (ErrorComparacion, solar.ErrorSolar) as error:
        mensaje = str(error)
    except (ValueError, KeyError, AttributeError, TypeError, DecimalException, OverflowError):
        mensaje = "Comprueba la estructura y los importes del escenario."
    print(json.dumps({"error": mensaje}, ensure_ascii=False), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

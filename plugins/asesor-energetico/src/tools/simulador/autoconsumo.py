"""Valoración de excedentes por periodo, sin impuestos ni simulación de la factura completa."""

import calendar
import json
import sys
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENTIMO = Decimal("0.01")
CERO = Decimal("0.00")
FRANJAS = ("P1", "P2", "P3")


class ErrorSolar(ValueError):
    """Diagnóstico sin incluir los valores del documento."""


def numero(datos, campo, *, abono=False):
    try:
        valor = Decimal(str(datos.get(campo)).replace(",", "."))
        if abono:
            valor = -valor
        if valor.is_finite() and 0 <= valor < 10**12:
            return valor
    except InvalidOperation:
        pass
    if abono:
        raise ErrorSolar("Comprueba el importe y el signo del abono impreso de excedentes.")
    raise ErrorSolar(f"Falta o no es válido el dato {campo}.")


def euros(valor):
    return valor.quantize(CENTIMO, rounding=ROUND_HALF_UP)


def fecha(datos, campo):
    try:
        return date.fromisoformat(str(datos.get(campo)))
    except ValueError:
        raise ErrorSolar(f"Comprueba la fecha {campo}.") from None


def sumar_meses(dia, meses):
    anio, mes = divmod(dia.month - 1 + meses, 12)
    anio += dia.year
    mes += 1
    if anio > date.max.year:
        raise ErrorSolar("Comprueba las fechas y la caducidad en meses.")
    ultimo = calendar.monthrange(anio, mes)[1]
    cierre = dia.day == calendar.monthrange(dia.year, dia.month)[1]
    return date(anio, mes, ultimo if cierre else min(dia.day, ultimo))


def intervalo(datos):
    inicio, fin = fecha(datos, "inicio"), fecha(datos, "fin")
    if not inicio < fin <= sumar_meses(inicio, 1):
        raise ErrorSolar("Se necesitan periodos de lectura positivos de hasta un mes por separado.")
    return inicio, fin


def compensar(inicio, fin, energia, kwh, valor, *, limite=None):
    energia, valor = euros(energia), euros(valor)
    aplicado = min(energia, valor) if limite is None else min(energia, valor, euros(limite))
    return {
        "inicio": inicio.isoformat(),
        "fin": fin.isoformat(),
        "dias": (fin - inicio).days,
        "energia_red_eur": energia,
        "excedentes_kwh": kwh,
        "valor_excedentes_eur": valor,
        "compensacion_eur": aplicado,
        "energia_tras_compensacion_eur": energia - aplicado,
        "remanente_eur": valor - aplicado,
    }


def revisar_factura(perfil):
    factura = perfil["factura"]
    inicio, fin = intervalo(factura)
    if factura.get("tipo") not in (None, "N") or any(
        "Factura especial" in a for a in perfil.get("avisos", [])
    ):
        raise ErrorSolar("Revisa la regularización antes de valorar el periodo.")
    detalle = factura.get("detalle_impreso", {})
    filas = detalle.get("excedentes", {})
    if set(filas) != set(FRANJAS):
        raise ErrorSolar(
            "Faltan los kWh, precios y abonos de excedentes por franja. Un importe QR no basta."
        )
    energia_impresa = detalle.get("energia", {})
    if set(energia_impresa) == set(FRANJAS):
        energia = sum(numero(fila, "importe_eur") for fila in energia_impresa.values())
        if factura.get("energia_eur") is not None and energia != numero(factura, "energia_eur"):
            raise ErrorSolar(
                "Confirma el término de energía. El desglose y el perfil no coinciden."
            )
    else:
        energia = numero(factura, "energia_eur")
    kwh = valor = abono = CERO
    franjas = {}
    for franja, fila in filas.items():
        cantidad = numero(fila, "kwh")
        precio = numero(fila, "precio_eur_kwh")
        importe = numero(fila, "importe_eur", abono=True)
        franjas[franja] = {"kwh": cantidad, "precio_eur_kwh": precio, "abono_eur": importe}
        kwh += cantidad
        valor += cantidad * precio
        abono += importe
    resultado = compensar(inicio, fin, energia, kwh, valor)
    resultado["excedentes_por_franja"] = franjas
    resultado["abono_impreso_eur"] = euros(abono)
    resultado["energia_tras_abono_impreso_eur"] = euros(energia - abono)
    diferencia = euros(abono) - resultado["compensacion_eur"]
    resultado["diferencia_abono_eur"] = diferencia
    avisos = [
        "Se usa el término de energía como límite estimado. El abono impreso ya figura en la factura."
    ]
    if diferencia:
        avisos.append(
            "Diferencia de un céntimo compatible con redondeos. Conserva el abono impreso."
            if abs(diferencia) == CENTIMO
            else "El abono impreso difiere del cálculo. Revisa precios, límites y ajustes."
        )
    if factura.get("excedentes_eur") is not None and numero(factura, "excedentes_eur") != abono:
        avisos.append("El QR y el desglose de compensación discrepan. Se muestra el desglose.")
    if abono > energia:
        avisos.append("El abono supera la energía indicada. Revisa si hay ajustes comerciales.")
    return {"modo": "factura", "periodos": [resultado], "avisos": avisos}


def aplicar_bateria(reglas, entradas, resultados):
    """Un suministro, crédito íntegro del remanente y consumo por vencimiento."""
    if reglas.get("abono") != "remanente_integro":
        raise ErrorSolar("Confirma si se acredita el remanente íntegro en euros.")
    uso = reglas.get("uso")
    if uso not in ("mismo_periodo", "siguiente_periodo"):
        raise ErrorSolar("Confirma desde qué periodo se puede usar el saldo.")
    meses = reglas.get("caducidad_meses")
    if meses != "sin_caducidad" and (type(meses) is not int or meses < 1):
        raise ErrorSolar("Indica caducidad_meses o sin_caducidad.")
    if not isinstance(reglas.get("saldos_iniciales"), list):
        raise ErrorSolar(
            "Faltan los saldos_iniciales y sus vencimientos. Usa [] si el saldo es cero."
        )
    lotes = []
    for lote in reglas["saldos_iniciales"]:
        if not isinstance(lote, dict):
            raise ErrorSolar("Comprueba cada lote de saldo inicial y su vencimiento.")
        if meses == "sin_caducidad" and lote.get("valido_hasta") is not None:
            raise ErrorSolar("Hay un saldo con vencimiento en una batería sin caducidad.")
        vence = fecha(lote, "valido_hasta") if meses != "sin_caducidad" else date.max
        lotes.append((vence, euros(numero(lote, "saldo_eur"))))

    movimientos = []
    for entrada, resultado in zip(entradas, resultados):
        fin = fecha(resultado, "fin")
        cuota = euros(numero(entrada, "cuota_bateria_eur"))
        limite = euros(numero(entrada, "aplicable_bateria_eur"))
        inicial = sum((importe for _, importe in lotes), CERO)
        caducado = sum((importe for vence, importe in lotes if vence < fin), CERO)
        lotes = [(vence, importe) for vence, importe in lotes if vence >= fin]
        generado = resultado["remanente_eur"]
        vencimiento = date.max if meses == "sin_caducidad" else sumar_meses(fin, meses)
        if uso == "mismo_periodo":
            lotes.append((vencimiento, generado))
        restantes = []
        usado = CERO
        for vence, importe in sorted(lotes):
            descuento = min(limite - usado, importe)
            usado += descuento
            if importe > descuento:
                restantes.append((vence, importe - descuento))
        if uso == "siguiente_periodo" and generado:
            restantes.append((vencimiento, generado))
        lotes = restantes
        movimientos.append(
            {
                "saldo_inicial_eur": inicial,
                "caducado_eur": caducado,
                "generado_eur": generado,
                "aplicado_eur": usado,
                "cuota_eur": cuota,
                "saldo_final_eur": inicial - caducado + generado - usado,
                "efecto_periodo_eur": usado - cuota,
            }
        )
    return movimientos, [
        {"saldo_eur": importe, "valido_hasta": None if vence == date.max else vence.isoformat()}
        for vence, importe in sorted(lotes)
    ]


def precio_oferta(analisis):
    """Usar una tarifa fija solo cuando el usuario aporta su análisis ya revisado."""
    if analisis["oferta"].get("compensa_excedentes") is not True:
        raise ErrorSolar("La oferta no confirma la compensación de excedentes.")
    precios = {
        numero(p, "eur_kwh")
        for p in analisis["precios_detectados"]
        if p.get("concepto") == "excedentes"
    }
    if len(precios) != 1:
        raise ErrorSolar(
            "La oferta no identifica un precio único de excedentes. Revisa las condiciones."
        )
    return precios.pop()


def simular(datos):
    entradas = datos.get("periodos")
    if not isinstance(entradas, list) or not entradas:
        raise ErrorSolar("Indica los periodos de facturación por separado.")
    resultados = []
    anterior = None
    tarifa = datos.get("oferta_analizada")
    precio_fijo = precio_oferta(tarifa) if tarifa is not None else None
    for entrada in entradas:
        inicio, fin = intervalo(entrada)
        if anterior and (inicio < anterior or ("bateria" in datos and inicio != anterior)):
            raise ErrorSolar(
                "Ordena los periodos sin solaparlos. Con batería deben ser consecutivos."
            )
        anterior = fin
        energia = numero(entrada, "energia_red_eur")
        kwh = numero(entrada, "excedentes_kwh")
        precio = precio_fijo
        if "precio_excedentes_eur_kwh" in entrada or (kwh and precio is None):
            precio = numero(entrada, "precio_excedentes_eur_kwh")
            if precio_fijo is not None and precio != precio_fijo:
                raise ErrorSolar("El precio de excedentes del periodo no coincide con la oferta.")
        resultado = compensar(inicio, fin, energia, kwh, kwh * precio if kwh else CERO)
        resultado["precio_excedentes_eur_kwh"] = precio
        resultados.append(resultado)

    salida = {
        "modo": "escenario",
        "periodos": resultados,
        "compensacion_total_eur": sum(r["compensacion_eur"] for r in resultados),
        "avisos": [],
    }
    if tarifa is not None:
        salida["avisos"].append(
            "Se ha usado solo el precio de excedentes de la ficha. Comprueba su vigencia, cuotas y límites."
        )
    if "bateria" not in datos:
        salida["avisos"].append("Batería no simulada. El remanente no implica saldo disponible.")
        return salida
    if not isinstance(datos["bateria"], dict):
        raise ErrorSolar("Indica las condiciones de la batería o elimina ese bloque.")
    try:
        movimientos, pendientes = aplicar_bateria(datos["bateria"], entradas, resultados)
    except ErrorSolar as error:
        salida["avisos"].append(f"Batería sin valorar. {error}")
        return salida
    for resultado, movimiento in zip(resultados, movimientos):
        resultado["bateria"] = movimiento
    aplicado = sum(m["aplicado_eur"] for m in movimientos)
    cuotas = sum(m["cuota_eur"] for m in movimientos)
    salida["bateria"] = {
        "aplicado_eur": aplicado,
        "cuotas_eur": cuotas,
        "efecto_realizado_eur": aplicado - cuotas,
        "caducado_eur": sum(m["caducado_eur"] for m in movimientos),
        "saldo_final_eur": movimientos[-1]["saldo_final_eur"],
        "saldos_pendientes": pendientes,
    }
    return salida


def analizar(datos):
    if not isinstance(datos, dict) or ("factura" in datos) == ("periodos" in datos):
        raise ErrorSolar("Facilita una factura del lector o un escenario de periodos.")
    return revisar_factura(datos) if "factura" in datos else simular(datos)


def main():
    try:
        datos = json.load(sys.stdin, parse_float=Decimal)
        print(json.dumps(analizar(datos), ensure_ascii=False, indent=2, default=str))
        return 0
    except ErrorSolar as error:
        mensaje = str(error)
    except (ValueError, KeyError, TypeError, AttributeError, InvalidOperation, OverflowError):
        mensaje = "Revisa las fechas, cantidades y campos de la entrada de autoconsumo."
    print(json.dumps({"error": mensaje}, ensure_ascii=False), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

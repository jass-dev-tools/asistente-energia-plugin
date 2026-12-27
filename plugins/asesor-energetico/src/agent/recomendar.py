"""Recomendación local a partir de presupuestos o de la comparación de tarifas."""

import json
import sys
from datetime import date, timedelta
from decimal import Decimal, DecimalException

from src.tools.simulador.autoconsumo import (
    ErrorSolar,
    euros,
    fecha,
    numero,
    sumar_meses,
)
from src.tools.simulador.comparar_tarifas import ErrorComparacion, comparar
from src.tools.simulador.presupuestos import diferencia, presupuesto, umbral_cambio


def mejores(filas, campo):
    if not filas or any(f.get(campo) is None for f in filas):
        return []
    minimo = min(f[campo] for f in filas)
    return [f["nombre"] for f in filas if f[campo] == minimo]


def costes(opcion, datos, actual):
    for campo in ("inicio", "fin"):
        if campo in opcion and fecha(opcion, campo) != fecha(datos, campo):
            raise ErrorComparacion("Las fechas no coinciden con el horizonte común.")
    if "presupuestos" in datos:
        return presupuesto(opcion, actual)
    resultado = {"total_eur": euros(numero(opcion, "total_eur"))}
    for campo in ("recurrente_eur", "cambio_eur"):
        if opcion.get(campo) is not None:
            resultado[campo] = euros(numero(opcion, campo))
    return resultado


def recomendar(datos):
    if sum(k in datos for k in ("periodos", "presupuestos", "comparables")) != 1:
        raise ErrorComparacion("Indica un escenario, una comparación o presupuestos comparables.")
    if "periodos" in datos:
        datos = comparar(datos)
    inicio, fin = fecha(datos, "inicio"), fecha(datos, "fin")
    objetivo = datos.get("objetivo", "anual")
    if fin <= inicio or objetivo not in ("anual", "periodo"):
        raise ErrorComparacion("Revisa las fechas de lectura y el horizonte solicitado.")
    ofertas = datos.get("presupuestos", datos.get("comparables"))
    pendientes, excluidas = [], []
    for incidencia in datos.get("pendientes", []):
        if incidencia.get("incompatible") is True:
            excluidas.append(incidencia)
        else:
            pendientes.append(incidencia)
    if not isinstance(ofertas, list) or not (ofertas or pendientes or excluidas):
        raise ErrorComparacion("Se necesita al menos una alternativa.")
    sin_permanencia = datos.get("sin_permanencia", False)
    if not isinstance(sin_permanencia, bool):
        raise ErrorComparacion("Confirma la preferencia sobre permanencia.")

    nombres = set()

    def evaluar(opcion, actual=False):
        nombre = opcion.get("nombre")
        if (
            not isinstance(nombre, str)
            or not nombre.strip()
            or nombre.strip().casefold() in nombres
        ):
            raise ErrorComparacion("Identifica cada alternativa con un nombre comercial distinto.")
        nombres.add(nombre.strip().casefold())
        if actual and opcion.get("apta", True) is not True:
            pendientes.append({"nombre": nombre, "motivo": "Confirma si se puede renovar."})
            return None
        if not actual:
            if opcion.get("apta") is False:
                excluidas.append({"nombre": nombre, "motivo": "Incompatible con los requisitos."})
                return None
            if opcion.get("apta", True) is not True:
                pendientes.append(
                    {"nombre": nombre, "motivo": "Confirma los requisitos de contratación."}
                )
                return None
            if sin_permanencia and opcion.get("permanencia") is not False:
                if opcion.get("permanencia") is True:
                    excluidas.append({"nombre": nombre, "motivo": "Exige permanencia."})
                else:
                    pendientes.append(
                        {"nombre": nombre, "motivo": "Confirma si exige permanencia."}
                    )
                return None
        try:
            fila = {"nombre": nombre, **costes(opcion, datos, actual)}
            if isinstance(opcion.get("permanencia"), bool):
                fila["permanencia"] = opcion["permanencia"]
            return fila
        except (ErrorComparacion, ErrorSolar) as error:
            pendientes.append({"nombre": nombre, "motivo": str(error)})
            return None

    referencia = datos.get("actual")
    actual = evaluar(referencia, True) if referencia is not None else None
    alternativas = []
    for opcion in ofertas:
        fila = evaluar(opcion)
        if fila is None:
            continue
        if fila["total_eur"] is None:
            falta = {"nombre": fila["nombre"], "motivo": "Confirma el coste único de cambiar."}
            if actual:
                falta["umbral_cambio_eur"] = umbral_cambio(
                    actual["total_eur"], fila["recurrente_eur"], fila["promocion_eur"]
                )
            pendientes.append(falta)
            continue
        if actual:
            fila.update(diferencia(actual["total_eur"], fila["total_eur"]))
            if actual.get("recurrente_eur") is not None and fila.get("recurrente_eur") is not None:
                fila["ahorro_recurrente_eur"] = diferencia(
                    actual["recurrente_eur"], fila["recurrente_eur"]
                )["ahorro_eur"]
        alternativas.append(fila)

    alternativas.sort(key=lambda f: f["total_eur"])
    filas = ([actual] if actual else []) + alternativas
    ganadoras = mejores(filas, "total_eur") if alternativas else []
    recurrentes = mejores(filas, "recurrente_eur") if alternativas else []
    ventaja = None
    siguientes = []
    if alternativas and len(filas) > 1:
        primera, segunda = sorted(f["total_eur"] for f in filas)[:2]
        ventaja = diferencia(segunda, primera)["ahorro_eur"]
        if primera != segunda:
            siguientes = [f["nombre"] for f in filas if f["total_eur"] == segunda]
    avisos = []
    if not actual:
        avisos.append("Falta el coste de mantener el contrato para el mismo periodo.")
    if not alternativas:
        avisos.append("No hay alternativas comparables que cumplan los requisitos.")
    if pendientes:
        avisos.append("La clasificación solo incluye opciones con costes y requisitos resueltos.")
    if datos.get("condiciones_confirmadas") is not True:
        avisos.append("Confirma perfil común, vigencia, precios y requisitos antes de decidir.")
    anual_incompleto = objetivo == "anual" and fin != sumar_meses(inicio, 12)
    if anual_incompleto:
        avisos.append("El periodo no cubre exactamente doce meses. No proyectes el ahorro anual.")
    consulta = fecha(datos, "fecha_decision") if "fecha_decision" in datos else date.today()
    historico = (
        "perfil_datadis" in datos
        or (consulta - inicio).days > 1
        or (referencia or {}).get("origen") == "factura"
    )
    if datos.get("perfil_datadis", {}).get("provisional"):
        avisos.append(
            "Perfil provisional por lecturas estimadas, método desconocido o territorio supuesto."
        )
    if historico:
        avisos.append("El periodo observado no acredita el coste futuro de renovar el contrato.")
    if not alternativas:
        decision = "pendiente" if pendientes else "sin_alternativas"
    elif not actual:
        decision = "solo_orden"
    elif anual_incompleto or historico:
        decision = "solo_periodo"
    elif avisos:
        decision = "pendiente"
    elif actual["nombre"] not in ganadoras:
        decision = "cambiar"
    elif len(ganadoras) > 1:
        decision = "empate"
    else:
        decision = "mantener"
    confianza = "limitada" if avisos else "alta"
    if recurrentes and set(ganadoras) != set(recurrentes):
        avisos.append("La opción más económica cambia al retirar promociones y gastos de cambio.")
        if confianza == "alta":
            confianza = "media"
    resultado = {
        "inicio": inicio.isoformat(),
        "fin": fin.isoformat(),
        "objetivo": objetivo,
        "decision": decision,
        "confianza": confianza,
        "mejores": ganadoras,
        "segundas": siguientes,
        "ventaja_sobre_segunda_eur": ventaja,
        "mejores_sin_promociones_ni_cambio": recurrentes,
        "actual": actual,
        "alternativas": alternativas,
        "pendientes": pendientes,
        "excluidas": excluidas,
        "avisos": avisos,
    }
    if "perfil_datadis" in datos and "comparables" in datos:
        # Contar solo las alternativas que llegaron a simularse, sin la referencia.
        motivos = {f.get("nombre"): f.get("motivo") for f in pendientes + excluidas}
        elegibles = {f["nombre"] for f in alternativas}
        descartes = [
            {"nombre": o["nombre"], "motivo": motivos[o["nombre"]]}
            for o in ofertas
            if o["nombre"] not in elegibles
        ]
        resultado["seleccion"] = {
            "simuladas": len(ofertas),
            "elegibles": len(alternativas),
            "simuladas_fuera_de_clasificacion": descartes,
        }
        if "cobertura_cnmc" in datos:
            resultado["seleccion"]["cnmc"] = datos["cobertura_cnmc"]
        if ganadoras:
            sujeto = ", ".join(ganadoras)
            verbo = "habría tenido" if len(ganadoras) == 1 else "habrían empatado con"
            resultado["conclusion_historica"] = (
                f"{sujeto} {verbo} el menor coste simulado entre las opciones evaluadas "
                f"del {inicio + timedelta(days=1):%d/%m/%Y} al {fin:%d/%m/%Y}. "
                "Para decidir sobre la renovación hay que comparar las condiciones futuras."
            )
    return resultado


def main():
    try:
        datos = json.load(sys.stdin, parse_float=Decimal)
        print(json.dumps(recomendar(datos), ensure_ascii=False, indent=2, default=str))
        return 0
    except (ErrorComparacion, ErrorSolar) as error:
        mensaje = str(error)
    except (ValueError, TypeError, AttributeError, KeyError, DecimalException, OverflowError):
        mensaje = "Comprueba los campos y las cantidades de la comparación."
    print(json.dumps({"error": mensaje}, ensure_ascii=False), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

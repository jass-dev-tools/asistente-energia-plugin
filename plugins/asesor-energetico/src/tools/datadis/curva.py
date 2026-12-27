"""Lecturas horarias de energía activa. Conserva los huecos sin imputar consumos."""

import calendar
import csv
import re
import unicodedata
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from . import ErrorDatadis

ZONAS = {"peninsula": "Europe/Madrid", "canarias": "Atlantic/Canary"}


def primer_dia(mes):
    if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", mes) or mes.startswith("0000"):
        raise ErrorDatadis("Indica el mes en formato AAAA-MM.")
    return date.fromisoformat(mes + "-01")


def meses(desde, hasta):
    mes = primer_dia(desde)
    fin = primer_dia(hasta or desde)
    if fin < mes:
        raise ErrorDatadis("El mes final precede al inicial.")
    while mes < fin:
        yield mes.isoformat()[:7]
        mes += timedelta(days=calendar.monthrange(mes.year, mes.month)[1])
    yield fin.isoformat()[:7]


def _fecha(valor):
    for formato in ("%Y/%m/%d", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(str(valor).strip(), formato).date()
        except ValueError:
            continue
    raise ErrorDatadis("Revisa la fecha de las lecturas.")


def _kwh(valor):
    texto = str(valor).strip().replace(",", ".")
    if not re.fullmatch(
        r"[+-]?(?:[0-9]{1,24}(?:\.[0-9]{1,24})?|\.[0-9]{1,24})(?:[eE][+-]?[0-9]{1,3})?", texto
    ):
        raise ErrorDatadis("formato inválido")
    medida = Decimal(texto)
    if medida.is_zero():
        return Decimal(0)
    if medida < 0 or medida >= 10**9:
        raise ErrorDatadis("fuera de rango")
    exacta = medida.quantize(Decimal("1e-12"))
    if exacta != medida:
        raise ErrorDatadis("precisión no admitida")
    return medida


def _medida(fila, campo):
    # Las respuestas usan tanto consumptionKWh como consumptionkWh.
    valores = {
        _kwh(valor)
        for clave, valor in fila.items()
        if clave.lower() == campo.lower() and valor is not None and str(valor).strip()
    }
    if len(valores) > 1:
        raise ErrorDatadis("valores contradictorios")
    if not valores and campo == "consumptionkWh":
        raise ErrorDatadis("medida ausente")
    return valores.pop() if valores else None


def normalizar(fila, *, parcial=False):
    fecha = _fecha(fila.get("date"))
    hora = re.fullmatch(r"([0-9]{1,2})(?::00(?::00)?)?", str(fila.get("time")).strip())
    if not hora or not 1 <= int(hora[1]) <= 24:
        raise ErrorDatadis("Se necesitan horas de cierre de 1 a 24, sin fracciones.")
    resultado = {
        "date": fecha.isoformat(),
        "time": int(hora[1]),
        "obtainMethod": _metodo(fila.get("obtainMethod")),
    }
    for campo, nombre in (("consumptionkWh", "consumo"), ("surplusEnergykWh", "excedentes")):
        try:
            resultado[campo] = _medida(fila, campo)
        except ErrorDatadis as error:
            if not parcial:
                raise ErrorDatadis(
                    f"Revisa {nombre} del {fecha}, hora {hora[1]} ({error})."
                ) from None
            resultado[campo] = None
            resultado.setdefault("incidencias", {})[nombre] = str(error)
    return resultado


def _metodo(valor):
    texto = str(valor).strip().lower()
    if texto in ("real", "r"):
        return "real"
    if texto in ("estimado", "estimada", "e", "estimated"):
        return "estimada"
    return "desconocido"


def _etiqueta(nombre):
    texto = unicodedata.normalize("NFKD", nombre.lower())
    return re.sub("[^a-z0-9]", "", texto)


def leer_csv(ruta):
    """Descarta identificadores tras comprobar que hay un único suministro."""
    try:
        try:
            contenido = ruta.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            contenido = ruta.read_text(encoding="cp1252")
        lineas = contenido.splitlines()
        if not lineas:
            raise ErrorDatadis("El CSV está vacío.")
        separador = max((";", ",", "\t"), key=lineas[0].count)
        lector = csv.reader(lineas, delimiter=separador, strict=True)
        campos = [_etiqueta(c) for c in next(lector)]
        if len(set(campos)) != len(campos):
            raise ErrorDatadis("El CSV contiene columnas duplicadas.")
        nombres = {
            "date": ("fecha", "date"),
            "time": ("hora", "time"),
            "consumptionkWh": ("consumokwh", "consumptionkwh", "aekwh"),
            "surplusEnergykWh": ("excedenteskwh", "energiaexcedentariakwh", "surplusenergykwh"),
            "obtainMethod": ("metodoobtencion", "metododeobtencion", "obtainmethod"),
        }
        columnas = {}
        for campo, etiquetas in nombres.items():
            presentes = set(campos).intersection(etiquetas)
            if len(presentes) > 1:
                raise ErrorDatadis("Hay columnas de medida ambiguas en el CSV.")
            if presentes:
                columnas[campo] = presentes.pop()
        if not {"date", "time", "consumptionkWh"} <= columnas.keys():
            raise ErrorDatadis("El CSV necesita Fecha, Hora y Consumo_kWh.")
        suministros, filas = set(), []
        for fila in lector:
            if not fila:
                continue
            if len(fila) != len(campos):
                raise ErrorDatadis("Revisa el separador o las columnas del CSV.")
            datos = dict(zip(campos, fila))
            if "cups" in datos:
                suministros.add(datos["cups"].strip().upper())
                if len(suministros) > 1 or "" in suministros:
                    raise ErrorDatadis("Comprueba que el CSV contiene un único suministro.")
            filas.append(normalizar({k: datos[v] for k, v in columnas.items()}))
        if not filas:
            raise ErrorDatadis("El CSV no contiene lecturas.")
        return filas
    except (OSError, UnicodeError, csv.Error):
        raise ErrorDatadis("No se pudo leer el CSV local.") from None


def _esperadas(inicio, fin, zona):
    local = ZoneInfo(ZONAS[zona])
    hora = datetime.combine(inicio, datetime.min.time(), local).astimezone(UTC)
    limite = datetime.combine(fin, datetime.min.time(), local).astimezone(UTC)
    while hora < limite:
        reloj = hora.astimezone(local)
        yield reloj.date().isoformat(), reloj.hour + 1
        hora += timedelta(hours=1)


def resumir(filas, mes, zona, detalle=False):
    inicio = primer_dia(mes)
    fin = inicio + timedelta(days=calendar.monthrange(inicio.year, inicio.month)[1])
    return {"mes": mes, **resumir_intervalo(filas, inicio, fin, zona, detalle)}


def resumir_intervalo(filas, inicio, fin, zona, detalle=False):
    """Desde la medianoche local de inicio hasta la de fin, excluida esta última."""
    previstas = Counter(_esperadas(inicio, fin, zona))
    observadas = Counter((f["date"], f["time"]) for f in filas)
    if observadas - previstas:
        raise ErrorDatadis(
            "Hay horas duplicadas, fuera de mes o incompatibles con la zona horaria."
        )
    faltan = previstas - observadas
    consumos = [f["consumptionkWh"] for f in filas if f["consumptionkWh"] is not None]
    excedentes = [f["surplusEnergykWh"] for f in filas if f["surplusEnergykWh"] is not None]
    sin_consumo = {f["date"] for f in filas if f["consumptionkWh"] is None}
    incidencias = [
        {"fecha": f["date"], "hora": f["time"], "campo": campo, "motivo": motivo}
        for f in filas
        for campo, motivo in f.get("incidencias", {}).items()
    ]
    resultado = {
        "zona": ZONAS[zona],
        "horas_esperadas": previstas.total(),
        "horas_recibidas": len(filas),
        "horas_faltantes": faltan.total(),
        "dias_incompletos": sorted({d for d, _ in faltan} | sin_consumo),
        "horas_con_consumo_medido": len(consumos),
        "incidencias_medidas": len(incidencias),
        "primeras_incidencias": incidencias[:5],
        "horas_estimadas": sum(f["obtainMethod"] == "estimada" for f in filas),
        "horas_metodo_desconocido": sum(f["obtainMethod"] == "desconocido" for f in filas),
        "consumo_kwh": sum(consumos) if len(consumos) == previstas.total() else None,
        "subtotal_kwh": sum(consumos) if 0 < len(consumos) < previstas.total() else None,
        "excedentes_kwh": sum(excedentes) if len(excedentes) == previstas.total() else None,
        "subtotal_excedentes_kwh": sum(excedentes)
        if 0 < len(excedentes) < previstas.total()
        else None,
        "horas_con_excedentes_medidos": len(excedentes),
    }
    if detalle:
        resultado["lecturas"] = sorted(filas, key=lambda f: (f["date"], f["time"]))
    return resultado

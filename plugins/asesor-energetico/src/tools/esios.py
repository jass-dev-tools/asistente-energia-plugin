"""Consulta explícita del archivo público de precios horarios PVPC de Red Eléctrica."""

import json
import os
from calendar import monthrange
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal, DecimalException
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from src.tools.simulador.autoconsumo import ErrorSolar
from src.tools.simulador.horaria import calcular_tcu, precio_mwh
from src.tools.simulador.periodos_2_0td import TERRITORIOS

_ARCHIVO = "/archives/70/download_json"
_LIMITE = 512 * 1024


class ErrorPrecios(ValueError):
    """Fallo de consulta o de cobertura sin incluir el cuerpo de la respuesta."""


def _descargar(host, ruta, etiqueta, cabeceras=None):
    conexion = HTTPSConnection(host, timeout=20)
    try:
        if cabeceras:
            conexion.request("GET", ruta, headers=cabeceras)
        else:
            conexion.request("GET", ruta)
        respuesta = conexion.getresponse()
        if respuesta.status != 200:
            raise ErrorPrecios(f"{etiqueta} respondió con HTTP {respuesta.status}.")
        datos = respuesta.read(_LIMITE + 1)
        if len(datos) > _LIMITE:
            raise ErrorPrecios(f"La respuesta de {etiqueta} supera el tamaño admitido.")
        return json.loads(datos, parse_float=Decimal)
    except ErrorPrecios:
        raise
    except (OSError, HTTPException, UnicodeError, ValueError, DecimalException, RecursionError):
        raise ErrorPrecios(f"No se pudo leer {etiqueta}.") from None
    finally:
        conexion.close()


def _obtener(dia):
    return _descargar(
        "api.esios.ree.es", f"{_ARCHIVO}?locale=es&date={dia.isoformat()}", f"ESIOS de {dia}"
    )


def _medianoche(dia):
    return datetime.combine(dia, time.min, ZoneInfo("Europe/Madrid")).astimezone(UTC)


def _indicador(desde, hasta):
    clave = os.environ.get("ESIOS_API_KEY")
    if not clave:
        raise ErrorPrecios(
            "Aporta la serie con TCU y excedentes, configura ESIOS_API_KEY para el indicador 1739 o elige --excedentes-luzfija."
        )
    parametros = urlencode(
        {
            "start_date": _medianoche(desde).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "end_date": (_medianoche(hasta + timedelta(days=1)) - timedelta(seconds=1)).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
        }
    )
    datos = _descargar(
        "api.esios.ree.es", "/indicators/1739?" + parametros, "ESIOS 1739", {"x-api-key": clave}
    )
    indicador = datos["indicator"]
    if (
        indicador["id"] != 1739
        or indicador["magnitud"] != [{"name": "Precio €/MWh", "id": 23}]
        or indicador["tiempo"] != [{"name": "Hora", "id": 4}]
    ):
        raise ValueError
    for fila in indicador["values"]:
        instante = datetime.fromisoformat(fila["datetime_utc"])
        if fila["geo_id"] != 3 or instante.utcoffset() != timedelta(0):
            raise ValueError
        yield instante, precio_mwh(fila["value"])


def _luzfija(desde, hasta):
    # Serie nacional, calendario de Madrid. No se envía el territorio del usuario.
    mes = desde.strftime("%Y-%m")
    datos = _descargar("luzfija.es", f"/data/surplus/8741/{mes}.json", f"LuzFija 1739 de {mes}")
    if (
        datos["schema_version"] != 2
        or datos["indicator"] != 1739
        or datos["geo_id"] != 8741
        or datos["unit"] != "EUR/kWh"
        or datos["epoch_unit"] != "s"
        or datos["timezone"] != "Europe/Madrid"
        or datos["meta"]["heuristic_applied"] is not False
    ):
        raise ValueError
    dia = desde
    while dia <= hasta:
        for marca, valor in datos["days"][dia.isoformat()]:
            if type(marca) is not int:
                raise ValueError
            instante = datetime.fromtimestamp(marca, UTC)
            if instante.astimezone(ZoneInfo("Europe/Madrid")).date() != dia:
                raise ValueError
            yield instante, precio_mwh(valor, desde_kwh=True)
        dia += timedelta(days=1)


def _excedentes(desde, hasta, luzfija):
    leer = _luzfija if luzfija else _indicador
    serie = {}
    while desde <= hasta:
        fin = min(hasta, desde.replace(day=monthrange(desde.year, desde.month)[1]))
        inicio, limite = _medianoche(desde), _medianoche(fin + timedelta(days=1))
        try:
            n = 0
            for instante, precio in leer(desde, fin):
                if (
                    not inicio <= instante < limite
                    or instante in serie
                    or instante.minute
                    or instante.second
                    or instante.microsecond
                ):
                    raise ValueError
                serie[instante] = precio
                n += 1
            if n != (limite - inicio) // timedelta(hours=1):
                raise ValueError
        except ErrorPrecios:
            raise
        except (ValueError, KeyError, TypeError, OSError, DecimalException, OverflowError):
            raise ErrorPrecios(
                f"Indicador 1739 incompleto o inválido de {desde} a {fin}."
            ) from None
        desde = fin + timedelta(days=1)
    return serie


def _dia(datos, dia, territorio, excedentes=None):
    filas = datos.get("PVPC") if isinstance(datos, dict) else None
    zona = ZoneInfo("Europe/Madrid")
    inicio = _medianoche(dia)
    fin = _medianoche(dia + timedelta(days=1))
    n = (fin - inicio) // timedelta(hours=1)
    if not isinstance(filas, list) or len(filas) != n:
        raise ErrorPrecios(f"ESIOS no cubre las {n} horas de {dia}.")
    campo = "CYM" if territorio in ("ceuta", "melilla") else "PCB"
    instantes = [inicio + timedelta(hours=i) for i in range(n)]
    locales = [i.astimezone(zona).hour for i in instantes]
    etiquetas = [f.get("Hora") for f in filas if isinstance(f, dict)]
    # Algunos archivos numeran de forma correlativa hasta 24-25 en otoño.
    if etiquetas not in (
        [f"{h:02d}-{h + 1:02d}" for h in locales],
        [f"{h:02d}-{h + 1:02d}" for h in range(n)],
    ):
        raise ErrorPrecios(f"Secuencia de horas de ESIOS incorrecta para {dia}.")
    precios = []
    for instante, fila in zip(instantes, filas):
        if fila.get("Dia") != dia.strftime("%d/%m/%Y") or fila.get(campo) is None:
            raise ErrorPrecios(f"Falta la fecha o el precio {campo} de ESIOS para {dia}.")
        precio = {"inicio": instante.isoformat(), "precio": fila[campo]}
        try:
            if excedentes is not None:
                precio.update(
                    tcu=calcular_tcu(fila[campo], fila.get("TEU" + campo)),
                    excedentes=excedentes[instante],
                )
        except (ErrorSolar, KeyError, DecimalException):
            raise ErrorPrecios(f"Revisa el TCU y los excedentes de {dia}.") from None
        precios.append(precio)
    return precios


def consultar(desde, hasta, territorio, *, con_vertidos=False, luzfija=False):
    """Las curvas y los identificadores del suministro permanecen en local."""
    if territorio not in TERRITORIOS or hasta < desde:
        raise ErrorPrecios("Revisa las fechas y el territorio del PVPC.")
    if territorio == "canarias":
        raise ErrorPrecios("Para Canarias aporta el PVPC con instantes y desfases verificados.")
    excedentes = _excedentes(desde, hasta, luzfija) if con_vertidos else None
    origen = "ESIOS · archivo 70"
    if con_vertidos:
        origen += " · indicador 1739" + (" vía LuzFija" if luzfija else "")
    precios = []
    dia = desde
    while dia <= hasta:
        precios.extend(_dia(_obtener(dia), dia, territorio, excedentes))
        dia += timedelta(days=1)
    return {
        "modalidad": "pvpc",
        "territorio": territorio,
        "unidad": "€/MWh",
        "fuente": f"{origen} · {datetime.now(UTC).isoformat()}",
        "precios": precios,
    }

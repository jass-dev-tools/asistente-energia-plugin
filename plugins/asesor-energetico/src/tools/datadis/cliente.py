"""Consultas HTTPS al servicio privado de Datadis para suministros propios."""

import json
import re
import time
from decimal import Decimal
from email.utils import parsedate_to_datetime
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlencode

from . import ErrorDatadis

HOST = "datadis.es"
LOGIN = "/nikola-auth/tokens/login"
BASE = "/api-private/api/"
LIMITE = 4 * 1024 * 1024


def _limite(espera):
    aviso = "Datadis ha limitado las consultas (HTTP 429)."
    if espera and re.fullmatch(r"[0-9]{1,9}", espera):
        return f"{aviso} Espera al menos {int(espera)} segundos antes de volver a consultar."
    if espera:
        try:
            fecha = parsedate_to_datetime(espera)
            if fecha.tzinfo:
                return f"{aviso} Vuelve a consultar a partir de {fecha.isoformat()}."
        except (ValueError, TypeError, OverflowError):
            pass
    return f"{aviso} No se ha indicado el plazo de espera. Evita repetir la petición."


def _solicitar(ruta, *, datos=None, token=None):
    conexion = HTTPSConnection(HOST, timeout=30)
    cabeceras = {"Accept": "application/json, text/plain"}
    cuerpo = None
    if datos is not None:
        cabeceras["Content-Type"] = "application/x-www-form-urlencoded"
        cuerpo = urlencode(datos).encode("ascii")
    if token:
        cabeceras["Authorization"] = "Bearer " + token
    try:
        # El cliente HTTP no sigue redirecciones ni reenvía secretos a otros dominios.
        conexion.request("POST" if cuerpo else "GET", ruta, cuerpo, cabeceras)
        respuesta = conexion.getresponse()
        if respuesta.status in (401, 403):
            raise ErrorDatadis("Datadis ha rechazado el acceso. Revisa tu cuenta y permisos.")
        if respuesta.status == 429:
            raise ErrorDatadis(_limite(respuesta.getheader("Retry-After")))
        if respuesta.status != 200:
            raise ErrorDatadis(f"Datadis ha respondido con estado HTTP {respuesta.status}.")
        contenido = respuesta.read(LIMITE + 1)
        if len(contenido) > LIMITE:
            raise ErrorDatadis("La respuesta de Datadis supera el tamaño previsto.")
        return contenido.decode("utf-8-sig").strip()
    except (OSError, HTTPException, UnicodeError):
        raise ErrorDatadis("No se pudo completar la conexión segura con Datadis.") from None
    finally:
        conexion.close()


def autenticar(usuario, clave):
    if not usuario or not clave:
        raise ErrorDatadis("Faltan datos de acceso a Datadis.")
    token = _solicitar(LOGIN, datos={"username": usuario, "password": clave})
    if not re.fullmatch(r"[A-Za-z0-9._~+/=-]{20,8192}", token):
        raise ErrorDatadis("Datadis no devolvió un token válido. Revisa el acceso a tu cuenta.")
    return token


def _leer(ruta, token, campo):
    texto = _solicitar(BASE + ruta, token=token)
    try:
        datos = json.loads(texto, parse_float=Decimal)
    except ValueError:
        raise ErrorDatadis("Respuesta de Datadis ilegible.") from None
    if not isinstance(datos, dict) or not isinstance(datos.get(campo), list):
        raise ErrorDatadis("La respuesta de Datadis tiene un formato inesperado.")
    filas = datos[campo]
    errores = datos.get("distributorError", [])
    if errores is None:
        errores = []
    if not isinstance(errores, list) or not all(isinstance(f, dict) for f in filas):
        raise ErrorDatadis("Revisa el formato de la respuesta de Datadis.")
    return filas, len(errores)


def suministros(token):
    filas, errores = _leer("get-supplies-v2", token, "supplies")
    unicos = {}
    for fila in filas:
        cups = fila.get("cups")
        if not isinstance(cups, str) or not cups.strip():
            raise ErrorDatadis("Hay un suministro sin identificar.")
        unicos[cups] = fila
    return list(unicos.values()), errores


def consumos(token, suministro, mes):
    if not suministro.get("distributorCode") or not suministro.get("pointType"):
        raise ErrorDatadis("Falta la distribuidora o el tipo de punto en Datadis.")
    periodo = mes.replace("-", "/")
    params = urlencode(
        {
            "cups": suministro["cups"],
            "distributorCode": suministro["distributorCode"],
            "pointType": suministro["pointType"],
            "startDate": periodo,
            "endDate": periodo,
            "measurementType": 0,
            "t": str(int(time.time())),
        }
    )
    filas, errores = _leer("get-consumption-data-v2?" + params, token, "timeCurve")
    if errores:
        raise ErrorDatadis("La distribuidora ha indicado errores al consultar las lecturas.")
    if any(f.get("cups") != suministro["cups"] for f in filas):
        raise ErrorDatadis("Las lecturas no corresponden al suministro solicitado.")
    return filas

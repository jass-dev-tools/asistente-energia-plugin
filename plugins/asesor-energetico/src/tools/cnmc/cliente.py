"""Cliente de solo lectura para el comparador público de electricidad."""

import json
from datetime import UTC, datetime
from http.client import HTTPException
from math import isfinite
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

from .consulta import ErrorConsulta

BASE = "https://comparador.cnmc.gob.es/"
LIMITE = 8 * 1024 * 1024
# Pares verificados (marca y razón social) y dominio de su ficha comercial.
# https://niba.es/aviso-legal
MARCAS = {("niba", "fastlight, s.l."): "niba.es", ("niba", "fastlight, s.l.u."): "niba.es"}


class SinRedirecciones(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def obtener(ruta, params):
    url = BASE + "api/publico/" + ruta + "?" + urlencode(params)
    try:
        with build_opener(SinRedirecciones()).open(url, timeout=30) as respuesta:
            contenido = respuesta.read(LIMITE + 1)
        if len(contenido) > LIMITE:
            raise ErrorConsulta("La respuesta supera el límite de tamaño.")
        return json.loads(contenido)
    except HTTPError as error:
        raise ErrorConsulta(f"La CNMC respondió con HTTP {error.code}.") from None
    except (OSError, HTTPException, UnicodeError, json.JSONDecodeError):
        raise ErrorConsulta("No se pudo obtener una respuesta válida de la CNMC.") from None


def indicador(valor):
    if valor in (True, "true", "S", "1"):
        return True
    if valor in (False, "false", "N", "0"):
        return False
    return None


def importe(valor):
    if valor is None:
        return None
    try:
        n = float(str(valor).replace(",", "."))
    except ValueError:
        raise ErrorConsulta("La CNMC ha devuelto un importe inválido.") from None
    if not isfinite(n) or n < 0:
        raise ErrorConsulta("Importe fuera de rango.")
    return n


def normalizar(fila):
    if (
        not isinstance(fila, dict)
        or type(fila.get("id")) is not int
        or not all(
            isinstance(fila.get(k), str) and fila[k].strip() for k in ("comercializadora", "oferta")
        )
    ):
        raise ErrorConsulta("Ficha de oferta incompleta en la respuesta de la CNMC.")
    return {
        "id": fila["id"],
        "comercializadora": fila["comercializadora"],
        "tarifa": fila["oferta"],
        "tipo": fila.get("tipoElectricidad"),
        "importe_periodo_eur": importe(fila.get("importePrimerAnio")),
        "compensa_excedentes": indicador(fila.get("autoconsumo")),
        "penalizacion": indicador(fila.get("penalizacion")),
        "servicios_adicionales": indicador(fila.get("serviciosAdicionales")),
        "validez": fila.get("validez"),
    }


def validar_empresa(oferta, empresa, enlace):
    marca = oferta["comercializadora"].strip().casefold()
    razon = (empresa or "").strip().casefold()
    if empresa and razon != marca:
        dominio = MARCAS.get((marca, razon))
        if not dominio or not enlace or urlsplit(enlace).hostname != dominio:
            raise ErrorConsulta("La ficha no coincide con la oferta seleccionada.")


def detalle(params, oferta):
    extras = {"idOferta": oferta["id"]}
    for campo, parametro in [
        ("penalizacion", "permanencia"),
        ("servicios_adicionales", "serviciosAdicionales"),
    ]:
        if oferta[campo] is not None:
            extras[parametro] = 1 if oferta[campo] else 2
    datos = obtener("oferta", {**params, **extras})
    if not isinstance(datos, dict) or not isinstance(datos.get("caracteristicas"), dict):
        raise ErrorConsulta("La ficha de la oferta no está disponible.")
    identidad = datos.get("datosOferta") or {}
    nombre = identidad.get("nombreOferta")
    empresa = identidad.get("nombreComercializadora")
    if not nombre or nombre.strip() != oferta["tarifa"].strip():
        raise ErrorConsulta("La ficha no coincide con la oferta seleccionada.")
    info = datos["caracteristicas"]
    enlace = info.get("webOferta") or ""
    url = urlsplit(enlace)
    if url.scheme != "https" or not url.hostname or url.username is not None:
        enlace = None
    validar_empresa(oferta, empresa, enlace)
    return {
        "empresa_ficha": empresa,
        "condiciones": info.get("caracteristicas"),
        "limitaciones": info.get("limitaciones"),
        "validez": info.get("periodoValidez"),
        "penalizacion": info.get("condicionesPenalizacion"),
        "revision": info.get("condicionesRevisionPrecios"),
        "periodicidad_revision": info.get("periocidadRevisionPrecios")
        or info.get("periodicidadRevisionPrecios"),
        "servicios_obligatorios": info.get("serviciosObligatorios"),
        "servicios_opcionales": info.get("serviciosNoObligatorios"),
        "informacion_adicional": info.get("infoAdicional"),
        "web_oferta": enlace,
        "desglose_electricidad": datos.get("datosElectricidadPrimerAnio"),
        "desglose_total": datos.get("datosGeneralesPrimerAnio"),
    }


def consultar(params, resumen, id_oferta=None):
    datos = obtener("ofertas/electricidad", params)
    if (
        not isinstance(datos, dict)
        or not isinstance(datos.get("resultadoComparador"), list)
        or datos.get("errorGestor")
    ):
        raise ErrorConsulta("La CNMC no ha devuelto un listado válido.")
    for i, kwh in enumerate(resumen["kwh_consulta"].values(), 1):
        if datos.get(f"consumo{i}") != kwh:
            raise ErrorConsulta("La CNMC no confirmó los consumos por franja solicitados.")
    ofertas = [normalizar(fila) for fila in datos["resultadoComparador"]]
    if resumen["periodo"] == "anual":
        for oferta, fila in zip(ofertas, datos["resultadoComparador"]):
            # La CNMC utiliza cero cuando no estima el segundo año.
            oferta["segundo_anio_eur"] = importe(fila.get("importeSegundoAnio")) or None
    resultado = {
        "fuente": BASE,
        "consultado_utc": datetime.now(UTC).isoformat(),
        "perfil": resumen,
        "avisos_cnmc": datos.get("avisos"),
        "total": len(ofertas),
        "compensacion": {
            clave: sum(o["compensa_excedentes"] is estado for o in ofertas)
            for clave, estado in (("si", True), ("no", False), ("sin_confirmar", None))
        },
    }
    if id_oferta is not None:
        candidatas = [o for o in ofertas if o["id"] == id_oferta]
        if len(candidatas) != 1:
            raise ErrorConsulta("El identificador no corresponde a una única oferta del listado.")
        resultado["oferta"] = candidatas[0]
        resultado["detalle"] = detalle(params, candidatas[0])
    else:
        resultado["ofertas"] = ofertas
    return resultado

"""Una cuenta personal en el llavero nativo del usuario actual de macOS."""

import json
import secrets
import sys
import warnings
from getpass import GetPassWarning, getpass

from . import ErrorDatadis

SERVICIO = "asistente-energia.datadis"
CUENTA = "personal"


def _llavero():
    if sys.platform != "darwin":
        raise ErrorDatadis("El llavero de esta integración necesita macOS. Puedes usar un CSV.")
    from keyring.backends.macOS import Keyring

    return Keyring()


def pedir():
    if not sys.stdin.isatty():
        raise ErrorDatadis("Configura el acceso en una terminal interactiva local.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        return getpass("Usuario de Datadis (oculto) ").strip(), getpass("Contraseña (oculta) ")


def guardar(usuario, clave):
    try:
        almacen = _llavero()
        previo = almacen.get_password(SERVICIO, CUENTA)
        espacio = secrets.token_hex(16)
        if previo:
            anterior, _, referencia = json.loads(previo)
            if anterior == usuario and isinstance(referencia, str) and referencia:
                espacio = referencia
        registro = json.dumps([usuario, clave, espacio])
        almacen.set_password(SERVICIO, CUENTA, registro)
    except Exception:  # noqa: BLE001
        raise ErrorDatadis("No se pudo guardar la cuenta en el llavero de macOS.") from None


def leer():
    try:
        registro = _llavero().get_password(SERVICIO, CUENTA)
        if registro:
            usuario, clave, espacio = json.loads(registro)
            if all(isinstance(v, str) and v for v in (usuario, clave, espacio)):
                return usuario, clave, espacio
    except Exception:  # noqa: BLE001
        raise ErrorDatadis("No se pudo leer el llavero. Revisa los permisos de macOS.") from None
    raise ErrorDatadis("Falta configurar la cuenta. Ejecuta el comando configurar en tu terminal.")

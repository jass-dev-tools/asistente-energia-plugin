"""Caché privada y temporal de lecturas normalizadas, separada por cuenta."""

import hashlib
import json
import os
import tempfile
import time
from pathlib import Path

from . import ErrorDatadis
from .curva import normalizar, primer_dia


def validar_lectura(fila):
    """Revalidar los campos públicos, incluidas las incidencias de medidas descartadas."""
    lectura = normalizar(fila, parcial=True)
    motivos = {
        "formato inválido",
        "fuera de rango",
        "precisión no admitida",
        "valores contradictorios",
        "medida ausente",
    }
    for campo, nombre in (("consumptionkWh", "consumo"), ("surplusEnergykWh", "excedentes")):
        motivo = fila.get("incidencias", {}).get(nombre)
        if lectura[campo] is None and motivo in motivos:
            lectura.setdefault("incidencias", {})[nombre] = motivo
    return lectura


def referencia(espacio, cups):
    # La clave aleatoria de la instalación solo vive en el llavero.
    return hashlib.blake2b(cups.encode(), key=espacio.encode(), digest_size=8).hexdigest()


def carpeta():
    return Path.home() / "Library" / "Caches" / "asistente-energia" / "datadis"


def ruta(espacio, cups, mes):
    primer_dia(mes)
    return carpeta() / f"{referencia(espacio, cups)}-{mes}.json"


def leer(archivo, *, incluir_caducada=False):
    try:
        if archivo.is_symlink() or not archivo.is_file():
            return None
        if not incluir_caducada and not 0 <= time.time() - archivo.stat().st_mtime < 86400:
            return None
        datos = json.loads(archivo.read_text(encoding="utf-8"))
        if isinstance(datos, list) and datos:
            return [validar_lectura(f) for f in datos]
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    return None


def guardar(archivo, filas):
    carpeta = archivo.parent
    try:
        carpeta.mkdir(mode=0o700, parents=True, exist_ok=True)
        if carpeta.is_symlink() or carpeta.stat().st_mode & 0o077:
            return False
        with tempfile.NamedTemporaryFile(mode="w", dir=carpeta, delete=False) as temporal:
            try:
                json.dump([validar_lectura(f) for f in filas], temporal, default=str)
                temporal.close()
                os.replace(temporal.name, archivo)
            finally:
                Path(temporal.name).unlink(missing_ok=True)
        return True
    except (OSError, ErrorDatadis):
        return False

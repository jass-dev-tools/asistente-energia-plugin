"""Histórico horario privado de Datadis. Cada actualización mensual es atómica."""

import re
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager, suppress
from datetime import timedelta
from pathlib import Path

from . import ErrorDatadis, cache, curva

_ARCHIVO = re.compile(r"([0-9a-f]{16})-([0-9]{4}-[0-9]{2})\.json")
_CALIDAD = {"real": 2, "desconocido": 1, "estimada": 0}


def ruta():
    return (
        Path.home()
        / "Library"
        / "Application Support"
        / "asistente-energia"
        / "datadis"
        / "historial.sqlite3"
    )


@contextmanager
def _abrir(*, escribir=False):
    archivo = ruta()
    try:
        if escribir:
            archivo.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if archivo.parent.is_symlink() or archivo.is_symlink():
            raise ErrorDatadis("Revisa la ubicación del histórico local.")
        if not escribir and not archivo.exists():
            yield None
            return
        if archivo.parent.stat().st_mode & 0o077:
            raise ErrorDatadis("El directorio del histórico debe ser privado.")
        if escribir:
            with suppress(FileExistsError):
                archivo.touch(mode=0o600, exist_ok=False)
        if not archivo.is_file() or archivo.stat().st_mode & 0o077:
            raise ErrorDatadis("Revisa los permisos del histórico local.")
        modo = "rw" if escribir else "ro"
        with closing(sqlite3.connect(f"{archivo.as_uri()}?mode={modo}", uri=True)) as db, db:
            db.execute("BEGIN IMMEDIATE" if escribir else "BEGIN")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0 and escribir:
                db.execute("""CREATE TABLE suministros (
                    ref TEXT PRIMARY KEY, zona TEXT NOT NULL
                ) WITHOUT ROWID""")
                db.execute("""CREATE TABLE lecturas (
                    ref TEXT, mes TEXT, fecha TEXT, hora INTEGER, orden INTEGER,
                    consumo_kwh TEXT, excedentes_kwh TEXT, metodo TEXT NOT NULL,
                    error_consumo TEXT, error_excedentes TEXT,
                    PRIMARY KEY (ref, mes, fecha, hora, orden)
                ) WITHOUT ROWID""")
                db.execute("PRAGMA user_version = 1")
            elif version != 1:
                raise ErrorDatadis("Versión de histórico desconocida. Revisa la base local.")
            yield db
    except (OSError, sqlite3.Error):
        raise ErrorDatadis("No se pudo acceder al histórico local de Datadis.") from None


def _leer(db, ref, mes):
    if db is None:
        return []
    registros = db.execute(
        """SELECT fecha, hora, consumo_kwh, excedentes_kwh, metodo, error_consumo, error_excedentes
           FROM lecturas WHERE ref = ? AND mes = ? ORDER BY fecha, hora, orden""",
        (ref, mes),
    )
    return [
        cache.validar_lectura(
            {
                "date": fecha,
                "time": hora,
                "consumptionkWh": consumo,
                "surplusEnergykWh": excedente,
                "obtainMethod": metodo,
                "incidencias": {"consumo": ec, "excedentes": ee},
            }
        )
        for fecha, hora, consumo, excedente, metodo, ec, ee in registros
    ]


def _por_hora(filas):
    # La hora repetida de otoño se identifica por su orden dentro de la curva.
    orden = Counter()
    for fila in filas:
        clave = fila["date"], fila["time"]
        orden[clave] += 1
        yield (*clave, orden[clave]), fila


def _combinar(anterior, nueva, desde_cache):
    # Una caché antigua solo rellena huecos. Una corrección de la API puede
    # sustituir una medida válida de calidad igual o inferior.
    preferida, otra = anterior, nueva
    if not desde_cache and _CALIDAD[nueva["obtainMethod"]] >= _CALIDAD[anterior["obtainMethod"]]:
        preferida, otra = nueva, anterior
    fila = dict(preferida)
    errores = {}
    for campo, nombre in (("consumptionkWh", "consumo"), ("surplusEnergykWh", "excedentes")):
        if fila[campo] is None:
            fila[campo] = otra[campo]
            if fila[campo] is None:
                motivo = preferida.get("incidencias", {}).get(nombre) or otra.get(
                    "incidencias", {}
                ).get(nombre)
                if motivo:
                    errores[nombre] = motivo
            elif nombre == "consumo":
                fila["obtainMethod"] = otra["obtainMethod"]
    fila.pop("incidencias", None)
    if errores:
        fila["incidencias"] = errores
    return fila


def _decimal(valor):
    return str(valor) if valor is not None else None


def _comprobar_zona(db, ref, zona):
    registro = db.execute("SELECT zona FROM suministros WHERE ref = ?", (ref,)).fetchone()
    if registro and registro[0] != zona:
        raise ErrorDatadis("La zona no coincide con la del suministro guardado.")


def guardar(ref, mes, zona, filas, *, desde_cache=False):
    """Devuelve la curva consolidada y el número de horas nuevas."""
    if not re.fullmatch("[0-9a-f]{16}", ref) or zona not in curva.ZONAS:
        raise ErrorDatadis("Referencia o zona local inválida.")
    filas = [cache.validar_lectura(f) for f in filas]
    curva.resumir(filas, mes, zona)
    if not filas:
        return [], 0
    with _abrir(escribir=True) as db:
        _comprobar_zona(db, ref, zona)
        db.execute("INSERT OR IGNORE INTO suministros VALUES (?, ?)", (ref, zona))
        anteriores = dict(_por_hora(_leer(db, ref, mes)))
        nuevas = dict(_por_hora(filas))
        resultado = anteriores.copy()
        cambios = []
        for clave, fila in nuevas.items():
            fecha, hora, orden = clave
            previa = anteriores.get(clave)
            if previa:
                segunda = (fecha, hora, 2)
                # La pareja completa prevalece sobre una hora doble sin desfase UTC.
                if segunda in anteriores and segunda not in nuevas:
                    continue
                if (segunda in anteriores) == (segunda in nuevas):
                    fila = _combinar(previa, fila, desde_cache)
                if fila == previa:
                    continue
            resultado[clave] = fila
            errores = fila.get("incidencias", {})
            cambios.append(
                (
                    ref,
                    mes,
                    fecha,
                    hora,
                    orden,
                    _decimal(fila["consumptionkWh"]),
                    _decimal(fila["surplusEnergykWh"]),
                    fila["obtainMethod"],
                    errores.get("consumo"),
                    errores.get("excedentes"),
                )
            )
        combinadas = [resultado[c] for c in sorted(resultado)]
        curva.resumir(combinadas, mes, zona)
        db.executemany("INSERT OR REPLACE INTO lecturas VALUES (?,?,?,?,?,?,?,?,?,?)", cambios)
        return combinadas, len(resultado) - len(anteriores)


def leer_mes(ref, mes, zona):
    with _abrir() as db:
        if db is not None:
            _comprobar_zona(db, ref, zona)
        return _leer(db, ref, mes)


def intervalo(referencias, inicio, fin):
    """Desde el primer día de consumo hasta el último, ambos incluidos."""
    with _abrir() as db:
        if db is None:
            raise ErrorDatadis("No hay histórico local de Datadis.")
        puntos = [
            (ref, zona)
            for ref, zona in db.execute("SELECT ref, zona FROM suministros")
            if ref in referencias
        ]
        if len(puntos) != 1:
            raise ErrorDatadis("No se pudo vincular la factura con un único suministro guardado.")
        ref, zona = puntos[0]
        filas, ausentes = [], []
        desde, hasta = inicio.isoformat(), fin.isoformat()
        for mes in curva.meses(desde[:7], hasta[:7]):
            lecturas = _leer(db, ref, mes)
            if not lecturas:
                ausentes.append(mes)
            filas.extend(f for f in lecturas if desde <= f["date"] <= hasta)
        resumen = curva.resumir_intervalo(filas, inicio, fin + timedelta(days=1), zona)
        return {"meses_sin_datos": ausentes, **resumen}


def consultar(ref=None, desde=None, hasta=None, detalle=False):
    """Consulta de solo lectura, independiente de la cuenta y la red."""
    if hasta and not desde:
        raise ErrorDatadis("Indica el mes inicial antes de usar --hasta.")
    if desde:
        next(curva.meses(desde, hasta))
    with _abrir() as db:
        zonas = (
            dict(db.execute("SELECT ref, zona FROM suministros ORDER BY ref"))
            if db is not None
            else {}
        )
        if not zonas:
            return {"fuente": "historial", "meses": [], "aviso": "No hay lecturas guardadas."}
        if isinstance(ref, set):
            coincidencias = ref.intersection(zonas)
            if len(coincidencias) != 1:
                raise ErrorDatadis(
                    "No se pudo vincular la factura con un único suministro guardado."
                )
            ref = coincidencias.pop()
        if not ref and len(zonas) > 1:
            return {
                "fuente": "historial",
                "referencias_locales": list(zonas),
                "pendiente": "Selecciona un suministro con --suministro.",
            }
        ref = ref or next(iter(zonas))
        if ref not in zonas:
            raise ErrorDatadis("El suministro indicado no figura en el histórico.")
        guardados = {
            r[0] for r in db.execute("SELECT DISTINCT mes FROM lecturas WHERE ref = ?", (ref,))
        }
        intervalo = (
            curva.meses(desde, hasta) if desde else curva.meses(min(guardados), max(guardados))
        )
        meses, ausentes = [], []
        for mes in intervalo:
            if mes in guardados:
                meses.append(curva.resumir(_leer(db, ref, mes), mes, zonas[ref], detalle))
            else:
                ausentes.append(mes)
        return {"fuente": "historial", "meses": meses, "meses_sin_datos": ausentes}


def importar_cache(zona, suministro=None):
    """Copia explícita de las curvas existentes, conservando los originales."""
    carpeta = cache.carpeta()
    if carpeta.is_symlink():
        raise ErrorDatadis("Revisa la ubicación de la caché.")
    importados = horas = rechazados = 0
    for archivo in sorted(carpeta.glob("*.json")):
        nombre = _ARCHIVO.fullmatch(archivo.name)
        if not nombre or (suministro and nombre[1] != suministro):
            continue
        filas = cache.leer(archivo, incluir_caducada=True)
        if not filas:
            rechazados += 1
            continue
        try:
            curva.resumir(filas, nombre[2], zona)
        except ErrorDatadis:
            rechazados += 1
            continue
        _, nuevas = guardar(nombre[1], nombre[2], zona, filas, desde_cache=True)
        importados += 1
        horas += nuevas
    return {
        "archivos_importados": importados,
        "horas_nuevas": horas,
        "archivos_rechazados": rechazados,
    }

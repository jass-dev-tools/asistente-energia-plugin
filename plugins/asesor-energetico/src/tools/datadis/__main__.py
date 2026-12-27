"""Conexión a Datadis y lectura de curvas horarias propias o de un CSV local."""

import argparse
import json
import sys
from collections import defaultdict
from itertools import chain
from pathlib import Path

from . import ErrorDatadis, cache, cliente, curva, historial, llavero


def _cuenta(configurar):
    if configurar:
        usuario, clave = llavero.pedir()
    else:
        usuario, clave, espacio = llavero.leer()
    token = cliente.autenticar(usuario, clave)
    suministros, avisos = cliente.suministros(token)
    if configurar:
        llavero.guardar(usuario, clave)
        usuario, clave, espacio = llavero.leer()
    referencias = {cache.referencia(espacio, s["cups"]): s for s in suministros}
    estado = {
        "autenticacion": "aceptada",
        "listado": "parcial" if avisos else "completo",
        "suministros_visibles": len(referencias),
        "avisos_distribuidoras": avisos,
        "referencias_locales": list(referencias),
    }
    return estado, referencias, espacio, token


def _descargar(token, punto, mes):
    return [curva.normalizar(f, parcial=True) for f in cliente.consumos(token, punto, mes)]


def _mensual(args, token, punto, espacio, mes):
    archivo = cache.ruta(espacio, punto["cups"], mes)
    ref = cache.referencia(espacio, punto["cups"])
    if args.sin_cache:
        filas = _descargar(token, punto, mes)
        return {"fuente": "datadis", **curva.resumir(filas, mes, args.zona, args.detalle)}

    recientes = cache.leer(archivo)
    if recientes:
        filas, _ = historial.guardar(ref, mes, args.zona, recientes, desde_cache=True)
        fuente = "cache" if filas == recientes else "historial"
        return {"fuente": fuente, **curva.resumir(filas, mes, args.zona, args.detalle)}

    previas = historial.leer_mes(ref, mes, args.zona)
    if previas and not args.actualizar:
        resumen = curva.resumir(previas, mes, args.zona, args.detalle)
        if (
            resumen["consumo_kwh"] is not None
            and not resumen["horas_estimadas"]
            and not resumen["incidencias_medidas"]
            and resumen["horas_con_excedentes_medidos"] in (0, len(previas))
        ):
            return {"fuente": "historial", **resumen}

    filas = _descargar(token, punto, mes)
    if not filas and previas:
        return {
            "fuente": "historial",
            "aviso": "Datadis no devolvió lecturas.",
            **curva.resumir(previas, mes, args.zona, args.detalle),
        }
    combinadas, nuevas = historial.guardar(ref, mes, args.zona, filas)
    resumen = curva.resumir(combinadas, mes, args.zona, args.detalle)
    if filas:
        resumen["cache_guardada"] = cache.guardar(archivo, filas)
    return {
        "fuente": "datadis" if not previas or filas == combinadas else "datadis+historial",
        "horas_nuevas": nuevas,
        **resumen,
    }


def ejecutar(args):
    if args.accion == "historial":
        return historial.consultar(args.suministro, args.desde, args.hasta, args.detalle)
    if args.accion == "importar-cache":
        return historial.importar_cache(args.zona, args.suministro)
    if args.accion == "csv":
        grupos = defaultdict(list)
        for f in curva.leer_csv(args.archivo):
            grupos[f["date"][:7]].append(f)
        return {
            "fuente": "csv",
            "meses": [
                curva.resumir(grupos[mes], mes, args.zona, args.detalle)
                for mes in curva.meses(min(grupos), max(grupos))
            ],
        }
    if args.accion == "consumos":
        intervalo = curva.meses(args.desde, args.hasta)
        primero = next(intervalo)
    estado, referencias, espacio, token = _cuenta(args.accion == "configurar")
    if args.accion != "consumos":
        return estado
    if not referencias:
        raise ErrorDatadis("No hay suministros visibles para consultar. Revisa el listado.")
    if not args.suministro and len(referencias) > 1:
        return {**estado, "pendiente": "Selecciona un suministro con --suministro."}
    punto = referencias.get(args.suministro or next(iter(referencias)))
    if not punto:
        raise ErrorDatadis("La referencia local no corresponde a un suministro visible.")
    resultados = []
    for mes in chain((primero,), intervalo):
        try:
            resultados.append(_mensual(args, token, punto, espacio, mes))
        except ErrorDatadis as error:
            if not resultados:
                raise
            estado["interrumpido"] = {"mes": mes, "motivo": str(error)}
            break
    return {**estado, "meses": resultados}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    acciones = parser.add_subparsers(dest="accion", required=True)
    acciones.add_parser("configurar", help="Validar la cuenta y guardarla en el llavero de macOS.")
    acciones.add_parser("probar", help="Autenticar y contar suministros sin descargar medidas.")
    api = acciones.add_parser("consumos", help="Consultar uno o varios meses consecutivos.")
    consulta = acciones.add_parser("historial", help="Leer los meses guardados sin conexión.")
    importar = acciones.add_parser(
        "importar-cache", help="Conservar la caché local, incluso caducada."
    )
    api.add_argument("desde", metavar="AAAA-MM")
    consulta.add_argument("desde", nargs="?", metavar="AAAA-MM")
    for comando in (api, consulta):
        comando.add_argument("--hasta", metavar="AAAA-MM")
    for comando in (api, consulta, importar):
        comando.add_argument("--suministro", help="Referencia local del suministro.")
    opciones = api.add_mutually_exclusive_group()
    opciones.add_argument(
        "--sin-cache",
        action="store_true",
        help="Omitir la lectura y escritura de caché e histórico.",
    )
    opciones.add_argument(
        "--actualizar",
        action="store_true",
        help="Revisar también meses completos al caducar la caché.",
    )
    local = acciones.add_parser(
        "csv", help="Procesar un archivo local sin conectar ni usar la cuenta."
    )
    local.add_argument("archivo", type=Path)
    for comando in (local, api, importar):
        comando.add_argument("--zona", choices=curva.ZONAS, default="peninsula")
    for comando in (local, api, consulta):
        comando.add_argument(
            "--detalle", action="store_true", help="Incluir las lecturas sin identificadores."
        )
    args = parser.parse_args()
    try:
        salida = ejecutar(args)
        print(json.dumps(salida, ensure_ascii=False, default=str, indent=2))
        return 1 if "interrumpido" in salida or salida.get("archivos_rechazados") else 0
    except ErrorDatadis as error:
        mensaje = str(error)
    except (Exception, KeyboardInterrupt):  # noqa: BLE001
        # Ni las excepciones HTTP ni los errores del llavero se deben volcar a la terminal.
        mensaje = "No se pudo completar la operación de Datadis."
    print(json.dumps({"error": mensaje}, ensure_ascii=False), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

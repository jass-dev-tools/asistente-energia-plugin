"""Recibe el JSON de src.tools.facturas por entrada estándar."""

import argparse
import json
import sys

from .cliente import consultar
from .consulta import ErrorConsulta, preparar


def main():
    parser = argparse.ArgumentParser(description="Preparar o consultar ofertas domésticas 2.0TD.")
    parser.add_argument("--periodo", choices=["factura", "anual"], default="factura")
    parser.add_argument("--autoconsumo", choices=["si", "no"])
    parser.add_argument("--fuente", choices=["impreso", "perfil"])
    parser.add_argument(
        "--consultar", action="store_true", help="Enviar la consulta al comparador de la CNMC."
    )
    parser.add_argument("--detalle", type=int, help="Identificador de una oferta del listado.")
    args = parser.parse_args()
    if args.detalle is not None and not args.consultar:
        parser.error("--detalle requiere --consultar")
    try:
        perfil = json.load(sys.stdin)
        params, resumen = preparar(
            perfil, args.periodo, {"si": True, "no": False}.get(args.autoconsumo), args.fuente
        )
        salida = (
            consultar(params, resumen, args.detalle)
            if args.consultar
            else {"estado": "preparada_sin_envio", "perfil": resumen}
        )
        print(json.dumps(salida, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    except ErrorConsulta as error:
        mensaje = str(error)
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        mensaje = "Comprueba el formato del perfil de factura o de la respuesta de la CNMC."
    print(json.dumps({"error": mensaje}, ensure_ascii=False), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

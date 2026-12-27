"""Interfaz de línea de comandos. Los enlaces privados se leen por entrada estándar."""

import json
import logging
import sys
import warnings
from datetime import date
from decimal import Decimal
from pathlib import Path

from .documentos import analizar_archivo
from .perfil import ErrorFactura, parametros_qr, perfil


def serializar(valor):
    if isinstance(valor, date):
        return valor.isoformat()
    if isinstance(valor, Decimal):
        return float(valor)
    raise TypeError


def main():
    logging.disable(logging.CRITICAL)
    warnings.simplefilter("ignore")
    try:
        if len(sys.argv) != 2 or sys.argv[1] in ("-h", "--help"):
            print("Uso: python -m src.tools.facturas ARCHIVO o - para leer el enlace por stdin")
            return 0 if len(sys.argv) == 2 else 2
        if sys.argv[1] == "-":
            url = sys.stdin.read(16385).strip()
            resultado = perfil(parametros_qr(url), "enlace")
        else:
            resultado = analizar_archivo(Path(sys.argv[1]))
        print(json.dumps(resultado, default=serializar, ensure_ascii=False, indent=2))
        return 0
    except ErrorFactura as error:
        mensaje = str(error)
    except OSError:
        mensaje = "No se pudo abrir la factura. Comprueba el archivo y su formato."
    except Exception:  # noqa: BLE001
        # Las excepciones de los decodificadores pueden contener rutas o texto privado.
        mensaje = "No se pudo interpretar el documento. Prueba con el enlace del QR."
    print(json.dumps({"error": mensaje}, ensure_ascii=False), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

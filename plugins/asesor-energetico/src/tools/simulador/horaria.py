"""Valoración de energía hora a hora, sin consultar servicios ni promediar precios."""

import re
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from .autoconsumo import CERO, FRANJAS, ErrorSolar, euros, intervalo, numero
from .periodos_2_0td import TERRITORIOS, periodo


def _precio(valor):
    if isinstance(valor, Decimal):
        if valor.is_finite() and abs(valor) < 10**9 and valor.as_tuple().exponent >= -12:
            return valor
        raise ErrorSolar("Precio horario fuera de rango o con precisión no admitida.")
    texto = str(valor).replace(",", ".")
    if not re.fullmatch(r"-?\d{1,9}(?:\.\d{1,12})?", texto):
        raise ErrorSolar("Falta un precio horario o su formato no es válido.")
    return Decimal(texto)


def calcular_tcu(feu, teu):
    peajes_y_cargos = _precio(teu)
    if peajes_y_cargos < 0:
        raise ErrorSolar("Revisa los peajes y cargos del archivo PVPC.")
    return _precio(feu) - peajes_y_cargos


def precio_mwh(valor, *, desde_kwh=False):
    if not desde_kwh:
        return _precio(valor)
    # La copia en €/kWh conserva residuos de la conversión binaria de €/MWh.
    if not isinstance(valor, (Decimal, int)) or not -(10**5) < valor < 10**5:
        raise ErrorSolar("Precio de excedentes fuera de rango.")
    original = Decimal(valor) * 1000
    if abs(original - euros(original)) > Decimal("1e-9"):
        raise ErrorSolar("Revisa la precisión de los excedentes.")
    return euros(original)


def _serie(filas):
    if not isinstance(filas, list) or not filas:
        raise ErrorSolar("Se necesita la serie completa de precios horarios.")
    serie = {}
    for fila in filas:
        if not isinstance(fila, dict) or fila.keys() - {"inicio", "precio", "excedentes", "tcu"}:
            raise ErrorSolar("Revisa las columnas de los precios horarios.")
        try:
            inicio = datetime.fromisoformat(str(fila.get("inicio")))
            if inicio.tzinfo is None or inicio.minute or inicio.second or inicio.microsecond:
                raise ValueError
            inicio = inicio.astimezone(UTC)
        except (ValueError, OverflowError):
            raise ErrorSolar("Indica el inicio de cada hora en ISO 8601 con desfase UTC.") from None
        if inicio.minute or inicio.second or inicio.microsecond:
            raise ErrorSolar("Los precios deben cubrir horas enteras, sin fracciones.")
        if inicio in serie:
            raise ErrorSolar(f"Precio horario duplicado en {inicio.isoformat()}.")
        serie[inicio] = fila
    return serie


def _formula(horaria):
    if horaria["modalidad"] == "pvpc":
        if {"factor", "margen_eur_kwh"} & horaria.keys():
            raise ErrorSolar("Usa el término de energía PVPC publicado, sin factor ni margen.")
        return Decimal(1), dict.fromkeys(FRANJAS, CERO)
    factor = numero(horaria, "factor")
    if not factor:
        raise ErrorSolar("El factor de la tarifa indexada debe ser positivo.")
    margen = horaria.get("margen_eur_kwh")
    if isinstance(margen, dict):
        if set(margen) != set(FRANJAS):
            raise ErrorSolar("Indica el margen en €/kWh para P1, P2 y P3.")
        return factor, {p: _precio(margen[p]) for p in FRANJAS}
    if margen is None:
        raise ErrorSolar("Confirma el margen de la indexada en €/kWh, incluso si es cero.")
    return factor, dict.fromkeys(FRANJAS, _precio(margen))


def _mes(p, filas, serie, territorio, pvpc, divisor, factor, margen, venta_horaria):
    inicio, fin = intervalo(p)
    zona = ZoneInfo("Atlantic/Canary" if territorio == "canarias" else "Europe/Madrid")
    instante = datetime.combine(inicio + timedelta(days=1), time.min, zona).astimezone(UTC)
    limite = datetime.combine(fin + timedelta(days=1), time.min, zona).astimezone(UTC)
    if not filas or len(filas) != (limite - instante) // timedelta(hours=1):
        raise ErrorSolar(f"Faltan lecturas horarias completas hasta {fin}.")
    if pvpc and any(numero(p["potencia_kw"], k) > 10 for k in ("P1", "P2")):
        raise ErrorSolar("El PVPC requiere como máximo 10 kW en cada periodo.")
    con_vertidos = numero(p, "excedentes_kwh") > 0
    consumos = dict.fromkeys(FRANJAS, CERO)
    bruto = tcu = venta = vertidos = CERO
    for fila in filas:
        # El orden de la curva conserva las dos observaciones del cambio de otoño.
        local = instante.astimezone(zona)
        if fila["date"] != local.date().isoformat() or fila["time"] != local.hour + 1:
            raise ErrorSolar(f"Lectura ausente o desordenada en {local.isoformat()}.")
        precio = serie.pop(instante, None)
        if precio is None:
            raise ErrorSolar(f"Falta el precio horario de {local.isoformat()}.")
        franja = periodo(local.date(), local.hour, territorio)
        red = numero(fila, "consumptionkWh")
        excedente = (
            numero(fila, "surplusEnergykWh")
            if con_vertidos or fila.get("surplusEnergykWh") is not None
            else CERO
        )
        consumos[franja] += red
        vertidos += excedente
        unitario = _precio(precio.get("precio")) / divisor * factor + margen[franja]
        bruto += red * unitario
        if venta_horaria:
            venta += excedente * _precio(precio.get("excedentes")) / divisor
        if pvpc and con_vertidos:
            if "tcu" not in precio or not venta_horaria:
                raise ErrorSolar(
                    "Con vertidos, el PVPC requiere TCU y precio horario de excedentes."
                )
            coste = _precio(precio["tcu"]) / divisor
            if coste > unitario:
                raise ErrorSolar("El TCU supera el término de energía PVPC. Revisa las unidades.")
            tcu += red * coste
        instante += timedelta(hours=1)
    if any(consumos[k] != numero(p["kwh"], k) for k in FRANJAS) or vertidos != numero(
        p, "excedentes_kwh"
    ):
        raise ErrorSolar("La curva horaria no coincide con los kWh del periodo común.")
    if min(bruto, tcu) < 0 or (venta < 0 and not pvpc):
        raise ErrorSolar(
            "Importe mensual negativo. Verifica las reglas de liquidación del contrato."
        )
    total = sum(consumos.values())
    return {
        "horas": len(filas),
        "saldo_negativo": venta < 0,
        "energia_eur": euros(bruto),
        "precio_medio_ponderado_eur_kwh": (bruto / total).quantize(Decimal("0.00000001"))
        if total
        else None,
        "valor_excedentes_eur": euros(venta) if venta_horaria else None,
        "limite_tcu_eur": euros(tcu) if pvpc and con_vertidos else None,
    }


def valorar(tarifa, periodos, lecturas, territorio):
    horaria = tarifa.get("horaria")
    if "horaria" not in tarifa:
        if re.search(r"\b(?:pvpc|indexad[ao]s?)\b", tarifa["nombre"], re.IGNORECASE) and not (
            "facturas" in tarifa or "facturado_eur" in tarifa
        ):
            raise ErrorSolar("Una tarifa variable necesita su fórmula y sus precios horarios.")
        return None
    if not isinstance(horaria, dict) or horaria.get("modalidad") not in ("pvpc", "indexada"):
        raise ErrorSolar("Indica la modalidad horaria pvpc o indexada.")
    if re.search(r"\bpvpc\b", tarifa["nombre"], re.IGNORECASE) and horaria["modalidad"] != "pvpc":
        raise ErrorSolar("La modalidad indicada no corresponde al PVPC.")
    if horaria.keys() - {
        "modalidad",
        "territorio",
        "unidad",
        "fuente",
        "precios",
        "factor",
        "margen_eur_kwh",
    }:
        raise ErrorSolar("Hay condiciones horarias no admitidas. Revisa la fórmula.")
    if not lecturas or territorio not in TERRITORIOS:
        raise ErrorSolar("Se necesitan las lecturas horarias de Datadis y su territorio.")
    if not horaria.get("precios"):
        raise ErrorSolar("Falta la serie de precios horarios para el periodo solicitado.")
    if horaria.get("territorio") != territorio:
        raise ErrorSolar("El territorio de los precios horarios y el del perfil deben coincidir.")
    if tarifa.get("apta") is not True:
        raise ErrorSolar("Confirma la elegibilidad y las condiciones de la tarifa horaria.")
    if not isinstance(horaria.get("fuente"), str) or not horaria["fuente"].strip():
        raise ErrorSolar("Falta la fuente de los precios horarios.")
    unidad = horaria.get("unidad")
    if unidad not in ("€/MWh", "€/kWh"):
        raise ErrorSolar("Confirma la unidad horaria en €/MWh o €/kWh.")
    pvpc = horaria["modalidad"] == "pvpc"
    if pvpc and tarifa.get("bateria") is not False:
        raise ErrorSolar("El modelo PVPC no incluye batería virtual.")
    serie = _serie(horaria.get("precios"))
    if not pvpc and any("tcu" in fila for fila in serie.values()):
        raise ErrorSolar("El límite TCU solo se aplica al PVPC.")
    venta = any("excedentes" in fila for fila in serie.values())
    factor, margen = _formula(horaria)
    resultados = [
        _mes(
            p,
            lecturas.get(p["fin"][:7]),
            serie,
            territorio,
            pvpc,
            1000 if unidad == "€/MWh" else 1,
            factor,
            margen,
            venta,
        )
        for p in periodos
    ]
    if serie:
        raise ErrorSolar("Hay precios fuera del intervalo simulado.")
    return resultados

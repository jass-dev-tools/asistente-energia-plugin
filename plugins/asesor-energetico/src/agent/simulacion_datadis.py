"""Conecta el perfil mensual de Datadis con el comparador local de tarifas."""

from datetime import date, timedelta

from src.tools import esios
from src.tools.simulador.autoconsumo import sumar_meses
from src.tools.simulador.comparar_tarifas import ErrorComparacion, comparar

from .ofertas_datadis import adaptar, cobertura_seleccion

_CAMPOS_COMUNES = {"potencia_kw", "alquiler_eur", "iee_pct", "minimo_iee_eur_mwh", "iva_pct"}


def _parametros(datos):
    if not isinstance(datos, dict) or datos.keys() - _CAMPOS_COMUNES:
        raise ErrorComparacion(
            "En comunes y por_mes solo se admiten potencia_kw, alquiler_eur, iee_pct, "
            "minimo_iee_eur_mwh e iva_pct. Las lecturas proceden de Datadis."
        )
    if "potencia_kw" in datos:
        potencia = datos["potencia_kw"]
        if not isinstance(potencia, dict) or set(potencia) != {"P1", "P2"}:
            raise ErrorComparacion("Indica solo las potencias contratadas P1 y P2 en potencia_kw.")
    return datos


def _periodo(mes, parametros, sin_excedentes):
    reparto = mes["periodos_2_0td"]["consumo_red"]
    if mes["consumo_kwh"] is None:
        raise ErrorComparacion("Faltan lecturas válidas de consumo de red.")
    if reparto is None:
        raise ErrorComparacion(
            "Mes excluido por el calendario 2.0TD o el filtro de lecturas reales."
        )
    if sum(reparto["kwh"].values()) != mes["consumo_kwh"]:
        raise ErrorComparacion("El reparto 2.0TD no coincide con el consumo de red.")

    vertidos = mes["excedentes_kwh"]
    if sin_excedentes:
        if vertidos or mes["subtotal_excedentes_kwh"]:
            raise ErrorComparacion("La declaración sin excedentes contradice los vertidos medidos.")
        vertidos = 0
    elif vertidos is None:
        raise ErrorComparacion(
            "Faltan lecturas de excedentes. Confirma sin_excedentes solo si no hubo vertidos."
        )
    faltan = sorted(campo for campo in _CAMPOS_COMUNES if parametros.get(campo) is None)
    if faltan:
        raise ErrorComparacion("Falta confirmar " + ", ".join(faltan) + ".")
    # El simulador excluye la primera fecha de lectura e incluye la última.
    inicio = date.fromisoformat(mes["mes"] + "-01") - timedelta(days=1)
    return {
        "inicio": inicio.isoformat(),
        "fin": sumar_meses(inicio, 1).isoformat(),
        "kwh": reparto["kwh"],
        "excedentes_kwh": vertidos,
        **parametros,
    }


def _con_pvpc(escenario, territorio, pendientes, luzfija):
    """Completar exclusivamente las tarifas que pidan la serie pública, una vez."""
    periodos = escenario["periodos"]
    candidatas = [escenario["actual"], *escenario["ofertas"]]
    indices = [
        i
        for i, t in enumerate(candidatas)
        if isinstance(t, dict) and t.get("horaria") == {"modalidad": "pvpc"}
    ]
    if not indices:
        raise ErrorComparacion("Indica una tarifa PVPC sin serie para consultar sus precios.")
    try:
        serie = esios.consultar(
            date.fromisoformat(periodos[0]["inicio"]) + timedelta(days=1),
            date.fromisoformat(periodos[-1]["fin"]),
            territorio,
            con_vertidos=any(p["excedentes_kwh"] for p in periodos),
            luzfija=luzfija,
        )
    except esios.ErrorPrecios as error:
        for i in indices:
            pendientes.append({"nombre": candidatas[i].get("nombre"), "motivo": str(error)})
            candidatas[i] = None
    else:
        for i in indices:
            candidatas[i] = {**candidatas[i], "horaria": serie}
    return {
        **escenario,
        "actual": candidatas[0],
        "ofertas": [t for t in candidatas[1:] if t is not None],
    }


def simular(perfil, datos, *, consultar_pvpc=False, luzfija=False):
    """Usar los mismos meses consecutivos y el mismo suministro para todas las tarifas."""
    if perfil.get("pendiente"):
        return perfil
    if perfil.get("meses_sin_datos"):
        raise ErrorComparacion("Faltan meses de Datadis: " + ", ".join(perfil["meses_sin_datos"]))
    if not perfil.get("meses"):
        raise ErrorComparacion("No hay lecturas guardadas en el intervalo.")
    if not isinstance(datos, dict) or datos.keys() - {
        "comunes",
        "por_mes",
        "sin_excedentes",
        "actual",
        "ofertas",
        "fichas_cnmc",
        "revisiones_cnmc",
        "pendientes_cnmc",
        "seleccion_cnmc",
        "sin_permanencia",
    }:
        raise ErrorComparacion(
            "Revisa las condiciones. El perfil y las fechas se obtienen del histórico."
        )

    comunes = _parametros(datos.get("comunes", {}))
    por_mes = datos.get("por_mes", {})
    meses = {m["mes"] for m in perfil["meses"]}
    if not isinstance(por_mes, dict) or por_mes.keys() - meses:
        raise ErrorComparacion("Usa en por_mes los meses seleccionados en formato AAAA-MM.")
    sin_excedentes = datos.get("sin_excedentes", False)
    if not isinstance(sin_excedentes, bool):
        raise ErrorComparacion("Confirma si no hubo vertidos con un booleano en sin_excedentes.")

    periodos = []
    for mes in perfil["meses"]:
        try:
            parametros = {**comunes, **_parametros(por_mes.get(mes["mes"], {}))}
            periodos.append(_periodo(mes, parametros, sin_excedentes))
        except ErrorComparacion as error:
            raise ErrorComparacion(f"Mes {mes['mes']}. {error}") from None

    if not isinstance(datos.get("sin_permanencia", False), bool):
        raise ErrorComparacion("Confirma la preferencia sobre permanencia.")
    ofertas = datos.get("ofertas", [])
    if not isinstance(ofertas, list):
        raise ErrorComparacion("Indica las ofertas en una lista.")
    tarifas, pendientes, origen = adaptar(
        datos.get("fichas_cnmc", []),
        datos.get("revisiones_cnmc", {}),
        periodos,
        perfil,
    )
    incidencias = datos.get("pendientes_cnmc", [])
    if not isinstance(incidencias, list):
        raise ErrorComparacion("Revisa las fichas pendientes de consulta.")
    for incidencia in incidencias:
        if (
            not isinstance(incidencia, dict)
            or type(incidencia.get("id")) is not int
            or not isinstance(incidencia.get("motivo"), str)
        ):
            raise ErrorComparacion("Falta el identificador o motivo de una consulta pendiente.")
        pendientes.append(
            {"nombre": f"Ficha CNMC {incidencia['id']}", "motivo": incidencia["motivo"]}
        )
    hipotesis, verificadas = [], []
    for tarifa in tarifas:
        if tarifa.get("promocion", {}).get("estado") == "hipotetica":
            hipotesis.append(tarifa)
        else:
            verificadas.append(tarifa)
    escenario = {
        "objetivo": "periodo",
        "periodos": periodos,
        "actual": datos.get("actual"),
        "ofertas": ofertas + verificadas,
        "sin_permanencia": datos.get("sin_permanencia", False),
    }
    territorio = perfil["calendario_2_0td"]["territorio"]
    lecturas = {m["mes"]: m["lecturas"] for m in perfil["meses"] if "lecturas" in m}
    if consultar_pvpc:
        if not lecturas or perfil["calendario_2_0td"]["territorio_supuesto"]:
            raise ErrorComparacion("Confirma el territorio y la curva antes de consultar el PVPC.")
        escenario = _con_pvpc(escenario, territorio, pendientes, luzfija)
    if hipotesis:
        aparte = comparar(
            {**escenario, "ofertas": hipotesis}, lecturas=lecturas, territorio=territorio
        )
        pendientes.extend(aparte["pendientes"])
        pendientes.extend(
            {
                "nombre": t["nombre"],
                "motivo": "Promoción sin confirmar. Solo se muestra como hipótesis.",
            }
            for t in aparte["comparables"]
        )
    comparacion = comparar(
        escenario, pendientes=pendientes, lecturas=lecturas, territorio=territorio
    )
    if hipotesis:
        comparacion.setdefault("escenarios_hipoteticos", []).extend(aparte["comparables"])
    if "seleccion_cnmc" in datos:
        comparacion["cobertura_cnmc"] = cobertura_seleccion(
            datos["seleccion_cnmc"], datos.get("fichas_cnmc", []), incidencias
        )
    if origen or pendientes:
        comparacion["fuentes_cnmc"] = origen
    consumo = perfil["consumo_red"]
    comparacion["perfil_datadis"] = {
        "provisional": bool(
            consumo["horas_estimadas"]
            or consumo["horas_metodo_desconocido"]
            or perfil["calendario_2_0td"]["territorio_supuesto"]
        ),
        "calendario_2_0td": perfil["calendario_2_0td"],
        "sin_excedentes_confirmado": sin_excedentes,
        "periodos": periodos,
        "horas_estimadas": consumo["horas_estimadas"],
        "horas_metodo_desconocido": consumo["horas_metodo_desconocido"],
    }
    return comparacion

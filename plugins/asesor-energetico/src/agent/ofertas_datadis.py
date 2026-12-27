"""Consulta explícita al comparador y selección local de fichas para Datadis."""

from collections import Counter
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from src.tools.cnmc import cliente
from src.tools.cnmc.consulta import ErrorConsulta, preparar
from src.tools.cnmc.tarifa import OfertaIncompatible, borrador, convertir, es_variable
from src.tools.simulador.autoconsumo import sumar_meses


def territorio_postal(datos):
    cp = datos.get("codigo_postal")
    if not isinstance(cp, str) or not cp.isascii() or not cp.isdigit() or len(cp) != 5:
        raise ErrorConsulta("Facilita el código postal del suministro.")
    return {
        "07": "baleares",
        "35": "canarias",
        "38": "canarias",
        "51": "ceuta",
        "52": "melilla",
    }.get(cp[:2], "peninsula")


def _cobertura_local(perfil):
    """Referencia mensual para comprobar la simulación. No se envía al comparador."""
    return {
        "solo_reales": perfil["solo_meses_con_lecturas_reales"],
        "meses": [
            {
                "mes": m["mes"],
                "kwh": {
                    p: format(v.normalize(), "f")
                    for p, v in m["periodos_2_0td"]["consumo_red"]["kwh"].items()
                },
                "excedentes_kwh": format(m["excedentes_kwh"].normalize(), "f")
                if m["excedentes_kwh"] is not None
                else None,
                "horas_estimadas": m["horas_estimadas"],
                "horas_metodo_desconocido": m["horas_metodo_desconocido"],
            }
            for m in perfil["meses"]
        ],
    }


def preparar_consulta(perfil, datos):
    if perfil.get("meses_sin_datos") or not perfil.get("meses"):
        raise ErrorConsulta("Se necesitan meses consecutivos guardados en Datadis.")
    meses = perfil["meses"]
    if len(meses) > 12:
        raise ErrorConsulta("Selecciona como máximo doce meses consecutivos para la CNMC.")
    consumo = perfil["consumo_red"]
    if not consumo or len(consumo["meses"]) != len(meses) or not consumo["periodos_2_0td"]:
        raise ErrorConsulta("Falta consumo completo o calendario 2.0TD para algún mes solicitado.")
    if territorio_postal(datos) != perfil["calendario_2_0td"]["territorio"]:
        raise ErrorConsulta("Revisa el territorio y el código postal del suministro.")
    inicio = date.fromisoformat(meses[0]["mes"] + "-01") - timedelta(days=1)
    fin = sumar_meses(inicio, len(meses))
    potencias = datos.get("comunes", {}).get("potencia_kw")
    if not isinstance(potencias, dict):
        raise ErrorConsulta("Faltan las dos potencias contratadas de referencia.")
    solar = datos.get("autoconsumo")
    if solar is not None and not isinstance(solar, bool):
        raise ErrorConsulta("Confirma el autoconsumo con un booleano.")
    if any(m["excedentes_kwh"] or m["subtotal_excedentes_kwh"] for m in meses):
        if solar is False:
            raise ErrorConsulta("Hay vertidos en Datadis. Revisa la modalidad de autoconsumo.")
        solar = True
    anual = len(meses) == 12
    lecturas = {
        "inicio": inicio,
        "fin": fin,
        "kwh": consumo["periodos_2_0td"]["kwh"],
        "emision": datos.get("emision"),
    }
    entrada = {
        "contrato": {
            "peaje": "2.0TD",
            "codigo_postal": datos["codigo_postal"],
            "potencia_kw": potencias,
        },
        "factura": {} if anual else lecturas,
        "historico": lecturas if anual else {},
    }
    params, resumen = preparar(entrada, "anual" if anual else "factura", solar)
    resumen.update(
        fuente_consumo="datadis",
        cobertura_local=_cobertura_local(perfil),
        kwh_originales={p: str(v) for p, v in lecturas["kwh"].items()},
        territorio=perfil["calendario_2_0td"]["territorio"],
        horas_estimadas=consumo["horas_estimadas"],
        horas_metodo_desconocido=consumo["horas_metodo_desconocido"],
    )
    return params, resumen


def preseleccionar(ofertas, limite, *, con_vertidos):
    """Elegir fichas para revisar. El importe del listado no valora los vertidos."""
    if type(limite) is not int or limite < 1:
        raise ErrorConsulta("Indica un número positivo de candidatas.")
    frecuencia = Counter(o["id"] for o in ofertas)
    motivos = Counter()
    candidatas = []
    for oferta in ofertas:
        if frecuencia[oferta["id"]] != 1:
            motivos["id_ambiguo"] += 1
        elif es_variable(oferta):
            motivos["precio_variable"] += 1
        elif con_vertidos and oferta.get("compensa_excedentes") is not True:
            motivos[
                "sin_compensacion"
                if oferta.get("compensa_excedentes") is False
                else "compensacion_desconocida"
            ] += 1
        elif oferta.get("importe_periodo_eur") is None:
            motivos["sin_importe"] += 1
        else:
            candidatas.append(oferta)

    def orden(o):
        return (Decimal(str(o["importe_periodo_eur"])), o["id"])

    empresas = set()
    ids = []
    for oferta in sorted(candidatas, key=orden):
        empresa = " ".join(oferta["comercializadora"].casefold().split())
        if empresa in empresas:
            motivos["misma_comercializadora"] += 1
        elif len(ids) == limite:
            motivos["fuera_del_cupo"] += 1
        else:
            empresas.add(empresa)
            ids.append(oferta["id"])
    return {
        "total_listado": len(ofertas),
        "ids": ids,
        "no_seleccionadas": dict(motivos),
        "criterio": "Una tarifa por comercializadora por importe de listado ascendente. "
        "El coste neto requiere revisar y simular cada ficha.",
    }


def cobertura_seleccion(seleccion, fichas, incidencias):
    """Conciliar una preselección con las fichas recibidas y los fallos de consulta."""
    if not isinstance(seleccion, dict):
        raise ErrorConsulta("Revisa el resumen de selección de la CNMC.")
    ids = seleccion.get("ids")
    total = seleccion.get("total_listado")
    motivos = seleccion.get("no_seleccionadas")
    if (
        not isinstance(ids, list)
        or any(type(i) is not int for i in ids)
        or len(ids) != len(set(ids))
        or type(total) is not int
        or not isinstance(motivos, dict)
        or any(type(n) is not int or n < 0 for n in motivos.values())
        or total != len(ids) + sum(motivos.values())
    ):
        raise ErrorConsulta("Los recuentos de la selección de la CNMC no cuadran.")
    recibidos = [f["oferta"]["id"] for f in fichas] + [e["id"] for e in incidencias]
    if Counter(recibidos) != Counter(ids):
        raise ErrorConsulta(
            "Cada candidata debe tener una ficha o un motivo de consulta pendiente."
        )
    return {
        "total_listado": total,
        "no_seleccionadas": motivos,
        "seleccionadas": len(ids),
        "fichas_recibidas": len(fichas),
        "consultas_pendientes": len(incidencias),
    }


def buscar(perfil, datos, *, consultar=False, ids=(), candidatas=None):
    if candidatas is not None and (
        ids or not consultar or type(candidatas) is not int or candidatas < 1
    ):
        raise ErrorConsulta("Usa un número positivo de candidatas con consulta y sin IDs.")
    params, resumen = preparar_consulta(perfil, datos)
    if not consultar:
        return {"estado": "preparada_sin_envio", "perfil": resumen}
    listado = cliente.consultar(params, resumen)
    if candidatas is not None:
        seleccion = preseleccionar(
            listado["ofertas"],
            candidatas,
            con_vertidos=any(
                m["excedentes_kwh"] or m["subtotal_excedentes_kwh"] for m in perfil["meses"]
            ),
        )
        listado["seleccion_cnmc"] = seleccion
        ids = seleccion["ids"]
    elif not ids:
        return listado
    fichas, pendientes = [], []
    for identificador in dict.fromkeys(ids):
        coincidencias = [o for o in listado["ofertas"] if o["id"] == identificador]
        if len(coincidencias) != 1:
            pendientes.append(
                {"id": identificador, "motivo": "ID ausente o ambiguo en el listado."}
            )
            continue
        oferta = coincidencias[0]
        try:
            ficha = {
                "fuente": listado["fuente"],
                "consultado_utc": listado["consultado_utc"],
                "perfil": resumen,
                "oferta": oferta,
                "detalle": cliente.detalle(params, oferta),
            }
            fichas.append({**ficha, "borrador": borrador(ficha)})
        except ErrorConsulta as error:
            pendientes.append({"id": identificador, "motivo": str(error)})
        except (ValueError, TypeError, AttributeError, InvalidOperation):
            pendientes.append({"id": identificador, "motivo": "Ficha de la CNMC no válida."})
    return {k: v for k, v in listado.items() if k != "ofertas"} | {
        "fichas_cnmc": fichas,
        "pendientes_cnmc": pendientes,
    }


def _validar_perfil(referencia, periodos, perfil):
    territorio = perfil["calendario_2_0td"]["territorio"]
    if referencia.get("territorio") not in (None, territorio):
        raise ErrorConsulta("El territorio difiere del utilizado en la consulta.")
    if referencia.get("fuente_consumo") != "datadis":
        if "cobertura_local" in referencia:
            raise ErrorConsulta("Revisa la fuente del perfil mensual de la consulta.")
        return
    if not referencia.get("territorio"):
        raise ErrorConsulta("Falta el territorio de la consulta con Datadis.")
    if (
        referencia.get("inicio_referencia") != periodos[0]["inicio"]
        or referencia.get("fin_referencia") != periodos[-1]["fin"]
    ):
        raise ErrorConsulta("El intervalo de la ficha no corresponde a las lecturas.")
    if referencia.get("cobertura_local") != _cobertura_local(perfil):
        raise ErrorConsulta(
            "Falta la cobertura mensual de la consulta o difieren los consumos, vertidos, "
            "estimaciones o el filtro de lecturas. Revisa los mismos meses antes de simular."
        )
    for franja in ("P1", "P2", "P3"):
        kwh = sum(p["kwh"][franja] for p in periodos)
        original = referencia.get("kwh_originales", {}).get(franja)
        if original is None or Decimal(str(original)) != kwh:
            raise ErrorConsulta("El consumo por franja difiere del utilizado en la consulta.")
    for franja in ("P1", "P2"):
        kw = referencia.get("potencia_kw", {}).get(franja)
        if kw is None or any(
            Decimal(str(kw)) != Decimal(str(p["potencia_kw"][franja])) for p in periodos
        ):
            raise ErrorConsulta("Las potencias difieren de las utilizadas en la consulta.")


def adaptar(fichas, revisiones, periodos, perfil):
    if not isinstance(fichas, list) or not isinstance(revisiones, dict):
        raise ErrorConsulta("Revisa la lista de fichas y las revisiones por identificador.")
    tarifas, pendientes, procedencia = [], [], []
    ids = set()
    for ficha in fichas:
        if not isinstance(ficha, dict) or not isinstance(ficha.get("oferta"), dict):
            raise ErrorConsulta("Se requiere una ficha de la CNMC con su oferta.")
        oferta = ficha["oferta"]
        identidad = oferta.get("id")
        if type(identidad) is not int or identidad in ids:
            raise ErrorConsulta("Hay identificadores de oferta ausentes o repetidos.")
        ids.add(identidad)
        nombre = f"{oferta.get('comercializadora', '')} · {oferta.get('tarifa', '')}"
        try:
            _validar_perfil(ficha.get("perfil") or {}, periodos, perfil)
            tarifa = convertir(ficha, revisiones.get(str(identidad)), periodos)
        except ErrorConsulta as error:
            incidencia = {"nombre": nombre, "motivo": str(error)}
            if isinstance(error, OfertaIncompatible):
                incidencia["incompatible"] = True
            pendientes.append(incidencia)
            continue
        except (ValueError, TypeError, AttributeError, InvalidOperation):
            pendientes.append({"nombre": nombre, "motivo": "Ficha de la CNMC no válida."})
            continue
        tarifas.append(tarifa)
        procedencia.append(
            {
                "id": identidad,
                "nombre": nombre,
                "fuente": cliente.BASE if ficha.get("fuente") == cliente.BASE else "Ficha aportada",
                "consultado_utc": ficha.get("consultado_utc"),
                **({"promocion": tarifa["promocion"]} if "promocion" in tarifa else {}),
            }
        )
    if revisiones.keys() - {str(i) for i in ids}:
        raise ErrorConsulta("Hay revisiones sin una ficha correspondiente.")
    return tarifas, pendientes, procedencia

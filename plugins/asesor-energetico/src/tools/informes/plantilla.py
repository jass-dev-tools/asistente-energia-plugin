"""Informe histórico. Ninguna cadena libre de facturas, catálogos o respuestas HTTP."""

from html import escape
from pathlib import Path

from .componentes import (
    aviso,
    cifras,
    destacado,
    euros,
    grafico,
    mes,
    num,
    tabla,
    titulo,
)

_CAMPOS = {
    "energia_bruta_eur": "Compra de energía",
    "compensacion_eur": "Abono por excedentes",
    "potencia_eur": "Potencia contratada",
    "cargos_suministro_eur": "Financiación del bono social",
    "alquiler_eur": "Alquiler del contador",
    "iee_eur": "Impuesto eléctrico",
    "iva_eur": "IVA",
}


def _bloques(filas, n):
    for i in range(0, len(filas), n):
        yield filas[i : i + n]


def _portada(v):
    c = v["comparacion"]
    html = titulo("Comparación histórica", "Tu tarifa frente al PVPC")
    if not c:
        return (
            html
            + destacado(
                "Coste estimado de la tarifa fija",
                euros(v["fija"]),
                "Falta una serie válida de compra, TCU y compensación para calcular el PVPC.",
            )
            + aviso(
                "Comparación pendiente",
                "Revisa la cobertura horaria y las condiciones de la tarifa regulada.",
                True,
            )
        )
    ahorro = c["ahorro_eur"]
    resultado = (
        "Sobrecoste del PVPC"
        if ahorro < 0
        else "Ahorro con PVPC"
        if ahorro > 0
        else "Diferencia entre tarifas"
    )
    efecto = "más" if ahorro < 0 else "menos"
    pct = abs(c["ahorro_pct"]) if c["ahorro_pct"] is not None else None
    frase = (
        f"El PVPC habría costado un {num(pct)} % {efecto} que la tarifa fija."
        if pct and ahorro
        else "Comparación para el mismo consumo y potencia."
    )
    if v["negativos"]:
        frase += " Este cálculo deja a cero la compensación de los meses con saldo negativo."
    html += destacado(resultado + " estimado" if ahorro else resultado, euros(abs(ahorro)), frase)
    html += cifras(
        ("Tarifa fija", euros(c["actual"])),
        ("PVPC estimado", euros(c["alternativa"])),
        ("Meses simulados", str(len(c["meses"]))),
    )
    html += "<h3>Coste por mes</h3>"

    def fila(label, a, b, d):
        return label, euros(a), euros(b), euros(d, True)

    html += tabla(
        ["Periodo", "Fija", "PVPC", "PVPC menos fija"],
        [fila(mes(m), a, b, d) for m, a, b, d in c["meses"]],
        fila("Total", c["actual"], c["alternativa"], c["delta"]),
    )
    if v["negativos"]:
        _, coste, alternativo = v["escenarios"][1]
        html += aviso(
            "Liquidación pendiente",
            f"Si se repercutieran los saldos negativos, el PVPC sumaría {euros(coste)}. "
            f"Serían {euros(abs(alternativo))} {'más' if alternativo < 0 else 'menos'} que con la fija. Ambas liquidaciones son hipótesis."
            if alternativo
            else "Si se repercutieran los saldos negativos, ambas tarifas empatarían.",
            True,
        )
    extrapolados = sum(x["extrapoladas"] for x in v["meses"].values())
    if extrapolados:
        origen = next(x["condiciones_de"] for x in v["meses"].values() if x["extrapoladas"])
        html += f'<p class="sub">Se aplican las condiciones de {mes(origen).lower()} a {extrapolados} meses sin factura completa.</p>'
    if v["balance"]["total"] and any(f["parcial"] for f in v["balance"]["filas"]):
        html += '<p class="sub">La sección «Tus facturas frente al PVPC» compara solo los días facturados.</p>'
    html += '<p class="sub">Sin costes de cambio. El resultado histórico no garantiza el precio de renovación.</p>'
    return html


def _energia(consumo):
    red = consumo["grupos"]["consumo_red"]
    venta = consumo["grupos"].get("vertidos")
    meses = sorted(
        [
            *consumo["meses"],
            *({"mes": k, "consumo_kwh": None, "excedentes_kwh": None} for k in consumo["ausentes"]),
        ],
        key=lambda m: m["mes"],
    )
    doble = venta and venta["meses"] == red["meses"]
    for bloque in _bloques(meses, 12):
        html = titulo("Perfil de consumo", "Energía de red y excedentes")
        html += cifras(
            ("Compra de red", num(red["kwh"], 3) + " kWh"),
            ("Vertido a la red", num(venta["kwh"], 3) + " kWh" if venta else "Sin datos"),
            ("Compra diaria", num(red["media_diaria_kwh"]) + " kWh"),
        )
        html += f'<p class="sub">Cobertura del periodo · {red["dias"]} días de compra y {venta["dias"] if venta else "s/d"} de vertido.</p>'
        html += '<div class="legend"><span>Red</span><span>Vertido</span></div>'
        html += f'<h3>Totales mensuales en kWh</h3><div class="sub">{mes(bloque[0]["mes"])} a {mes(bloque[-1]["mes"]).lower()} · × indica dato incompleto o ausente.</div>'
        html += grafico(
            [(mes(m["mes"])[:3], m["consumo_kwh"], m["excedentes_kwh"]) for m in bloque]
        )
        html += "<h3>Un día medio, hora a hora</h3>"
        html += '<div class="sub">kWh por observación de cada hora local durante el periodo. Se respetan los cambios de hora.</div>'
        html += grafico(
            [
                (
                    f"{h['hora_inicio']:02d} h",
                    h["media_kwh"],
                    venta["horas"][i]["media_kwh"] if doble else None,
                )
                for i, h in enumerate(red["horas"])
            ],
            True,
        )
        if not doble:
            html += '<p class="sub">Solo se representa la compra por hora porque los vertidos carecen de la misma cobertura.</p>'
        pico = max(red["horas"], key=lambda h: h["media_kwh"])
        if pico["media_kwh"]:
            h = pico["hora_inicio"]
            html += f"<p>La mayor compra media se registró de {h:02d} a {h + 1:02d} h, con {num(pico['media_kwh'])} kWh.</p>"
        dias = consumo["coincidencias"]
        if dias and dias["dias_con_coincidencia"]:
            html += aviso(
                "Una oportunidad para aprovechar el sol",
                f"En {dias['dias_con_coincidencia']} de {dias['dias_evaluados']} días coincidieron vertidos entre las 12 y las 16 h y compras entre las 20 y las 24 h, con al menos 1 kWh en una hora de cada franja. Prueba a programar un uso flexible al mediodía y mide el cambio.",
            )
        else:
            html += aviso(
                "Qué se puede medir",
                "Para calcular el autoconsumo directo hace falta conocer también la producción solar. Los vertidos miden únicamente la energía que sale a la red.",
            )
        yield html


def _costes(v, consumo):
    html = titulo("Costes y potencia", "Qué explica la diferencia")
    c = v["comparacion"]
    if c:
        html += tabla(
            ["Concepto", "Fija", "PVPC", "PVPC menos fija"],
            [(_CAMPOS[k], euros(a), euros(b), euros(d, True)) for k, a, b, d in c["conceptos"]],
            ("Total", euros(c["actual"]), euros(c["alternativa"]), euros(c["delta"], True)),
        )
        mayor = max(c["conceptos"], key=lambda fila: abs(fila[3]))
        if mayor[3]:
            sentido = "más" if mayor[3] > 0 else "menos"
            html += aviso(
                "Mayor diferencia por concepto",
                f"En {_CAMPOS[mayor[0]].lower()} el PVPC supone {euros(abs(mayor[3]))} {sentido}. "
                "Los abonos aparecen con signo negativo. El límite de compensación se aplica cada mes.",
            )
    red = consumo["grupos"]["consumo_red"]["franjas"]
    if red:
        html += "<h3>Cuándo compras la energía</h3>"
        html += cifras(
            *[
                (
                    nombre,
                    num(red["porcentaje_kwh"][k], 1) + " %"
                    if red["porcentaje_kwh"][k] is not None
                    else "s/d",
                )
                for k, nombre in (("P1", "Punta"), ("P2", "Llano"), ("P3", "Valle"))
            ]
        )
    html += "<h3>Potencia contratada y demanda</h3>"
    if v["potencia"]:
        estados = {
            "sin_margen": "Sin margen para bajar",
            "con_margen": "Revisar usos y reserva",
            "verificar_lectura": "Verificar con distribuidora",
            "faltan_maximas_anuales": "Falta máxima anual",
        }
        filas = []
        for p, r in v["potencia"].items():
            pico = r["maxima_observada_kw"]
            filas.append(
                (
                    "Punta · P1" if p == "P1" else "Valle · P2",
                    num(r["contratada_kw"], 2) + " kW",
                    num(pico, 3) + " kW"
                    if pico is not None and r["estado"] != "verificar_lectura"
                    else "Sin confirmar",
                    estados[r["estado"]],
                )
            )
        html += tabla(["Periodo", "Contrato", "Máxima anual", "Evaluación"], filas)
        html += f'<p class="sub">Máximas del último año indicado en la factura de {mes(v["mes_potencia"]).lower()}. Son independientes de los kWh del periodo simulado.</p>'
        if v["potencia"]["P2"]["estado"] == "verificar_lectura":
            html += '<p class="sub">Revisa la etiqueta del valle en el documento. Una lectura de P3 no se puede atribuir a P2.</p>'
    html += aviso(
        "Antes de ajustar la potencia",
        "Confirma las máximas de P1 y P2 por separado y los equipos que usarás a la vez. No reduzcas una potencia con lecturas dudosas o sin margen de reserva.",
        True,
    )
    html += '<p class="sub">Para fijar un objetivo y calcular la recuperación faltan la reserva deseada y el coste del trámite.</p>'
    return html


def _fuentes(modelo):
    consumo = modelo["consumo"]
    v = modelo.get("validacion")
    html = titulo("Método y fiabilidad", "Cómo leer las cifras")
    red = consumo["grupos"]["consumo_red"]
    horas = sum(h["observaciones"] for h in red["horas"])
    estimadas = sum(m["horas_estimadas"] for m in consumo["meses"] if m["mes"] in red["meses"])
    desconocidas = sum(
        m["horas_metodo_desconocido"] for m in consumo["meses"] if m["mes"] in red["meses"]
    )
    html += cifras(
        ("Días de compra", str(red["dias"])),
        ("Horas de compra", num(horas, 0)),
        ("Horas estimadas", num(estimadas, 0)),
    )
    html += f"<p>Datadis local · {escape(modelo['territorio'].capitalize().replace('Peninsula', 'Península'))} · {len(red['meses'])} meses con consumo completo. Horas sin método identificado · {num(desconocidas, 0)}.</p>"
    if v:
        html += "<h3>Simulación de la tarifa fija</h3>"
        html += f"<p>Facturas de meses completos · {len(v['cotejos'])}. Para los demás meses se usa la referencia indicada en la simulación. El alquiler se prorratea por días.</p>"
        referencia = v["meses"][v["mes_potencia"]]["precios_aplicados"]
        compra = list(referencia["energia_eur_kwh"].values())
        precio = (
            num(compra[0], 6) if len(set(compra)) == 1 else " / ".join(num(x, 6) for x in compra)
        )
        html += f"<p>En {mes(v['mes_potencia']).lower()}, el precio de compra fue de {precio} €/kWh y el de compensación, de {num(referencia['precio_excedentes_eur_kwh'], 6)} €/kWh, antes de impuestos.</p>"
        if any(m["devengo_estimado"] for m in v["meses"].values()):
            plazos = []
            if any(m["cargo_como_estimacion"] for m in v["meses"].values()):
                plazos.append("la fecha de cargo impresa")
            if any(
                m["devengo_estimado"] and not m["cargo_como_estimacion"]
                for m in v["meses"].values()
            ):
                plazos.append(f"un plazo de {v['dias']} días tras el cierre")
            html += (
                "<p>Para estimar el devengo fiscal se usa "
                + " o, si falta, ".join(plazos)
                + ". La financiación del bono social se calcula por día.</p>"
            )
        if v["comparacion"]:
            html += "<h3>Precio regulado y compensación solar</h3>"
            html += f"<p>{v['origen']} · {num(horas, 0)} horas. La compra se valora hora a hora. La compensación se limita al coste mensual de energía sin peajes ni cargos (TCU).</p>"
            if "LuzFija" in v["origen"]:
                html += "<p>Los precios de compra proceden del archivo 70 de ESIOS. Para los vertidos se usó la copia del indicador 1739 publicada por LuzFija.</p>"
            if v["negativos"]:
                importes = ", ".join(f"{mes(k)} ({euros(valor)})" for k, valor in v["negativos"])
                html += f"<p>Saldo de excedentes negativo · {importes}. Confirma la liquidación con la comercializadora antes de darla por definitiva.</p>"
        html += "<h3>Próximos pasos</h3><ol>"
        if any(m["extrapoladas"] for m in v["meses"].values()):
            html += "<li>Contrasta los meses extrapolados con las facturas originales, especialmente alrededor de los cambios fiscales.</li>"
        html += "<li>Para decidir una renovación, compara precios vigentes, permanencia y servicios para el mismo perfil.</li></ol>"
        html += '<h3>Referencias de cálculo</h3><div class="sources">'
        enlaces = [
            ("Red Eléctrica · PVPC", "https://www.ree.es/es/operacion/sistema-electrico/pvpc"),
            ("ESIOS · excedentes", "https://www.esios.ree.es/es/analisis/1739"),
            ("BOE · compensación", "https://www.boe.es/buscar/act.php?id=BOE-A-2019-5089#a14"),
            ("Peajes", "https://www.boe.es/buscar/doc.php?id=BOE-A-2025-26348"),
            ("Cargos", "https://www.boe.es/buscar/doc.php?id=BOE-A-2025-26705"),
            ("Bono social", "https://www.boe.es/eli/es/o/2026/06/17/ted634"),
            (
                "IVA",
                "https://sede.agenciatributaria.gob.es/Sede/ayuda/manuales-videos-folletos/manuales-practicos/manual-iva-2026/capitulo-01-novedades-destacar-2026/tipos-impositivos.html",
            ),
            (
                "Impuesto eléctrico",
                "https://sede.agenciatributaria.gob.es/Sede/impuestos-especiales-medioambientales/impuesto-especial-sobre-electricidad/medidas-tributarias-combatir-crisis-energetica-electricidad.html",
            ),
        ]
        if "LuzFija" in v["origen"]:
            enlaces.append(
                (
                    "LuzFija · copia de ESIOS 1739",
                    "https://github.com/almax-es/luzfija.es/blob/main/PVPC-SCHEMA.md",
                )
            )
        html += (
            " · ".join(f'<a href="{url}" rel="noreferrer">{nombre}</a>' for nombre, url in enlaces)
            + "</div>"
        )
    else:
        html += "<h3>Qué cubre el análisis</h3><p>Los totales y medias se calculan con meses completos de cada flujo. Los datos ausentes no se sustituyen por cero. La energía vertida no determina la producción solar ni el consumo directo.</p>"
        html += aviso(
            "Potencia pendiente",
            "Revisa los kW contratados y las máximas anuales de punta y valle antes de valorar una reducción. El consumo horario no mide esos picos.",
        )
        if "mercado" not in modelo:
            html += aviso(
                "Comparación pendiente",
                "Para estimar el ahorro hacen falta los precios de energía, potencia y excedentes, impuestos y costes de cambio para el mismo periodo.",
                True,
            )
    html += '<p class="sub">Documento privado con datos agregados. Revisa los importes y hábitos de consumo antes de compartirlo.</p>'
    return html


def _cobertura(modelo):
    consumo = modelo["consumo"]
    v = modelo.get("validacion")
    datos = {m["mes"]: m for m in consumo["meses"]}
    orden = sorted([*datos, *consumo["ausentes"]])
    for claves in _bloques(orden, 12):
        html = titulo("Cobertura", "El detalle de cada mes")
        filas = []
        for clave in claves:
            m = datos.get(clave)
            if not m:
                filas.append((mes(clave), "s/d", "s/d", "Ausente", "s/d"))
                continue
            calidad = []
            for campo, marca in (
                ("horas_faltantes", "faltan"),
                ("horas_estimadas", "estim."),
                ("horas_metodo_desconocido", "s/m"),
            ):
                if m[campo]:
                    calidad.append(f"{m[campo]} {marca}")
            fila = [
                mes(clave),
                num(m["consumo_kwh"], 3),
                num(m["excedentes_kwh"], 3),
                ", ".join(calidad) or "Sin incidencias",
            ]
            if v:
                info = v["meses"][clave]
                fila.extend(
                    [
                        info["condiciones_de"] + "*" if info["extrapoladas"] else "Propia",
                        info["devengo"].strftime("%d/%m")
                        + ("†" if info["devengo_estimado"] else ""),
                    ]
                )
            else:
                fila.append(num(m["horas_esperadas"], 0))
            filas.append(fila)
        html += tabla(
            ["Mes", "Red · kWh", "Vertido · kWh", "Horas"]
            + (["Factura", "Devengo"] if v else ["Previstas"]),
            filas,
        )
        html += '<p class="sub">Estim. indica horas estimadas, s/m significa método desconocido y s/d indica que falta el dato completo.</p>'
        if v:
            html += '<p class="sub">* Condiciones de otra factura aplicadas como hipótesis. † Devengo estimado.</p>'
        yield html


def _detalle_validacion(v):
    balance = v["balance"]
    html = ""
    if balance["ajustes"]:
        cambios = [(_CAMPOS[k], euros(d, True)) for k, d in balance["ajustes"].items() if d]
        if cambios:
            html += "<h3>Por qué difieren la reconstrucción y las facturas</h3>"
            html += '<p class="sub">Solo se incluyen los días facturados. Un signo positivo indica que la simulación de la tarifa fija supera el importe del documento.</p>'
            html += tabla(
                ["Concepto", "Reconstrucción menos factura"],
                cambios,
                ("Diferencia neta", euros(balance["desviacion"], True)),
            )
    if balance["diferencias"]:
        textos = [
            f"{mes(k)} · {'compra' if flujo == 'energia' else 'vertido'} {franja} ({num(d, 3)} kWh)"
            for k, flujo, franja, d in balance["diferencias"]
        ]
        html += (
            '<p class="sub">Diferencias por franja entre lo impreso y Datadis. '
            + ". ".join(textos[:4])
            + ".</p>"
        )
        if len(textos) > 4:
            html += '<p class="sub">Hay más franjas que revisar en el desglose original.</p>'
    return html + _tramo_real(v)


def _facturas(v):
    balance = v["balance"]
    filas, total, completas = balance["filas"], balance["total"], balance["completas"]
    html = titulo("Validación", "Tus facturas frente al PVPC")

    def fechas(f):
        return f"{f['desde']:%d/%m} – {f['hasta']:%d/%m}"

    def fila(t, f):
        return (
            t,
            euros(f["facturado"]),
            euros(f["simulado"]),
            euros(f["pvpc"]),
            euros(f["delta"], True),
        )

    if total and total["delta"] is not None:
        html += cifras(
            ("Facturado", euros(total["facturado"])),
            ("PVPC estimado", euros(total["pvpc"])),
            ("PVPC menos factura", euros(total["delta"], True)),
        )
    html += "<p>Cada fila compara el importe neto facturado con la reconstrucción de tu tarifa y el PVPC para los mismos días y horas de Datadis.</p>"
    html += tabla(
        ["Días incluidos", "Factura", "Reconstrucción", "PVPC", "PVPC menos factura"],
        [fila(fechas(f), f) for f in filas],
        fila("Total", total) if total else None,
    )
    if not total:
        html += '<p class="sub">Hay intervalos sin factura entre los documentos. Se muestran por separado.</p>'
    if any(f["pvpc"] is None for f in filas):
        html += (
            '<p class="sub">s/d indica que faltan precios o que la liquidación está pendiente.</p>'
        )
    if any(f["parcial"] for f in filas):
        html += '<p class="sub">Las facturas parciales se calculan solo para los días indicados. No se suman a la simulación mensual de la portada.</p>'
        if completas and completas["delta"] is not None:
            html += aviso(
                "Solo meses completos · " + fechas(completas),
                f"Facturado, {euros(completas['facturado'])}. PVPC estimado, {euros(completas['pvpc'])}. Diferencia, {euros(completas['delta'], True)}.",
            )
    html += "<h3>Cómo se han conciliado los documentos</h3>"

    def meses_con(campo):
        nombres = [mes(f["hasta"].isoformat()[:7]).lower() for f in filas if f[campo]]
        return (
            " y ".join(nombres)
            if len(nombres) < 3
            else ", ".join(nombres[:-1]) + " y " + nombres[-1]
        )

    if v["copias"]:
        html += (
            "<p>Copias idénticas excluidas · "
            + ", ".join(mes(d.isoformat()[:7]).lower() for d in v["copias"])
            + ".</p>"
        )
    if corregidas := meses_con("rectificada"):
        html += f"<p>En {corregidas} el abono cancela íntegramente la factura original. Solo se cuenta la rectificativa.</p>"
    if diferencias := meses_con("diferencia_franjas_kwh"):
        html += f"<p>En {diferencias} la suma de las franjas impresas difiere en 0,01 kWh del total, que coincide con Datadis al redondear.</p>"
    if any(f["qr"] for f in filas):
        conceptos = {k for f in filas for k in f["qr"]}
        detalle = " y ".join(
            "energía" if k == "energia" else "excedentes" for k in sorted(conceptos)
        )
        html += f"<p>El QR difiere del desglose impreso en {detalle}. Se ha usado el desglose de la factura.</p>"
    if pendientes := meses_con("revisar"):
        html += f"<p>Revisa los conceptos pendientes o tipos fiscales de {pendientes}.</p>"
    return html


def _cotejo(v):
    html = "<h3>Factura y reconstrucción</h3>"
    html += tabla(
        ["Mes", "Facturado", "Simulado", "Diferencia", "Revisión"],
        [
            (
                mes(k),
                euros(r["facturado_eur"]),
                euros(r["simulado_eur"]),
                euros(r["diferencia_eur"], True),
                "Pendiente" if r["requiere_revision"] else "Conforme",
            )
            for k, r in sorted(v["cotejos"].items())
        ],
    )
    if len(v["cotejos"]) == 1:
        r = next(iter(v["cotejos"].values()))
        cambios = [
            f"{_CAMPOS[k].lower()} {euros(f['diferencia'], True)}"
            for k, f in r["conceptos_eur"].items()
            if f["diferencia"]
        ]
        if cambios:
            html += "<p>Simulación menos documento · " + ", ".join(cambios) + ".</p>"
        if all(
            f["estado"] in ("coincide", "compatible_con_redondeo")
            for grupo in r["franjas"].values()
            for f in grupo.values()
        ):
            html += "<p>Los kWh de las seis líneas de compra y vertido coinciden con Datadis a la precisión de la factura.</p>"
        else:
            html += (
                "<p>Hay diferencias por franja. Contrasta los kWh con el documento original.</p>"
            )
        if r["discrepancias_qr"]:
            html += (
                "<p>El QR difiere del detalle impreso en "
                + ", ".join(
                    "energía" if k == "energia" else "excedentes" for k in r["discrepancias_qr"]
                )
                + ". Se ha usado el desglose impreso.</p>"
            )
        if r["sin_explicar_eur"] or r["faltan"]:
            html += aviso(
                "Conciliación incompleta",
                "Residuo sin explicar · "
                + euros(r["sin_explicar_eur"])
                + ". Revisa los conceptos de la factura.",
                True,
            )
    return html + _tramo_real(v)


def _tramo_real(v):
    html = ""
    if v["comparacion"] and v["comparacion"]["tramo_real"]:
        primero, ultimo, delta = v["comparacion"]["tramo_real"]
        intervalo = (
            mes(primero) if primero == ultimo else mes(primero) + " a " + mes(ultimo).lower()
        )
        texto = (
            f"El PVPC habría costado {euros(abs(delta))} {'más' if delta > 0 else 'menos'}."
            if delta
            else "Ambas tarifas habrían empatado."
        )
        html += aviso(
            "Simulación mensual con lecturas reales · " + intervalo,
            texto + " Se mantienen las mismas condiciones y fechas fiscales de la simulación.",
        )
    return html


def _ofertas(mercado):
    filas = mercado["filas"]
    for bloque in _bloques(filas, 14) if filas else [[]]:
        html = titulo("Comparación histórica", "Tarifas del mismo periodo")
        if filas:
            nombre, total, _, ahorro, _ = filas[0]
            base = mercado["actual"]
            ganan = sum(f[1] == total for f in filas)
            detalle = (
                "Hay empate entre alternativas."
                if ganan > 1
                else f"{nombre} es la alternativa de menor coste."
            )
            if base is None:
                detalle += " Falta el coste actual para calcular un ahorro."
            elif ahorro < 0:
                detalle += f" El contrato actual habría costado {euros(abs(ahorro))} menos."
            elif ahorro > 0:
                detalle += f" Habría ahorrado {euros(ahorro)} frente al contrato actual."
            else:
                detalle += " Empata con el contrato actual."
            html += destacado("Menor coste entre alternativas", euros(total), detalle)
            html += "<h3>Coste total y ahorro frente al contrato actual</h3>"
            entradas = [("Actual", euros(base), "—", "—", "—")] if base is not None else []
            entradas.extend(
                (nombre, euros(t), euros(c), euros(a, True), euros(rec, True))
                for nombre, t, c, a, rec in bloque
            )
            html += tabla(["Tarifa", "Total", "Cambio incluido", "Ahorro", "Recurrente"], entradas)
            html += '<p class="sub">El ahorro recurrente excluye promociones y costes de cambio. Un ahorro negativo equivale a pagar más. Las alternativas se identifican por número para preservar la privacidad.</p>'
            if mercado["compensacion"] is not None:
                html += f"<p>Abono de excedentes en la referencia · {euros(mercado['compensacion'])}.</p>"
        html += aviso(
            "Alcance de la comparación",
            f"{len(filas)} alternativas elegibles, {mercado['pendientes']} pendientes y {mercado['excluidas']} excluidas. "
            f"{mercado['hipotesis']} escenarios hipotéticos fuera de la clasificación. "
            "Confirma precios vigentes, servicios y permanencia antes de cambiar.",
            True,
        )
        html += (
            '<p class="sub">Fuente · '
            + ("Fichas CNMC revisadas" if mercado["cnmc"] else "Condiciones aportadas")
            + " y lecturas locales de Datadis. Resultado limitado al periodo observado.</p>"
        )
        yield html


def renderizar(modelo):
    consumo = modelo["consumo"]
    v = modelo.get("validacion")
    paginas = []
    if v:
        paginas.append(_portada(v))
    if "mercado" in modelo:
        paginas.extend(_ofertas(modelo["mercado"]))
    paginas.extend(_energia(consumo))
    if v:
        paginas.append(_costes(v, consumo))
    paginas.extend(_cobertura(modelo))
    if v:
        filas = v["balance"]["filas"]
        if len(filas) > 3 or v["copias"] or any(f["parcial"] or f["rectificada"] for f in filas):
            paginas[-1] += _detalle_validacion(v)
            paginas.append(_facturas(v))
        else:
            paginas[-1] += _cotejo(v)
    paginas.append(_fuentes(modelo))
    estilo = Path(__file__).with_name("estilo.css").read_text(encoding="utf-8")
    intervalo = mes(modelo["desde"])
    if modelo["desde"] != modelo["hasta"]:
        intervalo += " a " + mes(modelo["hasta"]).lower()
    logo = '<svg width="32" height="23" aria-hidden="true"><path d="M1 12h7l5-9 6 17 5-8h7" fill="none" stroke="#008170" stroke-width="3"/></svg>'
    cabecera = f"<header><strong>{logo}Informe energético</strong><span>{escape(intervalo)}</span></header>"
    partes = [
        f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
    <title>Informe energético · {escape(intervalo)}</title><style>{estilo}</style></head><body><main>"""
    ]
    for n, pagina in enumerate(paginas, 1):
        partes.append(f"""<article>{cabecera}{pagina}<div class="spacer"></div>
            <footer><span>Asesor energético · {modelo["fecha"]:%d/%m/%Y}</span>
            <b>{n:02d} / {len(paginas):02d}</b></footer></article>""")
    return "".join(partes) + "</main></body></html>", len(paginas)

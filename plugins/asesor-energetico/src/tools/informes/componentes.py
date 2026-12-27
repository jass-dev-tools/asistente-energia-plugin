"""Componentes HTML estáticos y gráficos vectoriales de los agregados."""

from html import escape

MESES = [
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
]


def mes(clave):
    return MESES[int(clave[5:]) - 1].capitalize() + " " + clave[:4]


def num(valor, decimales=2):
    if valor is None:
        return "s/d"
    return f"{valor:,.{decimales}f}".translate(str.maketrans(",.", ".,"))


def euros(valor, signo=False):
    if valor is None:
        return "s/d"
    return ("+" if signo and valor > 0 else "") + num(valor) + " €"


def tabla(titulos, filas, total=None):
    def fila(valores, tag="td"):
        return "<tr>" + "".join(f"<{tag}>{escape(str(v))}</{tag}>" for v in valores) + "</tr>"

    pie = f"<tfoot>{fila(total)}</tfoot>" if total else ""
    clase = "dense" if len(filas) > 8 else ""
    return (
        f'<div class="scroll"><table class="{clase}"><thead>{fila(titulos, "th")}</thead>'
        f"<tbody>{''.join(fila(f) for f in filas)}</tbody>{pie}</table></div>"
    )


def aviso(titulo, texto, alerta=False):
    clase = "callout warn" if alerta else "callout"
    return f'<section class="{clase}"><strong>{escape(titulo)}</strong><p>{escape(texto)}</p></section>'


def titulo(seccion, texto):
    return f'<div class="kicker">{escape(seccion)}</div><h2>{escape(texto)}</h2>'


def destacado(etiqueta, valor, detalle):
    curvas = "".join(
        f'<circle cx="170" cy="-4" r="{r}" fill="none" stroke="#56998e"/>'
        for r in range(25, 175, 13)
    )
    return f"""<section class="hero"><svg aria-hidden="true" viewBox="0 0 170 120">{curvas}</svg>
        <div class="kicker">{escape(etiqueta)}</div><div class="big">{escape(valor)}</div>
        <p>{escape(detalle)}</p></section>"""


def cifras(*datos):
    filas = "".join(
        f"<div><small>{escape(k)}</small><strong>{escape(v)}</strong></div>" for k, v in datos
    )
    return f'<section class="stats">{filas}</section>'


def grafico(series, horario=False):
    """Ejes desde cero con una escala común a los dos flujos. Los huecos se marcan."""
    maximo = max((float(v) for _, a, b in series for v in (a, b) if v is not None), default=0)
    alto = 152
    ancho = 625 / len(series)
    barra = min(ancho * 0.39, 28)
    nombre = "Media por hora local" if horario else "Energía mensual"
    svg = [
        f'<div class="scroll"><svg class="chart" role="img" aria-label="{nombre} en kWh" viewBox="0 0 690 212">'
    ]
    for i in range(5 if maximo else 1):
        y = 174 - alto * i / 4
        escala = num(maximo * i / 4, 2 if maximo < 10 else (1 if maximo < 100 else 0))
        svg.append(
            f'<path d="M56 {y}h625" stroke="#d7e3e1"/><text x="49" y="{y + 4}" text-anchor="end">{escala}</text>'
        )
    for i, (label, a, b) in enumerate(series):
        x = 56 + (i + 0.5) * ancho
        if not horario or i % 2 == 0:
            svg.append(f'<text x="{x}" y="196" text-anchor="middle">{escape(label)}</text>')
        for v, offset, color, tipo in (
            (a, -barra - 1, "#058779", "Red"),
            (b, 1, "#df8b22", "Vertido"),
        ):
            if v is None:
                if not horario:
                    svg.append(
                        f'<text x="{x + offset + barra / 2}" y="169" text-anchor="middle">×</text>'
                    )
                continue
            h = float(v) * alto / (maximo or 1)
            svg.append(
                f'<rect x="{x + offset}" y="{174 - h}" width="{barra}" height="{h}" rx="1.5" fill="{color}">'
                f"<title>{escape(label)} · {tipo} · {num(v, 3)} kWh</title></rect>"
            )
    return "".join(svg) + "</svg></div>"

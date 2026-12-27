"""Extracción local. Nunca se navega a los enlaces ni se conserva el documento."""

import io
import re
import shutil
import subprocess
from contextlib import closing
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pypdfium2 as pdfium
import zxingcpp
from PIL import Image, ImageOps
from pypdf import PdfReader

from .perfil import ErrorFactura, es_enlace_cnmc, numero, parametros_qr, perfil

NUM = r"([0-9]{1,3}(?:\.[0-9]{3})+(?:,[0-9]+)?|[0-9]+(?:[.,][0-9]+)?)"
FECHA = r"(\d{1,2}/\d{1,2}/\d{4})"
ETIQUETAS = {
    "imp": rf"(?:total (?:de la )?factura|importe total|total a pagar)\s*:?\s*{NUM}\s*(?:€|eur)",
    "total": rf"consumo (?:total|(?:total )?facturado|del periodo)\s*:?\s*{NUM}\s*kwh",
}
for i, franja in enumerate(("punta", "llano", "valle"), 1):
    ETIQUETAS[f"cfp{i}"] = rf"consumo facturado (?:p{i}|{franja})\s*:?\s*{NUM}\s*kwh"
for i, franja in enumerate(("punta", "valle"), 1):
    ETIQUETAS[f"pp{i}"] = rf"potencia contratada (?:p{i}|{franja})\s*:?\s*{NUM}\s*kw"

EMPRESA = r"([a-záéíóúüñ .,&'-]{2,75}\s+s\.?\s*[al]\.?(?:\s*u\.?)?)"


def campos_visibles(texto):
    """Solo etiquetas inequívocas. Nunca se devuelve el texto libre del documento."""
    datos = {}

    def agregar(clave, valor):
        if clave in datos and datos[clave] != valor:
            raise ErrorFactura("Hay datos visibles contradictorios. Revisa una factura por vez.")
        datos[clave] = valor

    for original in texto.splitlines():
        linea = original.strip().lower()
        for clave, patron in ETIQUETAS.items():
            m = re.fullmatch(patron, linea)
            if m:
                valor = m[1]
                if "," in valor:
                    valor = valor.replace(".", "").replace(",", ".")
                elif (
                    clave != "pp1"
                    and clave != "pp2"
                    and re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+", valor)
                ):
                    raise ErrorFactura("Separador decimal ambiguo. Confirma la cantidad impresa.")
                agregar(clave, valor)
        m = re.fullmatch(
            rf"per[ií]odo (?:de facturaci[oó]n|facturado)\s*:?\s*(?:del? )?{FECHA} (?:a[l]?|-) {FECHA}",
            linea,
        )
        if m:
            try:
                inicio, fin = [datetime.strptime(v, "%d/%m/%Y").date() for v in m.groups()]
            except ValueError:
                continue
            agregar("inif", inicio.isoformat())
            agregar("finf", fin.isoformat())
        m = re.fullmatch(r"comercializadora\s*:\s*(r2-[a-z0-9]{3,4})", linea)
        if m:
            agregar("com", m[1].upper())
        empresa = re.fullmatch(
            rf"comercializadora\s*:\s*{EMPRESA}", original.strip(), re.IGNORECASE
        )
        if not empresa:
            empresa = re.match(
                rf"atención al cliente\s*\({EMPRESA}\)", original.strip(), re.IGNORECASE
            )
        if empresa:
            agregar("empresa", empresa[1])
    if re.search(r"tarifa de acceso\s*:", texto, re.IGNORECASE) and re.search(
        r"^\s*2\.0\s*TD\b", texto, re.IGNORECASE | re.MULTILINE
    ):
        datos["peaje"] = "18"
    return datos


def detalle_energia(texto, avisos):
    """Separar los kWh de cada flujo y conservar el signo de los importes impresos."""
    detalle = {}
    patron = re.compile(
        r"(término de energ[ií]a|compensación excedente autoconsumo)\s+P([123])\s+"
        r"(-?\d+(?:[.,]\d+)?)\s*kWh\s+(\d+(?:[.,]\d+)?)\s*(?:€|eur)/kWh\s+"
        r"(-?\d+(?:[.,]\d+)?)\s*(?:€|eur)",
        re.IGNORECASE,
    )
    for linea in texto.splitlines():
        m = patron.fullmatch(linea.strip())
        if not m:
            continue
        concepto = "energia" if m[1].lower().startswith("término") else "excedentes"
        if concepto == "energia" and m[3].startswith("-"):
            avisos.append("Hay ajustes de consumo negativos. Revisa el desglose antes de sumar.")
            return {}
        periodo = "P" + m[2]
        filas = detalle.setdefault(concepto, {})
        if periodo in filas:
            avisos.append("Hay varias líneas para la misma franja. Revisa el desglose por fechas.")
            return {}
        filas[periodo] = {
            "kwh": numero(m[3].lstrip("-"), "kwh"),
            "precio_eur_kwh": numero(m[4], "energia"),
            "importe_eur": numero(m[5], "eur"),
        }
    return detalle


def gastos_impresos(texto, avisos):
    """Leer alquiler y tipos únicamente de líneas de liquidación inequívocas."""
    importe = r"(\d{1,9}(?:[.,]\d{1,2})?)\s*(?:€|eur)"
    tipo = r"(\d{1,3}(?:[.,]\d{1,8})?)\s*%"
    patrones = {
        "cargos_suministro_eur": rf"financiación bono social(?:\s+\([^()]+\))?\s+\d+ días\s+\d+[.,]\d+\s*€/día\s+{importe}",
        "alquiler_eur": rf"alquiler(?: de contador)?\s+{importe}",
        "iee_pct": rf"impuesto el[ée]ctrico\s+{importe}\s+{tipo}\s+{importe}",
        "iva_pct": rf"iva\s+(?:{tipo}\s+)?{importe}\s+{tipo}\s+{importe}",
    }
    gastos = {}
    lineas = [linea.strip() for linea in texto.splitlines()]
    for campo, patron in patrones.items():
        expresion = re.compile(patron, re.IGNORECASE)
        filas = [m for linea in lineas if (m := expresion.fullmatch(linea))]
        if not filas:
            continue
        if len(filas) > 1:
            avisos.append(f"Varias líneas de {campo}. Confirma el desglose del periodo.")
            continue
        if campo in ("alquiler_eur", "cargos_suministro_eur"):
            gastos[campo] = numero(filas[0][1], "eur")
            continue
        *etiqueta, base, porcentaje, cuota = filas[0].groups()
        tasa = Decimal(porcentaje.replace(",", "."))
        diferencia = abs(numero(base, "eur") * tasa / 100 - numero(cuota, "eur"))
        if (
            tasa > 100
            or diferencia > Decimal("0.005")
            or (etiqueta and etiqueta[0] and Decimal(etiqueta[0].replace(",", ".")) != tasa)
        ):
            avisos.append(f"Comprueba la base, tipo y cuota de {campo}.")
            continue
        gastos[campo] = tasa
        gastos[campo.replace("_pct", "_eur")] = numero(cuota, "eur")
    return gastos


def maximas_impresas(texto, avisos):
    """Conservar las etiquetas de la tabla anual, incluso si no son las del QR."""
    titulo = re.compile(r"potencias máximas (?:demandadas )?del último año\s*:?", re.IGNORECASE)
    fila = re.compile(r"P([1-6])\s*:\s*(?:sin datos|(\d+(?:[.,]\d+)?)\s*(kW|W))", re.IGNORECASE)
    valores = {}
    en_tabla = False
    for linea in texto.splitlines():
        linea = linea.strip()
        if titulo.fullmatch(linea):
            en_tabla = True
            continue
        if not en_tabla or not linea:
            continue
        m = fila.fullmatch(linea)
        if not m:
            en_tabla = False
            continue
        campo = "P" + m[1]
        if campo in valores:
            avisos.append("Máximas anuales repetidas. Confirma la tabla de potencia.")
            return {}
        valor = None
        if m[2]:
            if m[3].lower() == "w" and re.fullmatch(r"\d{1,3}\.\d{3}", m[2]):
                avisos.append("Máximas anuales con separador ambiguo en W. Confirma los kW.")
            else:
                valor = Decimal(m[2].replace(",", ".")) / (1000 if m[3].lower() == "w" else 1)
        valores[campo] = valor
    return valores


def contrastar_detalle(resultado, texto):
    factura, avisos = resultado["factura"], resultado["avisos"]
    maximas = maximas_impresas(texto, avisos)
    if maximas:
        factura["maximas_anuales_impresas_kw"] = maximas
        if any(v is not None for k, v in maximas.items() if k not in ("P1", "P2")):
            avisos.append(
                "Hay máximas fuera de P1 y P2. Comprueba las etiquetas con la distribuidora."
            )
    gastos = gastos_impresos(texto, avisos)
    if gastos:
        factura["gastos_impresos"] = gastos
    detalle = detalle_energia(texto, avisos)
    if not detalle:
        return
    factura["detalle_impreso"] = detalle
    for concepto, filas in detalle.items():
        if len(filas) < 3:
            avisos.append(f"Desglose parcial de {concepto}. Comprueba las franjas restantes.")
            continue
        kwh = sum(fila["kwh"] for fila in filas.values())
        importe = sum(fila["importe_eur"] for fila in filas.values())
        if concepto == "energia":
            if factura["total_declarado_kwh"] not in (None, kwh):
                avisos.append("El desglose de energía no coincide con el total impreso.")
            if any(factura["kwh"][p] not in (None, fila["kwh"]) for p, fila in filas.items()):
                avisos.append(
                    f"El detalle de energía suma {kwh} kWh y difiere del perfil por franjas."
                )
        esperado = abs(importe) if concepto == "excedentes" else importe
        if factura[concepto + "_eur"] not in (None, esperado):
            avisos.append(
                f"Discrepancia en {concepto}. El desglose suma {importe} € para {kwh} kWh. "
                "Comprueba el importe antes de comparar."
            )


def leer_ocr(imagen):
    if not shutil.which("tesseract"):
        return ""
    buffer = io.BytesIO()
    imagen.save(buffer, format="PNG")
    try:
        resultado = subprocess.run(
            ["tesseract", "stdin", "stdout", "-l", "spa", "--psm", "6"],
            input=buffer.getvalue(),
            capture_output=True,
            check=False,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return resultado.stdout.decode("utf8", errors="replace") if not resultado.returncode else ""


def paginas_pdf(ruta):
    pdf = PdfReader(ruta)
    if pdf.is_encrypted and not pdf.decrypt(""):
        raise ErrorFactura("El PDF está protegido. Facilita una copia legible o el QR.")
    if len(pdf.pages) > 20:
        raise ErrorFactura("Separa la factura en un documento de hasta 20 páginas.")
    with pdfium.PdfDocument(ruta) as documento:
        for i, pagina in enumerate(pdf.pages):
            enlaces = []
            for anotacion in pagina.annotations or []:
                accion = anotacion.get_object().get("/A")
                if accion:
                    enlaces.append(str(accion.get_object().get("/URI", "")))
            texto = pagina.extract_text() or ""
            enlaces.extend(
                re.findall(
                    r"https://comparador\.cnmc\.gob\.es/comparador/QRE\?\S+", texto, re.IGNORECASE
                )
            )
            with closing(documento[i]) as hoja:
                escala = min(3.5, 4000 / max(hoja.get_size()))
                imagen = hoja.render(scale=escala, grayscale=True).to_pil()
                yield imagen, texto, enlaces


def paginas(ruta):
    if ruta.stat().st_size > 40 * 1024 * 1024:
        raise ErrorFactura("El archivo supera 40 MiB. Facilita solo la página del QR.")
    with ruta.open("rb") as f:
        pdf = f.read(5) == b"%PDF-"
    if pdf:
        yield from paginas_pdf(ruta)
    else:
        with Image.open(ruta) as imagen:
            if imagen.width * imagen.height > 40_000_000:
                raise ErrorFactura("Imagen demasiado grande. Recorta la zona del QR.")
            yield ImageOps.exif_transpose(imagen).convert("L"), "", []


def analizar_archivo(ruta: Path, *, comprobar_suministro=None):
    if ruta.suffix.lower() == ".txt":
        with ruta.open(encoding="utf-8-sig") as f:
            url = f.read(16385).strip()
        resultado = perfil(parametros_qr(url), "enlace")
        if comprobar_suministro:
            comprobar_suministro(url, "")
        return resultado
    urls, textos = set(), []
    ocr = False
    for imagen, texto, enlaces in paginas(ruta):
        codigos = zxingcpp.read_barcodes(imagen, formats=zxingcpp.BarcodeFormat.QRCode)
        urls.update(
            u for u in enlaces + [c.text for c in codigos] if es_enlace_cnmc(u) and "?" in u
        )
        if not texto.strip():
            texto = leer_ocr(imagen)
            ocr = ocr or bool(texto.strip())
        textos.append(texto)
    if len(urls) > 1:
        raise ErrorFactura("Hay varios enlaces de factura distintos. Facilita una factura por vez.")
    texto = "\n".join(textos)
    visibles = campos_visibles(texto)
    url = urls.pop() if urls else ""
    if url:
        resultado = perfil(parametros_qr(url), "qr_o_enlace")
        if ocr and visibles:
            resultado["avisos"].append("Confirma los campos visibles reconocidos por OCR.")
    elif visibles:
        resultado = perfil(visibles, "ocr" if ocr else "texto_pdf")
        resultado["avisos"].append("Sin QR. Confirma los datos reconocidos en el documento.")
    else:
        raise ErrorFactura(
            "Sin QR ni campos legibles. Facilita el enlace de la CNMC o una imagen más clara."
        )

    factura = resultado["factura"]
    if not resultado["contrato"]["peaje"] and visibles.get("peaje") == "18":
        resultado["contrato"]["peaje"] = "2.0TD"
    resultado["contrato"]["comercializadora_nombre"] = visibles.get("empresa")
    total = numero(visibles["total"], "kwh") if "total" in visibles else None
    factura["total_declarado_kwh"] = total
    if (
        total is not None
        and factura["subtotal_kwh"] is not None
        and total < factura["subtotal_kwh"]
    ):
        resultado["avisos"].append(
            "El subtotal supera el consumo declarado. Confirma ambos valores."
        )
    controles = {
        "total": factura["total_kwh"],
        "imp": factura["importe_eur"],
        "inif": factura["inicio"],
        "finf": factura["fin"],
        "com": resultado["contrato"]["comercializadora_codigo"],
        **{"cf" + k.lower(): v for k, v in factura["kwh"].items()},
        **{"p" + k.lower(): v for k, v in resultado["contrato"]["potencia_kw"].items()},
    }
    for campo, valor in controles.items():
        if valor is None or campo not in visibles:
            continue
        visible = visibles[campo]
        if campo not in ("inif", "finf", "com"):
            visible = numero(
                visible, "eur" if campo == "imp" else "kw" if campo.startswith("pp") else "kwh"
            )
        if campo in ("inif", "finf"):
            valor = valor.isoformat()
        if valor != visible:
            resultado["avisos"].append(
                f"Discrepancia en {campo}. El perfil indica {valor} y el documento {visible}. "
                "Confirma el dato antes de comparar."
            )
    contrastar_detalle(resultado, texto)
    if comprobar_suministro:
        comprobar_suministro(url, texto)
    return resultado


def _relacion_documental(texto, claves):
    """Sustituir referencias impresas por índices efímeros dentro de un solo lote."""

    def indice(valor):
        return claves.setdefault(valor, len(claves))

    cabecera = re.search(
        r"(?im)^Número de factura:\s+Periodo de facturación:\s+Fecha de factura:\s+"
        r"Fecha de cargo:\s+([A-Z0-9/-]{4,40})\s+\d{2}/\d{2}/\d{4} - \d{2}/\d{2}/\d{4}\s+"
        r"\d{2}/\d{2}/\d{4}\s+(\d{2}/\d{2}/\d{4})\s*$",
        texto,
    )
    if not cabecera:
        return {}
    datos = {"id": indice(cabecera[1])}
    try:
        datos["cargo"] = datetime.strptime(cabecera[2], "%d/%m/%Y").date()
    except ValueError:
        pass
    for tipo, etiqueta in (("abono", "abono"), ("rectifica", "rectificativa")):
        referencias = {
            indice(x)
            for x in re.findall(rf"(?i)\b{etiqueta} de la factura\s+([A-Z0-9/-]{{4,40}})\b", texto)
        }
        if len(referencias) > 1:
            raise ErrorFactura("Hay referencias de rectificación contradictorias.")
        if referencias:
            datos[tipo] = referencias.pop()
    return datos


def leer_lote(rutas, *, al_identificar=None, relaciones=None):
    """Comparar identificadores solo en memoria. Nunca pasan a los perfiles ni a los errores."""
    identificadores = set()
    faltan = False
    claves = {}

    def comprobar(url, texto):
        nonlocal faltan
        valores = [v for k, v in parse_qsl(urlsplit(url).query) if k.lower() == "cups"]
        valores.extend(re.findall(r"(?im)^\s*CUPS\s*:?\s*(ES[A-Z0-9]+)\s*$", texto))
        if al_identificar:
            valores.extend(re.findall(r"(?i)\bES[0-9]{16}[A-Z]{2}(?:[0-9][A-Z])?\b", texto))
        codigos = {v.strip().upper() for v in valores if v.strip()}
        if al_identificar:
            codigos = {c.removesuffix("0F") if len(c) == 22 else c for c in codigos}
        identificadores.update(codigos)
        if relaciones is not None:
            relaciones.append(_relacion_documental(texto, claves))
        if not any(re.fullmatch(r"ES[0-9]{16}[A-Z]{2}(?:[0-9][A-Z])?", v) for v in codigos):
            faltan = True

    perfiles = []
    for ruta in rutas:
        try:
            perfiles.append(analizar_archivo(ruta, comprobar_suministro=comprobar))
        except Exception:  # noqa: BLE001
            # Los errores del decodificador pueden contener texto privado o la ruta.
            perfiles.append(None)
    estado = "distintos" if len(identificadores) > 1 else "sin_verificar" if faltan else "coinciden"
    if al_identificar and len(identificadores) == 1 and estado == "coinciden":
        al_identificar(next(iter(identificadores)))
    return perfiles, estado

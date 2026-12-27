"""Publicación de informes autónomos en una carpeta local privada."""

import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from pypdf import PdfReader

from .plantilla import renderizar


class ErrorInforme(ValueError):
    """Error de publicación sin rutas ni texto personal."""


def _pdf(carpeta, paginas):
    chrome = next(
        (
            p
            for nombre in (
                "chromium",
                "chromium-browser",
                "google-chrome",
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            )
            if (p := shutil.which(nombre))
        ),
        None,
    )
    if not chrome:
        raise ErrorInforme("Para exportar PDF instala Chrome o Chromium, o usa --formato html.")
    destino = carpeta / "informe.pdf"
    try:
        subprocess.run(
            [
                chrome,
                "--headless",
                "--no-first-run",
                "--disable-background-networking",
                "--disable-extensions",
                "--disable-sync",
                "--disable-component-update",
                "--host-resolver-rules=MAP * ~NOTFOUND",
                "--no-pdf-header-footer",
                f"--user-data-dir={carpeta / 'perfil'}",
                f"--print-to-pdf={destino}",
                (carpeta / "informe.html").as_uri(),
            ],
            check=True,
            timeout=60,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env={
                k: v
                for k, v in os.environ.items()
                if k in ("PATH", "HOME", "TMPDIR", "LANG", "XDG_RUNTIME_DIR")
            },
        )
        documento = PdfReader(destino)
        if len(documento.pages) != paginas or any(
            not p.extract_text().strip() for p in documento.pages
        ):
            raise ErrorInforme(
                "Revisa la paginación del PDF. El HTML se puede generar por separado."
            )
    except (OSError, subprocess.SubprocessError):
        raise ErrorInforme(
            "La impresión local ha fallado. Puedes generar el HTML por separado."
        ) from None


def publicar(modelo, salida, formato="ambos"):
    """Crear sin sobrescribir. Los ficheros temporales quedan en el mismo volumen."""
    formatos = ("html", "pdf") if formato == "ambos" else (formato,)
    if not set(formatos) <= {"html", "pdf"}:
        raise ErrorInforme("Formato desconocido.")
    if salida.is_symlink():
        raise ErrorInforme("Elige una carpeta local sin enlaces simbólicos.")
    salida.mkdir(parents=True, mode=0o700, exist_ok=True)
    destinos = [salida / ("informe." + ext) for ext in formatos]
    if any(p.exists() or p.is_symlink() for p in destinos):
        raise ErrorInforme("Ya hay un informe en el destino. Elige otra carpeta.")
    html, paginas = renderizar(modelo)
    with TemporaryDirectory(dir=salida.resolve()) as tmp:
        carpeta = Path(tmp)
        (carpeta / "informe.html").write_text(html, encoding="utf-8")
        if "pdf" in formatos:
            _pdf(carpeta, paginas)
        for destino in destinos:
            archivo = carpeta / destino.name
            archivo.chmod(0o600)
            os.link(archivo, destino)
    return destinos

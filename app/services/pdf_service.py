"""Exporta a PDF, con WeasyPrint, el mismo HTML que se visualiza en el navegador."""

import os
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

# Host ficticio: las rutas "/static/..." del HTML se resuelven en disco, sin red.
BASE_URL = "http://jinja-rpt.invalid/"

MSYS2_DLL_DIR = r"C:\msys64\mingw64\bin"


class PdfGenerationError(RuntimeError):
    """The PDF could not be generated."""


def _load_weasyprint():
    """Import WeasyPrint lazily so the HTML views work without Pango installed."""
    if sys.platform == "win32" and Path(MSYS2_DLL_DIR).is_dir():
        os.environ.setdefault("WEASYPRINT_DLL_DIRECTORIES", MSYS2_DLL_DIR)
    try:
        import weasyprint
        from weasyprint import urls
    except (ImportError, OSError) as error:
        raise PdfGenerationError(
            "WeasyPrint no está disponible. Revisa la instalación de Pango "
            f"(ver README). Detalle: {error}"
        ) from error
    return weasyprint, urls


def resolve_static_path(url, static_dir):
    """Map an application static URL to a file inside ``static_dir``.

    Cualquier otro recurso (red, ``file://``, rutas fuera de ``static``) se
    rechaza: el HTML puede provenir de plantillas editadas por usuarios.
    """
    parts = urlsplit(url)
    base = urlsplit(BASE_URL)
    static_root = Path(static_dir).resolve()
    if (parts.scheme, parts.netloc) == (base.scheme, base.netloc):
        path = unquote(parts.path)
        if path.startswith("/static/"):
            candidate = (static_root / path.removeprefix("/static/")).resolve()
            if candidate.is_relative_to(static_root) and candidate.is_file():
                return candidate
    raise ValueError(f"Recurso no permitido en el PDF: {url}")


def html_to_pdf(html, static_dir):
    """Convert a rendered report to PDF bytes."""
    weasyprint, urls = _load_weasyprint()

    class StaticOnlyFetcher(urls.URLFetcher):
        def fetch(self, url, headers=None):
            if url.startswith("data:"):
                return super().fetch(url, headers)
            path = resolve_static_path(url, static_dir)
            content_type = {
                ".css": "text/css; charset=utf-8",
                ".svg": "image/svg+xml",
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
            }.get(path.suffix.lower(), "application/octet-stream")
            return urls.URLFetcherResponse(
                url, path.read_bytes(), {"Content-Type": content_type}
            )

    try:
        return weasyprint.HTML(
            string=html, base_url=BASE_URL, url_fetcher=StaticOnlyFetcher()
        ).write_pdf()
    except Exception as error:
        raise PdfGenerationError(f"No se pudo generar el PDF: {error}") from error

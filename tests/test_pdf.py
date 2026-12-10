from html import unescape
from io import BytesIO
import json
from pathlib import Path
import re

from pypdf import PdfReader
import pytest

from app import create_app
from app.services.pdf_service import BASE_URL, resolve_static_path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = PROJECT_ROOT / "app" / "static"


def squash(text):
    """Compare text ignoring line wrapping."""
    return re.sub(r"\s+", "", text)


@pytest.fixture(scope="module")
def extensive():
    data = json.loads(
        (PROJECT_ROOT / "data" / "extensive_report.json").read_text(encoding="utf-8")
    )
    client = create_app({"TESTING": True}).test_client()
    html = client.get("/reports/extensive_report?role=admin").text
    response = client.get("/reports/extensive_report.pdf?role=admin")
    assert response.status_code == 200
    pages = [page.extract_text() for page in PdfReader(BytesIO(response.data)).pages]
    return data, html, pages


def test_extensive_report_spans_several_numbered_pages(extensive):
    _, _, pages = extensive

    assert len(pages) >= 5
    for number, text in enumerate(pages, start=1):
        assert squash(f"Página {number} de {len(pages)}") in squash(text)


def test_running_header_and_table_header_repeat(extensive):
    data, _, pages = extensive

    for text in pages[1:]:
        assert squash(data["title"]) in squash(text)
    table_pages = [text for text in pages if "– Agencia" in text]
    assert len(table_pages) >= 5
    assert all("UNIDAD" in text for text in table_pages)


def test_table_rows_are_not_split_between_pages(extensive):
    _, _, pages = extensive

    for text in pages:
        names = re.findall(r"– Agencia \d{3}", text)
        details = re.findall(r"\d(?:\.\d)?K? operaciones", text)
        assert len(names) == len(details)


def test_every_row_appears_exactly_once(extensive):
    data, _, pages = extensive
    document = squash("".join(pages))

    for unit in data["units"]:
        assert document.count(squash(unit["name"])) == 1


def test_signature_stays_with_the_footer(extensive):
    _, _, pages = extensive

    assert "Responsable del reporte" in pages[-1]
    assert "Documento generado automáticamente" in pages[-1]


def test_html_and_pdf_have_the_same_content(extensive):
    _, html, pages = extensive
    body = re.sub(r"<nav.*?</nav>|<head>.*?</head>|<thead>.*?</thead>", "", html, flags=re.S)
    fragments = [unescape(part).strip() for part in re.findall(r">([^<]+)<", body)]
    # Las etiquetas con text-transform cambian de mayúsculas en el PDF.
    document = squash("".join(pages)).casefold()

    missing = [
        part for part in fragments if part and squash(part).casefold() not in document
    ]
    # Un párrafo partido entre páginas queda separado por encabezado y pie.
    assert missing == []
    assert "Descargar PDF" not in "".join(pages)


@pytest.mark.parametrize("role", ["analyst", "consulta"])
def test_pdf_applies_role_restrictions(role):
    client = create_app({"TESTING": True}).test_client()

    response = client.get(f"/reports/sample_report.pdf?role={role}")
    text = squash("".join(p.extract_text() for p in PdfReader(BytesIO(response.data)).pages))

    assert squash("Mantener el control del gasto") not in text
    assert (squash("S/ 485,320.75") in text) == (role == "analyst")


def test_static_resources_resolve_inside_static_folder():
    path = resolve_static_path(f"{BASE_URL}static/img/logo.svg", STATIC_DIR)

    assert path == (STATIC_DIR / "img" / "logo.svg").resolve()


@pytest.mark.parametrize(
    "url",
    [
        "file:///C:/Windows/win.ini",
        "http://example.com/x.png",
        f"{BASE_URL}static/../routes.py",
        f"{BASE_URL}static/%2e%2e/routes.py",
        f"{BASE_URL}reports/sample_report",
    ],
)
def test_pdf_cannot_load_other_resources(url):
    with pytest.raises(ValueError):
        resolve_static_path(url, STATIC_DIR)

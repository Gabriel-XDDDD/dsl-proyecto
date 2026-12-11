# JINJA-RPT

Generador de reportes empresariales en HTML y PDF construido con Flask, Jinja2 y WeasyPrint.

## Instalación

WeasyPrint necesita la biblioteca Pango además de los paquetes de Python.

### Windows

```powershell
winget install --id MSYS2.MSYS2 -e
C:\msys64\usr\bin\bash.exe -lc "pacman -S --noconfirm mingw-w64-x86_64-pango"
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

La aplicación detecta `C:\msys64\mingw64\bin`. Si MSYS2 está en otra carpeta, define la variable `WEASYPRINT_DLL_DIRECTORIES` con esa ruta.

### macOS

```bash
brew install pango
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Ejecución y pruebas

En Windows:

```powershell
.venv\Scripts\python.exe run.py
.venv\Scripts\python.exe -m pytest
```

En macOS, con el entorno activado: `python run.py` y `pytest`.

La ejecución de `pytest` incluye el reporte de cobertura de `app` y falla si el
resultado es menor al 60%.

Abrir `http://127.0.0.1:5000` para elegir un reporte. Cada uno permite verlo, editar su plantilla y descargarlo como PDF. El editor con vista previa está en `/editor/sample_report`.

## Plantillas, filtros y documentos

| Ruta | Contenido |
|---|---|
| `app/templates/base.html` | Estructura general y bloques |
| `app/templates/partials/` | Barra de acciones, cabecera, resumen, observaciones y pie |
| `app/templates/macros/report_components.html` | Macros reutilizables |
| `app/templates/reports/` | Reportes que heredan de `base.html` |
| `app/filters.py` | Filtros personalizados |
| `app/permissions.py` | Roles, secciones y campos permitidos |
| `app/services/report_renderer.py` | JSON + plantilla + usuario → HTML |
| `app/services/pdf_service.py` | HTML → PDF |
| `app/static/css/print.css` | Página A4, márgenes, encabezado, pie y cortes |

### Filtros

| Filtro | Ejemplo | Resultado |
|---|---|---|
| `currency` | `{{ 1234.5\|currency("USD") }}` | `$ 1,234.50` |
| `percent_delta` | `{{ 110\|percent_delta(previous=100) }}` | `+10.0%` |
| `number_abbrev` | `{{ 2500000\|number_abbrev }}` | `2.5M` |
| `date_period` | `{{ "2026-11-04"\|date_period(granularity="weekly") }}` | `Semana 45 · 02/11/2026 – 08/11/2026` |
| `status_badge` | `{{ "aprobado"\|status_badge }}` | Etiqueta «Aprobado» |

Los valores nulos o inválidos se muestran como `—` (o «Sin estado»).

### Roles

El rol se indica con `?role=`; sin él se aplica `consulta`.

| Sección | `admin` | `analyst` | `consulta` |
|---|:-:|:-:|:-:|
| Empresa, periodo, resumen ejecutivo | Sí | Sí | Sí |
| Indicadores, tablas, observaciones | Sí | Sí | No |
| Conclusiones, costos | Sí | No | No |
| Guardar plantillas | Sí | No | No |

Los datos no permitidos se eliminan en el backend antes de renderizar. `executive_summary` es visible para todos, así que no debe contener cifras reservadas.

> **Aviso:** todavía no hay inicio de sesión. Cualquiera puede elegir `?role=admin`, por lo que la aplicación solo debe usarse en local y como demostración.

### Editor de plantillas

El editor está disponible en `/editor/<reporte>?role=<rol>`. Renderiza la
plantilla con los datos JSON del reporte después de cada cambio y muestra los
errores de Jinja2 sin reemplazar la última vista previa válida. También admite
tabulación dentro del código y guardado con `Ctrl+S` o `Cmd+S`.

Solo el rol `admin` puede guardar. Antes de reemplazar el archivo, el servidor
comprueba que la plantilla no esté vacía, no supere 200 KB y pueda renderizarse.
El guardado se realiza primero en un archivo temporal y después se reemplaza el
original de forma atómica.

Las plantillas se ejecutan con `ImmutableSandboxedEnvironment` y reciben los
datos filtrados según el rol. La vista previa se muestra en un `iframe` con
`sandbox`, de modo que el HTML generado no puede ejecutar scripts contra la
aplicación.

Para comprobar el flujo completo:

1. Iniciar la aplicación y abrir `/editor/sample_report?role=admin`.
2. Modificar el título de una sección y verificar la actualización automática.
3. Dejar un bloque Jinja2 sin cerrar y comprobar que se muestre el error.
4. Corregir la sintaxis, guardar y recargar el editor para confirmar la persistencia.
5. Cambiar a `analyst` o `consulta` y comprobar que el guardado quede deshabilitado.

### Formato de los datos

Cada archivo de `data/` es un reporte. Campos comunes:

- `template`, `title`, `currency`.
- `company`: `name`, `area` y, opcionalmente, `ruc` y `logo` (relativo a `static/`).
- `period`: `start`, `end` y `type` (`daily`, `weekly` o `monthly`).
- `executive_summary`, `observations`, `conclusions`: texto o lista de párrafos.
- `signature`: `name`, `position`.

Ver `data/sample_report.json`. El archivo `data/extensive_report.json` genera un PDF de varias páginas para comprobar la paginación.

### Integración con otros módulos

Para generar un reporte fuera de las rutas web (por ejemplo, desde el scheduler) se necesita un contexto de petición de Flask. `datos` es el diccionario leído del JSON:

```python
from app import create_app
from app.permissions import UserContext
from app.services.pdf_service import html_to_pdf

app = create_app()
with app.test_request_context():
    html = app.extensions["report_renderer"].render(datos, UserContext("analyst"))
    pdf = html_to_pdf(html, app.static_folder)
```

Errores posibles: `ReportDataError`, `ReportRenderError` y `PdfGenerationError`. Cuando exista inicio de sesión, `UserContext` debe construirse a partir de la sesión y no de la petición.

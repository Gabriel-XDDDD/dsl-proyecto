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

El diseñador está disponible en `/editor/<reporte>?role=<rol>` y abre por
defecto un **editor visual**. Permite cambiar título, categoría, moneda,
descripción, empresa y periodo mediante controles de formulario; la vista
previa se actualiza sin recargar. La pestaña **Código Jinja2** conserva el
editor del DSL como modo avanzado y muestra los errores sin reemplazar la
última vista previa válida. También admite tabulación y guardado con `Ctrl+S`
o `Cmd+S`.

El panel visual admite archivos `.xlsx`, `.xlsm`, `.csv` y `.json` de hasta
5 MB, con un máximo de 1,000 registros y 30 columnas. En Excel se procesa la
primera hoja; en Excel y CSV la primera fila se interpreta como encabezado.
Un JSON puede ser una lista de objetos, un objeto con una propiedad `rows`, o
un reporte completo que indique su plantilla. Excel, CSV y los JSON tabulares
se convierten al formato común del reporte; en todos los casos, el resultado
se valida, se guarda como JSON en `data/` y se incorpora al catálogo.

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
2. Cambiar el título desde el formulario visual y verificar la actualización automática.
3. Abrir **Código Jinja2**, dejar un bloque sin cerrar y comprobar que se muestre el error.
4. Corregir la sintaxis, guardar y recargar para confirmar la persistencia.
5. Importar un Excel, CSV o JSON y comprobar que el nuevo reporte aparezca en el catálogo.
6. Cambiar a `analyst` o `consulta` y comprobar que el guardado quede deshabilitado.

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

## Scheduler y reintentos

Genera el PDF de un reporte y lo envía por correo de forma diaria, semanal o mensual. Se ejecuta como un proceso aparte de la web.

```bash
python scheduler.py list                  # programaciones configuradas
python scheduler.py run ventas-semanal    # ejecutar una ahora
python scheduler.py history               # intentos y fallos registrados
python scheduler.py start                 # dejar el scheduler activo (hora de Lima)
```

En Windows usa `.venv\Scripts\python.exe` en lugar de `python`.

### Configuración (`config/schedules.json`)

| Campo | Valor |
|---|---|
| `id`, `report_id` | Nombre de la programación y archivo de `data/` sin `.json` |
| `frequency` | `daily`, `weekly` o `monthly` |
| `time` | `HH:MM` en hora de Lima |
| `day_of_week` | Solo semanal: `mon` a `sun` |
| `day_of_month` | Solo mensual: 1 a 28, o `last` |
| `recipients` | Lista de correos |
| `role` | `admin`, `analyst` o `consulta` (por defecto). Limita el contenido del PDF |
| `max_attempts` | 1 a 10 (por defecto 3, incluye el primer intento) |
| `retry_delay_seconds` | Espera base (por defecto 60); se duplica en cada reintento |
| `enabled` | `false` para desactivarla |

Los cambios se aplican al reiniciar el scheduler.

### Envío

Por defecto (`DELIVERY_MODE=outbox`) **no se envía nada**: cada correo se guarda como `.eml`, con el PDF adjunto, en `generated_reports/outbox/`. Para enviar de verdad, define estas variables de entorno y cambia los destinatarios de ejemplo:

`DELIVERY_MODE=smtp`, `SMTP_HOST`, `SMTP_PORT` (587), `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`.

No guardes contraseñas en el repositorio.

### Reintentos y registro

Cada intento queda en `generated_reports/history.jsonl` con estado `sent`, `retrying` o `failed`. Los errores temporales se reintentan; los errores de datos, plantilla, autenticación o destinatario rechazado fallan de inmediato.

### Demostración

```bash
python scheduler.py run ventas-semanal --simulate-failures 2 --retry-delay 2
python scheduler.py history
python scheduler.py start --demo-seconds 20   # ejecuta todo cada 20 s
```

### Limitaciones

El scheduler debe permanecer encendido: las ejecuciones que correspondían mientras estaba apagado no se recuperan.

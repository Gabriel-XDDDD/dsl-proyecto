# JINJA-RPT

Generador de reportes empresariales en HTML y PDF construido con Flask, Jinja2 y WeasyPrint.

## Instalación

En macOS, WeasyPrint requiere primero Pango:

```bash
brew install pango
```

Luego instalar las dependencias de Python:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Ejecución

```bash
python run.py
```

Abrir `http://127.0.0.1:5000` para elegir entre los reportes financiero, comercial y operativo. Cada tarjeta permite visualizar o editar su plantilla, y cada reporte puede descargarse como PDF.

El editor con vista previa en tiempo real está disponible en `http://127.0.0.1:5000/editor/sample_report`.

Los bloques protegidos pueden probarse con `?role=admin`, `?role=manager` o `?role=analyst`. El selector del editor permite comparar los tres roles en tiempo real.

## Pruebas

```bash
pytest
```

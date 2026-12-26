"""Vitrina de plugins (P-520): los plugins oficiales de ejemplo y el tema de GitHub donde se encuentran los de la
comunidad. Sin Qt y sin red: solo dice qué hay y cómo conseguirlo; bajar (`download_plugin`) e instalar (Archivo ›
Plugins) siguen siendo pasos aparte, con sus permisos y su firma.
Un plugin oficial se suma acá cuando existe (Encaje y engranajes, por ahora no); su `url` es el archivo de una
release de GitHub y queda en None hasta que esa release se publique (`tests/test_sdk_vitrina.py` la valida)."""
from __future__ import annotations

TEMA = "omnicad-plugin"
URL_TEMA = f"https://github.com/topics/{TEMA}"

# `carpeta` cuelga de clon/tests/plugins_prueba; `descripcion` es la de su pyproject.toml (el test lo compara).
OFICIALES = (
    {"id": "medidas", "carpeta": "01_simple", "url": None,
     "descripcion": "Ejemplo simple: una herramienta, un panel, una preferencia y un evento."},
    {"id": "placa", "carpeta": "02_dialogo", "url": None,
     "descripcion": "Ejemplo con diálogo: una placa con agujeros en una tarjeta propia."},
    {"id": "soporte", "carpeta": "08_compuesta", "url": None,
     "descripcion": "Ejemplo: extruir, empalmar y agujerear en un solo paso editable (herramienta compuesta)."},
    {"id": "off", "carpeta": "06_formato", "url": None,
     "descripcion": "Ejemplo: agrega la malla OFF a Abrir, Insertar y Exportar."},
    {"id": "estilo", "carpeta": "20_personalizar", "url": None,
     "descripcion": "Ejemplo: un tema de color, un submenú y un paquete de íconos propios."},
)

PUBLICAR = (
    f"Poné el tema «{TEMA}» a tu repositorio de GitHub: así aparece en {URL_TEMA}.",
    "Armá el paquete con pack_plugin y subilo a una Release del repositorio (.whl, o .omplugin si es nativo).",
    "Quien lo quiera lo baja con download_plugin (o pegando el enlace en Archivo › Administrar plugins) y lo instala él mismo.",
)


def vitrina():
    """El catálogo: tema de GitHub, plugins oficiales (copias, para que nadie cambie la lista) y cómo publicar uno."""
    return {"topic": TEMA, "topic_url": URL_TEMA, "official": [dict(p) for p in OFICIALES], "publish": list(PUBLICAR)}

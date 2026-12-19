"""SDK-datos-evento: `plugin.guardar_datos` acepta el documento que recibe un evento, igual que `plugin.datos`."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omnicad import sdk  # noqa: E402
from omnicad.timeline.documento import Documento  # noqa: E402


def _plugin(nombre):
    plugin = sdk.Plugin(2)
    plugin.id = nombre
    return plugin


def test_guardar_datos_acepta_el_documento_como_datos():
    """Desde un evento (p. ej. el «soltar» de un trazo) solo hay documento: `guardar_datos(doc)` vale como `datos(doc)`."""
    doc, plugin = Documento(), _plugin("anotaciones")
    plugin.guardar_datos(doc, {"trazos": [{"tipo": "flecha"}]})
    assert plugin.datos(doc) == {"trazos": [{"tipo": "flecha"}]}
    plugin.guardar_datos(doc, {})
    assert plugin.datos(doc) == {}


def test_guardar_datos_con_documento_es_un_paso_de_deshacer():
    doc, plugin = Documento(), _plugin("anotaciones")
    plugin.guardar_datos(doc, {"nota": 1})
    doc.deshacer()
    assert plugin.datos(doc) == {}

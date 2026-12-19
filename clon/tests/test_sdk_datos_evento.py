"""SDK-datos-evento (SDK 1.82): `plugin.guardar_datos` acepta el documento que recibe un evento, como `plugin.datos`;
solo tras un gesto (puntero/tecla) y con un cuerpo que existe."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omnicad import sdk  # noqa: E402
from omnicad.timeline.documento import Documento, ErrorDocumento  # noqa: E402
from omnicad.timeline.operaciones import OpPrimitiva  # noqa: E402


@pytest.fixture(autouse=True)
def _sin_eventos_previos(monkeypatch):
    monkeypatch.setattr(sdk, "_ULTIMO_EVENTO", {})


def _plugin(nombre="anotaciones"):
    plugin = sdk.Plugin(2)
    plugin.id = nombre
    return plugin


def _con_caja():
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="10 mm", largo="10 mm", alto="10 mm"))
    return doc, next(iter(doc.estado_final.cuerpos))


def test_guardar_datos_acepta_el_documento_como_datos():
    """Desde un evento (p. ej. el «soltar» de un trazo) solo hay documento: `guardar_datos(doc)` vale como `datos(doc)`."""
    doc, plugin = Documento(), _plugin()
    plugin.guardar_datos(doc, {"trazos": [{"tipo": "flecha"}]})
    assert plugin.datos(doc) == {"trazos": [{"tipo": "flecha"}]}
    plugin.guardar_datos(doc, {})
    assert plugin.datos(doc) == {}


def test_guardar_datos_con_documento_es_un_paso_de_deshacer():
    doc, plugin = Documento(), _plugin()
    plugin.guardar_datos(doc, {"nota": 1})
    doc.deshacer()
    assert plugin.datos(doc) == {}


def test_con_documento_el_cuerpo_tiene_que_existir():
    """M1: con sesión se valida el cuerpo; con documento, antes, cualquier id entraba (5 ids × 1 MiB en el archivo)."""
    doc, cuerpo = _con_caja()
    plugin = _plugin()
    plugin.guardar_datos(doc, {"a": 1}, cuerpo)
    assert plugin.datos(doc, cuerpo) == {"a": 1}
    with pytest.raises(ErrorDocumento, match="No existe el cuerpo"):
        plugin.guardar_datos(doc, {"a": 1}, "inventado")
    assert "inventado" not in doc.datos_plugins.get("anotaciones", {}).get("cuerpos", {})


def test_un_cuerpo_que_no_es_texto_se_rechaza_y_el_documento_sigue_andando():
    doc, _ = _con_caja()
    plugin = _plugin()
    for malo in (("a",), 7, object()):
        with pytest.raises(ErrorDocumento, match="id"):
            plugin.guardar_datos(doc, {"a": 1}, malo)
    doc._instantanea()                      # antes fallaba con TypeError («keys must be str») y rompía deshacer y guardar
    doc.deshacer()


def test_un_cuerpo_huerfano_se_puede_limpiar_con_vacio():
    doc, _ = _con_caja()
    plugin = _plugin()
    doc.datos_plugins = {"anotaciones": {"cuerpos": {"huerfano": {"a": 1}}, "formato": 1}}
    plugin.guardar_datos(doc, {}, "huerfano")
    assert plugin.datos(doc, "huerfano") == {}


@pytest.mark.parametrize("evento", ["paso_agregado", "documento_abierto", "cambio_deshecho", "cambio_rehecho"])
def test_con_documento_solo_se_guarda_tras_un_gesto(evento):
    """S2: desde otros eventos el guardado suma un paso de deshacer de más o rompe el rehacer."""
    doc, plugin = Documento(), _plugin()
    sdk._ULTIMO_EVENTO["anotaciones"] = evento
    with pytest.raises(ValueError, match="terminar un gesto"):
        plugin.guardar_datos(doc, {"a": 1})
    assert plugin.datos(doc) == {} and not doc.modificado


@pytest.mark.parametrize("evento", ["puntero", "tecla"])
def test_tras_un_gesto_si_se_guarda(evento):
    doc, plugin = Documento(), _plugin()
    sdk._ULTIMO_EVENTO["anotaciones"] = evento
    plugin.guardar_datos(doc, {"a": 1})
    assert plugin.datos(doc) == {"a": 1}


def test_el_reparto_de_eventos_anota_el_ultimo_evento_de_cada_plugin():
    doc, plugin = Documento(), _plugin()
    llamados = []
    sdk._MANEJADORES["paso_agregado"] = [("anotaciones", lambda d, det: llamados.append(sdk._ULTIMO_EVENTO["anotaciones"]))]
    try:
        sdk.emitir("paso_agregado", doc, {})
    finally:
        sdk._MANEJADORES["paso_agregado"] = []
    assert llamados == ["paso_agregado"]
    with pytest.raises(ValueError, match="terminar un gesto"):
        plugin.guardar_datos(doc, {"a": 1})


def test_un_gesto_del_mouse_deja_guardar_con_el_documento():
    """El reparto real de punteros (`sdk_entrada`) anota «puntero»: desde ahí `guardar_datos(doc)` vale."""
    from omnicad import sdk_entrada
    doc, plugin = Documento(), _plugin()
    sdk._ULTIMO_EVENTO["anotaciones"] = "paso_agregado"
    sdk_entrada._llamar(("anotaciones", lambda d, det: plugin.guardar_datos(d, {"a": 1})), "puntero", doc, {"tipo": "soltar"})
    assert plugin.datos(doc) == {"a": 1}

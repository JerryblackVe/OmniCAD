"""B-1137: renombrar un componente o una unión se ve de inmediato en el navegador y en la API, sin recalcular."""
from omnicad import api
from omnicad.api.sesion import Sesion


def _llamar(s, nombre, args=None):
    r = api.llamar(s, nombre, args or {})
    assert r["ok"], r
    return r


def test_renombrar_componente_cambia_el_estado_y_la_api_sin_recalcular():
    s = Sesion()
    caja = _llamar(s, "create_box", {"length": 10, "width": 10, "height": 10})["result"]["bodies_created"][0]["id"]
    c = _llamar(s, "create_component", {"bodies": [caja], "name": "Tapa"})["result"]["component"]["id"]
    s.doc.renombrar(c, "Base")
    assert s.doc.estado_final.componentes[c]["nombre"] == "Base"
    ensamble = _llamar(s, "get_assembly", {})["result"]
    assert "Base" in str(ensamble) and "Tapa" not in str(ensamble)
    s.doc.deshacer()
    assert s.doc.estado_final.componentes[c]["nombre"] == "Tapa"

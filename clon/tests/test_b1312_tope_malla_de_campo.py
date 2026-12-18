"""B-1312: `show_field_mesh` no tenía tope de capas ni de vértices: un agente que mandaba una malla por capa dejaba miles en
memoria y dibujándose mientras el diseño no cambiara. Ahora hay un tope de capas `field_mesh_*` por documento y de vértices."""
from omnicad import api, sdk, sdk_vista

V = [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)]


def _poner(sesion, capa="main", triangulos=((0, 1, 2),)):
    return api.llamar(sesion, "show_field_mesh", {"vertices": [list(p) for p in V], "triangles": [list(t) for t in triangulos],
                                                  "field": [0, 1, 2, 3], "layer": capa})


def test_un_documento_no_acepta_mas_capas_de_campo_que_el_tope():
    s = api.Sesion()
    for i in range(sdk._TOPE_CAPAS):
        assert _poner(s, f"c{i}")["ok"]
    de_mas = _poner(s, "otra")
    assert not de_mas["ok"] and de_mas["error_kind"] == "INVALID_ARGUMENTS" and "capas" in de_mas["mensaje"]
    assert _poner(s, "c0")["ok"], "reemplazar una capa que ya existe no suma"
    assert len([n for n in sdk_vista.capas(s.doc) if n.startswith("field_mesh_")]) == sdk._TOPE_CAPAS


def test_los_vertices_tienen_tope(monkeypatch):
    monkeypatch.setattr(sdk_vista, "TOPE_TRIANGULOS_CAMPO", 1)      # hasta 3 vértices: la malla trae 4
    r = _poner(api.Sesion())
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS" and "vértices" in r["mensaje"]

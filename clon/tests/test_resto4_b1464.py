"""RESTO-4 · B-1464: un diseño guardado antes de los topes (peso de solevación, largo de hélice) abre y se calcula como
antes; los pasos nuevos o editados sí llevan el tope."""
import copy

from omnicad import api
from omnicad.timeline.documento import Documento


def _sesion_con_pasos():
    s = api.Sesion()
    for tool, args in [("create_sketch", {}), ("draw_circle", {"radius": 5}),
                       ("create_construction_plane", {"plane": "XY", "offset": 20, "name": "P20"}),
                       ("create_sketch", {"plane": "P20"}), ("draw_circle", {"radius": 5}),
                       ("create_surface_loft", {"profiles": [{"sketch": "Boceto1", "curve": 1}, {"sketch": "Boceto2", "curve": 1}],
                                                "start_condition": {"type": "direction", "weight": 2}}),
                       ("loft", {"sketches": ["Boceto1", "Boceto2"], "start_condition": {"type": "direction", "weight": 2}}),
                       ("create_coil", {"diameter": 20, "revolutions": 5, "height": 30})]:
        assert api.llamar(s, tool, args)["ok"], tool
    return s


def _receta_vieja(s, quitar_version=True):
    """La receta como la guardaba una versión sin topes: peso 8 y una hélice de 25 m, sin `version_tope`."""
    d = copy.deepcopy(s.doc.a_dict())
    for paso in d["operaciones"]:
        if paso["tipo"] in ("sup_solevacion", "solevacion"):
            paso["params"]["condicion_inicio"]["peso"] = "8"
        if paso["tipo"] == "bobina":
            paso["params"].update(diametro="800 mm", revoluciones="10", altura="3000 mm")
        if quitar_version:
            paso["params"].pop("version_tope", None)
    return d


def _estados(doc):
    return {r.estado for r in doc.resultados}


def test_un_diseno_guardado_sin_topes_abre_y_se_calcula_como_antes():
    s = _sesion_con_pasos()
    doc = Documento.desde_dict(_receta_vieja(s))
    assert "error" not in _estados(doc)
    assert {c.tipo for c in doc.estado_final.cuerpos.values()} >= {"superficie", "solido"}
    assert [o.p["version_tope"] for o in doc.operaciones if o.TIPO in ("solevacion", "bobina", "sup_solevacion")] == [1, 1, 1]


def test_el_mismo_diseno_con_la_version_nueva_si_da_error():
    s = _sesion_con_pasos()
    doc = Documento.desde_dict(_receta_vieja(s, quitar_version=False))
    errores = [r for r in doc.resultados if r.estado == "error"]
    assert len(errores) == 3, errores


def test_lo_editado_vuelve_a_tener_el_tope():
    s = _sesion_con_pasos()
    s.doc = Documento.desde_dict(_receta_vieja(s))
    bobina = next(o for o in s.doc.operaciones if o.TIPO == "bobina")
    assert bobina.p["version_tope"] == 1
    r = api.llamar(s, "edit_feature", {"feature": bobina.id, "params": {"revoluciones": "11"}})
    assert not r["ok"] and "demasiado grande" in r["mensaje"], r
    loft = next(o for o in s.doc.operaciones if o.TIPO == "solevacion")
    r = api.llamar(s, "edit_feature", {"feature": loft.id, "params": {"condicion_fin": {"tipo": "libre", "angulo": "0 deg", "peso": "1"}}})
    assert not r["ok"] and "5 o menos" in r["mensaje"], r


def test_b1451_la_solevacion_solida_tiene_el_mismo_tope_de_peso():
    s = _sesion_con_pasos()
    for peso in (10, 1000):
        r = api.llamar(s, "loft", {"sketches": ["Boceto1", "Boceto2"], "start_condition": {"type": "direction", "weight": peso}})
        assert not r["ok"] and "5 o menos" in r["mensaje"], r
    assert api.llamar(s, "loft", {"sketches": ["Boceto1", "Boceto2"], "start_condition": {"type": "direction", "weight": 3}})["ok"]

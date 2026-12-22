# -*- coding: utf-8 -*-
"""H2 (auditoría de Boceto, diciembre de 2026): cambiar un texto ya usado por un paso.

Quien eligió el texto entero sigue al texto entero; quien eligió algunas letras no se lleva el resto, y si no se puede saber
cuáles siguen, el paso avisa. Las medidas salen de extruir el texto nuevo desde cero: así no dependen de la fuente."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _sesion(texto="AB", alto=10, x=0):
    s = api.Sesion()

    def llamar(nombre, **kw):
        r = api.llamar(s, nombre, kw)
        assert r["ok"], r
        return r

    llamar("create_sketch", name="S", plane="XY")
    r = llamar("add_text", sketch="S", text=texto, x=x, y=0, height=alto)["result"]
    return s, llamar, r


def _ids(r):
    """El id de la curva de texto que devuelve `add_text`."""
    for clave in ("entity", "id"):
        if clave in r:
            return r[clave]
    return r["entities"][0]["id"] if isinstance(r["entities"][0], dict) else r["entities"][0]


def _volumen(s):
    return sum(geo.volumen(c.forma) for c in s.doc.estado_final.cuerpos.values())


def _de_cero(texto, alto=10, perfil="text"):
    s, llamar, _ = _sesion(texto, alto)
    llamar("extrude", sketch="S", profile=perfil, distance=2)
    return _volumen(s)


def _avisos(s):
    return [r.mensaje for r in s.doc.resultados if r.mensaje]


CAMBIOS = [("ABAB", 10), ("XY", 10), ("AB", 20), ("A", 10), ("OMNI", 10), ("BA", 10)]


@pytest.mark.parametrize("modo", ["text", "text:id", "sketch", "all"])
def test_h2_el_texto_entero_sigue_al_texto(modo):
    s, llamar, r = _sesion()
    t = _ids(r)
    llamar("extrude", sketch="S", profile=f"text:{t}" if modo == "text:id" else modo, distance=2)
    antes = _volumen(s)
    for nuevo, alto in CAMBIOS:
        llamar("edit_text", sketch="S", entity=t, text=nuevo, height=alto)
        assert _volumen(s) == pytest.approx(_de_cero(nuevo, alto, "all" if modo == "all" else "text"), rel=1e-6), (nuevo, alto)
        assert not _avisos(s), (nuevo, _avisos(s))
        llamar("undo")
        assert _volumen(s) == pytest.approx(antes, rel=1e-9)


def test_h2_solo_algunas_letras_no_se_lleva_el_resto():
    s, llamar, r = _sesion("AB")
    t = _ids(r)
    perfiles = s.doc.estado_final.bocetos[s.doc.operaciones[0].id].perfiles
    from omnicad.nucleo.perfiles import letras_de_texto
    letras = sorted(letras_de_texto(perfiles, [t]), key=lambda p: p.centroide_uv[0])
    b = next(i for i, p in enumerate(perfiles) if p is letras[1])
    llamar("extrude", sketch="S", profile=[b], distance=2)
    solo_b = _volumen(s)
    for nuevo, alto, esperado in (("ABCD", 10, solo_b), ("BA", 10, solo_b), ("XBX", 10, solo_b), ("AB", 20, 4 * solo_b)):
        llamar("edit_text", sketch="S", entity=t, text=nuevo, height=alto)
        assert _volumen(s) == pytest.approx(esperado, rel=1e-6), (nuevo, alto)
        assert not _avisos(s), (nuevo, _avisos(s))
        llamar("undo")


def _solo_la_b():
    from omnicad.nucleo.perfiles import letras_de_texto
    s, llamar, r = _sesion("AB")
    t = _ids(r)
    perfiles = s.doc.estado_final.bocetos[s.doc.operaciones[0].id].perfiles
    letras = sorted(letras_de_texto(perfiles, [t]), key=lambda p: p.centroide_uv[0])
    llamar("extrude", sketch="S", profile=[next(i for i, p in enumerate(perfiles) if p is letras[1])], distance=2)
    return s, t


def test_h2_una_letra_que_ya_no_esta_avisa_y_no_toma_otra():
    s, t = _solo_la_b()
    antes = _volumen(s)
    res = api.llamar(s, "edit_text", {"sketch": "S", "entity": t, "text": "XY"})
    assert not res["ok"] and "una letra elegida ya no está" in res["mensaje"], res
    assert _volumen(s) == pytest.approx(antes, rel=1e-9)


def test_h2_dos_letras_y_una_se_va_el_paso_avisa():
    s, llamar, r = _sesion("ABC")
    t = _ids(r)
    llamar("extrude", sketch="S", profile="text", distance=2)
    s.doc.operaciones[-1].p["perfiles"].pop()                # quedan dos de las tres letras
    s.doc.recalcular()
    llamar("edit_text", sketch="S", entity=t, text="AXY")
    assert any("una letra elegida" in a for a in _avisos(s)), _avisos(s)
    assert _volumen(s) < _de_cero("AXY")


def test_h2_vaciar_el_texto_no_deja_una_pieza_mala():
    s, llamar, r = _sesion("AB")
    t = _ids(r)
    llamar("extrude", sketch="S", profile="text", distance=2)
    antes = _volumen(s)
    res = api.llamar(s, "edit_text", {"sketch": "S", "entity": t, "text": " "})
    assert not res["ok"], res
    assert _volumen(s) == pytest.approx(antes, rel=1e-9)


def test_h2_revolucion_tambien_sigue_al_texto():
    s, llamar, r = _sesion("AB", x=10)
    t = _ids(r)
    llamar("revolve", sketch="S", profile="text", axis="Y")
    llamar("edit_text", sketch="S", entity=t, text="OMNI")
    s2, llamar2, _ = _sesion("OMNI", x=10)
    llamar2("revolve", sketch="S", profile="text", axis="Y")
    assert _volumen(s) == pytest.approx(_volumen(s2), rel=1e-6)


def test_h2_la_superficie_tambien_sigue_al_texto():
    areas = []
    for textos in (("AB", "OMNI"), ("OMNI",)):
        s, llamar, r = _sesion(textos[0])
        llamar("create_surface_extrude", profiles={"sketch": "S", "profile": "text"}, distance=2)
        for nuevo in textos[1:]:
            llamar("edit_text", sketch="S", entity=_ids(r), text=nuevo)
        areas.append(sum(geo.area(c.forma) for c in s.doc.estado_final.cuerpos.values()))
    assert areas[0] == pytest.approx(areas[1], rel=1e-6)


def test_h2_una_seccion_de_solevacion_sigue_a_su_letra_y_no_se_reparte_en_varias():
    s, llamar, r = _sesion("I", x=10)
    llamar("create_construction_plane", plane="XY", offset=20, name="P")
    llamar("create_sketch", name="C", plane="P")
    llamar("draw_circle", sketch="C", center_x=12, center_y=4, radius=4)
    llamar("loft", sketches=["S", "C"])
    llamar("edit_text", sketch="S", entity=_ids(r), text="l")
    antes = _volumen(s)
    res = api.llamar(s, "edit_text", {"sketch": "S", "entity": _ids(r), "text": "OMNI"})
    assert not res["ok"] and "otras letras" in res["mensaje"], res
    assert _volumen(s) == pytest.approx(antes, rel=1e-9)


def test_h2_un_plugin_recibe_las_letras_de_hoy():
    from omnicad import sdk
    s, llamar, r = _sesion("AB")
    llamar("extrude", sketch="S", profile="text", distance=2)
    refs = s.doc.operaciones[-1].p["perfiles"]
    op = s.doc.operaciones[-1]
    llamar("edit_text", sketch="S", entity=_ids(r), text="OMNI")
    guardadas = [dict(ref, tipo="perfil", boceto=op.p["boceto"]) for ref in refs]
    assert len(sdk.resolver_seleccion(guardadas, s.doc.estado_final, "perfiles")) == 4


def _sin_texto(x):
    """La receta como la guardaba la versión anterior: las letras sin «texto» (la forma y el puesto de la región)."""
    if isinstance(x, dict):
        return {k: _sin_texto(v) for k, v in x.items() if not (k == "texto" and isinstance(v, dict))}
    return [_sin_texto(v) for v in x] if isinstance(x, list) else x


@pytest.mark.parametrize("perfil", ["text", "sketch", "all", "una"])
def test_h2_un_archivo_viejo_abre_igual_y_despues_sigue_al_texto(tmp_path, perfil):
    from omnicad.timeline.documento import Documento
    s, llamar, r = _sesion("AB")
    t = _ids(r)
    llamar("extrude", sketch="S", profile=[0] if perfil == "una" else perfil, distance=2)
    receta = _sin_texto(s.doc.a_dict())
    assert "\'texto\': {" not in str(receta["operaciones"][1])
    viejo = Documento.desde_dict(receta)
    assert sum(geo.volumen(c.forma) for c in viejo.estado_final.cuerpos.values()) == pytest.approx(_volumen(s), rel=1e-9)
    s.doc = viejo
    llamar("edit_text", sketch="S", entity=t, text="AB", height=20)
    llamar("edit_text", sketch="S", entity=t, text="AB", height=10)
    if perfil != "una":
        llamar("edit_text", sketch="S", entity=t, text="OMNI")
        assert _volumen(s) == pytest.approx(_de_cero("OMNI", 10, "all" if perfil == "all" else "text"), rel=1e-6)

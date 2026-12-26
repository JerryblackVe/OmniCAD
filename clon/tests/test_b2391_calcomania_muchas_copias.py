"""B-2391: la calcomanía la llevan todas las copias de un patrón (antes solo las primeras 24, sin aviso). Las que son el
original movido reusan lo calculado; las demás se vuelven a poner sobre su cara, con un tope y un renglón de aviso."""
import numpy as np
import test_b2368_calcomania_sigue as b2368
from test_b2368_calcomania_sigue import caja, donde_cae, llamar

from omnicad.timeline import ops_insertar
from omnicad.timeline.ops_insertar import calcomanias_vigentes

imagen = b2368.imagen      # el fixture


def vigentes(s):
    avisos = []
    return {d["cuerpo"]: d for _k, d in calcomanias_vigentes(s.doc, s.doc.estado_final, avisos)}, avisos


def patron(s, n, dx=60):
    llamar(s, "rectangular_pattern", bodies=[next(iter(s.doc.estado_final.cuerpos))], x_count=n, x_spacing=dx)


def recalculos(monkeypatch):
    hechos = []
    original = ops_insertar._recalculada
    monkeypatch.setattr(ops_insertar, "_recalculada",
                        lambda *a: hechos.append(a[4].id) or original(*a))
    return hechos


def test_cien_copias_la_llevan_sin_recalcular_ninguna(imagen, monkeypatch):
    s, _ident = caja(imagen)
    antes = next(iter(vigentes(s)[0].values()))
    patron(s, 101)
    hechos = recalculos(monkeypatch)
    ahora, avisos = vigentes(s)
    assert len(ahora) == 101 and not avisos and not hechos
    for i, cid in enumerate(s.doc.estado_final.cuerpos):
        assert np.allclose(donde_cae(ahora[cid]), donde_cae(antes) + [[0, 0, 0], [0, 0, 0], [60 * i, 0, 0]], atol=1e-6)


def test_una_copia_cambiada_o_reflejada_se_vuelve_a_poner_sobre_su_cara(imagen, monkeypatch):
    s, _ident = caja(imagen)
    patron(s, 3)
    original, copia, _otra = s.doc.estado_final.cuerpos
    llamar(s, "create_box", length=10, width=40, height=10, x=80, y=0, z=15, operation="cut")      # esquina de la 2.ª
    llamar(s, "mirror", bodies=[original], plane="YZ")
    reflejada = list(s.doc.estado_final.cuerpos)[-1]
    hechos = recalculos(monkeypatch)
    ahora, _avisos = vigentes(s)
    assert {copia, reflejada} <= set(ahora) and {copia, reflejada} <= set(hechos) and _otra not in hechos


def test_pasado_el_tope_avisa_en_un_renglon(imagen, monkeypatch):
    s, _ident = caja(imagen)
    patron(s, 6)
    monkeypatch.setattr(ops_insertar, "MAX_COPIAS", 3)
    ahora, avisos = vigentes(s)
    assert len(ahora) == 4 and avisos == ["2 copias sin calcomanía."]
    r = api_info(s)
    assert any("sin calcomanía" in a for a in r)


def api_info(s):
    from omnicad import api
    r = api.llamar(s, "get_scene_info", {})
    assert r["ok"], r
    return r.get("warnings") or r.get("avisos") or []


def test_el_tope_de_recalculadas_no_cambia_de_un_refresco_al_otro(imagen, monkeypatch):
    s, _ident = caja(imagen)
    patron(s, 4)
    llamar(s, "mirror", bodies=list(s.doc.estado_final.cuerpos), plane="YZ")      # 4 reflejos: se recalculan
    monkeypatch.setattr(ops_insertar, "MAX_RECALCULADAS", 2)
    primero, segundo = vigentes(s), vigentes(s)
    assert sorted(primero[0]) == sorted(segundo[0]) and primero[1] == segundo[1] == ["2 copias sin calcomanía."]

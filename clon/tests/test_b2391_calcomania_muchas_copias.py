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
    monkeypatch.setattr(ops_insertar, "MIN_COPIAS", 0)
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
    monkeypatch.setattr(ops_insertar, "MIN_COPIAS", 0)
    monkeypatch.setattr(ops_insertar, "MAX_RECALCULADAS", 2)
    primero, segundo = vigentes(s), vigentes(s)
    assert sorted(primero[0]) == sorted(segundo[0]) and primero[1] == segundo[1] == ["2 copias sin calcomanía."]


def archivo_viejo(imagen, calcomanias=3):
    """Como lo deja un diseño de la 0.4.0: sin «version_calcomania» 2 no hay ancla y ningún cuerpo anota su pose."""
    s, _ident = caja(imagen)
    cid = next(iter(s.doc.estado_final.cuerpos))
    for i in range(1, calcomanias):
        llamar(s, "set_decal", image=imagen, face=">Z", body=cid, width=6, x=-10 + 5 * i)
    for op in s.doc.operaciones:
        if "version_calcomania" in op.p:
            op.p["version_calcomania"] = 1
    s.doc.recalcular()
    assert not any("ancla" in d for d in s.doc.estado_final.lienzos.values())
    return s


def lista(s):
    avisos = []
    return dict(calcomanias_vigentes(s.doc, s.doc.estado_final, avisos)), avisos


def test_un_archivo_viejo_lleva_todas_las_copias_donde_antes(imagen, monkeypatch):
    s = archivo_viejo(imagen)
    patron(s, 20)
    hechos = recalculos(monkeypatch)
    movidas, avisos = lista(s)
    assert len(movidas) == 60 and not avisos and not hechos
    ops_insertar._VIGENTES.clear()
    monkeypatch.setattr(ops_insertar, "_movida", lambda *a: None)          # como antes: cada copia sobre su cara
    monkeypatch.setattr(ops_insertar, "MIN_COPIAS", 24)
    antes, _avisos = lista(s)
    assert sorted(antes) == sorted(movidas)
    for k, d in antes.items():
        assert np.allclose(donde_cae(movidas[k]), donde_cae(d), atol=1e-4), k


def test_cada_calcomania_lleva_como_minimo_24_copias(imagen, monkeypatch):
    s = archivo_viejo(imagen)
    patron(s, 31)
    monkeypatch.setattr(ops_insertar, "_movida", lambda *a: None)          # todas se recalculan: solo el piso y el tope
    monkeypatch.setattr(ops_insertar, "MAX_RECALCULADAS", 0)
    ahora, avisos = lista(s)
    assert len(ahora) == 3 * 25 and avisos == ["6 copias sin calcomanía."]      # copias, no una por calcomanía
    monkeypatch.setattr(ops_insertar, "MIN_COPIAS", 29)
    assert lista(s)[1] == ["1 copia sin calcomanía."]


def test_un_archivo_viejo_con_copias_giradas_las_pone_sobre_su_cara(imagen, monkeypatch):
    s = archivo_viejo(imagen, calcomanias=1)
    llamar(s, "circular_pattern", bodies=[next(iter(s.doc.estado_final.cuerpos))], count=4, axis="X")
    hechos = recalculos(monkeypatch)
    ahora, _avisos = lista(s)
    assert len(ahora) == 4 and len(set(hechos)) >= 3

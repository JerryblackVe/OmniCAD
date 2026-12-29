"""B-2456: un desfase chico sobre una rosca corta (1,3 vueltas) la borraba y acortaba la pieza 3 mm, «ok»."""
import pytest
from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.nucleo import solidos_modificar as sm


def _rosca_corta():
    s = api.Sesion()
    assert api.llamar(s, "create_cylinder", {"radius": 10, "height": 20, "name": "p"})["ok"]
    lateral = api.llamar(s, "find_faces", {"selector": "%CYLINDER", "body": "p"})["result"]["faces"][0]["id"]
    assert api.llamar(s, "create_thread", {"faces": [lateral], "thread": "M20x2.5", "modeled": True, "body": "p",
                                           "length": 3})["ok"]
    flanco = api.llamar(s, "find_faces", {"selector": "%BSPLINE", "body": "p"})["result"]["faces"][0]["id"]
    return s, flanco, geo.volumen(s.cuerpo("p").forma)


def test_rosca_corta_se_desfasa_entera_y_un_paso_guardado_abre_con_aviso():
    s, flanco, v0 = _rosca_corta()
    forma = s.cuerpo("p").forma
    r = api.llamar(s, "offset_faces", {"faces": [flanco], "distance": -0.2, "body": "p"})
    assert r["ok"], r                                  # B-2461: la rosca se rehace; antes la borraba
    nueva = s.cuerpo("p").forma
    assert geo.es_valida(nueva) and v0 - 100 < geo.volumen(nueva) < v0
    assert geo.caja_envolvente(nueva)[1][2] == pytest.approx(20)

    # un paso guardado antes del control: mismo resultado que entonces (la pieza acortada), pero avisando
    cara = next(f for f in geo.caras(forma) if refs.cara_libre(f))
    avisos = []
    viejo = sm.desfasar_caras(forma, [cara], -0.2, estricto=False, avisos=avisos)
    assert geo.volumen(viejo) < v0 - 500 and avisos == ["⚠ El desfase borra la rosca: revisala"]


def test_receta_sin_version_no_es_estricta():
    from omnicad.timeline.ops_modificar import OpDesfaseCara
    assert OpDesfaseCara.migrar_receta({"params": {}})["params"] == {"version_desfase": 1}
    assert OpDesfaseCara.PARAMS["version_desfase"] == 2


def test_desfase_chico_que_se_come_la_pieza_se_rechaza(monkeypatch):
    """El control vale sin rosca: si el kernel devuelve una pieza muy recortada, no sale «ok»."""
    caja = geo.caja(20, 20, 20)
    monkeypatch.setattr(sm, "_desfasar", lambda *a, **k: geo.caja(20, 20, 17))
    with pytest.raises(geo.ErrorGeometria, match="rompe la pieza"):
        sm.desfasar_caras(caja, geo.caras(caja)[:1], -0.2)


def test_desfases_buenos_no_se_rechazan():
    caja = geo.caja(20, 20, 20)
    for d in (-0.2, 5.0):
        assert geo.es_valida(sm.desfasar_caras(caja, geo.caras(caja)[:1], d))


def test_media_tapa_partida_por_una_ranura_no_rellena_la_ranura():
    """+0,2 sobre media tapa de un perno ranurado: el kernel rellenaba la ranura y sumaba 75 mm³ en vez de 6."""
    s = api.Sesion()
    for paso, a in (("create_cylinder", dict(height=20, diameter=10, name="p")),
                    ("create_box", dict(length=2, width=12, height=3, z=17, operation="cut", target="p"))):
        assert api.llamar(s, paso, a)["ok"]
    forma = s.cuerpo("p").forma
    media = next(c for c in geo.caras(forma) if geo.caja_envolvente(c)[0][2] > 19.9)
    nueva = sm.desfasar_caras(forma, [media], 0.2)
    assert geo.volumen(nueva) - geo.volumen(forma) == pytest.approx(0.2 * geo.area(media), rel=1e-3)

"""B-2330: el Vaciado de la gota de dos splines contestaba ok con aristas de 99 mm de tolerancia: el sólido pasaba por
válido pero no se podía cortar ni unir."""
import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
from OCP.GeomAbs import GeomAbs_Intersection
from OCP.ShapeAnalysis import ShapeAnalysis_ShapeTolerance
from OCP.ShapeFix import ShapeFix_ShapeTolerance
from OCP.TopAbs import TopAbs_EDGE

from omnicad import api, nativo
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm

_LADO = [[0, 40], [12, 30], [20, 10], [16, -8], [0, -14]]


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def _gota():
    s = api.Sesion()
    _ok(s, "create_sketch", plane="XY", name="S")
    for puntos in (_LADO, [[-x, y] for x, y in _LADO[::-1]]):
        _ok(s, "draw_spline", points=puntos, closed=False, sketch="S")
    _ok(s, "extrude", sketch="S", distance=10)
    return s


def _tolerancia(forma):
    return ShapeAnalysis_ShapeTolerance().Tolerance(forma, 1, TopAbs_EDGE)


@pytest.mark.parametrize("abierto", [True, False])
def test_b2330_lo_vaciado_se_puede_cortar_y_unir(abierto):
    s = _gota()
    caras = [f["id"] for f in _ok(s, "find_faces", body="Cuerpo1", selector=">Z")["faces"]] if abierto else []
    _ok(s, "shell", body="Cuerpo1", faces=caras, thickness=1)
    forma = s.cuerpo("Cuerpo1").forma
    assert geo.es_valida(forma) and _tolerancia(forma) <= 1
    (x0, y0, z0), (x1, y1, _z1) = geo.caja_envolvente(forma)
    media = geo.caja((x1 - x0) / 2 + 1, y1 - y0 + 2, 8, ((x0 + x1) / 2, y0 - 1, z0 - 3))     # muerde media pieza
    comun = geo.volumen_exacto(geo.booleano(forma, media, "intersecar"))
    volumen = geo.volumen_exacto(forma)
    assert 0 < comun < volumen
    # rel=1e-3: la integral de volumen yerra ~1 mm³ sobre spline (B-2315)
    assert geo.volumen_exacto(geo.booleano(forma, media, "cortar")) == pytest.approx(volumen - comun, rel=1e-3)
    assert geo.volumen_exacto(geo.booleano(forma, media, "unir")) == pytest.approx(
        volumen + geo.volumen_exacto(media) - comun, rel=1e-3)


def test_b2330_si_no_queda_camino_sano_es_error_y_la_pieza_queda(monkeypatch):
    monkeypatch.setattr(geo, "_corte_sin_cortar", lambda *a: None)      # sin el control de B-2513 no queda camino sano
    s = _gota()
    antes = geo.volumen_exacto(s.cuerpo("Cuerpo1").forma)
    r = api.llamar(s, "shell", {"body": "Cuerpo1", "faces": ["Cuerpo1/F1"], "thickness": 1, "tangent_chain": False})
    assert not r["ok"] and "\n" not in r["mensaje"] and "vaciado" in r["mensaje"]
    assert geo.volumen_exacto(s.cuerpo("Cuerpo1").forma) == pytest.approx(antes, rel=1e-9)


def test_b2513_el_vaciado_abierto_por_un_costado_ahora_sale():
    s = _gota()
    _ok(s, "shell", body="Cuerpo1", faces=["Cuerpo1/F1"], thickness=1, tangent_chain=False)
    forma = s.cuerpo("Cuerpo1").forma
    assert geo.es_valida(forma) and _tolerancia(forma) <= 1
    assert geo.volumen_exacto(forma) == pytest.approx(3901.97, rel=1e-3)    # pared de 1 mm comprobada por puntos


# Volumen que daba la 0.4.0 (con aristas de 99 mm de tolerancia)
@pytest.mark.skipif(nativo.disponible() is None, reason="sin Rust la 0.4.0 ya fallaba con esta pieza")
@pytest.mark.parametrize("version", [1, 2])
@pytest.mark.parametrize("abierto, volumen", [(True, 2977.85), (False, 4494.27)])
def test_b2330_lo_guardado_abre_como_en_la_040_y_avisa(version, abierto, volumen):
    s = _gota()
    caras = [f["id"] for f in _ok(s, "find_faces", body="Cuerpo1", selector=">Z")["faces"]] if abierto else []
    _ok(s, "shell", body="Cuerpo1", faces=caras, thickness=1)
    s.doc.operaciones[-1].p["version_vaciado"] = version
    r = api.llamar(s, "recompute_all", {})
    assert r["ok"], r
    assert geo.volumen_exacto(s.cuerpo("Cuerpo1").forma) == pytest.approx(volumen, rel=1e-4)
    assert s.doc.resultados[-1].mensaje == "Puede fallar al cortar o unir: editá el paso."


@pytest.mark.parametrize("roto", [True, False])
def test_b2330_la_redondeada_rota_al_azar_no_hace_fallar_el_paso(monkeypatch, roto):
    """En un barrido empalmado el intento redondeado de `_cascara` salía roto algunas veces y el paso daba error."""
    caja = geo.caja(20, 20, 20)
    tapa = [geo.caras(caja)[0]]
    plan_b = sm.vaciado(caja, tapa, espesor_interior=1.0)
    redondo = sm.vaciado(caja, tapa, espesor_interior=1.0)
    if roto:
        redondo = BRepBuilderAPI_Copy(redondo).Shape()      # copia: comparte vértices con la caja
        ShapeFix_ShapeTolerance().LimitTolerance(redondo, 1.05, 1.05)

    def kernel(forma, caras, espesor, union):
        if union == GeomAbs_Intersection:       # el afilado no sale: sigue el redondeado
            raise geo.ErrorGeometria("no salió")
        return redondo
    monkeypatch.setattr(sm, "_cascara_sana", kernel)
    monkeypatch.setattr(sm, "_cascara_por_desfase", lambda *a: plan_b)
    monkeypatch.setattr(geo, "es_forma_libre", lambda forma: True)
    antes = sm._NUEVO.set(True)
    try:
        sale = sm._cascara(caja, tapa, -1.0, GeomAbs_Intersection)
    finally:
        sm._NUEVO.reset(antes)
    assert sale is (plan_b if roto else redondo)


def test_b2330_la_tolerancia_que_ya_traia_la_entrada_no_es_culpa_del_vaciado():
    entrada = geo.caja(20, 20, 20)
    hueca = sm.vaciado(geo.caja(20, 20, 20), [], espesor_interior=1.0)
    ShapeFix_ShapeTolerance().LimitTolerance(hueca, 3.0, 3.0)        # 3 mm sobre una pared de 1
    with pytest.raises(geo.ErrorGeometria):
        sm._control_final(entrada, hueca, 1.0, 0.0, True)
    ShapeFix_ShapeTolerance().LimitTolerance(entrada, 3.0, 3.0)
    sm._control_final(entrada, hueca, 1.0, 0.0, True)

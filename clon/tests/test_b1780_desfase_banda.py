"""B-1780: en una lámina con aristas tangentes en un tramo y vivas en otro (solevación círculo → rectángulo) la unión
afilada del kernel tardaba de 2 s a minutos y daba «se cruza sola». El desfase se arma parche por parche."""
import pytest
from OCP.BRep import BRep_Tool
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeVertex
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp_Face
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.BRepTools import BRepTools
from OCP.collections import Array2_gp_Pnt
from OCP.GeomAPI import GeomAPI_PointsToBSplineSurface, GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec

from omnicad.nucleo import engrosar_reglada as er
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import revision
from omnicad.nucleo import superficies as sf

from test_b1781_banda_liviana import _lamina_movida     # solevación ya girada y corrida (un paso anterior)


def _medio(cara):
    """(punto, normal orientada) en el medio de la cara."""
    u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
    p, n = gp_Pnt(), gp_Vec()
    BRepGProp_Face(cara).Normal((u0 + u1) / 2, (v0 + v1) / 2, p, n)
    return p, n


def _distancia_y_lado(original, punto):
    """(distancia, normal orientada del original en el pie, vector pie → punto)."""
    mejor = min(geo.caras(original), key=lambda c: GeomAPI_ProjectPointOnSurf(punto, BRep_Tool.Surface_s(c))
                .LowerDistance())
    proyeccion = GeomAPI_ProjectPointOnSurf(punto, BRep_Tool.Surface_s(mejor))
    u, v = proyeccion.LowerDistanceParameters()
    pie, normal = gp_Pnt(), gp_Vec()
    BRepGProp_Face(mejor).Normal(u, v, pie, normal)
    medida = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(punto).Vertex(), geo.compuesto(geo.caras(original)))
    return medida.Value(), normal.Normalized(), gp_Vec(pie, punto)


def _sin_kernel(monkeypatch):
    def prohibido(*_a, **_k):
        raise AssertionError("fue al kernel")
    monkeypatch.setattr(sf, "_piel_desfasada", prohibido)
    monkeypatch.setattr(sf, "_offset_del_kernel", prohibido)


@pytest.mark.parametrize("distancia,area", ((-1.0, 46190.4), (1.0, 48253.9)))
def test_desfase_de_lamina_mixta_queda_a_la_distancia_y_del_lado_pedido(monkeypatch, distancia, area):
    _sin_kernel(monkeypatch)
    lamina = _lamina_movida()
    piel = sf.desfasar_superficie(lamina, distancia)
    assert geo.es_valida(piel) and len(geo.caras(piel)) == 4 and not geo.solidos(piel)
    assert abs(geo.area(piel) - area) < 5
    for cara in geo.caras(piel):
        punto, normal = _medio(cara)
        d, normal_original, salto = _distancia_y_lado(lamina, punto)
        assert abs(d - 1.0) < 2e-3
        assert salto.Dot(normal_original) * distancia > 0       # del lado pedido
        assert normal.Normalized().Dot(normal_original) > 0.99  # y la piel mira igual que la lámina


@pytest.mark.parametrize("espesor", (1.0, -1.0))
def test_engrosar_simetrico_de_lamina_mixta(monkeypatch, espesor):
    _sin_kernel(monkeypatch)
    lamina = _lamina_movida()
    solido = sf.engrosar_superficie(lamina, espesor, simetrica=True)
    assert geo.es_valida(solido) and len(geo.solidos(solido)) == 1
    assert abs(geo.volumen_exacto(solido) - 47222.1) < 1      # área de la lámina × espesor


def _no_sale(*_):
    return None


def _revienta(*_):
    raise RuntimeError("StdFail_NotDone")


@pytest.mark.parametrize("falla", (_no_sale, _revienta))
def test_si_la_banda_no_sale_decide_el_kernel(monkeypatch, falla):
    llamadas = []
    monkeypatch.setattr(er, "desfasar_banda", falla)
    monkeypatch.setattr(sf, "_piel_desfasada", lambda *a: llamadas.append(a))      # el kernel: no sale
    with pytest.raises(geo.ErrorGeometria, match="se cruza sola"):
        sf.desfasar_superficie(_lamina_movida(), -1.0)
    assert llamadas


def test_un_desfase_que_pliega_la_lamina_se_rechaza_sin_ir_al_kernel(monkeypatch):
    _sin_kernel(monkeypatch)
    lamina = _lamina_movida()           # radio mínimo hacia adentro 8,44 mm: -8 sale, -10 no
    assert not sf._se_pliega(lamina, -8.0) and sf._se_pliega(lamina, -10.0) and not sf._se_pliega(lamina, 10.0)
    assert sf._se_pliega(lamina.Reversed(), 10.0)
    with pytest.raises(geo.ErrorGeometria, match="se cruza sola"):
        sf.desfasar_superficie(lamina, -10.0)


def test_una_piel_de_banda_cruzada_no_se_entrega(monkeypatch):
    llamadas = []
    monkeypatch.setattr(revision, "_autointersecciones_seguras", lambda *a, **k: (1, [], True))
    monkeypatch.setattr(sf, "_piel_desfasada", lambda *a: llamadas.append(a))
    with pytest.raises(geo.ErrorGeometria, match="se cruza sola"):
        sf.desfasar_superficie(_lamina_movida(), -1.0)
    assert llamadas


def test_simetrico_si_la_banda_no_sale_sigue_el_camino_de_antes(monkeypatch):
    llamadas = []

    def desfase_de_antes(forma, distancia, **_k):
        llamadas.append(distancia)
        raise geo.ErrorGeometria("corta acá")
    monkeypatch.setattr(er, "engrosar_banda", _revienta)
    monkeypatch.setattr(sf, "desfasar_superficie", desfase_de_antes)
    with pytest.raises(geo.ErrorGeometria, match="corta acá"):
        sf.engrosar_superficie(_lamina_movida(), 1.0, simetrica=True)
    assert llamadas == [-0.5]


def test_el_pliegue_no_mira_la_parte_recortada_de_la_cara():
    puntos = Array2_gp_Pnt(1, 5, 1, 5)
    for i in range(5):
        for j in range(5):
            puntos.SetValue(i + 1, j + 1, gp_Pnt(i * 30, j * 30, 0))
    plana = GeomAPI_PointsToBSplineSurface(puntos).Surface()
    u0, u1, v0, v1 = plana.Bounds()
    for k in range(1, 12):                                   # más nudos: subir un polo solo curva su entorno
        plana.InsertUKnot(u0 + (u1 - u0) * k / 12, 1, 1e-9)
        plana.InsertVKnot(v0 + (v1 - v0) * k / 12, 1, 1e-9)
    i, j = (plana.NbUPoles() + 1) // 2, (plana.NbVPoles() + 1) // 2
    p = plana.Pole(i, j)
    plana.SetPole(i, j, gp_Pnt(p.X(), p.Y(), 20))
    cara = BRepBuilderAPI_MakeFace(plana, 1e-6).Face()
    taladro = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(60, 60, -50), gp_Dir(0, 0, 1)), 45, 100).Shape()
    recortada = max(geo.caras(BRepAlgoAPI_Cut(cara, taladro).Shape()), key=geo.area)     # lo de afuera del taladro
    assert sf._se_pliega(cara, 8.0) or sf._se_pliega(cara, -8.0)
    assert not sf._se_pliega(recortada, 8.0) and not sf._se_pliega(recortada, -8.0)


def test_sin_aristas_mixtas_no_cambia_el_camino(monkeypatch):
    from test_b1033_velocidad_engrosar import _lamina_reglada
    llamadas = []
    monkeypatch.setattr(er, "desfasar_banda", lambda *a: llamadas.append(a))
    piel = sf.desfasar_superficie(_lamina_reglada(), 1.0)
    assert geo.es_valida(piel) and not llamadas

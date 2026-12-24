"""B-1976: las mallas de control y fina aceptaban una cara a medio mallar y `volumen` / `area` daban cualquier cosa (en el
vaciado ondulado, 38 787 por 17 248 mm³). El abandono del kernel se simula dejando 1 triángulo en una cara."""
import pytest
from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.GeomAbs import GeomAbs_OffsetSurface
from OCP.Poly import Poly_Triangulation
from OCP.TopLoc import TopLoc_Location
from test_solido17_volumen_desfasada_pesada import _solido_desfasado

from omnicad.nucleo import geometria as geo


@pytest.mark.parametrize("medir", [geo.volumen, geo.area])
def test_b1976_una_cara_a_medio_mallar_no_se_integra(monkeypatch, medir):
    sano = medir(_solido_desfasado(40))
    original, rotas = geo.BRepMesh_IncrementalMesh, []

    def mallar(forma, deflexion, *resto):
        hecho = original(forma, deflexion, *resto)
        if deflexion != geo._DEFLEXION_PESADA:          # la de control y la fina; la de 0,05 mm sale entera
            cara = max(geo.caras(forma), key=lambda c: geo.BRepAdaptor_Surface(c).GetType() == GeomAbs_OffsetSurface)
            tri = BRep_Tool.Triangulation_s(cara, TopLoc_Location())
            media = Poly_Triangulation(tri.NbNodes(), 1, False)
            for i in range(1, tri.NbNodes() + 1):
                media.SetNode(i, tri.Node(i))
            media.SetTriangle(1, tri.Triangle(1))
            BRep_Builder().UpdateFace(cara, media)
            rotas.append(deflexion)
        return hecho

    monkeypatch.setattr(geo, "BRepMesh_IncrementalMesh", mallar)
    assert medir(_solido_desfasado(40)) == pytest.approx(sano, rel=5e-3)
    assert rotas

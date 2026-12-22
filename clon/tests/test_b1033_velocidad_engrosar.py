"""B-1033: Engrosar y Desfasar «agudo» perdían segundos en sus chequeos, no en el kernel: `_desfase_imposible` integraba el
área con la malla de control de `geo.area` (6,6 s de 12 en una solevación círculo → rectángulo 245 × 65) y Engrosar
juzgaba el mismo resultado tres veces. El resultado no cambia."""
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
from OCP.GeomAbs import GeomAbs_Intersection, GeomAbs_Plane
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import superficies as sf


def _lamina_reglada():
    def circulo(cx, cy, z, r):
        return BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(
            gp_Circ(gp_Ax2(gp_Pnt(cx, cy, z), gp_Dir(0, 0, 1)), r)).Edge()).Wire()
    s = BRepOffsetAPI_ThruSections(True, True)
    s.AddWire(circulo(0, 0, 0, 30))
    s.AddWire(circulo(8, 3, 40, 20))
    s.Build()
    return sf._coser_caras([c for c in geo.caras(s.Shape()) if BRepAdaptor_Surface(c).GetType() != GeomAbs_Plane])


def test_el_chequeo_de_desfase_no_usa_la_malla_de_control(monkeypatch):
    lamina = _lamina_reglada()
    piel = sf._piel_desfasada(lamina, 1.0, GeomAbs_Intersection)

    def prohibida(*_a, **_k):
        raise AssertionError("geo.area trae la malla de control: lenta sobre una piel mal formada")
    monkeypatch.setattr(geo, "area", prohibida)
    assert sf._desfase_imposible(lamina, piel, 1.0) is False
    assert sf._desfase_imposible(lamina, piel, 5.0) is True      # a 1 mm de la lámina, no a 5: sigue rechazando


def test_engrosar_juzga_el_resultado_una_sola_vez(monkeypatch):
    lamina = _lamina_reglada()
    llamadas = []
    original = sf._desfase_imposible

    def contada(*a, **k):
        llamadas.append(1)
        return original(*a, **k)
    monkeypatch.setattr(sf, "_desfase_imposible", contada)
    resultado = sf.engrosar_superficie(lamina, 1.0)
    assert geo.es_valida(resultado) and abs(geo.volumen_exacto(resultado) - 6670) < 5
    assert len(llamadas) == 1

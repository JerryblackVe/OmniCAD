"""R3-B03 (idea 15): el centro de masa y el volumen de una solevación vaciada hacia los dos lados (caras desfasadas de
OpenCascade) erraban 0,36 % y 0,7 mm sin avisar; ahora coinciden con una malla fina."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo

from test_b1245_centro_masa_splines import _contorno, _ok, _por_tetraedros


def test_r3b03_solevacion_vaciada_a_dos_lados_coincide_con_la_malla_fina():
    s = api.Sesion()
    for i, (z, escala) in enumerate(((0, 1.0), (200, 0.7), (400, 1.0)), 1):
        plano = "XY"
        if z:
            plano = f"P{i}"
            _ok(s, "create_construction_plane", plane="XY", offset=z, name=plano)
        _ok(s, "create_sketch", plane=plano, name=f"S{i}")
        _ok(s, "draw_spline", points=_contorno(escala=escala), closed=True)
    _ok(s, "loft", sketches=["S1", "S2", "S3"])
    _ok(s, "shell", body="Cuerpo1", faces=[">Z"], thickness=4, direction="both")
    forma = s.cuerpo("Cuerpo1").forma
    assert geo.es_valida(forma) and geo._tiene_cara_desfasada(forma)
    volumen, centro = _por_tetraedros(forma)
    info = _ok(s, "get_physical_properties")["bodies"][0]
    assert info["volume"] == pytest.approx(volumen, rel=5e-4)          # antes: −0,36 %
    assert info["center_of_mass"] == pytest.approx(centro, abs=0.05)   # antes: 0,66 mm

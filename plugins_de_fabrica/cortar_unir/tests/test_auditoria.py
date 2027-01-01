"""Fallas de la auditoría de plugins (2026-12-31): cada una con su prueba."""
import pytest
from conftest import cargar_motor
from omnicad import api
from omnicad.timeline import documento
from test_integracion import _caja, _llamar, activo  # noqa: F401  (`activo`: el plugin instalado)
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.gp import gp_Pnt

m = cargar_motor()


def caja(lx, ly, lz, x=0.0, y=0.0, z=0.0):
    return BRepPrimAPI_MakeBox(gp_Pnt(x - lx / 2, y - ly / 2, z), gp_Pnt(x + lx / 2, y + ly / 2, z + lz)).Shape()


def distancia(a, b):
    d = BRepExtrema_DistShapeShape(a, b)
    d.Perform()
    return d.Value()


@pytest.mark.parametrize("base", [(10, 6), (20, 2), (10, 10)])
def test_b2560_la_holgura_del_conector_propio_no_depende_de_su_proporcion(base):
    pieza = caja(120, 60, 40)
    r = m.dividir(pieza, (0, 0, 20), (0, 0, 1), "propio", 12, 6, 0.3, 1, conector=caja(*base, 20, x=300))
    assert distancia(r.sueltas[0][1], r.B) == pytest.approx(0.3, abs=1e-3)


def test_b2560_un_paso_de_antes_se_calcula_igual():
    pieza, placa = caja(120, 60, 40), caja(20, 2, 20, x=300)
    r = m.dividir(pieza, (0, 0, 20), (0, 0, 1), "propio", 12, 6, 0.3, 1, conector=placa, version=1)
    assert distancia(r.sueltas[0][1], r.B) == pytest.approx(0.03, abs=1e-3)


def test_un_paso_guardado_sin_version_se_abre_como_antes(activo):  # noqa: F811
    s = api.Sesion()
    _caja(s)
    _llamar(s, "plugin_cortar_unir__split_and_connect", cut="YZ")
    receta = s.doc.operaciones[-1].a_dict()
    assert receta["params"].pop("version_calculo") == 2
    assert documento._migrar(receta)["params"]["version_calculo"] == 1

"""SOLIDO-32 (B-2034): Tangente o Suave a un cilindro coaxial con peso alto. La curva se pasaba del plano final y volvía
(z 65 en una pieza que llega a 50), o la pared se autointersectaba. La altura nunca baja a lo largo de la curva."""
import numpy as np
import pytest
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo import superficies as sf
from omnicad.timeline.documento import Documento
from test_solido28_tangente_a_cilindro import _circulo, _forma, _sobre_cilindro

PESOS = (0.1, 0.5, 1, 2, 2.2, 2.4, 2.62, 2.9, 3.5, 4.5, 5)


def _condicion(tipo, peso, radio, z):
    """Cilindro coaxial de radio `radio` que llega (z < 30) o sigue (z = 30) al círculo."""
    cilindro = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, z), gp_Dir(0, 0, 1)), radio, 20).Shape()
    return {"tipo": tipo, "cara": max(geo.caras(cilindro), key=geo.area), "peso": peso} if tipo else None


def _alturas(forma):
    """La z a lo largo de la curva de la pared (la cara que no es plana)."""
    (pared,) = [c for c in geo.caras(forma) if BRepAdaptor_Surface(c).GetType().name != "GeomAbs_Plane"]
    s = BRepAdaptor_Surface(pared)
    return np.array([s.Value(s.FirstUParameter(), v).Z() for v in np.linspace(s.FirstVParameter(), s.LastVParameter(), 800)])


@pytest.mark.parametrize("abajo,arriba", [("suave", None), (None, "suave"), ("suave", "suave"), ("tangente", None),
                                          ("tangente", "tangente"), ("tangente", "suave")])
def test_b2034_la_altura_nunca_baja(abajo, arriba):
    for peso in PESOS:
        for radio in (5, 30):
            forma = sc.solevar([_circulo(10, 0), _circulo(radio, 30)], condicion_inicio=_condicion(abajo, peso, 10, -20),
                               condicion_fin=_condicion(arriba, peso, radio, 30), condicion_exacta=True)
            z = _alturas(forma)
            assert geo.es_valida(forma), (peso, radio)
            assert np.diff(z).min() > -1e-6 and z.min() > -1e-6 and z.max() < 30 + 1e-6, (peso, radio, z.max())


def test_b2034_peso_alto_avisa_y_los_que_andaban_no_cambian():
    secciones = [_circulo(10, 0), _circulo(5, 30)]
    for peso, cambia in ((1, False), (2.3, False), (3, True)):
        notas = []
        abajo = _condicion("suave", peso, 10, -20)
        nueva = sc.solevar(secciones, condicion_inicio=abajo, condicion_exacta=True, notas=notas)
        anterior = sc.solevar(secciones, condicion_inicio=abajo, condicion_exacta=True, version=2)
        assert (abs(geo.volumen(nueva) - geo.volumen(anterior)) > 1e-3) == cambia
        assert notas == (["El peso de tangencia 3 hacía volver la pared hacia atrás: se usó 2,32."] if cambia else [])


def test_b2034_receta_con_el_numero_anterior_conserva_su_forma():
    """Guardada con `version_solevacion` 2: la misma pieza (pasada del plano final) y sin error; editarla la corrige."""
    sesion = _sobre_cilindro("smooth", 5)
    nueva = _forma(sesion.doc)
    assert geo.caja_envolvente(nueva)[1][2] == pytest.approx(50, abs=1e-3)
    receta = sesion.doc.a_dict()
    receta["operaciones"][-1]["params"]["version_solevacion"] = 2
    vieja = _forma(Documento.desde_dict(receta))
    assert geo.caja_envolvente(vieja)[1][2] > 55


def test_b2034_la_pared_que_toca_el_eje_lo_sigue_diciendo():
    with pytest.raises(geo.ErrorGeometria, match="toca el eje"):
        sc.solevar([_circulo(10, 0), _circulo(5, 30)], condicion_exacta=True,
                   condicion_inicio={"tipo": "direccion", "angulo": -60, "peso": 5},
                   condicion_fin={"tipo": "direccion", "angulo": 80, "peso": 5})


def test_b2034_la_superficie_tampoco_se_pasa():
    notas = []
    lamina = sf.solevar_superficie([_circulo(10, 0), _circulo(5, 30)], condicion_exacta=True,
                                   condicion_inicio=_condicion("suave", 5, 10, -20), notas=notas)
    assert geo.caja_envolvente(lamina)[1][2] == pytest.approx(30, abs=1e-3) and len(notas) == 1

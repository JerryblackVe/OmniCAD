"""P-232: `malla_suave` arma la normal promediada de respaldo solo donde la exacta no está definida (polos, vértice del
cono) y no en cada cara: las normales siguen unitarias y hacia afuera, también en un cuerpo ya modificado."""
import numpy as np
import pytest
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCone, BRepPrimAPI_MakeSphere
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import render_cpu as rc


def _cuerpos():
    caja = BRepPrimAPI_MakeBox(40.0, 30.0, 20.0).Shape()
    hueco = BRepPrimAPI_MakeSphere(gp_Pnt(20, 15, 20), 8.0).Shape()
    return {"esfera": (BRepPrimAPI_MakeSphere(20.0).Shape(), (0, 0, 0)),
            "cono_con_vertice": (BRepPrimAPI_MakeCone(gp_Ax2(gp_Pnt(0, 0, -10), gp_Dir(0, 0, 1)), 10.0, 0.0, 20.0)
                                 .Shape(), None),
            "caja_cortada": (BRepAlgoAPI_Cut(caja, hueco).Shape(), None)}   # modificada por un paso anterior


@pytest.mark.parametrize("nombre", list(_cuerpos()))
def test_p232_normales_unitarias_con_respaldo(nombre):
    forma, centro = _cuerpos()[nombre]
    rc._vaciar_cache_caras()
    v, n = rc.malla_suave(forma, 0.05, 0.25, rehacer=True)
    assert len(v) and n.shape == v.shape
    assert np.linalg.norm(n, axis=1) == pytest.approx(1.0, abs=1e-5)       # sin filas en cero: el respaldo actuó
    if centro is not None:                                                     # esfera: hacia afuera, polos incluidos
        assert (np.einsum("ij,ij->i", n, v - centro) > 0).all()
    if nombre == "caja_cortada":
        piso = np.isclose(v[:, 2], 0).reshape(-1, 3).all(axis=1).repeat(3)    # triángulos del piso, plano
        assert piso.any() and (np.abs(n[piso] - (0, 0, -1)) < 1e-5).all()


def test_la_lectura_en_bloque_da_la_misma_malla_que_de_a_uno(monkeypatch):
    """VEL-11: nodos y triángulos leídos del volcado binario de OCC, sobre un cuerpo YA modificado (B-453); si el formato
    sorprende, se lee de a uno sin error."""
    forma = BRepAlgoAPI_Cut(BRepPrimAPI_MakeBox(10, 8, 6).Shape(), BRepPrimAPI_MakeSphere(4).Shape()).Shape()
    original, tandas = geo._leer_en_bloque, []
    monkeypatch.setattr(geo, "_leer_en_bloque", lambda t: tandas.append(original(t)) or tandas[-1])
    rc._vaciar_cache_caras()
    v, n = rc.malla_suave(forma, 0.05)
    assert len(v) and tandas and tandas[0] is not None
    monkeypatch.setattr(geo, "_leer_en_bloque", lambda t: None)
    rc._vaciar_cache_caras()
    v2, n2 = rc.malla_suave(forma, 0.05)
    assert np.array_equal(v, v2) and np.array_equal(n, n2)
    monkeypatch.setattr(geo, "_leer_en_bloque", original)
    monkeypatch.setattr(geo.BinTools, "Write_s", lambda *a: (_ for _ in ()).throw(RuntimeError("otro formato")))
    assert geo._leer_en_bloque(["no importa"]) is None

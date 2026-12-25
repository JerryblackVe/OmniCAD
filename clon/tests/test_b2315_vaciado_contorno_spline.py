"""B-2315: Vaciado de un contorno spline con el empalme de arriba (0,8) más fino que la pared (1). Fallaba a veces sí y a
veces no: el desfase del núcleo entrega las caras de la cavidad en un orden que cambia con las direcciones de memoria y
las booleanas que siguen dan distinto según él. Las metas sin Cadena tangente y cerrado son de Fusion (25/12)."""
import math

import pytest
from OCP.BRep import BRep_Builder
from OCP.GeomAbs import GeomAbs_Arc
from OCP.TopoDS import TopoDS_Shell, TopoDS_Solid

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm

OVALO = [[round(40 * math.cos(math.pi * k / 6), 3), round(25 * math.sin(math.pi * k / 6), 3)] for k in range(12)]


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def _ovalo():
    s = api.Sesion()
    _ok(s, "create_sketch", plane="XY", name="S")
    _ok(s, "draw_spline", points=OVALO, closed=True, sketch="S")
    _ok(s, "extrude", sketch="S", distance=10)
    cuerpo = next(iter(s.doc.estado_final.cuerpos))
    aristas = _ok(s, "find_edges", body=cuerpo, selector=">Z")["edges"]
    _ok(s, "fillet", body=cuerpo, edges=[a["id"] for a in aristas], radius=0.8)
    return s, cuerpo


def _forma(s, cuerpo):
    return s.doc.estado_final.cuerpos[cuerpo].forma


@pytest.mark.parametrize("caras,cadena,volumen", [(">Z", False, 4947.44), (">Z", True, 4947.44), ("<Z", True, 4947.44),
                                                  ([], True, 7885.32)])
def test_b2315_da_las_medidas_de_fusion(caras, cadena, volumen):
    """Con Cadena tangente la cadena de una tapa «tomaba casi todo»: la medida es la misma."""
    s, cuerpo = _ovalo()
    _ok(s, "shell", body=cuerpo, faces=caras, thickness=1, tangent_chain=cadena)
    forma = _forma(s, cuerpo)
    assert geo.es_valida(forma)
    assert geo._volumen_gk(forma) == pytest.approx(volumen, rel=1e-4)


def test_b2315_lo_guardado_antes_conserva_su_forma():
    s, cuerpo = _ovalo()
    _ok(s, "shell", body=cuerpo, faces=">Z", thickness=1)
    s.doc.operaciones[-1].p["version_vaciado"] = 2
    s.doc.recalcular()
    assert geo._volumen_gk(_forma(s, cuerpo)) == pytest.approx(4905.20, rel=1e-4)


def _con_orden(cavidad, orden):
    """La misma cavidad con las caras de su cáscara en `orden` (índices sobre las caras de mayor a menor área)."""
    caras = sorted(geo.caras(cavidad), key=lambda c: -geo.area(c))
    armar = BRep_Builder()
    cascara, solido = TopoDS_Shell(), TopoDS_Solid()
    armar.MakeShell(cascara)
    for i in orden:
        armar.Add(cascara, caras[i])
    cascara.Closed(True)
    armar.MakeSolid(solido)
    armar.Add(solido, cascara)
    return solido


# tapa de arriba, fondo, costado y empalme dado vuelta: con estos órdenes salía 2 978,90 (basura), nada y 4 898,92
ORDENES = [(0, 1, 2, 3), (3, 2, 1, 0), (2, 0, 1, 3), (0, 3, 1, 2)]


def _piezas():
    s, cuerpo = _ovalo()
    forma = _forma(s, cuerpo)
    return forma, max(geo.caras(forma), key=lambda c: geo.caja_envolvente(c)[0][2])


@pytest.mark.parametrize("orden", ORDENES)
def test_b2315_el_plan_b_no_depende_del_orden_que_entrega_el_desfase(monkeypatch, orden):
    forma, tapa = _piezas()
    real = sm._desfase_cuerpo
    monkeypatch.setattr(sm, "_desfase_cuerpo", lambda *a: _con_orden(real(*a), orden))
    assert geo.volumen_exacto(sm._cascara_por_desfase(forma, [tapa], 1.0)) == pytest.approx(4898.92, rel=1e-4)


def test_b2315_un_corte_que_saca_de_mas_no_pasa():
    """Con la tapa primero la booleana da 2 978,90: menos de lo que dejan la cavidad y el prisma juntos."""
    forma, tapa = _piezas()
    cavidad = _con_orden(sm._desfase_cuerpo(forma, -1.0, GeomAbs_Arc), (0, 1, 2, 3))
    assert sm._cortar_desfase(forma, [tapa], [sm._plano_de_cara(tapa)], False, cavidad, 1.0) is None


# media paleta de pádel: dos splines espejadas que en la punta de arriba se juntan con un quiebre de 4°
MEDIA = [[0, 123], [12.155, 121.743], [23.435, 117.101], [32.771, 109.366], [38.897, 99.116], [41.328, 87.802],
         [40.356, 77.262], [36.369, 66.432], [30.242, 56.955], [21.782, 48.349], [13.906, 40.807], [9.238, 35.005],
         [6.029, 28.816], [4.959, 22.724], [5.057, 16.245], [5.348, 12.087], [6.126, 7.929], [6.224, 4.932],
         [5.057, 2.321], [2.917, 0.677], [0, 0]]


def _paleta():
    s = api.Sesion()
    _ok(s, "create_sketch", plane="XY", name="S")
    for puntos in (MEDIA, [[-x, y] for x, y in reversed(MEDIA)]):
        _ok(s, "draw_spline", points=puntos, sketch="S")
    _ok(s, "extrude", sketch="S", distance=10)
    cuerpo = next(iter(s.doc.estado_final.cuerpos))
    return s, cuerpo, _forma(s, cuerpo)


def _pared_minima(antes, despues):
    """Distancia del hueco a las paredes: con el núcleo directo quedaba una cuña en la punta y daba 0."""
    paredes = [c for c in geo.caras(antes) if geo.caja_envolvente(c)[1][2] - geo.caja_envolvente(c)[0][2] > 5]
    return sm._distancia(geo.booleano(antes, despues, "cortar"), geo.compuesto(paredes))


def test_b2315_sin_empalme_no_deja_la_pared_cortada_en_la_punta():
    s, cuerpo, antes = _paleta()
    _ok(s, "shell", body=cuerpo, faces=">Z", thickness=1)
    despues = _forma(s, cuerpo)
    assert geo.es_valida(despues)
    assert geo._volumen_gk(despues) == pytest.approx(8804.2, rel=1e-4)
    assert _pared_minima(antes, despues) > 0.98

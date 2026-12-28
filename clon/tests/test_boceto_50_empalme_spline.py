"""B-481, parte de boceto: Empalme entre una spline y una línea, un arco u otra spline (Fusion lo hace)."""
import math

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.restricciones.boceto import Boceto
from omnicad.restricciones.boceto_geometria import mas_cercano
from omnicad.restricciones.solver import resolver
from omnicad.timeline.parametros import TablaParametros
from omnicad.ui.editor_boceto import Lienzo


def _ok(s, herramienta, **argumentos):
    r = api.llamar(s, herramienta, argumentos)
    assert r["ok"], r
    return r["result"]


def _boceto(*entidades):
    s = api.Sesion()
    _ok(s, "sketch_from_spec", plane="XY", entities=list(entidades))
    return s, s.doc.operaciones[-1].id


SPLINE = {"type": "spline", "points": [[0, 0], [10, 3], [20, -2], [30, 4]]}
OTRAS = {
    "linea": {"type": "line", "start": [0, 0], "end": [2, 30]},
    "arco": {"type": "arc", "start": [0, 0], "mid": [-4, 10], "end": [0, 20]},
    "spline": {"type": "spline", "points": [[0, 0], [-2, 10], [3, 20], [1, 30]]},
}


def _revisar(b, a, c, arco):
    centro = b.coords(b.curvas[arco].centro)
    for cid in (a, c):
        punta = next(p for p in b.curvas[cid].extremos() if p in b.curvas[arco].puntos())      # recortada hasta el arco
        assert math.dist(b.coords(punta), centro) == pytest.approx(3, abs=1e-5)
        assert mas_cercano(b.primitivas(cid)[0], centro)[1] == pytest.approx(3, abs=1e-4)      # tangente, no la cruza


@pytest.mark.parametrize("otra", list(OTRAS))
def test_el_empalme_con_una_spline_queda_tangente_a_las_dos(otra):
    s, sk = _boceto(SPLINE, OTRAS[otra])
    b = s.doc.estado_final.bocetos[sk].boceto
    a, c = sorted(k.id for k in b.curvas.values() if k.tipo in ("spline", "linea", "arco"))
    arco = _ok(s, "sketch_fillet", sketch=sk, radius=3, entity1=a, entity2=c, point1=[15, 0], point2=[0, 15])
    br = s.doc.estado_final.bocetos[sk]
    assert br.solver.ok, br.solver.descripcion()
    nuevo = next(k.id for k in br.boceto.curvas.values() if k.tipo == "arco" and k.id not in b.curvas)
    assert arco and br.boceto.radio(nuevo) == pytest.approx(3)
    _revisar(br.boceto, a, c, nuevo)


def test_el_empalme_por_el_vertice_de_una_spline_y_una_linea():
    b = Boceto()
    p0 = b.agregar_punto(0, 0)
    a = b.agregar_spline([p0] + [b.agregar_punto(*q) for q in SPLINE["points"][1:]])
    c = b.agregar_linea(p0, b.agregar_punto(2, 30))
    arco = b.empalme(a, c, 3, vertice=p0)
    assert resolver(b).ok
    _revisar(b, a, c, arco)


@pytest.mark.parametrize("largo", [30.0, 40.0])
def test_el_empalme_con_una_spline_y_una_linea_acotada_resuelve_y_queda_tangente(largo):
    b = Boceto()
    p0 = b.agregar_punto(0, 0)
    a = b.agregar_spline([p0] + [b.agregar_punto(*q) for q in SPLINE["points"][1:]])
    c = b.agregar_linea(p0, b.agregar_punto(0, 30))
    cota = b.agregar_cota("distancia", [c], "30")
    arco = b.empalme(a, c, 3, vertice=p0)
    r = resolver(b, {k: (largo if k == cota else 3.0) for k in b.cotas})
    assert r.ok, r.mensaje
    _revisar(b, a, c, arco)
    assert cota not in b.cotas       # la esquina ya no está sobre la spline recortada: no queda desde dónde medir


def test_un_radio_que_no_entra_en_la_spline_se_rechaza_sin_tocar_el_boceto():
    s, sk = _boceto(SPLINE, OTRAS["linea"])
    antes = s.doc.estado_final.bocetos[sk].boceto.a_dict()
    b = s.doc.estado_final.bocetos[sk].boceto
    a, c = sorted(k.id for k in b.curvas.values())
    assert not api.llamar(s, "sketch_fillet", {"sketch": sk, "radius": 500, "entity1": a, "entity2": c})["ok"]
    assert s.doc.estado_final.bocetos[sk].boceto.a_dict() == antes


@pytest.mark.parametrize("por_vertice", [False, True])
def test_con_el_mouse_y_el_teclado_se_empalma_una_spline(por_vertice):
    app = QApplication.instance() or QApplication([])
    b = Boceto()
    p0 = b.agregar_punto(0, 0)
    a = b.agregar_spline([p0] + [b.agregar_punto(*q) for q in SPLINE["points"][1:]])
    b.agregar_linea(p0, b.agregar_punto(2, 30))
    lz = Lienzo(b, TablaParametros().evaluar)
    lz.resize(800, 600)
    lz.ajustar_grilla = False
    lz.show()
    app.processEvents()
    try:
        lz.set_herramienta("empalme")
        for uv in [(0, 0)] if por_vertice else [(20, -2), (1, 15)]:
            QTest.mouseClick(lz, Qt.LeftButton, pos=lz.a_px(*uv).toPoint())
        assert lz.entrada is not None
        campo = lz.entrada.campos[0]
        QTest.keyClick(campo, Qt.Key_A, Qt.ControlModifier)
        QTest.keyClicks(campo, "3")
        QTest.keyClick(campo, Qt.Key_Return)
        arco = next(k for k in lz.b.curvas.values() if k.tipo == "arco")
        _revisar(lz.b, a, next(k.id for k in lz.b.curvas.values() if k.tipo == "linea"), arco.id)
    finally:
        lz._cerrar_entrada()
        lz.close()
        lz.deleteLater()
        app.processEvents()

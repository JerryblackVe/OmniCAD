# -*- coding: utf-8 -*-
"""B-1056: en un boceto (3D o 2D) la Línea se engancha a cualquier punto de referencia del modelo: centros y puntos de
otros bocetos, vértices y aristas de cuerpos, origen y construcción. El caso del video de Gerardo (5/12): dos círculos
en bocetos y planos distintos, un tercer boceto sobre YZ y dos clics de Línea sobre sus centros."""
import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.nucleo import geometria as geo  # noqa: E402
from omnicad.restricciones import boceto3d as b3  # noqa: E402
from omnicad.restricciones.boceto import Boceto  # noqa: E402
from omnicad.timeline.enganche import Modelo  # noqa: E402
from test_boceto_fase9_3d_ui import _clic, _herramienta, _mover  # noqa: E402
from test_p23_navegador import v as v, ventana as ventana  # noqa: E402, F401

C1, C2 = np.array([0.0, 0, 0]), np.array([100.0, 0, 100])        # centros de los dos círculos (mundo)


def _api(pa, nombre, **kw):
    r = pa.ejecutar(nombre, kw)
    assert r["ok"], r
    return r["result"]


@pytest.fixture
def video(v, tmp_path):
    """Dos círculos de radio 20 (XY en el origen; plano a Z = 100 en (100, 0)) y un boceto nuevo sobre YZ en edición."""
    from omnicad.ui.puente import PuenteAgentes
    pa = PuenteAgentes(v, archivo=tmp_path / "puente.json")
    _api(pa, "create_sketch", plane="XY", name="Boceto1")
    _api(pa, "draw_circle", radius=20, sketch="Boceto1")
    _api(pa, "create_construction_plane", plane="XY", offset=100, name="PlanoZ")
    _api(pa, "create_sketch", plane="PlanoZ", name="Boceto2")
    _api(pa, "draw_circle", radius=20, center_x=100, sketch="Boceto2")
    _api(pa, "draw_circle", radius=10, center_x=100, center_y=60, sketch="Boceto2")     # centro en (100, 60, 100)
    _api(pa, "create_sketch", plane="YZ", name="Boceto3")
    ident = next(o.id for o in v.doc.operaciones if o.nombre == "Boceto3")
    _api(pa, "sketch_view", sketch=ident, action="edit")
    v.visor.vista("iso")
    v.visor.objetivo, v.visor.distancia = np.array([50.0, 0, 50]), 400.0
    QApplication.processEvents()
    return v.modo_boceto, pa


def test_video_boceto3d_dos_clics_de_linea_sobre_los_centros(video):
    m, _pa = video
    m.paleta.checks["boceto3d"].setChecked(True)
    m.acciones["sk_linea"].trigger()                    # como el video: la Línea de la cinta
    _herramienta(m, "linea")
    it = m.interaccion3d
    pl = m.plano
    for c in (C1, C2):
        q = it.a_pantalla(b3.a_boceto(pl, c)) + QPointF(3, -2)     # a unos píxeles, como una mano
        _mover(m.lienzo, q)
        assert m.lienzo.ayuda_3d[1:] == ("centro", "Centro")        # el centro se resalta con su tipo
        _clic(m.lienzo, q)
    g = m.boceto.geo3d
    (curva,) = g["curvas"].values()
    p, q = (b3.a_mundo(pl, g["puntos"][i]) for i in curva["puntos"])
    assert np.allclose(p, C1, atol=1e-6) and np.allclose(q, C2, atol=1e-6)
    assert {g["vinculos"][i]["refs"][0]["tipo"] for i in curva["puntos"]} == {"punto_boceto"}     # siguen al modelo


def test_video_boceto2d_dos_clics_de_linea_proyectan_los_centros(video):
    """Sin «Boceto 3D»: el centro de otro boceto fuera del plano se proyecta (Fusion: proyección automática), aunque
    el plano se vea casi de canto y el rayo del clic lo cruce lejísimos (antes: un punto a 4 m o ninguno)."""
    m, _pa = video
    m.acciones["sk_linea"].trigger()
    lz = m.lienzo
    m.v.visor.azimut, m.v.visor.elevacion = 84.0, 12.0       # el plano YZ casi de canto, como en el video
    QApplication.processEvents()
    for c in (C1, C2):
        q = m.v.visor.proyectar(c) + QPointF(2, 2)
        _mover(lz, q)
        if c is C2:                                          # C1 cae en el origen del boceto: engancha el origen
            assert lz.inf_actual is not None and lz.inf_actual.etiqueta == "Centro"
        _clic(lz, q)
    (linea,) = [c for c in m.boceto.curvas.values() if c.tipo == "linea"]
    assert m.boceto.coords(linea.p1) == pytest.approx((0, 0), abs=1e-6)
    assert m.boceto.coords(linea.p2) == pytest.approx((0, 100), abs=1e-6)      # C2 = (100, 0, 100) visto sobre YZ
    assert m.boceto.puntos[linea.p2].proyectado
    (registro,) = [r for r in m.boceto.proyecciones if linea.p2 in r["ids"]]
    assert registro["refs"][0]["tipo"] == "punto_boceto"                         # ligado: sigue al círculo
    lz.deshacer()                                    # la línea y su punto proyectado son UN paso de Deshacer
    assert not m.boceto.curvas and not m.boceto.proyecciones


@pytest.mark.parametrize("herramienta", ["sk_spline_ajuste", "sk_spline_control"])
def test_la_spline_y_su_punto_proyectado_se_deshacen_en_un_paso(video, herramienta):
    m, _pa = video
    m.acciones[herramienta].trigger()
    lz = m.lienzo
    m.v.visor.azimut, m.v.visor.elevacion = 84.0, 12.0
    QApplication.processEvents()
    q = m.v.visor.proyectar(C2) + QPointF(2, 2)
    for d in (QPointF(0, 0), QPointF(90, 60), QPointF(30, 120), QPointF(-60, 90)):
        _mover(lz, q + d)
        _clic(lz, q + d)
    QTest.keyClick(lz, Qt.Key_Return)
    assert m.boceto.curvas and m.boceto.proyecciones
    lz.deshacer()
    assert not m.boceto.curvas and not m.boceto.proyecciones


def test_la_linea_entre_dos_puntos_proyectados_se_deshace_en_un_paso(video):
    m, _pa = video
    m.acciones["sk_linea"].trigger()
    lz = m.lienzo
    m.v.visor.azimut, m.v.visor.elevacion = 84.0, 12.0
    QApplication.processEvents()
    for c in (C2, np.array([100.0, 60, 100])):
        q = m.v.visor.proyectar(c) + QPointF(2, 2)
        _mover(lz, q)
        _clic(lz, q)
    assert len(m.boceto.curvas) == 1 and len(m.boceto.proyecciones) == 2
    lz.deshacer()
    assert not m.boceto.curvas and not m.boceto.proyecciones


def test_el_punto_puesto_a_proposito_no_se_deshace_con_la_linea_siguiente(video):
    m, _pa = video
    m.acciones["sk_punto"].trigger()
    lz = m.lienzo
    m.v.visor.azimut, m.v.visor.elevacion = 84.0, 12.0
    QApplication.processEvents()
    q = m.v.visor.proyectar(C2) + QPointF(2, 2)
    _mover(lz, q)
    _clic(lz, q)
    m.acciones["sk_linea"].trigger()
    for d in (QPointF(0, 0), QPointF(90, 60)):
        _mover(lz, q + d)
        _clic(lz, q + d)
    assert len(m.boceto.curvas) == 1 and len(m.boceto.proyecciones) == 1
    lz.deshacer()
    assert not m.boceto.curvas and len(m.boceto.proyecciones) == 1


def test_proyectar_sobre_un_punto_que_ya_esta_no_lo_duplica(video):
    m, _pa = video
    pid = m.boceto.agregar_punto(0, 100)
    antes = len(m.boceto.puntos)
    assert m.lienzo.proyectar_punto_modelo(SimpleNamespace(xy=(0.0, 100.0), ref_modelo=None)) == pid
    assert len(m.boceto.puntos) == antes


@pytest.mark.parametrize("en_3d", [False, True])
def test_los_puntos_del_medio_de_una_spline_no_se_llaman_extremo(en_3d):
    pts = [(0, 0, 0), (10, 8, 0), (20, 0, 0)]
    bo = Boceto()
    if en_3d:
        b3.agregar_spline(bo, pts)
    else:
        bo.agregar_spline([bo.agregar_punto(x, y) for x, y, _z in pts])
    estado = SimpleNamespace(bocetos={"b": SimpleNamespace(boceto=bo, plano=geo.Plano("XY"), op_id="b")},
                             cuerpos={}, ejes={}, puntos={})
    modelo = Modelo(estado, origen=())
    tipos = [modelo.buscar(np.array([x, y, 50.0]), np.array([0.0, 0, -1]), 0.5, solo_puntos=True)[0].tipo
             for x, y, _z in pts]
    assert tipos == ["extremo", "punto", "extremo"]

# -*- coding: utf-8 -*-
"""P-428: cámara y navegación para plugins y agentes (get_camera, get_cursor_ray, fit_view, look_at_face)."""
import numpy as np
import pytest
from PySide6.QtCore import QPoint, QPointF, QSettings
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication
from test_sdk_acciones import _abrir
from test_sdk_ejemplos import activar  # noqa: F401 (activar es el fixture)

from omnicad import api
from omnicad.nucleo import render_cpu as rc
from omnicad.timeline.documento import Documento
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.puente import conectar_sesion
from omnicad.ui.ventana import VentanaPrincipal


def ok(sesion, nombre, **args):
    r = api.llamar(sesion, nombre, args)
    assert r["ok"], r
    return r["result"]


def falla(sesion, nombre, esperado="INVALID_ARGUMENTS", **args):
    r = api.llamar(sesion, nombre, args)
    assert not r["ok"] and r["error_kind"] == esperado, r
    return r["mensaje"]


def caja():
    s = api.Sesion()
    ok(s, "create_box", length=40, width=20, height=10)
    return s


def en_pantalla(camara, sesion, aspecto=4 / 3):
    """Las 8 esquinas de la caja del modelo en coordenadas de pantalla (de -1 a 1)."""
    cuerpo = next(iter(sesion.doc.estado_final.cuerpos.values()))
    from omnicad.nucleo import geometria as geo
    (x0, y0, z0), (x1, y1, z1) = geo.caja_envolvente(cuerpo.forma)
    proyeccion, vista = rc.matrices_camara(camara, aspecto)
    q = np.array([(x, y, z, 1) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]) @ (proyeccion @ vista).T
    return q[:, :2] / q[:, 3:]


@pytest.mark.parametrize("cara, normal", [(">Z", (0, 0, 1)), ("<Z", (0, 0, -1)), (">X", (1, 0, 0)),
                                          ("<Y", (0, -1, 0))])
def test_mirar_una_cara_la_pone_de_frente(cara, normal):
    s = caja()
    camara = ok(s, "look_at_face", face=cara)["camera"]
    assert camara["R"][2] == pytest.approx(normal, abs=1e-9)
    assert ok(s, "get_camera")["camera"] == camara


def test_mirar_rechaza_lo_que_no_es_una_cara_plana_sin_mover_la_vista():
    s = api.Sesion()
    ok(s, "create_cylinder", diameter=20, height=10)
    ok(s, "set_view", view="front")
    antes = ok(s, "get_camera")["camera"]
    falla(s, "look_at_face", face="%cylinder")                 # curva
    falla(s, "look_at_face", face="|Z")                        # dos caras
    falla(s, "look_at_face", face={"tipo": "cara", "cuerpo": "no_existe", "firma": {}})
    assert ok(s, "get_camera")["camera"] == antes


def test_leer_la_camara_da_la_que_dejo_set_view():
    s = caja()
    puesta = ok(s, "set_view", view="right", zoom=2)["camera"]
    leida = ok(s, "get_camera")
    assert leida["camera"] == puesta and leida["view_size"] is None
    assert leida["eye"] == pytest.approx(np.add(puesta["objetivo"], np.multiply(puesta["R"][2], puesta["distancia"])))


@pytest.mark.parametrize("proyeccion", ["perspective", "orthographic"])
def test_encuadrar_mete_todo_sin_girar(proyeccion):
    s = caja()
    girada = ok(s, "set_view", view="iso", roll=30, zoom=8, look_at=[500, 0, 0], projection=proyeccion)["camera"]
    assert np.abs(en_pantalla(girada, s)).max() > 1
    camara = ok(s, "fit_view")["camera"]
    assert camara["R"] == girada["R"] and camara["ortografica"] == girada["ortografica"]
    assert 0.3 < np.abs(en_pantalla(camara, s)).max() <= 1
    ok(s, "undo")
    assert ok(s, "get_camera")["camera"] == girada


def test_encuadrar_sin_cuerpos_avisa():
    falla(api.Sesion(), "fit_view", esperado="NOTHING_TO_RENDER")


def test_el_rayo_de_un_pixel_sin_ventana():
    s = caja()
    camara = ok(s, "look_at_face", face=">Z")["camera"]
    centro = ok(s, "get_cursor_ray", x=400, y=300, width=800, height=600)
    assert centro["direction"] == pytest.approx((0, 0, -1), abs=1e-9)
    assert centro["origin"][:2] == pytest.approx(camara["objetivo"][:2], abs=1e-6)
    derecha = ok(s, "get_cursor_ray", x=800, y=300, width=800, height=600)["direction"]
    assert np.dot(derecha, camara["R"][0]) > 0
    falla(s, "get_cursor_ray", esperado="APP_NOT_RUNNING")             # sin cursor no se inventa un rayo
    falla(s, "get_cursor_ray", x=1, y=1)                               # sin tamaño de vista
    falla(s, "get_cursor_ray", x=1, width=800, height=600)


# ---------------------------------------------------------------- en la ventana
@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(Documento(), prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1100, 750)
    v.show()
    app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()


def en_vivo(v):
    s = api.Sesion(v.doc)
    conectar_sesion(s, v)
    return s


def test_en_vivo_lee_y_mueve_la_camara_que_se_ve(ventana, monkeypatch):
    s = en_vivo(ventana)
    ok(s, "create_box", length=40, width=20, height=10)
    visor = ventana.visor
    visor.orbitar(60, 20)                                  # la persona mueve la vista
    leida = ok(s, "get_camera")
    assert leida["camera"]["R"] == visor.R.tolist() and leida["view_size"] == [visor.width(), visor.height()]

    pixel = QPoint(visor.width() // 3, visor.height() // 4)
    monkeypatch.setattr(QCursor, "pos", staticmethod(lambda *a: visor.mapToGlobal(pixel)))     # sin mover el real
    rayo = ok(s, "get_cursor_ray")
    origen, direccion = visor.rayo(QPointF(pixel))
    assert rayo["origin"] == pytest.approx(origen.tolist()) and rayo["direction"] == pytest.approx(direccion.tolist())
    monkeypatch.setattr(QCursor, "pos", staticmethod(lambda *a: visor.mapToGlobal(QPoint(-20, -20))))
    assert "no está sobre la vista" in falla(s, "get_cursor_ray")

    modo, deshacer, ventana.doc.modificado = visor.config.camara, len(ventana.doc._deshacer), False
    for _ in range(2):             # la segunda vez pide la misma cámara: igual tiene que moverse
        dada = ok(s, "look_at_face", face=">Z")["camera"]
        assert dada == ok(s, "get_camera")["camera"]          # devuelve lo que quedó a la vista
        assert visor.R[2].tolist() == pytest.approx((0, 0, 1)) and visor.config.camara == modo
        visor.orbitar(80, 30)
    visor.acercar(6)
    cerca = visor.distancia
    R = visor.R.copy()
    ok(s, "fit_view")
    assert visor.distancia > cerca and np.allclose(visor.R, R) and visor.config.camara == modo

    visor.set_camara("persp_orto_caras")                  # mirar una cara pasa la vista a ortográfica
    assert ok(s, "look_at_face", face=">Z")["camera"]["ortografica"] and visor.ortografica
    rayo = ok(s, "get_cursor_ray", x=pixel.x(), y=pixel.y())
    origen, direccion = visor.rayo(QPointF(pixel))
    assert rayo["direction"] == pytest.approx(direccion.tolist())
    assert np.cross(np.subtract(rayo["origin"], origen), direccion) == pytest.approx((0, 0, 0), abs=1e-6)  # misma recta
    assert len(ventana.doc._deshacer) == deshacer and not ventana.doc.modificado     # navegar no ensucia el diseño


def test_el_ejemplo_orienta_la_vista_a_la_cara_elegida(activar, ventana, monkeypatch):  # noqa: F811
    activar("14_camara")
    s = en_vivo(ventana)
    ok(s, "create_box", length=40, width=20, height=10)
    ventana._actualizar()
    ok(s, "select_entities", kind="face", selector=">X")
    deshacer = len(ventana.doc._deshacer)
    panel = _abrir(ventana, monkeypatch, "plugin_mirar__de_frente")
    panel.aceptar()
    QApplication.processEvents()
    assert ventana.panel is None and ventana.visor.R[2].tolist() == pytest.approx((1, 0, 0))
    assert len(ventana.doc.operaciones) == 1 and len(ventana.doc._deshacer) == deshacer

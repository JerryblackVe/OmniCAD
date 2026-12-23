# -*- coding: utf-8 -*-
"""B-1197: Mover/copiar › Punto a punto: un clic sobre una cara o una arista toma su punto (vértice, medio o centro), marcado
antes del clic; sin Origen y Destino, Aceptar queda gris y el aviso sigue."""
import time

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPointF, QSettings, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import construccion as cs
from omnicad.nucleo import geometria as geo
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.formulario import describir_ref
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def _esperar(app, segundos=0.6):
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        app.processEvents()
        time.sleep(0.02)


def _evento(visor, tipo, pos, boton=Qt.NoButton, botones=Qt.NoButton):
    QApplication.sendEvent(visor, QMouseEvent(tipo, pos, visor.mapToGlobal(pos), boton, botones, Qt.NoModifier))


def _pos(visor, punto, corrido=(0, 0)):
    s, ok = visor.puntos_pantalla(np.array([punto], float))
    assert ok[0]
    return QPointF(float(s[0][0]) + corrido[0], float(s[0][1]) + corrido[1])


def _clic(app, visor, pos):
    _evento(visor, QEvent.MouseMove, pos)
    _evento(visor, QEvent.MouseButtonPress, pos, Qt.LeftButton, Qt.LeftButton)
    _evento(visor, QEvent.MouseButtonRelease, pos, Qt.LeftButton)
    _esperar(app, 0.3)


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    abiertas = []

    def abrir(s):
        v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
        v.resize(1400, 900)
        v.show()
        _esperar(app)
        abiertas.append(v)
        return app, v

    yield abrir
    for v in abiertas:
        v.doc.modificado = False
        v.close()
        app.processEvents()


def _mover(app, v):
    p = v.ejecutar_comando(CATALOGO["mover_copiar"]())
    cid = next(iter(v.doc.estado_final.cuerpos))
    from omnicad.ui.comando import hit_desde_ref
    p.set_valor("cuerpos", [hit_desde_ref({"tipo": "cuerpo", "cuerpo": cid}, v.doc.estado_final)])
    p.set_valor("tipo", "punto_a_punto")
    p._activar(p._por_clave["origen"])
    _esperar(app)
    return p


def _punto(p, clave):
    from omnicad.timeline import entidades as ent
    return ent.como_punto_centro(ent.resolver(p.valores[clave][0]["ref"], p.ctx.estado), p.ctx.estado)


def _caja():
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20})["ok"]
    return s


def _esquinas(v):
    return geo.caja_envolvente(next(iter(v.doc.estado_final.cuerpos.values())).forma)


def test_clic_en_una_cara_toma_el_punto_mas_cercano_marcado_antes_del_clic(ventana):
    app, v = ventana(_caja())
    pasos = len(v.doc.operaciones)
    p = _mover(app, v)
    assert p.filas_sel["origen"] is not None and "origen" in p.mensaje.text() and not p.boton_ok.isEnabled()
    mn, mx = _esquinas(v)
    centro = np.array([(mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2, mx[2]])
    # hover: cerca del centro de la cara de arriba se marcan sus puntos y se resalta el que se tomaría
    _evento(v.visor, QEvent.MouseMove, _pos(v.visor, centro, (14, 6)))
    assert len(v.visor._marcas_forzado) >= 9      # centro, 4 vértices y 4 medios
    assert v.visor._hover_ent["ref"]["modo"] == "centro_cara"
    assert np.allclose(v.visor._hover_ent["punto"], centro)
    _clic(app, v.visor, _pos(v.visor, centro, (14, 6)))
    assert p.valores["origen"][0]["ref"]["modo"] == "centro_cara"
    assert describir_ref(p.valores["origen"][0]["ref"], p.ctx).startswith("Centro de Cara")
    assert p.activa.clave == "destino" and "destino" in p.mensaje.text() and not p.boton_ok.isEnabled()
    # Destino: un clic sobre la cara, lejos de todo vértice pero más cerca de un medio de arista
    medio = np.array([mx[0], centro[1], mx[2]])
    _clic(app, v.visor, _pos(v.visor, medio + (centro - medio) * 0.25))
    assert p.valores["destino"][0]["ref"]["modo"] == "centro_arista"
    assert describir_ref(p.valores["destino"][0]["ref"], p.ctx).startswith("Punto medio · ")
    assert np.allclose(_punto(p, "destino"), medio)
    assert p.boton_ok.isEnabled()
    p.aceptar()
    _esperar(app)
    assert len(v.doc.operaciones) == pasos + 1
    assert np.allclose(_esquinas(v)[0], np.array(mn) + (medio - centro), atol=1e-6)
    # editar el paso: los dos puntos vuelven con su nombre, y el recálculo da lo mismo
    p = v.editar_operacion(v.doc.operaciones[-1].id) or v.panel
    _esperar(app)
    assert p.valores["origen"][0]["ref"]["modo"] == "centro_cara"
    assert p.valores["destino"][0]["ref"]["modo"] == "centro_arista"
    p.cancelar()
    v._deshacer()
    _esperar(app)
    assert np.allclose(_esquinas(v)[0], mn, atol=1e-6)


def test_vertice_al_alcance_gana_y_esc_cancela_sin_dejar_paso(ventana):
    app, v = ventana(_caja())
    pasos = len(v.doc.operaciones)
    p = _mover(app, v)
    mn, mx = _esquinas(v)
    _clic(app, v.visor, _pos(v.visor, mx, (3, 3)))
    assert p.valores["origen"][0]["ref"]["tipo"] == "vertice"
    assert np.allclose(_punto(p, "origen"), mx)
    p.cancelar()                 # Esc
    _esperar(app)
    assert len(v.doc.operaciones) == pasos and v.visor._marcas_forzado is None and "punto_cara" not in (v.visor.filtro or ())


def test_circulo_da_su_centro_y_el_borde_de_un_hueco_el_del_hueco():
    cilindro = geo.cilindro(5.0, 10.0)
    from omnicad.nucleo import referencias as refs
    borde = next(a for a in refs.subformas(cilindro, "arista") if cs.centro_arista(a)[2] > 9)
    [(modo, _s, punto)] = cs.puntos_enganche_arista(borde)
    assert modo == "centro_arista" and np.allclose(punto, [0, 0, 10])
    marco = geo.booleano(geo.caja(100, 40, 10), geo.trasladar(geo.caja(10, 10, 30), (10, 15, -10)), "cortar")
    tapa = next(c for c in refs.subformas(marco, "cara") if refs.firma(c)["centro"][2] == pytest.approx(10))
    huecos = [x for x in cs.puntos_enganche_cara(tapa) if x[0] == "centro_hueco"]
    assert len(huecos) == 1 and np.allclose(huecos[0][3], [15, 20, 10])


def test_clic_en_el_borde_de_un_hueco_toma_su_centro_o_su_punto_medio(ventana):
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 60, "width": 60, "height": 10, "name": "B"})["ok"]
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 30, "name": "H"})["ok"]
    assert api.llamar(s, "boolean_operation", {"target": "B", "tools": ["H"], "operation": "cut"})["ok"]
    app, v = ventana(s)
    p = _mover(app, v)
    from omnicad.nucleo import referencias as refs
    forma = next(iter(v.doc.estado_final.cuerpos.values())).forma
    techo = geo.caja_envolvente(forma)[1][2]
    tapa = next(c for c in refs.subformas(forma, "cara") if refs.firma(c)["centro"][2] == pytest.approx(techo))
    [(_modo, borde, _d, centro)] = [x for x in cs.puntos_enganche_cara(tapa) if x[0] == "centro_hueco"]
    medio = cs.centro_arista(borde)
    extremo = next(q for m, _s, q in cs.puntos_enganche_arista(borde) if m == "vertice")
    _clic(app, v.visor, _pos(v.visor, medio + (extremo - medio) * 0.5))
    ref = p.valores["origen"][0]["ref"]
    assert ref["modo"] == "centro_hueco" and np.allclose(_punto(p, "origen"), centro)
    assert describir_ref(ref, p.ctx).startswith("Centro del hueco · ")
    _clic(app, v.visor, _pos(v.visor, medio))
    assert p.valores["destino"][0]["ref"]["modo"] == "centro_arista" and np.allclose(_punto(p, "destino"), medio)
    mn = _esquinas(v)[0]
    p.aceptar()
    _esperar(app)
    assert np.allclose(_esquinas(v)[0], np.array(mn) + (medio - centro), atol=1e-6)


def test_la_api_acepta_el_punto_medio_y_el_centro_del_hueco():
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20, "name": "B"})["ok"]
    puntos = api.llamar(s, "find_snap_points", {"entity": "B/F6"})
    assert puntos["ok"], puntos
    ref = puntos["result"]["snap_points"][0]["ref"]
    r = api.llamar(s, "move_body", {"body": "B", "type": "point_to_point", "origin_point": ref, "destination_point": "O"})
    assert r["ok"], r

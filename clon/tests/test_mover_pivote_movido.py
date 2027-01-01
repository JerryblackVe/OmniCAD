# -*- coding: utf-8 -*-
"""Mover/copiar: el punto de giro, sus enganches y el giro van donde está la pieza AHORA, no en su lugar original."""
import numpy as np
import pytest
from PySide6.QtCore import QPointF, QSettings
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.ui.comando import hits_cuerpos
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1200, 800)
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    app.processEvents()


def _abrir(v, **valores):
    p = v.ejecutar_comando(CATALOGO["mover_copiar"]())
    p.set_valor("cuerpos", hits_cuerpos(list(v.doc.estado_final.cuerpos)[:1], p.ctx.estado))
    for k, x in valores.items():
        p.set_valor(k, x)
    QApplication.processEvents()
    return p


def _vertices(p, quien=-1):
    """Vértices de un cuerpo tal como los dejaría «Aceptar» con la tarjeta como está."""
    op = p.comando.construir(p.valores, p.ctx)
    estado, _ = p.ctx.doc.previsualizar(op, p.ctx.indice)
    forma = list(estado.cuerpos.values())[quien].forma
    return np.array([refs.punto_de_vertice(x) for x in refs.subformas(forma, "vertice")])


def _asa(p):
    p.manipuladores.actualizar()
    return next(m for m in p.manipuladores.manips if m.ident == "posicion:pivote")


def _llevar_punto(p, destino):
    """El mouse sobre `destino` (donde se ve): el punto lo sigue y queda fijado."""
    asa = _asa(p)
    s, ok = p.manipuladores.pantalla([destino])
    assert ok[0]
    asa.seguir(p.manipuladores, QPointF(float(s[0][0]), float(s[0][1])))
    asa.fijar(p.manipuladores)
    return _asa(p)


@pytest.mark.parametrize("previo", [{}, {"rz": "30 deg"}, {"rx": "30 deg", "ry": "20 deg"}], ids=["sin_giro", "z30", "xy"])
@pytest.mark.parametrize("donde", ["esquina", "medio", "centro"])
def test_puntos_donde_esta_la_pieza_y_elegir_no_la_mueve(ventana, previo, donde):
    p = _abrir(ventana, dx="30 mm", **previo)
    antes = _vertices(p)
    p.set_valor("definir_pivote", True)
    asa = _asa(p)
    bajo, alto = antes.min(axis=0) - 1e-6, antes.max(axis=0) + 1e-6
    assert all((q >= bajo).all() and (q <= alto).all() for q, _t in asa.candidatos), "un enganche quedó en el lugar original"
    assert np.allclose(asa.punto, antes.mean(axis=0), atol=1e-6)
    arriba = antes[np.argmax(antes @ np.asarray(ventana.visor.R[2], float))]
    otro = antes[np.argsort(np.linalg.norm(antes - arriba, axis=1))[1]]
    destino = {"esquina": arriba, "medio": (arriba + otro) / 2, "centro": antes.mean(axis=0)}[donde]
    destino = min((q for q, _t in asa._ofrecidos(p.manipuladores)), key=lambda q: np.linalg.norm(q - destino))
    asa = _llevar_punto(p, destino)
    assert np.allclose(asa.punto, destino, atol=1e-5), "el punto no quedó donde se tocó"
    assert np.allclose(_vertices(p), antes, atol=1e-5), "elegir el punto de giro movió la pieza"
    # girar ahora es alrededor de ese punto, y es lo que se guarda
    base = _vertices(p)
    p.set_valor("rz", "90 deg" if not previo.get("rz") else "120 deg")
    giro = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]], float)
    if set(previo) <= {"rz"}:
        esperado = (base - destino) @ giro.T + destino
        assert np.allclose(_vertices(p), esperado, atol=1e-5)
    assert np.allclose(_asa(p).punto, destino, atol=1e-5), "el punto de giro se corrió al girar"
    final = _vertices(p)
    p.aceptar()
    QApplication.processEvents()
    forma = list(ventana.doc.estado_final.cuerpos.values())[-1].forma
    assert np.allclose([refs.punto_de_vertice(x) for x in refs.subformas(forma, "vertice")], final, atol=1e-5)
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"](), op=ventana.doc.operaciones[-1])      # editar del historial
    assert np.allclose(_vertices(p), final, atol=1e-5)
    p.set_valor("definir_pivote", True)
    assert np.allclose(_asa(p).punto, destino, atol=1e-5)
    p.cancelar()


def test_elegir_en_la_vista_sobre_la_pieza_movida(ventana):
    p = _abrir(ventana, dx="30 mm", rz="30 deg", definir_pivote=True)
    antes = _vertices(p)
    ventana.visor.vista("iso")
    QApplication.processEvents()
    arriba = antes[np.argmax(antes @ np.asarray(ventana.visor.R[2], float))]
    p._activar(next(c for c in p.campos if c.clave == "pivote"))
    hit = ventana.visor.elegir_entidad(ventana.visor.proyectar(arriba), {"vertice"})
    assert hit is not None
    p._elegida(hit)
    assert np.allclose(_vertices(p), antes, atol=1e-5), "elegir el vértice movió la pieza"
    p.set_valor("rz", "75 deg")
    assert np.linalg.norm(_vertices(p) - arriba, axis=1).min() < 1e-5, "no gira alrededor del vértice tocado"
    p._limpiar(next(c for c in p.campos if c.clave == "pivote"))      # ✕: quitarlo tampoco la hace saltar
    assert np.linalg.norm(_vertices(p) - arriba, axis=1).min() < 1e-5
    p.cancelar()


def test_crear_copia_enganches_en_la_copia_y_en_el_original(ventana):
    p = _abrir(ventana, dx="30 mm", copiar=True, definir_pivote=True)
    xs = [q[0] for q, _t in _asa(p).candidatos]
    assert min(xs) == pytest.approx(-10) and max(xs) == pytest.approx(40)
    p.cancelar()


@pytest.mark.parametrize("tipo", ["libre", "traslacion"])
def test_cambiar_de_tipo_conserva_los_ejes_en_la_pieza(ventana, tipo):
    p = _abrir(ventana, dx="30 mm", definir_pivote=True)
    _llevar_punto(p, np.array([40.0, -10.0, 20.0]))
    p.set_valor("tipo", "traslacion")
    p.set_valor("tipo", tipo)
    p.set_valor("definir_pivote", False)
    p.manipuladores.actualizar()
    triada = next(m for m in p.manipuladores.manips if m.ident == "triada")
    assert np.allclose(triada.centro, [40.0, -10.0, 20.0], atol=1e-5)
    assert np.allclose(_vertices(p).mean(axis=0), [30.0, 0.0, 10.0], atol=1e-5)
    p.cancelar()


def test_componente_y_varios_cuerpos(ventana):
    from omnicad.timeline.operaciones import OpPrimitiva
    ventana.doc.agregar(OpPrimitiva(ventana.doc.nuevo_id(), forma="caja", ancho="10", largo="10", alto="10"))
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    p.set_valor("cuerpos", hits_cuerpos(list(ventana.doc.estado_final.cuerpos), p.ctx.estado))
    p.set_valor("dy", "50 mm")
    p.set_valor("definir_pivote", True)
    assert min(q[1] for q, _t in _asa(p).candidatos) > 30
    p.cancelar()


def test_caras_lo_que_se_ve_es_lo_que_se_guarda(ventana):
    cid, cuerpo = next(iter(ventana.doc.estado_final.cuerpos.items()))
    tapa = max(geo.caras(cuerpo.forma), key=lambda c: geo.caja_envolvente(c)[0][2])
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    p.set_valor("objeto", "caras")
    from omnicad.ui.comando import hit_desde_ref
    p.set_valor("caras", [hit_desde_ref(refs.referencia(cid, tapa, cuerpo.forma), p.ctx.estado)])
    p.set_valor("definir_pivote", True)
    p.valores["pivote_xyz"] = [10.0, 0.0, 20.0]
    op = p.comando.construir(dict(p.valores, ry="5 deg"), p.ctx)
    assert op.p["pivote_xyz"] == [10.0, 0.0, 20.0]
    p.cancelar()

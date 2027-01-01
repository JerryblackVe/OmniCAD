# -*- coding: utf-8 -*-
"""Auditoría de Mover/copiar (G1): con un asa agarrada se corre la malla que ya está (sin kernel ni teselado), y lo que se
ve al soltar es lo que queda al aceptar."""
import numpy as np
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    ok = lambda nombre, args: api.llamar(s, nombre, args)["ok"]  # noqa: E731
    assert ok("create_box", {"length": 20, "width": 30, "height": 10})
    assert ok("move_body", {"body": "Cuerpo1", "translate": [40, 0, 0], "rotate": [0, 0, 30]})      # el cuerpo YA viene cambiado por otro paso
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    app.processEvents()


def _agarrar(ventana):
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    cid, cuerpo = next(iter(ventana.doc.estado_en(ventana.doc.marcador).cuerpos.items()))
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": cid}}])
    p._calcular_previa()
    g = p.manipuladores
    g.actualizar()
    g._arrastre = {"m": next(m for m in g.manips if m.ident == "triada"), "sub": None, "estado": None,
                   "claves": {"dx", "rz"}, "antes": dict(p.valores)}
    return p, g, cid, cuerpo


def _mover(p, g, **valores):
    g.escribir(valores)
    p._t_previa.stop()
    p._calcular_previa()


def _malla_vista(visor, cid):
    m = next(m for m in visor._mallas if m["id"] == cid)
    t = np.asarray(visor.transformaciones.get(cid, np.eye(4)), float)
    return m["v"] @ t[:3, :3].T + t[:3, 3]


def test_arrastrar_no_calcula_ni_tesela_y_al_soltar_queda_lo_visto(ventana, monkeypatch):
    p, g, cid, cuerpo = _agarrar(ventana)
    _mover(p, g, dx=3.0)                                                       # el primer cuadro junta la malla original

    def no(*_a, **_k):
        raise AssertionError("arrastrando no se calcula ni se tesela")

    with monkeypatch.context() as mp:
        mp.setattr(p.ctx.doc, "previsualizar", no)
        mp.setattr(geo, "teselar_por_cara", no)
        _mover(p, g, dx=12.0, rz=90.0)
    assert cid in ventana.visor.transformaciones
    assert p.boton_ok.isEnabled()
    arrastrando = _malla_vista(ventana.visor, cid)
    g.soltar()
    p._t_previa.stop()
    p._calcular_previa(en_ventana=True)
    assert cid not in ventana.visor.transformaciones                           # al soltar va la forma exacta
    soltada = _malla_vista(ventana.visor, cid)
    p.aceptar()
    final = ventana.doc.estado_en(ventana.doc.marcador).cuerpos[cid].forma
    caja = np.array(geo.caja_envolvente(final), float)
    for malla in (arrastrando, soltada, _malla_vista(ventana.visor, cid)):
        assert np.allclose(malla.min(0), caja[0], atol=1e-3) and np.allclose(malla.max(0), caja[1], atol=1e-3)
    assert not np.allclose(caja, np.array(geo.caja_envolvente(cuerpo.forma), float), atol=1.0)


def test_si_la_via_rapida_falla_va_el_camino_normal(ventana, monkeypatch):
    p, g, cid, cuerpo = _agarrar(ventana)

    def roto(*_a):
        raise RuntimeError("sin dibujo rápido")

    monkeypatch.setattr(ventana.visor, "mover_dibujo", roto)
    antes = _malla_vista(ventana.visor, cid).min(0)
    g.escribir({"dx": 7.0})
    p._t_previa.stop()
    p._calcular_previa(en_ventana=True)
    assert not ventana.visor.transformaciones and p._previa_ok
    assert np.allclose(_malla_vista(ventana.visor, cid).min(0) - antes, [7, 0, 0], atol=1e-3)
    assert "sin dibujo" not in p.mensaje.text()


def test_la_sombra_no_cuenta_como_asa_para_las_cajas(ventana):
    p, g, _cid, _cuerpo = _agarrar(ventana)
    _mover(p, g, dx=5.0)
    sombra = next(m for m in g.manips if m.ident == "fantasma_mover")
    antes = len(g._huella)
    sombra.tris = np.repeat(sombra.tris, 50, axis=0)
    g.redibujar()
    assert len(g._huella) == antes


def test_aceptar_con_el_asa_agarrada_no_reusa_la_malla_vieja(ventana):
    """Enter con el botón apretado: la previa exacta que guarda la ventana es la de antes del arrastre."""
    p, g, cid, _cuerpo = _agarrar(ventana)
    p.set_valor("dx", "3 mm")
    p._t_previa.stop()
    p._calcular_previa(en_ventana=True)      # sin arrastre: previa exacta, con el cuerpo a 3 mm
    g._arrastre = {"m": g.manips[0], "sub": None, "estado": None, "claves": {"dx"}, "antes": dict(p.valores)}
    _mover(p, g, dx=25.0)
    p.aceptar()
    final = ventana.doc.estado_en(ventana.doc.marcador).cuerpos[cid].forma
    assert np.allclose(_malla_vista(ventana.visor, cid).min(0), geo.caja_envolvente(final)[0], atol=1e-3)


def test_con_el_dibujo_ya_corrido_va_el_camino_normal(ventana):
    """«Separar» y las poses de uniones corren el dibujo: la vía rápida no lo pisa."""
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    cid = next(iter(ventana.doc.estado_final.cuerpos))
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": cid}}])
    p.set_valor("dx", "5 mm")
    p._t_previa.stop()
    ventana.visor.transformaciones = {cid: np.eye(4)}
    assert not p.comando.previa_arrastre(p, p.comando.construir(p.valores, p.ctx))
    ventana.visor.transformaciones = {}
    assert p.comando.previa_arrastre(p, p.comando.construir(p.valores, p.ctx))

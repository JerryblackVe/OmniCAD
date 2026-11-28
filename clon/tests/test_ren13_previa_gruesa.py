"""REN-13: la previa aparte llega con la malla gruesa del arrastre; la fina, al quedar quieta; Aceptar deja la fina."""
import time

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import aislado, geometria as geo, render_cpu
from omnicad.timeline import calculo_aislado
from omnicad.timeline.calculo_aislado import leer_previa_visual, previa_visual
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpExtrusion
from omnicad.ui import comando
from omnicad.ui.comando import hit_desde_ref
from omnicad.ui.comandos.solido import Extruir
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal
from omnicad.ui.visor3d import teselar_cuerpo
from _calculo_aparte import esperar_barra


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def _fina_de_la_api(forma, angular=0.3):
    return teselar_cuerpo(forma, render_cpu.deflexion_automatica(forma), angular)[0]


def test_la_fina_reusa_el_kernel_de_la_gruesa_y_da_la_malla_de_la_api(monkeypatch):
    monkeypatch.setattr(calculo_aislado, "_ultima_previa", None)
    s = api.Sesion()
    _ok(s, "create_cylinder", radius=10, height=30)
    op = s.doc.operaciones[-1].a_dict()
    _ok(s, "undo")
    datos = {"receta": s.doc.a_dict(), "operacion": op, "indice": None, "deflexion": None, "angular": 0.3, "formas": True}
    gruesa = leer_previa_visual(previa_visual(**datos, gruesa=True), s.doc.estado_final)[0]
    (cid,) = gruesa._mallas_gruesas
    llamadas, original = [], Documento.previsualizar
    monkeypatch.setattr(Documento, "previsualizar", lambda *a, **k: llamadas.append(1) or original(*a, **k))
    fina = leer_previa_visual(previa_visual(**datos), s.doc.estado_final)[0]
    assert not llamadas and not fina._mallas_gruesas          # el kernel no se repite
    otra = leer_previa_visual(previa_visual(**datos, gruesa=True), s.doc.estado_final)[0]
    assert not otra._mallas_gruesas                           # la misma forma otra vez: la fina guardada, no la copia gruesa
    v_fina = fina._mallas_previa[cid][0]
    assert len(gruesa._mallas_previa[cid][0]) < len(v_fina)
    _ok(s, "redo")
    real = s.doc.estado_final.cuerpos[cid].forma
    assert len(v_fina) == len(_fina_de_la_api(real))         # la gruesa no quedó guardada en la forma
    assert geo.volumen_exacto(fina.cuerpos[cid].forma) == pytest.approx(geo.volumen_exacto(real))


def _esperar(p, hasta, plazo=60):
    fin = time.monotonic() + plazo
    while not hasta() and time.monotonic() < fin:
        QTest.qWait(20)
    assert hasta(), p.mensaje.text()


def test_quieta_llega_la_fina_y_aceptar_con_la_gruesa_deja_la_fina(tmp_path, monkeypatch):
    monkeypatch.setattr(comando, "PREVIA_APARTE", True)
    monkeypatch.setattr(comando.PanelComando, "_previa_pesada", lambda *a, **k: True)   # siempre aparte
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    _ok(s, "sketch_from_spec", entities=[{"type": "circle", "center": [0, 0], "radius": 10}])
    boceto = s.doc.operaciones[-1].id
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    try:
        p = v.ejecutar_comando(Extruir())
        perfil = s.doc.estado_final.bocetos[boceto].perfiles[0]
        p._elegida(hit_desde_ref({"tipo": "perfil", "boceto": boceto, **OpExtrusion.referencia_perfil(perfil)}, p.ctx.estado))
        vistas, mostrar = [], p._previa_lista
        monkeypatch.setattr(p, "_previa_lista", lambda estado: vistas.append(bool(getattr(estado, "_mallas_gruesas", ()))) or mostrar(estado))
        quieta = lambda: not p._t_previa.isActive() and p._hijo_previa is None and not p._t_fina.isActive()  # noqa: E731
        p.set_valor("distancia", "12 mm")
        _esperar(p, lambda: quieta() and vistas[-1:] == [False])
        assert vistas[-2:] == [True, False]                       # primero la gruesa, después la fina
        assert not v._estado_previa._mallas_gruesas
        vistas.clear()
        p.set_valor("distancia", "20 mm")
        _esperar(p, lambda: vistas == [True])
        p._t_fina.stop()                                          # Aceptar con la gruesa a la vista
        assert p._previa_ok and v._estado_previa._mallas_gruesas
        p.aceptar()
        esperar_barra(v)
        assert v.panel is None and v.doc.resultados[-1].estado == "ok"
        (c,) = v.doc.estado_final.cuerpos.values()
        assert len(v.visor._cache[id(c.forma)][1]) == len(_fina_de_la_api(c.forma, v.visor.config.angular))
        assert geo.volumen_exacto(c.forma) == pytest.approx(3.141592653589793 * 100 * 20, rel=1e-6)
    finally:
        if v.panel is not None:
            v.panel.cancelar()
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        app.processEvents()
        aislado.cerrar_trabajador()

# -*- coding: utf-8 -*-
"""La tarjeta Rosca nueva abre con «Modelado» tildado; editar un paso cosmético guardado no lo cambia."""
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.api.herramientas_modificar import _refs
from omnicad.nucleo import geometria as geo
from omnicad.ui.comando import hits
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def test_rosca_nueva_modelada_y_paso_cosmetico_sigue_cosmetico(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_cylinder", {"radius": 5, "height": 20})["ok"]
    assert api.llamar(s, "create_thread", {"faces": "%CYLINDER"})["ok"]     # la API sigue cosmética
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        v.show()
        panel = v.ejecutar_comando(CATALOGO["rosca"]())
        assert panel.valores["modelada"] is True
        assert not panel.widgets["impresion"].isHidden()     # lo que depende de «Modelado» ya está a la vista
        panel.cancelar()
        paso = next(o for o in v.doc.operaciones if o.TIPO == "rosca")
        assert paso.p["modelada"] is False
        v.editar_operacion(paso.id)
        assert v.panel.valores["modelada"] is False
        assert v.panel.comando.construir(v.panel.valores, v.panel.ctx).p["modelada"] is False
    finally:
        if v.panel is not None:
            v.panel.cancelar()
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        app.processEvents()


def test_varilla_larga_y_fina_se_modela_con_mas_de_100_vueltas():
    """M3×100 son 200 vueltas: antes fallaba con «No se pudo barrer la hélice»."""
    s = api.Sesion()
    assert api.llamar(s, "create_cylinder", {"radius": 1.5, "height": 100})["ok"]
    assert api.llamar(s, "create_thread", {"faces": "%CYLINDER", "modeled": True})["ok"]
    forma = next(iter(s.doc.estado_final.cuerpos.values())).forma
    assert geo.es_valida(forma) and len(geo.solidos(forma)) == 1
    assert geo.volumen_exacto(forma, 1e-6) == pytest.approx(10 * 54.88723, abs=0.01)     # 10 veces lo que da M3×10


def _esperar(condicion, segundos=30):
    for _ in range(segundos * 20):
        if condicion():
            return
        QTest.qWait(50)


def test_lo_que_no_se_modela_dice_destildar_y_al_hacerlo_vuelve_la_sombra(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_cylinder", {"radius": 1.5, "height": 200})["ok"]
    r = api.llamar(s, "create_thread", {"faces": "%CYLINDER", "modeled": True})
    assert not r["ok"] and "cosmética" in r["mensaje"] and "Modelado" not in r["mensaje"], r
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        v.show()
        panel = v.ejecutar_comando(CATALOGO["rosca"]())
        refs, _ = _refs(s, "%CYLINDER", "cara", next(iter(v.doc.estado_final.cuerpos.values())).nombre)
        panel.set_valor("caras", list(hits(refs, v.doc.estado_final)))
        _esperar(lambda: "Modelado" in panel.mensaje.text())
        assert panel.mensaje.text().endswith("Rosca muy larga: destildá «Modelado»."), panel.mensaje.text()
        assert not panel.boton_ok.isEnabled()
        panel.widgets["modelada"].click()
        _esperar(lambda: panel.boton_ok.isEnabled() and any(d[2] for d in v.visor._sombras_rosca.values()))
        assert panel.boton_ok.isEnabled() and not panel.mensaje.text()
        assert any(d[2] for d in v.visor._sombras_rosca.values())
    finally:
        if v.panel is not None:
            v.panel.cancelar()
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        app.processEvents()

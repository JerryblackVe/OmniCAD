# -*- coding: utf-8 -*-
"""B-2345: si se borra lo que la sección usaba de plano, se avisa (una vez) y la tarjeta no muestra códigos internos ni
deja Aceptar verde hasta elegir otro."""
import re

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.ui.comando import ContextoComando, hit_desde_ref
from omnicad.ui.comandos.inspeccionar import ANALISIS_POR_TIPO
from omnicad.ui.formulario import describir_ref
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal

CODIGO = re.compile(r"op\d")


def _llamar(sesion, nombre, **argumentos):
    r = api.llamar(sesion, nombre, argumentos)
    assert r["ok"], r
    return r["result"]


def _con_cara(s):
    """Sección sobre la cara +X de una segunda caja; devuelve (referencia, paso a borrar)."""
    cid = _llamar(s, "create_box", length=10, width=10, height=10, x=30)["bodies_created"][0]["id"]
    forma = s.doc.estado_final.cuerpos[cid].forma
    cara = next(f for f in refs.subformas(forma, "cara") if geo.plano_de_cara(f).normal[0] > 0.99)
    return refs.referencia(cid, cara, forma), cid.split(".c")[0]


def _con_plano(s):
    """Sección sobre un plano de construcción; devuelve (referencia, paso a borrar)."""
    _llamar(s, "create_construction_plane", plane="XY", offset=5)
    op = s.doc.operaciones[-1].id
    return {"tipo": "plano", "id": op}, op


def test_retroceder_el_historial_no_avisa(tmp_path):
    """Antes del paso de la referencia la sección no se ve, pero no falta nada: sin aviso, ni al retroceder ni al volver."""
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    _llamar(s, "create_box", length=10, width=10, height=10)
    ref, _paso = _con_cara(s)
    s.doc.agregar_analisis("seccion", {"plano": ref, "desfase_mm": -5.0, "rayado": True}, "Corte")
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    avisos = []
    v.aviso_flotante = lambda texto, *a, **k: avisos.append(texto)
    try:
        for marcador, cortes in ((1, 0), (2, 1)):
            v.doc.mover_marcador(marcador)
            app.processEvents()
            v.aplicar_analisis()
            assert len(v.visor.cortes) == cortes
        assert not [a for a in avisos if "Corte" in a]
    finally:
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        app.processEvents()


@pytest.mark.parametrize("armar", [_con_cara, _con_plano])
def test_borrar_la_referencia_avisa_y_la_tarjeta_no_deja_aceptar(armar, tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    _llamar(s, "create_box", length=10, width=10, height=10)
    ref, paso = armar(s)
    s.doc.agregar_analisis("seccion", {"plano": ref, "desfase_mm": -5.0, "rayado": True}, "Corte")
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    avisos = []
    v.aviso_flotante = lambda texto, *a, **k: avisos.append(texto)
    try:
        v.doc.eliminar(paso)
        app.processEvents()
        v.aplicar_analisis()
        v.aplicar_analisis()
        assert [a for a in avisos if "Corte" in a] == ["«Corte» no se ve: falta lo que usaba. Editalo."]

        comando = ANALISIS_POR_TIPO["seccion"]()
        comando.editando = "Corte"
        contexto = ContextoComando(v.doc, v)
        panel = v.ejecutar_comando(comando, valores=comando.desde_params(v.doc.analisis["Corte"]["params"], contexto))
        panel._calcular_previa()
        for _ in range(100):
            app.processEvents()
            if "Falta" in panel.mensaje.text():
                break
        assert not panel.boton_ok.isEnabled()
        assert "Falta el plano de corte" in panel.mensaje.text() and not CODIGO.search(panel.mensaje.text())
        assert not CODIGO.search(describir_ref(ref, contexto))

        panel.valores["plano"] = [hit_desde_ref({"tipo": "plano", "id": "XY"}, v.doc.estado_final)]
        panel.valores["desfase"] = "5 mm"
        panel._calcular_previa()
        for _ in range(100):
            app.processEvents()
            if panel.boton_ok.isEnabled():
                break
            panel._calcular_previa()
        assert panel.boton_ok.isEnabled()
        panel.cancelar()
    finally:
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        app.processEvents()

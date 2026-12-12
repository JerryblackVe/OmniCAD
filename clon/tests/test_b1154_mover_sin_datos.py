"""B-1154: Mover/copiar sin datos (punto a punto, a posición, girar) muestra la instrucción y deja Aceptar gris, no un
error rojo con Aceptar verde (Fusion)."""
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.ui.comando import ContextoComando, ErrorComando, hit_desde_ref
from omnicad.ui.comandos.modificar import MoverCopiar
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ventana(tmp_path, app):
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1280, 800)
    v.show()
    app.processEvents()
    yield v, s
    if v.panel is not None:
        v.panel.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _cuerpo(doc):
    return hit_desde_ref({"tipo": "cuerpo", "cuerpo": next(iter(doc.estado_final.cuerpos))}, doc.estado_final)


@pytest.mark.parametrize("tipo,texto", [("punto_a_punto", "origen"), ("punto_a_posicion", "origen"), ("rotacion", "eje")])
def test_construir_pide_el_dato_que_falta_como_instruccion(ventana, tipo, texto):
    v, s = ventana
    mover, ctx = MoverCopiar(), ContextoComando(s.doc)
    vals = {c.clave: (list(c.defecto) if isinstance(c.defecto, list) else c.defecto) for c in mover.campos(ctx)}
    vals.update(tipo=tipo, cuerpos=[_cuerpo(s.doc)])
    with pytest.raises(ErrorComando) as e:
        mover.construir(vals, ctx)
    assert texto in str(e.value).lower() or "eje" in str(e.value).lower()
    assert "⚠" not in str(e.value)


@pytest.mark.parametrize("tipo", ["punto_a_punto", "punto_a_posicion", "rotacion"])
def test_el_panel_sin_datos_no_muestra_error_y_aceptar_queda_gris(ventana, tipo):
    v, s = ventana
    v.ejecutar_comando(MoverCopiar(), valores={"tipo": tipo, "cuerpos": [_cuerpo(s.doc)]})
    QTest.qWait(30)
    p = v.panel
    assert p is not None
    assert not p.boton_ok.isEnabled()
    assert p.mensaje.property("tipo") == "instruccion"


def test_al_elegir_el_eje_aceptar_se_habilita(ventana):
    v, s = ventana
    v.ejecutar_comando(MoverCopiar(), valores={"tipo": "rotacion", "cuerpos": [_cuerpo(s.doc)]})
    QTest.qWait(30)
    p = v.panel
    assert not p.boton_ok.isEnabled()
    p.set_valor("eje", [hit_desde_ref({"tipo": "eje", "id": "Z"}, s.doc.estado_final)])
    QTest.qWait(100)
    assert p.boton_ok.isEnabled() and p.mensaje.property("tipo") != "instruccion"

"""P-423: el error de una herramienta compuesta marca en rojo el campo de la tarjeta que lo causó y queda en 1 renglón,
también con la letra al 150 %."""
import pytest
from test_sdk_compuesta import TIPO, _soporte
from test_sdk_ejemplos import _boceto, _llamar, activar  # noqa: F401 (activar es el fixture)

from omnicad import sdk
from omnicad.timeline.operaciones import ErrorOperacion, clase_operacion


def _op_con_radio_grande(sesion):
    _soporte(sesion)
    perfil = sesion.doc.operaciones[-1].p["perfil"]
    _llamar(sesion, "undo")
    return clase_operacion(TIPO)("op9", perfil=perfil, radio="30 mm")


def test_el_error_de_un_paso_nombra_el_campo_de_la_tarjeta(activar):  # noqa: F811
    activar("08_compuesta")
    sesion, _ = _boceto((0, 0, 40, 30), acotar=True)
    with pytest.raises(ErrorOperacion, match="Paso 2 .Empalme.") as e:
        sesion.doc.previsualizar(_op_con_radio_grande(sesion))
    assert e.value.campo == "radio"


@pytest.fixture
def ventana(activar, monkeypatch, tmp_path):  # noqa: F811
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "datos"))
    activar("08_compuesta")
    app = QApplication.instance() or QApplication([])
    letra = app.font()
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1300, 900)
    v.show()
    sesion, _ = _boceto((0, 0, 40, 30), acotar=True)
    v.set_documento(sesion.doc)
    yield v, sesion
    if v.panel is not None:
        v.panel.cancelar()
    app.setFont(letra)
    v.doc.modificado = False          # si no, cerrar pregunta si guardar y espera para siempre
    v.close()
    v.deleteLater()
    app.processEvents()


def _abrir_con_radio_grande(v, sesion):
    from omnicad.ui.comandos.plugins import crear_comando
    _soporte(sesion)
    comando = crear_comando(TIPO, sdk.COMANDOS_VISUALES[TIPO])()
    v.ejecutar_comando(comando, op=sesion.doc.operaciones[-1])
    panel = v.panel
    panel.widgets["radio"].setText("30 mm")
    panel._calcular_previa()
    from PySide6.QtTest import QTest
    for _ in range(200):                 # la previa de un plugin puede ir en otro proceso: esperar su error
        if "Paso" in panel.mensaje.text():
            break
        QTest.qWait(50)
    return panel


def _comprobar_en_un_renglon(panel):
    assert "Paso 2" in panel.mensaje.text(), panel.mensaje.text()
    assert panel._seleccion_invalida is panel.widgets["radio"]
    assert panel.mensaje.fontMetrics().horizontalAdvance(panel.mensaje.text()) <= panel.mensaje.width()
    assert panel.mensaje.height() < 2 * panel.mensaje.fontMetrics().height()


def test_con_un_radio_que_no_entra_se_pinta_el_campo_y_el_mensaje_es_de_un_renglon(ventana):
    v, sesion = ventana
    _comprobar_en_un_renglon(_abrir_con_radio_grande(v, sesion))


def test_al_150_por_ciento_sigue_en_un_renglon(ventana):
    from PySide6.QtWidgets import QApplication
    v, sesion = ventana
    letra = QApplication.font()
    letra.setPointSizeF(letra.pointSizeF() * 1.5)
    QApplication.setFont(letra)
    _comprobar_en_un_renglon(_abrir_con_radio_grande(v, sesion))


def test_p566_con_un_error_de_la_previa_aceptar_queda_gris_y_vuelve_al_corregir(ventana):
    v, sesion = ventana
    panel = _abrir_con_radio_grande(v, sesion)
    assert "Paso 2" in panel.mensaje.text()
    assert not panel.boton_ok.isEnabled()
    panel.widgets["radio"].setText("1 mm")
    panel._calcular_previa()
    from PySide6.QtTest import QTest
    for _ in range(200):
        if panel.boton_ok.isEnabled():
            break
        QTest.qWait(50)
    assert panel.boton_ok.isEnabled()

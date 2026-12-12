import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QColorDialog

from omnicad import api
from omnicad.ui import temas
from omnicad.ui.preferencias import DialogoPreferencias, Preferencias
from omnicad.ui.visor3d import ENTORNOS, REJILLA_ALFA_3D, Visor3D


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def visor(tmp_path, app):
    if app.platformName() == "offscreen":
        pytest.skip("El framebuffer OpenGL necesita una ventana Qt (en Linux: QT_QPA_PLATFORM=xcb con Xvfb).")
    ajustes = QSettings(str(tmp_path / "ajustes.ini"), QSettings.IniFormat)
    prefs = Preferencias(ajustes)
    v = Visor3D()
    v.resize(400, 300)
    v.forzar_orto = True
    v.config.visibilidad = dict.fromkeys(v.config.visibilidad, False)
    v.config.efectos["aa"] = False
    v.show()
    app.processEvents()
    assert v.isValid()
    yield v, ajustes, prefs
    v.close()
    v.deleteLater()
    prefs.restablecer()


def test_fondo_solido_elegido_en_todos_los_entornos(visor):
    v, ajustes, _ = visor
    ajustes.setValue("interfaz/fondo_visor", "#334d66")
    Preferencias(ajustes)
    v.config.rejilla = False
    for entorno in ENTORNOS:
        v.config.entorno = entorno
        imagen = v.grabFramebuffer()
        assert {imagen.pixelColor(x, y).name() for x in (20, 200, 380) for y in (20, 150, 280)} == {"#334d66"}, entorno


@pytest.mark.parametrize("fondo", ["#f2f2f2", "#191919", "#767676"])
def test_grilla_automatica_contrasta_sobre_el_fondo(visor, fondo):
    """La grilla automática es el fondo corrido un 30 % hacia blanco o negro, suave como en Fusion (ajuste de P-217 en
    la PC; la primera versión era negra o blanca y este test pedía contraste 3). En el dibujo, la línea mayor (alfa REJILLA_ALFA_3D = 0,75
    de `lineas_rejilla`) sale con ese contraste exacto y nunca se pierde en el fondo (B-1005)."""
    v, _ajustes, prefs = visor
    prefs["interfaz/fondo_visor"] = fondo
    v.config.entorno = "fotomaton"
    imagen = v.grabFramebuffer()
    colores = {imagen.pixelColor(x, y).name() for x in range(45, 195) for y in range(40, 145)}
    neutros = [c for c in colores if (q := QColor(c)).red() == q.green() == q.blue()]
    assert fondo in neutros
    _, grilla, _ = temas.colores_lienzo()
    mayor = QColor.fromRgbF(*(f + (g - f) * REJILLA_ALFA_3D for f, g in zip(temas.rgb_f(fondo), temas.rgb_f(grilla), strict=True)))
    medido = max(temas.razon_contraste(c, fondo) for c in neutros)
    assert medido == pytest.approx(temas.razon_contraste(mayor.name(), fondo), rel=0.10) and medido >= 1.5


def test_apariencia_muestras_selector_y_cancelar(visor, app, monkeypatch):
    v, _ajustes, prefs = visor
    dlg = DialogoPreferencias(prefs, inicial="apariencia")
    dlg.show()
    app.processEvents()
    fondo, grilla = (dlg.controles[k] for k in temas.COLORES_VISOR)
    assert len(fondo.muestras) == 7 and fondo.muestras[0].isChecked()
    assert all(not b.icon().isNull() and b.accessibleName() and not b.text() for b in fondo.muestras)
    assert grilla.automatica.isChecked()
    QTest.mouseClick(fondo.muestras[2], Qt.LeftButton)
    assert fondo.muestras[2].isChecked()
    assert v.grabFramebuffer().pixelColor(20, 20).name() == prefs[temas.FONDO_VISOR]
    monkeypatch.setattr(QColorDialog, "getColor", lambda *_: QColor("#b22222"))
    QTest.mouseClick(grilla.elegir, Qt.LeftButton)
    assert prefs[temas.GRILLA_VISOR] == "#b22222" and not grilla.automatica.isChecked()
    imagen = v.grabFramebuffer()
    assert any((q := imagen.pixelColor(x, y)).red() - q.green() > 80 for x in range(45, 195) for y in range(40, 145))
    QTest.mouseClick(grilla.automatica, Qt.LeftButton)
    assert not prefs[temas.GRILLA_VISOR] and grilla.automatica.isChecked()
    QTest.mouseClick(dlg.b_cancelar, Qt.LeftButton)
    assert prefs[temas.FONDO_VISOR] == ""
    assert v.grabFramebuffer().pixelColor(20, 20).name() == temas.color("visor_arriba")


def test_set_preference_guarda_y_valida_los_colores_del_visor(tmp_path, monkeypatch):
    ruta = str(tmp_path / "agente.ini")
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", ruta)
    sesion = api.Sesion()
    for clave in temas.COLORES_VISOR:
        assert api.llamar(sesion, "set_preference", {"key": clave, "value": "#334D66"})["ok"]
        assert QSettings(ruta, QSettings.IniFormat).value(clave) == "#334d66"
        assert not api.llamar(sesion, "set_preference", {"key": clave, "value": "rojo"})["ok"]
        assert api.llamar(sesion, "set_preference", {"key": clave, "value": ""})["ok"]

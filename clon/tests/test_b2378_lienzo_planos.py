"""B-2378: Lienzo en un diseño vacío ofrece los tres planos de origen. B-2371: elegido el plano, la imagen se ve."""
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from omnicad.api.registro import llamar  # noqa: E402
from omnicad.api.sesion import Sesion  # noqa: E402
from omnicad.ui.comandos import CATALOGO  # noqa: E402
from omnicad.ui.preferencias import Preferencias  # noqa: E402
from omnicad.ui.ventana import VentanaPrincipal  # noqa: E402


@pytest.fixture
def ventana(tmp_path, monkeypatch):
    from omnicad.ui import comando
    monkeypatch.setattr(comando, "PREVIA_APARTE", True)     # como en la app
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(Sesion().doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1200, 800)
    v.show()
    app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _boton(v, texto):
    return next(b for b in v.area.selector_plano.findChildren(QPushButton) if b.text().startswith(texto))


def test_b2378_b2371_boton_de_plano_y_la_imagen_se_ve(ventana, tmp_path):
    v = ventana
    png = tmp_path / "i.png"
    img = QImage(40, 20, QImage.Format_RGB32)
    img.fill(QColor("red"))
    img.save(str(png))
    p = v.ejecutar_comando(CATALOGO["lienzo"]())
    assert v.visor.eligiendo_planos() and v.area.selector_plano.isVisible()
    _boton(v, "Frontal").click()
    assert [h["ref"]["id"] for h in p.valores["plano"]] == ["XZ"]
    assert not v.visor.eligiendo_planos() and not v.area.selector_plano.isVisible()
    p._limpiar(next(c for c in p.campos if c.clave == "plano"))      # la ✕ del campo: se vuelven a ofrecer
    assert v.visor.pide_plano and v.area.selector_plano.isVisible()
    _boton(v, "Frontal").click()
    p.widgets["archivo"].setText(str(png))
    p._calcular_previa_ahora()
    assert [d for _i, d in v.visor.config.lienzos]      # B-2371: con la tarjeta abierta
    p.aceptar()
    assert v.panel is None and v.visor.config.lienzos


def test_b2378_clic_en_el_plano_dibujado_y_cancelar_limpia(ventana):
    from PySide6.QtTest import QTest
    v = ventana
    p = v.ejecutar_comando(CATALOGO["lienzo"]())
    lado = v.visor._lado_planos()
    s, _ok = v.visor._a_pantalla([lado * 0.7, lado * 0.7, 0], v.visor.matriz_mvp())     # dentro del cuadro XY
    QTest.mouseClick(v.visor, Qt.LeftButton, pos=v.visor.rect().topLeft() + _punto(s[0]))
    assert p.valores["plano"] and p.valores["plano"][0]["ref"]["tipo"] == "plano"
    p.cancelar()
    assert not v.visor.pide_plano and not v.area.selector_plano.isVisible()


def _punto(xy):
    from PySide6.QtCore import QPoint
    return QPoint(round(float(xy[0])), round(float(xy[1])))


def test_b2378_con_cuerpos_o_calcomania_no_se_ofrecen(ventana):
    v = ventana
    p = v.ejecutar_comando(CATALOGO["calcomania"]())
    assert not v.visor.pide_plano
    p.cancelar()
    s = Sesion()
    assert llamar(s, "create_box", {"length": 8, "width": 8, "height": 8})["ok"]
    v.doc = s.doc
    v._actualizar()
    p = v.ejecutar_comando(CATALOGO["lienzo"]())
    assert not v.visor.pide_plano and not v.area.selector_plano.isVisible()
    p.cancelar()


def test_b2378_crear_boceto_sigue_eligiendo(ventana):
    v = ventana
    v.crear_boceto()
    _boton(v, "Superior").click()
    assert v.modo_boceto.activo
    v.modo_boceto.terminar()


def test_b2395_del_plano_elegido_solo_el_contorno(ventana, tmp_path):
    v = ventana
    png = tmp_path / "i.png"
    img = QImage(40, 20, QImage.Format_RGB32)
    img.fill(QColor("red"))
    img.save(str(png))
    p = v.ejecutar_comando(CATALOGO["lienzo"]())
    _boton(v, "Frontal").click()
    p.widgets["archivo"].setText(str(png))
    p._calcular_previa_ahora()
    assert [prim[0] for prim in v.visor._capas["seleccion"]] == ["lineas"]     # nada que tape la imagen
    p.cancelar()

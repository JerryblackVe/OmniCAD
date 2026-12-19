"""B-928: el cambio de tema no cruza al filtro Python del registro."""
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QMainWindow

from omnicad.ui import temas
from omnicad.ui.registro_uso import RegistroVentana


def test_b928_tema_no_inunda_el_filtro_y_lo_restaura(monkeypatch):
    app = QApplication.instance() or QApplication([])
    vistos, estilos = [], []

    class Ventana(QMainWindow):
        def event(self, evento):
            if evento.type() == QEvent.StyleChange:
                estilos.append(evento.type())
            return super().event(evento)

    class RegistroEspia(RegistroVentana):
        def eventFilter(self, obj, evento):
            vistos.append(evento.type())
            return super().eventFilter(obj, evento)

    ventana = Ventana()
    ventana.prefs = {"general/registro_uso": True}
    ventana.visor = SimpleNamespace()
    filtro = RegistroEspia(ventana)
    qss, paleta = app.styleSheet(), app.palette()
    nuevo = qss + "\nQLabel { margin: 3px; }"
    monkeypatch.setattr(temas, "qss_activo", lambda: nuevo)
    ventana.show()
    app.processEvents()
    filtro._iniciar()
    try:
        temas.aplicar_a_app(app)      # la 1.ª llamada crea el filtro de radios (un hijo nuevo de la app): se mide desde la 2.ª (B-1264)
        vistos.clear()
        estilos.clear()
        temas.aplicar_a_app(app)
        assert app.styleSheet() == nuevo
        assert estilos
        assert not vistos
        assert filtro.reloj.isActive()
        app.sendEvent(ventana, QEvent(QEvent.User))
        assert QEvent.User in vistos

        def fallar():
            raise RuntimeError("tema de prueba")

        monkeypatch.setattr(temas, "qss_activo", fallar)
        with pytest.raises(RuntimeError, match="tema de prueba"):
            temas.aplicar_a_app(app)
        vistos.clear()
        app.sendEvent(ventana, QEvent(QEvent.User))
        assert QEvent.User in vistos
    finally:
        filtro._detener()
        app.setPalette(paleta)
        app.setStyleSheet(qss)
        ventana.close()
        ventana.deleteLater()

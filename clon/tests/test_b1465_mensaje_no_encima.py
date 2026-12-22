# -*- coding: utf-8 -*-
"""B-1465: la tarjeta reserva el alto real de la frase (SetFixedSize no mira `heightForWidth`: en Windows la frase de Vaciado
quedaba 16 px corta y el renglón de mensaje encimaba el último campo). La superposición solo se ve con las letras de Windows
(captura en `evidencias/reportes_pc/2026-12-22_tanda4/`); acá se comprueba la reserva."""
import os
from types import SimpleNamespace


def test_b1465_la_tarjeta_reserva_el_alto_de_la_frase():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QWidget
    from omnicad.timeline.documento import Documento
    from omnicad.ui.comando import ContextoComando, PanelComando
    from omnicad.ui.comandos import CATALOGO
    from omnicad.ui.visor3d import Visor3D
    app = QApplication.instance() or QApplication([])
    ventana = SimpleNamespace(prefs={"interfaz/modo": "simple"}, width=lambda: 1280)      # la frase solo sale en modo simple
    visor = Visor3D()
    panel = PanelComando(CATALOGO["vaciado"](), ContextoComando(Documento(), ventana), visor)
    lienzo = QWidget()                  # como en la app: la tarjeta es hija del visor, no una ventana suelta
    lienzo.resize(1280, 800)
    panel.setParent(lienzo)
    lienzo.show()
    panel.show()
    app.processEvents()
    panel._reubicar_ahora()
    frase = panel.banner_simple
    assert frase.minimumHeight() == frase.heightForWidth(frase.width()) > 0
    # y la flecha queda pegada al texto aunque el panel sea más ancho que el renglón (antes se estiraba hasta 90 px)
    panel._mostrar("Elegí algo.", tipo="instruccion")
    lienzo.resize(1280, 800)
    panel.mensaje.setMaximumWidth(120)
    app.processEvents()
    assert panel.mensaje.x() - panel.icono_mensaje.x() < 30, (panel.icono_mensaje.geometry(), panel.mensaje.geometry())

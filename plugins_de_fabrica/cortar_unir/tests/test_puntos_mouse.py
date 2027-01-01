"""Elegir «Puntos» con el mouse en la tarjeta, con la vista previa a la vista."""
from omnicad import api
from omnicad.api import registro  # noqa: F401
from test_integracion import activo  # noqa: F401  (`activo`: el plugin instalado)


def test_p697_el_mouse_no_elige_vertices_que_solo_estan_en_la_previa(activo, monkeypatch, tmp_path):  # noqa: F811
    """Un vértice que nace en la previa no existe en la pieza (daba «La pieza cambió y no sé cuál era»); un punto de
    boceto sobre el corte sí se elige, igual que una esquina de la pieza."""
    from omnicad import sdk
    import numpy as np
    from PySide6.QtCore import QEvent, QPointF, QSettings, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from omnicad.ui.comandos import CATALOGO
    from omnicad.ui.comandos.plugins import crear_comando
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal

    assert QApplication.instance() or QApplication([])
    TIPO = "plugin_cortar_unir__cortar_unir_v1"
    monkeypatch.setitem(CATALOGO, TIPO, crear_comando(TIPO, sdk.COMANDOS_VISUALES[TIPO]))
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 120, "width": 60, "height": 40})["ok"]
    assert api.llamar(s, "sketch_from_spec", {"plane": "YZ", "entities": [{"type": "point", "at": [15, 20]}]})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        v.resize(1366, 768)
        v.show()
        QTest.qWait(300)
        v.visor.encuadrar()
        v.acciones[TIPO].trigger()
        QTest.qWait(300)
        panel = v.panel

        def esperar():      # la previa del plugin se calcula en un proceso aparte
            for _ in range(100):
                QTest.qWait(400)
                if "Calculando" not in panel.mensaje.text():
                    break

        panel.set_valor("corte", [{"ref": {"tipo": "plano", "id": "YZ"}, "tipo": "plano", "dibujo": []}])
        esperar()
        panel._activar(next(c for c in panel.campos if c.clave == "puntos"))
        esperar()

        def clic(punto):
            q = QPointF(v.visor.proyectar(np.array(punto, float)))
            for tipo, boton, apretados in ((QEvent.MouseMove, Qt.NoButton, Qt.NoButton),
                                           (QEvent.MouseButtonPress, Qt.LeftButton, Qt.LeftButton),
                                           (QEvent.MouseButtonRelease, Qt.LeftButton, Qt.NoButton)):
                QApplication.sendEvent(v.visor, QMouseEvent(tipo, q, q, boton, apretados, Qt.NoModifier))
            esperar()
            return [h["ref"]["tipo"] for h in panel.valores.get("puntos") or []]

        assert clic((0, 30, 40)) == []      # la esquina del corte: solo está en la previa
        assert panel.boton_ok.isEnabled()
        assert clic((0, 15, 20)) == ["punto_boceto"]
        assert panel.boton_ok.isEnabled()
        assert "vertice" in clic((60, 30, 40))      # una esquina de la pieza sigue eligiéndose
    finally:
        v.doc.modificado = False
        v.close()

# -*- coding: utf-8 -*-
"""B-2584: la tarjeta de Mover/copiar no corta sus filas en una ventana chica y nace sin tapar contra qué arrimar."""
from PySide6.QtCore import QPointF, QSettings
from PySide6.QtWidgets import QApplication, QWidget
from omnicad import api
from omnicad.ui.comando import hit_desde_ref
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def test_sin_barra_horizontal_a_1024_y_conoce_las_otras_piezas(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    for x in (0, 60):
        assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20, "x": x})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        v.resize(1024, 700)
        v.show()
        app.processEvents()
        p = v.ejecutar_comando(CATALOGO["mover_copiar"]())
        estado = v.doc.estado_final
        p.set_valor("cuerpos", [hit_desde_ref({"tipo": "cuerpo", "cuerpo": next(iter(estado.cuerpos))}, estado)])
        app.processEvents()
        assert p.desplazador.horizontalScrollBar().maximum() == 0
        assert len(p.comando.puntos_a_respetar(p.ctx, p.valores)) == 8
    finally:
        v.doc.modificado = False
        v.close()
        app.processEvents()


def test_las_otras_piezas_solo_desempatan(tmp_path):
    from omnicad.ui.superposiciones import AreaVisor

    class Area:
        arriba_izq = []
        _cuanto_tapa = staticmethod(AreaVisor._cuanto_tapa)
    tarjeta = QWidget()
    tarjeta.resize(100, 100)

    def cuadro(x0, x1):
        return [QPointF(x0, 10), QPointF(x1, 50)]

    class G:
        def left(self):
            return 0
    # la pieza que se mueve queda libre en los dos lados: gana el que además no tapa la otra
    assert AreaVisor._lado_sin_tapar(Area(), tarjeta, 500, 0, cuadro(250, 300), G(), otras=cuadro(520, 560)) == 8
    # la que se mueve manda: no se la tapa para liberar a la otra
    assert AreaVisor._lado_sin_tapar(Area(), tarjeta, 500, 0, cuadro(20, 60), G(), otras=cuadro(520, 560)) is None

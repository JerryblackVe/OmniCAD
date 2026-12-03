# -*- coding: utf-8 -*-
"""B-934: un plano de desfase entero adentro de una pieza (P-219: chico) se elige clicando su nombre en el lienzo."""
import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpPlano, OpPrimitiva
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="20", largo="20", alto="20", x="-10"))
    doc.agregar(OpPlano(doc.nuevo_id(), "Plano1", refs=[{"tipo": "plano", "id": "XY"}], distancia="10 mm"))
    v = VentanaPrincipal(doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1280, 800)
    v.show()
    QTest.qWait(100)
    v.visor.encuadrar()
    QTest.qWait(100)
    yield v
    if v.panel is not None:
        v.panel.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _sobre_el_nombre(visor, nombre):
    """Píxel en el medio del texto tal como lo pinta la capa de nombres."""
    capa = visor._nombres_planos
    capa.actualizar()                  # lo que hace cada cuadro; con QPA offscreen no hay cuadros
    x, y = dict(capa.etiquetas)[nombre]
    fm = capa.fontMetrics()
    return QPoint(x + 4 + fm.horizontalAdvance(nombre) // 2, y - 4 - fm.ascent() // 2)


def test_b934_clic_en_el_nombre_elige_el_plano_tapado(ventana):
    v = ventana
    panel = v.ejecutar_comando(CATALOGO["dividir_cuerpo"]())
    q = v.visor.proyectar((0, 10, 20))   # cara superior de la caja: el cuerpo
    QTest.mouseClick(v.visor, Qt.LeftButton, Qt.NoModifier, q.toPoint())
    QTest.qWait(80)

    # el plano entero queda adentro de la caja: en su centro el clic sigue dando la cara (B-445)
    centro = v.visor.proyectar((0, 10, 10)).toPoint()
    assert v.visor.elegir_entidad(centro, panel.activa.filtros)["tipo"] == "cara"

    donde = _sobre_el_nombre(v.visor, "Plano1")
    dibujo = v.visor.elegir_entidad(donde, panel.activa.filtros)["dibujo"]
    assert "lineas" in [prim[0] for prim in dibujo]     # el contorno se ve a través de la caja
    QTest.mouseClick(v.visor, Qt.LeftButton, Qt.NoModifier, donde)
    QTest.qWait(300)
    assert [h["ref"] for h in panel.valores["herramienta"]] == [{"tipo": "plano", "id": "op2"}]
    QTest.mouseClick(panel.boton_ok, Qt.LeftButton)
    QTest.qWait(100)
    assert len(v.doc.estado_final.cuerpos) == 2


def test_b934_sin_nombres_a_la_vista_manda_la_cara(ventana):
    v = ventana
    panel = v.ejecutar_comando(CATALOGO["dividir_cuerpo"]())
    QTest.mouseClick(v.visor, Qt.LeftButton, Qt.NoModifier, v.visor.proyectar((0, 10, 20)).toPoint())
    QTest.qWait(80)
    donde = _sobre_el_nombre(v.visor, "Plano1")
    v.visor.config.visibilidad["nombres_planos_construccion"] = False
    assert v.visor.elegir_entidad(donde, panel.activa.filtros)["tipo"] == "cara"


def test_b934_nombres_encimados_gana_el_mas_cercano(ventana):
    v = ventana
    v.doc.agregar(OpPlano(v.doc.nuevo_id(), "Plano2", refs=[{"tipo": "plano", "id": "XY"}], distancia="15 mm"))
    v._actualizar()
    v.visor.vista("arriba")            # desde arriba los dos nombres caen casi en el mismo lugar
    QTest.qWait(500)
    hit = v.visor.elegir_entidad(_sobre_el_nombre(v.visor, "Plano2"), {"plano"})
    assert hit["ref"] == {"tipo": "plano", "id": v.doc.operaciones[-1].id}

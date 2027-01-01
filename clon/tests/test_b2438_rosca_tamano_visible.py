# -*- coding: utf-8 -*-
"""B-2438: con Tamaño «Automático», «Detalle de rosca» dice el tamaño que de verdad se va a crear."""
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.api.herramientas_modificar import _refs
from omnicad.nucleo import aislado
from omnicad.nucleo.solidos_crear_roscas import _radio_cilindro
from omnicad.timeline.ops_solido import OpRosca
from omnicad.ui.comando import hits
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def _cara(v, cuerpo, radio):
    """La cara cilíndrica de ese radio, como la elige un clic."""
    refs, _ = _refs(v.sesion_de_prueba, "%CYLINDER", "cara", cuerpo)
    return next(h for h in hits(refs, v.doc.estado_final) if _radio_cilindro(h["forma"]) == pytest.approx(radio))


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_cylinder", {"radius": 10, "height": 30, "name": "eje"})["ok"]
    assert api.llamar(s, "create_cylinder", {"radius": 15, "height": 30, "x": 60,
                                             "name": "tubo"})["ok"]
    assert api.llamar(s, "create_hole", {"face": "%PLANE and >Z", "diameter": 18, "body": "tubo", "through_all": True, "points": [[60, 0, 30]]})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.sesion_de_prueba = s
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()
    aislado.cerrar_trabajador()


def _detalle(q):
    QTest.qWait(400)                                   # la tarjeta se refresca sola
    return q.widgets["info_rosca"].text()


@pytest.mark.parametrize("cuerpo,radio", [("eje", 10), ("tubo", 9)])   # un eje Ø20 y un agujero Ø18
def test_lo_que_dice_la_tarjeta_es_lo_que_se_crea_y_al_editar(ventana, cuerpo, radio):
    v = ventana
    cara = _cara(v, cuerpo, radio)
    q = v.ejecutar_comando(CATALOGO["rosca"]())
    assert "más cercano" in _detalle(q)
    q.set_valor("caras", [cara])
    dicho = _detalle(q)
    op = q.comando.construir(q.valores, q.ctx)
    v.doc.agregar(op)
    creada = v.doc.operaciones[-1].roscas[0]["designacion"]
    assert dicho.splitlines()[0] == f"Automático: {creada}"
    q.cancelar()
    v.editar_operacion(op.id)
    assert _detalle(v.panel) == dicho


def test_varias_caras_de_distinto_diametro_y_cambio_de_tipo(ventana):
    v = ventana
    q = v.ejecutar_comando(CATALOGO["rosca"]())
    q.set_valor("caras", [_cara(v, "eje", 10), _cara(v, "tubo", 15)])     # el agujero Ø18 da la misma del eje (B-2437)
    dicho = _detalle(q)
    assert dicho.startswith("Automático: M20x2.5, M30x3.5")
    q.set_valor("tipo_rosca", "trapezoidal")
    assert _detalle(q).startswith("Automático: Tr")


def test_editar_una_rosca_guardada_de_antes_dice_su_tamano_de_antes(ventana):
    v = ventana                # `version_tamano` 1: el automático no mira las filas sumadas después (Ø100 ≠ M100)
    assert api.llamar(v.sesion_de_prueba, "create_cylinder", {"radius": 50, "height": 30, "x": 300, "name": "g"})["ok"]
    refs, _ = _refs(v.sesion_de_prueba, "%CYLINDER", "cara", "g")
    op = OpRosca(v.doc.nuevo_id(), "Rosca1", caras=refs, version_tamano=1, modelada=False)
    v.doc.agregar(op)
    creada = v.doc.operaciones[-1].roscas[0]["designacion"]
    assert not creada.startswith("M100")
    v.editar_operacion(op.id)
    assert _detalle(v.panel).splitlines()[0] == f"Automático: {creada}"

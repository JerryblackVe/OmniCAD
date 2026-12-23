"""P-476: la regla de escala («10 mm») del visor sigue al zoom y existe solo en vista ortográfica."""
import math

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpPrimitiva
from omnicad.ui import formato
from omnicad.ui import visor3d as vis


@pytest.fixture
def visor(monkeypatch):
    monkeypatch.setenv("OMNICAD_SIN_ANIMACION", "1")
    app = QApplication.instance() or QApplication([])
    d = Documento()
    d.agregar(OpPrimitiva(d.nuevo_id(), forma="caja", ancho="40", largo="30", alto="20"))
    v = vis.Visor3D()
    v.resize(640, 480)
    v.show()
    v.set_modelo(d.estado_final)
    QTest.qWait(50)
    yield v
    v.close()
    v.deleteLater()
    app.processEvents()


def _regla(v):
    v._regla_escala.actualizar()           # lo que paintGL hace cada cuadro (el test corre sin contexto GL)
    return v._regla_escala


def test_en_perspectiva_no_hay_regla(visor):
    visor.set_ortografica(False)
    assert not _regla(visor).isVisible()


def test_en_ortografica_mide_un_largo_redondo_que_sigue_al_zoom(visor):
    visor.set_ortografica(True)
    r = _regla(visor)
    assert r.isVisible()
    mm1 = r.mm
    assert r.texto() == f"{mm1:g} mm"
    # largo 1-2-5 × 10^k y su ancho en píxeles coincide con la escala real del visor
    mantisa = mm1 / 10 ** math.floor(math.log10(mm1))
    assert round(mantisa, 6) in (1.0, 2.0, 5.0)
    assert abs(r.px - mm1 * visor.px_por_mm()) <= 1
    assert 55 <= r.px <= 275                       # entre ~½ y ~2.5 veces el ancho ideal
    visor.distancia /= 10                          # acerca 10 veces: la regla marca un largo 10 veces menor
    r = _regla(visor)
    assert r.mm == pytest.approx(mm1 / 10)
    assert abs(r.px - r.mm * visor.px_por_mm()) <= 1
    visor.set_ortografica(False)                   # vuelve a perspectiva: se va
    assert not _regla(visor).isVisible()


def test_b1912_sigue_la_unidad_del_documento(visor):
    visor.set_ortografica(True)
    try:
        for unidad, factor in (("in", 25.4), ("cm", 10.0), ("mm", 1.0)):
            formato.configurar_unidades(unidad)
            r = _regla(visor)
            largo = r.mm / factor
            assert r.texto() == f"{largo:g} {unidad}"
            assert round(largo / 10 ** math.floor(math.log10(largo)), 6) in (1.0, 2.0, 5.0)
            assert abs(r.px - r.mm * visor.px_por_mm()) <= 1
    finally:
        formato.configurar_unidades()

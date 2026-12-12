"""B-598: la previa de Extruir con «Unir» muestra solo la herramienta, en el color de la previa, sin la unión exacta
(con las 15 letras de LINCES tardaba 5,7 s); Aceptar hace la unión exacta, y si falla lo dice en un renglón del panel."""
import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from _calculo_aparte import esperar_barra
from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.timeline import operaciones as ops
from omnicad.timeline.operaciones import operacion_desde_dict
from omnicad.ui.comando import hit_desde_ref
from omnicad.ui.comandos.solido import Extruir
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def _caja_con_extrusion_unida():
    """Caja 10×10×10 y Extruir 5 mm un cuadrado de 2×2 sobre su cara de arriba, con Unir. Devuelve el documento sin
    ese paso, el paso y el id de la caja."""
    s = api.Sesion()
    for nombre, a in (("create_box", dict(length=10, width=10, height=10)),
                      ("create_sketch", dict(plane=">Z")),
                      ("draw_rectangle", dict(x1=-1, y1=-1, x2=1, y2=1)),
                      ("extrude", dict(sketch="Boceto1", distance=5, operation="join"))):
        assert api.llamar(s, nombre, a)["ok"]
    doc = s.doc
    op = operacion_desde_dict(doc.operaciones[-1].a_dict())
    doc.deshacer()
    return doc, op, next(iter(doc.estado_final.cuerpos))


def test_previa_de_unir_es_la_herramienta_y_aceptar_une_exacto():
    doc, op, caja = _caja_con_extrusion_unida()
    assert op.PREVIA_APROXIMADA
    previa, _ = doc.previsualizar(op, en_vivo=True, aproximada=True)
    nuevos = [c for c in previa.cuerpos if c not in doc.estado_final.cuerpos]
    assert len(nuevos) == 1                                   # la herramienta sola: el visor la pinta como previa
    assert geo.volumen(previa.cuerpos[nuevos[0]].forma) == pytest.approx(20)
    assert geo.volumen(previa.cuerpos[caja].forma) == pytest.approx(1000)
    assert doc._previa is None                                # Aceptar no reusa la forma solo visual
    assert doc.agregar(op).estado == "ok"
    final = doc.estado_final.cuerpos
    assert list(final) == [caja] and geo.es_valida(final[caja].forma)
    assert geo.volumen(final[caja].forma) == pytest.approx(1020)


def test_previa_exacta_y_otras_operaciones_no_cambian():
    doc, op, caja = _caja_con_extrusion_unida()
    previa, _ = doc.previsualizar(op, en_vivo=True)           # sin «aproximada» (agentes, prevuelo): la unión exacta
    assert list(previa.cuerpos) == [caja] and geo.volumen(previa.cuerpos[caja].forma) == pytest.approx(1020)
    op.p["operacion"] = "nuevo"
    assert not op.PREVIA_APROXIMADA


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    doc, _, caja = _caja_con_extrusion_unida()
    doc.deshacer()                                            # sin el boceto: se extruye la cara de arriba
    v = VentanaPrincipal(doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    app.processEvents()
    yield v, caja
    if v.panel is not None:
        v.panel.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def test_si_aceptar_no_puede_unir_lo_dice_en_un_renglon(ventana, monkeypatch):
    v, caja = ventana
    cuadros = []
    for tipo in ("critical", "warning", "information"):
        monkeypatch.setattr(QMessageBox, tipo, staticmethod(lambda *a: cuadros.append(a[1:])))
    forma = v.doc.estado_final.cuerpos[caja].forma
    arriba = max(refs.subformas(forma, "cara"), key=lambda c: refs.firma(c)["centro"][2])
    p = v.ejecutar_comando(Extruir())
    p._elegida(hit_desde_ref(refs.referencia(caja, arriba, forma), p.ctx.estado))
    p.set_valor("distancia", "5 mm")
    p.set_valor("operacion", "unir")
    p._t_previa.stop()
    p._calcular_previa()
    esperar_barra(v)
    antes, deshacer = v.doc.a_dict(), list(v.doc._deshacer)

    def no_une(a, b, operacion, *r, **k):
        raise geo.ErrorGeometria("No se pudo unir")
    monkeypatch.setattr(ops, "_unir_de_una", lambda *a: None)   # B-972: la base sola va por la unión pegada; acá, el camino de geo.booleano
    monkeypatch.setattr(geo, "booleano", no_une)
    QTest.mouseClick(p.boton_ok, Qt.LeftButton)
    esperar_barra(v)
    assert cuadros == []
    assert v.panel is p and p.isVisible()
    texto = p.mensaje.text()
    assert "No se pudo unir" in texto and "\n" not in texto and p.icono_mensaje.text() == "✖"
    assert v.doc.a_dict() == antes and v.doc._deshacer == deshacer

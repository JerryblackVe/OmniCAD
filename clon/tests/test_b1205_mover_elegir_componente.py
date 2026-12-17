"""B-1205: Mover/copiar › «Componentes»: la fila dice «Elegir componente», la opción tiene ícono y el navegador lo elige."""
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpPrimitiva
from omnicad.timeline.ops_ensamblar import OpComponente
from omnicad.ui.comando import ContextoComando, hit_desde_ref
from omnicad.ui.comandos.modificar import MoverCopiar
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ventana(tmp_path, app):
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20})["ok"]
    comp = OpComponente(s.doc.nuevo_id(), "Ensamble", cuerpos=list(s.doc.estado_final.cuerpos))
    s.doc.agregar(comp)
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1280, 800)
    v.show()
    app.processEvents()
    yield v, comp.id
    if v.panel is not None:
        v.panel.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def test_componentes_tiene_icono_y_pide_componente(ventana):
    v, _ = ventana
    campo = MoverCopiar().campos(ContextoComando(v.doc))[0]
    assert campo.opciones["componentes"] == ("Componentes", "componente")
    v.ejecutar_comando(MoverCopiar(), valores={"objeto": "componentes"})
    QTest.qWait(30)
    assert v.panel.filas_sel["cuerpos"].boton.text() == "Elegir componente"


def test_el_navegador_elige_el_componente_y_lo_quita(ventana):
    v, comp = ventana
    v.ejecutar_comando(MoverCopiar(), valores={"objeto": "componentes"})
    QTest.qWait(30)
    v.navegador.seleccionado.emit(comp)                 # lo que hace el clic en «Ensamble»
    QTest.qWait(30)
    assert len(v.panel.valores["cuerpos"]) == 1
    assert v.panel.filas_sel["cuerpos"].boton.text() == "Ensamble"
    v.navegador.seleccionado.emit(comp)
    QTest.qWait(30)
    assert v.panel.valores["cuerpos"] == []


def test_en_modo_cuerpos_el_componente_no_entra(ventana):
    v, comp = ventana
    v.ejecutar_comando(MoverCopiar(), valores={"objeto": "cuerpos"})
    QTest.qWait(30)
    v.navegador.seleccionado.emit(comp)
    assert v.panel.valores.get("cuerpos") in (None, [])


def test_componente_padre_sin_cuerpos_propios_mueve_la_familia_y_se_edita(app):
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="10", largo="10", alto="10"))
    padre = OpComponente(doc.nuevo_id(), "Padre", cuerpos=[])
    doc.agregar(padre)
    hijo = OpComponente(doc.nuevo_id(), "Hijo", cuerpos=["op1.c1"], padre=padre.id)
    doc.agregar(hijo)
    cmd, ctx = MoverCopiar(), ContextoComando(doc)
    v = {c.clave: (list(c.defecto) if isinstance(c.defecto, list) else c.defecto) for c in cmd.campos(ctx)}
    v.update(objeto="componentes", tipo="traslacion", dx="50 mm",
             cuerpos=[hit_desde_ref({"tipo": "componente", "componente": padre.id}, doc.estado_final)])
    assert v["cuerpos"][0]["dibujo"] and cmd._ids_objetivo(ctx, v) == ["op1.c1"]
    op = cmd.construir(v, ctx)
    assert op.p["componentes"] == [padre.id]
    doc.agregar(op)
    editado = cmd.desde_op(op, ContextoComando(doc, op=op))
    assert [h["ref"]["componente"] for h in editado["cuerpos"]] == [padre.id]


def test_tocar_un_cuerpo_en_la_vista_elige_su_componente(ventana):
    v, comp = ventana
    v.ejecutar_comando(MoverCopiar(), valores={"objeto": "componentes"})
    QTest.qWait(30)
    cuerpo = next(iter(v.panel.ctx.estado.cuerpos))
    v.panel._elegida(hit_desde_ref({"tipo": "cuerpo", "cuerpo": cuerpo}, v.panel.ctx.estado))
    assert [h["ref"] for h in v.panel.valores["cuerpos"]] == [{"tipo": "componente", "componente": comp}]

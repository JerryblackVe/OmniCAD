"""P-564 · «repetible» (SDK 1.86): subcampos de selección (una arista, un eje por fila, con su fila activa en la tarjeta) y
renombrar un parámetro reescribe las expresiones de las filas. Declaración, validación, la tarjeta como una persona y el
renombre en el documento."""
import numpy as np
import pytest
from PySide6.QtWidgets import QApplication, QPushButton, QToolButton

from omnicad import sdk
from omnicad.nucleo import referencias as refs
from omnicad.sdk import Accion
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import ErrorOperacion, Operacion, OpPrimitiva, TIPOS_OPERACION
from omnicad.ui.comando import ErrorComando, hit_desde_ref
from test_sdk_campos import _abrir, ventana  # noqa: F401  (fixture)

SUBS = [("arista", "Arista", "arista", {"defecto": None}),
        ("eje", "Eje", "eje", {"defecto": None, "opcional": True}),
        ("desfase", "Desfase", "longitud", {"defecto": "1 mm"})]
EXTRAS = {"campos": SUBS, "minimo": 0, "maximo": 3}
TIPO = "plugin_p564__cortes_v1"


class _Cortes(Operacion):
    TIPO = "plugin_p564__cortes_v1"
    ETIQUETA = "Cortes"
    PARAMS = {"filas": []}

    def dependencias(self):
        return super().dependencias() | sdk.dependencias_de([f[k] for f in self.p["filas"] for k in ("arista", "eje") if f[k]])

    def ejecutar(self, estado, ctx):
        filas = sdk.repetible_valido(self.p["filas"], EXTRAS)
        if not filas:
            raise ErrorOperacion("Sumá una fila")
        alto = 0.0
        for f in filas:
            sdk.resolver_seleccion(f["arista"], estado, "arista")          # lo que una arista borrada rompe, rompe acá
            alto += ctx.evaluar(f["desfase"])
        estado.nuevo_cuerpo(self.id, sdk.geo.caja(5, 5, alto))


def _caja():
    doc = Documento()
    doc.parametros.agregar("ancho", "5 mm")
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="20 mm", largo="20 mm", alto="20 mm"))
    return doc


def _ref_arista(doc, medio):
    forma = doc.estado_final.cuerpos["op1.c1"].forma
    sub = next(s for s in refs.subformas(forma, "arista") if np.allclose(refs.firma_arista(s)["medio"], medio, atol=1e-6))
    return refs.referencia("op1.c1", sub, forma)


@pytest.fixture
def cortes(monkeypatch):
    plugin = sdk.Plugin(2)
    plugin.operacion(_Cortes)
    plugin.comando(_Cortes, [("filas", "Cortes", "repetible", EXTRAS)], icono="caja", ayuda="Prueba.")
    monkeypatch.setitem(TIPOS_OPERACION, TIPO, _Cortes)
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, TIPO, sdk._validar_comandos(plugin)[TIPO])


def test_el_renombre_reescribe_las_filas_y_el_uso_las_cuenta(cortes):
    assert _Cortes.FILAS_EXPR == {"filas": ("desfase",)}
    doc = _caja()
    arista = _ref_arista(doc, (10, 0, 20))
    doc.agregar(_Cortes(doc.nuevo_id(), filas=[{"arista": arista, "eje": None, "desfase": "ancho * 2"},
                                                {"arista": arista, "eje": None, "desfase": "3 mm"}]))
    op = doc.operaciones[-1]
    assert "ancho * 2" in op.expresiones() and "ancho" in doc.parametros_usados()
    doc.renombrar_parametro("ancho", "base")
    op = doc.operaciones[-1]
    assert [f["desfase"] for f in op.p["filas"]] == ["base * 2", "3 mm"] and op.p["filas"][0]["arista"] == arista
    assert doc.estado_final.cuerpos[op.id + ".c1"] is not None          # y sigue calculando con el nombre nuevo


@pytest.mark.parametrize("sub, falta", [
    (("a", "A", "arista", {"defecto": "x"}), "defecto"),                                   # el defecto de una selección es None
    (("a", "A", "arista", {"defecto": None, "minimo": 1}), "defecto"),                      # sin extras de números
    (("a", "A", "cuerpo", {"defecto": None}), "el tipo es uno de"),                           # solo geometría, no cuerpos
    (("a", "A", "arista", {"defecto": None, "opcional": 1}), "defecto"),
])
def test_declaraciones_de_seleccion_que_se_rechazan(sub, falta):
    class Clase(Operacion):
        PARAMS = {"filas": []}
    with pytest.raises(ValueError, match=falta):
        sdk._validar_campo(Clase, ("filas", "Filas", "repetible", {"campos": [sub]}))


def test_una_accion_no_lleva_subcampos_de_seleccion():
    campos = (("filas", "Filas", "repetible", EXTRAS),)
    accion = Accion("A", None, campos, {"filas": []})
    accion.__name__ = "A"
    with pytest.raises(ValueError, match="solo en la tarjeta de una operación"):
        sdk._validar_campo(accion, campos[0])


def test_el_valor_de_una_seleccion_es_su_referencia_y_sin_elegir_solo_vale_si_es_opcional():
    ref = {"tipo": "arista", "cuerpo": "op1.c1", "firma": {"geom": "linea"}}
    fila = {"arista": ref, "eje": None, "desfase": "1 mm"}
    copia = sdk.repetible_valido([fila], EXTRAS)
    assert copia == [fila] and copia[0]["arista"] is not ref                     # una copia hasta adentro
    for mala, falta in (([{**fila, "arista": None}], "La fila 1: elegí una arista en «Arista»"),
                        ([fila, {**fila, "arista": "op1.c1/E3"}], "La fila 2: valor inválido en «Arista»"),
                        ([{**fila, "eje": {"x": 1}}], "valor inválido en «Eje»")):
        with pytest.raises(ValueError, match=falta):
            sdk.repetible_valido(mala, EXTRAS)
    assert "arista (arista: la referencia guardada, como la muestra get_timeline (obligatoria))" in sdk._nota_campo("repetible", EXTRAS)


def test_la_tarjeta_elige_una_arista_por_fila_la_resalta_y_acepta(ventana, monkeypatch, cortes):  # noqa: F811
    doc = ventana.doc
    doc.parametros.agregar("ancho", "5 mm")
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="20 mm", largo="20 mm", alto="20 mm"))
    QApplication.processEvents()
    panel = _abrir(ventana, monkeypatch, TIPO)
    campo = panel.widgets["filas"]
    mas = next(b for b in campo.findChildren(QPushButton) if b.text() == "＋ Agregar")
    mas.click()
    mas.click()
    QApplication.processEvents()
    botones = [b for b in campo.findChildren(QPushButton) if b.text().startswith("Elegir")]
    assert [b.text() for b in botones] == ["Elegir arista", "Elegir eje"] * 2 and panel.valores["filas"][0]["arista"] is None
    with pytest.raises(ErrorComando, match="La fila 1: elegí una arista"):     # sin elegir no se acepta
        panel.comando.construir(panel.valores, panel.ctx)
    # la segunda fila espera su arista: lo que se toca va ahí y no a otra fila
    botones[2].click()
    assert panel.activa is not None and panel.activa.destino is not None and botones[2].isChecked()
    ref = _ref_arista(doc, (10, 0, 20))
    panel._elegida(hit_desde_ref(ref, panel.ctx.estado))
    QApplication.processEvents()
    filas = panel.valores["filas"]
    assert filas[0]["arista"] is None and filas[1]["arista"] == ref and panel.activa is None
    botones = [b for b in campo.findChildren(QPushButton) if b.text() != "＋ Agregar"]
    assert botones[2].text().startswith("Arista") and not botones[2].isChecked()
    assert panel.comando.resaltes_extra(panel)                                         # se ve en la vista
    avisos = []
    monkeypatch.setattr(panel, "_avisar_plugins", lambda evento, **detalle: avisos.append(detalle))
    panel._cambiar("filas", panel.valores["filas"])
    assert avisos[-1]["valor"] == panel.valores["filas"]            # el evento lleva las filas, no una lista de None
    # tocar de nuevo el botón desactiva; el de un eje opcional se puede quitar
    botones[3].click()
    panel._elegida(hit_desde_ref(_ref_arista(doc, (0, 10, 20)), panel.ctx.estado))        # una arista recta sirve de eje
    assert panel.valores["filas"][1]["eje"]["tipo"] == "arista"
    quitar = [b for b in campo.findChildren(QToolButton) if b.toolTip() == "Quitar lo elegido" and not b.isHidden()]
    assert len(quitar) == 1
    quitar[0].click()
    assert panel.valores["filas"][1]["eje"] is None
    # quitar la fila cuando esperaba su arista no deja la selección apuntando a otra fila
    botones = [b for b in campo.findChildren(QPushButton) if b.text().startswith("Elegir arista")]
    botones[0].click()
    assert panel.activa is not None
    [b for b in campo.findChildren(QToolButton) if b.text() == "✕"][0].click()
    QApplication.processEvents()
    assert panel.activa is None and len(panel.valores["filas"]) == 1
    # la fila que queda (la segunda de antes) se acepta con su arista guardada
    panel.aceptar()
    QApplication.processEvents()
    op = doc.operaciones[-1]
    assert op.TIPO == TIPO and op.p["filas"][0]["arista"]["tipo"] == "arista" and op.dependencias() == {"op1"}
    assert doc.estado_final.cuerpos
    assert panel.comando.desde_op(op, panel.ctx)["filas"][0]["arista"] == op.p["filas"][0]["arista"]     # al editar vuelve lo elegido

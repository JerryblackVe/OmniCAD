"""B-2157: cuando el cuerpo cambia (deshacer, rehacer, editar, parámetro, marcador, borrar, cambiar de documento), el
resalte y la medida de lo elegido pasan al modelo nuevo, y lo que ya no existe se suelta."""
import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpPrimitiva
from omnicad.timeline.ops_modificar import OpVaciado
from omnicad.ui.comando import hit_desde_ref
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal

MACIZO, HUECO = "Volumen: 8000.000", "Volumen: 1844.000"


def _caja_vaciada():
    """Caja de 20 (su ancho es el parámetro «lado») y un Vaciado de 1 mm con la cara de arriba abierta."""
    doc = Documento()
    doc.parametros.agregar("lado", "20 mm")
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="lado", largo="20", alto="20"))
    cid, cuerpo = next(iter(doc.estado_final.cuerpos.items()))
    arriba = max(referencias.subformas(cuerpo.forma, "cara"), key=lambda s: sum(p[2] for p in geo.caja_envolvente(s)))
    doc.agregar(OpVaciado(doc.nuevo_id(), caras=[referencias.referencia(cid, arriba, cuerpo.forma)],
                          espesor_interior="1 mm"))
    return doc, cid


def _esperar():
    for _ in range(10):
        QApplication.processEvents()
        QTest.qWait(5)


@pytest.fixture
def escena(tmp_path):
    app = QApplication.instance() or QApplication([])
    doc, cid = _caja_vaciada()
    v = VentanaPrincipal(doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1280, 800)
    v.show()
    v.activateWindow()
    app.processEvents()
    v.seleccionar_cuerpos([cid])
    _esperar()
    yield v, cid
    if v.panel is not None:
        v.panel.cancelar()
    for p in v._pestanas:
        p.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _barra(v):
    return v.timeline.estado.toolTip()


def _triangulos(v, capa="preseleccion"):
    return sum(len(p[1]) for p in v.visor._capas.get(capa, []))


def _ctrl(v, tecla):
    v.visor.setFocus()
    QTest.keyClick(v.visor, tecla, Qt.ControlModifier)
    _esperar()


def _al_dia(v, cid, volumen):
    """La barra dice `volumen` y lo resaltado son los triángulos del cuerpo como está ahora."""
    assert volumen in _barra(v), _barra(v)
    actual = hit_desde_ref({"tipo": "cuerpo", "cuerpo": cid}, v.doc.estado_final)["dibujo"][0][1]
    assert _triangulos(v) == len(actual)


def _suelto(v):
    assert v.seleccion == [] and _triangulos(v) == 0
    assert "Volumen" not in _barra(v), _barra(v)


def test_deshacer_y_rehacer(escena):
    v, cid = escena
    _al_dia(v, cid, HUECO)
    _ctrl(v, Qt.Key_Z)
    _al_dia(v, cid, MACIZO)
    v.acciones["rehacer"].trigger()
    _esperar()
    _al_dia(v, cid, HUECO)


def test_boton_deshacer_hasta_que_el_cuerpo_no_existe(escena):
    v, cid = escena
    v.acciones["deshacer"].trigger()
    v.acciones["deshacer"].trigger()
    _esperar()
    assert not v.doc.estado_final.cuerpos
    _suelto(v)


def test_editar_un_paso(escena):
    v, cid = escena
    op = v.doc.operaciones[1].copia()
    op.p["espesor_interior"] = "2 mm"
    v._cambio_aparte(lambda: v.doc.reemplazar(op.id, op))
    _esperar()
    _al_dia(v, cid, f"Volumen: {8000 - 16 * 16 * 18:.3f}")


def test_cambiar_un_parametro(escena):
    v, cid = escena
    tabla = type(v.doc.parametros).desde_lista(v.doc.parametros.a_lista())
    tabla._params["lado"].expresion = "30 mm"
    v.doc.aplicar_parametros(tabla)
    _esperar()
    _al_dia(v, cid, f"Volumen: {30 * 20 * 20 - 28 * 18 * 19:.3f}")


def test_mover_el_marcador(escena):
    v, cid = escena
    v.timeline.marcador.emit(1)
    _esperar()
    _al_dia(v, cid, MACIZO)
    v.timeline.marcador.emit(0)
    _esperar()
    _suelto(v)


def test_borrar_un_paso(escena):
    v, cid = escena
    v.timeline.eliminar.emit(v.doc.operaciones[1].id)
    _esperar()
    _al_dia(v, cid, MACIZO)
    v.timeline.eliminar.emit(v.doc.operaciones[0].id)
    _esperar()
    _suelto(v)


def test_cambiar_de_documento(escena, monkeypatch):
    v, cid = escena
    doc = v.doc
    otro = Documento()
    otro.agregar(OpPrimitiva(otro.nuevo_id(), forma="caja", ancho="5", largo="5", alto="5"))
    pedidos, original = [], geo.volumen
    monkeypatch.setattr(geo, "volumen", lambda forma: pedidos.append(forma) or original(forma))
    v.abrir_en_pestana(otro)
    _esperar()
    assert pedidos == []                    # lo elegido en el otro documento no se busca ni se mide en este
    _suelto(v)                              # lo elegido era del otro documento
    doc.deshacer()                          # cambia mientras no está a la vista
    v.cambiar_pestana(0)
    _esperar()
    _al_dia(v, cid, MACIZO)


def _caras(forma, eje, valor):
    """La cara plana de `forma` que está entera en `eje` = `valor`."""
    def plana(s):
        a, b = geo.caja_envolvente(s)
        return abs(a[eje] - valor) < 1e-6 and abs(b[eje] - valor) < 1e-6
    return next(s for s in referencias.subformas(forma, "cara") if plana(s))


@pytest.mark.parametrize("eje,lugar,area", [(2, 0, "400.000"), (0, 1, None)])
def test_la_cara_queda_si_sigue_en_su_lugar_y_si_no_se_suelta(escena, eje, lugar, area):
    """El fondo sigue al deshacer el Vaciado; la pared de adentro no existe más y no puede saltar a la de enfrente."""
    v, cid = escena
    forma = v.doc.estado_final.cuerpos[cid].forma
    x0 = geo.caja_envolvente(forma)[0][eje]
    v.seleccionar_entidades([referencias.referencia(cid, _caras(forma, eje, x0 + lugar), forma)])
    _ctrl(v, Qt.Key_Z)
    if area is None:
        _suelto(v)
    else:
        assert [h["ref"]["tipo"] for h in v.seleccion] == ["cara"] and f"Área: {area}" in _barra(v), _barra(v)


def test_el_vertice_que_sigue_en_su_lugar_conserva_su_posicion(escena):
    v, cid = escena
    forma = v.doc.estado_final.cuerpos[cid].forma
    vertice = min(referencias.subformas(forma, "vertice"), key=lambda s: sum(geo.caja_envolvente(s)[0]))
    v.seleccionar_entidades([referencias.referencia(cid, vertice, forma)])
    antes = _barra(v)
    _ctrl(v, Qt.Key_Z)
    assert "Posición" in antes and _barra(v) == antes


def test_con_una_tarjeta_viva_lo_elegido_sigue_al_modelo_sin_pedir_previa(escena):
    v, cid = escena
    panel = v.ejecutar_comando(CATALOGO["medir"]())
    panel._elegida(hit_desde_ref({"tipo": "cuerpo", "cuerpo": cid}, panel.ctx.estado))
    _esperar()
    panel.comando.VIVA = True               # como las tarjetas de plugin que aplican al momento
    panel._mostrar("Mensaje de la tarjeta", aviso=True)
    v.timeline.marcador.emit(1)
    _esperar()
    assert MACIZO in _barra(v) and panel.mensaje.text() == "Mensaje de la tarjeta"
    assert v._estado_previa is None
    panel.comando.VIVA = False


def test_aceptar_no_rehace_la_tarjeta_que_se_esta_cerrando(escena, monkeypatch):
    v, cid = escena
    v.timeline.eliminar.emit(v.doc.operaciones[1].id)     # la caja maciza, para vaciarla desde la tarjeta
    _esperar()
    panel = v.ejecutar_comando(CATALOGO["vaciado"]())
    panel._elegida(hit_desde_ref({"tipo": "cuerpo", "cuerpo": cid}, panel.ctx.estado))
    _esperar()
    panel._calcular_previa()
    pedidas = []
    monkeypatch.setattr(panel, "_programar", lambda *a: pedidas.append(a))
    panel.aceptar()                          # el paso nuevo cambia el cuerpo elegido
    assert v.panel is None and len(v.doc.operaciones) == 2 and pedidas == []


def test_el_volumen_se_pide_una_vez_por_cambio_y_ninguna_si_no_cambia_la_forma(escena, monkeypatch):
    v, cid = escena
    pedidos, original = [], geo.volumen
    monkeypatch.setattr(geo, "volumen", lambda forma: pedidos.append(forma) or original(forma))
    v.doc.set_propiedad([cid], "nombre", "Vaso")             # avisa el cambio sin tocar la geometría
    _esperar()
    assert pedidos == []
    v.timeline.marcador.emit(1)
    _esperar()
    assert len(pedidos) == 1


def test_no_abre_el_navegador_ni_pisa_el_aviso(escena):
    v, cid = escena
    v.acciones["ver_navegador"].setChecked(False)
    v.navegador.hide()
    v.mensaje("Aviso que se está leyendo", 60000)
    v.timeline.marcador.emit(1)
    _esperar()
    assert not v.navegador.isVisible()
    assert _barra(v) == "Aviso que se está leyendo"
    v._t_mensaje.stop()
    v._actualizar()
    _al_dia(v, cid, MACIZO)


@pytest.mark.parametrize("clave,campo", [("medir", "a"), ("vaciado", "caras")])
def test_con_la_tarjeta_abierta_lo_elegido_sigue_al_modelo(escena, clave, campo):
    v, cid = escena
    panel = v.ejecutar_comando(CATALOGO[clave]())
    panel._elegida(hit_desde_ref({"tipo": "cuerpo", "cuerpo": cid}, panel.ctx.estado))
    _esperar()
    assert HUECO in _barra(v), _barra(v)
    v.timeline.marcador.emit(1)                              # la caja sin vaciar
    _esperar()
    assert v.panel is panel and MACIZO in _barra(v), _barra(v)
    assert _triangulos(v, "seleccion") == len(hit_desde_ref({"tipo": "cuerpo", "cuerpo": cid}, v.doc.estado_final)["dibujo"][0][1])
    v.timeline.marcador.emit(0)                              # el cuerpo elegido deja de existir
    _esperar()
    assert v.panel is panel and not panel.valores.get(campo)
    assert not v.visor._capas.get("seleccion") and "Volumen" not in _barra(v), _barra(v)


def test_borrar_el_paso_que_se_esta_editando_cierra_la_tarjeta(escena):
    v, cid = escena
    paso = v.doc.operaciones[1].id
    v.editar_operacion(paso)
    _esperar()
    assert v.panel is not None
    v.timeline.eliminar.emit(paso)
    _esperar()
    assert v.panel is None

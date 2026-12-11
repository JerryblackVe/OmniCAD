"""P-426 · Selectores y tarjetas avanzadas de plugins: «ampliar» (cadena tangente, tipo, radio, tamaño), lista, «rango»,
gris con motivo y ventana sobre aristas, con el ejemplo 17 de punta a punta (MCP/CLI y la tarjeta como una persona)."""
import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPointF, QSettings, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_sdk_ejemplos import _llamar, activar  # noqa: F401 — «activar» es la fixture

from omnicad import api, sdk
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.restricciones import Boceto
from omnicad.sdk_acciones import Accion, valores_de
from omnicad.timeline.operaciones import OpBoceto, Operacion

REDONDEO = "plugin_selectores__redondeo_v1"


def _redondeada(sesion=None):
    """Caja 40×30×10 con los 4 cantos verticales redondeados: el borde de arriba es UNA cadena tangente de 8 aristas."""
    sesion = sesion or api.Sesion()
    _llamar(sesion, "create_box", length="40 mm", width="30 mm", height="10 mm")
    verticales = _llamar(sesion, "find_edges", selector="|Z")["edges"]
    _llamar(sesion, "fillet", edges=[e["id"] for e in verticales], radius="5 mm")
    return sesion


def _cuerpo(estado):
    return next(iter(estado.cuerpos.values()))


def _arista_de_arriba(estado, largo=None):
    """La referencia de una arista de la cara superior (de `largo`, si se pide)."""
    c = _cuerpo(estado)
    zmax = np.ravel(geo.caja_envolvente(c.forma))[5]
    for a in refs.subformas(c.forma, "arista"):
        f = refs.firma_arista(a)
        if abs(f["medio"][2] - zmax) < 1e-6 and (largo is None or abs(f["largo"] - largo) < 1e-6):
            return refs.referencia(c.id, a, c.forma)
    raise AssertionError("no está la arista pedida")


def test_ampliar_por_cadena_tipo_radio_y_tamano():
    estado = _redondeada().doc.estado_final
    recta = _arista_de_arriba(estado, 30)
    cadena = sdk.ampliar_seleccion(recta, estado, "cadena")
    assert len(cadena) == 8 and cadena[0] == recta
    assert len(sdk.resolver_seleccion(cadena, estado, "aristas")) == 8
    assert len(sdk.ampliar_seleccion(recta, estado, "tamaño")) == 4        # las dos de 30 de arriba y las dos de abajo
    arco = sdk.ampliar_seleccion(_arista_de_arriba(estado, 2.5 * np.pi), estado, "radio")
    assert len(arco) == 8                                                  # los 4 arcos de arriba y los 4 de abajo
    assert len(sdk.ampliar_seleccion(recta, estado, "radio")) == 1        # una recta no tiene radio
    tipos = {refs.firma_arista(e.forma)["geom"] for e in
             sdk.resolver_seleccion(sdk.ampliar_seleccion(recta, estado, "tipo"), estado, "aristas")}
    assert tipos == {"linea"}
    c = _cuerpo(estado)
    lateral = next(f for f in refs.subformas(c.forma, "cara") if refs.firma_cara(f)["geom"] == "cilindro")
    caras = sdk.ampliar_seleccion(refs.referencia(c.id, lateral, c.forma), estado, "cadena")
    assert len(caras) == 8 and len(sdk.resolver_seleccion(caras, estado, "caras")) == 8


def test_una_referencia_de_la_vista_previa_se_rearma_sobre_el_modelo():
    """B-1112: un clic en la previa trae la firma de la previa (acá, empalmes de 3 mm contra los de 5 mm del modelo):
    rearmada, la referencia es la que el modelo mismo daría para esa arista y la tarjeta ya no pide volver a elegir."""
    modelo = _redondeada().doc.estado_final
    otra = api.Sesion()
    _llamar(otra, "create_box", length="40 mm", width="30 mm", height="10 mm")
    _llamar(otra, "fillet", edges=[e["id"] for e in _llamar(otra, "find_edges", selector="|Z")["edges"]], radius="3 mm")
    previa = _arista_de_arriba(otra.doc.estado_final, 24)
    assert previa["firma"]["largo"] != _arista_de_arriba(modelo, 30)["firma"]["largo"]
    rearmada = sdk.rearmar_referencia(previa, modelo)
    assert rearmada != previa
    sub = sdk.resolver_seleccion([rearmada], modelo, "aristas")[0].forma
    assert rearmada == refs.referencia(_cuerpo(modelo).id, sub, _cuerpo(modelo).forma)
    assert sdk.rearmar_referencia({"tipo": "arista", "cuerpo": "no_existe"}, modelo) == {"tipo": "arista", "cuerpo": "no_existe"}
def test_el_error_de_un_paso_marca_su_campo_en_la_tarjeta(ventana):
    """B-1114: «Ninguna arista tiene ese largo» pinta el rango como inválido, no solo el renglón del mensaje."""
    panel = _abrir(ventana)
    _clic(ventana, _medio_del_borde(ventana))
    panel.widgets["filtrar"].setChecked(True)
    rango = panel.widgets["largo"]
    rango.numero_a.setValue(200)
    rango.numero_b.setValue(300)
    panel._calcular_previa_ahora(en_ventana=True)
    QApplication.processEvents()
    assert "Ninguna arista" in panel.mensaje.text()
    assert "background" in rango.styleSheet() and panel._seleccion_invalida is rango
    rango.numero_a.setValue(0)
    rango.numero_b.setValue(100)
    panel._calcular_previa_ahora(en_ventana=True)
    QApplication.processEvents()
    assert rango.styleSheet() == ""                       # con un rango que sirve, el campo vuelve a su color


def test_ampliar_una_cadena_de_curvas_de_boceto():
    boceto = Boceto()
    a = boceto.agregar_linea((0, 0), (10, 0))
    sesion = api.Sesion()
    sesion.doc.agregar(OpBoceto(sesion.doc.nuevo_id(), "Boceto1", boceto=boceto))
    sola = {"tipo": "curva_boceto", "boceto": sesion.doc.operaciones[-1].id, "curva": a}
    assert sdk.ampliar_seleccion(sola, sesion.doc.estado_final, "cadena") == [sola]


@pytest.mark.parametrize("extras, falta", [
    ({"ampliar": "cadena"}, "selección de varios"),
    ({"lista": True}, "selección de varios"),
])
def test_declaracion_de_selector_en_un_campo_de_uno(extras, falta):
    with pytest.raises(ValueError, match=falta):
        sdk._validar_campo(_Falsa, ("una", "Una", "arista", extras))


@pytest.mark.parametrize("campo, falta", [
    (("varias", "V", "aristas", {"ampliar": "color"}), "«ampliar» es"),
    (("perfiles", "P", "perfiles", {"ampliar": "radio"}), "«ampliar» es"),
    (("varias", "V", "aristas", {"habilitado_si": {"si": True}}), "va con «motivo»"),
    (("varias", "V", "aristas", {"motivo": "porque sí"}), "va con «motivo»"),
    (("tramo", "T", "rango", {"minimo": 0, "maximo": 4}), "no coincide"),      # el defecto [0, 9] se sale
    (("tramo", "T", "rango"), "no coincide"),
])
def test_declaraciones_que_se_rechazan(campo, falta):
    with pytest.raises(ValueError, match=falta):
        sdk._validar_campo(_Falsa, campo, (("si", "Sí", "casilla"),))


class _Falsa(Operacion):
    PARAMS = {"una": None, "varias": [], "perfiles": [], "tramo": [0, 9], "si": False}


def test_rango_y_gris_en_una_accion():
    campos = (("si", "Filtrar", "casilla"),
              ("tramo", "Largo", "rango", {"minimo": 0, "maximo": 50, "habilitado_si": {"si": True},
                                           "motivo": "marcá «Filtrar»"}))
    accion = Accion("A", None, campos, {"si": False, "tramo": [0, 50]})
    accion.__name__ = "A"
    for i, c in enumerate(campos):
        sdk._validar_campo(accion, c, campos[:i])
    assert sdk.motivos_deshabilitado(campos, {"si": False}) == {"tramo": "marcá «Filtrar»"}
    assert sdk.motivos_deshabilitado(campos, {"si": True}) == {}
    estado = api.Sesion().doc.estado_final
    assert valores_de(accion, {"si": True, "tramo": [5, 10]}, estado)["tramo"] == [5, 10]
    for pedido, falta in (({"tramo": [5, 10]}, "deshabilitado"), ({"si": True, "tramo": [10, 5]}, "Valor inválido"),
                          ({"si": True, "tramo": [0, 99]}, "Valor inválido"), ({"si": True, "tramo": [1.5, 2]}, "Valor")):
        with pytest.raises(api.errores.ErrorAPI, match=falta):
            valores_de(accion, pedido, estado)


def _redondear(sesion, **params):
    return api.llamar(sesion, "run_operation", {"type": REDONDEO, "params": params})


def test_el_ejemplo_por_mcp_y_cli(activar, tmp_path):  # noqa: F811
    activar("17_selectores")
    sesion = _redondeada()
    antes = geo.volumen(_cuerpo(sesion.doc.estado_final).forma)
    borde = {"edges": "nearest:[0, 15, 10]", "expand": "chain"}
    r = _redondear(sesion, aristas=borde, radio="1 mm", largo=[0, 100])
    assert r["ok"], r
    op = sesion.doc.operaciones[-1]
    assert len(op.p["aristas"]) == 8 and op.p["largo"] == [0, 100]      # un rango no se toma como referencias
    assert geo.volumen(_cuerpo(sesion.doc.estado_final).forma) < antes
    ruta = str(tmp_path / "r.omnicad")
    _llamar(sesion, "save_document", path=ruta)
    otra = api.Sesion()
    _llamar(otra, "open_document", path=ruta)
    assert otra.doc.resultado(op.id).estado == "ok"
    ficha = _llamar(otra, "describe_operation", type=REDONDEO)
    texto = str(ficha)
    assert '"expand": "chain"' in texto.replace('\\\\"', '"').replace('\\"', '"') and "marcá «Filtrar por largo»" in texto
    mal = _redondear(_redondeada(), aristas={"edges": "nearest:[0, 15, 10]", "expand": "color"})
    assert not mal["ok"] and mal["error_kind"] == "INVALID_ARGUMENTS", mal
    nada = _redondear(_redondeada(), aristas=borde, filtrar=True, largo=[200, 300])
    assert not nada["ok"] and "Ninguna arista" in nada["mensaje"], nada


# ---------------------------------------------------------------- la tarjeta, como una persona
@pytest.fixture
def ventana(activar, monkeypatch, tmp_path):  # noqa: F811
    from omnicad.ui.comandos import CATALOGO, POR_TIPO, registrar
    from omnicad.ui.comandos.plugins import crear_comando
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal

    app = QApplication.instance() or QApplication([])
    activar("17_selectores")
    clase = crear_comando(REDONDEO, sdk.COMANDOS_VISUALES[REDONDEO])
    monkeypatch.setitem(CATALOGO, REDONDEO, clase)
    monkeypatch.setitem(POR_TIPO, REDONDEO, clase)
    registrar(clase)
    doc = _redondeada().doc
    v = VentanaPrincipal(doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1500, 900)
    v.show()
    app.processEvents()
    v.visor.vista("arriba")
    QTest.qWait(10)
    yield v
    if v.panel is not None:
        v.panel.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _abrir(v):
    from omnicad.ui.comandos import CATALOGO

    panel = v.ejecutar_comando(CATALOGO[REDONDEO]())
    QApplication.processEvents()
    return panel


def _clic(v, punto):
    QTest.mouseClick(v.visor, Qt.LeftButton, Qt.NoModifier, v.visor.proyectar(np.array(punto, float)).toPoint())
    QApplication.processEvents()


def _medio_del_borde(v):
    caja = np.ravel(geo.caja_envolvente(_cuerpo(v.doc.estado_final).forma))
    return ((caja[0] + caja[3]) / 2, caja[4], caja[5])     # el medio de la arista recta de arriba, del lado +Y


def test_un_clic_toma_la_cadena_la_lista_la_muestra_y_el_rango_esta_en_gris(ventana):
    v, pasos = ventana, len(ventana.doc.operaciones)
    panel = _abrir(v)
    assert not panel.boton_ok.isEnabled() and "arista" in panel.mensaje.text()     # sin elegir: gris con motivo
    _clic(v, _medio_del_borde(v))
    assert len(panel.valores["aristas"]) == 8
    assert panel.filas_sel["aristas"].tabla.rowCount() == 8
    _clic(v, _medio_del_borde(v))                          # otro clic en algo elegido saca la cadena entera
    assert panel.valores["aristas"] == []
    _clic(v, _medio_del_borde(v))
    rango = panel.widgets["largo"]                         # plegado en «Más opciones»: se arma al abrirla
    assert not rango.isEnabled() and rango.toolTip() == "No disponible: marcá «Filtrar por largo»"
    panel.widgets["filtrar"].setChecked(True)
    QApplication.processEvents()
    assert rango.isEnabled()
    rango.numero_b.setValue(100)
    panel.widgets["filtrar"].setChecked(False)
    QApplication.processEvents()
    assert not rango.isEnabled()
    sdk.resolver_seleccion([h["ref"] for h in panel.valores["aristas"]], panel.ctx.estado, "aristas")  # no de la previa
    panel.aceptar()
    QApplication.processEvents()
    assert v.panel is None and len(v.doc.operaciones) == pasos + 1, panel.mensaje.text()
    op = v.doc.operaciones[-1]
    assert v.doc.resultado(op.id).estado == "ok" and len(op.p["aristas"]) == 8 and op.p["largo"] == [0, 100]
    v.editar_operacion(op.id)
    QApplication.processEvents()
    assert len(v.panel.valores["aristas"]) == 8
    v.panel.cancelar()
    QApplication.processEvents()
    v.acciones["deshacer"].trigger()      # un solo paso: se va el redondeo entero
    QApplication.processEvents()
    assert len(v.doc.operaciones) == pasos


def test_arrastrar_una_ventana_toma_las_aristas(ventana):
    v = ventana
    panel = _abrir(v)
    assert v.visor.ventana_en_comando
    _arrastrar(v, QPointF(20, 20), QPointF(v.visor.width() - 20, v.visor.height() - 20))
    total = len(refs.subformas(_cuerpo(v.doc.estado_final).forma, "arista"))
    assert len(panel.valores["aristas"]) == total          # la ventana entera: todas las aristas, no el cuerpo


def _arrastrar(v, desde, hasta):
    for tipo, donde, boton, apretados in ((QEvent.MouseButtonPress, desde, Qt.LeftButton, Qt.LeftButton),
                                          (QEvent.MouseMove, hasta, Qt.NoButton, Qt.LeftButton),
                                          (QEvent.MouseButtonRelease, hasta, Qt.LeftButton, Qt.NoButton)):
        QApplication.sendEvent(v.visor, QMouseEvent(tipo, donde, v.visor.mapToGlobal(donde), boton, apretados,
                                                    Qt.NoModifier))
    QApplication.processEvents()


def test_la_ventana_que_cruza_toma_la_arista_cortada_al_medio(ventana):
    v = ventana
    panel = _abrir(v)
    medio = v.visor.proyectar(np.array(_medio_del_borde(v), float))
    _arrastrar(v, medio + QPointF(15, 15), medio - QPointF(15, 15))     # de derecha a izquierda: «cruza»
    assert any(np.allclose(h["ref"]["firma"]["medio"], _medio_del_borde(v)) for h in panel.valores["aristas"])


def test_ventana_sobre_caras_planas_y_vertices(ventana):
    v = ventana
    panel = _abrir(v)
    ancho, alto = v.visor.width(), v.visor.height()
    todo = np.array([[0, 0], [ancho, 0], [ancho, alto], [0, alto]], float)
    hits = v._subformas_en_region({"cara_plana", "vertice"}, todo, False, panel.ctx.estado)
    assert sorted(h["tipo"] for h in hits) == ["cara"] * 6 + ["vertice"] * 16      # las 4 curvas no entran


def test_un_campo_que_queda_gris_no_recibe_clics(ventana):
    panel = _abrir(ventana)
    campo = panel._por_clave["circulos"]
    campo.motivo_si = lambda valores: "x" if valores["filtrar"] else None
    panel._activar(campo)
    panel.widgets["filtrar"].setChecked(True)
    QApplication.processEvents()
    assert panel.activa is not campo and not panel.widgets["circulos"].isEnabled()

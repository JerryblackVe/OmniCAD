"""P-431: los dibujos que deja un plugin (`plugin.mostrar`) se quitan solos si el diseño cambia."""
from omnicad import sdk, sdk_vista
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpPrimitiva


def _doc():
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="20 mm", largo="20 mm", alto="10 mm"))
    return doc


def _poner(doc, nombre="plugin_x__marca"):
    sdk_vista.poner_capa(doc, nombre, [sdk.Polilinea([(0, 0, 0), (10, 0, 0)])])


def test_la_capa_sigue_si_el_diseno_no_cambia():
    doc = _doc()
    _poner(doc)
    doc.agregar_comentario("una nota no es el diseño")
    doc.fijar_unidades(longitud="cm")
    assert list(sdk_vista.capas(doc)) == ["plugin_x__marca"]


def test_la_capa_se_quita_sola_al_agregar_un_paso():
    doc = _doc()
    _poner(doc)
    _poner(doc, "plugin_x__otra")
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="5 mm", largo="5 mm", alto="5 mm"))
    assert sdk_vista.capas(doc) == {}


def test_deshacer_tambien_la_quita_y_la_que_se_pone_despues_queda():
    doc = _doc()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="5 mm", largo="5 mm", alto="5 mm"))
    _poner(doc)
    doc.deshacer()
    assert sdk_vista.capas(doc) == {}
    _poner(doc)                                    # puesta con el diseño de ahora: se queda
    assert list(sdk_vista.capas(doc)) == ["plugin_x__marca"]


def test_quitar_capas_cuenta_solo_las_vigentes():
    doc = _doc()
    _poner(doc)
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="5 mm", largo="5 mm", alto="5 mm"))
    _poner(doc, "plugin_x__nueva")
    assert sdk_vista.quitar_capas(doc) == 1

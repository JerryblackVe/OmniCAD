"""P-447 · Macros: grabás pasos del timeline y quedan como un botón propio (herramienta plugin_macros__<nombre>), con las
medidas como campos editables. Es un solo paso de deshacer y, si algo falla, no queda nada."""
import json

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QInputDialog

from omnicad import api, sdk, sdk_macros
from omnicad.api.sesion import Sesion
from omnicad.timeline.documento import Documento
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def datos(tmp_path, monkeypatch):
    """Carpeta de datos propia (macros.json) y el plugin interno limpio antes y después."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    yield tmp_path
    from omnicad import sdk_recarga
    from omnicad.ui.comandos import CATALOGO, POR_TIPO
    sdk_recarga._quitar(sdk_macros.ID)
    for registro in (CATALOGO, POR_TIPO):                            # lo que la ventana registró para el botón
        for clave in [c for c in registro if c.startswith(f"plugin_{sdk_macros.ID}__")]:
            del registro[clave]


def _ok(sesion, nombre, **args):
    r = api.llamar(sesion, nombre, args)
    assert r["ok"], r
    return r["result"]


def _volumen(sesion):
    return sum(c["volume"] for c in _ok(sesion, "get_scene_info")["bodies"])


def _grabar_caja(sesion):
    """Una caja 20×10×5 hecha con boceto + extrusión, grabada como la macro «caja»."""
    _ok(sesion, "record_macro", action="start")
    _ok(sesion, "create_sketch", plane="XY")
    _ok(sesion, "draw_rectangle", x1=0, y1=0, x2=20, y2=10)
    _ok(sesion, "extrude", sketch=sesion.doc.operaciones[-1].id, distance="5 mm")
    return _ok(sesion, "record_macro", action="stop", name="caja", title="Caja de prueba")


def test_grabar_guardar_y_correr(datos):
    sesion = Sesion()
    hecho = _grabar_caja(sesion)
    macro = hecho["macro"]
    assert macro["tool"] == "plugin_macros__caja" and macro["steps"] == 2
    assert any(c["label"].startswith("Extrusión") and c["default"] == "5 mm" for c in macro["fields"]), macro["fields"]
    assert sdk_macros.ruta().exists() and "plugin_macros__caja" in api.registro._CATALOGO
    assert _volumen(sesion) == pytest.approx(1000.0)
    # La macro se corre en un diseño nuevo: mismos pasos, ids nuevos, un solo deshacer.
    otro = Sesion()
    _ok(otro, "run_macro", name="caja")
    assert _volumen(otro) == pytest.approx(1000.0)
    assert len(otro.doc._deshacer) == 1
    _ok(otro, "undo")
    assert otro.doc.operaciones == []


def test_cambiar_una_medida_al_correr(datos):
    _grabar_caja(Sesion())
    otro = Sesion()
    campo = next(c for c in _ok(otro, "manage_macros", action="get", name="caja")["fields"]
                 if c["label"].startswith("Extrusión"))
    _ok(otro, "plugin_macros__caja", values={campo["key"]: "8 mm"})
    assert _volumen(otro) == pytest.approx(1600.0)


def test_una_macro_de_primitivas_tiene_campos_editables(datos):
    """B-1165: las medidas de una caja o un cilindro (primitivas) también son campos; antes la macro salía sin ninguno."""
    sesion = Sesion()
    _ok(sesion, "record_macro", action="start")
    _ok(sesion, "create_box", length=50, width=50, height=50)
    _ok(sesion, "create_cylinder", radius=15, height=30, x=100)
    macro = _ok(sesion, "record_macro", action="stop", name="pieza", title="Pieza")["macro"]
    etiquetas = {c["label"]: c for c in macro["fields"]}
    assert {"Caja: ancho", "Caja: largo", "Caja: alto", "Cilindro: radio", "Cilindro: alto"} <= set(etiquetas), etiquetas
    assert etiquetas["Caja: ancho"]["default"] == "50.0"
    otro = Sesion()
    _ok(otro, "run_macro", name="pieza", values={etiquetas["Caja: alto"]["key"]: "10", etiquetas["Cilindro: radio"]["key"]: "5"})
    caja = 50 * 50 * 10
    cilindro = 3.141592653589793 * 5 ** 2 * 30
    assert _volumen(otro) == pytest.approx(caja + cilindro, rel=1e-3)


def _grabar(sesion, nombre, hacer):
    _ok(sesion, "record_macro", action="start")
    hacer()
    return _ok(sesion, "record_macro", action="stop", name=nombre, title=nombre)["macro"]


def _cuerpos(sesion):
    return [c["id"] for c in _ok(sesion, "get_scene_info")["bodies"]]


def test_macro_de_patron_ofrece_cantidad_y_distancia(datos):
    """B-1168: un Patrón rectangular ofrece su cantidad y su distancia (no el ángulo ni el giro de otras formas)."""
    sesion = Sesion()

    def hacer():
        _ok(sesion, "create_box", length=10, width=10, height=10)
        _ok(sesion, "rectangular_pattern", bodies=_cuerpos(sesion), x_count=3, x_spacing="20 mm")
    campos = {c["label"]: c for c in _grabar(sesion, "fila", hacer)["fields"]}
    assert {"Patrón: cantidad", "Patrón: distancia"} <= set(campos) and not any("ángulo" in k for k in campos), campos
    assert str(campos["Patrón: cantidad"]["default"]) == "3"
    otro = Sesion()
    _ok(otro, "run_macro", name="fila", values={campos["Patrón: cantidad"]["key"]: "5", campos["Patrón: distancia"]["key"]: "30 mm"})
    assert len(_cuerpos(otro)) == 5 and _volumen(otro) == pytest.approx(5 * 1000.0)


def test_macro_de_multitransformar_ofrece_las_medidas_de_cada_transformacion(datos):
    sesion = Sesion()

    def hacer():
        _ok(sesion, "create_box", length=10, width=10, height=10)
        _ok(sesion, "multi_transform", bodies=_cuerpos(sesion), transforms=[
            {"type": "rectangular", "count": 2, "spacing": "20 mm", "axis": "x"},
            {"type": "scale", "factor": "0.5", "count": 2}])
    campos = {c["label"]: c for c in _grabar(sesion, "multi", hacer)["fields"]}
    esperadas = {"Multitransformación: transformación 1: cantidad", "Multitransformación: transformación 1: distancia",
                 "Multitransformación: transformación 2: factor", "Multitransformación: transformación 2: cantidad"}
    assert esperadas <= set(campos), campos
    iguales = Sesion()
    _ok(iguales, "run_macro", name="multi")
    otro = Sesion()
    _ok(otro, "run_macro", name="multi", values={campos["Multitransformación: transformación 1: cantidad"]["key"]: "3",
                                                 campos["Multitransformación: transformación 2: cantidad"]["key"]: "3"})
    assert len(_cuerpos(iguales)) == 4 and len(_cuerpos(otro)) == 9


def test_macro_de_eje_ofrece_diametro_y_largo_de_cada_tramo(datos):
    sesion = Sesion()
    macro = _grabar(sesion, "eje", lambda: _ok(sesion, "create_shaft", segments=[
        {"diameter": 20, "length": 30}, {"diameter": 10, "length": 15}]))
    campos = {c["label"]: c for c in macro["fields"]}
    assert {"Eje escalonado: tramo 1: diámetro", "Eje escalonado: tramo 1: largo",
            "Eje escalonado: tramo 2: diámetro", "Eje escalonado: tramo 2: largo"} <= set(campos), campos
    otro = Sesion()
    _ok(otro, "run_macro", name="eje")
    normal = _volumen(otro)
    largo2 = campos["Eje escalonado: tramo 2: largo"]["key"]
    corto = Sesion()
    _ok(corto, "run_macro", name="eje", values={largo2: "30 mm"})
    assert _volumen(corto) == pytest.approx(normal + 3.141592653589793 * 5 ** 2 * 15, rel=1e-3)


def test_chapa_y_restriccion_ya_ofrecen_sus_medidas(datos):
    """B-1168: la chapa (`_OpChapa`) y la restricción de ensamble heredan `claves_modelo` y ya salían como campos."""
    from types import SimpleNamespace

    from omnicad.timeline.operaciones import clase_operacion
    for tipo, esperado in (("pestana", "distancia"), ("plegar", "angulo"), ("restriccion", "desfase")):
        op = clase_operacion(tipo)("p1")
        macro = sdk_macros.desde_pasos(SimpleNamespace(operaciones=[op]), ["p1"], "x")
        assert esperado in {c["param"] for c in macro["campos"]}, (tipo, macro["campos"])


def test_dos_cajas_se_distinguen_por_su_paso(datos):
    sesion = Sesion()
    _ok(sesion, "record_macro", action="start")
    _ok(sesion, "create_box", length=10, width=10, height=10)
    _ok(sesion, "create_box", length=20, width=20, height=20, x=50)
    campos = _ok(sesion, "record_macro", action="stop", name="dos", title="Dos")["macro"]["fields"]
    etiquetas = [c["label"] for c in campos]
    assert len(set(etiquetas)) == len(etiquetas) and "Caja: ancho (paso 2)" in etiquetas, etiquetas


def test_editar_el_valor_de_fabrica_y_borrar(datos):
    sesion = Sesion()
    _grabar_caja(sesion)
    campo = next(c for c in _ok(sesion, "manage_macros", action="get", name="caja")["fields"]
                 if c["label"].startswith("Extrusión"))
    editada = _ok(sesion, "manage_macros", action="edit", name="caja", title="Caja alta", values={campo["key"]: "20 mm"})
    assert editada["title"] == "Caja alta"
    otro = Sesion()
    _ok(otro, "run_macro", name="caja")
    assert _volumen(otro) == pytest.approx(4000.0)
    _ok(sesion, "manage_macros", action="delete", name="caja")
    assert _ok(sesion, "manage_macros", action="list")["macros"] == []
    assert "plugin_macros__caja" not in api.registro._CATALOGO
    assert not api.llamar(sesion, "run_macro", {"name": "caja"})["ok"]


def test_macro_desde_pasos_existentes(datos):
    sesion = Sesion()
    _ok(sesion, "create_sketch", plane="XY")
    _ok(sesion, "draw_rectangle", x1=0, y1=0, x2=4, y2=4)
    _ok(sesion, "extrude", sketch=sesion.doc.operaciones[-1].id, distance="2 mm")
    ids = [o.id for o in sesion.doc.operaciones]
    _ok(sesion, "record_macro", action="from_steps", name="cubito", steps=ids)
    otro = Sesion()
    _ok(otro, "run_macro", name="cubito")
    assert _volumen(otro) == pytest.approx(32.0)


def test_si_un_paso_falla_no_queda_nada(datos):
    sesion = Sesion()
    _grabar_caja(sesion)
    campo = next(c for c in _ok(sesion, "manage_macros", action="get", name="caja")["fields"]
                 if c["label"].startswith("Extrusión"))
    otro = Sesion()
    r = api.llamar(otro, "run_macro", {"name": "caja", "values": {campo["key"]: "perro"}})
    assert not r["ok"] and "perro" in r["mensaje"], r
    assert otro.doc.operaciones == []


def test_errores_claros(datos):
    sesion = Sesion()
    assert not api.llamar(sesion, "record_macro", {"action": "stop", "name": "x"})["ok"]          # no se grababa
    assert not api.llamar(sesion, "record_macro", {"action": "from_steps", "name": "Mal Nombre", "steps": ["op1"]})["ok"]
    assert not api.llamar(sesion, "record_macro", {"action": "from_steps", "name": "vacia"})["ok"]
    _ok(sesion, "record_macro", action="start")
    assert not api.llamar(sesion, "record_macro", {"action": "stop", "name": "vacia"})["ok"]     # nada que grabar
    _ok(sesion, "record_macro", action="cancel")
    assert not sdk_macros.grabando(sesion.doc)


def test_el_archivo_de_macros_es_de_otro(datos):
    """Un macros.json roto o con basura no tira la app: lo inválido se ignora."""
    sdk_macros.ruta().parent.mkdir(parents=True, exist_ok=True)
    sdk_macros.ruta().write_text("{no es json", encoding="utf-8")
    assert sdk_macros.leer() == {}
    malo = {"version": 1, "macros": {"a": {"titulo": "x", "pasos": [{"tipo": "extrusion", "id": "op1", "params": {}}]},
                                     "B_Mal": {}, "c": 5}}
    sdk_macros.ruta().write_text(json.dumps(malo), encoding="utf-8")
    assert list(sdk_macros.leer()) == ["a"]
    assert sdk_macros.activas() == {sdk_macros.ID: sdk_macros.leer()}


def test_versiones(datos):
    assert tuple(map(int, sdk.VERSION_SDK.split("."))) >= (1, 36)      # las macros se agregaron en el SDK 1.36


def test_nombre_libre():
    assert sdk_macros.nombre_libre("Caja ancha", {}) == "caja_ancha"
    assert sdk_macros.nombre_libre("Caja ancha", {"caja_ancha": 1}) == "caja_ancha_2"
    assert sdk_macros.nombre_libre("¡Ñandú 3D!", {}) == "nandu_3d"
    assert sdk_macros.nombre_libre("123", {}) == "m_123"
    assert sdk_macros.nombre_libre("???", {}) == "macro"
    assert sdk._id_valido(sdk_macros.nombre_libre("x" * 90, {}))


# ---------------------------------------------------------------- el botón, en la ventana
@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(Documento(), prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1100, 750)
    v.show()
    app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()


def test_grabar_con_el_boton_y_correr_el_boton_nuevo(datos, ventana, monkeypatch):
    sesion = Sesion(ventana.doc)
    boton = ventana.acciones["macro_grabar"]
    boton.trigger()                                                  # empieza a grabar
    assert boton.text() == "Parar macro" and sdk_macros.grabando(ventana.doc)
    assert "Parar" in boton.iconText()                            # el botón de la cinta muestra iconText, no text
    _ok(sesion, "create_sketch", plane="XY")
    _ok(sesion, "draw_rectangle", x1=0, y1=0, x2=20, y2=10)
    _ok(sesion, "extrude", sketch=ventana.doc.operaciones[-1].id, distance="5 mm")
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("Caja ancha", True)))
    boton.trigger()                                                  # termina y pide el nombre
    QApplication.processEvents()
    assert boton.text() == "Grabar macro" and not sdk_macros.grabando(ventana.doc)
    nuevo = ventana.acciones["plugin_macros__caja_ancha"]            # el botón propio ya está en la ventana
    assert nuevo.property("titulo") == "Caja ancha"
    ventana._deshacer(), ventana._deshacer(), ventana._deshacer()
    QApplication.processEvents()
    assert _volumen(sesion) == 0
    nuevo.trigger()                                                  # abre su tarjeta
    QApplication.processEvents()
    panel = ventana.panel
    assert panel is not None
    panel.aceptar()
    QApplication.processEvents()
    assert _volumen(Sesion(ventana.doc)) == pytest.approx(1000.0)


def test_terminar_sin_pasos_no_guarda(datos, ventana):
    boton = ventana.acciones["macro_grabar"]
    boton.trigger()
    boton.trigger()
    assert boton.text() == "Grabar macro" and not sdk_macros.grabando(ventana.doc) and sdk_macros.leer() == {}


def test_el_rotulo_sigue_al_documento_activo(datos, ventana):
    boton = ventana.acciones["macro_grabar"]
    boton.trigger()                                                  # el documento 0 graba
    _ok(Sesion(ventana.doc), "create_box", length=10, width=10, height=10)
    assert boton.text() == "Parar macro"
    ventana.abrir_en_pestana(Documento())                            # otra pestaña: ahí no se graba
    QApplication.processEvents()
    assert boton.text() == "Grabar macro" and "Grabar" in boton.iconText()
    ventana.cambiar_pestana(0)                                       # y al volver sigue grabando
    QApplication.processEvents()
    assert boton.text() == "Parar macro" and sdk_macros.grabando(ventana.doc)
    sdk_macros.cancelar(ventana.doc)


def test_si_falla_la_recarga_el_mensaje_dice_que_quedo_guardada(datos, ventana, monkeypatch):
    avisos = []
    monkeypatch.setattr(ventana, "mensaje", lambda texto, *a, **k: avisos.append(texto))
    monkeypatch.setattr(ventana, "recargar_plugin", lambda nombre: (_ for _ in ()).throw(ValueError("no carga")))
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("Cubo", True)))
    boton = ventana.acciones["macro_grabar"]
    boton.trigger()
    _ok(Sesion(ventana.doc), "create_box", length=10, width=10, height=10)
    boton.trigger()
    assert "cubo" in sdk_macros.leer()                               # se guardó
    assert any("quedó guardada" in a for a in avisos) and not any("No se pudo guardar" in a for a in avisos)
    assert boton.text() == "Grabar macro"


def test_parar_macro_sin_nombre_avisa_y_no_cierra(datos, ventana, monkeypatch):
    """B-1164: con el nombre vacío el cuadro vuelve a preguntar diciendo que falta; la grabación sigue hasta guardarla."""
    preguntas, respuestas = [], iter([("", True), ("   ", True), ("Cubo", True)])

    def pedir(_padre, _titulo, pregunta, *a, **k):
        preguntas.append(pregunta)
        return next(respuestas)

    monkeypatch.setattr(QInputDialog, "getText", staticmethod(pedir))
    boton = ventana.acciones["macro_grabar"]
    boton.trigger()
    _ok(Sesion(ventana.doc), "create_box", length=10, width=10, height=10)
    boton.trigger()
    assert len(preguntas) == 3 and "Falta el nombre" not in preguntas[0]
    assert all("Falta el nombre" in p for p in preguntas[1:]) and all(len(p.splitlines()) == 1 for p in preguntas)
    assert "cubo" in sdk_macros.leer() and boton.text() == "Grabar macro"


def test_cancelar_el_nombre_sigue_grabando_y_lo_dice(datos, ventana, monkeypatch):
    avisos = []
    monkeypatch.setattr(ventana, "mensaje", lambda texto, *a, **k: avisos.append(texto))
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("", False)))
    boton = ventana.acciones["macro_grabar"]
    boton.trigger()
    _ok(Sesion(ventana.doc), "create_box", length=10, width=10, height=10)
    boton.trigger()
    assert sdk_macros.grabando(ventana.doc) and boton.text() == "Parar macro" and sdk_macros.leer() == {}
    assert any("Sigue grabando" in a for a in avisos)
    sdk_macros.cancelar(ventana.doc)

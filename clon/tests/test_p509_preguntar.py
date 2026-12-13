"""P-509 · SDK 1.48: `sdk.preguntar` (sí/no y elegir una opción desde un plugin) y la herramienta
`answer_plugin_questions`. Ejemplo: plugins_prueba/preguntar."""
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from omnicad import api, sdk  # noqa: E402
from omnicad.nucleo import geometria as geo  # noqa: E402
from omnicad.timeline.documento import Documento  # noqa: E402
from omnicad.ui.comandos import CATALOGO  # noqa: E402
from omnicad.ui.comandos.plugins import crear_comando  # noqa: E402
from omnicad.ui.preferencias import Preferencias  # noqa: E402
from omnicad.ui.ventana import VentanaPrincipal  # noqa: E402
import test_sdk_ejemplos  # noqa: E402

activar = test_sdk_ejemplos.activar
CARPETA = str(Path(__file__).parent / "plugins_prueba" / "preguntar")
CAJA = "plugin_preguntar__caja"
HAY_UNO = "Ya hay 1 cuerpo(s). ¿Agrego otra caja?"


def _lado(sesion, indice=-1):
    """El lado del cubo (mm) de un cuerpo del diseño, medido por su volumen (sirve una sesión o la ventana: las dos tienen `doc`)."""
    return round(geo.volumen(list(sesion.doc.estado_final.cuerpos.values())[indice].forma) ** (1 / 3))


# ---------------------------------------------------------------- los argumentos
@pytest.mark.parametrize("texto,opciones,defecto", [
    ("", ["Sí", "No"], None),                      # sin texto
    ("x" * 201, ["Sí", "No"], None),               # texto largo
    ("¿Seguro?", ["Sí"], None),                    # una sola opción
    ("¿Seguro?", list("abcdefg"), None),           # siete opciones
    ("¿Seguro?", ["Sí", "Sí"], None),              # repetidas
    ("¿Seguro?", ["Sí", ""], None),                # opción vacía
    ("¿Seguro?", ["Sí", "No"], "Quizás"),          # el valor por defecto no es una opción
    ("¿Seguro?", "Sí/No", None),                   # las opciones no son una lista
])
def test_argumentos_invalidos(texto, opciones, defecto):
    with pytest.raises(ValueError, match="preguntar"):
        sdk.preguntar(api.Sesion(), texto, opciones, defecto)


def test_sin_persona_ni_valor_por_defecto_falla_diciendo_que_se_pregunto():
    r = None
    try:
        sdk.preguntar(api.Sesion(), "¿Borro todo?", ["Sí", "No"])
    except api.ErrorAPI as e:
        r = e
    assert r is not None and r.error_kind == "NEEDS_ANSWER" and "¿Borro todo?" in str(r)


def test_sin_persona_usa_el_defecto_y_lo_anota_en_los_avisos():
    sesion = api.Sesion()
    assert sdk.preguntar(sesion, "¿Sigo?", ["Sí", "No"], defecto="No") == "No"
    assert sesion.avisos == ["Pregunta sin persona: «¿Sigo?» → «No» (por defecto)"]


def test_la_respuesta_del_agente_gana_al_defecto_y_se_comprueba():
    sesion = api.Sesion()
    assert api.llamar(sesion, "answer_plugin_questions", {"answers": {"¿Sigo?": "Sí"}})["ok"]
    assert sdk.preguntar(sesion, "¿Sigo?", ["Sí", "No"], defecto="No") == "Sí" and not sesion.avisos
    api.llamar(sesion, "answer_plugin_questions", {"answers": {"¿Sigo?": "Tal vez"}})
    with pytest.raises(api.ErrorAPI, match="no es una de"):
        sdk.preguntar(sesion, "¿Sigo?", ["Sí", "No"])
    assert api.llamar(sesion, "answer_plugin_questions", {})["result"] == {"answers": {}}      # sin answers, las borra
    assert not sesion.respuestas_plugins
    assert not api.llamar(sesion, "answer_plugin_questions", {"answers": {"a": 3}})["ok"]


def test_la_sesion_con_ventana_pregunta_a_la_ventana():
    sesion = api.Sesion()
    vistas = []
    sesion.preguntar_al_usuario = lambda texto, opciones, defecto: vistas.append((texto, opciones, defecto)) or "No"
    assert sdk.preguntar(sesion, "  ¿Sigo?  ", ("Sí", "No"), "Sí") == "No"
    assert vistas == [("¿Sigo?", ["Sí", "No"], "Sí")]


# ---------------------------------------------------------------- por la API, con el plugin aislado
def test_sin_persona_la_caja_usa_los_valores_por_defecto(activar):
    activar(CARPETA)
    sesion = api.Sesion()
    r = api.llamar(sesion, CAJA, {})
    assert r["ok"], r
    assert r["result"]["result"] == {"hecho": True, "size": "Mediana"} and _lado(sesion) == 20
    assert any("¿Qué tamaño de caja?" in a for a in sesion.avisos)
    r = api.llamar(sesion, CAJA, {})                                    # ahora hay un cuerpo: confirma primero («Sí» de fábrica)
    assert r["ok"] and len(sesion.doc.estado_final.cuerpos) == 2


def test_el_agente_contesta_y_el_plugin_obedece(activar):
    activar(CARPETA)
    sesion = api.Sesion()
    api.llamar(sesion, "answer_plugin_questions", {"answers": {"¿Qué tamaño de caja?": "Grande", HAY_UNO: "No"}})
    assert api.llamar(sesion, CAJA, {})["result"]["result"]["size"] == "Grande" and _lado(sesion) == 40
    r = api.llamar(sesion, CAJA, {})                                    # contestó «No»: el diseño no cambia
    assert r["result"]["result"] == {"hecho": False} and len(sesion.doc.estado_final.cuerpos) == 1


def test_una_pregunta_del_plugin_con_texto_largo_falla_sin_romper_nada(activar):
    activar(CARPETA)
    sesion = api.Sesion()
    api.llamar(sesion, "answer_plugin_questions", {"answers": {"¿Qué tamaño de caja?": "Enorme"}})
    r = api.llamar(sesion, CAJA, {})
    assert not r["ok"] and "no es una de" in r["mensaje"] and not sesion.doc.operaciones


# ---------------------------------------------------------------- la ventana
@pytest.fixture
def ventana(activar, monkeypatch, tmp_path):
    activar(CARPETA)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "datos"))
    monkeypatch.setenv("OMNICAD_PREAJUSTES", str(tmp_path / "preajustes.json"))
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", str(tmp_path / "p.ini"))
    for tipo, declaracion in sdk.COMANDOS_VISUALES.items():
        monkeypatch.setitem(CATALOGO, tipo, crear_comando(tipo, declaracion))
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(Documento(), prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1100, 750)
    v.show()
    app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()


def _contestar(monkeypatch, eleccion):
    """Cambia el cuadro modal por un clic: `eleccion` es el texto del botón, o None para cerrarlo sin elegir."""
    vistos = []

    def exec_(caja):
        vistos.append((caja.text(), [b.text() for b in caja.buttons()]))
        if eleccion is not None:
            next(b for b in caja.buttons() if b.text() == eleccion).click()
        return 0
    monkeypatch.setattr(QMessageBox, "exec", exec_)
    return vistos


def test_el_cuadro_tiene_un_boton_por_opcion_y_devuelve_el_elegido(ventana, monkeypatch):
    vistos = _contestar(monkeypatch, "Grande")
    assert ventana.preguntar_plugin("¿Qué tamaño?", ["Chica", "Mediana", "Grande"], "Mediana") == "Grande"
    assert vistos == [("¿Qué tamaño?", ["Chica", "Mediana", "Grande"])]


def test_cerrar_el_cuadro_sin_elegir_devuelve_none(ventana, monkeypatch):
    _contestar(monkeypatch, None)
    assert ventana.preguntar_plugin("¿Sigo?", ["Sí", "No"], "Sí") is None


def test_la_tarjeta_del_plugin_pregunta_en_la_ventana_y_hace_lo_elegido(ventana, monkeypatch):
    vistos = _contestar(monkeypatch, "Grande")
    panel = ventana.ejecutar_comando(CATALOGO[CAJA]())
    QApplication.processEvents()
    panel.aceptar()
    QApplication.processEvents()
    assert [v[0] for v in vistos] == ["¿Qué tamaño de caja?"]
    assert len(ventana.doc.estado_final.cuerpos) == 1 and _lado(ventana) == 40
    _contestar(monkeypatch, "No")                                       # ahora confirma primero, y «No» no agrega nada
    ventana.ejecutar_comando(CATALOGO[CAJA]()).aceptar()
    QApplication.processEvents()
    assert len(ventana.doc.estado_final.cuerpos) == 1

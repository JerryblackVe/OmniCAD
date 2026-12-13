"""P-527 · SDK 1.46: extra `oculto` (campo que nunca se dibuja pero vive en la receta) y `mover` de un asa propia que
escribe también «texto» y «celdas». Ejemplo: plugins_prueba/campo_oculto."""
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad import api, sdk  # noqa: E402
from omnicad.sdk_acciones import Accion  # noqa: E402
from omnicad.nucleo import geometria as geo  # noqa: E402
from test_manipuladores import _arrastrar, _manip  # noqa: E402
from test_sdk_asas import _previa  # noqa: E402
from test_sdk_vista import _llamar, instalar  # noqa: E402, F401

EJEMPLO = Path(__file__).parent / "plugins_prueba" / "campo_oculto"
TIPO = "plugin_oculto__losas_v1"


@pytest.fixture
def cargado(instalar):  # noqa: F811
    instalar(True, EJEMPLO, "oculto")
    return sdk.COMANDOS_VISUALES[TIPO]


# ---------------------------------------------------------------- la declaración
def _clase():
    class Op(sdk.Operacion):
        TIPO, ETIQUETA, ICONO = "plugin_x__op_v1", "X", "x"
        PARAMS = {"a": "1 mm", "t": "", "f": ""}
        EXPRESIONES = ("a",)
    return Op


@pytest.mark.parametrize("campo", [
    ("t", "T", "texto", {"oculto": 1}),                                   # no es True
    ("t", "T", "texto", {"oculto": True, "visible_si": {"t": "x"}}),      # ya es siempre invisible
    ("f", "F", "archivo", {"oculto": True}),                              # hay que elegirlo
    ("a", "A", "calculado", {"oculto": True, "calcular": lambda v, c: ""}),
])
def test_oculto_que_no_vale(campo):
    with pytest.raises(ValueError, match="oculto"):
        sdk._validar_campo(_clase(), campo, anteriores=(("t", "T", "texto"),))


def test_oculto_solo_en_un_comando():
    accion = Accion("X", lambda s: None, (), {"t": ""})
    accion.__name__ = "x"
    with pytest.raises(ValueError, match="oculto"):
        sdk._validar_campo(accion, ("t", "T", "texto", {"oculto": True}))
    assert sdk._validar_campo(_clase(), ("t", "T", "texto", {"oculto": True})) == "t"


# ---------------------------------------------------------------- lo que escribe mover
def _campos():
    return (("lado", "L", "longitud"), ("celdas", "C", "celdas", {"columnas": 3, "filas": 2}), ("marca", "M", "texto"),
            ("n", "N", "entero"), ("o", "O", "opciones", {"opciones": {"a": "A"}}))


def test_mover_escribe_texto_y_celdas_validados():
    def escribe(**x):
        return sdk.escrituras_de_asa(sdk.AsaPropia((0, 0, 0), mover=lambda m, v: x), "lado", 5.0, {}, _campos())

    assert escribe(marca="hola", celdas=[(1, 1), [0, 0], [1, 1]], n=2.4) == {
        "marca": "hola", "celdas": [[0, 0], [1, 1]], "n": 2}                    # ordenadas, sin repetir
    for malo in ({"marca": 3}, {"celdas": [[3, 0]]}, {"celdas": "x"}, {"o": "a"}, {"nada": 1}):
        with pytest.raises(ValueError):
            escribe(**malo)


# ---------------------------------------------------------------- el ejemplo, por la API
def test_el_ejemplo_por_la_api(cargado):
    sesion = api.Sesion()
    campos = cargado[1]
    assert sdk._campos_activos(campos, {"lado": 1, "celdas": [], "marca": ""}) == {"lado", "celdas", "marca"}
    notas = _llamar(sesion, "describe_operation", type=TIPO)
    assert "oculto en la tarjeta" in str(notas)
    escritos = _llamar(sesion, "drag_plugin_handle", operation=TIPO, field="lado", measure=[58])["writes"]
    assert escritos == {"lado": "58 mm", "marca": "3 losas", "celdas": [[0, 0], [1, 0], [2, 0]]}
    _llamar(sesion, "run_operation", type=TIPO, params={"lado": "20 mm", **{k: v for k, v in escritos.items()
                                                                           if k != "lado"}})
    assert len(sesion.doc.estado_final.cuerpos) == 3
    assert all(geo.es_valida(c.forma) for c in sesion.doc.estado_final.cuerpos.values())
    assert geo.volumen(next(iter(sesion.doc.estado_final.cuerpos.values())).forma) == pytest.approx(20 * 20 * 5)


# ---------------------------------------------------------------- la ventana
@pytest.fixture
def ventana(instalar, monkeypatch, tmp_path):  # noqa: F811
    from omnicad.ui import dialogo_plugins
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "datos"))
    monkeypatch.setenv("OMNICAD_PREAJUSTES", str(tmp_path / "preajustes.json"))
    monkeypatch.setattr(dialogo_plugins, "QSettings",
                        lambda *_: QSettings(str(tmp_path / "d.ini"), QSettings.IniFormat))
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1300, 900)
    v.show()
    instalar(False, EJEMPLO, "oculto")
    monkeypatch.setattr(dialogo_plugins.DialogoPlugins, "exec", lambda dlg: sdk.guardar_autorizados(["oculto"]) or 1)
    v.gestionar_plugins()
    QTest.qWait(200)
    v.visor.vista("iso")
    QTest.qWait(50)
    yield v
    v.doc.modificado = False
    v.close()
    app.processEvents()


def test_la_tarjeta_no_dibuja_los_ocultos_y_el_asa_los_escribe(ventana):
    v = ventana
    v.acciones[TIPO].trigger()
    QTest.qWait(50)
    panel = v.panel
    _previa(panel)
    assert panel.widgets["lado"].isVisible()
    for oculto in ("celdas", "marca"):                                    # viven en la tarjeta, pero nadie los ve
        assert oculto in panel.valores and not (panel.widgets.get(oculto) and panel.widgets[oculto].isVisible())
    g = panel.manipuladores
    desde = _manip(panel, "propia:lado")._donde(g)[2]
    hacia = tuple(float(x) for x in desde)
    hacia = (hacia[0] + 40, hacia[1], hacia[2])
    s, ok = g.pantalla([desde, hacia])
    assert ok.all()
    _arrastrar(v.visor, s[0], s[1])
    QApplication.processEvents()
    n = int(panel.valores["marca"].split()[0])
    assert panel.valores["celdas"] == [[i, 0] for i in range(n)]          # la rejilla oculta también se escribió
    assert not panel.widgets["celdas"].isVisible()
    _previa(panel)
    panel.aceptar()
    QApplication.processEvents()
    paso = v.doc.operaciones[-1]
    assert paso.p["marca"] == f"{n} losas" and paso.p["celdas"] == [[i, 0] for i in range(n)]
    assert len(v.doc.estado_final.cuerpos) == n
    v.acciones["deshacer"].trigger()
    QApplication.processEvents()
    assert not v.doc.operaciones

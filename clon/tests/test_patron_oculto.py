# -*- coding: utf-8 -*-
"""P-570: «Patrón» (rectangular, trayectoria, puntos y Multitransformación) ya no se ofrece: lo reemplaza Patrones PRO de
fábrica. La operación y las herramientas MCP/CLI siguen: los documentos viejos tienen que abrir."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QAction  # noqa: E402
from PySide6.QtWidgets import QApplication, QToolButton  # noqa: E402

from omnicad import api, sdk, sdk_fabrica  # noqa: E402
from omnicad.api import cinta_personal as cp  # noqa: E402
from omnicad.ui import busqueda_comandos  # noqa: E402
from omnicad.ui.cinta import Cinta  # noqa: E402
from omnicad.ui.cinta_datos import SOLIDO, SUPERFICIE  # noqa: E402

PLUGIN = "plugin_patrones_pro__patron_v1"


class _Acciones(dict):
    def __missing__(self, clave):
        self[clave] = QAction(clave.replace("_", " ").capitalize())
        self[clave].setProperty("clave", clave)
        return self[clave]


def _claves(items):
    for it in items:
        if isinstance(it, tuple) and it and it[0] == "sub":
            yield from _claves(it[2])
        elif isinstance(it, tuple) and len(it) > 2 and isinstance(it[2], str):
            yield it[2]


def _cinta(monkeypatch, con_plugin):
    QApplication.instance() or QApplication([])
    acciones = _Acciones()
    if con_plugin:
        monkeypatch.setattr(sdk, "UBICACIONES", {PLUGIN: ("SÓLIDO/CREAR", ())})
        monkeypatch.setattr(sdk_fabrica, "instalada_es_de_fabrica", lambda nombre: True)     # B-1332: figura instalado tal cual
        accion = QAction("Patrones PRO")
        accion.setProperty("clave", PLUGIN)
        acciones[PLUGIN] = accion
    else:
        monkeypatch.setattr(sdk, "UBICACIONES", {})
    return Cinta(acciones)


def _rapidos_crear(cinta):
    grupo = next(g for t, g in cinta._paginas if t == "SÓLIDO")
    return [c for tt, r, _i in cinta._efectivos("SÓLIDO", grupo) if tt == "CREAR" for c in r]


def test_la_cinta_de_solido_no_ofrece_patron_y_el_plugin_ocupa_su_lugar(monkeypatch):
    sin = _cinta(monkeypatch, False)
    assert _rapidos_crear(sin) == ["extruir", "revolucion", "agujero", "boceto"]
    con = _cinta(monkeypatch, True)
    assert _rapidos_crear(con) == ["extruir", "revolucion", "agujero", PLUGIN, "boceto"]
    todo = set(_claves([i for _t, _r, items in con._efectivos("SÓLIDO", SOLIDO) for i in items]))
    assert not todo & cp.OCULTOS_DE_FABRICA and PLUGIN in todo        # el menú lo trae una sola vez, sin submenú «Patrón»
    botones = [b.defaultAction().property("clave") for b in con.findChildren(QToolButton, "boton_cinta")]
    assert botones.count(PLUGIN) == 1


def test_lo_oculto_no_se_ofrece_en_buscador_ni_en_la_lista_de_la_cinta():
    acciones = {c: QAction(c) for c in (*cp.OCULTOS_DE_FABRICA, "extruir")}
    assert [c for c, _n in busqueda_comandos.comandos_disponibles(acciones)] == ["extruir"]
    assert cp.leer('{"SÓLIDO/CREAR": ["patron_ruta", "extruir"]}') == {"SÓLIDO/CREAR": ["extruir"]}
    assert not any(cp.existe(c) for c in cp.OCULTOS_DE_FABRICA)
    r = api.llamar(api.Sesion(), "list_tool_catalog", {})
    assert r["ok"] and not {f["tool"] for f in r["result"]["tools"]} & cp.OCULTOS_DE_FABRICA


def test_un_documento_viejo_con_patron_y_multitransformacion_sigue_abriendo(tmp_path):
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10, "name": "Caja"})["ok"]
    assert api.llamar(s, "rectangular_pattern", {"bodies": ["Caja"], "x_count": 3, "x_spacing": "20 mm"})["ok"]
    r = api.llamar(s, "multi_transform", {"bodies": ["Caja"], "transforms": [{"type": "rectangular", "count": 2, "spacing": "40 mm", "axis": "y"}]})
    assert r["ok"], r
    ruta = str(tmp_path / "viejo.omnicad")
    assert api.llamar(s, "save_document", {"path": ruta})["ok"]
    otra = api.Sesion()
    assert api.llamar(otra, "open_document", {"path": ruta})["ok"]
    assert {op.TIPO for op in otra.doc.operaciones} >= {"patron", "multitransformar"}
    assert len(otra.doc.estado_final.cuerpos) == len(s.doc.estado_final.cuerpos) > 3


def test_p572_superficie_crear_tampoco_ofrece_patron_circular():
    assert "patron_circular_3d" in cp.OCULTOS_DE_FABRICA and not cp.existe("patron_circular_3d")
    assert not any(c in cp.OCULTOS_DE_FABRICA for _t, r, _items in SUPERFICIE for c in r)
    assert not set(_claves(i for _t, _r, items in SUPERFICIE for i in items)) & cp.OCULTOS_DE_FABRICA

# -*- coding: utf-8 -*-
"""P-164: cinta personalizable (cuántos botones por sección, su orden y la sección FAVORITAS), en Preferencias y por MCP/CLI."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, QSettings, Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox, QToolButton  # noqa: E402

from omnicad import api  # noqa: E402
from omnicad.api import cinta_personal as cp  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ajustes(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", str(tmp_path / "a.ini"))
    return QSettings(str(tmp_path / "a.ini"), QSettings.IniFormat)


def _llamar(herramienta, **args):
    r = api.llamar(api.Sesion(), herramienta, args)
    return {**r, **r.get("result", {})}


def test_el_catalogo_de_la_cinta_esta_al_dia(qapp):
    ruta = Path(__file__).resolve().parents[2] / "scripts" / "claves_cinta.py"
    espec = importlib.util.spec_from_file_location("claves_cinta_script", ruta)
    modulo = importlib.util.module_from_spec(espec)
    espec.loader.exec_module(modulo)
    assert modulo.DESTINO.read_text(encoding="utf-8") == modulo.contenido(), \
        "Falta regenerar: clon/.venv/bin/python scripts/claves_cinta.py"


def test_todo_boton_de_fabrica_es_un_comando_conocido():
    assert {c for v in cp.SECCIONES.values() for c in v} <= set(cp.COMANDOS)


def test_leer_ignora_lo_ajeno_los_repetidos_y_el_exceso():
    datos = {"SÓLIDO/CREAR": ["medir", "medir", "no_existe", 3] + ["extruir"] * 2, "NO/EXISTE": ["medir"], "SÓLIDO/MODIFICAR": "x"}
    assert cp.leer(json.dumps(datos)) == {"SÓLIDO/CREAR": ["medir", "extruir"]}
    assert cp.leer("no es json") == {} and cp.leer("[1]") == {}
    muchos = list(cp.COMANDOS)[:cp.MAXIMO + 3]
    assert len(cp.leer(json.dumps({"SÓLIDO/CREAR": muchos}))["SÓLIDO/CREAR"]) == cp.MAXIMO


def test_herramientas_get_set_y_reset(ajustes):
    r = _llamar("get_ribbon", tab="SÓLIDO")
    crear = next(s for s in r["sections"] if s["section"] == "SÓLIDO/CREAR")
    assert crear["tools"][0]["command"] == "extruir" and not crear["changed"] and r["max_tools"] == cp.MAXIMO
    assert _llamar("set_ribbon_section", section="SÓLIDO/CREAR", tools=["medir", "extruir"])["ok"]
    assert json.loads(ajustes.value("cinta/personal")) == {"SÓLIDO/CREAR": ["medir", "extruir"]}
    assert _llamar("set_ribbon_section", section="SÓLIDO/FAVORITAS", tools=["vaciado"])["ok"]
    for malo in ({"section": "SÓLIDO/NO", "tools": []}, {"section": "SÓLIDO/CREAR", "tools": ["nada"]},
                 {"section": "SÓLIDO/CREAR", "tools": ["medir", "medir"]},
                 {"section": "SÓLIDO/CREAR", "tools": list(cp.COMANDOS)[:cp.MAXIMO + 1]}):
        assert _llamar("set_ribbon_section", **malo)["error_kind"] == "INVALID_ARGUMENTS", malo
    assert _llamar("reset_ribbon", section="SÓLIDO/CREAR")["changed"] == 1
    assert json.loads(ajustes.value("cinta/personal")) == {"SÓLIDO/FAVORITAS": ["vaciado"]}
    assert _llamar("reset_ribbon")["changed"] == 0
    assert _llamar("reset_ribbon", section="SÓLIDO/NO")["error_kind"] == "INVALID_ARGUMENTS"


def _botones(cinta, pestana, titulo_grupo=None):
    pagina = cinta.pila.widget([n for n, _ in cinta._paginas].index(pestana))
    return [b.defaultAction().property("clave") for b in pagina.findChildren(QToolButton, "boton_cinta")]


def test_la_cinta_toma_los_botones_elegidos_y_la_seccion_favoritas(qapp, tmp_path):
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.prefs["interfaz/modo"] = "experto"                   # parte de la cinta completa (P-247)
    v.aplicar_preferencias()
    try:
        antes = _botones(v.cinta, "SÓLIDO")
        assert antes[:4] == ["extruir", "revolucion", "agujero", "boceto"]
        v.prefs["cinta/personal"] = json.dumps({"SÓLIDO/CREAR": ["boceto", "extruir"], "SÓLIDO/FAVORITAS": ["medir", "vaciado"]})
        v.aplicar_preferencias()
        despues = _botones(v.cinta, "SÓLIDO")
        assert despues[:4] == ["medir", "vaciado", "boceto", "extruir"]       # FAVORITAS primero, luego CREAR reordenada
        assert len(despues) == len(antes) - 2 + 2                              # CREAR pasó de 4 a 2 botones; +2 favoritas
        v.prefs["cinta/personal"] = "{}"
        v.aplicar_preferencias()
        assert _botones(v.cinta, "SÓLIDO") == antes                            # de fábrica: vuelve y FAVORITAS desaparece
    finally:
        v.doc.modificado = False
        v.close()


class _Soltar:
    """Evento de soltar con origen (QDropEvent no deja fabricar el origen: lo da el arrastre real)."""
    def __init__(self, origen, punto):
        self._origen, self._punto, self.accion, self.aceptado = origen, punto, None, False

    def source(self):
        return self._origen

    def position(self):
        return QPointF(self._punto)

    def setDropAction(self, a):
        self.accion = a

    def accept(self):
        self.aceptado = True


def test_la_pagina_arrastra_reordena_agrega_y_limita(qapp, tmp_path, monkeypatch):
    from omnicad.ui.preferencias import DialogoPreferencias, Preferencias
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: None)
    prefs = Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat))
    dlg = DialogoPreferencias(prefs, inicial="cinta")
    dlg.show()
    pagina = dlg.controles["cinta/personal"]
    pagina.seccion.setCurrentIndex(pagina.seccion.findData("SÓLIDO/FAVORITAS"))
    assert pagina.tira.count() == 0 and "Sin botones" in pagina.aviso.text()
    # soltar «Medir» desde la lista de herramientas sobre la tira
    pagina.buscar.setText("medir")
    medir = next(pagina.lista.item(i) for i in range(pagina.lista.count()) if pagina.lista.item(i).data(Qt.UserRole) == "medir")
    pagina.lista.setCurrentItem(medir)
    evento = _Soltar(pagina.lista, QPoint(5, 5))
    pagina.tira.dropEvent(evento)
    assert evento.aceptado and [pagina.tira.item(i).data(Qt.UserRole) for i in range(pagina.tira.count())] == ["medir"]
    assert json.loads(pagina.value()) == {"SÓLIDO/FAVORITAS": ["medir"]}
    pagina.tira.dropEvent(_Soltar(pagina.lista, QPoint(5, 5)))              # la misma otra vez: no se repite
    assert pagina.tira.count() == 1 and "ya está" in pagina.aviso.text()
    # reordenar: agregar otra y mover la primera al final
    pagina._agregar("vaciado", None)
    it = pagina.tira.takeItem(0)
    pagina.tira.insertItem(1, it)
    pagina.tira.cambio.emit()
    assert json.loads(pagina.value()) == {"SÓLIDO/FAVORITAS": ["vaciado", "medir"]}
    # el tope
    for clave in list(cp.COMANDOS)[:cp.MAXIMO]:
        pagina._agregar(clave, None)
    assert len(json.loads(pagina.value())["SÓLIDO/FAVORITAS"]) == cp.MAXIMO and "quitá uno" in pagina.aviso.text()
    # quitar con la tecla Suprimir y volver a fábrica
    pagina.tira.setCurrentRow(0)
    pagina.tira.keyPressEvent(type("K", (), {"key": lambda s: Qt.Key_Delete})())
    assert pagina.tira.count() == cp.MAXIMO - 1
    pagina.b_fabrica.click()
    assert pagina.tira.count() == 0 and pagina.value() == "{}"
    # Aceptar guarda en las preferencias
    pagina._agregar("medir", None)
    dlg.b_aplicar.setEnabled(True)
    assert dlg._aplicar() and json.loads(prefs["cinta/personal"]) == {"SÓLIDO/FAVORITAS": ["medir"]}
    dlg.reject()
    dlg.deleteLater()


def _arrastrar_de_verdad():
    """Corre en un proceso aparte (ver abajo): press, move y release sobre la tira, con el arrastre real de Qt."""
    from omnicad.ui.pagina_cinta import PaginaCinta
    app = QApplication([])
    pagina = PaginaCinta()
    pagina.resize(900, 600)
    pagina.show()
    pagina.seccion.setCurrentIndex(pagina.seccion.findData("SÓLIDO/FAVORITAS"))
    tira, vista, ventana, salida = pagina.tira, pagina.tira.viewport(), pagina.windowHandle(), []
    centro = lambda i: tira.visualItemRect(tira.item(i)).center()
    for desde, sobre, dx in ((0, 1, 25), (2, 0, -25), (0, 2, 150), (1, 1, 5)):
        pagina.setValue("{}")
        pagina.setValue(json.dumps({"SÓLIDO/FAVORITAS": ["medir", "vaciado", "extruir"]}))
        app.processEvents()
        origen, destino = (vista.mapTo(pagina, p) for p in (centro(desde), centro(sobre) + QPoint(dx, 0)))

        def soltar(destino=destino):        # ya dentro de QDrag.exec
            QTest.mouseMove(ventana, destino - QPoint(3, 0))
            QTest.mouseMove(ventana, destino)
            QTest.mouseRelease(ventana, Qt.LeftButton, Qt.NoModifier, destino)

        QTest.mousePress(ventana, Qt.LeftButton, Qt.NoModifier, origen)
        QTimer.singleShot(200, soltar)
        QTest.mouseMove(ventana, origen + QPoint(30, 0))
        QTest.qWait(400)
        salida.append([[tira.item(i).data(Qt.UserRole) for i in range(tira.count())],
                       json.loads(pagina.value())["SÓLIDO/FAVORITAS"]])
    print(json.dumps(salida))


def test_b1105_arrastrar_un_boton_de_la_tira_cambia_el_orden():
    # `offscreen` (el de los demás tests) no entrega arrastres: hace falta la plataforma `minimal` en otro proceso
    r = subprocess.run([sys.executable, "-c", "from tests.test_cinta_personal import _arrastrar_de_verdad as f; f()"],
                       cwd=Path(__file__).parents[1], env={**os.environ, "QT_QPA_PLATFORM": "minimal"},
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    obtenido = json.loads(r.stdout.splitlines()[-1])
    assert [tira for tira, _ in obtenido] == [guardado for _, guardado in obtenido]
    assert [tira for tira, _ in obtenido] == [
        ["vaciado", "medir", "extruir"],        # sobre la mitad derecha del vecino: queda después
        ["extruir", "medir", "vaciado"],        # del último al principio
        ["vaciado", "extruir", "medir"],        # en el vacío, después del último
        ["medir", "vaciado", "extruir"]]        # sobre sí mismo: nada cambia


def test_b1298_las_herramientas_sin_icono_reservan_el_hueco(qapp):
    """Preferencias › Cinta: «Abrir» y «Acerca de» no traían ícono y su texto quedaba más a la izquierda; ahora toda fila
    lleva un ícono (el hueco es transparente) y la columna queda alineada."""
    from omnicad.ui.pagina_cinta import PaginaCinta
    pagina = PaginaCinta({})            # sin acciones de la ventana: ninguna herramienta trae ícono propio
    items = [pagina.lista.item(i) for i in range(pagina.lista.count())]
    claves = {it.data(Qt.UserRole) for it in items}
    assert {"abrir", "acerca"} <= claves
    assert all(not it.icon().isNull() for it in items)
    imagen = items[0].icon().pixmap(24, 24).toImage()
    assert imagen.size().width() == 24 and imagen.pixelColor(12, 12).alpha() == 0

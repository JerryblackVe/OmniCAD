# -*- coding: utf-8 -*-
"""B-893: Aceptar de un comando sin paso (`SIN_OP`: Fijar componente, Reglas de chapa…) calcula en el proceso aparte desde
otro hilo (`_cambio_aparte`, FL-3b) y el panel se cierra al terminar; antes calculaba en el hilo de la ventana y la trababa."""
import threading
import time

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from omnicad import api
from omnicad.nucleo import aislado, chapa
from omnicad.timeline import documento
from omnicad.timeline.ops_chapa import es_chapa
from omnicad.ui.comando import hit_desde_ref
from omnicad.ui.comandos.chapa import ReglasChapa
from omnicad.ui.comandos.ensamblar import FijarComponente
from omnicad.ui.comandos.modificar import Suprimir
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 1)      # documento «grande»: todo cambio va aparte
    monkeypatch.setenv(chapa.VAR_REGLAS, str(tmp_path / "reglas_chapa.json"))
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 40, "width": 40, "height": 10})["ok"]
    assert api.llamar(s, "create_component", {"bodies": [next(iter(s.doc.estado_final.cuerpos))], "name": "Pieza"})["ok"]
    assert api.llamar(s, "create_sketch", {"plane": "XY"})["ok"]
    assert api.llamar(s, "draw_rectangle", {"x1": 60, "y1": 0, "x2": 90, "y2": 30})["ok"]
    assert api.llamar(s, "create_base_flange", {"sketch": "Boceto1", "thickness": 2})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    if v.panel is not None:
        v.panel.cancelar()
    for p in v._pestanas:    # P-255: lo de antes sigue en su pestaña; sin cambios no pregunta
        p.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()
    aislado.cerrar_trabajador()


@pytest.mark.parametrize("camino", ["fijar_componente", "reglas_chapa"])
def test_aceptar_sin_op_calcula_aparte_fuera_del_hilo_de_la_ventana(ventana, camino, monkeypatch):
    hilos, original = [], documento.Documento.calcular_aparte
    monkeypatch.setattr(documento.Documento, "calcular_aparte",
                        lambda self, *a, **k: (hilos.append(threading.current_thread()), original(self, *a, **k))[1])
    estado = ventana.doc.estado_final
    if camino == "fijar_componente":
        cuerpo = next(c for c, cu in estado.cuerpos.items() if cu.componente)
        ventana.ejecutar_comando(FijarComponente())
        ventana.panel.valores["cuerpos"] = [hit_desde_ref({"tipo": "cuerpo", "cuerpo": cuerpo}, estado)]
    else:
        cuerpo = next(c for c, cu in estado.cuerpos.items() if es_chapa(cu))
        ventana.ejecutar_comando(ReglasChapa())
        ventana.panel.valores.update(cuerpo=[hit_desde_ref({"tipo": "cuerpo", "cuerpo": cuerpo}, estado)], espesor="3 mm")
    antes = ventana.doc.a_dict()["operaciones"]
    ventana.panel.aceptar()
    _esperar_cierre(ventana)                                            # Aceptar se repitió al terminar y cerró el panel
    assert ventana.doc.a_dict()["operaciones"] != antes                 # el cambio quedó en el documento
    assert hilos and threading.main_thread() not in hilos
    assert all(r.estado == "ok" for r in ventana.doc.resultados)


def _esperar_cierre(ventana):
    limite = time.monotonic() + 60
    while ventana.panel is not None and time.monotonic() < limite:
        QTest.qWait(20)
    assert ventana.panel is None


def test_suprimir_con_un_borrado_ya_hecho_vuelve_atras_y_no_lo_repite(ventana, monkeypatch):
    """Suprimir dos cuerpos: el primer borrado va en la ventana y el segundo aparte. Sin volver atrás, al repetir el
    primero ya no estaba y quedaba un paso «Quitar» de un cuerpo que no existe."""
    s = api.Sesion(ventana.doc)
    ids = []
    for _ in range(2):
        assert api.llamar(s, "create_box", {"length": 5, "width": 5, "height": 5})["ok"]
        ids.append(ventana.doc.operaciones[-1].id)
    estado = ventana.doc.estado_final
    cuerpos = [c for c in estado.cuerpos if c.split(".c")[0] in ids]
    antes, carteles = len(ventana.doc.operaciones), []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: carteles.append(a[2]))    # sin bloquear la prueba
    ventana.ejecutar_comando(Suprimir())
    ventana.panel.valores["objetos"] = [hit_desde_ref({"tipo": "cuerpo", "cuerpo": c}, estado) for c in cuerpos]
    llamadas, original = [], documento.Documento._prevuelo_corresponde
    monkeypatch.setattr(documento.Documento, "_prevuelo_corresponde",
                        lambda self, *a, **k: bool(llamadas.append(1) or len(llamadas) > 1) and original(self, *a, **k))
    ventana.panel.aceptar()
    _esperar_cierre(ventana)
    ops = ventana.doc.operaciones
    assert len(ops) == antes - 2 and not {o.id for o in ops} & set(ids)
    assert not carteles
    assert all(r.estado == "ok" for r in ventana.doc.resultados)


def test_llamar_deja_pasar_el_calculo_diferido_sin_tocar_el_documento(tmp_path, monkeypatch):
    """`api.llamar` nunca lanza, salvo `CalculoDiferido`: la ventana lo calcula aparte y repite (Duplicar con uniones)."""
    monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 1)
    monkeypatch.setenv(chapa.VAR_REGLAS, str(tmp_path / "reglas_chapa.json"))
    s = api.Sesion()
    assert api.llamar(s, "create_sketch", {"plane": "XY"})["ok"]
    assert api.llamar(s, "draw_rectangle", {"x1": 0, "y1": 0, "x2": 30, "y2": 30})["ok"]
    antes, contador = s.doc.a_dict(), s.doc._contador
    s.doc.diferir_calculo = True
    try:
        with pytest.raises(documento.CalculoDiferido):
            api.llamar(s, "create_base_flange", {"sketch": "Boceto1", "thickness": 2})
    finally:
        s.doc.diferir_calculo = False
        aislado.cerrar_trabajador()
    assert s.doc.a_dict() == antes and s.doc._contador == contador


def test_fijar_componente_desde_el_navegador_con_un_panel_abierto(ventana, monkeypatch):
    """Lo que B-892 dejó sin probar: «Fijar» del navegador mientras hay un panel abierto calcula aparte y el panel
    sigue usable."""
    hilos, original = [], documento.Documento.calcular_aparte
    monkeypatch.setattr(documento.Documento, "calcular_aparte",
                        lambda self, *a, **k: (hilos.append(threading.current_thread()), original(self, *a, **k))[1])
    ventana.ejecutar_comando(ReglasChapa())
    panel = ventana.panel
    antes = ventana.doc.a_dict()["operaciones"]
    ventana._accion_navegador("fijar_componente", next(o.id for o in ventana.doc.operaciones if o.TIPO == "componente"))
    limite = time.monotonic() + 60
    while ventana.doc.a_dict()["operaciones"] == antes and time.monotonic() < limite:
        QTest.qWait(20)
    QTest.qWait(200)
    assert ventana.doc.a_dict()["operaciones"] != antes
    assert hilos and threading.main_thread() not in hilos
    assert all(r.estado == "ok" for r in ventana.doc.resultados)
    assert ventana.panel is panel and panel.isVisible()           # el panel no se cerró ni quedó trabado

# -*- coding: utf-8 -*-
"""B-335: al abrir un STEP de 48 MB la ventana se trababa dos veces justo antes del primer cuadro (Windows: 0,61 y
0,50 s): `set_documento` le reenviaba al trabajador la receta con el texto del STEP, que él mismo acababa de armar
(codificar y escribir 48 MB de JSON), y `encuadrar` recorría los 1,9 M de vértices de la escena para sacar la caja."""
import gc
import time

import numpy as np
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from test_abrir_externo import _step_con_estructura
from test_p225_texto_step_una_vez import bytes_mandados

from omnicad import api
from omnicad.nucleo import aislado
from omnicad.registro_uso.detector import UMBRALES
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpPrimitiva
from omnicad.ui import comando
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal
from omnicad.ui.visor3d import Visor3D


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 5, "width": 5, "height": 5, "name": "Viejo"})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v, app
    for p in v._pestanas:    # P-255: lo de antes sigue en su pestaña; sin cambios no pregunta
        p.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()
    aislado.cerrar_trabajador()


def test_b335_abrir_step_no_le_reenvia_la_receta_al_trabajador(tmp_path, monkeypatch, ventana):
    v, app = ventana
    monkeypatch.setattr(comando, "PREVIA_APARTE", True)
    monkeypatch.setattr(aislado, "TRABAJADOR", True)
    ruta = _step_con_estructura(tmp_path / "conjunto.step")
    relleno = ("/* el texto pasa de TEXTO_GRANDE, como los 48 MB de Extrusor */\n" * (aislado.TEXTO_GRANDE // 60 + 1))
    ruta.write_text(ruta.read_text().replace("DATA;", "DATA;\n" + relleno.rstrip(), 1))
    envios, original = [], aislado._Trabajador.enviar

    def enviar(self, tarea, datos):
        original(self, tarea, datos)
        envios.append((tarea, bytes_mandados(self.carpeta)))

    monkeypatch.setattr(aislado._Trabajador, "enviar", enviar)
    # P-225: el trabajador ya armó el STEP; escribirle la caché (Write_s retiene el GIL) no le sirve de nada
    monkeypatch.setattr(aislado, "_cache_para_trabajador", lambda doc: pytest.fail("armó la caché de lo ya armado"))
    aislado._trabajador_vivo().ahorro_cache = 99.0      # lo que dejó el documento anterior
    gc.collect()    # B-1228: en la tanda larga, la recolección de las pruebas anteriores caía en medio de la medición
    # B-901: la ventana hace su recolección completa 2 s después del último cambio; con el montón de la tanda (1 h de pruebas
    # en un proceso) son ~250 ms que caían en medio de la apertura. Acá se mide la apertura, no esa recolección.
    v._t_basura.timeout.disconnect()
    viejo, hueco, limite = v.doc, 0.0, time.perf_counter() + 60
    v.abrir_ruta(str(ruta), aparte=True)
    while v.doc is viejo and time.perf_counter() < limite:
        antes = time.perf_counter()
        app.processEvents()
        hueco = max(hueco, time.perf_counter() - antes)
        time.sleep(0.002)
    assert v.doc is not viejo and {c.nombre for c in v.doc.estado_final.cuerpos.values()} == {"Placa", "Perno"}
    assert hueco * 1000 < UMBRALES["bloqueo_ui_ms"], f"la ventana quedó {hueco * 1000:.0f} ms sin responder"
    armado, *despues = [(t, b) for t, b in envios if t in ("recalcular_documento", "calentar")]
    assert armado[0] == "recalcular_documento" and armado[1] > aislado.TEXTO_GRANDE
    assert despues and all(t == "calentar" and 50 * b < aislado.TEXTO_GRANDE for t, b in despues)   # sin el texto
    assert aislado._trabajador.ahorro_cache is None     # nada del documento anterior


def test_b335_la_caja_de_la_escena_sale_de_la_caja_de_cada_cuerpo():
    QApplication.instance() or QApplication([])
    doc = Documento()                   # regla de B-453: un cuerpo ya modificado por un paso anterior (un corte)
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="40", largo="30", alto="20"))
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="cilindro", radio="5", alto="50", x="20", y="15", z="-10",
                            operacion="cortar", objetivo="op1.c1"))
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="5", largo="5", alto="5", x="100"))
    assert [r.estado for r in doc.resultados] == ["ok", "ok", "ok"]
    v = Visor3D()
    v.set_modelo(doc.estado_final)
    todos = np.concatenate([m["v"] for m in v._mallas])
    assert v._puntos_escena() is None   # no recorre los vértices: cada cuerpo trae su caja de `datos_cuerpo`
    assert np.allclose(v._caja_escena(), (todos.min(axis=0), todos.max(axis=0)))
    # una malla cambiada después de `set_modelo` ya no es la de su caja: esa se mide de sus vértices
    v._mallas = [dict(m, v=m["v"] + np.float32(7)) for m in v._mallas]
    assert np.allclose(v._caja_escena(), (todos.min(axis=0) + 7, todos.max(axis=0) + 7))
    v.deleteLater()

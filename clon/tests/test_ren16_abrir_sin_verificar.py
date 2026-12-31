# -*- coding: utf-8 -*-
"""REN-16 (C13): un proyecto guardado con otra versión se ve enseguida con su caché, sin recalcular, mientras el proceso
aparte lo verifica; lo que queda abierto es siempre lo verificado, y Cancelar deja el documento de antes."""
import threading
import time
import zipfile

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QProgressDialog, QPushButton

from omnicad import api
from omnicad.io_archivos import proyecto
from omnicad.nucleo import aislado, intercambio
from omnicad.nucleo import geometria as geo
from omnicad.timeline import documento
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def _guardado(tmp_path, monkeypatch, version="0.0.0-otra", cambiar_geometria=True):
    """Caja 30 × 20 × 10 y cilindro guardados con otra versión; con `cambiar_geometria`, la caché guarda una caja de
    otro tamaño: lo que esta versión calcularía distinto de la que guardó."""
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 30, "width": 20, "height": 10})["ok"]
    assert api.llamar(s, "create_cylinder", {"radius": 5, "height": 20, "x": 60})["ok"]
    ruta = tmp_path / "pieza.omnicad"
    with monkeypatch.context() as m:
        m.setattr(proyecto, "VERSION", version)
        m.setattr(documento, "_SEGUNDOS_CACHE", 0)
        assert api.llamar(s, "save_document", {"path": str(ruta)})["ok"]
    if cambiar_geometria:
        brep = tmp_path / "cambiada.brep"
        partes = intercambio.partes_de_brep(_extraer(ruta, "cache/cuerpos.brep", tmp_path / "c.brep"))
        intercambio.escribir_brep(geo.compuesto([geo.caja(60, 20, 10)] + partes[1:]), brep)
        _reemplazar(ruta, "cache/cuerpos.brep", brep.read_bytes())
    return ruta, s.doc


def _extraer(ruta, miembro, destino):
    with zipfile.ZipFile(ruta) as z:
        destino.write_bytes(z.read(miembro))
    return destino


def _reemplazar(ruta, miembro, datos):
    with zipfile.ZipFile(ruta) as z:
        todo = {n: (z.read(n) if n != miembro else datos) for n in z.namelist()}
    with zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in todo.items():
            z.writestr(n, d)


def _volumenes(doc):
    """De un documento, o del estado que devuelve `abrir_sin_verificar`."""
    return sorted(round(geo.volumen(c.forma)) for c in getattr(doc, "estado_final", doc).cuerpos.values())


@pytest.fixture(autouse=True)
def _cerrar():
    yield
    aislado.cerrar_trabajador()


def test_otra_version_con_geometria_cambiada_se_ve_abrir_la_respeta_y_calcular_la_actualiza(tmp_path, monkeypatch):
    ruta, original = _guardado(tmp_path, monkeypatch)
    previa = proyecto.abrir_sin_verificar(ruta)
    assert 60 * 20 * 10 in _volumenes(previa)               # se ve lo guardado, sin recalcular
    abierto = proyecto.abrir(ruta, aparte=True)
    assert 60 * 20 * 10 in _volumenes(abierto) and abierto.calculado_con      # B-2470: lo guardado, marcado
    abierto.actualizar_calculo()
    assert _volumenes(abierto) == _volumenes(original) and 30 * 20 * 10 in _volumenes(abierto)


@pytest.mark.parametrize("caso", ["misma_version", "receta_cambiada"])
def test_sin_cache_de_otra_version_no_se_muestra_nada(tmp_path, monkeypatch, caso):
    ruta, _ = _guardado(tmp_path, monkeypatch, version=proyecto.VERSION if caso == "misma_version" else "0.0.0-otra",
                        cambiar_geometria=False)
    if caso == "receta_cambiada":
        with zipfile.ZipFile(ruta) as z:
            receta = z.read("receta.json")
        assert b'"30.0"' in receta
        _reemplazar(ruta, "receta.json", receta.replace(b'"30.0"', b'"31.0"'))      # el largo de la caja
    tareas = []
    monkeypatch.setattr(aislado, "correr_json", lambda tarea, *a, **k: tareas.append(tarea))
    assert proyecto.abrir_sin_verificar(ruta) is None and tareas == []      # ni siquiera se pide al proceso aparte


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 5, "width": 5, "height": 5, "name": "Viejo"})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    for p in v._pestanas:    # P-255: lo de antes sigue en su pestaña; sin cambios no pregunta
        p.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _esperar(condicion, segundos=60):
    limite = time.monotonic() + segundos
    while not condicion() and time.monotonic() < limite:
        QTest.qWait(20)
    assert condicion()


def test_cancelar_la_verificacion_deja_el_documento_y_el_modelo_de_antes(tmp_path, monkeypatch, ventana):
    ruta, _ = _guardado(tmp_path, monkeypatch)
    soltar = threading.Event()

    def verificar_colgado(origen, *a, **k):         # la verificación no termina hasta que se cancela
        soltar.wait(60)
        raise aislado.TareaAislada("cortado")

    monkeypatch.setattr(proyecto, "abrir", verificar_colgado)
    viejo = ventana.doc
    ventana.abrir_ruta(str(ruta), aparte=True)
    _esperar(lambda: len(ventana.visor._mallas) == 2)        # se ve el guardado (2 cuerpos) mientras verifica
    (espera,) = [d for d in ventana.findChildren(QProgressDialog) if d.isVisible()]
    assert ventana.doc is viejo and "verificando" in espera.labelText()
    QTest.mouseClick(espera.findChild(QPushButton), Qt.LeftButton)
    soltar.set()
    _esperar(lambda: not any(d.isVisible() for d in ventana.findChildren(QProgressDialog)), 10)
    QTest.qWait(200)
    assert ventana.doc is viejo and [c.nombre for c in viejo.estado_final.cuerpos.values()] == ["Viejo"]
    assert len(ventana.visor._mallas) == 1                   # el visor volvió al documento de antes
    assert viejo.puede_deshacer()                            # y su historial sigue ahí


def test_tras_abrir_en_el_trabajador_la_ventana_no_le_escribe_la_cache(tmp_path, monkeypatch):
    """P2: el trabajador ya armó el documento al abrirlo; escribirle la caché trababa la ventana 1,3 s (Write_s)."""
    ruta, _ = _guardado(tmp_path, monkeypatch, version=proyecto.VERSION, cambiar_geometria=False)
    monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 1)      # como uno grande: lo abre el trabajador
    escritas = []
    monkeypatch.setattr(aislado, "_cache_para_trabajador", lambda doc: escritas.append(doc))
    aislado.cerrar_trabajador()
    doc = proyecto.abrir(ruta)
    assert aislado._trabajador.armo_abierto
    aislado.precalentar(doc.a_dict(), doc)
    assert escritas == [] and not aislado._trabajador.armo_abierto      # la marca vale una sola vez
    assert aislado._trabajador.con_cache        # REN-04b: lo que cuesta uno nuevo no se midió: no se lo corta


def test_cache_de_otra_version_danada_no_se_recalcula_para_mostrarla(tmp_path, monkeypatch):
    """Mostrarla sería recalcular todo antes de la verificación, que recalcula todo otra vez: se espera a `abrir`."""
    ruta, _ = _guardado(tmp_path, monkeypatch, cambiar_geometria=False)
    _reemplazar(ruta, "cache/cuerpos.brep", b"no es un brep")
    with pytest.raises(proyecto.ErrorProyecto, match="no se pueden leer"):
        proyecto.estado_guardado(ruta)
    assert proyecto.abrir_sin_verificar(ruta) is None

"""P-275: integración real de los formatos geométricos, sin motor externo."""
import math
import time
from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad import sdk_ejecutor_nativo as ejecutor
from omnicad import sdk_tareas_nativas as tareas
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import intercambio
from omnicad.nucleo import malla as ml
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal
from test_sdk_ejecutor_nativo import NATIVO, PY, _entorno


def _autorizar(monkeypatch):
    permisos = ["motores", "solidos", "mallas"]
    monkeypatch.setattr(tareas.gestor, "instalados", lambda: {"motor": {"manifest": {
        "permissions": permisos}}})
    monkeypatch.setattr(tareas.gestor, "concedido", lambda _: True)
    return permisos


def _trabajo(monkeypatch, resultado, formato):
    t = SimpleNamespace(estado="listo", resultados={"r": {"resultado": resultado, "format": formato}})
    monkeypatch.setattr(tareas, "trabajo", lambda _: t)


def test_3mf_copiar_aplicar_exportar(tmp_path, monkeypatch):
    sesion = api.Sesion()
    assert api.llamar(sesion, "create_box", {"length": 10, "width": 20, "height": 30, "anchor": "corner"})["ok"]
    ruta = tmp_path / "entrada.3mf"
    tareas.escribir_entrada(list(sesion.doc.estado_final.cuerpos.values()), "3mf")(ruta)
    m = tareas.leer_resultado(ruta, "3mf")
    np.testing.assert_allclose(m.caja(), [[0, 0, 0], [10, 20, 30]], atol=1e-6, rtol=0)
    cubo = ml.desde_brep(geo.caja(10, 10, 10))
    assert len(cubo.caras) == 12
    partes = [ml.Malla.desde_triangulos(cubo.triangulos()[:6]), ml.Malla.desde_triangulos(cubo.triangulos()[6:])]
    ruta = tmp_path / "salida.3mf"
    ml.escribir_3mf(partes, ruta)
    m = tareas.leer_resultado(ruta, "3mf")
    assert len(m.caras) == 12 and len(np.unique(m.grupos)) == 2
    assert m.volumen() == pytest.approx(1000, abs=1e-6)
    np.testing.assert_allclose(m.caja(), [[0, 0, 0], [10, 10, 10]], atol=1e-9, rtol=0)
    permisos = _autorizar(monkeypatch)
    pasos = len(sesion.doc.operaciones)
    with pytest.raises(PermissionError, match="ver o exportar"):
        tareas.aplicar(sesion.doc, "motor", m, "Resultado")
    assert len(sesion.doc.operaciones) == pasos
    permisos.append("aplicar_resultados")
    tareas.aplicar(sesion.doc, "motor", m, "Resultado")
    assert len(sesion.doc.operaciones) == pasos + 1
    nuevo = next(c for c in sesion.doc.estado_final.cuerpos.values() if c.nombre == "Resultado")
    assert nuevo.tipo == "malla" and len(nuevo.forma.caras) == 12 and len(np.unique(nuevo.forma.grupos)) == 2
    app = QApplication.instance() or QApplication([])
    prefs = Preferencias(QSettings(str(tmp_path / "atajos.ini"), QSettings.IniFormat))
    ventana = VentanaPrincipal(sesion.doc, prefs=prefs)
    try:
        ventana.show()
        ventana.activateWindow()
        assert QTest.qWaitForWindowActive(ventana)
        ventana.visor.setFocus()
        QTest.keyClick(ventana.visor, Qt.Key_Z, Qt.ControlModifier)
        app.processEvents()
    finally:
        ventana.doc.modificado = False
        ventana.close()
        ventana.deleteLater()
        app.processEvents()
    assert len(sesion.doc.operaciones) == pasos
    assert "Resultado" not in [c.nombre for c in sesion.doc.estado_final.cuerpos.values()]
    _trabajo(monkeypatch, m, "3mf")
    copia = ml.leer_3mf(tareas.exportar_resultado("j", tmp_path / "copia.3mf", "r"))
    assert len(copia.caras) == 12 and len(np.unique(copia.grupos)) == 2
    monkeypatch.setattr(tareas, "TOPE_TRIANGULOS", 11)
    with pytest.raises(ValueError, match="triángulos"):
        tareas.leer_resultado(ruta, "3mf")


def test_3mf_exporta_muchos_grupos_y_relee_igual(tmp_path, monkeypatch):
    """P-287: un grupo por cara; el orden de aparición y los grupos sobreviven a exportar y releer."""
    n = 3000
    t = np.random.default_rng(1).random((n, 3, 3)) * 100
    _trabajo(monkeypatch, ml.Malla.desde_triangulos(t, np.arange(n)[::-1].copy()), "3mf")   # aparición ≠ orden numérico
    copia = ml.leer_3mf(tareas.exportar_resultado("j", tmp_path / "muchos.3mf", "r"))
    assert len(copia.caras) == n and len(np.unique(copia.grupos)) == n
    np.testing.assert_array_equal(copia.grupos, np.arange(n))
    np.testing.assert_allclose(copia.triangulos(), t, atol=1e-9)


def test_partes_por_grupo_es_de_una_pasada():
    """P-287: con 100 000 grupos, una pasada tarda ~1 s; recorrer todas las caras por grupo, ~17 s."""
    n = 100_000
    malla = ml.Malla.desde_triangulos(np.random.default_rng(2).random((n, 3, 3)) * 100, np.arange(n))
    inicio = time.perf_counter()
    partes = tareas._partes_por_grupo(malla)
    assert time.perf_counter() - inicio < 6
    assert len(partes) == n and all(len(p.caras) == 1 for p in partes)


def test_brep_copia_aplicacion_y_exportacion(tmp_path, monkeypatch):
    sesion = api.Sesion()
    # El exportador BREP usa la forma del cuerpo, no su documento.
    cuerpo = SimpleNamespace(forma=geo.cilindro(5, 10))
    ruta = tmp_path / "entrada.brep"
    tareas.escribir_entrada([cuerpo], "brep")(ruta)
    forma = tareas.leer_resultado(ruta, "brep")
    assert geo.volumen(forma) == pytest.approx(250 * math.pi, rel=1e-9) and geo.es_valida(forma)
    permisos = _autorizar(monkeypatch)
    with pytest.raises(PermissionError, match="ver o exportar"):
        tareas.aplicar(sesion.doc, "motor", forma, "Resultado")
    assert not sesion.doc.operaciones
    permisos.append("aplicar_resultados")
    tareas.aplicar(sesion.doc, "motor", forma, "Resultado")
    nuevo = next(iter(sesion.doc.estado_final.cuerpos.values()))
    assert nuevo.tipo == "solido" and len(sesion.doc.operaciones) == 1
    sesion.doc.deshacer()
    assert not sesion.doc.operaciones
    _trabajo(monkeypatch, forma, "brep")
    copia = intercambio.leer_brep(tareas.exportar_resultado("j", tmp_path / "copia.brep", "r"))
    assert geo.volumen(copia) == pytest.approx(250 * math.pi, rel=1e-9)
    intercambio.escribir_brep(geo.caja(10, 10, 10, origen=(2e6, 0, 0)), ruta)
    with pytest.raises(ValueError, match="lejos del origen"):
        tareas.leer_resultado(ruta, "brep")
    intercambio.escribir_brep(geo.caras(geo.caja(10, 10, 10))[0], ruta)
    cara = tareas.leer_resultado(ruta, "brep")
    tareas.aplicar(sesion.doc, "motor", cara, "Superficie")
    assert next(iter(sesion.doc.estado_final.cuerpos.values())).tipo == "superficie"


@NATIVO
@pytest.mark.parametrize("formato", ["3mf", "brep"])
def test_motor_eco_geometrico(tmp_path, formato):
    forma = geo.caja(10, 20, 30) if formato == "3mf" else geo.cilindro(5, 10)
    cuerpo = SimpleNamespace(forma=forma, tipo="solido", nombre="Pieza", apariencia=None)
    entrada, salida = f"entrada.{formato}", f"salida.{formato}"
    tareas.escribir_entrada([cuerpo], formato)(tmp_path / entrada)
    codigo = f"import shutil; shutil.copyfile({entrada!r}, {salida!r})"
    limites = {"seconds": 30, "cpu_seconds": 30, "memory_mb": 256, "disk_mb": 50}
    proceso = ejecutor.Ejecucion([PY, "-c", codigo], tmp_path, _entorno(tmp_path), limites, salida=tmp_path / salida)
    assert proceso.esperar(30) == "terminado", proceso.salida_motor
    resultado = tareas.leer_resultado(tmp_path / salida, formato)
    if formato == "3mf":
        np.testing.assert_allclose(resultado.caja(), [[0, 0, 0], [10, 20, 30]], atol=1e-6, rtol=0)
    else:
        assert geo.volumen(resultado) == pytest.approx(250 * math.pi, rel=1e-9)


@pytest.mark.parametrize("formato", ["3mf", "brep", "gcode", "vtk", "vtu"])
def test_tope_de_archivo_de_salida(tmp_path, monkeypatch, formato):
    ruta = tmp_path / f"salida.{formato}"
    ruta.write_bytes(b"1234")
    monkeypatch.setitem(tareas.TOPE_RESULTADO, formato, 3)
    with pytest.raises(ValueError, match="pesa más"):
        tareas.leer_resultado(ruta, formato)


@pytest.mark.parametrize("formato", ["3mf", "brep", "vtk", "vtu"])
@pytest.mark.parametrize("contenido", [b"", b"archivo mal formado"])
def test_rechaza_archivo_vacio_o_mal_formado(tmp_path, formato, contenido):
    ruta = tmp_path / f"salida.{formato}"
    ruta.write_bytes(contenido)
    with pytest.raises(ValueError, match="no se pudo leer|inválido"):
        tareas.leer_resultado(ruta, formato)

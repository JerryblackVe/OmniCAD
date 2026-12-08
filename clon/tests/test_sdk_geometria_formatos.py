"""P-275: integración real de los formatos geométricos, sin motor externo."""
import math
from types import SimpleNamespace

import numpy as np
import pytest

from omnicad import api
from omnicad import sdk_tareas_nativas as tareas
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import intercambio
from omnicad.nucleo import malla as ml


def _autorizar(monkeypatch):
    monkeypatch.setattr(tareas.gestor, "instalados", lambda: {"motor": {"manifest": {
        "permissions": ["motores", "solidos", "mallas", "aplicar_resultados"]}}})
    monkeypatch.setattr(tareas.gestor, "concedido", lambda _: True)


def _trabajo(monkeypatch, resultado, formato):
    t = SimpleNamespace(estado="listo", resultados={"r": {"resultado": resultado, "format": formato}})
    monkeypatch.setattr(tareas, "trabajo", lambda _: t)


def test_3mf_copiar_aplicar_exportar(tmp_path, monkeypatch):
    sesion = api.Sesion()
    assert api.llamar(sesion, "create_box", {"length": 10, "width": 20, "height": 30})["ok"]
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
    _autorizar(monkeypatch)
    pasos = len(sesion.doc.operaciones)
    tareas.aplicar(sesion.doc, "motor", m, "Resultado")
    assert len(sesion.doc.operaciones) == pasos + 1
    nuevo = next(c for c in sesion.doc.estado_final.cuerpos.values() if c.nombre == "Resultado")
    assert nuevo.tipo == "malla" and len(nuevo.forma.caras) == 12 and len(np.unique(nuevo.forma.grupos)) == 2
    sesion.doc.deshacer()
    assert len(sesion.doc.operaciones) == pasos
    _trabajo(monkeypatch, m, "3mf")
    copia = ml.leer_3mf(tareas.exportar_resultado("j", tmp_path / "copia.3mf", "r"))
    assert len(copia.caras) == 12 and len(np.unique(copia.grupos)) == 2
    monkeypatch.setattr(tareas, "TOPE_TRIANGULOS", 11)
    with pytest.raises(ValueError, match="triángulos"):
        tareas.leer_resultado(ruta, "3mf")


def test_brep_copia_aplicacion_y_exportacion(tmp_path, monkeypatch):
    sesion = api.Sesion()
    # El exportador BREP usa la forma del cuerpo, no su documento.
    cuerpo = SimpleNamespace(forma=geo.cilindro(5, 10))
    ruta = tmp_path / "entrada.brep"
    tareas.escribir_entrada([cuerpo], "brep")(ruta)
    forma = tareas.leer_resultado(ruta, "brep")
    assert geo.volumen(forma) == pytest.approx(250 * math.pi, rel=1e-9) and geo.es_valida(forma)
    _autorizar(monkeypatch)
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

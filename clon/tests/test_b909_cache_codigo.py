# -*- coding: utf-8 -*-
"""B-909: un arreglo del código de geometría con la misma VERSION invalida la caché del proyecto (se recalcula), pero
lo guardado se sigue viendo enseguida mientras se verifica (REN-16)."""
import pytest

from omnicad.io_archivos import proyecto
from omnicad.nucleo import aislado
from test_ren16_abrir_sin_verificar import _guardado, _volumenes


@pytest.fixture(autouse=True)
def _cerrar():
    yield
    aislado.cerrar_trabajador()


def test_mismo_codigo_usa_la_cache_y_codigo_distinto_recalcula(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "datos"))
    ruta, original = _guardado(tmp_path, monkeypatch, version=proyecto.VERSION)     # la caché guarda una caja de 60
    assert proyecto._huella_codigo()                                                # desde el código hay .py que leer
    assert 60 * 20 * 10 in _volumenes(proyecto.abrir(ruta))                         # misma versión y código: caché
    assert proyecto.abrir_sin_verificar(ruta) is None                               # al día: sin previa

    monkeypatch.setattr(proyecto, "_huella_codigo", lambda: "otro código")           # un arreglo del núcleo
    assert 60 * 20 * 10 in _volumenes(proyecto.abrir_sin_verificar(ruta))           # mientras no haya caché local
    assert _volumenes(proyecto.abrir(ruta)) == _volumenes(original)                 # recalcula: la caja vuelve a 30


def test_sin_codigo_legible_vale_como_antes(tmp_path, monkeypatch):
    monkeypatch.setattr(proyecto, "_huella_codigo", lambda: None)                   # app empaquetada: solo VERSION
    ruta, _ = _guardado(tmp_path, monkeypatch, version=proyecto.VERSION)
    assert 60 * 20 * 10 in _volumenes(proyecto.abrir(ruta))

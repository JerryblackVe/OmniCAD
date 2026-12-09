"""Contrato de clave de caché sin motor."""
from copy import deepcopy

import pytest

from omnicad import sdk_cache_nativa as cache


def registro():
    return {"plugin": "motor", "task": "calcular", "sha256": "a" * 64,
            "declaration": {"engine": "motor", "title": "Calcular"},
            "args": {"pasos": 5, "activo": True}, "config": {"precision": 3},
            "inputs": {"tabla": [10, "b" * 64]}}


def test_clave_canonica():
    r = registro()
    otra = dict(reversed(list(r.items())))
    otra["args"] = dict(reversed(list(r["args"].items())))
    otra.update(state="listo", cache_source="a" * 12)
    assert cache.clave(r) == cache.clave(otra)
    assert len(cache.clave(r)) == 64


@pytest.mark.parametrize("campo,valor", [
    ("plugin", "otro"), ("task", "otra"), ("sha256", "c" * 64),
    ("declaration", {"engine": "otro"}), ("args", {"pasos": 6}),
    ("config", {"precision": 4}), ("inputs", {"tabla": [10, "c" * 64]}),
    ("inputs", {"otra": [10, "b" * 64]}), ("inputs", {}),
    ("inputs", {"tabla": [11, "b" * 64]}),
])
def test_cambia_clave(campo, valor):
    r = registro()
    otro = deepcopy(r)
    otro[campo] = valor
    assert cache.clave(r) != cache.clave(otro)


def test_clave_unicode_y_orden_de_claves():
    r = registro()
    r["declaration"] = {"title": "Medición ñ 🚀", "engine": "motor", "config": {"ñ": "á", "lista": [1, "ß"]}}
    r["config"] = {"texto": "álgebra 中文", "número": 2}
    otro = deepcopy(r)
    otro["declaration"] = dict(reversed(list(otro["declaration"].items())))
    otro["declaration"]["config"] = dict(reversed(list(otro["declaration"]["config"].items())))
    otro["config"] = dict(reversed(list(otro["config"].items())))
    assert cache.clave(r) == cache.clave(otro)


def test_version_y_plataforma(monkeypatch):
    r = registro()
    original = cache.clave(r)
    monkeypatch.setattr(cache.platform, "machine", lambda: "otra")
    assert cache.clave(r) != original


def test_no_finitos():
    r = registro()
    r["args"]["pasos"] = float("nan")
    with pytest.raises(ValueError):
        cache.clave(r)


def test_adaptador(tmp_path):
    carpeta = tmp_path / "trabajo"
    carpeta.mkdir()
    e = cache.EjecucionReutilizada(carpeta)
    assert e.esperar() == "terminado" and e.progreso == 1
    e.cancelar()
    assert e.esperar() == "cancelado"
    e.descartar()
    assert not carpeta.exists()


def test_datos_solo_listo():
    r = {"cache_source": "a" * 12, "state": "corriendo"}
    assert cache.datos(r) == {}
    r["state"] = "listo"
    assert cache.datos(r) == {"cache_hit": True, "cache_source": "a" * 12}

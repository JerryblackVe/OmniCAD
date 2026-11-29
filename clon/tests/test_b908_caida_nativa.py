# -*- coding: utf-8 -*-
"""B-908: 1 de cada 8 aperturas de gatoRL el trabajador caía con 0xC0000005 y la ventana mostraba «No se pudo abrir»;
el banco FL-0 se tragaba ese cuadro y esperaba 300 s. Una caída nativa se reintenta una vez en un hijo nuevo, y el banco
corta apenas la ventana muestra un error."""
import importlib.util
import sys
import types
from pathlib import Path

import pytest

from omnicad.nucleo import aislado

RAIZ = Path(__file__).resolve().parents[2]
CAER = "os._exit(-1073741819) if os.name == 'nt' else os.kill(os.getpid(), 11)"


def _hijo(bandera, siempre=False):
    """Un hijo que cae con 0xC0000005 (la primera vez, o siempre) y si no deja una salida válida."""
    condicion = "True" if siempre else f"not os.path.exists({str(bandera)!r})"
    return lambda tarea, carpeta: [sys.executable, "-c", (
        f"import os, pathlib\nif {condicion}:\n    open({str(bandera)!r}, 'w').close(); {CAER}\n"
        f"pathlib.Path({str(carpeta)!r}, 'salida.json').write_text('{{\"listo\": 1}}')")]


@pytest.fixture
def sin_trabajador(monkeypatch):
    monkeypatch.setattr(aislado, "TRABAJADOR", False)       # un hijo de una sola tarea por llamada: usa `_comando`


def test_una_caida_nativa_se_reintenta_en_un_hijo_nuevo(monkeypatch, tmp_path, sin_trabajador):
    monkeypatch.setattr(aislado, "_comando", _hijo(tmp_path / "cayo"))
    assert aislado.correr_json("prevuelo_abrir", {"ruta": "x"}, 60) == {"listo": 1}
    assert (tmp_path / "cayo").is_file()        # el primer hijo cayó de verdad


def test_si_cae_de_nuevo_la_caida_llega_al_que_llamo(monkeypatch, tmp_path, sin_trabajador):
    monkeypatch.setattr(aislado, "_comando", _hijo(tmp_path / "cayo", siempre=True))
    with pytest.raises(aislado.CaidaNativa, match="error nativo"):
        aislado.correr_json("prevuelo_abrir", {"ruta": "x"}, 60)


def test_el_banco_corta_apenas_la_ventana_muestra_un_error():
    spec = importlib.util.spec_from_file_location("bench_fluidez_b908", RAIZ / "scripts" / "bench_fluidez.py")
    banco = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(banco)
    banco.QTest = types.SimpleNamespace(qWait=lambda ms: None)
    banco.sonda = types.SimpleNamespace(BLOQUEOS=[])
    banco.A = types.SimpleNamespace(ERRORES=[], MODALES=[("critical", "No se pudo abrir | el kernel cayó")])
    with pytest.raises(RuntimeError, match="No se pudo abrir"):
        banco._esperar(lambda: False, "abrir gatoRL", segundos=1)

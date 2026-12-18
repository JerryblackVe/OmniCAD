"""B-1314: un mensaje mal formado del plugin (`[1]`, o un `error` sin `k`) lanzaba `AttributeError`/`KeyError` crudo en quien dibuja
en vez de `ErrorPlugin`; ante un mensaje ilegible el lector no mataba el proceso; y el siguiente arranque pisaba el objeto de
trabajo (Windows) sin cerrar el anterior."""
import io
from types import SimpleNamespace

import pytest

from omnicad import sdk_codec as codec
from omnicad import sdk_proceso
from omnicad.sdk_proceso import Anfitrion, ErrorPlugin


def _anfitrion(tmp_path):
    a = Anfitrion("x", tmp_path, ())
    a.matados = []
    a.trabajo.matar = a.matados.append
    a._enviar = lambda m: None
    return a


def test_un_mensaje_que_no_es_un_objeto_mata_al_plugin_y_cierra_la_cola(tmp_path):
    a = _anfitrion(tmp_path)
    proceso = SimpleNamespace(stdout=io.BytesIO(codec.a_bytes([1])), stdin=io.BytesIO())
    a.proceso = proceso
    a._leer(proceso, a.cola)
    assert a.cola.get_nowait() is None
    assert a.matados == [proceso] and a.caido


def test_un_lector_viejo_no_corta_al_proceso_nuevo(tmp_path):
    a = _anfitrion(tmp_path)
    a.proceso = SimpleNamespace(stdout=None)                 # ya arrancó otro proceso en su lugar
    viejo = SimpleNamespace(stdout=io.BytesIO(codec.a_bytes([1])), stdin=io.BytesIO())
    a._leer(viejo, a.cola)
    assert a.matados == [] and a.caido is None


@pytest.mark.parametrize("error", [{}, {"m": "sin tipo"}, "texto", None, [1]])
def test_un_error_mal_formado_es_un_error_del_plugin(tmp_path, error):
    a = _anfitrion(tmp_path)
    a.cola.put({"re": 1, "error": error})
    with pytest.raises(ErrorPlugin):
        a._pedir("funcion", 5)


def test_un_error_de_operacion_sin_texto_sigue_siendo_de_operacion():
    from omnicad.timeline.operaciones import ErrorOperacion
    assert isinstance(sdk_proceso._error_de({"k": "ErrorOperacion"}), ErrorOperacion)


def test_un_arranque_nuevo_cierra_el_objeto_de_trabajo_anterior(monkeypatch):
    monkeypatch.setattr(sdk_proceso.sys, "platform", "linux")      # el camino de `lanzar` sin Windows; en Windows lanzaría un proceso de verdad
    cerrados = []
    trabajo = sdk_proceso._Trabajo()
    trabajo.job, trabajo._k32 = 7, SimpleNamespace(CloseHandle=cerrados.append)
    trabajo._crear_posix = lambda *a: SimpleNamespace(pid=1)
    trabajo.lanzar(["x"], None, {})
    assert cerrados == [7] and trabajo.job is None

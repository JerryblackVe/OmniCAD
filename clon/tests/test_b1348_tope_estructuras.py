"""B-1348: el tope del cable (64 MiB) cuenta bytes, no memoria: `[[],[],…]` ocupa unas 25 veces más ya decodificado (medido: 22 M de
`[]` = 64 MiB piden 1,5 GB y 2 s). Ahora un mensaje con demasiadas listas u objetos se rechaza antes de decodificarlo. Y un `log` que
no es texto ya no pasa por `str()` (armaba el texto entero de lo que mandara el hijo)."""
import io
import sys

import pytest

from omnicad import sdk_codec as codec
from omnicad import sdk_proceso


def _cable(datos: bytes):
    return io.BytesIO(len(datos).to_bytes(4, "big") + datos)


def test_un_mensaje_con_demasiadas_listas_se_rechaza_sin_decodificarlo(monkeypatch):
    monkeypatch.setattr(codec, "TOPE_ESTRUCTURAS", 10)
    with pytest.raises(codec.ErrorCodec, match="demasiadas listas"):
        codec.leer_mensaje(_cable(b"[" + b"[]," * 20 + b"[]]"))
    assert codec.leer_mensaje(_cable(b"[[],[],[]]")) == [[], [], []]
    assert codec.leer_mensaje(_cable(b'{"a":{"b":[1,2]}}')) == {"a": {"b": [1, 2]}}


def test_el_que_manda_tambien_lo_sabe_antes_de_escribir(monkeypatch):
    monkeypatch.setattr(codec, "TOPE_ESTRUCTURAS", 10)
    with pytest.raises(codec.ErrorCodec, match="demasiadas listas"):
        codec.a_bytes([[]] * 20)
    assert codec.a_bytes([[]] * 3)


def test_el_tope_real_deja_pasar_una_malla_grande():
    """4 M de listas son 4 M de triángulos de 3 vértices ([x,y,z]) = más de lo que un plugin manda en un mensaje."""
    assert codec.TOPE_ESTRUCTURAS >= 4_000_000
    datos = codec.a_bytes({"v": [[1.0, 2.0, 3.0]] * 200_000})
    assert codec.leer_mensaje(io.BytesIO(datos))["v"][0] == [1.0, 2.0, 3.0]


class _Cola:
    def put(self, *a):
        pass


@pytest.mark.skipif(sys.platform == "win32", reason="el proceso de prueba usa un grupo de procesos")
def test_un_log_que_no_es_texto_corta_al_plugin(tmp_path, caplog):
    import subprocess
    a = sdk_proceso.Anfitrion("x", tmp_path, ())
    p = subprocess.Popen([sys.executable, "-c", "pass"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    a.proceso = p
    p.stdout.close()
    p.stdout = io.BytesIO(codec.a_bytes({"log": [0, 20, ["no", "es", "texto"]]}))        # un `log` cuyo texto es una lista
    a._leer(p, sdk_proceso._ColaMedida())
    assert a.caido == "mandó un mensaje ilegible"
    assert "un log que no es texto" in caplog.text
    p.wait(5)
    p.stderr.close()

"""B-1323: el tope de la cola del hijo contaba mensajes (64), no bytes: con mensajes grandes eran GiB en la memoria de OmniCAD; y los
`log` no se recortaban de este lado. Ahora la cola tiene tope en bytes y el texto del `log` se corta a 4000 caracteres."""
import io
import logging
import queue

from omnicad import sdk_codec as codec
from omnicad import sdk_proceso
from omnicad.sdk_proceso import Anfitrion


class _Proceso:
    def __init__(self, mensajes):
        self.stdout = io.BytesIO(b"".join(codec.a_bytes(m) for m in mensajes))
        self.matado, self.pid = False, None

    def kill(self):
        self.matado = True


def _leer(tmp_path, mensajes):
    a = Anfitrion("x", tmp_path, ())
    a.proceso = p = _Proceso(mensajes)
    a._leer(p, a.cola)
    return a, p


def test_la_cola_corta_por_bytes_no_solo_por_cantidad(tmp_path, monkeypatch):
    monkeypatch.setattr(sdk_proceso, "TOPE_COLA_BYTES", 3 * 1024 * 1024)
    grande = {"re": 1, "x": "a" * (2 * 1024 * 1024)}
    a, p = _leer(tmp_path, [grande, grande])
    assert p.matado and "sin que se le pidiera" in a.caido
    assert 2 * 1024 * 1024 <= a.cola.bytes < 3 * 1024 * 1024        # el primero entró; el segundo no
    m = a.cola.get_nowait()
    assert m["x"] and a.cola.bytes == 0                                 # al recogerlo, la cuenta baja


def test_mensajes_chicos_siguen_pasando(tmp_path):
    a, p = _leer(tmp_path, [{"re": i} for i in range(10)])
    assert not p.matado and a.cola.qsize() == 11        # los 10 y el aviso de fin
    while True:
        try:
            a.cola.get_nowait()
        except queue.Empty:
            break
    assert a.cola.bytes == 0


def test_el_log_se_recorta_de_este_lado(tmp_path, caplog):
    with caplog.at_level(logging.DEBUG, logger="omnicad.plugin.x"):
        _leer(tmp_path, [{"log": ["n", 20, "y" * 1_000_000]}])
    textos = [r.getMessage() for r in caplog.records if r.name == "omnicad.plugin.x"]
    assert textos and all(len(t) <= 4000 for t in textos)

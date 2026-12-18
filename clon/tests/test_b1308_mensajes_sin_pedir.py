"""B-1308: un plugin que manda mensajes sin que se le pida nada llenaba la cola del anfitrión sin tope, y una salida de errores
sin salto de línea armaba una línea infinita. Ahora el lector descarta lo que no es `op` ni `re`, corta al plugin que acumula
demasiado sin que nadie lo recoja y lee los errores en trozos acotados."""
import io
from types import SimpleNamespace

from omnicad import sdk_codec as codec
from omnicad import sdk_proceso
from omnicad.sdk_proceso import Anfitrion


def _proceso(mensajes, stderr=b""):
    return SimpleNamespace(stdout=io.BytesIO(b"".join(codec.a_bytes(m) for m in mensajes)), stdin=io.BytesIO(), stderr=io.BytesIO(stderr))


def _anfitrion(tmp_path):
    a = Anfitrion("x", tmp_path, ())
    a.matados = []
    a.trabajo.matar = a.matados.append
    return a


def _leer(a, proceso):
    a.proceso = proceso                  # el proceso vigente del anfitrión: el lector solo corta a ese
    a._leer(proceso, a.cola)


def _vaciar(cola):
    return [cola.get_nowait() for _ in range(cola.qsize())]


def test_lo_que_no_es_op_ni_re_se_descarta(tmp_path):
    a = _anfitrion(tmp_path)
    basura = [{"basura": "x" * 100} for _ in range(5000)]
    _leer(a, _proceso(basura + [{"re": 1, "ok": 7}]))
    assert _vaciar(a.cola) == [{"re": 1, "ok": 7}, None]
    assert a.matados == []


def test_un_plugin_que_acumula_pedidos_sin_que_nadie_los_recoja_se_corta(tmp_path):
    a = _anfitrion(tmp_path)
    _leer(a, _proceso([{"op": "algo"}] * (sdk_proceso.TOPE_COLA * 3)))
    cola = _vaciar(a.cola)
    assert len(cola) <= sdk_proceso.TOPE_COLA + 1 and cola[-1] is None
    assert len(a.matados) == 1 and a.caido and "sin que se le pidiera" in a.caido


def test_los_errores_sin_salto_de_linea_se_leen_en_trozos(tmp_path):
    a = _anfitrion(tmp_path)
    a._leer_errores(_proceso([], stderr=b"e" * (1 << 20)))
    assert a.errores and max(len(t) for t in a.errores) <= sdk_proceso.TOPE_LINEA_ERROR

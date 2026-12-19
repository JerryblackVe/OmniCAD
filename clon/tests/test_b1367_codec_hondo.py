"""B-1367: una lista metida en otra miles de veces. Medido el 19/12: el códec daba `RecursionError` crudo desde ~1200 niveles y
`json.loads`, desde ~50000. Ahora es un `ErrorCodec` con mensaje claro, y el anfitrión sigue de pie (el plugin queda cortado o el pedido
vuelve como error de plugin, nunca un proceso caído)."""
import io
from types import SimpleNamespace

import pytest

from omnicad import sdk_codec as codec
from omnicad.sdk_proceso import Anfitrion, ErrorPlugin


def _hondo(n):
    v = x = []
    for _ in range(n):
        y = []
        x.append(y)
        x = y
    return v


@pytest.mark.parametrize("n", [1500, 5000, 100000])
def test_codificar_y_decodificar_dan_un_error_claro(n):
    for f in (codec.codificar, codec.decodificar):
        with pytest.raises(codec.ErrorCodec, match="hondura"):
            f(_hondo(n))


def test_lo_hondo_pero_razonable_sigue_pasando():
    v = _hondo(300)
    assert codec.decodificar(codec.codificar(v)) == v


def test_un_mensaje_de_1_millon_de_niveles_es_ilegible_y_no_un_recursion_error():
    crudo = b"[" * 1_000_000 + b"]" * 1_000_000
    with pytest.raises(codec.ErrorCodec, match="hondura"):
        codec.leer_mensaje(io.BytesIO(len(crudo).to_bytes(4, "big") + crudo))


def test_el_anfitrion_corta_al_plugin_que_manda_un_mensaje_hondo_y_no_se_cae(tmp_path):
    a = Anfitrion("x", tmp_path, ())
    a.matados = []
    a.trabajo.matar = a.matados.append
    crudo = b"[" * 200_000 + b"]" * 200_000
    proceso = SimpleNamespace(stdout=io.BytesIO(len(crudo).to_bytes(4, "big") + crudo), stdin=io.BytesIO())
    a.proceso = proceso
    a._leer(proceso, a.cola)
    assert a.cola.get_nowait() is None and a.matados == [proceso]


def test_el_anfitrion_convierte_un_dato_hondo_del_plugin_en_error_de_plugin(tmp_path):
    a = Anfitrion("x", tmp_path, ())
    with pytest.raises(ErrorPlugin, match="hondura"):
        a._dec(_hondo(5000))

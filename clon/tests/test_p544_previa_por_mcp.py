"""P-544: `send_plugin_input` con `card` devuelve la previa dibujada: lo que la `vista` del plugin pintaría con esos valores."""
import pytest

from omnicad import api, sdk
from test_sdk_ejemplos import activar  # noqa: F401  (fixture)

PILAR = "plugin_pilar__pilar_v1"


def _previa(sesion, valores):
    r = api.llamar(sesion, "send_plugin_input", {"events": [{"tecla": "A"}], "card": {"command": PILAR, "values": valores}})
    assert r["ok"], r
    return r["result"]["card"]["preview"]


def test_la_previa_trae_los_dibujos_con_las_expresiones_ya_en_mm(activar):  # noqa: F811
    activar("10_visor_y_boceto")
    previa = _previa(api.Sesion(), {"alto": "30 mm", "radio": "2 mm * 3"})
    assert previa["error"] is None
    circulo, medida = previa["drawings"]
    assert circulo["tipo"] == "Circunferencia" and circulo["radio"] == pytest.approx(6) and circulo["centro"][2] == pytest.approx(30)
    assert medida["tipo"] == "Medida" and medida["texto"] == "30 mm"


def test_sin_guias_la_vista_no_dibuja_y_un_fallo_de_la_vista_se_dice(activar, monkeypatch):  # noqa: F811
    activar("10_visor_y_boceto")
    sesion = api.Sesion()
    assert _previa(sesion, {"guias": False}) == {"drawings": [], "buttons": [], "error": None}
    monkeypatch.setitem(sdk.VISTAS, PILAR, lambda valores, estado: 1 / 0)
    previa = _previa(sesion, {})
    assert previa["drawings"] == [] and "La vista del plugin falló" in previa["error"]

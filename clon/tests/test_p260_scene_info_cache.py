"""P-260: get_scene_info recuerda volumen, área y caja de cada forma (Brazo Robótico, 257 cuerpos: 7,4 → 0,01 s). Un
cuerpo que cambia tiene otra forma y se vuelve a medir; si la caché falla, se mide por el camino normal."""
from omnicad import api
from omnicad.api import herramientas_documento as H
from omnicad.nucleo import geometria as geo


def _cuerpo(r):
    return next(b for b in r["result"]["bodies"] if b["name"] == "Caja")


def _sesion():
    s = api.Sesion()
    for paso, a in (("create_box", dict(length=20, width=10, height=5, name="Caja")),
                    ("create_cylinder", dict(height=5, diameter=4, x=5, y=5, operation="cut", target="Caja"))):
        assert api.llamar(s, paso, a)["ok"]
    return s


def test_p260_no_vuelve_a_medir_y_sigue_al_cambio(monkeypatch):
    s = _sesion()                                    # la caja ya está cortada por un paso anterior
    primera = api.llamar(s, "get_scene_info", {})
    medidas = []
    original = geo.volumen
    monkeypatch.setattr(geo, "volumen", lambda f: medidas.append(f) or original(f))
    assert api.llamar(s, "get_scene_info", {}) == primera and medidas == []
    assert api.llamar(s, "create_cylinder", dict(height=5, diameter=2, x=-5, y=0, operation="cut", target="Caja"))["ok"]
    medidas.clear()                                  # el corte mide lo suyo
    nuevo = _cuerpo(api.llamar(s, "get_scene_info", {}))
    assert len(medidas) == 1
    assert nuevo["volume"] == H._r_chico(original(s.cuerpo("Caja").forma))        # el camino normal
    assert nuevo["volume"] < _cuerpo(primera)["volume"]


def test_p260_cache_rota_cae_al_camino_normal(monkeypatch):
    s = _sesion()
    esperado = api.llamar(s, "get_scene_info", {})

    class Rota:
        def get(self, *a):
            raise RuntimeError("caché rota")

        def __setitem__(self, *a):
            raise RuntimeError("caché rota")

    monkeypatch.setattr(H, "_MEDIDAS", Rota())
    assert api.llamar(s, "get_scene_info", {}) == esperado

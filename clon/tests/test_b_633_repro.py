"""B-633/B-634: operaciones sobre una solevación de rectángulo a círculo."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo, revision


def _ok(sesion, herramienta, **args):
    r = api.llamar(sesion, herramienta, args)
    assert r["ok"], r.get("mensaje", r)
    return r["result"]


def _pieza(superficie, *, circulo_primero=False):
    s = api.Sesion()
    circulo = ("draw_circle", dict(center_x=0, center_y=0, radius=42))
    rectangulo = ("draw_rectangle", dict(center_x=0, center_y=0, width=80, height=36, center_diagonals=True))
    primero, segundo = (circulo, rectangulo) if circulo_primero else (rectangulo, circulo)
    _ok(s, "create_sketch", plane="XY", name="Boceto1")
    _ok(s, primero[0], **primero[1])
    _ok(s, "create_construction_plane", plane="XY", offset=83.38, name="Plano1")
    _ok(s, "create_sketch", plane="Plano1", name="Boceto2")
    _ok(s, segundo[0], **segundo[1])
    perfiles = [{"sketch": nombre, "profile": 0} for nombre in ("Boceto1", "Boceto2")]
    if superficie:
        r = _ok(s, "create_surface_loft", profiles=perfiles)
    else:
        r = _ok(s, "loft", sections=perfiles)
    return s, r["bodies_created"][0]["id"]


def test_engrosar_solevacion():
    s, cid = _pieza(superficie=True)
    r = _ok(s, "thicken", faces=cid, thickness=2)
    forma = s.cuerpo(r["bodies_created"][0]["id"]).forma
    assert len(geo.solidos(forma)) == 1 and geo.es_valida(forma) and geo.volumen_exacto(forma) > 0


def test_b1062_engrosar_circulo_a_rectangulo_conserva_volumen_y_cruces(monkeypatch):
    s, cid = _pieza(superficie=True, circulo_primero=True)
    assert geo.es_forma_libre(s.cuerpo(cid).forma)
    revisar = revision._autointersecciones_seguras
    revisiones = []

    def registrar(forma, limite, plazo):
        resultado = revisar(forma, limite, plazo)
        revisiones.append(resultado)
        return resultado

    monkeypatch.setattr(revision, "_autointersecciones_seguras", registrar)
    r = _ok(s, "thicken", faces=cid, thickness=2)
    forma = s.cuerpo(r["bodies_created"][0]["id"]).forma
    assert len(geo.solidos(forma)) == 1 and geo.es_valida(forma)
    assert geo.volumen(forma) == pytest.approx(41957.629328483745, rel=1e-6)
    assert revisiones == [(0, [], True)]


# B-634/B-850: fallaba solo si antes corría el engrosado en el mismo proceso (el xfail strict dio XPASS
# con el arreglo: el offset de Engrosar envenenaba los perfiles cacheados).
def test_vaciar_tapa_circular():
    s, cid = _pieza(superficie=False)
    antes = geo.volumen_exacto(s.cuerpo(cid).forma)
    _ok(s, "shell", body=cid, faces="+Z", thickness=1, direction="inside")
    forma = s.cuerpo(cid).forma
    assert geo.es_valida(forma) and 0 < geo.volumen_exacto(forma) < antes

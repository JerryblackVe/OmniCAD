"""B-2170: Vaciado hacia afuera con la boca empalmada. Con «Cadena tangente» (de fábrica) daba error, y sin ella el labio
quedaba en punta. Volúmenes de Fusion (API, 24/12/2026)."""

import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _ok(s, herramienta, **args):
    r = api.llamar(s, herramienta, args)
    assert r["ok"], r
    return r


def _caja(radio=4):
    s = api.Sesion()
    _ok(s, "create_box", length=40, width=30, height=20, anchor="corner")
    _ok(s, "fillet", body="Cuerpo1", edges=">Z", radius=radio)
    return s


def _cilindro():
    s = api.Sesion()
    _ok(s, "create_cylinder", radius=15, height=20)
    _ok(s, "fillet", body="Cuerpo1", edges=">Z", radius=4)
    return s


def _volumen(s):
    return geo.volumen_exacto(s.cuerpo("Cuerpo1").forma)


@pytest.mark.parametrize("cadena", [True, False])
@pytest.mark.parametrize("pieza,t,esquinas,volumen", [
    (_caja, 1, "sharp", 4574.07), (_caja, 2, "sharp", 9829.79), (_caja, 1, "rounded", 4525.65),
    (_cilindro, 1, "sharp", 2978.78), (_cilindro, 2, "sharp", 6436.84), (_cilindro, 2, "rounded", 6347.56),
])
def test_b2170_la_pared_sube_hasta_cerrar_el_labio(pieza, t, esquinas, volumen, cadena):
    s = pieza()
    alto = geo.caja_envolvente(s.cuerpo("Cuerpo1").forma)[1][2]
    r = _ok(s, "shell", body="Cuerpo1", faces=">Z", thickness=t, direction="outside", corners=esquinas,
            tangent_chain=cadena)
    assert _volumen(s) == pytest.approx(volumen, rel=1e-4)
    assert geo.caja_envolvente(s.cuerpo("Cuerpo1").forma)[1][2] == pytest.approx(alto + t, abs=1e-4)
    assert any("Sin Cadena tangente" in str(a) for a in r.get("avisos", [])) is cadena


def test_b2170_lo_guardado_abre_igual_y_avisa():
    s = _cilindro()
    _ok(s, "shell", body="Cuerpo1", faces=">Z", thickness=1, direction="outside", tangent_chain=False)
    s.doc.operaciones[-1].p["version_vaciado"] = 2
    _ok(s, "recompute_all")
    assert _volumen(s) == pytest.approx(2822.87, rel=1e-4)
    assert "Labio en punta" in s.doc.resultados[-1].mensaje


def test_b2263_sin_cadena_en_la_caja_toda_empalmada():
    """B-2263: el reintento sin cadena va sobre una copia, y ahí la base quedaba sin invertir."""
    s = api.Sesion()
    _ok(s, "create_box", length=40, width=30, height=20, anchor="corner")
    _ok(s, "fillet", body="Cuerpo1", edges="all", radius=3)
    tapas = [f["id"] for d in (">Z", "<Z") for f in _ok(s, "find_faces", body="Cuerpo1", selector=d)["result"]["faces"]]
    r = _ok(s, "shell", body="Cuerpo1", faces=tapas, thickness=1)
    assert _volumen(s) == pytest.approx(2834.56, rel=1e-4)
    assert any("Sin Cadena tangente" in str(a) for a in r.get("avisos", []))

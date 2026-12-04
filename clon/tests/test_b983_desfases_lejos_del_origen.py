"""B-983 (B-974 en la VPS): Pulsar/tirar, Desfase de superficie y la lámina engrosada (`_engrosar_lamina`) de un perno con ranura no
dependen de DÓNDE está el cuerpo. Medido el 4/12 en la VPS (x = 0–580 cada 20 mm): dan lo mismo sin el respaldo de
B-969 (`solidos_modificar._en_el_origen`); el test lo deja fijo."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear_volumenes as sv

LEJOS = (160, 440, 540)


def _perno(x):
    """Cilindro Ø10 × 20 en `x` con una ranura de 2 mm cortada en la cabeza (cuerpo ya modificado por un paso)."""
    s = api.Sesion()
    for paso, a in (("create_cylinder", dict(height=20, diameter=10, x=x, name="Perno")),
                    ("create_box", dict(length=2, width=12, height=3, x=x, z=17, operation="cut", target="Perno"))):
        assert api.llamar(s, paso, a)["ok"]
    return s


def _medir(forma):
    assert geo.es_valida(forma)
    return round(geo.volumen_exacto(forma) if geo.solidos(forma) else geo.area(forma), 3)


def _api(x, nombre, args):
    s = _perno(x)
    r = api.llamar(s, nombre, args)
    assert r["ok"], (x, r)
    cuerpos = r["result"]["bodies_created"] or r["result"]["bodies_modified"]
    return sorted(_medir(s.cuerpo(c["id"]).forma) for c in cuerpos)


def _lamina(x, direccion):
    caras = geo.caras(_perno(x).cuerpo("Perno").forma)
    return _medir(sv.engrosar(caras[:2], 0.2, direccion=direccion))


@pytest.mark.parametrize("medir", [
    lambda x: _api(x, "offset_faces", dict(faces="Perno/F3", distance=0.2, body="Perno")),     # _desfase_kernel
    lambda x: _api(x, "offset_surface", dict(faces="Perno/F1", distance=0.2, offset_type="rounded", body="Perno")),
    lambda x: _lamina(x, "un_lado"),
    lambda x: _lamina(x, "simetrica"),
], ids=["pulsar_tirar", "desfase_superficie", "lamina", "lamina_simetrica"])
def test_b983_desfase_igual_en_cualquier_x(medir):
    en_el_origen = medir(0)
    for x in LEJOS:
        assert medir(x) == pytest.approx(en_el_origen, rel=1e-3), x

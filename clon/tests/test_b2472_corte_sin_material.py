"""B-2472: un «Cortar» que no quita material (la distancia sale de la cara) avisa en un renglón."""
import pytest

from omnicad import api

AVISO = "El corte no quitó material"


def _taladro(reverse, **extra):
    s = api.Sesion()
    api.llamar(s, "create_box", {"length": 40, "width": 30, "height": 20})
    api.llamar(s, "create_sketch", {"plane": "+Z", "name": "B"})
    api.llamar(s, "draw_circle", {"sketch": "B", "radius": 5})
    args = {"sketch": "B", "distance": 5, "operation": "cut", **extra}
    if reverse is not None:
        args["reverse"] = reverse
    r = api.llamar(s, "extrude", args)
    assert r["ok"], r
    volumen = sum(geo_vol(c) for c in s.doc.estado_final.cuerpos.values())
    return volumen, r.get("avisos") or []


def geo_vol(cuerpo):
    from omnicad.nucleo import geometria as geo
    return geo.volumen_exacto(cuerpo.forma)


def test_corte_hacia_afuera_no_cambia_nada_y_avisa():
    volumen, avisos = _taladro(False)
    assert volumen == pytest.approx(40 * 30 * 20)
    assert any(AVISO in a for a in avisos), avisos


@pytest.mark.parametrize("reverse", [None, True])
def test_corte_hacia_el_material_corta_sin_aviso(reverse):
    volumen, avisos = _taladro(reverse)
    assert volumen == pytest.approx(40 * 30 * 20 - 3.14159265 * 25 * 5, rel=1e-6)
    assert not any(AVISO in a for a in avisos), avisos


def test_un_corte_minimo_no_avisa():
    """Un agujero mucho menor que la tolerancia vieja (1e-6 del cuerpo) sigue contando como corte."""
    _volumen, avisos = _taladro(None, distance=0.0001)
    assert not any(AVISO in a for a in avisos), avisos


def test_con_objetivo_elegido_tambien_avisa():
    """Con «Objetos para cortar», la herramienta apoyada en la cara toca el cuerpo: tampoco quedaba aviso."""
    volumen, avisos = _taladro(False, target="Cuerpo1")
    assert volumen == pytest.approx(40 * 30 * 20)
    assert any(AVISO in a for a in avisos), avisos

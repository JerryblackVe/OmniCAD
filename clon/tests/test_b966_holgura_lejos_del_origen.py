"""B-966: Cortar con holgura un perno con ranura (no es prisma: va el desfase 3D) no depende de DÓNDE está."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


@pytest.fixture
def prefs(monkeypatch, tmp_path):
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", str(tmp_path / "prefs.ini"))


def _molde_cortado(x, holgura):
    """Cilindro Ø40 con un perno Ø10 con ranura en la cabeza, coaxial en `x`; Cortar con «Dejar holgura» (Metálica:
    `holgura` por lado). Devuelve la forma del molde."""
    s = api.Sesion()
    pasos = [("set_preference", dict(key="impresion/holgura_mm", value=holgura)),
             ("create_cylinder", dict(height=20, diameter=40, x=x, name="Molde")),
             ("create_cylinder", dict(height=20, diameter=10, x=x, name="Perno")),
             ("create_box", dict(length=2, width=12, height=3, x=x, z=17, operation="cut", target="Perno")),
             ("boolean_operation", dict(target="Molde", tools=["Perno"], operation="cut", keep_tools=True,
                                        print_clearance="general", other_part="metal"))]
    for nombre, args in pasos:
        r = api.llamar(s, nombre, args)
        assert r["ok"], (x, holgura, r)
    return s.cuerpo("Molde").forma


@pytest.mark.parametrize("holgura", [0.075, 0.15, 0.2])
def test_b966_perno_con_ranura_corta_igual_en_cualquier_x(prefs, holgura):
    esperado = geo.volumen_exacto(_molde_cortado(0, holgura))       # en el origen siempre anduvo
    for x in range(420, 601, 20):
        molde = _molde_cortado(x, holgura)
        assert geo.es_valida(molde), x
        assert geo.volumen_exacto(molde) == pytest.approx(esperado, rel=1e-7), x

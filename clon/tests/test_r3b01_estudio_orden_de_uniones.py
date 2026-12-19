"""R3-B01: el estudio de movimiento (`motion_study_pose`) daba otra pose que `drive_joint` según el orden en que se
crearon las uniones: si la unión del hijo (Dedo) se creaba antes que la del padre (Brazo), el padre se quedaba con el
movimiento del hijo y el dedo no se movía."""
import itertools

import numpy as np
import pytest

from omnicad import api

# Mando (-30), Brazo (0) y Dedo (30, hijo de Brazo); M gira 30° y arrastra a Brazo (P) en 1:1 y a Dedo (E) al revés.
# Brazo gira +30° alrededor de su eje (x=0) y Dedo -30° alrededor del suyo, que se movió con Brazo a (25,98; 15):
# el giro neto de Dedo es 0 y su traslación es (25,98; 15) − (30; 0).
ESPERADO = [30 * (np.cos(np.radians(30)) - 1), 30 * np.sin(np.radians(30)), 0.0]


def _armar(orden_uniones, padre_del_dedo="Brazo"):
    s = api.Sesion()

    def llamar(herramienta, **args):
        r = api.llamar(s, herramienta, args)
        assert r["ok"], r
        return r["result"]

    for x, nombre, padre in [(-30, "Mando", None), (0, "Brazo", None), (30, "Dedo", padre_del_dedo)]:
        llamar("create_cylinder", name="C_" + nombre, x=x, diameter=10, height=5)
        llamar("create_component", name=nombre, bodies=["C_" + nombre], parent=padre)
    piezas = {"M": "Mando", "P": "Brazo", "E": "Dedo"}
    for j in orden_uniones:
        llamar("create_as_built_joint", name=j, origin=">Z", body="C_" + piezas[j],
               component2="Brazo" if j == "E" else None, joint_type="revolute")
    llamar("create_motion_link", joint1="M", joint2="P", ratio=1)
    llamar("create_motion_link", joint1="M", joint2="E", reverse=True)
    return s, llamar


def _dedo(resultado):
    return next(c["translation"] for c in resultado["components"] if c["name"] == "Dedo")


@pytest.mark.parametrize("padre", ["Brazo", None])
@pytest.mark.parametrize("orden", ["".join(p) for p in itertools.permutations("MPE")])
def test_r3b01_estudio_igual_a_accionar_en_cualquier_orden(orden, padre):
    s, llamar = _armar(orden, padre)
    estudio = llamar("motion_study_pose", values={"M": 30})
    llamar("drive_joint", joint="M", rotation=30)
    real = llamar("get_assembly")
    assert _dedo(real) == pytest.approx(ESPERADO, abs=1e-3)
    assert _dedo(estudio) == pytest.approx(ESPERADO, abs=1e-3)


def test_r3b02_vinculo_antes_de_la_union_hija_no_avisa_ni_cambia_el_signo():
    """R3-B02 (y el signo de R3-B01 en el reporte): con el vínculo M→P creado ANTES de la unión E del dedo, la
    unión E no avisa «Otra unión ya mueve el componente 1» y accionar da lo mismo que el estudio. Lo arregló B-1246/B-1247."""
    s = api.Sesion()

    def llamar(herramienta, **args):
        r = api.llamar(s, herramienta, args)
        assert r["ok"], r
        return r["result"]

    for x, nombre, padre in [(-30, "Mando", None), (0, "Brazo", None), (30, "Dedo", "Brazo")]:
        llamar("create_cylinder", name="C_" + nombre, x=x, diameter=10, height=5)
        llamar("create_component", name=nombre, bodies=["C_" + nombre], parent=padre)
    for j, pieza in [("M", "Mando"), ("P", "Brazo")]:
        llamar("create_as_built_joint", name=j, origin=">Z", body="C_" + pieza, joint_type="revolute")
    llamar("create_motion_link", joint1="M", joint2="P", ratio=1)
    llamar("create_as_built_joint", name="E", origin=">Z", body="C_Dedo", component2="Brazo", joint_type="revolute")
    llamar("create_motion_link", joint1="M", joint2="E", reverse=True)
    estudio = llamar("motion_study_pose", values={"M": 30})
    llamar("drive_joint", joint="M", rotation=30)
    real = llamar("get_assembly")
    assert _dedo(real) == pytest.approx(ESPERADO, abs=1e-3)
    assert _dedo(estudio) == pytest.approx(ESPERADO, abs=1e-3)
    assert [j["message"] for j in real["joints"] if j["message"]] == []

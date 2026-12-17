"""B-1246 / B-1247: el marco de una unión viaja con su componente 2 cuando un paso posterior lo mueve.

Brazo (raíz) con su hijo Dedo: E une el Dedo al Brazo «como está» y un vínculo M→E deshace el giro que hereda
del vínculo M→P. Declarando M→P después de E, E giraba alrededor de su marco viejo; declarándolo antes, avisaba
«Otra unión ya mueve el componente 1» por el movimiento heredado del padre."""
import numpy as np
import pytest

from omnicad import api
from omnicad.timeline.ops_ensamblar import _rot, _tras, poses_de_componentes

AVISO = "Otra unión ya mueve"


def _llamar(s, herramienta, **args):
    r = api.llamar(s, herramienta, args)
    assert r["ok"], r
    return r["result"]


def _piezas(s, piezas):
    for x, nombre, padre in piezas:
        _llamar(s, "create_cylinder", name="C_" + nombre, x=x, diameter=10, height=5)
        _llamar(s, "create_component", name=nombre, bodies=["C_" + nombre], parent=padre)


def _union(s, nombre, pieza, con=None):
    _llamar(s, "create_as_built_joint", name=nombre, origin=">Z", body="C_" + pieza, component2=con,
            joint_type="revolute")


def _pinza(vinculo_antes, base=False, padre="Brazo", dedo_primero=False):
    s = api.Sesion()
    _piezas(s, ([(-60, "Base", None)] if base else [])
            + [(-30, "Mando", None), (0, "Brazo", "Base" if base else None), (30, "Dedo", padre)])
    if base:
        _union(s, "B", "Base")
    _union(s, "M", "Mando")
    _union(s, "P", "Brazo", "Base" if base else None)
    if vinculo_antes:
        _llamar(s, "create_motion_link", joint1="M", joint2="P", ratio=1)
    _union(s, "E", "Dedo", "Brazo")
    vinculos = [] if vinculo_antes else [("P", False)]
    vinculos.insert(0 if dedo_primero else len(vinculos), ("E", True))
    for otra, invertido in vinculos:
        _llamar(s, "create_motion_link", joint1="M", joint2=otra, reverse=invertido)
    return s


def _matrices(s):
    return {d["nombre"]: np.asarray(d["matriz"], float) for d in s.doc.estado_final.componentes.values()}


def _estudio(s, **valores):
    estado = s.doc.estado_final
    ids = {u["nombre"]: k for k, u in estado.uniones.items()}
    poses = poses_de_componentes(estado, {ids[n]: {"giro": v} for n, v in valores.items()})
    return {d["nombre"]: poses.get(k, np.identity(4)) @ np.asarray(d["matriz"], float)
            for k, d in estado.componentes.items()}


def _dedo(giro, base=0.0):
    """El Dedo sigue la punta del Brazo (a 30 mm) sin girar respecto de la base."""
    a = np.radians(giro)
    ejex = -60.0 if base else 0.0      # la base gira alrededor de su propio eje
    return (_tras([ejex, 0, 0]) @ _rot(2, base) @ _tras([-ejex, 0, 0])
            @ _tras([30 * np.cos(a) - 30, 30 * np.sin(a), 0]))


def _sin_aviso(s):
    assert not [j["message"] for j in _llamar(s, "get_assembly")["joints"] if AVISO in (j["message"] or "")]


@pytest.mark.parametrize("padre", ["Brazo", None])      # hijo del Brazo, o suelto y solo unido a él
@pytest.mark.parametrize("vinculo_antes, dedo_primero", [(False, False), (False, True), (True, False)])
def test_estudio_y_accionar_dan_lo_mismo_en_los_dos_ordenes(vinculo_antes, dedo_primero, padre):
    s = _pinza(vinculo_antes, padre=padre, dedo_primero=dedo_primero)
    for giro in (30, -45):
        estudio = _estudio(s, M=giro)
        _llamar(s, "drive_joint", joint="M", rotation=giro)
        real = _matrices(s)
        np.testing.assert_allclose(real["Dedo"], _dedo(giro), atol=1e-7)
        for nombre, m in real.items():
            np.testing.assert_allclose(estudio[nombre], m, atol=1e-7, err_msg=nombre)
        _sin_aviso(s)


@pytest.mark.parametrize("vinculo_antes", [False, True])
def test_con_la_base_girada(vinculo_antes):
    s = _pinza(vinculo_antes, base=True)
    _llamar(s, "drive_joint", joint="B", rotation=40)
    _llamar(s, "drive_joint", joint="M", rotation=-25)
    np.testing.assert_allclose(_matrices(s)["Dedo"], _dedo(-25, 40), atol=1e-7)
    estudio = _estudio(s, B=70, M=20)
    _llamar(s, "drive_joint", joint="B", rotation=70)
    _llamar(s, "drive_joint", joint="M", rotation=20)
    for nombre, m in _matrices(s).items():
        np.testing.assert_allclose(estudio[nombre], m, atol=1e-7, err_msg=nombre)
    _sin_aviso(s)


def test_el_hijo_arrastrado_por_su_padre_no_avisa():
    s = api.Sesion()
    _piezas(s, [(0, "Brazo", None), (30, "Dedo", "Brazo")])
    _union(s, "P", "Brazo")
    _union(s, "E", "Dedo", "Brazo")
    _llamar(s, "drive_joint", joint="P", rotation=30)
    _sin_aviso(s)


@pytest.mark.parametrize("padre", [None, "Brazo"])
def test_dos_accionamientos_distintos_si_avisan(padre):
    s = api.Sesion()
    _piezas(s, [(0, "Brazo", None), (30, "Dedo", padre)])
    _union(s, "D", "Dedo")
    _union(s, "E", "Dedo", "Brazo")
    _llamar(s, "drive_joint", joint="D", rotation=30)
    assert [j for j in _llamar(s, "get_assembly")["joints"] if AVISO in (j["message"] or "")]

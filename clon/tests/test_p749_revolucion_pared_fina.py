"""P-749: `revolve` de MCP/CLI tiene pared fina, con los mismos nombres que `extrude`."""
import math

import pytest

from omnicad.api import llamar
from omnicad.api.sesion import Sesion
from omnicad.nucleo import geometria as geo


def _ok(sesion, herramienta, **argumentos):
    r = llamar(sesion, herramienta, argumentos)
    assert r["ok"], r
    return r["result"]


def _boceto():
    """Rectángulo de 10 × 20 que arranca a 30 del eje Y."""
    sesion = Sesion()
    _ok(sesion, "create_sketch", plane="XY", name="B1")
    _ok(sesion, "draw_rectangle", x1=30, y1=0, x2=40, y2=20)
    return sesion


def _volumen(sesion):
    (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
    assert geo.es_valida(cuerpo.forma)
    return geo.volumen(cuerpo.forma)


# Pappus: área de la pared × recorrido de su centro (x = 35 en los tres lados)
@pytest.mark.parametrize("lado, area", [("side1", 12 * 22 - 200), ("side2", 200 - 8 * 18), ("center", 11 * 21 - 9 * 19)])
@pytest.mark.parametrize("angulo", [360, 90])
def test_p749_la_pared_girada_mide_lo_pedido(lado, area, angulo):
    sesion = _boceto()
    _ok(sesion, "revolve", sketch="B1", profile="largest", axis="y", angle=angulo, thin=True, wall_thickness=1,
        wall_location=lado)
    assert _volumen(sesion) == pytest.approx(area * 35 * math.radians(angulo), rel=1e-6)


def test_p749_sin_espesor_va_1_mm_y_el_espesor_no_puede_ser_negativo():
    sesion = _boceto()
    r = llamar(sesion, "revolve", {"sketch": "B1", "profile": 0, "axis": "y", "thin": True, "wall_thickness": -1})
    assert not r["ok"] and "wall_thickness" in r["mensaje"]
    _ok(sesion, "revolve", sketch="B1", profile="largest", axis="y", thin=True)
    assert _volumen(sesion) == pytest.approx((12 * 22 - 200) * 35 * math.tau, rel=1e-6)


def test_p749_editar_en_la_ventana_no_borra_la_pared():
    from omnicad.ui.comando import ContextoComando
    from omnicad.ui.comandos.solido import Revolucion

    sesion = _boceto()
    _ok(sesion, "revolve", sketch="B1", profile="largest", axis="y", thin=True, wall_thickness=2, wall_location="center")
    op = sesion.doc.operaciones[-1]
    ctx = ContextoComando(sesion.doc, op=op)
    refs = [{"ref": {"tipo": "perfil", "boceto": op.p["boceto"], **r}} for r in op.p["perfiles"]]
    v = {"perfiles": refs, "eje": [{"ref": op.p["eje_ref"]}],
         "extension": "angulo", "direccion": "un_lado", "angulo": "180 deg", "angulo2": "90 deg", "invertir": False,
         "operacion": "nuevo", "objetivos": [], "proyectar_eje": True}
    nueva = Revolucion().construir(v, ctx)
    assert (nueva.p["tipo"], nueva.p["espesor"], nueva.p["ubicacion"]) == ("delgada", "2.0", "centro")

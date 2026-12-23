"""SOLIDO-33: B-2006 (esquinas redondeadas sin aviso)."""
import math

from test_solido23_solevacion_receta_vieja import Sesion, _curva, _ok, _perfil

from omnicad.nucleo import superficies as sfc


def _poligonos_con_riel():
    """Triángulo (z=0) y hexágono (z=40) de radio 10 con un riel curvo."""
    sesion = Sesion()
    secciones = []
    for z, lados in ((0, 3), (40, 6)):
        puntos = [[10 * math.cos(2 * math.pi * i / lados), 10 * math.sin(2 * math.pi * i / lados)] for i in range(lados)]
        plano = _ok(sesion, "create_construction_plane", plane="XY", offset=z)["plane"]["id"] if z else "XY"
        secciones.append(_ok(sesion, "sketch_from_spec", plane=plano, entities=[
            {"type": "line", "start": a, "end": b} for a, b in zip(puntos, puntos[1:] + puntos[:1], strict=True)
        ])["sketch"]["id"])
    riel = _ok(sesion, "sketch_from_spec", plane="XZ",
               entities=[{"type": "spline", "points": [[10, 0], [13, 20], [10, 40]]}])["sketch"]["id"]
    return sesion, {"secciones": [_perfil(sesion, b) for b in secciones], "carriles": [_curva(sesion, riel)]}


def test_b2006_el_contorno_liso_de_respaldo_avisa(monkeypatch):
    """Ninguna entrada probada hace fallar hoy el contorno partido por esquinas: se le hace fallar el primer intento."""
    sesion, params = _poligonos_con_riel()
    sin_falla = _ok(sesion, "run_operation", type="solevacion", params=params)
    assert sin_falla["status"] == "ok", sin_falla
    sfc._iniciar_opencascade()
    real, intentos = sfc.BRepOffsetAPI_ThruSections, []

    class Falla:
        def __init__(self, *a):
            self.real = real(*a)
            intentos.append(self)

        def __getattr__(self, nombre):
            return getattr(self.real, nombre)

        def IsDone(self):
            return self is not intentos[0] and self.real.IsDone()

    monkeypatch.setattr(sfc, "BRepOffsetAPI_ThruSections", Falla)
    sesion, params = _poligonos_con_riel()
    liso = _ok(sesion, "run_operation", type="solevacion", params=params)
    assert len(intentos) == 2
    assert liso["status"] == "aviso" and sfc.ESQUINAS_REDONDEADAS in str(liso), liso
    assert len(sfc.ESQUINAS_REDONDEADAS) <= 45

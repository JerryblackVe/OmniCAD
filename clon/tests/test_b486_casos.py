# -*- coding: utf-8 -*-
"""B-486 (auditoría por API de E11): casos de Crear y Superficie que se aceptaban o rechazaban mal."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _sesion(*pasos):
    s = api.Sesion()
    for nombre, args in pasos:
        r = api.llamar(s, nombre, args)
        assert r["ok"], (nombre, r)
    return s


def _rectangulo(*antes):
    return _sesion(*antes, ("create_sketch", {"plane": "XY", "name": "T"}),
                   ("draw_rectangle", {"x1": 0, "y1": 0, "x2": 10, "y2": 5}))


def _superficie():
    return _sesion(("create_sketch", {"plane": "XY", "name": "T"}),
                   ("draw_line", {"start_x": -20, "start_y": 0, "end_x": 20, "end_y": 0}),
                   ("create_surface_extrude", {"profiles": {"sketch": "T", "curve": [3]}, "distance": 10}))


def _caja():
    return _sesion(("create_box", {"length": 10, "width": 10, "height": 10, "name": "c"}))


def _ruta():
    return _sesion(("create_box", {"length": 2, "width": 2, "height": 2, "name": "c"}),
                   ("create_sketch", {"plane": "XY", "name": "R"}),
                   ("draw_line", {"start_x": 0, "start_y": 0, "end_x": 50, "end_y": 0}))


def _nombre(s):
    return next(iter(s.doc.estado_final.cuerpos.values())).nombre


@pytest.mark.parametrize("armar, herramienta, args, mensaje", [
    (_rectangulo, "extrude", {"sketch": "T", "thin": True, "wall_thickness": 6, "wall_location": "side2"},
     "La pared no entra"),
    (_caja, "create_hole", {"face": ">Z", "diameter": 4, "depth": 8, "hole_type": "countersink",
                            "countersink_diameter": 8, "countersink_angle": 180}, "ángulo entre 0° y 180°"),
    (_caja, "create_hole", {"face": ">Z", "diameter": 4, "depth": 8, "hole_type": "countersink",
                            "countersink_diameter": 3}, "diámetro mayor que el agujero"),
    (_ruta, "path_pattern", {"path_sketch": "R", "count": 3, "distance": 20, "bodies": ["c"], "start": 2},
     "Inicio fuera de la ruta"),
    (_ruta, "path_pattern", {"path_sketch": "R", "count": 3, "distance": 20, "bodies": ["c"], "start": -1},
     "Inicio fuera de la ruta"),
    (_superficie, "trim_surface", {"surface": "Cuerpo1", "tool": "YZ", "remove_point": [500, 300, 200]},
     "punto de la superficie"),
    (_superficie, "thicken", {"faces": "Cuerpo1", "thickness": 1e-7}, "El espesor: mínimo"),
])
def test_rechaza_con_un_mensaje_que_dice_que_pasa(armar, herramienta, args, mensaje):
    s = armar()
    pasos = len(s.doc.operaciones)
    r = api.llamar(s, herramienta, args)
    assert not r["ok"] and mensaje in r["mensaje"], r
    assert len(s.doc.operaciones) == pasos


def test_la_conicidad_de_89_grados_entra_como_dice_el_mensaje():
    s = _rectangulo()
    assert api.llamar(s, "extrude", {"sketch": "T", "distance": 0.1, "taper_angle": 89})["ok"]
    assert not api.llamar(s, "extrude", {"sketch": "T", "distance": 0.1, "taper_angle": 89.5})["ok"]


@pytest.mark.parametrize("limite, z", [("piso", (-20, 5)), ("techo", (-5, 20))])
def test_dos_lados_hasta_objeto_suma_un_lado_a_cada_lado_del_perfil(limite, z):
    """Two Sides de Fusion: un lado a cada lado del plano, aunque el objeto del lado 1 esté detrás."""
    s = _rectangulo(("create_box", {"length": 40, "width": 40, "height": 5, "z": 20, "name": "techo"}),
                    ("create_box", {"length": 40, "width": 40, "height": 5, "z": -25, "name": "piso"}))
    r = api.llamar(s, "extrude", {"sketch": "T", "direction": "two_sides", "extent": "to_object", "to": limite,
                                  "to_mode": "body", "distance2": 5})
    assert r["ok"], r
    nueva = list(s.doc.estado_final.cuerpos.values())[-1].forma
    caja = geo.caja_envolvente(nueva)
    assert (caja[0][2], caja[1][2]) == pytest.approx(z, abs=1e-6)
    assert geo.volumen(nueva) == pytest.approx(50 * 25)


def test_patron_circular_encimado_avisa_y_el_corrido_no():
    r = api.llamar(_caja(), "circular_pattern", {"bodies": ["c"], "count": 4})
    assert r["ok"] and any("encimadas" in a for a in r["avisos"]), r
    s = _sesion(("create_box", {"length": 2, "width": 2, "height": 2, "x": 20, "name": "c"}))
    r = api.llamar(s, "circular_pattern", {"bodies": ["c"], "count": 4})
    assert r["ok"] and not r["avisos"], r

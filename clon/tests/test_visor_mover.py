# -*- coding: utf-8 -*-
"""Mover en la página 3D de export_viewer: lo que compone la página coincide con drive_joint, sin accionar al armarla."""
import itertools
import json
import re

import numpy as np
import pytest

from omnicad import api
from omnicad.io_archivos.visor_mover import _de_tornillo, mecanismos
from omnicad.nucleo import geometria as geo


def _ll(s, nombre, **argumentos):
    r = api.llamar(s, nombre, argumentos)
    assert r["ok"], r
    return r["result"]


def _pieza(s, nombre, x, y=0, z=0, **extra):
    cid = _ll(s, "create_box", length=10, width=6, height=4, x=x, y=y, z=z,
              operation="new_body")["bodies_created"][0]["id"]
    _ll(s, "create_component", bodies=[cid], name=nombre, **extra)
    return cid


def _union(s, cuerpo, otro, tipo, nombre, cara=">Z", **extra):
    _ll(s, "create_as_built_joint", origin=cara, body=cuerpo, component2=otro, joint_type=tipo, name=nombre, **extra)


def _mecanismo(orden_cadena=("Hombro", "Codo"), vinculo_en_cadena=False, tapa="Tapa"):
    """Giro con tope, corredera, vínculo, cadena de dos tramos y grupo rígido."""
    s = api.Sesion()
    _pieza(s, "Base", 0, grounded=True)
    ids = {n: _pieza(s, tapa if n == "Tapa" else n, 20 * i) for i, n in enumerate(("Tapa", "Cajon", "Rueda", "Riel", "Brazo", "Mano", "Dedo"), 1)}
    _union(s, ids["Tapa"], "Base", "revolute", "Bisagra")
    _ll(s, "set_joint_limits", joint="Bisagra", minimum=-10, maximum="45 + 45")
    _union(s, ids["Cajon"], "Base", "slider", "Corredera", ">X")
    _ll(s, "set_joint_limits", joint="Corredera", minimum=0, maximum=25)
    _union(s, ids["Rueda"], "Base", "revolute", "Manivela")
    _union(s, ids["Riel"], "Base", "slider", "Cremallera", ">Y")
    _ll(s, "create_motion_link", joint1="Manivela", joint2="Cremallera", ratio=0.25)
    _ll(s, "create_rigid_group", components=["Mano", "Dedo"])
    tramos = {"Hombro": lambda: _union(s, ids["Brazo"], "Base", "revolute", "Hombro"),
              "Codo": lambda: _union(s, ids["Mano"], "Brazo", "revolute", "Codo", ">X")}
    for t in orden_cadena:
        tramos[t]()
    if vinculo_en_cadena:
        _ll(s, "create_motion_link", joint1="Hombro", joint2="Codo", ratio=-2)
    return s, ids


def _pose(cadena, mecs, valores):
    """La cuenta que hace la página (`movida`): los giros de la cadena, de la raíz a la hoja."""
    m = np.eye(4)
    for n, k in cadena:
        m = m @ _de_tornillo(k, valores.get(n, mecs[n]["v0"]) - mecs[n]["v0"])
    return m


def _matrices(s):
    return {c.id: np.asarray(s.doc.estado_final.componentes[c.componente].get("matriz", np.eye(4)), float)
            for c in s.doc.estado_final.cuerpos.values()}


@pytest.mark.parametrize("orden", list(itertools.permutations(["Hombro", "Codo"])))
@pytest.mark.parametrize("vinculo_en_cadena", [False, True])
def test_la_pagina_coincide_con_drive_joint(orden, vinculo_en_cadena):
    s, _ = _mecanismo(orden, vinculo_en_cadena)
    antes = len(s.doc.operaciones), _matrices(s)
    mecs, cadenas, avisos = mecanismos(s.doc, list(s.doc.estado_final.cuerpos))
    assert not avisos and len(s.doc.operaciones) == antes[0]
    assert all(np.array_equal(m, antes[1][k]) for k, m in _matrices(s).items())        # no accionó nada
    por_nombre = {m["n"]: i for i, m in enumerate(mecs)}
    union = {"Tapa": "Bisagra", "Cajon": "Corredera", "Rueda": "Manivela", "Brazo": "Hombro", "Mano": "Codo"}
    assert set(por_nombre) == set(union) - ({"Mano"} if vinculo_en_cadena else set())
    assert (mecs[por_nombre["Tapa"]]["min"], mecs[por_nombre["Tapa"]]["max"]) == (-10, 90)
    assert (mecs[por_nombre["Cajon"]]["min"], mecs[por_nombre["Cajon"]]["max"]) == (0, 25)
    assert [f["n"] for f in mecs[por_nombre["Rueda"]]["siguen"]] == ["Riel"]
    for postura in ({"Tapa": 37, "Cajon": 11}, {"Rueda": 123, "Brazo": 25}, {"Brazo": -40, "Mano": 55, "Tapa": -10},
                    {"Brazo": 170, "Rueda": -75, "Cajon": 25, "Mano": -130}):
        postura = {n: v for n, v in postura.items() if n in por_nombre}
        for n in union:
            if n in por_nombre:
                _ll(s, "drive_joint", joint=union[n],
                    **{"slide" if n == "Cajon" else "rotation": postura.get(n, mecs[por_nombre[n]]["v0"])})
        valores = {por_nombre[n]: v for n, v in postura.items()}
        for cid, m in _matrices(s).items():
            caja = geo.caja_envolvente(s.cuerpo(cid).forma)
            real = m @ np.linalg.inv(antes[1][cid])
            pagina = _pose(cadenas.get(cid, []), mecs, valores)
            p = np.linalg.inv(real) @ np.r_[caja[0], 1.0]      # una esquina, en su lugar de partida
            assert np.linalg.norm((real @ p - pagina @ p)[:3]) < 0.01, (postura, s.nombre_cuerpo(s.cuerpo(cid)))


def test_pagina_con_uniones_y_nombres_escapados(tmp_path):
    malo = "</script><img src=x onerror=alert(1)> __MECS__ const corre=(q,k)=>"
    s, _ = _mecanismo(tapa=malo)
    r = api.llamar(s, "export_viewer", {"path": str(tmp_path / "m.html"), "print_check": False})
    assert r["ok"] and malo in r["result"]["moving"], r
    pagina = (tmp_path / "m.html").read_text(encoding="utf-8")
    assert "http" not in pagina.replace("http://www.w3.org", "") and "<img" not in pagina
    assert pagina.count("</script>") == 1
    mecs = json.loads(re.search(r"const MECS=(.*?),DE=", pagina)[1])
    assert malo in [m["n"] for m in mecs] and 'id="asas"' in pagina


def test_sin_uniones_con_movimiento_la_pagina_no_cambia(tmp_path):
    s = api.Sesion()
    _pieza(s, "Base", 0, grounded=True)
    tapa = _pieza(s, "Tapa", 0, z=4)

    def pagina(nombre):
        r = _ll(s, "export_viewer", path=str(tmp_path / nombre), print_check=False)
        assert "moving" not in r
        return (tmp_path / nombre).read_bytes()

    sin = pagina("a.html")
    _union(s, tapa, "Base", "rigid", "Fija", "<Z")
    assert pagina("b.html") == sin and b"MECS" not in sin


def test_lazo_cerrado_avisa_y_queda_quieto():
    s = api.Sesion()
    _pieza(s, "Base", 0, grounded=True)
    a, b = _pieza(s, "A", 20), _pieza(s, "B", 40)
    _union(s, a, "Base", "revolute", "U1")
    _union(s, b, "A", "revolute", "U2")
    _union(s, b, "Base", "revolute", "U3")
    mecs, cadenas, avisos = mecanismos(s.doc, list(s.doc.estado_final.cuerpos))
    assert not mecs and not cadenas and any("lazo" in a for a in avisos), avisos


def test_si_no_se_puede_leer_el_movimiento_la_pagina_sale_igual(tmp_path, monkeypatch):
    from omnicad import api
    from omnicad.api import herramientas_visor_html as h
    from omnicad.api.sesion import Sesion
    sesion = Sesion()
    assert api.llamar(sesion, "create_box", {"length": 10, "width": 10, "height": 10})["ok"]

    def falla(*_):
        raise ValueError("x")
    monkeypatch.setattr(h, "mecanismos", falla)
    r = api.llamar(sesion, "export_viewer", {"path": str(tmp_path / "v.html"), "print_check": False})
    assert r["ok"] and (tmp_path / "v.html").is_file() and "no se mueven" in str(r)

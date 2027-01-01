# -*- coding: utf-8 -*-
"""MCP-91: `shell` vacía varios cuerpos en un paso, como la tarjeta Vaciado; con uno solo sigue igual."""
import pytest

from omnicad import api


def llamar(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def volumenes(s):
    return sorted(b["volume"] for b in llamar(s, "get_scene_info")["bodies"])


def dos_cajas():
    s = api.Sesion()
    return s, [llamar(s, "create_box", length=20, width=20, height=20, x=x)["bodies_created"][0]["id"] for x in (0, 50)]


HUECA = 8000 - 18 * 18 * 19        # abierta arriba, pared de 1 mm
CERRADA = 8000 - 18 ** 3


def test_varios_cuerpos_en_un_paso_con_un_selector():
    s, ids = dos_cajas()
    r = llamar(s, "shell", body=ids, faces=">Z", thickness=1)
    assert r["faces_removed"] == 2 and r["bodies_affected"] == sorted(ids) and len(s.doc.operaciones) == 3
    assert volumenes(s) == pytest.approx([HUECA, HUECA])
    llamar(s, "undo")
    assert volumenes(s) == pytest.approx([8000, 8000])


def test_con_ids_de_cara_y_un_cuerpo_sin_caras_queda_cerrado():
    s, ids = dos_cajas()
    tapa = llamar(s, "find_faces", selector=">Z", body=ids[0])["faces"][0]["id"]
    r = llamar(s, "shell", body=ids, faces=[tapa], thickness=1)
    assert r["faces_removed"] == 1 and volumenes(s) == pytest.approx([HUECA, CERRADA])


def test_un_cuerpo_sigue_igual_y_una_cara_ajena_se_rechaza():
    s, ids = dos_cajas()
    tapa = llamar(s, "find_faces", selector=">Z", body=ids[1])["faces"][0]["id"]
    r = api.llamar(s, "shell", {"body": ids[0], "faces": [tapa], "thickness": 1})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS", r
    assert not api.llamar(s, "shell", {"body": [], "faces": [], "thickness": 1})["ok"]
    llamar(s, "shell", body=ids[0], faces=">Z", thickness=1)
    assert volumenes(s) == pytest.approx([HUECA, 8000])

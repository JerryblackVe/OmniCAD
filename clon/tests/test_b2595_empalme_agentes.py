# -*- coding: utf-8 -*-
"""B-2595: `fillet` no acepta callado una arista repetida en dos conjuntos ni un retroceso más grande que la pieza."""
from omnicad import api


def _caja():
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20})["ok"]
    return s


def test_la_misma_arista_en_dos_conjuntos_es_error():
    s = _caja()
    r = api.llamar(s, "fillet", {"edges": "|Z", "radius": 2, "sets": [{"edges": "|Z", "radius": 3}]})
    assert not r["ok"] and "dos conjuntos" in r["mensaje"]
    assert len(s.doc.operaciones) == 1


def test_retroceso_enorme_avisa_y_uno_que_entra_no():
    pedido = {"edges": "all", "radius": 2, "corner_type": "setback"}
    assert "retroceso de 50 mm" in str(api.llamar(_caja(), "fillet", dict(pedido, setback=50)))
    r = api.llamar(_caja(), "fillet", dict(pedido, setback=4))
    assert r["ok"] and "retroceso" not in str(r)

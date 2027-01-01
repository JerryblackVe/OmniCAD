# -*- coding: utf-8 -*-
"""P-732 a P-734: pared que la boquilla no imprime, redondeo apoyado en la cama y piezas que quedan al dividir."""
from omnicad import api
from omnicad.nucleo import geometria as geo, impresion


def ok(s, herramienta, **a):
    r = api.llamar(s, herramienta, a)
    assert r["ok"], r
    return r


def _avisos(r):
    return " ".join(r.get("warnings") or r.get("avisos") or r["result"].get("warnings") or [])


def _caja():
    s = api.Sesion()
    ok(s, "create_box", length=40, width=30, height=20, name="A")
    return s


def test_funciones_puras():
    assert impresion.aviso_pared(0.2) == "Pared de 0,2 mm: la boquilla de 0,4 no la imprime."
    assert impresion.aviso_pared(0.4) is None
    n, mayor, entran = impresion.resumen_piezas([geo.caja(300, 10, 10), geo.caja(20, 20, 20)])
    assert (n, entran) == (2, False)


def test_vaciado_avisa_la_pared_fina():
    assert "boquilla" in _avisos(ok(_caja(), "shell", body="A", faces=">Z", thickness=0.2))
    assert "boquilla" not in _avisos(ok(_caja(), "shell", body="A", faces=">Z", thickness=1))


def test_empalme_avisa_el_borde_de_la_cama():
    assert "cama" in _avisos(ok(_caja(), "fillet", edges="<Z", radius=1))
    assert "cama" not in _avisos(ok(_caja(), "fillet", edges=">Z", radius=1))


def test_dividir_dice_cuantas_piezas_quedan():
    r = ok(_caja(), "split_body", body="A", tool="YZ")["result"]
    assert r["pieces"] == 2 and r["largest_size"] == [20, 30, 20] and r["fits_bed"] is True


def test_split_body_de_una_superficie_no_se_cae():
    s = api.Sesion()
    assert api.llamar(s, "create_surface_box", {"length": 20, "width": 20, "height": 20})["ok"]
    r = api.llamar(s, "split_body", {"body": next(iter(s.doc.estado_final.cuerpos)), "tool": "YZ"})
    assert r["ok"], r

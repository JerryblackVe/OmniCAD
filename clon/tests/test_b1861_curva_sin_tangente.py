# -*- coding: utf-8 -*-
"""B-1861: una Bézier con un polo encima de su extremo (la «@» de Arsenal SC; las «S» de muchos SVG) tiene derivada
cero en la punta y el análisis de tangencias de OCC cortaba con «gp_Vec::Normalize() - vector has zero norm» (Cara de
desfase, Cadena tangente…). Las curvas se corrigen al leerlas; si un cuerpo ya la trae, el mensaje sale en español."""
import math

import pytest
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

from omnicad import api
from omnicad.nucleo import curvas3d, fuentes
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm


def _fuente(carpeta):
    """Fuente TrueType de una letra «A»: una cuadrática con el control encima de su primer punto y otra, del último."""
    lapiz = TTGlyphPen(None)
    lapiz.moveTo((0, 0))
    lapiz.lineTo((0, 700))
    lapiz.qCurveTo((0, 700), (600, 600))       # control = inicio
    lapiz.qCurveTo((600, 0), (600, 0))         # control = fin
    lapiz.closePath()
    vacio = TTGlyphPen(None).glyph()
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder([".notdef", "A"])
    fb.setupCharacterMap({65: "A"})
    fb.setupGlyf({".notdef": vacio, "A": lapiz.glyph()})
    fb.setupHorizontalMetrics({".notdef": (600, 0), "A": (700, 0)})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "Prueba B1861", "styleName": "Regular"})
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    fb.setupPost()
    fb.save(str(carpeta / "prueba_b1861.ttf"))


def _llamar(s, nombre, args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], (nombre, r)
    return r


def _desfasar_una_pared(forma):
    """Desfasa 0,3 mm la pared plana de x mínima y comprueba que el sólido creció."""
    pared = min(geo.caras(forma), key=lambda c: (geo.centro_masa(c, True)[0], geo.area(c)))
    nuevo = sm.desfasar_caras(forma, [pared], 0.3)
    assert geo.es_valida(nuevo) and geo.volumen(nuevo) > geo.volumen(forma)


def test_texto_con_control_encima_del_extremo(tmp_path, monkeypatch):
    _fuente(tmp_path)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    monkeypatch.setattr(fuentes, "CARPETAS_EXTRA", [str(tmp_path)])
    monkeypatch.setattr(fuentes, "_CATALOGO", [])
    s = api.Sesion()
    _llamar(s, "create_sketch", {"plane": "XY", "name": "T"})
    _llamar(s, "add_text", {"text": "A", "x": 0, "y": 0, "height": 10, "font": "Prueba B1861"})
    _llamar(s, "extrude", {"sketch": "T", "profile": "text", "distance": 3})
    _desfasar_una_pared(next(iter(s.doc.estado_final.cuerpos.values())).forma)


def test_svg_con_control_encima_del_extremo(tmp_path):
    svg = tmp_path / "p.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="20mm" height="20mm" viewBox="0 0 20 20">'
                   '<path d="M0 10 L0 0 C0 0 8 0 10 4 C10 8 10 10 10 10 Z"/></svg>', encoding="utf-8")
    s = api.Sesion()
    _llamar(s, "insert_svg", {"path": str(svg), "plane": "XY", "name": "T"})
    curvas = [e for e in _llamar(s, "get_sketch", {"sketch": "T"})["result"]["entities"] if e["type"] == "spline"]
    assert len(curvas) == 2 and all(math.dist(c["vertices"][a], c["vertices"][b]) > 1e-4
                                    for c in curvas for a, b in ((0, 1), (-1, -2)))
    _llamar(s, "extrude", {"sketch": "T", "distance": 3})
    _desfasar_una_pared(next(iter(s.doc.estado_final.cuerpos.values())).forma)


def test_cuerpo_que_ya_la_trae_avisa_en_espanol():
    recta = [0, 0, 1, 1]
    lazo = [curvas3d.arista_bspline([(0, 0, 0), (0, 0, 0), (2, 1, 0)], [0, 0, 0, 1, 1, 1], 2),
            curvas3d.arista_bspline([(2, 1, 0), (2, -1, 0)], recta, 1),
            curvas3d.arista_bspline([(2, -1, 0), (0, 0, 0)], recta, 1)]
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.gp import gp_Vec
    alambre = BRepBuilderAPI_MakeWire()
    for arista in lazo:
        alambre.Add(arista)
    solido = BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(alambre.Wire()).Face(), gp_Vec(0, 0, 1)).Shape()
    with pytest.raises(geo.ErrorGeometria, match="redibujala"):
        sm.caras_en_cadena(solido, [geo.caras(solido)[0]])

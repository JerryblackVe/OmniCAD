"""P-275: G-code se describe, no se ejecuta."""
import math

import pytest

from omnicad import sdk_formatos_ciencia as ciencia


@pytest.mark.parametrize("contenido", [b"", b"\xef\xbb\xbf"])
def test_gcode_vacio(contenido):
    assert ciencia.resumen_gcode(contenido) == {
        "bytes": len(contenido), "lines": 0, "moves": 0, "arcs": 0, "extrude_mm": 0,
        "layers": 0, "bbox": None, "units": "mm"}


def test_viajes_y_comentarios():
    texto = b"G21\r\nG0 X10 Y20 ; E100\r\n(G1 E200)\nM104 S200\n"
    r = ciencia.resumen_gcode(texto)
    assert r["lines"] == 4 and r["moves"] == 1 and r["bbox"] is None and r["layers"] == 0


def test_absoluto_y_relativo():
    comun = b"G21\nG90\nG0 Z.2\n"
    a = ciencia.resumen_gcode(comun + b"M82\nG1 X10 E2\nG92 E0\nG1 X20 E3\nG1 E2\nG0 Z.4\nG1 X0 E4\n")
    b = ciencia.resumen_gcode(comun + b"M83\nG1 X10 E2\nG1 X20 E3\nG1 E-1\nG0 Z.4\nG1 X0 E2\n")
    assert a["extrude_mm"] == b["extrude_mm"] == 7
    assert a["bbox"] == b["bbox"] == [[0, 0, .2], [20, 0, .4]]
    assert a["layers"] == b["layers"] == 2


def test_pulgadas_arcos_y_coordenadas_relativas():
    r = ciencia.resumen_gcode(b"G20\nG90\nM83\nG0Z.1\nG1X1Y1E.5\nG91\nG2X-1Y1E.25I0J1\nG3X1Y-1E.25\n")
    assert r["units"] == "inch" and r["arcs"] == 2 and r["moves"] == 4
    assert r["extrude_mm"] == pytest.approx(25.4)
    assert r["layers"] == 1
    assert r["bbox"][0] == pytest.approx([0, 0, 2.54])
    assert r["bbox"][1] == pytest.approx([25.4, 50.8, 2.54])


def test_reinicio_ejes_y_movimiento_modal():
    r = ciencia.resumen_gcode(b"G90\nG0 X10 Z1\nG92 X0\nG1 X5 E1\nN4 X10 E2*42\n")
    assert r["bbox"] == [[10, 0, 1], [20, 0, 1]] and r["extrude_mm"] == 2
    assert r["moves"] == 3


def test_renglones_bom_y_limites(monkeypatch):
    assert list(ciencia.renglones_gcode(b"\xef\xbb\xbfG21\r\nG0\n")) == ["G21", "G0"]
    assert len(list(ciencia.renglones_gcode(b";" * 65536 + b"\r\n"))[0]) == 65536
    with pytest.raises(ValueError, match="renglón 2 muy largo"):
        ciencia.resumen_gcode(b"G21\n" + b";" * 65537)
    with pytest.raises(ValueError, match="UTF-8, renglón 2"):
        ciencia.resumen_gcode(b"G21\n\xff\n")
    monkeypatch.setattr(ciencia, "TOPE_RENGLONES_GCODE", 1)
    with pytest.raises(ValueError, match="demasiados renglones"):
        ciencia.resumen_gcode(b"G21\nG0\n")


def test_desborde():
    with pytest.raises(ValueError, match="no finito"):
        ciencia.resumen_gcode(b"G1 X" + b"9" * 400)


def test_vaso_50_capas():
    lineas = ["G21", "G90", "M83"]
    largo = 2 * 20 * math.sin(math.pi / 72)
    for capa in range(1, 51):
        lineas.append(f"G0 X20 Y0 Z{capa * .2:.9f}")
        for i in range(1, 73):
            angulo = i * 2 * math.pi / 72
            lineas.append(f"G1 X{20 * math.cos(angulo):.9f} Y{20 * math.sin(angulo):.9f} E{largo * .05:.15f}")
    r = ciencia.resumen_gcode("\n".join(lineas).encode())
    assert r["layers"] == 50 and r["moves"] == 50 * 73 and r["arcs"] == 0
    assert r["bbox"] == [[-20, -20, .2], [20, 20, 10]]
    assert r["extrude_mm"] == pytest.approx(largo * .05 * 72 * 50, abs=1e-9, rel=0)

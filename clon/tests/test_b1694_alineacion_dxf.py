# -*- coding: utf-8 -*-
"""B-1694: un TEXT o MTEXT de un DXF entra con la alineación del archivo (se mide dónde quedan las letras)."""
import math

import pytest

from omnicad.io_archivos.boceto_archivos import boceto_desde_primitivas
from omnicad.io_archivos.dxf import leer_dxf_texto
from omnicad.restricciones.boceto import puntos_primitiva

H = 10.0


def _dxf(tipo, *pares):
    cuerpo = "".join(f"{c}\n{v}\n" for c, v in ((8, "0"), *pares))
    return f"0\nSECTION\n2\nENTITIES\n0\n{tipo}\n{cuerpo}0\nENDSEC\n0\nEOF\n"


def _caja(texto_dxf, giro=0.0, **opciones):
    """Caja de las letras ya en el boceto, en los ejes del texto y relativa al punto (100, 50)."""
    b = boceto_desde_primitivas(leer_dxf_texto(texto_dxf), **opciones)
    (tid,) = [i for i, c in b.curvas.items() if c.tipo == "texto"]
    c, s = math.cos(math.radians(giro)), math.sin(math.radians(giro))
    pts = [((x - 100) * c + (y - 50) * s, -(x - 100) * s + (y - 50) * c)
           for pr in b.primitivas(tid) for x, y in puntos_primitiva(pr, 16)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), max(xs), min(ys), max(ys), b.curvas[tid]


def _texto(h=0, v=0, giro=0, letra="HOH", **extra):
    pares = [(10, 100 if not (h or v) else 3), (20, 50 if not (h or v) else 4), (40, H), (1, letra), (50, giro),
             (72, h), (73, v)]
    if h or v:
        pares += [(11, 100), (21, 50)]
    return _dxf("TEXT", *pares)


@pytest.mark.parametrize("giro", [0, 30])
@pytest.mark.parametrize("h,v", [(0, 0), (1, 0), (2, 0), (0, 2), (0, 3), (1, 2), (2, 3), (4, 0)])
def test_text_queda_donde_dice_la_justificacion(h, v, giro):
    x0, x1, y0, y1, _ = _caja(_texto(h, v, giro), giro)
    if h in (1, 4):
        assert (x0 + x1) / 2 == pytest.approx(0, abs=0.3)
    elif h == 2:
        assert x1 == pytest.approx(0, abs=1.5)        # el margen derecho de la última letra
    else:
        assert x0 == pytest.approx(0, abs=1.5)
    if v == 2 or h == 4:
        assert (y0 + y1) / 2 == pytest.approx(0, abs=0.3)
    elif v == 3:
        assert y1 == pytest.approx(0, abs=0.3)
    else:
        assert y0 == pytest.approx(0, abs=0.3)


def test_text_abajo_apoya_las_bajadas_en_el_punto():
    y0 = _caja(_texto(v=1, letra="gjp"))[2]
    assert y0 == pytest.approx(0, abs=1.0)


@pytest.mark.parametrize("h", [3, 5])
def test_text_alineado_o_ajustado_arranca_en_el_primer_punto(h):
    d = _dxf("TEXT", (10, 100), (20, 50), (11, 100), (21, 90), (40, H), (1, "HOH"), (72, h))
    x0, _x1, y0, _y1, t = _caja(d, 90)
    assert (x0, y0) == pytest.approx((0, 0), abs=1.5) and t.angulo == pytest.approx(90)


@pytest.mark.parametrize("punto_de_anclaje", range(1, 10))
def test_mtext_respeta_el_punto_de_anclaje(punto_de_anclaje):
    d = _dxf("MTEXT", (10, 100), (20, 50), (40, H), (1, "HOHOH\\PHO"), (71, punto_de_anclaje))
    x0, x1, y0, y1, t = _caja(d)
    h, v = (punto_de_anclaje - 1) % 3, (punto_de_anclaje - 1) // 3
    assert t.alineacion == ("izq", "centro", "der")[h]
    assert (x0, (x0 + x1) / 2, x1)[h] == pytest.approx(0, abs=1.5)
    if v == 0:
        assert y1 == pytest.approx(0, abs=0.5)
    elif v == 1:
        assert (y0 + y1) / 2 == pytest.approx(0, abs=1.5)
    else:
        assert y0 == pytest.approx(0, abs=4)         # el borde de abajo es el de las bajadas de la fuente


def test_centrado_sigue_centrado_con_escala_en_un_bloque_y_al_editar_el_texto():
    x0, x1, _y0, _y1, t = _caja(_texto(1), escala=2.0, desplazamiento=(-100, -50))
    assert (x0 + x1) / 2 == pytest.approx(0, abs=0.6)
    centro = t.ancho_caja / 2
    assert t.sin_division and t.alineacion == "centro" and centro > 0        # más letras no se parten ni se corren

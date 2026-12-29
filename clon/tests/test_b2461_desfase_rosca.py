"""B-2461: Desfase de cara sobre una rosca modelada. La rosca se rehace con flancos, fondo y cresta corridos en su
normal (`nucleo/holgura_rosca.py`), sin desfasar el sólido helicoidal con el kernel."""
import math

import numpy as np
import pytest
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone
from OCP.BRepTools import BRepTools
from OCP.GeomAbs import GeomAbs_BSplineSurface, GeomAbs_Circle, GeomAbs_Cylinder, GeomAbs_Plane
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
from OCP.TopAbs import TopAbs_EDGE
from OCP.TopoDS import TopoDS

from omnicad.nucleo import consultas
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import holgura_rosca as hr
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo import solidos_modificar as sm


def _cilindros(forma, radio=None):
    caras = [c for c in geo.caras(forma) if BRepAdaptor_Surface(c).GetType() == GeomAbs_Cylinder]
    return [c for c in caras if radio is None or abs(sc._radio_cilindro(c) - radio) < 1e-3]


def _libres(forma):
    return [c for c in geo.caras(forma) if BRepAdaptor_Surface(c).GetType() == GeomAbs_BSplineSurface]


def _eje(diametro=20, **opciones):
    return sc.rosca(geo.cilindro(diametro / 2, 20), clase="auto", **opciones)


def _tuerca():
    blanco = geo.booleano(geo.cilindro(20, 20), geo.cilindro(17.294 / 2, 20), "cortar")
    return sc.rosca(blanco, min(_cilindros(blanco), key=sc._radio_cilindro), clase="auto")


def _con_cabeza():
    """Perno: cabeza Ø32 y eje Ø20 roscado solo en los 15 mm de la punta (queda un cuello liso)."""
    perno = geo.booleano(geo.cilindro(10, 30), geo.cilindro(16, 8, base=(0, 0, -8)), "unir")
    return sc.rosca(perno, _cilindros(perno, 10)[0], clase="auto", longitud=15, invertir=True)


def _sin_kernel_sobre_la_rosca(monkeypatch):
    """El kernel solo puede ver el cuerpo ya sin rosca (sobre la hélice tarda 26–60 s y falla)."""
    real = sm._desfase_kernel
    monkeypatch.setattr(sm, "_desfase_kernel", lambda forma, *a: pytest.fail("probó el kernel sobre la rosca")
                        if _libres(forma) else real(forma, *a))


def _medir(forma):
    (roscas,) = hr._roscas(forma)
    return hr._medir(forma, *roscas)


def _comprobar(antes, despues, d):
    """Flancos, fondo y cresta corridos `d` (positivo agrega material), a ±0,001 mm, medido sobre el sólido."""
    assert geo.es_valida(despues) and len(geo.solidos(despues)) == 1
    a, b = _medir(antes), _medir(despues)
    r = a["r1"]
    inclinacion = math.sqrt(1 + a["pendiente"] ** 2 / 4 + (a["paso"] / (math.tau * r)) ** 2)
    assert (hr._ancho(r, a) - hr._ancho(r, b)) / (2 * inclinacion) == pytest.approx(d, abs=1e-3)
    afuera = -d if a["interna"] else d
    for k in ("ra", "rb"):     # si al correr d los flancos se cruzan antes del fondo o la cresta, el filete queda en punta
        if b[k] - a[k] != pytest.approx(afuera, abs=1e-3):
            assert hr._ancho(b[k], b) == pytest.approx(0 if (k == "ra") != b["interna"] else b["paso"], abs=0.01 * b["paso"])
    # medida independiente: puntos de los flancos nuevos a |d| del sólido original
    originales = geo.compuesto(_libres(antes))
    medidos, lo, hi = 0, max(a["ra"], b["ra"]), min(a["rb"], b["rb"])     # los radios que tienen flanco antes y después
    for cara in _libres(despues):
        sup = BRepAdaptor_Surface(cara)
        u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
        for k in range(1, 10):                 # puntos del medio del flanco: en sus bordes manda la arista
            p = sup.Value((u0 + u1) / 2, v0 + (v1 - v0) * k / 10)
            rel = hr._v(p) - a["o"]
            if (abs(np.linalg.norm(np.cross(rel, a["z"])) - (lo + hi) / 2) < 0.2 * (hi - lo)
                    and min(abs(float(rel @ a["z"]) + float(a["o"] @ a["z"]) - a[k2]) for k2 in ("za", "zb")) > 1
                    and consultas.punto_en_cara(cara, hr._v(p), 1e-6)):
                dist = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(p).Vertex(), originales).Value()
                assert dist == pytest.approx(abs(d), abs=1e-3)
                medidos += 1
    assert medidos


@pytest.mark.parametrize("armar,elegir,d", [
    (_eje, lambda f: _libres(f)[:1], -0.2),
    (_eje, lambda f: _libres(f), 0.2),
    (_eje, geo.caras, -0.1),
    (_tuerca, lambda f: _libres(f)[:1], -0.5),
    (lambda: _eje(10), lambda f: _libres(f), -0.2),
    (lambda: _eje(mano="izquierda"), lambda f: _libres(f)[:1], -0.2),
    (lambda: sc.rosca(geo.cilindro(22.5, 14), clase="auto"), lambda f: _libres(f)[:1], -0.3),
    (_con_cabeza, lambda f: _libres(f)[:1], -0.3),
    (lambda: _eje(longitud=3), lambda f: _libres(f)[:1], -0.2),
], ids=["flanco", "rosca", "todo", "tuerca", "m10", "izquierda", "m45", "parcial_con_cabeza", "corta"])
def test_la_rosca_sale_corrida_en_su_normal(armar, elegir, d, monkeypatch):
    _sin_kernel_sobre_la_rosca(monkeypatch)
    pieza = armar()
    avisos = []
    resultado = sm.desfasar_caras(pieza, elegir(pieza), d, avisos=avisos)
    _comprobar(pieza, resultado, d)
    todo = len(elegir(pieza)) == len(geo.caras(pieza))
    assert avisos == []                                   # mover la rosca entera no es una advertencia
    assert sm.se_desfasa_toda_la_rosca(pieza, elegir(pieza)) == (not todo)     # lo dice la tarjeta, en gris
    if todo:                                              # las tapas también se corrieron
        assert geo.caja_envolvente(resultado)[1][2] == pytest.approx(20 + d, abs=1e-3)


@pytest.mark.parametrize("d", [-0.2, 0.5])
def test_el_exterior_liso_de_la_tuerca_no_toca_la_rosca(d):
    pieza = _tuerca()
    resultado = sm.desfasar_caras(pieza, _cilindros(pieza, 20), d)
    assert geo.es_valida(resultado)
    assert geo.volumen_exacto(resultado) - geo.volumen_exacto(pieza) == pytest.approx(
        math.pi * ((20 + d) ** 2 - 20 ** 2) * 20, abs=0.05)
    assert [_medir(resultado)[k] for k in ("ra", "rb", "w1")] == pytest.approx(
        [_medir(pieza)[k] for k in ("ra", "rb", "w1")], abs=1e-4)


def test_el_cuello_liso_del_diametro_de_la_cresta_no_arrastra_la_rosca():
    pieza = _con_cabeza()
    m = _medir(pieza)
    cuello = max(_cilindros(pieza, m["rb"]), key=geo.area)
    resultado = sm.desfasar_caras(pieza, [cuello], -0.3)
    assert geo.es_valida(resultado)
    assert geo.volumen_exacto(resultado) - geo.volumen_exacto(pieza) == pytest.approx(
        -math.pi * (m["rb"] ** 2 - (m["rb"] - 0.3) ** 2) * 15, rel=0.03)
    assert _medir(resultado)["rb"] == pytest.approx(m["rb"], abs=1e-4)


def _ranurado():
    forma = _eje()
    for dx, dy in ((30, 3), (3, 30)):
        forma = geo.booleano(forma, geo.trasladar(geo.caja(dx, dy, 30), (-dx / 2, -dy / 2, 0)), "cortar")
    return forma


@pytest.mark.parametrize("armar,d", [(_ranurado, -0.2), (lambda: _eje(10), -1.5)], ids=["ranuras", "consume"])
def test_lo_que_no_se_puede_falla_enseguida_y_en_un_renglon(armar, d, monkeypatch):
    _sin_kernel_sobre_la_rosca(monkeypatch)
    pieza = armar()
    with pytest.raises(geo.ErrorGeometria) as error:
        sm.desfasar_caras(pieza, _libres(pieza)[:1], d)
    assert "rosca" in str(error.value) and len(str(error.value)) <= 45


def test_tapa_plana_y_cuerpo_sin_rosca_van_por_el_camino_de_siempre(monkeypatch):
    monkeypatch.setattr(hr, "desfasar_roscado", lambda *a: pytest.fail("no era para la rosca"))
    pieza = _eje()
    tapa = next(c for c in geo.caras(pieza) if BRepAdaptor_Surface(c).GetType() == GeomAbs_Plane)
    assert geo.es_valida(sm.desfasar_caras(pieza, [tapa], -0.2))


def test_un_paso_guardado_antes_que_fallaba_ahora_sale():
    pieza = _eje()
    _comprobar(pieza, sm.desfasar_caras(pieza, _libres(pieza)[:1], -0.2, estricto=False), -0.2)


def test_con_otro_solido_en_el_cuerpo_solo_cambia_el_elegido():
    pieza = _eje()
    otro = geo.trasladar(geo.caja(5, 5, 5), (40, 0, 0))
    resultado = sm.desfasar_caras(geo.compuesto([pieza, otro]), _libres(pieza)[:1], -0.2)
    volumenes = sorted(geo.volumen_exacto(x) for x in geo.solidos(resultado))
    assert volumenes[0] == pytest.approx(125) and volumenes[1] < geo.volumen_exacto(pieza) - 300


def test_cuello_y_rosca_elegidos_juntos():
    pieza = _con_cabeza()
    cuello = max(_cilindros(pieza, _medir(pieza)["rb"]), key=geo.area)
    for d in (-0.2, 0.2):
        _comprobar(pieza, sm.desfasar_caras(pieza, [cuello, *_libres(pieza)], d), d)


def _tubo_roscado():
    """La forma de la pieza del reporte: tubo de Ø100 con rosca interior M95x4 de 10 mm en una punta (pared de 2,3 mm:
    con −0,5 el tramo que se rehacía, medio paso adentro de la pared, la atravesaba)."""
    blanco = geo.booleano(geo.cilindro(50, 20), geo.cilindro(45.485, 20), "cortar")
    cara = min(_cilindros(blanco), key=sc._radio_cilindro)
    return sc.rosca(blanco, cara, designacion="M95x4", longitud=10, invertir=True, clase="auto")


@pytest.mark.parametrize("d", [-0.5, -0.4, -0.3, 0.5])
def test_tuerca_de_pared_fina(d):
    pieza = _tubo_roscado()
    _comprobar(pieza, sm.desfasar_caras(pieza, _libres(pieza)[:1], d), d)


def test_si_atraviesa_la_pared_dice_hasta_cuanto():
    pieza = _tubo_roscado()
    with pytest.raises(geo.ErrorGeometria) as error:
        sm.desfasar_caras(pieza, _libres(pieza)[:1], -2.5)
    assert str(error.value) == "⚠ Pared fina: usá hasta 2,2 mm"
    hasta = sm.desfasar_caras(pieza, _libres(pieza)[:1], -2.2)                      # y hasta ahí sale
    assert geo.es_valida(hasta) and _medir(hasta)["rb"] == pytest.approx(_medir(pieza)["rb"] + 2.2, abs=1e-3)


def _circulo(forma, z, radio):
    return [a for a in (TopoDS.Edge(x) for x in geo._explorar(forma, TopAbs_EDGE))
            if BRepAdaptor_Curve(a).GetType() == GeomAbs_Circle and abs(BRepAdaptor_Curve(a).Circle().Radius() - radio) < 1e-3
            and abs(BRepAdaptor_Curve(a).Circle().Location().Z() - z) < 1e-3][:1]


def _matado(forma, z, radio, como):
    aristas = _circulo(forma, z, radio)
    if como == "chaflan":
        return sm.chaflan(forma, [{"aristas": aristas, "tipo": "distancia_igual", "distancia": 1.5}])
    return sm.empalme(forma, [{"aristas": aristas, "radio": 1.0}])


@pytest.mark.parametrize("como", ["chaflan", "empalme"])
@pytest.mark.parametrize("interna", [False, True], ids=["eje", "tuerca"])
def test_con_chaflan_o_empalme_en_la_punta_de_la_rosca(como, interna):
    """Matado antes de roscar: el chaflán o el empalme queda en la punta de la rosca."""
    if interna:
        base = geo.booleano(geo.cilindro(14, 20), geo.cilindro(17.294 / 2, 20), "cortar")
        base = _matado(base, 20, 17.294 / 2, como)
        pieza = sc.rosca(base, min(_cilindros(base), key=sc._radio_cilindro), clase="auto")
    else:
        base = _matado(geo.cilindro(10, 20), 20, 10, como)
        pieza = sc.rosca(base, _cilindros(base, 10)[0], clase="auto")
    _comprobar(pieza, sm.desfasar_caras(pieza, _libres(pieza)[:1], -0.5), -0.5)


def test_tuerca_con_caras_planas():
    """Con caras planas la rosca sale en pocas caras largas y el paso medido corre la fase 1,6·10⁻⁴ mm en 20 mm."""
    blanco = geo.booleano(geo.cilindro(14, 20), geo.trasladar(geo.caja(22, 40, 20), (-11, -20, 0)), "intersecar")
    blanco = geo.booleano(blanco, geo.cilindro(17.294 / 2, 20), "cortar")
    pieza = sc.rosca(blanco, min(_cilindros(blanco), key=sc._radio_cilindro), clase="auto")
    _comprobar(pieza, sm.desfasar_caras(pieza, _libres(pieza)[:1], -0.3), -0.3)


def test_rosca_cortada_por_un_chaflan_posterior_dice_que_hacer():
    punta = geo.booleano(geo.cilindro(12, 1.5, base=(0, 0, 18.5)),
                         BRepPrimAPI_MakeCone(gp_Ax2(gp_Pnt(0, 0, 18.5), gp_Dir(0, 0, 1)), 10, 8.5, 1.5).Shape(), "cortar")
    pieza = geo.booleano(_eje(), punta, "cortar")
    with pytest.raises(geo.ErrorGeometria) as error:
        sm.desfasar_caras(pieza, _libres(pieza)[:1], -0.2)
    assert str(error.value) == "⚠ Rosca cortada: desfasá antes de cortarla"

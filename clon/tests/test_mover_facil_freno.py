# -*- coding: utf-8 -*-
"""«Frenar al tocar» con rincones y grupos (F1, F2, F7): las mallas son las del visor y la verdad es el volumen en común
exacto de OpenCascade."""
import numpy as np
import pytest
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import mover_facil as mf
from omnicad.nucleo import mover_facil_juntar as mj
from test_mover_facil import abrir  # noqa: F401 — la ventana de siempre

QUIETA = np.zeros(6)


def _pieza(*formas, cerrada=True):
    """La pieza (o el grupo) como la arma la ventana."""
    mallas = tuple(geo.teselar(f)[0] for f in formas)
    cajas = [geo.caja_envolvente(f) for f in formas]
    p = mf.Pieza("p", "p", mallas if len(mallas) > 1 else mallas[0],
                 (np.min([c[0] for c in cajas], axis=0), np.max([c[1] for c in cajas], axis=0)), cerrada)
    p.poner_cilindros([(c["p"], c["u"], c["r"], c["hueco"], *c["t"]) if isinstance(c, dict) else c
                       for f in formas for c in mj.cilindros(f)])
    return p


def _caja(x, y, z, dx, dy, dz):
    return geo.caja(dx, dy, dz, (x, y, z))


def _unir(*formas):
    return geo.unir_todos(list(formas))


def _comun(movidas, p, pos, otras):
    m = mf.matriz(p, pos)
    return sum(geo.volumen_exacto(BRepAlgoAPI_Common(geo.transformar(f, m), o).Shape()) for f in movidas for o in otras)


def _ele():
    return _unir(_caja(0, 0, 0, 40, 10, 20), _caja(0, 10, 0, 10, 30, 20))


def _u():
    return _unir(_caja(0, 0, 0, 40, 10, 20), _caja(0, 10, 0, 10, 30, 20), _caja(30, 10, 0, 10, 30, 20))


def _te():
    return _unir(_caja(0, 0, 0, 40, 10, 20), _caja(15, 10, 0, 10, 30, 20))


def _marco():
    return geo.cortar_varias(_caja(0, 0, 0, 40, 40, 20), [_caja(10, 10, -1, 20, 20, 22)])


def test_f1_un_grupo_frena_contra_la_pieza_del_medio():
    a, b, c = (_caja(x, 0, 0, 20, 20, 20) for x in (0, 20, 40))
    grupo, quieta = _pieza(a, c), _pieza(b)
    assert not mf.chocan(grupo, QUIETA, quieta)
    r, freno = mf.frenar(grupo, QUIETA, (10, 0, 0, 0, 0, 0), [quieta])
    assert freno is quieta and r[0] == 0


def test_f2_una_ele_frena_contra_lo_apoyado_en_el_rincon():
    ele, taco = _ele(), _caja(10, 10, 0, 10, 10, 20)
    p, quieta = _pieza(ele), _pieza(taco)
    assert not mf.chocan(p, QUIETA, quieta)
    for meta in ((6, 0), (12, 0), (0, 6), (6, 6)):
        r, freno = mf.frenar(p, QUIETA, (*meta, 0, 0, 0, 0), [quieta])
        assert freno is quieta and np.allclose(r, 0), meta


@pytest.mark.parametrize("figura, taco", [
    (_ele, (10, 10)), (_u, (10, 10)), (_u, (20, 10)), (_te, (25, 10)), (_marco, (10, 10)), (_marco, (20, 20))])
@pytest.mark.parametrize("giro", [0, 30])
def test_rincones_frenan_y_dejan_salir_por_lo_libre(figura, taco, giro):
    """Taco apoyado en un rincón (derecho o todo girado 30°): mover la figura hacia él no entra; al revés, se mueve."""
    formas = [geo.rotar(f, (0, 0, 0), (0, 0, 1), giro) for f in (figura(), _caja(*taco, 0, 10, 10, 20))]
    p, quieta = _pieza(formas[0]), _pieza(formas[1])
    assert not mf.chocan(p, QUIETA, quieta) and mf.se_tocan(p, QUIETA, quieta)
    giro_m = mf.rotacion((0, 0, 1), giro)
    for hacia in ((1, 0, 0), (0, 1, 0), (-1, 0, 0), (0, -1, 0)):
        d = giro_m @ hacia * 3.0
        r, _ = mf.frenar(p, QUIETA, (*d, 0, 0, 0), [quieta])
        assert _comun([formas[0]], p, r, [formas[1]]) < 0.05 * 10 * 20, hacia


@pytest.mark.parametrize("cuantas", [2, 3])
def test_grupo_apoyado_entre_si_no_entra_y_desliza(cuantas):
    formas = [_caja(20 * i, 0, 0, 20, 20, 20) for i in range(cuantas)]
    pared = _caja(20 * cuantas, 0, 0, 10, 20, 20)
    piso = _caja(-50, -10, 0, 200, 10, 20)
    grupo, quietas = _pieza(*formas), [_pieza(pared), _pieza(piso)]
    r, freno = mf.frenar(grupo, QUIETA, (5, 0, 0, 0, 0, 0), quietas)
    assert freno is quietas[0] and np.allclose(r, 0)
    r, freno = mf.frenar(grupo, QUIETA, (-30, 0, 0, 0, 0, 0), quietas)       # desliza sobre el piso
    assert freno is None and r[0] == -30


def test_apoyadas_cara_con_cara_se_deslizan_de_costado():
    base, arriba = _caja(0, 0, 0, 40, 40, 10), _caja(10, 10, 10, 20, 20, 10)
    p, quieta = _pieza(arriba), _pieza(base)
    for meta in ((30, 0, 0), (0, -30, 0), (7.3, 11.1, 0), (0, 0, 5)):
        r, freno = mf.frenar(p, QUIETA, (*meta, 0, 0, 0), [quieta])
        assert freno is None and np.allclose(r[:3], meta)


@pytest.mark.parametrize("fase", [0, 1.7, 3.3, 45])
def test_f7_un_perno_contra_el_costado_queda_en_el_numero_justo(fase):
    placa = _caja(0, -20, 0, 20, 40, 20)
    perno = geo.rotar(geo.cilindro(5, 30, (50, 0, 0)), (50, 0, 0), (0, 0, 1), fase)
    p, quieta = _pieza(perno), _pieza(placa)
    for destino in (-26.0, -30.0, -41.37):
        r, freno = mf.frenar(p, QUIETA, (destino, 0, 0, 0, 0, 0), [quieta])
        assert freno is quieta and r[0] == -25.0, (destino, r)


@pytest.mark.parametrize("malla", ["cerrada", "abierta", "dada vuelta"])
def test_mallas_sueltas_frenan(malla):
    """Una malla de STL: cerrada, abierta (sin una tapa) o con las caras al revés."""
    sopa = geo.teselar(_caja(0, 0, 0, 20, 20, 20))[0]
    sopa = {"cerrada": sopa, "abierta": sopa[:-6], "dada vuelta": sopa[::-1]}[malla]
    p = mf.Pieza("a", "a", sopa, cerrada=malla != "abierta")
    quieta = _pieza(_caja(30, 0, 0, 20, 20, 20))
    r, freno = mf.frenar(p, QUIETA, (15, 0, 0, 0, 0, 0), [quieta])
    assert freno is quieta and r[0] == 10


def test_una_lamina_mas_fina_que_la_holgura_no_se_da_vuelta():
    p, quieta = _pieza(_caja(0, 0, 0, 20, 20, 0.005)), _pieza(_caja(30, -5, -5, 10, 30, 10))
    r, freno = mf.frenar(p, QUIETA, (20, 0, 0, 0, 0, 0), [quieta])
    assert freno is quieta and r[0] == 10


def _escena(rng):
    """Una figura (a veces un grupo) y 2 o 3 piezas alrededor sin encimarse, en grilla de 5 (así hay muchas caras
    apoyadas) o en medidas al azar; a veces todo girado 30°."""
    giro = float(rng.choice([0, 0, 30]))
    girar = lambda f: geo.rotar(f, (0, 0, 0), (0, 0, 1), giro)  # noqa: E731
    cual = rng.integers(6)
    movidas = ([_ele()], [_u()], [_te()], [_marco()], [_caja(0, 0, 0, 20, 20, 20)],
               [_caja(0, 0, 0, 20, 20, 20), _caja(40, 0, 0, 20, 20, 20)])[cual]
    movidas = [girar(f) for f in movidas]
    paso = 5.0 if rng.random() < 0.7 else 0.37
    fijas, queria = [], int(rng.integers(2, 4))
    while len(fijas) < queria:
        donde = np.round(rng.uniform((-30, -30, 0), (60, 60, 0)) / paso) * paso
        lados = rng.choice([5.0, 10.0, 15.0], 3) + (0, 0, 10)
        f = girar(_caja(*donde, *lados))
        if all(geo.volumen_exacto(BRepAlgoAPI_Common(f, o).Shape()) < 1e-6 for o in movidas + fijas):
            fijas.append(f)
    meta = np.zeros(6)
    for eje in rng.choice(2, int(rng.integers(1, 3)), replace=False):
        meta[eje] = np.round(rng.uniform(-30, 30) / paso) * paso
    meta[:3] = mf.rotacion((0, 0, 1), giro) @ meta[:3]
    return movidas, fijas, meta


def test_200_casos_al_azar_contra_el_volumen_exacto():
    rng, metidas, falsos = np.random.default_rng(7), [], []
    for caso in range(200):
        movidas, fijas, meta = _escena(rng)
        p, otras = _pieza(*movidas), [_pieza(f) for f in fijas]
        r, freno = QUIETA, None
        for _ in range(3):          # como al arrastrar: cada movimiento del mouse sigue desde donde quedó
            r, freno = mf.frenar(p, r, meta, otras)
        # metida más de 0,05 mm: ningún corrimiento de 0,05 la despega
        if _comun(movidas, p, r, fijas) > 1e-6 and not any(
                _comun(movidas, p, r + (0.05 * np.cos(x), 0.05 * np.sin(x), 0, 0, 0, 0), fijas) < 1e-6
                for x in np.radians(np.arange(0, 360, 15))):
            metidas.append((caso, r[:3], _comun(movidas, p, r, fijas)))
        if freno is None:
            continue
        # freno falso: a ningún eje que quedó corto le falta lugar para avanzar
        cortos = [e for e in range(3) if abs(meta[e] - r[e]) > 0.05]
        libres = []
        for e in cortos:
            sigue = r.copy()
            sigue[e] += np.sign(meta[e] - r[e]) * 0.05
            libres.append(_comun(movidas, p, sigue, fijas) < 1e-9)
        if any(libres):
            falsos.append((caso, r[:3], meta[:3]))
    assert not metidas and not falsos, (metidas, falsos)


def test_f1_en_la_ventana_con_dos_elegidas_frena(abrir):  # noqa: F811
    def cubos(s):
        for nombre, x in (("A", 0), ("B", 20), ("C", 40)):
            assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20, "x": x, "y": 100, "name": nombre})["ok"]

    _v, _p, c = abrir(cubos)
    ids = {cuerpo.nombre: i for i, cuerpo in c.estado.cuerpos.items()}
    c.elegir(ids["A"], ids=[ids["A"], ids["C"]])
    c.mover_a((10, 0, 0, 0, 0, 0), (0, 1), iman=False, ignorar=c._encimadas())
    assert c.pos[0] == 0 and "B" in c.cartel

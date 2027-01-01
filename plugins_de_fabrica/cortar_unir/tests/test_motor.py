"""Números del motor de «Cortar y unir»: conservación de volumen, holgura medida, interferencia 0, piezas válidas y
voladizo máximo de cada conector (con su control negativo de 60°)."""
import math

import numpy as np
import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepPrimAPI import (
    BRepPrimAPI_MakeBox,
    BRepPrimAPI_MakeCone,
    BRepPrimAPI_MakeCylinder,
    BRepPrimAPI_MakePrism,
    BRepPrimAPI_MakeSphere,
)
from OCP.gp import gp_Ax2, gp_Dir, gp_Elips, gp_Pnt, gp_Vec
from OCP.TopAbs import TopAbs_FACE
from OCP.TopExp import TopExp_Explorer

W, D, G = 12.0, 8.0, 0.10                     # ancho, profundidad y holgura por lado de la mayoría de los casos
ANALITICOS = ("llave_suelta", "riel")                      # volumen calculado a mano
PUNTUALES = ("clavija_suelta", "clavija_integral", "iman", "cruz", "lengueta", "bayoneta", "encastre")
TIPOS = PUNTUALES + ANALITICOS
MEDIDAS = {"lengueta": (12.0, 6.0)}                         # (ancho, profundidad); el resto usa W, D


def medida(tipo):
    return MEDIDAS.get(tipo, (W, D))
K = math.tan(math.radians(30))


def torre(lx=120.0, ly=80.0, lz=170.0):
    return BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), gp_Pnt(lx, ly, lz)).Shape()


def distancia(a, b):
    d = BRepExtrema_DistShapeShape(a, b)
    d.Perform()
    return d.Value()


def area_trapecio(base, tope, alto):
    return (base + tope) / 2 * alto


def esperado(tipo, largo=80.0):
    """(volumen que suman las partes menos el original, volumen de las piezas sueltas) calculado a mano para la torre
    120 × 80 cortada en z = 85 (el riel corre a lo largo del lado de 80 mm)."""
    gh = G / math.cos(math.radians(30))
    base_r, tope_r = W, W + 2 * D * K
    ranura_base, ranura_tope = W + 2 * gh, 2 * (W / 2 + gh + (D + G) * K)
    a_ranura = area_trapecio(ranura_base, ranura_tope, D + G)
    if tipo == "riel":
        return area_trapecio(base_r, tope_r, D) * largo - a_ranura * largo, 0.0
    if tipo == "llave_suelta":
        return -2 * a_ranura * largo, 2 * area_trapecio(base_r, tope_r, D) * largo
    r, n = W / 2, (1 if tipo == "bayoneta" else 2)      # la bayoneta va sola (se traba girando la pieza sobre ella)
    hueco = math.pi * (r + G) ** 2 * (D + G)
    if tipo == "clavija_integral":
        return n * (math.pi * r * r * D - hueco), 0.0
    return -2 * n * hueco, n * math.pi * r * r * 2 * D


@pytest.fixture(scope="module")
def casos(m):
    forma = torre()
    return {t: m.dividir(forma, (60, 40, 85), (0, 0, 1), t, *medida(t), G) for t in TIPOS}


def _vol(m, f):
    return 0.0 if f is None else m.volumen(f)


@pytest.mark.parametrize("tipo", TIPOS)
def test_partes_validas(m, casos, tipo):
    r = casos[tipo]
    assert m.es_valida(r.A) and m.es_valida(r.B) and m.n_solidos(r.A) == 1 and m.n_solidos(r.B) == 1
    assert all(m.es_valida(f) for _n, f in r.sueltas)
    assert len(r.sueltas) == {"clavija_suelta": 2, "cruz": 2, "llave_suelta": 1}.get(tipo, 0)


@pytest.mark.parametrize("tipo", ANALITICOS)
def test_volumen_conservado_a_mano(m, casos, tipo):
    r, v0 = casos[tipo], m.volumen(torre())
    dif, vol_sueltas = esperado(tipo)
    assert m.volumen(r.A) + m.volumen(r.B) - v0 == pytest.approx(dif, abs=0.5)
    assert sum(m.volumen(f) for _n, f in r.sueltas) == pytest.approx(vol_sueltas, abs=0.5)


@pytest.mark.parametrize("tipo", PUNTUALES)
def test_volumen_conservado_puntuales(m, casos, tipo):
    """Lo que suman las partes y las sueltas menos la pieza = lo que se agrega menos lo que se vacía, por conector."""
    from omnicad_plugin_cortar_unir import conectores
    r, pz = casos[tipo], conectores.construir(tipo, *medida(tipo), G)
    n = 1 if tipo == "bayoneta" else 2                  # la bayoneta va sola
    esp = n * (_vol(m, pz.unir_A) - _vol(m, pz.cortar_A) - _vol(m, pz.cortar_B) + _vol(m, pz.suelta))
    total = m.volumen(r.A) + m.volumen(r.B) + sum(m.volumen(f) for _n, f in r.sueltas) - m.volumen(torre())
    assert total == pytest.approx(esp, abs=0.5)
    assert len(r.centros) == n


@pytest.mark.parametrize("tipo", TIPOS)
def test_armadas_no_se_pisan(m, casos, tipo):
    r = casos[tipo]
    assert m.volumen(m._comun(r.A, r.B)) < 1e-6
    for _n, suelta in r.sueltas:
        assert m.volumen(m._comun(suelta, r.A)) < 1e-6 and m.volumen(m._comun(suelta, r.B)) < 1e-6


@pytest.mark.parametrize("tipo", TIPOS)
def test_holgura_medida_es_la_pedida(m, casos, tipo):
    r = casos[tipo]
    if tipo == "iman":
        return                                # sin pieza que encaje: solo bolsillos
    if r.sueltas:
        macho = m._compuesto([f for _n, f in r.sueltas])
        lejos = (distancia(macho, r.A), distancia(macho, r.B))
    else:                                     # el saliente está pegado a A: se mide contra B
        lejos = (distancia(r.unir_A, r.B),)
    assert min(lejos) == pytest.approx(G, abs=0.01)     # ni más justo ni más flojo que la holgura pedida


@pytest.mark.parametrize("tipo", TIPOS)
def test_pieza_real_sin_voladizo_nuevo(m, casos, tipo):
    """Sobre las piezas reales: A con la cara de corte arriba (ya está) y B girada 180°."""
    r = casos[tipo]
    giro = m._girar_180_x()
    a, _ = _voladizo_pieza(m, r.A)
    # la torre completa también se apoya en la cama de A (z mínimo): sin conectores el máximo es 0
    b, _ = _voladizo_pieza(m, m.mover(r.B, _girar_en_corte(m, giro)))
    assert max(a, b) <= 45.0 + 1e-6, (a, b)
    if tipo in ("riel", "llave_suelta"):
        assert max(a, b) >= 29.5                                               # el flanco de 30° se mide de verdad


def _girar_en_corte(m, giro):
    """Gira 180° sobre el eje x que pasa por el plano z = 85 (la cara de corte queda arriba)."""
    from OCP.gp import gp_Trsf, gp_Vec
    t = gp_Trsf()
    t.SetTranslation(gp_Vec(0, 0, 85))
    u = gp_Trsf()
    u.SetTranslation(gp_Vec(0, 0, -85))
    total = gp_Trsf()
    total.Multiply(t)
    total.Multiply(giro)
    total.Multiply(u)
    return total


@pytest.mark.parametrize("tipo", TIPOS)
def test_voladizo_de_cada_conector(m, tipo):
    detalle = m.voladizos_conectores(tipo, *medida(tipo), G)
    assert max(detalle.values()) <= 45.0
    ok, peor, _ = m.sin_soportes(tipo, *medida(tipo), G)
    esperado_ = {"riel": 30.0, "llave_suelta": 30.0, "iman": 0.0, "cruz": 0.0, "clavija_integral": 0.0, "lengueta": 0.0}
    assert ok
    if tipo in esperado_:
        assert peor == pytest.approx(esperado_[tipo], abs=1.5)
    else:                                     # tarugo, bayoneta, encastre: los chaflanes redondos, bajo el tope
        assert 35.0 <= peor <= 45.0


@pytest.mark.parametrize("tipo", ("riel", "llave_suelta"))
def test_control_negativo_flanco_de_60(m, tipo):
    detalle = m.voladizos_conectores(tipo, W, D, G, flanco=60.0)
    assert max(detalle.values()) == pytest.approx(60.0, abs=0.5)
    ok, peor, _ = m.sin_soportes(tipo, W, D, G, flanco=60.0)
    assert not ok and peor > 45.0


@pytest.mark.parametrize("plano", [((60, 40, 85), (0, 0, 1)), ((60, 40, 85), (1, 0, 0)), ((60, 40, 85), (0.3, -0.5, 0.8)),
                                   ((60, 40, 85), (math.sin(math.radians(30)), 0, math.cos(math.radians(30))))])
def test_cualquier_plano_parte_y_conserva(m, plano):
    forma = torre()
    r = m.dividir(forma, plano[0], plano[1], "clavija_integral", 6.0, 6.0, 0.1)
    assert m.es_valida(r.A) and m.es_valida(r.B)
    from omnicad_plugin_cortar_unir import conectores
    pz = conectores.construir("clavija_integral", 6.0, 6.0, 0.1)
    dif = 2 * (_vol(m, pz.unir_A) - _vol(m, pz.cortar_A) - _vol(m, pz.cortar_B))
    assert m.volumen(r.A) + m.volumen(r.B) - m.volumen(forma) == pytest.approx(dif, abs=0.5)
    assert m.volumen(m._comun(r.A, r.B)) < 1e-6


def test_secciones_con_hueco_y_cilindro(m):
    """Una sección redonda con un agujero en medio: las clavijas quedan en material, no en el hueco."""
    ax = gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1))
    tubo = m._cortar(BRepPrimAPI_MakeCylinder(ax, 40.0, 100.0).Shape(), BRepPrimAPI_MakeCylinder(ax, 15.0, 100.0).Shape())
    r = m.dividir(tubo, (0, 0, 50), (0, 0, 1), "clavija_integral", 6.0, 6.0, 0.1)
    assert len(r.centros) == 2
    for c in r.centros:
        assert 15.0 + 3.1 < math.hypot(c[0], c[1]) < 40.0 - 3.1, c
    assert m.es_valida(r.A) and m.es_valida(r.B)


@pytest.mark.parametrize("args, texto", [
    (("clavija_suelta", 0.0, 8.0, 0.1), "ancho"), (("clavija_suelta", 6.0, -1.0, 0.1), "profundidad"),
    (("clavija_suelta", 6.0, 8.0, -0.1), "(?i)holgura"), (("clavija_suelta", 6.0, 8.0, 5.0), "(?i)holgura"),
    (("clavija_suelta", 6.0, 300.0, 0.1), "profundidad máxima"), (("clavija_suelta", 500.0, 8.0, 0.1), "No entra: el ancho máximo"),
    (("riel", 500.0, 8.0, 0.1), "No entra"), (("inventado", 6.0, 8.0, 0.1), "desconocido")])
def test_valores_raros_dan_un_error_claro(m, args, texto):
    with pytest.raises(m.ErrorMotor, match=texto):
        m.dividir(torre(), (60, 40, 85), (0, 0, 1), *args)


def test_plano_fuera_de_la_pieza(m):
    with pytest.raises(m.ErrorMotor, match="no corta"):
        m.dividir(torre(), (60, 40, 500), (0, 0, 1), "riel", 6.0, 6.0, 0.1)


def test_varias_partes_en_la_seccion(m):
    """Una «U»: el corte pasa por dos brazos y cada uno recibe sus conectores."""
    base = torre(100, 40, 20)
    brazos = m._unir(BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 20), gp_Pnt(30, 40, 80)).Shape(),
                     BRepPrimAPI_MakeBox(gp_Pnt(70, 0, 20), gp_Pnt(100, 40, 80)).Shape())
    u = m._unir(base, brazos)
    r = m.dividir(u, (50, 20, 50), (0, 0, 1), "clavija_integral", 6.0, 6.0, 0.1)
    assert len(r.centros) == 4 and m.es_valida(r.A) and m.es_valida(r.B)
    assert np.array(sorted(c[0] for c in r.centros))[:2].max() < 30.0


# ------------------------------------------------------------------ colocación: cantidad, fila, puntos, pared mínima
def _corte(m, tipo="clavija_suelta", **kw):
    return m.dividir(torre(), (60, 40, 85), (0, 0, 1), tipo, 8.0, 6.0, 0.1, **kw)


def test_fila_a_la_distancia_pedida(m):
    r = _corte(m, cantidad=4, distancia=20.0)
    xs = sorted(c[0] for c in r.centros)
    assert np.diff(xs) == pytest.approx([20.0] * 3, abs=1e-6)
    assert [c[1] for c in r.centros] == pytest.approx([40.0] * 4)          # sobre el lado largo, centrada en el corte
    assert m.es_valida(r.A) and m.es_valida(r.B) and not r.avisos


def test_cada_distancia_pedida_se_respeta(m):
    for d in (10.0, 14.0, 25.0, 30.0):
        r = _corte(m, cantidad=3, distancia=d)
        assert np.diff(sorted(c[0] for c in r.centros)) == pytest.approx([d, d], abs=1e-6)


def test_fila_que_no_entra_avisa_y_pone_las_que_caben(m):
    r = _corte(m, cantidad=6, distancia=30.0)                              # la pieza mide 120: caben 4 de 6
    assert len(r.centros) == 4 and any("4 de 6" in a for a in r.avisos)


def test_separacion_menor_que_dos_diametros_se_rechaza(m):
    with pytest.raises(m.ErrorMotor, match="Separación mínima"):
        _corte(m, cantidad=3, distancia=5.0)


def test_con_una_cantidad_la_separacion_no_cuenta(m):
    assert len(_corte(m, cantidad=1, distancia=50.0).centros) == 1


def test_hasta_doce_conectores_y_ni_uno_mas(m):
    assert len(_corte(m, cantidad=12).centros) == 12
    with pytest.raises(m.ErrorMotor, match="1 a 12"):
        _corte(m, cantidad=13)


def test_tres_o_mas_sin_distancia_salen_en_fila_pareja(m):
    r = _corte(m, cantidad=4)
    assert np.diff(sorted(c[0] for c in r.centros)) == pytest.approx([30.0] * 3, abs=1e-6)
    assert {round(c[1], 6) for c in r.centros} == {40.0}


def test_conectores_nunca_se_tocan_ni_pisan_la_pared(m):
    r = _corte(m, cantidad=12)
    pts = np.array(r.centros)
    sep = np.hypot(pts[:, None, 0] - pts[None, :, 0], pts[:, None, 1] - pts[None, :, 1]) + np.eye(len(pts)) * 1e9
    assert sep.min() >= 2 * 4.0 + m.PARED_MIN - 1e-6                      # entre agujeros, la pared mínima
    for x, y, _z in pts:
        assert min(x, 120 - x, y, 80 - y) >= 4.0 + m.PARED_MIN - 1e-6    # al borde, la pared mínima
    assert m.es_valida(r.A) and m.es_valida(r.B)


def test_puntos_elegidos_a_distintas_distancias(m):
    elegidos = [(20, 40, 85), (35, 40, 85), (90, 40, 85)]               # separados 15 y 55
    r = _corte(m, puntos=elegidos, cantidad=2)
    assert sorted(round(c[0]) for c in r.centros) == [20, 35, 90] and not r.avisos


def test_puntos_malos_se_omiten_con_aviso(m):
    r = _corte(m, puntos=[(60, 40, 85), (61, 40, 85), (1, 40, 85), (300, 40, 85)])
    assert len(r.centros) == 1
    assert sum("toca a otro" in a for a in r.avisos) == 1 and sum("del borde" in a for a in r.avisos) == 1
    assert sum("no está sobre la sección" in a for a in r.avisos) == 1


def test_invertir_cambia_que_parte_lleva_el_saliente(m):
    normal = _corte(m, "clavija_integral")
    cambiado = _corte(m, "clavija_integral", invertir=True)
    assert (m.volumen(normal.A) - m.volumen(cambiado.A)) * (m.volumen(normal.B) - m.volumen(cambiado.B)) < 0


def _tubo(m, exterior, interior):
    ax = gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1))
    return m._cortar(BRepPrimAPI_MakeCylinder(ax, exterior, 100.0).Shape(), BRepPrimAPI_MakeCylinder(ax, interior, 100.0).Shape())


def test_pared_de_tubo_con_lugar_deja_la_pared_minima(m):
    r = m.dividir(_tubo(m, 40.0, 25.0), (0, 0, 50), (0, 0, 1), "clavija_integral", 6.0, 6.0, 0.1, cantidad=3)
    assert len(r.centros) == 3
    for c in r.centros:                        # la pared de cada lado del agujero: al menos PARED_MIN
        radio = math.hypot(c[0], c[1])
        assert 25.0 + 3.0 + m.PARED_MIN <= radio + 1e-6 and radio + 3.0 + m.PARED_MIN <= 40.0 + 1e-6
    assert m.es_valida(r.A) and m.es_valida(r.B) and m.n_solidos(r.A) == 1 and m.n_solidos(r.B) == 1


def test_tubo_de_pared_fina_no_se_perfora(m):
    with pytest.raises(m.ErrorMotor, match="muy chica"):     # pared de 3 mm: un tarugo de 6 no cabe con pared mínima
        m.dividir(_tubo(m, 20.0, 17.0), (0, 0, 50), (0, 0, 1), "clavija_integral", 6.0, 6.0, 0.1, cantidad=3)


def test_pared_fina_sin_lugar_da_error_claro(m):
    caja = torre(30, 30, 60)
    hueca = m._cortar(caja, BRepPrimAPI_MakeBox(gp_Pnt(2, 2, -1), gp_Pnt(28, 28, 61)).Shape())
    with pytest.raises(m.ErrorMotor, match="muy chica"):
        m.dividir(hueca, (15, 15, 30), (0, 0, 1), "clavija_suelta", 8.0, 6.0, 0.1)


# ------------------------------------------------------------------ encaje real de los conectores nuevos
def _a_la_parte(m, forma, dz):
    from OCP.gp import gp_Trsf, gp_Vec
    t = gp_Trsf()
    t.SetTranslation(gp_Vec(0, 0, dz))
    return m.mover(forma, t)


def test_bayoneta_se_traba_con_el_giro_y_se_saca_sin_el(m):
    """Alineada, la bayoneta queda trabada (tirar 1 mm choca); con la pieza girada 30° entra y sale libre."""
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt as P, gp_Trsf, gp_Vec
    r = m.dividir(torre(), (60, 40, 85), (0, 0, 1), "bayoneta", 12.0, 10.0, 0.1, cantidad=1)
    cx, cy, _z = r.centros[0]

    def b_movida(giro_grados, dz):
        t = gp_Trsf()
        t.SetRotation(gp_Ax1(P(cx, cy, 85), gp_Dir(0, 0, 1)), math.radians(giro_grados))
        u = gp_Trsf()
        u.SetTranslation(gp_Vec(0, 0, dz))
        total = gp_Trsf()
        total.Multiply(u)
        total.Multiply(t)
        return m.mover(r.B, total)

    assert m.volumen(m._comun(r.A, b_movida(0, 0))) < 1e-6              # alineada y sentada
    assert m.volumen(m._comun(r.A, b_movida(0, 1))) > 1.0               # alineada, tirar choca: está trabada
    assert m.volumen(m._comun(r.A, b_movida(30, 0))) < 1e-6             # girada 30° entra
    assert m.volumen(m._comun(r.A, b_movida(30, 1))) < 1e-6             # y sale libre


def _caja(m, x0, y0, z0, x1, y1, z1):
    from OCP.gp import gp_Pnt as P
    return BRepPrimAPI_MakeBox(P(x0, y0, z0), P(x1, y1, z1)).Shape()


def test_corte_sobre_un_hombro_no_deja_conectores_flotando(m):
    """Columna 40×40 con una tapa 100×100: el corte en la cara de la tapa pone los conectores solo donde hay columna."""
    pieza = m._unir(_caja(m, 30, 30, 0, 70, 70, 50), _caja(m, 0, 0, 50, 100, 100, 70))
    for tipo in ("clavija_integral", "bayoneta", "riel"):
        r = m.dividir(pieza, (50, 50, 50), (0, 0, 1), tipo, 8.0, 6.0 if tipo != "bayoneta" else 10.0, 0.1)
        assert m.n_solidos(r.A) == 1 and m.n_solidos(r.B) == 1, tipo
        assert all(30 <= c[0] <= 70 and 30 <= c[1] <= 70 for c in r.centros), tipo


def test_la_bayoneta_va_sola_y_avisa(m):
    r = m.dividir(torre(), (60, 40, 85), (0, 0, 1), "bayoneta", 12.0, 10.0, 0.1, cantidad=3)
    assert len(r.centros) == 1 and any("un solo conector" in a for a in r.avisos)


def test_un_hueco_no_se_acerca_a_un_vacio_interno(m):
    """Con un vacío a 7 mm del corte, un tarugo de 6 mm no entra abajo de él: va a un lugar con la pared entera."""
    pieza = m._cortar(_caja(m, 0, 0, 0, 100, 100, 100), _caja(m, 20, 20, 92, 80, 80, 99))
    r = m.dividir(pieza, (50, 50, 85), (0, 0, 1), "clavija_suelta", 8.0, 6.0, 0.1)
    assert len(r.centros) == 2 and _pared_real(m, r, pieza, 85) >= m.PARED_MIN - 1e-3, r.avisos


def _voladizo_pieza(m, forma):
    """(ángulo máximo desde la vertical, triángulos que miran hacia abajo) de una pieza apoyada en su cama (z mínimo)."""
    T, nrm = m._triangulos(forma)
    z0 = T[:, :, 2].min()
    en_cama = np.all(T[:, :, 2] <= z0 + 1e-6, axis=1)
    nz = nrm[:, 2]
    mask = (nz < -1e-9) & ~en_cama
    ang = np.degrees(np.arcsin(np.clip(-nz, -1, 1)))
    return (float(ang[mask].max()) if mask.any() else 0.0), int(mask.sum())


@pytest.mark.parametrize("valores,texto", [
    (dict(ancho=0.3), "mínimo"), (dict(ancho=float("nan")), "finitos"), (dict(cantidad=float("nan")), "finitos"),
    (dict(cantidad="x"), "números"), (dict(distancia=-20.0), "negativa"), (dict(distancia=float("nan")), "finitos"),
    (dict(cantidad=13), "1 a 12"), (dict(prof=float("inf")), "finitos")])
def test_valores_invalidos_dan_un_motivo_en_espanol(m, valores, texto):
    args = dict(ancho=8.0, prof=6.0, holgura=0.1, cantidad=2, distancia=0.0) | valores
    with pytest.raises(m.ErrorMotor, match=texto):
        m.dividir(torre(), (60, 40, 85), (0, 0, 1), "clavija_suelta", args["ancho"], args["prof"], args["holgura"],
                  args["cantidad"], distancia=args["distancia"])


def test_un_punto_fuera_de_la_pieza_lo_dice(m):
    with pytest.raises(m.ErrorMotor, match="Ningún punto"):
        m.dividir(torre(), (60, 40, 85), (0, 0, 1), "clavija_suelta", 8.0, 6.0, 0.1, puntos=[(500, 500, 85)])


def test_plano_pegado_a_una_cara_dice_que_la_parte_es_muy_fina(m):
    with pytest.raises(m.ErrorMotor, match="mide solo"):
        m.dividir(torre(), (60, 40, 1), (0, 0, 1), "clavija_suelta", 8.0, 6.0, 0.1)


def test_el_tope_de_12_vale_en_total_aunque_haya_varias_islas(m):
    """Un peine de 4 dientes con 12 por diente no pasa de 12 conectores en total (la previa no se pone lenta)."""
    dientes = [_caja(m, 25 * i, 0, 0, 25 * i + 15, 60, 40) for i in range(4)]
    base = _caja(m, 0, 0, 40, 90, 60, 60)
    pieza = m._compuesto([*dientes, base])
    r = m.dividir(pieza, (45, 30, 40), (0, 0, 1), "clavija_suelta", 4.0, 4.0, 0.1, cantidad=12)
    assert len(r.centros) <= 12 and any("máximo en total" in a for a in r.avisos)


def test_encastre_deja_ceder_a_los_dedos_lo_que_sobresale_el_gancho(m):
    from omnicad_plugin_cortar_unir import conectores
    for w in (8.0, 12.0, 20.0):
        dr = max(0.6, 0.08 * w)
        assert 0.71 * conectores.ancho_ranura_encastre(dr) >= dr + 0.2 - 1e-9, w


def test_conector_propio_con_hueco_no_pisa_las_partes(m):
    """Un tubo (con hueco interior) y una L: el bolsillo no se come al conector."""
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    ax = gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1))
    tubo = m._cortar(BRepPrimAPI_MakeCylinder(ax, 10.0, 20.0).Shape(), BRepPrimAPI_MakeCylinder(ax, 6.0, 20.0).Shape())
    ele = m._unir(_caja(m, 0, 0, 0, 20, 8, 20), _caja(m, 0, 0, 0, 8, 20, 20))
    for forma in (tubo, ele):
        r = m.dividir(torre(), (60, 40, 85), (0, 0, 1), "propio", 10.0, 6.0, 0.1, cantidad=1, conector=forma)
        conector = r.sueltas[0][1]
        assert m.volumen(m._comun(conector, r.A)) < 1e-3 and m.volumen(m._comun(conector, r.B)) < 1e-3


def _columna_y_tapa(m):
    """Dos piezas sueltas que se apoyan en z = 30: columna 40×40×30 y tapa 100×100×20."""
    return _caja(m, -20, -20, 0, 20, 20, 30), _caja(m, -50, -50, 30, 50, 50, 50)


@pytest.mark.parametrize("tipo", ["clavija_suelta", "clavija_integral", "iman", "cruz", "llave_suelta", "riel",
                                  "bayoneta", "encastre"])
def test_unir_piezas_pone_conectores_en_el_apoyo(m, tipo):
    columna, tapa = _columna_y_tapa(m)
    r = m.unir_piezas(columna, tapa, tipo, 10, 8, G)
    assert r.centros and all(abs(c[2] - 30) < 1e-6 and abs(c[0]) <= 20 and abs(c[1]) <= 20 for c in r.centros)
    assert m.es_valida(r.A) and m.es_valida(r.B)
    assert m.volumen(m._comun(r.A, r.B)) < 1e-3
    assert m.volumen(r.B) < m.volumen(tapa)                          # el hueco va en la segunda pieza


def test_unir_piezas_respeta_la_separacion(m):
    r = m.unir_piezas(*_columna_y_tapa(m), "clavija_integral", 6, 6, G, 3, distancia=12)
    assert sorted(round(float(c[0]), 6) for c in r.centros) == [-12, 0, 12]


@pytest.mark.parametrize("corrimiento, motivo", [(31, "no se tocan"), (25, "superponen")])
def test_unir_piezas_sin_apoyo_da_el_motivo(m, corrimiento, motivo):
    columna = _caja(m, -20, -20, 0, 20, 20, 30)
    tapa = _caja(m, -50, -50, corrimiento, 50, 50, corrimiento + 20)
    with pytest.raises(m.ErrorMotor, match=motivo):
        m.unir_piezas(columna, tapa, "clavija_suelta", 8, 8, G)


@pytest.mark.parametrize("ancho, prof, holgura", [(0, 8, 0.1), (-5, 8, 0.1), (1e9, 8, 0.1), (8, 1e9, 0.1), (8, -1, 0.1), (8, 8, -1),
                                                   (float("nan"), 8, 0.1)])
def test_los_valores_malos_se_rechazan_con_motivo(m, ancho, prof, holgura):
    with pytest.raises(m.ErrorMotor):
        m._numeros("clavija_suelta", ancho, prof, holgura, 1, 0)


def test_la_lengueta_de_fabrica_se_achica_y_avisa(m):
    from omnicad_plugin_cortar_unir import conectores
    pz = conectores.construir("lengueta", 8.0, 8.0, 0.1)
    assert pz.avisos and "lengüeta" in pz.avisos[0].lower()
    assert max(m.voladizos_de(pz).values()) <= m.TOPE_VOLADIZO
    assert not conectores.construir("lengueta", 12.0, 6.0, 0.1).avisos           # lo que entra, sin tocar


def test_los_textos_de_las_previas_entran_en_60_letras(m):
    from omnicad_plugin_cortar_unir import conectores
    textos = [a for t in ("lengueta", "bayoneta", "encastre") for a in conectores.construir(t, 12.0, 12.0, 0.1).avisos]
    assert textos and all(len(t) <= 60 for t in textos), [t for t in textos if len(t) > 60]


def test_la_lengueta_de_fabrica_entra_en_una_seccion_de_40_por_20(m):
    r = m.dividir(torre(80.0, 40.0, 20.0), (40, 20, 10), (1, 0, 0), "lengueta", 8.0, 8.0, G)
    assert len(r.centros) == 2 and r.unir_A is not None, r.avisos            # antes: «Sección muy chica» sin previa


@pytest.mark.parametrize("forma", ["cilindro", "tubo", "elipse"])
def test_seccion_redonda_admite_separacion_y_puntos_sobre_el_eje(m, forma):
    """B-2557: el vértice donde cierra la curva no puede dar vuelta el «adentro / afuera»."""
    eje = gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1))
    pieza = BRepPrimAPI_MakeCylinder(eje, 40, 60).Shape()
    if forma == "tubo":
        pieza = m._cortar(pieza, BRepPrimAPI_MakeCylinder(eje, 10, 60).Shape())
    elif forma == "elipse":
        cara = BRepBuilderAPI_MakeFace(BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(gp_Elips(eje, 40, 30)).Edge()).Wire()).Face()
        pieza = BRepPrimAPI_MakePrism(cara, gp_Vec(0, 0, 60)).Shape()
    corte = (pieza, (0, 0, 30), (0, 0, 1), "clavija_suelta", 8, 8, G)
    assert sorted(round(float(c[0])) for c in m.dividir(*corte, 2, distancia=40).centros) == [-20, 20]
    assert len(m.dividir(*corte, 2, puntos=[(-20, 0, 30), (20, 0, 30)]).centros) == 2


def _inclinada(m, forma):
    """(pieza, punto del corte) de B-2558: cilindro r40 con tapa cónica a 60° del eje, casquete de esfera o pared recta."""
    eje = gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1))
    if forma == "cono":
        abajo = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, -30), gp_Dir(0, 0, 1)), 40, 30).Shape()
        return m._unir(abajo, BRepPrimAPI_MakeCone(eje, 40, 0, 23.1).Shape()), (0, 0, 0)
    if forma == "casquete":
        return BRepPrimAPI_MakeSphere(gp_Pnt(0, 0, 0), 40).Shape(), (0, 0, 30)
    return BRepPrimAPI_MakeCylinder(eje, 40, 60).Shape(), (0, 0, 30)


def _pared_real(m, r, pieza, z):
    """Distancia mínima de los huecos de las dos partes a las caras de afuera de la pieza original."""
    caras, e = [], TopExp_Explorer(pieza, TopAbs_FACE)
    while e.More():
        caras.append(e.Current())
        e.Next()
    return min(distancia(h, c) for h in (r.cortar_A, r.cortar_B) if h is not None for c in caras)


@pytest.mark.parametrize("forma", ["cono", "casquete", "recta"])
@pytest.mark.parametrize("tipo, w, d", [("iman", 6, 5), ("clavija_suelta", 6, 5), ("clavija_integral", 6, 5), ("cruz", 6, 5)])
def test_la_pared_minima_se_mide_en_el_solido(m, forma, tipo, w, d):
    pieza, punto = _inclinada(m, forma)
    r = m.dividir(pieza, punto, (0, 0, 1), tipo, w, d, G)
    assert len(r.centros) == 2, r.avisos                    # hay lugar más adentro: entran los dos
    assert _pared_real(m, r, pieza, punto[2]) >= m.PARED_MIN - 1e-3


def test_un_punto_con_pared_fina_en_una_pared_inclinada_se_omite_y_lo_dice(m):
    pieza, punto = _inclinada(m, "cono")
    with pytest.raises(m.ErrorMotor, match="1,2 mm de pared"):
        m.dividir(pieza, punto, (0, 0, 1), "iman", 6, 5, G, puntos=[(26, 0, 0)])
    r = m.dividir(pieza, punto, (0, 0, 1), "iman", 6, 5, G, puntos=[(26, 0, 0), (0, 0, 0)])
    assert len(r.centros) == 1 and any("menos de 1,2 mm de pared" in a for a in r.avisos), r.avisos
    assert all(len(a) <= 60 for a in r.avisos)


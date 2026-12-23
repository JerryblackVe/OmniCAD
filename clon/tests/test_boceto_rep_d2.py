"""Paso D2 de la reparación de Boceto: H97 (las copias de un patrón siguen a la línea guía) y la ranura total en la vía
rápida de Rust."""
import math
import os
import zipfile

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import test_boceto_interaccion as T
from omnicad import api, nativo
from omnicad.restricciones import resolver
from omnicad.restricciones.boceto import Boceto
from omnicad.restricciones.solver import _Sistema, _grupos, foto

A30 = math.radians(30)


def u(grados):
    return math.cos(math.radians(grados)), math.sin(math.radians(grados))


def armar(ang=0.0, largo=50.0, **patron):
    """Línea guía suelta desde (0, 40) con `ang` grados y un círculo en (0, 0) repetido a lo largo de ella."""
    b = Boceto()
    linea = b.agregar_linea((0.0, 40.0), (largo * u(ang)[0], 40.0 + largo * u(ang)[1]))
    circulo = b.agregar_circulo((0.0, 0.0), 2.0)
    datos = {"cantidad1": 3, "distancia1": 20.0, "modo": "espaciado", "linea1": linea} | patron
    b.patron_rectangular([circulo], datos.pop("cantidad1"), datos.pop("distancia1"), **datos)
    return b, linea, circulo


def centros(b):
    """Centros de las copias (no del original, que es el primer círculo)."""
    return [b.coords(c.centro) for c in b.curvas.values() if c.tipo == "circulo"][1:]


def cerca(puntos, esperados):
    assert len(puntos) == len(esperados), (puntos, esperados)
    resto = list(puntos)
    for q in esperados:
        p = min(resto, key=lambda r: math.dist(r, q))
        assert math.dist(p, q) < 1e-6, (puntos, esperados)
        resto.remove(p)


def girar_linea(b, linea, grados, largo=50.0):
    """Arrastra el final de la línea, como la ventana: mueve el punto y resuelve con `arrastrado`."""
    previo = resolver(b, {})
    ln = b.curvas[linea]
    ax, ay = b.coords(ln.p1)
    b.puntos[ln.p2].x, b.puntos[ln.p2].y = ax + largo * u(grados)[0], ay + largo * u(grados)[1]
    return resolver(b, {}, ln.p2, previo, referencia=foto(b))


def test_arrastrar_la_linea_gira_las_copias():
    b, linea, _c = armar()
    ids = list(b.curvas)
    cerca(centros(b), [(20, 0), (40, 0)])
    assert girar_linea(b, linea, 30).ok
    cerca(centros(b), [(20 * math.cos(A30), 20 * math.sin(A30)), (40 * math.cos(A30), 40 * math.sin(A30))])
    assert list(b.curvas) == ids                       # los mismos ids
    assert resolver(b, {}).ok
    cerca(centros(b), [(20 * u(30)[0], 20 * u(30)[1]), (40 * u(30)[0], 40 * u(30)[1])])


@pytest.mark.parametrize("modo,distancia,paso", [("espaciado", 20.0, 20.0), ("extension", 30.0, 15.0)])
def test_extension_y_espaciado(modo, distancia, paso):
    b, linea, _c = armar(modo=modo, distancia1=distancia)
    girar_linea(b, linea, 90)
    cerca(centros(b), [(0, paso), (0, 2 * paso)])


def test_la_direccion_2_por_defecto_sigue_perpendicular():
    b, linea, _c = armar(cantidad2=2, distancia2=10.0)
    girar_linea(b, linea, 30)
    (ux, uy), (wx, wy) = u(30), u(120)
    cerca(centros(b), [(20 * i * ux + 10 * j * wx, 20 * i * uy + 10 * j * wy) for i in range(3) for j in range(2)
                       if i or j])
    assert b.patrones[0]["params"]["dir2"] == pytest.approx([wx, wy], abs=1e-9)


def test_la_direccion_2_con_angulo_propio_queda():
    b, linea, _c = armar(cantidad2=2, distancia2=10.0, dir2=u(60))
    girar_linea(b, linea, 20)
    (ux, uy), (wx, wy) = u(20), u(60)
    cerca(centros(b), [(20 * i * ux + 10 * j * wx, 20 * i * uy + 10 * j * wy) for i in range(3) for j in range(2)
                       if i or j])


def test_la_direccion_2_con_su_propia_linea():
    b = Boceto()
    l1 = b.agregar_linea((0.0, 40.0), (50.0, 40.0))
    l2 = b.agregar_linea((60.0, 40.0), (60.0, 90.0))
    c = b.agregar_circulo((0.0, 0.0), 2.0)
    b.patron_rectangular([c], 2, 20.0, 2, 10.0, modo="espaciado", linea1=l1, linea2=l2)
    ids = list(b.curvas)
    previo = resolver(b, {})
    fin = b.curvas[l2].p2
    b.puntos[fin].x, b.puntos[fin].y = 60.0 + 50 * u(45)[0], 40.0 + 50 * u(45)[1]
    assert resolver(b, {}, fin, previo).ok
    wx, wy = u(45)
    cerca([b.coords(b.curvas[i].centro) for i in ids[3:]], [(20, 0), (10 * wx, 10 * wy), (20 + 10 * wx, 10 * wy)])


def test_simetrico():
    b, linea, _c = armar(simetrico=True)
    girar_linea(b, linea, 30)
    ux, uy = u(30)
    cerca(centros(b), [(-20 * ux, -20 * uy), (20 * ux, 20 * uy)])


def test_copia_suprimida():
    b, linea, _c = armar(cantidad1=4, suprimir=(1,))
    girar_linea(b, linea, 90)
    cerca(centros(b), [(0, 20), (0, 60)])
    assert b.patrones[0]["suprimidos"] == [1]


def test_linea_invertida_y_de_largo_casi_cero():
    b, linea, _c = armar(cantidad2=2, distancia2=10.0)
    antes = centros(b)
    assert girar_linea(b, linea, 30, largo=1e-9).ok           # casi 0: no hay dirección, nada se mueve
    cerca(centros(b), antes)
    assert girar_linea(b, linea, 180).ok                      # invertida: las copias van con ella
    cerca(centros(b), [(-20, 0), (-40, 0), (0, -10), (-20, -10), (-40, -10)])


def test_linea_borrada_deja_las_copias_y_no_rompe():
    b, linea, _c = armar()
    girar_linea(b, linea, 90)
    b.eliminar(linea)
    assert resolver(b, {}).ok
    cerca(centros(b), [(0, 20), (0, 40)])


def test_lo_que_cuelga_de_una_copia_se_resuelve():
    """Una línea propia acotada contra una copia: al girar la guía se vuelve a resolver su parte."""
    b, linea, circulo = armar()
    copia = [c for c in b.curvas.values() if c.tipo == "circulo"][1].centro
    otra = b.agregar_linea((20.0, -15.0), (30.0, -15.0))
    b.agregar_restriccion("coincidente", [b.curvas[otra].p1, copia])
    b.agregar_restriccion("horizontal", [otra])
    assert resolver(b, {}).ok
    assert girar_linea(b, linea, 90).ok
    (px, py), (ox, oy) = b.coords(b.curvas[otra].p1), b.coords(b.curvas[circulo].centro)
    assert (px - ox, py - oy) == pytest.approx((0, 20), abs=1e-5)             # la copia giró
    assert (px, py) == pytest.approx(b.coords(copia), abs=1e-5)                 # y la línea sigue pegada a ella
    assert b.coords(b.curvas[otra].p2)[1] == pytest.approx(py, abs=1e-5)


def test_patron_de_una_copia_tambien_sigue():
    b, linea, _c = armar()
    copia = [c for c in b.curvas.values() if c.tipo == "circulo"][1]
    b.patron_rectangular([copia.id], 2, 5.0, modo="espaciado", dir1=(0.0, -1.0))
    anidada = list(b.curvas.values())[-1]
    assert girar_linea(b, linea, 90).ok
    assert b.coords(anidada.centro) == pytest.approx((0, 15), abs=1e-5)


def test_un_conflicto_en_otra_parte_no_congela_las_copias():
    b, linea, _c = armar()
    a = b.agregar_linea((100.0, 0.0), (110.0, 0.0))
    b.agregar_cota("distancia", [a], "10")
    b.agregar_cota("distancia", [a], "25")
    valores = {k.id: float(k.expresion) for k in b.cotas.values()}
    fin = b.curvas[linea].p2
    b.puntos[fin].x, b.puntos[fin].y = 0.0, 90.0        # la línea cambia sin arrastrar (cota, parámetro o la API)
    assert not resolver(b, valores).ok                   # el conflicto sigue ahí
    cerca(centros(b), [(0, 20), (0, 40)])


def test_una_copia_fija_no_se_mueve():
    b, linea, _c = armar()
    copia = [c for c in b.curvas.values() if c.tipo == "circulo"][1].centro
    b.agregar_restriccion("fijo", [copia])
    assert girar_linea(b, linea, 30).ok
    cerca(centros(b), [(20, 0), (40, 0)])


def test_copia_definida_solo_si_la_linea_lo_esta():
    b, linea, circulo = armar()
    b.agregar_restriccion("fijo", [circulo])
    copia = [c for c in b.curvas.values() if c.tipo == "circulo"][1].id
    assert copia not in resolver(b, {}).determinadas           # la línea gira: la copia también
    b.agregar_restriccion("horizontal", [linea])
    assert copia in resolver(b, {}).determinadas


def test_sin_linea_guia_y_circular_igual_que_antes():
    b = Boceto()
    linea = b.agregar_linea((0.0, 40.0), (50.0, 40.0))
    c = b.agregar_circulo((10.0, 0.0), 2.0)
    b.patron_rectangular([c], 3, 20.0, modo="espaciado")
    b.patron_circular([c], (0.0, 0.0), 4)
    assert not any("guia" in r for r in b.patrones)
    antes = [b.coords(k.centro) for k in b.curvas.values() if k.tipo == "circulo"]
    gdl = resolver(b, {}).gdl
    assert girar_linea(b, linea, 30).gdl == gdl == 7           # original (centro y radio) y la línea
    assert antes == [b.coords(k.centro) for k in b.curvas.values() if k.tipo == "circulo"]


def test_como_la_crea_la_ventana_con_expresiones_de_angulo():
    """La tarjeta guarda «Ángulo 1 = 0» aunque la dirección la dé la línea, y la ventana evalúa los patrones antes de
    resolver: la dirección 2 tiene que girar igual (línea dibujada de derecha a izquierda)."""
    b = Boceto()
    linea = b.agregar_linea((50.0, 40.0), (0.0, 40.0))
    c = b.agregar_circulo((0.0, 0.0), 2.0)
    expresiones = {"distancia1": "20", "angulo1": "0", "distancia2": "10", "angulo2": "90"}
    b.patron_rectangular([c], 2, 20.0, 2, 10.0, (-1.0, 0.0), u(90), "espaciado", linea1=linea, expresiones=expresiones)

    def ventana(*args):
        b.evaluar_patrones(lambda texto, tipo: float(texto))
        return resolver(b, {}, *args)
    previo = resolver(b, {})       # sin evaluar todavía: el primer evaluar llega con la línea ya movida
    fin = b.curvas[linea].p2
    b.puntos[fin].x, b.puntos[fin].y = 50 - 50 * u(30)[0], 40 - 50 * u(30)[1]        # 180° + 30°
    for _ in range(2):
        assert ventana(fin, previo).ok
        assert ventana().ok
    (ux, uy), (wx, wy) = u(210), u(120)
    cerca(centros(b), [(20 * ux, 20 * uy), (10 * wx, 10 * wy), (20 * ux + 10 * wx, 20 * uy + 10 * wy)])


@pytest.mark.parametrize("linea_tambien", [True, False])
def test_girar_el_patron_entero_no_gira_dos_veces(linea_tambien):
    b, linea, circulo = armar(cantidad2=2, distancia2=10.0)
    ids = [*([linea] if linea_tambien else []), *(k for k in b.curvas if k != linea)]
    b.transformar(ids, angulo=90.0)
    assert resolver(b, {}).ok
    cerca(centros(b), [(0, 20), (0, 40), (-10, 0), (-10, 20), (-10, 40)])


# ---------------------------------------------------------------- guardar, abrir y archivos de versiones anteriores
def vieja():
    """Lo que guardaba la versión anterior: la línea girada a 30° y las copias donde estaban, sin «guia»."""
    b, linea, _c = armar()
    fin = b.curvas[linea].p2
    b.puntos[fin].x, b.puntos[fin].y = 50 * u(30)[0], 40.0 + 50 * u(30)[1]
    d = b.a_dict()
    del d["patrones"][0]["guia"]
    return d, linea


def test_abrir_un_archivo_anterior_no_mueve_nada():
    d, _linea = vieja()
    b = Boceto.desde_dict(d)
    for _ in range(2):
        assert resolver(b, {}).ok
    cerca(centros(b), [(20, 0), (40, 0)])
    assert b.a_dict() == d
    copia = b.copia()                                          # el recálculo resuelve una copia
    assert resolver(copia, {}).ok
    cerca(centros(copia), [(20, 0), (40, 0)])


@pytest.mark.parametrize("tocar", [lambda b: b.agregar_punto(90.0, 90.0),
                                   lambda b: b.agregar_circulo((90.0, 90.0), 1.0)])
def test_al_tocar_el_boceto_se_acomodan(tocar):
    d, _linea = vieja()
    b = Boceto.desde_dict(d)
    resolver(b, {})
    tocar(b)
    assert resolver(b, {}).ok
    ux, uy = u(30)
    cerca(centros(b)[:2], [(20 * ux, 20 * uy), (40 * ux, 40 * uy)])


def test_tocado_guardado_y_abierto_sigue_a_la_linea():
    """Editado por la API (nadie resolvió el boceto guardado) y vuelto a abrir: no vuelve a «como se abrió»."""
    d, _linea = vieja()
    b = Boceto.desde_dict(d)
    b.agregar_punto(90.0, 90.0)
    otra = Boceto.desde_dict(b.a_dict())
    resolver(otra, {})
    cerca(centros(otra), [(20 * u(30)[0], 20 * u(30)[1]), (40 * u(30)[0], 40 * u(30)[1])])


# ---------------------------------------------------------------- API (lo mismo que la ventana)
def llamar(s, nombre, **args):
    r = api.llamar(s, nombre, {"sketch": "U", **args})
    assert r["ok"], r
    return r["result"]


def sesion():
    s = api.Sesion()
    api.llamar(s, "create_sketch", {"name": "U"})
    linea = llamar(s, "draw_line", start_x=0, start_y=40, end_x=50, end_y=40)["entities"][0]["id"]
    circulo = llamar(s, "draw_circle", center_x=0, center_y=0, radius=2)["entities"][0]["id"]
    llamar(s, "sketch_rectangular_pattern", entities=[circulo], count1=3, distance1=20, spacing="spacing",
           direction1_line=linea)
    return s, linea


def copias_api(s):
    vista = llamar(s, "get_sketch")
    return [tuple(e["center"]) for e in vista["entities"] if e["type"] == "circle"][1:]


def direccion(s, linea):
    b = s.doc.operaciones[-1].boceto
    vista = {p["id"]: p for p in llamar(s, "get_sketch")["points"]}
    ln = b.curvas[linea]
    (ax, ay), (bx, by) = ((vista[p]["x"], vista[p]["y"]) for p in (ln.p1, ln.p2))
    return (bx - ax) / math.hypot(bx - ax, by - ay), (by - ay) / math.hypot(bx - ax, by - ay)


def siguen(s, linea, grados):
    ux, uy = direccion(s, linea)
    assert math.degrees(math.atan2(uy, ux)) == pytest.approx(grados, abs=1e-2)
    for p, q in zip(sorted(copias_api(s)), sorted([(20 * ux, 20 * uy), (40 * ux, 40 * uy)]), strict=True):
        assert math.dist(p, q) < 1e-3, (copias_api(s), grados)


def test_api_cota_de_angulo_deshacer_rehacer_guardar_y_abrir(tmp_path):
    s, linea = sesion()
    base = llamar(s, "draw_line", start_x=0, start_y=60, end_x=50, end_y=60)["entities"][0]["id"]
    llamar(s, "add_constraint", type="fix", entities=[base])
    cota = llamar(s, "add_dimension", type="angle", entities=[base, linea], value="0.001")["dimension"]
    llamar(s, "edit_dimension", dimension=cota["id"] if isinstance(cota, dict) else cota, value="30")
    ux, uy = direccion(s, linea)
    ang = math.degrees(math.atan2(uy, ux))
    assert abs(abs(ang) - 30) < 0.01 or abs(abs(ang) - 150) < 0.01, ang
    siguen(s, linea, ang)
    assert api.llamar(s, "undo", {})["ok"]
    siguen(s, linea, 0)
    assert api.llamar(s, "redo", {})["ok"]
    siguen(s, linea, ang)
    ruta = str(tmp_path / "h97.omnicad")
    assert api.llamar(s, "save_document", {"path": ruta})["ok"]
    assert zipfile.is_zipfile(ruta)
    otra = api.Sesion()
    assert api.llamar(otra, "open_document", {"path": ruta})["ok"]
    siguen(otra, linea, ang)


def test_api_parametro():
    s, linea = sesion()
    assert api.llamar(s, "create_parameter", {"name": "giro", "expression": "1 deg"})["ok"]
    base = llamar(s, "draw_line", start_x=0, start_y=60, end_x=50, end_y=60)["entities"][0]["id"]
    llamar(s, "add_constraint", type="fix", entities=[base])
    llamar(s, "add_dimension", type="angle", entities=[base, linea], value="giro")
    assert api.llamar(s, "set_parameter", {"name": "giro", "expression": "40 deg"})["ok"]
    ux, uy = direccion(s, linea)
    ang = math.degrees(math.atan2(uy, ux))
    assert abs(abs(ang) - 40) < 0.01 or abs(abs(ang) - 140) < 0.01, ang
    siguen(s, linea, ang)


def test_api_arrastre_igual_que_la_ventana():
    s, linea = sesion()
    b = s.doc.operaciones[-1].boceto.copia()
    fin = b.curvas[linea].p2
    llamar(s, "move_sketch_point", point=fin, x=50 * u(30)[0], y=40 + 50 * u(30)[1])
    siguen(s, linea, 30)
    previo = resolver(b, {})
    b.puntos[fin].x, b.puntos[fin].y = 50 * u(30)[0], 40 + 50 * u(30)[1]
    resolver(b, {}, fin, previo)
    for p, q in zip(sorted(copias_api(s)), sorted(centros(b)), strict=True):
        assert math.dist(p, q) < 1e-3


# ---------------------------------------------------------------- ranura total por la vía rápida
def ranura_total():
    s = api.Sesion()
    api.llamar(s, "create_sketch", {"name": "U"})
    llamar(s, "draw_slot", points=[[0, 0], [40, 10]], width=8, kind="overall")
    llamar(s, "draw_line", start_x=0, start_y=-20, end_x=30, end_y=-20)
    return s.doc.operaciones[-1].boceto


def mover_punta(b):
    """Corre una punta y devuelve todas las coordenadas resueltas."""
    previo = resolver(b, {})
    punta = next(r.entidades[0] for r in b.restricciones.values() if r.datos.get("punta"))
    b.puntos[punta].x += 3.0
    b.puntos[punta].y += 1.0
    assert resolver(b, {}, punta, previo).ok
    assert resolver(b, {}).ok
    return [v for p in sorted(b.puntos) for v in b.coords(p)]


def sistemas(b):
    valores = {c.id: float(c.expresion.split()[0]) for c in b.cotas.values()}
    return [_Sistema(b, valores, g, fusionar=True, derivar=True) for g in _grupos(b)]


def test_ranura_total_va_por_rust_y_da_lo_mismo(monkeypatch):
    if not hasattr(nativo.disponible(), "CintaBoceto"):
        pytest.skip("sin el módulo de Rust")
    try:
        nativo.disponible().CintaBoceto([33], list(range(8)), [], [], 8)
    except ValueError:
        pytest.skip("el _rs compilado es anterior al término PMA: recompilar")
    base = ranura_total()
    con = sistemas(base)
    assert con and all(s._cinta is not None for s in con), "un _rs sin PMA deja la ranura total en Python"
    rapido = mover_punta(base.copia())
    monkeypatch.setattr(nativo, "disponible", lambda: None)
    assert mover_punta(base.copia()) == pytest.approx(rapido, abs=1e-7)


def test_un_rs_viejo_cae_solo_a_python(monkeypatch):
    real = nativo.disponible()

    class Viejo:
        def __getattr__(self, nombre):
            return getattr(real, nombre)

        def CintaBoceto(self, tipos, *args):
            if 33 in tipos:
                raise ValueError("Término del solver desconocido.")
            return real.CintaBoceto(tipos, *args)
    if real is None:
        pytest.skip("sin el módulo de Rust")
    base = ranura_total()
    monkeypatch.setattr(nativo, "disponible", Viejo)
    assert any(s._cinta is None for s in sistemas(base))
    mover_punta(base)


# ---------------------------------------------------------------- la ventana, con el ratón
app_qt = T.app_qt
_cerrar_lienzos = T._cerrar_lienzos


def test_ventana_arrastrar_la_linea_guia_con_el_raton(app_qt):
    b, linea, _c = armar(largo=40.0)
    lz = T._lienzo(app_qt, b)
    T._arrastrar(lz, (40, 40), (0, 80))                       # el final de la línea: de 0° a 90°
    ax, ay = b.coords(b.curvas[linea].p1)
    bx, by = b.coords(b.curvas[linea].p2)
    ux, uy = (bx - ax) / math.hypot(bx - ax, by - ay), (by - ay) / math.hypot(bx - ax, by - ay)
    assert uy > 0.99, (ux, uy)
    cerca(centros(b), [(20 * ux, 20 * uy), (40 * ux, 40 * uy)])

"""Lote 29C del carril Reparar."""

import math

import pytest
import test_boceto_rep_pantalla as rep
from PySide6.QtTest import QTest
from test_boceto_cola_28c import _clic_mm, _eje_perdido
from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.restricciones import Boceto, resolver
from omnicad.restricciones.boceto_entidades import ArcoElipse

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana      # las mismas fixtures


def _pedir(s, herramienta, **a):
    r = api.llamar(s, herramienta, a)
    assert r["ok"], r
    return r


@pytest.mark.parametrize("horizontal", [True, False])
def test_espejar_con_cotas_horizontales_y_verticales_no_se_deshace(horizontal):
    b = Boceto()
    abajo, derecha, *_ = b.agregar_rectangulo((10, 5), (40, 25))
    ids = [b.agregar_cota("distancia_h", [abajo], 30), b.agregar_cota("distancia_v", [derecha], 20)]
    sx, sy = (-1, 1) if horizontal else (1, -1)
    espejado = {p.id: (sx * p.x, sy * p.y) for p in b.puntos.values()}
    b.reflejar(list(b.curvas), (0, 0), horizontal)
    resolver(b, dict(zip(ids, (30.0, 20.0), strict=True)))
    assert {p.id: (p.x, p.y) for p in b.puntos.values()} == {i: pytest.approx(q, abs=1e-6) for i, q in espejado.items()}


def test_espejar_una_cota_entre_puntos_cambia_su_signo_y_por_api_queda():
    s = api.Sesion()
    _pedir(s, "create_sketch", plane="XY", name="B")
    r = _pedir(s, "draw_line", sketch="B", start_x=10, start_y=0, end_x=30, end_y=8)["result"]
    _pedir(s, "add_dimension", sketch="B", type="horizontal", entities=r["points"], value=20)
    _pedir(s, "transform_sketch", sketch="B", mirror="horizontal", center_x=0, center_y=0)
    puntos = {p["id"]: (p["x"], p["y"]) for p in _pedir(s, "get_sketch", sketch="B")["result"]["points"]}
    assert [puntos[i] for i in r["points"]] == [pytest.approx(q, abs=1e-6) for q in ((-10, 0), (-30, 8))]


@pytest.mark.parametrize("horizontal", [True, False])
@pytest.mark.parametrize("tipo", ["elipse", "arco_elipse"])
def test_b1681_espejar_un_ovalo_deja_cada_punto_de_la_copia_en_su_espejo(tipo, horizontal):
    b = Boceto()
    if tipo == "elipse":
        madre = b.agregar_elipse((10, 5), (30, 5), 8)
    else:
        c, m, pi, pf = (b._punto(p) for p in ((10, 5), (30, 5), (30, 5), (10, 13)))      # un cuarto, como lo deja Recortar
        madre = b._agregar_curva(ArcoElipse(b._nuevo_id(), c, m, 8, pi, pf))
    b.desfasar(madre, 1.0)
    sx, sy = (-1, 1) if horizontal else (1, -1)
    espejado = {p.id: (sx * p.x, sy * p.y) for p in b.puntos.values()}
    b.reflejar(list(b.curvas), (0, 0), horizontal)
    resolver(b, {k: 1.0 for k in b.cotas})
    assert {p.id: (p.x, p.y) for p in b.puntos.values()} == {i: pytest.approx(q, abs=1e-6) for i, q in espejado.items()}


def test_b1971_patron_con_guia_inclinada_la_direccion_2_nace_perpendicular():
    s = api.Sesion()
    _pedir(s, "create_sketch", plane="XY", name="B")
    guia = _pedir(s, "draw_line", sketch="B", start_x=0, start_y=0, end_x=30, end_y=40, construction=True)
    circulo = _pedir(s, "draw_circle", sketch="B", center_x=50, center_y=0, radius=2)["result"]["entities"][0]["id"]
    r = _pedir(s, "sketch_rectangular_pattern", sketch="B", entities=[circulo], count1=2, distance1=10, count2=2,
               distance2=10, spacing="spacing", direction1_line=guia["result"]["entities"][0]["id"])["result"]
    patron = _pedir(s, "get_sketch", sketch="B")["result"]["patterns"][0]
    assert r["pattern"] == patron["id"]
    assert patron["parameters"]["angle2"] == pytest.approx(math.degrees(math.atan2(40, 30)) + 90, abs=1e-3)


def test_b1971_en_el_panel_el_angulo_2_sigue_a_la_guia_hasta_que_se_escribe(ventana):
    v = ventana
    b = Boceto()
    guia = b.agregar_linea((0, 0), (30, 40))
    circulo = b.agregar_circulo((50, 0), 2)
    v._iniciar_boceto(b, geo.Plano("XY"), {"op": None, "plano": "XY", "marco": None})
    QTest.qWait(300)
    lz = v.modo_boceto.lienzo
    lz.seleccion = [circulo]
    lz.set_herramienta("patron_rectangular")
    control = lz.patron
    control.elegir_campo("dir1")
    centro = (15.0, 20.0)
    _clic_mm(v, *centro, 0.0)
    assert control.lineas["dir1"] == guia
    assert float(control.textos["angulo2"]) == pytest.approx(143.13, abs=0.05)
    panel = control.panel
    panel.casillas["dos"].setChecked(True)
    assert control.parametros()["dir2"] == [pytest.approx(-0.8, abs=1e-12), pytest.approx(0.6, abs=1e-12)]
    control.limpiar_campo("dir1")
    assert control.textos["angulo2"] == "90"
    panel.campos["angulo2"].selectAll()
    QTest.keyClicks(panel.campos["angulo2"], "100")
    control.elegir_campo("dir1")
    _clic_mm(v, *centro, 0.0)
    assert control.textos["angulo2"] == "100"


def _patron_con_esquina(tipo, hacer):
    """Rectángulo, su patrón y un empalme o chaflán sobre la copia (curvas 0 y 1 de la copia)."""
    b = Boceto()
    lados = b.agregar_rectangulo((10, 0), (20, 10))
    if tipo == "rectangular":
        b.patron_rectangular(lados, 2, 30, modo="espaciado")
    else:
        b.patron_circular(lados, (0.0, 0.0), 2, 90.0)
    copia = [i for i in b.patrones[0]["copias"]["0"] if i in b.curvas]
    union = hacer(b, copia[0], copia[1])
    return b, lados, copia, union


def _resuelto(b):
    resolver(b, {k: float(str(c.expresion).split()[0]) for k, c in b.cotas.items() if not c.referencia and c.tipo != "angulo"})
    return {p.id: (p.x, p.y) for p in b.puntos.values()}


@pytest.mark.parametrize("tipo", ["rectangular", "circular"])
@pytest.mark.parametrize("hacer", [lambda b, a, c: b.empalme(a, c, 3), lambda b, a, c: b.chaflan(a, c, 3)],
                         ids=["empalme", "chaflan"])
def test_b1666_editar_el_patron_deja_el_empalme_en_la_copia_nueva(tipo, hacer):
    b, lados, copia, union = _patron_con_esquina(tipo, hacer)
    antes = {cid: [b.coords(p) for p in b.curvas[cid].puntos()] for cid in lados}
    largos = [math.dist(*b._extremos_linea(c)) for c in copia[:2]]
    avisos = len(b.avisos_patron)
    cambio = {"distancia1": 50.0} if tipo == "rectangular" else {"angulo_total": 120.0}
    assert b.editar_patron(b.patrones[0]["id"], **cambio) == []
    assert len(b.avisos_patron) == avisos
    puntos = _resuelto(b)
    for cid in lados:                                            # el original no se deforma
        assert [puntos[p] for p in b.curvas[cid].puntos()] == [pytest.approx(q, abs=1e-6) for q in antes[cid]]
    assert [math.dist(*b._extremos_linea(c)) for c in copia[:2]] == pytest.approx(largos, abs=1e-6)
    for c in copia[:2]:                                          # la línea sigue unida al arco o al chaflán
        assert set(b.curvas[c].extremos()) & set(b.curvas[union].extremos())


def test_b1666_un_empalme_entre_la_copia_y_una_linea_propia_queda_suelto_y_avisa():
    b = Boceto()
    lados = b.agregar_rectangulo((10, 0), (20, 10))
    b.patron_rectangular(lados, 2, 30, modo="espaciado")
    copia = [i for i in b.patrones[0]["copias"]["0"] if i in b.curvas]
    esquina = b.coords(b.curvas[copia[0]].p1)
    propia = b.agregar_linea(b.curvas[copia[0]].p1, (esquina[0], esquina[1] - 8))
    arco = b.empalme(copia[0], propia, 2)
    antes = [b.coords(p) for p in b.curvas[arco].puntos()]
    b.editar_patron(b.patrones[0]["id"], distancia1=50.0)
    assert [r.tipo for r in b.restricciones.values() if arco in r.entidades] == ["tangente"]     # solo la de la propia
    assert [b.coords(p) for p in b.curvas[arco].puntos()] == antes
    assert any("copia" in a for a in b.avisos_patron)


def test_b1666_las_cuatro_esquinas_redondeadas_de_la_copia_viajan_enteras():
    b = Boceto()
    lados = b.agregar_rectangulo((10, 0), (30, 20))
    b.patron_rectangular(lados, 2, 30, modo="espaciado")
    copia = [i for i in b.patrones[0]["copias"]["0"] if i in b.curvas]
    arcos = [b.empalme(copia[k], copia[(k + 1) % 4], 3) for k in range(4)]
    antes = {(a, i): b.coords(p) for a in arcos for i, p in enumerate(b.curvas[a].puntos())}
    b.editar_patron(b.patrones[0]["id"], distancia1=50.0)
    _resuelto(b)
    ahora = {(a, i): b.coords(p) for a in arcos for i, p in enumerate(b.curvas[a].puntos())}
    assert ahora == {k: pytest.approx((x + 20, y), abs=1e-6) for k, (x, y) in antes.items()}
    assert b.avisos_patron == []


def _spline_cortada(modo, cortar):
    b = Boceto()
    sp = b.agregar_spline([(0, 0), (10, 8), (20, 0), (30, 8), (40, 0)], modo)
    b.agregar_linea((25, -10), (25, 20))
    cortar(b, sp)
    return b, [c for c in b.curvas.values() if c.tipo == "spline"]


@pytest.mark.parametrize("cortar", [lambda b, sp: b.recortar(sp, (35, 3)), lambda b, sp: b.partir(sp, (25, 3))],
                         ids=["recortar", "partir"])
def test_b1672_cortar_una_spline_de_ajuste_no_suma_puntos_a_la_vista(ventana, cortar):
    b, splines = _spline_cortada("ajuste", cortar)
    assert splines and all(c.cortada for c in splines)
    ventana._iniciar_boceto(b, geo.Plano("XY"), {"op": None, "plano": "XY", "marco": None})
    QTest.qWait(300)
    lz = ventana.modo_boceto.lienzo
    polos = {p for c in lz.b.curvas.values() if c.tipo == "spline" for p in c.pts[1:-1]}
    assert polos and polos <= lz._ocultos()[1]                                  # ni se ven ni se eligen
    puntas = {p for c in lz.b.curvas.values() if c.tipo == "spline" for p in c.extremos()}
    assert not puntas & lz._ocultos()[1]


def test_b1672_la_marca_se_guarda_aparte_y_una_de_control_sigue_mostrando_sus_polos():
    b, splines = _spline_cortada("ajuste", lambda b, sp: b.recortar(sp, (35, 3)))
    d = b.a_dict()
    assert d["cortadas"] == [c.id for c in splines] and all("cortada" not in c for c in d["curvas"])
    assert [c.cortada for c in Boceto.desde_dict(d).curvas.values() if c.tipo == "spline"] == [True]
    _b, splines = _spline_cortada("control", lambda b, sp: b.recortar(sp, (35, 3)))
    assert splines and not any(c.cortada for c in splines)


@pytest.mark.parametrize(("herramienta", "datos"), [
    ("draw_circle_3d", {"center": [0, 0, 0], "radius": 1e9}),
    ("draw_ellipse_3d", {"center": [0, 0, 0], "major_end": [10, 0, 0], "minor_radius": 1e9})])
def test_b1921_un_radio_de_mas_de_1_km_se_rechaza(herramienta, datos):
    s = api.Sesion()
    _pedir(s, "create_sketch", plane="XY", name="B")
    r = api.llamar(s, herramienta, {"sketch": "B", **datos})
    assert not r["ok"] and "máximo 1 km" in r["mensaje"], r
    assert _pedir(s, "draw_circle_3d", sketch="B", center=[0, 0, 0], radius=1e6)      # el tope justo vale


def test_b1922_el_boceto_3d_no_sigue_a_un_cuerpo_posterior():
    s = api.Sesion()
    _pedir(s, "create_box", length=10, width=10, height=10)
    _pedir(s, "create_sketch", plane="XY", name="B")
    linea = _pedir(s, "draw_line", sketch="B", start_x=-3, start_y=0, end_x=3, end_y=0)["result"]["entities"][0]["id"]
    _pedir(s, "create_box", length=4, width=4, height=20)
    antes = _pedir(s, "get_sketch", sketch="B")["result"]
    for herramienta, datos in (("include_3d_geometry", {"faces": ">Z", "body": "Cuerpo2"}),
                               ("include_3d_geometry", {"vertices": [[2, 2, 20]], "body": "Cuerpo2"}),
                               ("intersect_curves", {"bodies": ["Cuerpo2"], "references": ["XZ"]})):
        r = api.llamar(s, herramienta, {"sketch": "B", **datos})
        assert not r["ok"] and "después del boceto" in r["mensaje"], (herramienta, r)
    assert _pedir(s, "get_sketch", sketch="B")["result"] == antes
    # lo de antes, lo propio y lo sin vínculo siguen andando, sin avisos
    for herramienta, datos in (("include_3d_geometry", {"faces": ">Z", "body": "Cuerpo1"}),
                               ("intersect_curves", {"faces": ">Z", "body": "Cuerpo1", "curves": [linea]}),
                               ("include_3d_geometry", {"faces": ">Z", "body": "Cuerpo2", "link": False})):
        assert _pedir(s, herramienta, sketch="B", **datos)["avisos"] == []


def test_revincular_en_la_ventana_deja_elegir_un_eje_de_trabajo_con_el_clic(ventana):
    v = ventana
    v.resize(1400, 900)
    s = api.Sesion(v.doc)
    otro = _pedir(s, "create_construction_axis", type="dos_planos", references=["XY", "YZ"])["result"]["axis"]["id"]
    lz, mensajes = _eje_perdido(v, s)                       # se proyectó el eje X y se suprimió
    assert {"plano", "eje", "punto", "punto_boceto", "curva_boceto"} <= lz._filtros_proyeccion()
    _clic_mm(v, 0, 8, 0)                                     # el eje de trabajo sobre Y
    assert not lz.perdidas, (mensajes, v.cuadros)
    registro = lz.b.proyecciones[0]
    assert registro["refs"] == [{"tipo": "eje", "id": otro}] and registro["infinitas"]
    a, b = (lz.b.coords(p) for p in lz.b.curvas[registro["ids"][0]].puntos())
    assert abs(a[0]) < 1e-6 and abs(b[0]) < 1e-6 and abs(a[1] - b[1]) > 1


def test_b1672_recortar_una_conica_sigue_andando():
    b = Boceto()
    conica = b.agregar_conica((0, 0), (10, 10), (20, 0), 0.5)
    b.agregar_linea((12, -10), (12, 20))
    b.recortar(conica, (16, 3))
    assert [c.cortada for c in b.curvas.values() if c.tipo == "spline"] == [False]


def test_b1666_editar_el_patron_no_borra_restricciones_propias_que_no_son_tangencias():
    b = Boceto()
    lados = b.agregar_rectangulo((10, 0), (30, 20))
    b.patron_rectangular(lados, 2, 30, modo="espaciado")
    copia = next(i for i in b.patrones[0]["copias"]["0"] if i in b.curvas)
    x, y = b.coords(b.curvas[copia].p1)
    propia = b.agregar_linea((x + 8, y - 10), (x + 8, y))
    b.recortar(copia, (x + 2, y))
    b.agregar_restriccion("perpendicular", [propia, copia])
    b.editar_patron(b.patrones[0]["id"], distancia1=50.0)
    assert any(r.tipo == "perpendicular" for r in b.restricciones.values())


def _panel_con_guia_inclinada(v):
    """Patrón rectangular hecho en el panel con una guía a 33,333° como dirección 1 y la 2 sin tocar, a 200 mm."""
    b = Boceto()
    g = math.radians(33.333)
    b.agregar_linea((0, 0), (40 * math.cos(g), 40 * math.sin(g)))
    circulo = b.agregar_circulo((50, 0), 2)
    v._iniciar_boceto(b, geo.Plano("XY"), {"op": None, "plano": "XY", "marco": None})
    QTest.qWait(300)
    lz = v.modo_boceto.lienzo
    lz.seleccion = [circulo]
    lz.set_herramienta("patron_rectangular")
    control = lz.patron
    control.elegir_campo("dir1")
    _clic_mm(v, 20 * math.cos(g), 20 * math.sin(g), 0.0)
    control.panel.casillas["dos"].setChecked(True)
    for campo in ("distancia1", "distancia2"):
        control.panel.campos[campo].selectAll()
        QTest.keyClicks(control.panel.campos[campo], "200")
    assert control.aceptar()
    return lz


def _sin_moverse_al_reabrir(b):
    """Guardar, reabrir y recalcular los patrones (lo que hace cambiar un parámetro): nada se corre."""
    antes = {p.id: (p.x, p.y) for p in b.puntos.values()}
    otro = Boceto.desde_dict(b.a_dict())
    otro.evaluar_patrones(lambda texto, _tipo: float(texto.replace(",", ".")))
    assert {p.id: (p.x, p.y) for p in otro.puntos.values()} == {i: pytest.approx(q, abs=1e-6) for i, q in antes.items()}


def test_b1971_el_redondeo_del_campo_no_corre_las_copias_al_reabrir_ni_al_editar(ventana):
    lz = _panel_con_guia_inclinada(ventana)
    g = math.radians(33.333 + 90)
    assert lz.b.patrones[0]["params"]["dir2"] == [pytest.approx(math.cos(g), abs=1e-9), pytest.approx(math.sin(g), abs=1e-9)]
    _sin_moverse_al_reabrir(lz.b)
    antes = {p.id: (p.x, p.y) for p in lz.b.puntos.values()}
    assert lz.editar_patron(lz.b.patrones[0]["id"]) is not False
    assert lz.patron.aceptar()                                               # sin tocar nada
    assert {p.id: (p.x, p.y) for p in lz.b.puntos.values()} == {i: pytest.approx(q, abs=1e-6) for i, q in antes.items()}
    _sin_moverse_al_reabrir(lz.b)


def test_b1666_una_linea_sola_empalmada_en_las_dos_puntas_no_revienta():
    b = Boceto()
    linea = b.agregar_linea((20, 0), (40, 0))
    b.patron_rectangular([linea], 2, 30, dir1=(0.0, 1.0), modo="espaciado")
    copia = next(i for i in b.patrones[0]["copias"]["0"] if i in b.curvas)
    p, q = b.curvas[copia].extremos()
    izq = b.agregar_linea(p, (20, 45))
    der = b.agregar_linea(q, (40, 45))
    arcos = [b.empalme(copia, otra, 3) for otra in (izq, der)]
    b.editar_patron(b.patrones[0]["id"], distancia1=50.0)
    assert set(arcos) <= set(b.curvas)
    _resuelto(b)


@pytest.mark.parametrize("seguidos", [None, set()], ids=["como_es", "sin_ningun_punto_seguido"])
def test_b1666_el_radio_copiado_con_su_tapa_gira_entero(seguidos, monkeypatch):
    """Patrón circular: el arco viaja con el giro exacto de su copia, sin depender de cuántos puntos le queden."""
    if seguidos is not None:
        real = Boceto._rehacer_esquinas
        monkeypatch.setattr(Boceto, "_rehacer_esquinas",
                            lambda self, antes, despues, puntas, copia_de, _s, *resto:
                            real(self, antes, despues, puntas, copia_de, seguidos, *resto))
    """Copia con un solo punto propio y las dos curvas de la esquina copiadas: el arco viaja con el giro correcto."""
    b = Boceto()
    centro = b._punto((0, 0))
    radio = b.agregar_linea(centro, (30, 0))
    tapa = b.agregar_linea(b.curvas[radio].p2, (30, 20))
    b.patron_circular([radio, tapa], centro, 2, 90.0)
    copias = [i for i in b.patrones[0]["copias"]["0"] if i in b.curvas]
    arco = b.empalme(copias[0], copias[1], 3)
    antes = [b.coords(p) for p in b.curvas[arco].puntos()]
    b.editar_patron(b.patrones[0]["id"], angulo_total=120.0)
    g = math.radians(30)
    girado = [(x * math.cos(g) - y * math.sin(g), x * math.sin(g) + y * math.cos(g)) for x, y in antes]
    assert [b.coords(p) for p in b.curvas[arco].puntos()] == [pytest.approx(q, abs=1e-6) for q in girado]


@pytest.mark.parametrize("tipo", ["rectangular", "circular"])
def test_32c_editar_en_el_panel_un_patron_sin_expresiones_conserva_los_valores_exactos(ventana, tipo):
    """Lo hecho por el núcleo no tiene expresiones: el campo muestra 3 decimales y antes eso era lo que se guardaba."""
    b = Boceto()
    circulo = b.agregar_circulo((50, 0), 2)
    if tipo == "rectangular":
        b.patron_rectangular([circulo], 2, 20.1234567, 2, 15.7654321, (1.0, 0.0), (0.0, 1.0), "espaciado")
        quedan = {"distancia1": 20.1234567, "distancia2": 15.7654321}
    else:
        b.patron_circular([circulo], (1.2345678, 2.3456789), 3, 123.4567891)
        quedan = {"angulo_total": 123.4567891, "centro": [1.2345678, 2.3456789]}
    ventana._iniciar_boceto(b, geo.Plano("XY"), {"op": None, "plano": "XY", "marco": None})
    QTest.qWait(300)
    lz = ventana.modo_boceto.lienzo
    assert lz.editar_patron(lz.b.patrones[0]["id"]) is not False
    assert lz.patron.aceptar()
    assert {k: lz.b.patrones[0]["params"][k] for k in quedan} == quedan
    assert not lz.b.patrones[0]["params"]["expresiones"]
    if tipo == "circular":                       # cambiar la X no redondea la Y
        assert lz.editar_patron(lz.b.patrones[0]["id"]) is not False
        lz.patron.recibir({**lz.patron.textos, "centro_x": "3"})
        assert lz.patron.aceptar()
        assert lz.b.patrones[0]["params"]["centro"] == [3.0, 2.3456789]
    else:                                        # ⇄ cambia el signo, no el valor
        assert lz.editar_patron(lz.b.patrones[0]["id"]) is not False
        lz.patron.invertir("distancia1")
        assert lz.patron.aceptar()
        assert lz.b.patrones[0]["params"]["distancia1"] == -20.1234567


@pytest.mark.parametrize("al_reves", [False, True], ids=["desde_el_origen", "hacia_el_origen"])
@pytest.mark.parametrize("horizontal", [True, False])
def test_32c_espejar_con_una_cota_contra_algo_que_no_se_espeja_no_salta_al_otro_lado(horizontal, al_reves):
    b = Boceto()
    b.asegurar_referencias([0])
    abajo, derecha, *_ = b.agregar_rectangulo((10, 5), (40, 25))
    esquina = b.curvas[abajo].p1
    tipo, k, valor = ("distancia_h", 0, 10.0) if horizontal else ("distancia_v", 1, 5.0)
    lado = b.agregar_cota("distancia_h" if horizontal else "distancia_v", [abajo if horizontal else derecha], 30 if horizontal else 20)
    cota = b.agregar_cota(tipo, [esquina, 0] if al_reves else [0, esquina], valor)
    b.reflejar(list(b.curvas), (0, 0), horizontal)
    for nuevo in (valor, valor + 2):
        resolver(b, {cota: nuevo, lado: 30.0 if horizontal else 20.0})
        assert b.coords(esquina)[k] == pytest.approx(-nuevo, abs=1e-6)


def test_32c_espejar_en_el_lugar_no_invierte_la_cota_que_sigue_del_mismo_lado():
    """Espejo sobre el centro del rectángulo: la esquina sigue a la derecha del origen y la cota no cambia de signo."""
    b = Boceto()
    b.asegurar_referencias([0])
    abajo, *_ = b.agregar_rectangulo((10, 5), (40, 25))
    esquina = b.curvas[abajo].p1
    cota = b.agregar_cota("distancia_h", [0, esquina], 10)
    b.reflejar(list(b.curvas), (25, 15), True)
    assert b.cotas[cota].datos["signo"] == 1.0

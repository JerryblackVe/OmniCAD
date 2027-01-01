# -*- coding: utf-8 -*-
# ruff: noqa: F811  (el fixture `abrir` llega importado)
"""«Mover fácil»: un perno entra en su agujero (las mallas de los dos facetan distinto y no deben trabarse), con mouse y
teclado simulados sobre el visor."""
import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import mover_facil as mf
from omnicad.nucleo import mover_facil_juntar as mj

from test_mover_facil import (BASE, PIEZA, _arrastrar, _arrastrar_pieza, _escribir_en_tarjeta, _iso, _tocar, _toque,  # noqa: F401
                              abrir)

R = 6.849


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r


def _escena(r_perno=R, fondo=None, giro=0.0, y=0.0, otro=False, fase=0.0, cuadrado=False, largo_perno=46):
    """Un cubo de 20 con un agujero acostado (girado `giro` sobre la vertical, corrido `y`; ciego si `fondo` dice cuánto
    entra) y un perno de 46 afuera, sobre el mismo eje. La Base y la Pieza de siempre, lejos."""
    def hacer(s):
        for cuerpo, dx in ((BASE, -150), (PIEZA, 100)):
            _ok(s, "move_body", body=cuerpo, translate=[dx, 150, 0])

        def redondo(nombre, r, largo, centro_x, dy):
            if cuadrado and nombre != "cubo":
                _ok(s, "create_box", length=largo, width=2 * r, height=2 * r, name=nombre)
                _ok(s, "move_body", body=nombre, translate=[centro_x, dy, 10 - r])
            else:
                _ok(s, "create_cylinder", diameter=2 * r, height=largo, name=nombre)
                if fase and nombre == "perno":
                    _ok(s, "move_body", body=nombre, rotate=[0, 0, fase])
                _ok(s, "move_body", body=nombre, rotate=[0, 90, 0])
                _ok(s, "move_body", body=nombre, translate=[centro_x, dy, 10 - largo / 2])
            if giro:                               # sobre la vertical que pasa por el medio del cubo
                a = np.radians(giro)
                _ok(s, "move_body", body=nombre, rotate=[0, 0, giro])
                _ok(s, "move_body", body=nombre, translate=[float(centro_x * np.cos(a) - dy * np.sin(a) - centro_x),
                                                            float(centro_x * np.sin(a) + dy * np.cos(a) - dy), 0])

        _ok(s, "create_box", length=20, width=20, height=20, name="cubo")
        largo = 40 if fondo is None else fondo
        redondo("broca", R, largo, 0 if fondo is None else 10 - fondo / 2, y)
        _ok(s, "boolean_operation", target="cubo", tools=["broca"], operation="cut")
        if otro:                                  # un segundo agujero al lado, más chico, separado por una pared finita
            _ok(s, "move_body", body="cubo", translate=[0, 0, 0])
            redondo("broca2", 1.0, 40, 0, y + 8.3)
            _ok(s, "boolean_operation", target="cubo", tools=["broca2"], operation="cut")
        redondo("perno", r_perno, largo_perno, 40, y)
    return hacer


def _perno(abrir, **escena):
    v, p, c = abrir(extra=_escena(**escena))
    c.elegir(next(i for i, cuerpo in c.estado.cuerpos.items() if cuerpo.nombre == "perno"))
    v.visor.objetivo = np.array([20.0, 0.0, 0.0])
    v.visor.update()
    QApplication.processEvents()
    return v, p, c


def _centro(c):
    mn, mx = mf.caja(c.pieza, c.pos)
    return (mn + mx) / 2


@pytest.mark.parametrize("escena", [{}, {"fase": 3.0}, {"y": 2.35}, {"giro": 30.0}, {"otro": True}, {"cuadrado": True},
                                    {"r_perno": R - 0.02}],
                         ids=["derecho", "girado en su eje", "corrido", "a 30 grados", "dos agujeros", "cuadrado",
                              "apenas más chico"])
def test_arrastrando_entra_atraviesa_y_sale(abrir, escena):
    v, _p, c = _perno(abrir, **escena)
    inicio = _centro(c)
    a = np.radians(escena.get("giro", 0.0))
    eje = np.array([np.cos(a), np.sin(a), 0.0])
    for recorrido in (-25, -15, -30):             # entra, sigue y asoma del otro lado
        _arrastrar_pieza(v, c, *(recorrido * eje[:2]))
    corrido = _centro(c) - inicio
    assert corrido @ eje < -68 and np.linalg.norm(corrido - (corrido @ eje) * eje) < 0.02, (c.cartel, corrido)
    assert "Quedó metida" not in c.cartel
    _arrastrar_pieza(v, c, *(70 * eje[:2]))        # y vuelve a salir
    assert (_centro(c) - inicio) @ eje > -5, c.cartel      # (el imán puede correrlo unos mm)


def test_el_iman_lo_centra_en_el_agujero(abrir):
    v, _p, c = _perno(abrir, y=2.35)
    c.escribir(np.array([0, 0.9, 0, 0, 0, 0.0]))   # corrido del eje: sin centrar no entraría
    _arrastrar_pieza(v, c, -30, 0)
    assert _centro(c)[1] == pytest.approx(2.35, abs=0.01) and _centro(c)[0] < 15, c.cartel
    assert "centro de cubo" in c.cartel


@pytest.mark.parametrize("r_perno", [R + 0.3, R + 0.05])
def test_un_perno_mas_grande_no_entra(abrir, r_perno):
    v, _p, c = _perno(abrir, r_perno=r_perno)
    _arrastrar_pieza(v, c, -45, 0)
    assert mf.caja(c.pieza, c.pos)[0][0] == pytest.approx(10, abs=0.02), c.cartel


def test_un_agujero_ciego_frena_en_el_fondo(abrir):
    v, _p, c = _perno(abrir, fondo=12)
    _arrastrar_pieza(v, c, -45, 0)
    assert mf.caja(c.pieza, c.pos)[0][0] == pytest.approx(-2, abs=0.02), c.cartel


def test_arrastrando_y_escribiendo_el_numero_entra(abrir):
    v, p, c = _perno(abrir)
    _iso(v)
    agarre = np.array([63.0, 1.0, 11.0])
    _arrastrar(v, v.visor.proyectar(agarre), v.visor.proyectar(agarre + (-48, 0, 0)))    # lejos de donde el imán lo emparejaría
    assert c.pos[0] == pytest.approx(-48), c.cartel
    assert c.escribir_medida("52") and c.pos[0] == pytest.approx(-52) and c.cartel == ""
    _escribir_en_tarjeta(p, "dx", "33 mm")
    assert abs(c.pos[0]) == pytest.approx(33) and "Quedó metida" not in c.cartel


def test_llevar_circulo_a_agujero_queda_centrado_y_se_sigue_empujando(abrir):
    v, _p, c = _perno(abrir)
    _iso(v)
    c.juntar()
    _tocar(v, (63, 0, 10 + R))                     # el círculo de la punta del perno
    _tocar(v, (10, R * 0.707, 10 + R * 0.707))        # el borde del agujero
    assert c.juntando is None and "corrí" not in c.cartel, c.cartel
    assert np.allclose(_centro(c)[1:], (0, 10), atol=0.01), (c.pos, c.cartel)
    assert not any(mf.chocan(c.pieza, c.pos, o) for o in c.otras())
    antes = _centro(c)[0]
    v.visor.vista("arriba")
    v.visor.update()
    QApplication.processEvents()
    _arrastrar_pieza(v, c, -6, 0)
    assert _centro(c)[0] == pytest.approx(antes - 6, abs=1.01), c.cartel


def test_vertical_un_perno_baja_por_su_agujero(abrir):
    def escena(s):
        _ok(s, "create_cylinder", diameter=2 * R, height=20, name="broca")
        _ok(s, "boolean_operation", target=BASE, tools=["broca"], operation="cut")
        _ok(s, "create_cylinder", diameter=2 * R, height=46, name="perno")
        _ok(s, "move_body", body="perno", translate=[0, 0, 30])
    v, _p, c = abrir(extra=escena)
    c.elegir(next(i for i, cuerpo in c.estado.cuerpos.items() if cuerpo.nombre == "perno"))
    c.subir(-30)
    assert c.pos[2] == pytest.approx(-30) and not any(mf.chocan(c.pieza, c.pos, o) for o in c.otras()), c.cartel


def test_una_copia_del_perno_tambien_entra(abrir):
    v, _p, c = _perno(abrir)
    c.poner_copia(True)
    c.escribir(np.array([40.0, 0, 0, 0, 0, 0]))
    _arrastrar_pieza(v, c, -40, 0)
    _arrastrar_pieza(v, c, -45, 0)
    assert _centro(c)[0] < -4, c.cartel


def test_mover_el_cubo_sobre_el_perno_tambien_entra(abrir):
    v, _p, c = abrir(extra=_escena())
    c.elegir(next(i for i, cuerpo in c.estado.cuerpos.items() if cuerpo.nombre == "cubo"))
    _arrastrar_pieza(v, c, 40, 0)
    assert c.pos[0] == pytest.approx(40), c.cartel


def _llevar(v, c, desde, hasta):
    _iso(v)
    c.juntar()
    _tocar(v, desde)
    _tocar(v, hasta)


# desde: la cara redonda del perno (cerca de su centro) o su círculo; hasta: el borde del agujero, su pared o su interior
CARA, CIRCULO = (63, 2, 12), (63, 0, 10 + R)
BORDE, INTERIOR = (10, R * 0.707, 10 + R * 0.707), (10, 1.0, 9.0)


@pytest.mark.parametrize("desde", [CARA, CIRCULO], ids=["cara", "circulo"])
@pytest.mark.parametrize("hasta", [BORDE, INTERIOR], ids=["borde", "interior"])
def test_la_punta_va_adentro_al_ras_de_la_boca(abrir, desde, hasta):
    v, _p, c = _perno(abrir)
    _llevar(v, c, desde, hasta)
    mn, mx = mf.caja(c.pieza, c.pos)
    assert c.juntando is None, c.cartel
    assert mx[0] == pytest.approx(10, abs=0.01) and mn[0] == pytest.approx(-36, abs=0.01), (c.pos, c.cartel)
    assert np.allclose(_centro(c)[1:], (0, 10), atol=0.01)


def test_desde_la_otra_punta_se_da_vuelta_y_entra(abrir):
    v, _p, c = _perno(abrir)
    c.escribir(np.array([-80.0, 0, 0, 0, 0, 0]))          # del otro lado: se ve la punta +x, que mira al cubo
    _llevar(v, c, (-17, 2, 12), BORDE)
    mn, mx = mf.caja(c.pieza, c.pos)
    assert mx[0] == pytest.approx(10, abs=0.01) and mn[0] == pytest.approx(-36, abs=0.01), (c.pos, c.cartel)


def test_llevar_un_perno_ancho_no_lo_mueve_y_dice_por_que(abrir):
    v, _p, c = _perno(abrir, r_perno=R + 0.3)
    _llevar(v, c, (63, 2, 12), BORDE)
    assert np.allclose(c.pos, 0) and "más ancho que el agujero" in c.cartel


def test_en_un_agujero_ciego_queda_apoyada_en_el_fondo(abrir):
    v, _p, c = _perno(abrir, fondo=12)
    _llevar(v, c, CARA, BORDE)
    assert mf.caja(c.pieza, c.pos)[0][0] == pytest.approx(-2, abs=0.02), (c.pos, c.cartel)
    assert "apoyada en el fondo" in c.cartel


def test_por_un_agujero_vertical_la_cama_la_sostiene(abrir):
    def escena(s):
        _ok(s, "create_cylinder", diameter=2 * R, height=20, name="broca")
        _ok(s, "boolean_operation", target=BASE, tools=["broca"], operation="cut")
        _ok(s, "create_cylinder", diameter=2 * R, height=46, x=40, y=40, name="perno")
    v, _p, c = abrir(extra=escena)
    c.elegir(next(i for i, cuerpo in c.estado.cuerpos.items() if cuerpo.nombre == "perno"))
    _llevar(v, c, (42, 40, 46), (R * 0.707, -R * 0.707, 10))
    assert np.allclose(_centro(c)[:2], 0, atol=0.01) and mf.caja(c.pieza, c.pos)[0][2] == pytest.approx(0, abs=0.01)
    assert "apoyada en la cama" in c.cartel, c.cartel


def test_un_perno_justo_dentro_del_agujero_se_toca(abrir):
    """Si no, «Unir» no se ofrece y el cartel diría que no se tocan."""
    _v, _p, c = _perno(abrir, largo_perno=8)
    adentro = np.array([-40.0, 0, 0, 0, 0, 0])            # entero adentro (x de -4 a 4): solo se tocan de costado
    cubo = next(o for o in c.otras() if o.nombre == "cubo")
    assert mf.se_tocan(c.pieza, adentro, cubo) and not mf.chocan(c.pieza, adentro, cubo)


def test_el_iman_del_agujero_no_saca_el_de_la_cara(abrir):
    v, _p, c = _perno(abrir)
    c.mover_a(np.array([-6.2, 0, 0, 0, 0, 0]), (0, 1))    # a 0,8 mm de quedar al ras de la cara del cubo
    assert c.pos[0] == pytest.approx(-7) and "cara de cubo" in c.cartel, (c.pos, c.cartel)


def test_si_frena_una_cabeza_no_dice_que_es_el_fondo(abrir):
    base = _escena()

    def escena(s):
        base(s)
        _ok(s, "create_cylinder", diameter=18, height=3, name="cabeza")
        _ok(s, "move_body", body="cabeza", rotate=[0, 90, 0])
        _ok(s, "move_body", body="cabeza", translate=[39.5, 0, 8.5])      # un collar a la mitad del perno
        _ok(s, "boolean_operation", target="perno", tools=["cabeza"], operation="join")
    v, _p, c = abrir(extra=escena)
    c.elegir(next(i for i, cuerpo in c.estado.cuerpos.items() if cuerpo.nombre == "perno"))
    v.visor.objetivo = np.array([20.0, 0.0, 0.0])
    _llevar(v, c, CARA, BORDE)
    assert "No llega al ras" in c.cartel and "fondo" not in c.cartel, (c.pos, c.cartel)


def _placa_y_cilindro(alto, d=2 * R):
    def escena(s):
        _ok(s, "create_cylinder", diameter=2 * R, height=20, name="broca")
        _ok(s, "boolean_operation", target=BASE, tools=["broca"], operation="cut")
        _ok(s, "create_cylinder", diameter=d, height=alto, x=40, y=40, name="perno")
    return escena


def _llevado(abrir, alto, donde, d=2 * R):
    """Toca el punto `donde` del cilindro parado, «Llevar a…» y el borde del agujero de la placa."""
    v, _p, c = abrir(extra=_placa_y_cilindro(alto, d))
    c.elegir(next(i for i, cuerpo in c.estado.cuerpos.items() if cuerpo.nombre == "perno"))
    _iso(v)
    _tocar(v, donde)
    c.juntar()
    _tocar(v, (R * 0.707, -R * 0.707, 10))
    return c


def _pared(grados, z):
    a = np.radians(grados)
    return 40 + R * np.cos(a), 40 + R * np.sin(a), z


@pytest.mark.parametrize("alto", [10, 20, 30])
@pytest.mark.parametrize("donde", ["pared de adelante", "pared de costado", "pared baja", "costura"])
def test_tocando_la_pared_entra_igual_que_tocando_la_tapa(abrir, alto, donde):
    punto = {"pared de adelante": _pared(-45, alto / 2), "pared de costado": _pared(-10, alto * 0.6),
             "pared baja": _pared(-60, max(4, alto * 0.3)),
             "costura": _pared(0, alto / 2)}[donde]
    c = _llevado(abrir, alto, punto)
    assert c.juntando is None, c.cartel
    assert np.allclose(_centro(c)[:2], 0, atol=0.01), (c.pos, c.cartel)
    assert mf.caja(c.pieza, c.pos)[1][2] == pytest.approx(max(10, alto), abs=0.01), (c.pos, c.cartel)
    assert np.allclose(c.pos[3:], 0), c.pos                       # entra parado, sin darse vuelta
    assert "agujero" in c.cartel or "cama" in c.cartel, c.cartel


def test_un_canto_redondeado_no_es_un_perno(abrir):
    v, _p, c = abrir(extra=lambda s: _ok(s, "fillet", body=PIEZA, radius=5, edges="|Z"))
    c.elegir(PIEZA)
    _caras, lineas = c.rasgos_de(PIEZA)[2], c.rasgos_de(PIEZA)[1]
    redondos = [r for r in _caras if r["texto"] == "Este redondo"]
    assert len(redondos) == 4 and c.pieza.cilindros
    m = mf.matriz(c.pieza, c.pos)
    assert all(mj.por_la_pared({"pared": r}, c.pieza, m) is None for r in redondos)
    assert all(mj.por_la_pared(r, c.pieza, m) is None for r in lineas if r["texto"] == "Este borde")


def test_en_un_agujero_con_juego_dice_que_quedo_adentro(abrir):
    v, _p, c = _perno(abrir, r_perno=R - 0.4)
    _llevar(v, c, CARA, BORDE)
    assert c.cartel == "Quedó adentro del agujero", c.cartel

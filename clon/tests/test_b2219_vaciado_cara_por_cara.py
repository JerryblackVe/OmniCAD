"""B-2219: cuando el desfase del kernel no sale, el Vaciado hacia adentro y agudo se arma cara por cara (la franja de cada
cara que queda, más los rincones vivos). El caso: la Cadena tangente de la tapa se lleva los costados y queda el fondo por
un lado y el bolsillo por otro; antes salía «Sin Cadena tangente» con otra pieza."""
import math

import pytest
from OCP.gp import gp_Dir

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm


def _bandeja():
    """Caja 40×30×12 de aristas redondeadas (3 las verticales, 1 las de arriba) con un bolsillo 30×20×3 en la tapa."""
    s = api.Sesion()

    def pedir(nombre, **a):
        r = api.llamar(s, nombre, a)
        assert r["ok"], (nombre, r)
        return r["result"]

    pedir("create_box", length=40, width=30, height=12, anchor="corner")
    pedir("fillet", body="Cuerpo1", edges="|Z", radius=3)
    pedir("fillet", body="Cuerpo1", edges=">Z", radius=1)
    pedir("create_box", length=30, width=20, height=3, x=5, y=5, z=9, anchor="corner", operation="cut")
    return s, pedir


def test_b2219_la_cadena_que_se_lleva_los_costados_deja_fondo_y_bolsillo():
    s, pedir = _bandeja()
    pedir("shell", body="Cuerpo1", faces=">Z", thickness=1)
    formas = [c.forma for c in s.doc.estado_final.cuerpos.values()]     # B-2173: piezas sueltas = cuerpos aparte
    fondo = 40 * 30 - (4 - math.pi) * 9                   # 1 mm sobre la cara de abajo
    bolsillo = 32 * 22 * 4 - 30 * 20 * 3                  # 1 mm de piso y paredes, con sus rincones vivos
    assert all(geo.es_valida(f) and len(geo.solidos(f)) == 1 for f in formas)
    assert sorted(map(geo.volumen_exacto, formas)) == pytest.approx([bolsillo, fondo], abs=0.01)
    assert not s.doc.resultados[-1].mensaje


def test_b2219_lo_guardado_sigue_como_estaba():
    s, pedir = _bandeja()
    pedir("shell", body="Cuerpo1", faces=">Z", thickness=1)
    receta = s.doc.a_dict()
    del receta["operaciones"][-1]["params"]["version_vaciado"]
    viejo = type(s.doc).desde_dict(receta)
    (cuerpo,) = viejo.estado_final.cuerpos.values()
    assert geo.volumen_exacto(cuerpo.forma) == pytest.approx(3628.42, abs=0.1)
    assert "Sin Cadena tangente" in viejo.resultados[-1].mensaje


def _placa_con_bolsillos():
    """5×3 bolsillos de 6×6×4: 120 aristas entrantes."""
    forma = geo.caja(52, 32, 10)
    for i in range(5):
        for j in range(3):
            forma = geo.booleano(forma, geo.caja(6, 6, 4, origen=(3 + 10 * i, 3 + 10 * j, 6)), "cortar")
    return forma


def test_b2219_con_mas_de_cien_aristas_entrantes_no_miente():
    """Las que pasaban de 100 quedaban sin cuña: 4 715 mm³ «ok» (el núcleo da 4 820)."""
    forma = _placa_con_bolsillos()
    base = [min(geo.caras(forma), key=lambda c: geo.caja_envolvente(c)[1][2])]
    assert sm._armar_laminas(forma, base, 1.0) is None


def test_b2219_cara_por_cara_tiene_tope(monkeypatch):
    caja = geo.caja(20, 20, 10)
    monkeypatch.setattr(sm, "TOPE_VACIADO", 0.01)
    with pytest.raises(geo.ErrorGeometria, match="se cortó por tiempo"):
        sm._por_laminas(caja, [geo.caras(caja)[0]], 1.0)


def test_b2219_cara_por_cara_solo_calla_los_errores_del_kernel(monkeypatch):
    caja = geo.caja(20, 20, 10)

    monkeypatch.setattr(sm, "_cubos", lambda *_a: gp_Dir(0, 0, 0))      # error de OpenCascade
    assert sm._armar_laminas(caja, [geo.caras(caja)[0]], 1.0) is None

    def de_programa(*_a):
        raise TypeError("error de programa")
    monkeypatch.setattr(sm, "_cubos", de_programa)
    with pytest.raises(TypeError):
        sm._armar_laminas(caja, [geo.caras(caja)[0]], 1.0)


@pytest.mark.parametrize("interno", ["_vaciar_elegidas", "_vaciar_como_salga"])
def test_b2219_un_error_de_programa_del_camino_de_siempre_se_ve(monkeypatch, interno):
    """Los dos respaldos solo entran por un error del núcleo o de geometría."""
    def de_programa(*_a, **_k):
        raise TypeError("error de programa")
    monkeypatch.setattr(sm, interno, de_programa)
    monkeypatch.setattr(sm, "_por_laminas", lambda *_a: pytest.fail("no es un error del núcleo"))
    monkeypatch.setattr(sm, "_por_niveles", lambda *_a, **_k: pytest.fail("no es un error del núcleo"))
    caja = geo.caja(20, 20, 10)
    with pytest.raises(TypeError):
        sm.vaciado(caja, [geo.caras(caja)[0]], espesor_interior=1)

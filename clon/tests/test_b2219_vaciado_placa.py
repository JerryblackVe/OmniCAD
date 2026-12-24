"""B-2218 y B-2219: la placa con relieve donde el espesor hace desaparecer caras se vacía por niveles (como Fusion)."""
import pytest
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
from OCP.TopoDS import TopoDS

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm
from omnicad.nucleo import vaciado_niveles as vn

PASO, BASE, ALTO, ANCHOS = 6, 1.0, 2.0, (4, 1.5, 2)     # con t = 1, los postes de 1,5 y 2 quedan sin hueco


def _placa(nx=3, ny=3):
    """Base de 1 mm con postes de tres anchos."""
    forma = geo.caja(nx * PASO, ny * PASO, BASE)
    for i in range(nx):
        for j in range(ny):
            a = ANCHOS[(i + j) % 3]
            forma = geo.booleano(forma, geo.caja(a, a, ALTO, (i * PASO + 1, j * PASO + 1, BASE)), "unir")
    return geo.solidos(sm._unificar(forma))[0]


def _volumen(nx=3, ny=3, altura_del_hueco=BASE + ALTO - 1):
    """A mano: hueco solo dentro de los postes anchos (la base, de un espesor, queda maciza)."""
    anchos = [ANCHOS[(i + j) % 3] for i in range(nx) for j in range(ny)]
    total = nx * ny * PASO ** 2 * BASE + sum(a * a * ALTO for a in anchos)
    return total - sum(max(0, a - 2) ** 2 * altura_del_hueco for a in anchos)


def _caras_en(forma, z):
    return [c for c in geo.caras(forma) if geo.caja_envolvente(c)[0][2] == pytest.approx(z, abs=1e-6)
            and geo.caja_envolvente(c)[1][2] == pytest.approx(z, abs=1e-6)]


def _sana(forma):
    return geo.es_valida(forma) and len(geo.solidos(forma)) == 1


def test_donde_el_nucleo_no_puede_sale_por_niveles():
    forma = _placa()                        # antes: «el kernel no pudo quitar esas caras», como los linces
    hueco = sm.vaciado(forma, _caras_en(forma, 0), espesor_interior=1.0)
    assert _sana(hueco) and geo.volumen_exacto(hueco) == pytest.approx(_volumen(), abs=1e-3)


@pytest.mark.parametrize(("quitar", "altura"), [(0, 2), (BASE + ALTO, 2), (None, 1)])
def test_abajo_arriba_y_cerrado(quitar, altura):
    forma = _placa()
    hueco = vn.vaciar(forma, [] if quitar is None else _caras_en(forma, quitar), 1.0)
    assert geo.es_valida(hueco)
    assert geo.volumen_exacto(hueco) == pytest.approx(_volumen(altura_del_hueco=altura), abs=1e-3)


def test_acostada_y_corrida_da_lo_mismo():
    forma = geo.trasladar(geo.rotar(_placa(), (0, 0, 0), (1, 0, 0), 90), (30, -20, 7))
    abajo = max(geo.caras(forma), key=geo.area)
    hueco = sm.vaciado(forma, [abajo], espesor_interior=1.0)
    assert _sana(hueco) and geo.volumen_exacto(hueco) == pytest.approx(_volumen(), abs=1e-3)


def test_un_poste_redondo_no_deja_astillas():
    forma = geo.booleano(geo.caja(40, 40, 1, (-20, -20, 0)), geo.cilindro(3, 2, (0, 0, 1)), "unir")
    forma = geo.solidos(sm._unificar(forma))[0]
    hueco = vn.vaciar(forma, _caras_en(forma, 0), 1.0)
    assert min(geo.area(c) for c in geo.caras(hueco)) > 5


def test_lo_que_no_es_un_apilado_recto_queda_como_estaba():
    caja = geo.caja(20, 20, 10)
    redondeada = sm.empalme(caja, [{"aristas": sm._aristas(caja), "radio": 3}])
    assert vn.vaciar(redondeada, [], 1.0) is None
    forma = _placa()
    pared = next(c for c in geo.caras(forma) if geo.caja_envolvente(c)[1][0] - geo.caja_envolvente(c)[0][0] < 1e-6)
    assert vn.vaciar(forma, [pared], 1.0) is None       # quitar una pared no entra en este camino
    assert vn.vaciar(caja, _caras_en(caja, 0), 1.0, solo_si_desaparece=True) is False


def test_la_placa_grande_no_espera_al_nucleo(monkeypatch):
    forma = _placa(6, 5)
    assert len(geo.caras(forma)) > sm.CARAS_PLACA_PRIMERO
    monkeypatch.setattr(sm, "_vaciar_como_salga", lambda *a: pytest.fail("esperó al núcleo (minutos en una placa real)"))
    hueco = sm.vaciado(forma, _caras_en(forma, 0), espesor_interior=1.0)
    assert _sana(hueco) and geo.volumen_exacto(hueco) == pytest.approx(_volumen(6, 5), abs=1e-3)


def test_lo_guardado_prueba_primero_al_nucleo(monkeypatch):
    forma = _placa(6, 5)
    llamado = []
    original = sm._vaciar_como_salga
    monkeypatch.setattr(sm, "_vaciar_como_salga", lambda *a: llamado.append(1) or original(*a))
    hueco = sm.vaciado(forma, _caras_en(forma, 0), espesor_interior=1.0, placas_primero=False)
    assert llamado and geo.volumen_exacto(hueco) == pytest.approx(_volumen(6, 5), abs=1e-3)


def test_en_un_cuerpo_ya_modificado_por_la_herramienta_shell():
    """El camino de la app, el MCP y la CLI: la placa se arma paso a paso y el último es el Vaciado."""
    s = api.Sesion()

    def pedir(nombre, **args):
        r = api.llamar(s, nombre, args)
        assert r["ok"], r
        return r

    pedir("create_box", length=3 * PASO, width=3 * PASO, height=BASE, anchor="corner")
    for i in range(3):
        for j in range(3):
            a = ANCHOS[(i + j) % 3]
            pedir("create_box", length=a, width=a, height=ALTO, anchor="corner", x=i * PASO + 1, y=j * PASO + 1,
                  z=BASE, operation="join")
    pedir("shell", body="Cuerpo1", faces="<Z", thickness=1)
    assert geo.volumen_exacto(s.cuerpo("Cuerpo1").forma) == pytest.approx(_volumen(), abs=1e-3)


def _bulto_redondeado(rebaje_abajo):
    """Placa 40×30×4 con un bulto 10×12×0,8 de cantos redondeados (como el mango de `padel`); con `rebaje_abajo`, la
    cara más grande pasa a ser la de arriba y el bulto queda en la otra punta del eje."""
    bulto = geo.caja(10, 12, 0.8, origen=(15, 9, 4))
    redondeo = BRepFilletAPI_MakeFillet(bulto)
    for arista in sm._aristas(bulto):
        if geo.caja_envolvente(arista)[0][2] > 4.7:
            redondeo.Add(0.35, TopoDS.Edge(arista))
    forma = geo.booleano(geo.caja(40, 30, 4), redondeo.Shape(), "unir")
    if rebaje_abajo:
        forma = geo.booleano(forma, geo.caja(14, 30, 1.8), "cortar")
    return forma


@pytest.mark.parametrize(("rebaje", "volumen"), [
    (False, 4800 - 38 * 28 * 2 - 10 * 12),                                  # 2 552
    (True, 4800 - 14 * 30 * 1.8 - (24 * 28 * 1.8 + 38 * 28 * 0.2 + 10 * 12))])      # 2 501,6
def test_un_bulto_redondeado_que_se_quita_entero(rebaje, volumen):
    """La cadena de la tapa del bulto se lleva el bulto: el núcleo falla; el hueco sigue derecho hasta la boca."""
    forma = _bulto_redondeado(rebaje)
    tapa = [c for c in geo.caras(forma) if geo.caja_envolvente(c)[0][2] > 4.79]
    hueco = sm.vaciado(forma, tapa, espesor_interior=1.0)
    assert _sana(hueco) and geo.volumen(hueco) == pytest.approx(volumen, abs=1e-3)


def test_una_pared_que_sigue_hacia_lo_quitado_no_es_un_resalte():
    """Tapa y redondeos de una caja, sin las paredes: cortar a la altura de las paredes se llevaría el labio."""
    caja = geo.caja(40, 30, 20)
    redondeo = BRepFilletAPI_MakeFillet(caja)
    for arista in sm._aristas(caja):
        if geo.caja_envolvente(arista)[0][2] > 19:
            redondeo.Add(3, TopoDS.Edge(arista))
    forma = redondeo.Shape()
    assert vn.vaciar(forma, [c for c in geo.caras(forma) if geo.caja_envolvente(c)[0][2] > 16.9], 1.0) is None


def test_los_niveles_tienen_tope(monkeypatch):
    forma = _placa()
    monkeypatch.setattr(sm, "TOPE_VACIADO", 0.01)
    with pytest.raises(geo.ErrorGeometria, match="se cortó por tiempo"):
        sm.vaciado(forma, _caras_en(forma, 0), espesor_interior=1.0)


@pytest.mark.parametrize(("falla", "sale"), [(TypeError("de programa"), TypeError), (MemoryError(), geo.ErrorRecursos),
                                             (geo.ErrorGeometria("no sale"), None)])
def test_los_niveles_solo_callan_los_errores_del_nucleo(monkeypatch, falla, sale):
    def revienta(*_a):
        raise falla
    monkeypatch.setattr(vn, "vaciar", revienta)
    forma = _placa()
    if sale is None:
        assert sm._armar_niveles(forma, _caras_en(forma, 0), 1.0) is None
    else:
        with pytest.raises(sale):
            sm._armar_niveles(forma, _caras_en(forma, 0), 1.0)

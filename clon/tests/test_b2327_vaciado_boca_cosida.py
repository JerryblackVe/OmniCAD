"""B-2327: el Vaciado del embudo (círculo → rectángulo) no salía en Windows: la unión de la cavidad con el prisma de la boca
daba «sin resultado estanco» en los 4 órdenes. En un paso nuevo la boca va cosida a la cavidad, sin unión. En Linux la
unión sí sale: por eso se prueba que no se use."""
import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
from OCP.gp import gp_Pnt

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm
from omnicad.nucleo import solidos_crear as sc
from test_b1014_vaciado_solevacion_ancha import _solevacion_ancha
from test_solevacion_lisa import _circulo


@pytest.fixture(autouse=True)
def _en_este_proceso(monkeypatch):
    """Una forma libre se vacía en un proceso aparte, donde los parches de estos tests no llegan."""
    monkeypatch.setattr(sm, "_vaciado_acotado", sm._vaciar)


def _base(forma):
    return min(geo.caras(forma), key=lambda c: abs(geo.centro_masa(c, True)[2]))


def test_la_boca_va_cosida_sin_unir_herramientas(monkeypatch):
    forma = _solevacion_ancha()
    monkeypatch.setattr(geo, "unir_todos", lambda *a: pytest.fail("unió las herramientas: en Windows esa unión no sale"))
    resultado = sm.vaciado(forma, [_base(forma)], espesor_interior=1.0)
    assert geo.es_valida(resultado) and geo.volumen_exacto(resultado) == pytest.approx(61654, rel=1e-4)


def test_cosida_en_un_cuerpo_ya_cortado(monkeypatch):
    """B-453: la vía nueva se prueba sobre un cuerpo modificado por un paso anterior."""
    entera = _solevacion_ancha()
    (x0, y0, _), (_, _, z1) = geo.caja_envolvente(entera)
    cortada = geo.booleano(entera, geo.caja(400, 400, 50, (x0 - 50, y0 - 50, z1 - 10)), "cortar")
    monkeypatch.setattr(geo, "unir_todos", lambda *a: pytest.fail("unió las herramientas"))
    antes = sm._NUEVO.set(True)
    try:
        resultado = sm._cascara_por_desfase(cortada, [_base(cortada)], 1.0)
    finally:
        sm._NUEVO.reset(antes)
    assert geo.es_valida(resultado) and geo.volumen_exacto(resultado) == pytest.approx(52899.9, rel=1e-4)


def test_si_no_se_puede_coser_rige_la_union(monkeypatch):
    forma = _solevacion_ancha()
    monkeypatch.setattr(sm, "BRepLib", None)        # coser levanta un error: no llega al usuario
    resultado = sm.vaciado(forma, [_base(forma)], espesor_interior=1.0)
    assert geo.es_valida(resultado) and geo.volumen_exacto(resultado) == pytest.approx(61654, rel=1e-4)


def test_lo_guardado_antes_no_cose(monkeypatch):
    """Cosida quedan otras caras (menos tiras en las paredes): un diseño guardado conserva las suyas."""
    forma = _solevacion_ancha()
    monkeypatch.setattr(sm, "_cavidad_cosida", lambda *a: pytest.fail("cosió en un paso guardado"))
    resultado = sm.vaciado(forma, [_base(forma)], espesor_interior=1.0, abierta_es_error=False, rapido=False,
                           esquina_viva=False, placas_primero=False)
    assert geo.es_valida(resultado) and geo.volumen_exacto(resultado) == pytest.approx(61654, rel=1e-4)


def test_si_la_union_solapada_no_sale_el_prisma_va_apoyado(monkeypatch):
    """En Windows el corte con el prisma solapado sale o no según la corrida, y un diseño guardado quedaba en error. Acá
    se fuerza: último recurso, sin solape, con las mismas 15 caras y el mismo aviso que el solapado."""
    forma = _solevacion_ancha()
    real = sm._cortar_desfase
    monkeypatch.setattr(sm, "_cortar_desfase", lambda *a: None if a[-1] else real(*a))
    monkeypatch.setattr(sm, "_cascara_por_partes", lambda *a: None)
    avisos = []
    resultado = sm.vaciado(forma, [_base(forma)], espesor_interior=1.0, abierta_es_error=False, rapido=False,
                           esquina_viva=False, placas_primero=False, avisos=avisos)
    assert geo.es_valida(resultado) and geo.volumen_exacto(resultado) == pytest.approx(61654, rel=1e-4)
    assert len(geo.caras(resultado)) == 15 and avisos == ["Quedó pared más fina que la pedida."], avisos


def test_sin_el_solape_sigue_saliendo_la_pared_exacta():
    """Sin la tira del solape la pared del plan B mide bien y se quedaba con él: al quitar la tapa de este embudo dejaba un
    lado macizo y daba error, donde antes salía (por el núcleo redondeado)."""
    rectangulo = BRepBuilderAPI_MakePolygon()
    for x, y in ((-88.8, -32.1), (88.8, -32.1), (88.8, 32.2), (-88.8, 32.2)):
        rectangulo.Add(gp_Pnt(x, y, 30.2))
    rectangulo.Close()
    forma = sc.solevar([_circulo(19.9, 0), rectangulo.Wire()])
    tapa = max(geo.caras(forma), key=lambda c: geo.centro_masa(c, True)[2])
    resultado = sm.vaciado(forma, [tapa], espesor_interior=1.0)
    assert geo.es_valida(resultado) and geo.volumen_exacto(resultado) == pytest.approx(14957.09, rel=1e-4)

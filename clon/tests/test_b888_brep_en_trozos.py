"""B-888: el hijo manda las formas en trozos de BREP y el padre las lee de a un trozo, soltando el GIL entre uno y otro.
Leer un solo compuesto con todas (73 versiones del cuerpo del sustituto de motor_impreso) retenía el GIL 500 ms."""
from omnicad.nucleo import consultas, geometria as geo
from omnicad.timeline import calculo_aislado as ca
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpPrimitiva


def _documento(n):
    d = Documento()
    for i in range(n):
        d.agregar(OpPrimitiva(d.nuevo_id(), forma="caja", ancho="10", largo="20", alto="30", x=str(15 * i)))
    return d


def test_el_brep_viaja_en_trozos_y_se_lee_de_a_un_trozo(monkeypatch):
    d = _documento(2 * ca.FORMAS_POR_TROZO + 3)
    grafo = ca._codificar(d.estado_final, transporte=False)
    assert isinstance(grafo["brep"], list) and len(grafo["brep"]) > 2
    leidos = []
    leer = ca._forma_binaria          # B-337: el transporte va en BREP binario

    def espiar(texto):
        forma = leer(texto)
        leidos.append(len(consultas.hijos_compuesto(forma)))
        return forma

    monkeypatch.setattr(ca, "_forma_binaria", espiar)
    estado = ca._decodificar(grafo)
    assert len(leidos) == len(grafo["brep"]) and max(leidos) == ca.FORMAS_POR_TROZO
    assert sum(leidos) > 2 * ca.FORMAS_POR_TROZO
    assert len(estado.cuerpos) == 2 * ca.FORMAS_POR_TROZO + 3
    assert all(abs(geo.volumen(c.forma) - 6000) < 1e-6 for c in estado.cuerpos.values())


def test_sin_formas_no_hay_trozos():
    assert ca._codificar(Documento().estado_final, transporte=False)["brep"] == []

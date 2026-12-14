"""B-1228: lo que una prueba deja en estado global del programa no puede verse desde la siguiente (conftest)."""
from omnicad.ui import iconos


def test_una_prueba_registra_un_dibujo_de_icono_propio():
    iconos.DIBUJOS["b1228:prueba"] = lambda pintor: None
    assert "b1228:prueba" in iconos.DIBUJOS


def test_la_siguiente_no_lo_ve():       # va justo después de la anterior: sin el fixture del conftest, sigue ahí
    assert "b1228:prueba" not in iconos.DIBUJOS

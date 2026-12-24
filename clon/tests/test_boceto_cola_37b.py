"""Cola 37b de Boceto (carril Pantalla): B-2181 a B-2186 y lo que queda de B-1906."""
import math

import pytest

import test_boceto_rep_pantalla as pantalla
from omnicad.restricciones import resolver
from test_boceto_rep_pantalla import _boceto, _clic, _enter, _escribir, _mover, _tecla

app_qt, ventana_del_modulo, ventana = pantalla.app_qt, pantalla.ventana_del_modulo, pantalla.ventana      # las mismas fixtures


# ------------------------------------------------------------ B-2181: ángulos de más de 180° o negativos al seguir una línea
def _seguir_con(v, texto, hacia):
    """Línea (-20,0)→(20,0) y, seguida, otra de 10 mm con el ángulo `texto`, con el ratón en `hacia`."""
    from PySide6.QtCore import Qt
    lz = _boceto(v, "linea")
    _clic(lz, -20, 0)
    _clic(lz, 20, 0)
    _mover(lz, hacia)
    _tecla(lz, "1")
    _escribir(lz, "10")
    _tecla(lz.entrada.campos[0], Qt.Key_Tab)        # pasa a la caja del ángulo: se vuelve a abrir al teclear
    _tecla(lz, "1")
    _escribir(lz, texto)
    _enter(lz)
    lineas = [c for c in lz.b.curvas.values() if c.id > 0]
    assert len(lineas) == 2, (v.cuadros, list(lz.b.curvas))
    resolver(lz.b)
    a, b = (lz.b.coords(p) for p in (lineas[1].p1, lineas[1].p2))
    return lz, (b[0] - a[0], b[1] - a[1])


@pytest.mark.parametrize("texto,desvio", [("210", 150), ("-30", 30), ("330", 30), ("-150", 150), ("400", 40),
                                           ("7*30", 150), ("90", 90)])
@pytest.mark.parametrize("lado", [1, -1])
def test_b2181_el_angulo_de_mas_de_180_o_negativo_crea_la_linea(ventana, texto, desvio, lado):
    lz, (dx, dy) = _seguir_con(ventana, texto, (15, 8 * lado))
    t = math.radians(desvio)                    # desvío contra la dirección de la unión hacia la línea anterior (-X)
    assert (dx, dy) == pytest.approx((-10 * math.cos(t), lado * 10 * math.sin(t)), abs=1e-6)
    (cota,) = [c for c in lz.b.cotas.values() if c.tipo == "angulo"]
    assert lz.resultado.ok and 0 < lz.b.medir_cota("angulo", cota.entidades) < 180


@pytest.mark.parametrize("texto", ["0", "180", "360", "-180"])
def test_b2181_el_angulo_llano_deja_las_dos_lineas_colineales(ventana, texto):
    lz, (dx, dy) = _seguir_con(ventana, texto, (35 if texto.lstrip("-") == "180" else 5, 3))
    assert abs(dy) < 1e-6 and abs(abs(dx) - 10) < 1e-6
    assert [r.tipo for r in lz.b.restricciones.values()].count("colineal") == 1
    assert not [c for c in lz.b.cotas.values() if c.tipo == "angulo"]
    assert lz.resultado.ok

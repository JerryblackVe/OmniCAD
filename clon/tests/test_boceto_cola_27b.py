"""Cola 27b de Boceto (carril Pantalla): B-2026, B-1908, B-1676 y B-1909."""
import test_boceto_rep_pantalla as pantalla
from test_boceto_rep_p6 import letra_grande                                       # noqa: F401
from test_boceto_rep_pantalla import _boceto, _procesar, _triangulo_imposible

app_qt, ventana_del_modulo, ventana = pantalla.app_qt, pantalla.ventana_del_modulo, pantalla.ventana      # las mismas fixtures


# ------------------------------------------------------------ B-1908: el aviso de «Qué choca» entra en la barra
def test_que_choca_entra_entero_en_la_barra_con_letra_grande(letra_grande):       # noqa: F811
    v = letra_grande
    v.resize(1024, 700)
    lz = _boceto(v, "seleccionar", _triangulo_imposible)
    lz.resolver()
    lz.conflictos                                              # espera el diagnóstico
    v.modo_boceto._cambio()
    _procesar()
    v.acciones["sk_conflictos"].trigger()
    _procesar()
    barra = v.timeline.estado
    assert barra.text() == "Chocan 3 cotas, en rojo."
    # el detalle no se pierde: la función lo devuelve entero y el ⚠ de la paleta lo tiene en su globo
    assert lz.mostrar_conflictos().startswith("Chocan: cota distancia = 30")
    assert "cota distancia = 200" in v.modo_boceto.paleta.estado.toolTip()

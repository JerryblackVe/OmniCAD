"""Cola 29b de Boceto (carril Pantalla): H94 (resto de B-1908), pulgadas, B-1907, B-1692, B-1696, B-1682 y B-1683."""
import pytest
from PySide6.QtTest import QTest

import test_boceto_rep_pantalla as pantalla
from test_boceto_rep_pantalla import _boceto, _clic, _procesar, _triangulo_imposible

app_qt, ventana_del_modulo, ventana = pantalla.app_qt, pantalla.ventana_del_modulo, pantalla.ventana      # las mismas fixtures


# ------------------------------------------------------------ H94: «Qué choca» deja los nombres a la vista
def test_h94_f5_antes_del_diagnostico_muestra_la_lista_cuando_llega(ventana):
    lz = _boceto(ventana, "seleccionar", _triangulo_imposible)
    lz.resolver()
    ventana.acciones["sk_conflictos"].setEnabled(True)
    lz.mostrar_conflictos()                                    # sin esperar el diagnóstico (otro hilo)
    aviso = ventana.area.toast
    for _ in range(200):
        _procesar()
        if aviso.isVisible():
            break
        QTest.qWait(20)
    assert aviso.isVisible() and aviso.texto.text().replace("\xa0", " ").splitlines()[0] == "Chocan:"
    assert "cota distancia = 200" in aviso.texto.text().replace("\xa0", " ")
    ventana.modo_boceto._conflictos()
    assert aviso.titulo.text() == "1 advertencia(s)"           # pedirlo de nuevo no suma avisos
    assert lz.aplicar_cambio(lambda: lz.b.cotas.pop(max(lz.b.cotas))) and lz.resultado.ok
    ventana.modo_boceto._conflictos()                          # ya resuelto: la lista vieja no se queda
    assert not aviso.isVisible()


def test_h94_una_lista_larga_se_recorta_y_queda_entera_en_mas_informacion(ventana):
    def once(b):
        _triangulo_imposible(b)
        for n in range(8):
            p, q = b.agregar_punto(50, n * 10), b.agregar_punto(80, n * 10)
            b.agregar_cota("distancia", [b.agregar_linea(p, q)], str(30 + n))
    lz = _boceto(ventana, "seleccionar", once)
    lz.resolver()
    lz.conflictos                                              # espera el diagnóstico y le damos once culpables
    assert not lz.resultado.ok
    lz._conflictos = list(lz.b.cotas)
    lz._nombrar_conflictos()
    aviso = ventana.area.toast
    renglones = aviso.texto.text().replace("\xa0", " ").splitlines()
    assert len(renglones) == 10 and renglones[0] == "Chocan:" and renglones[-1] == "y 3 más", renglones
    assert aviso._detalle.startswith("Chocan: ") and aviso._detalle.count("cota ") == 11


def test_h94_sin_conflicto_no_sale_la_lista(ventana):
    lz = _boceto(ventana, "seleccionar", lambda b: b.agregar_punto(4, 4))
    lz.resolver()
    lz.mostrar_conflictos()
    _procesar()
    assert not ventana.area.toast.isVisible()


# ------------------------------------------------------------ en pulgadas, lo que el boceto dice va en pulgadas
def _rectangulo(b):
    p = [b.agregar_punto(*q) for q in ((0, 0), (25.4, 0), (25.4, 50.8), (0, 50.8))]
    for a, c in zip(p, p[1:] + p[:1], strict=True):
        b.agregar_linea(a, c)


def test_en_pulgadas_el_arrastre_el_area_y_la_espiral_no_dicen_mm(ventana):
    ventana.elegir_unidad("longitud", "in")
    lz = _boceto(ventana, "seleccionar", _rectangulo)
    lz.perfiles_sel = [0]
    assert len(lz.perfiles_seleccionados()) == 1
    assert lz.describir_seleccion() == "1 perfil de boceto | Área: 2 in²"
    lz.seleccion = set(lz.b.curvas)
    lz._marco = {"tipo": "mover", "caja": lz._caja_marco(), "giro": 0.0, "inicio": (0, 0), "actual": (25.4, 12.7),
                 "shift": False}
    assert lz._transformacion_marco()[0] == "Δ 1 ; 0.5 in"
    lz._marco = None
    with pytest.raises(Exception, match=r"la espiral pasa de [0-9.]+ in\.$"):
        lz._tope_espiral((0, 0), (1, 0), 1e7, 1e7)


def test_en_pulgadas_el_texto_y_limpiar_dicen_pulgadas_y_vuelven_a_mm(ventana):
    ventana.elegir_unidad("longitud", "in")
    lz = _boceto(ventana, "texto")
    dichos = []
    lz.mensaje.connect(dichos.append)
    _clic(lz, 0, 0)
    assert "Texto: clic en la otra esquina (o el mismo lugar: 0.197 in)." in dichos, dichos
    limpiar = ventana.modo_boceto.acciones["sk_limpiar"]
    assert "hasta 0.00039 in y" in limpiar.toolTip() and "mm" not in limpiar.toolTip()
    ventana.elegir_unidad("longitud", "mm")                    # con el boceto abierto
    assert "hasta 0.01 mm y" in limpiar.toolTip()

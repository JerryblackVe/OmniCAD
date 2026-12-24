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


# ------------------------------------------------------------ B-2182: los avisos de restricciones/ en la unidad del documento
def _avisos_de_largo():
    """Un mensaje de cada lugar de restricciones/ que dice un largo."""
    from omnicad.restricciones import Boceto, ErrorBoceto, boceto_crear, boceto_entidades, boceto_desfase
    b = Boceto()
    c = b.agregar_circulo((0, 0), 5.08)
    p = [b.agregar_punto(*q) for q in ((0, 20), (30, 20))]
    linea = b.agregar_linea(*p)
    casos = [lambda: boceto_entidades.validar_valor_cota("distancia", -25.4),
             lambda: boceto_entidades.validar_valor_cota("radio", 2e6),
             lambda: boceto_entidades.validar_cota_pedida("distancia", 1e-5),
             lambda: boceto_entidades._exigir_radio_positivo(5.08, 25.4, "el círculo"),
             lambda: boceto_entidades.validar_texto_boceto(altura=20000),
             lambda: b.desfase(linea, 1e-5, (0, 30)),
             lambda: b.desfase(c, 25.4, (0, 0))]
    textos = [boceto_crear.aviso_radio_empalme(1, 25.4)]
    for f in casos:
        with pytest.raises(ErrorBoceto) as e:
            f()
        textos.append(str(e.value))
    assert boceto_desfase            # el desfase entra por b.desfase
    return textos


def test_b2182_en_pulgadas_los_avisos_de_restricciones_no_dicen_mm(ventana):
    ventana.elegir_unidad("longitud", "in")
    textos = _avisos_de_largo()
    assert not [t for t in textos if "mm" in t], textos
    assert all(" in" in t for t in textos), textos
    assert "(vale -1 in)" in textos[1] and "1 in" in textos[0], textos


def test_b2182_en_mm_los_avisos_quedan_como_antes(ventana):
    textos = _avisos_de_largo()
    assert textos[0] == "Entre líneas paralelas el radio es la mitad de su separación: 25.4 mm; se ignoró el radio pedido."
    assert textos[1] == "Cota de distancia: mayor que 0 (vale -25.4)."
    assert textos[2] == "Cota de radio: máximo 1.000.000 mm."
    assert textos[3] == "Muy chica: mínimo 0,001 mm."


# ------------------------------------------------------------ B-2185: a 1024 px con letra al 150 % los avisos entran
def _avisos_fijos_del_boceto():
    """Los textos escritos a mano en las llamadas a `mensaje` de ui/*boceto*.py (lo que se rellena al vuelo no se mide)."""
    import ast
    from pathlib import Path
    textos = set()
    for archivo in (Path(__file__).resolve().parent.parent / "omnicad" / "ui").glob("*boceto*.py"):
        for n in ast.walk(ast.parse(archivo.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and n.args and (getattr(n.func, "attr", "") == "mensaje" or (
                    getattr(n.func, "attr", "") == "emit" and getattr(n.func.value, "attr", "") == "mensaje")):
                textos |= {c.value for c in ast.walk(n.args[0])
                           if isinstance(c, ast.Constant) and isinstance(c.value, str) and len(c.value) > 15}
    return sorted(textos)


def test_b2185_los_avisos_fijos_del_boceto_entran_en_la_barra_a_1024_con_letra_al_150(ventana):
    from PySide6.QtTest import QTest
    textos = _avisos_fijos_del_boceto()
    antes = ventana.prefs["interfaz/tamano_pct"]
    try:
        ventana.prefs["interfaz/tamano_pct"] = 150
        ventana.aplicar_tema()
        ventana.resize(1024, 700)
        _boceto(ventana, "seleccionar")
        QTest.qWait(100)
        cortados = []
        for t in textos:
            ventana.mensaje(t)
            QTest.qWait(1)
            if ventana.timeline.estado.text() != t:
                cortados.append(t)
        assert len(textos) > 80 and ventana.width() == 1024 and not cortados, cortados
    finally:
        ventana.prefs["interfaz/tamano_pct"] = antes
        ventana.aplicar_tema()

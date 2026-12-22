# -*- coding: utf-8 -*-
"""Reparación de Boceto, paso I4: H79 (aviso), H101, H103, H107, H117 y H122."""
import importlib.util
import math
from pathlib import Path

import numpy as np
import pytest

import test_boceto_reparacion as base
from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo.perfiles import (detectar_boceto, paso_sin_contorno_nuevo, proyectar_giro_forma,
                                     referencia)
from omnicad.restricciones import boceto_primitivas
from omnicad.restricciones.boceto import Boceto, ErrorBoceto

app_qt, ventana_del_modulo, ventana = base.app_qt, base.ventana_del_modulo, base.ventana      # las mismas fixtures


def _sesion():
    s = api.Sesion()

    def ok(nombre, **a):
        r = api.llamar(s, nombre, a)
        assert r["ok"], r
        return r
    return s, ok


# ---------------------------------------------------------------- H101
def _punto(ok, pid):
    return next([p["x"], p["y"]] for p in ok("get_sketch", sketch="S")["result"]["points"] if p["id"] == pid)


def test_h101_escalar_un_boceto_entero_escala_los_puntos_sueltos():
    _s, ok = _sesion()
    ok("create_sketch", name="S", plane="XY")
    ok("draw_rectangle", sketch="S", x1=0, y1=0, x2=40, y2=20)
    suelto = ok("draw_point", sketch="S", x=10, y=5)["result"]["points"][0]
    ok("scale_body", sketches=["S"], factor=2)
    assert _punto(ok, suelto) == pytest.approx([20, 10], abs=1e-6)


def test_h101_un_punto_suelto_fijo_se_queda_y_no_traba_la_escala():
    _s, ok = _sesion()
    ok("create_sketch", name="S", plane="XY")
    ok("draw_rectangle", sketch="S", x1=0, y1=0, x2=40, y2=20)
    suelto = ok("draw_point", sketch="S", x=10, y=5)["result"]["points"][0]
    ok("add_constraint", sketch="S", type="fix", entities=[suelto])
    ok("scale_body", sketches=["S"], factor=2)
    assert _punto(ok, suelto) == pytest.approx([10, 5], abs=1e-6)


# ---------------------------------------------------------------- H103
def test_h103_revincular_que_falla_deja_la_proyeccion_como_estaba():
    b = Boceto()
    linea = [("linea", None, (0.0, 0.0), (10.0, 0.0))]
    b.agregar_proyeccion(linea, [], origen={"modo": "project", "refs": [{"tipo": "eje", "id": "X"}],
                                            "infinitas": {"0": 30.0}})
    registro = b.proyecciones[0]
    antes = dict(registro)
    with pytest.raises(ErrorBoceto):
        b.revincular(registro["id"], [{"tipo": "eje", "id": "Y"}], linea + [("linea", None, (0.0, 5.0), (10.0, 5.0))],
                     [], {"0": 99.0, "1": 99.0})
    assert registro == antes


# ---------------------------------------------------------------- H107
def _perfil_de(curva, tolerancia):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    plano = geo.Plano.desde_marco((0, 0, 0), (0, -1, 0), (1, 0, 0), "XZ")
    prims, _ = proyectar_giro_forma(BRepBuilderAPI_MakeEdge(curva).Edge(), plano, ((0, 0, 0), (0, 0, 1)), tolerancia)
    return [(np.array(p[2]), np.array(p[3])) for p in prims]


def _lejos(q, tramos):
    a, b = (np.array([t[i] for t in tramos]) for i in (0, 1))
    ab = b - a
    t = np.clip(np.einsum("ij,ij->i", q - a, ab) / np.einsum("ij,ij->i", ab, ab), 0.0, 1.0)
    return float(np.linalg.norm(q - a - t[:, None] * ab, axis=1).min())


@pytest.mark.parametrize("radio,tolerancia", [(5000.0, 0.1), (20000.0, 0.01)])
def test_h107_un_arco_grande_cumple_la_tolerancia(radio, tolerancia):
    from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt
    # círculo en el plano meridiano XZ, centro a 2·radio del eje: su perfil es el mismo círculo
    curva = gp_Circ(gp_Ax2(gp_Pnt(2 * radio, 0, 0), gp_Dir(0, 1, 0)), radio)
    tramos = _perfil_de(curva, tolerancia)
    puntos = np.array([p for t in tramos for p in t])
    centro = np.array([(puntos[:, 0].min() + puntos[:, 0].max()) / 2, (puntos[:, 1].min() + puntos[:, 1].max()) / 2])
    assert abs(centro[0]) == pytest.approx(2 * radio, abs=2 * tolerancia)
    peor = max(_lejos(centro + radio * np.array([math.cos(a), math.sin(a)]), tramos)
               for a in np.linspace(0, 2 * math.pi, 3001))
    assert peor <= tolerancia * 1.001


def test_h107_un_arco_chico_da_los_mismos_tramos_que_antes():
    """Un proyecto guardado no pierde el vínculo de su proyección: si ya cumplía, los tramos son los de siempre."""
    from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt
    curva = gp_Circ(gp_Ax2(gp_Pnt(20, 0, 0), gp_Dir(0, 1, 0)), 10.0)
    assert len(_perfil_de(curva, 0.1)) == 31          # medido con el código de antes


def test_h107_un_perfil_que_va_y_vuelve_no_pierde_su_extremo():
    from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt
    # círculo perpendicular al eje y descentrado: su perfil es un segmento de r = 100 a r = 500, y el empalme cae en
    # el medio (el punto inicial de la curva no es un extremo)
    curva = gp_Circ(gp_Ax2(gp_Pnt(300, 0, 0), gp_Dir(0, 0, 1), gp_Dir(0, 1, 0)), 200.0)
    radios = [abs(p[0]) for t in _perfil_de(curva, 0.1) for p in t]
    assert min(radios) == pytest.approx(100, abs=0.1)
    assert max(radios) == pytest.approx(500, abs=0.1)


# ---------------------------------------------------------------- H117
@pytest.mark.parametrize("cache,modulo,funcion,args", [
    ("_contornos_texto", "perfiles", "contornos_texto", ("hola-h117", "F", 5.0, False, False)),
    ("_contornos_camino", "fuentes", "contornos_en_camino",
     ("hola-h117", "F", 5.0, False, False, 0.0, "izq", 0.0, "izq", 0.0, False, ((0.0, 0.0), (10.0, 0.0)))),
    ("_mapa_texto", "fuentes", "mapa_texto",
     ("hola-h117", "F", 5.0, False, False, (0.0, 1.0, "izq", "base", 0.0, False, False))),
    ("_paradas_camino", "fuentes", "paradas_en_camino",
     ("hola-h117", "F", 5.0, False, False, 0.0, "izq", 0.0, "izq", 0.0, False, ((0.0, 0.0), (10.0, 0.0)))),
])
def test_h117_una_letra_que_fallo_no_queda_vacia_en_memoria(monkeypatch, cache, modulo, funcion, args):
    import importlib
    veces = []

    def falla_una_vez(*a, **k):
        veces.append(1)
        if len(veces) == 1:
            raise OSError("la letra no se pudo leer")
        return ["contorno"]
    monkeypatch.setattr(importlib.import_module(f"omnicad.nucleo.{modulo}"), funcion, falla_una_vez)
    guardada = getattr(boceto_primitivas, cache)
    assert not guardada(*args)
    assert guardada(*args), "el fallo quedó guardado"
    assert guardada(*args) and len(veces) == 2, "lo que salió bien se sigue guardando"


# ---------------------------------------------------------------- H79
AVISO = "El contorno nuevo no entró en la pieza: elegilo en «Extrusión1»."


def _placa(extruir=True):
    s, ok = _sesion()
    ok("create_sketch", name="S", plane="XY")
    ok("draw_rectangle", sketch="S", x1=0, y1=0, x2=40, y2=20)
    if extruir:
        ok("extrude", sketch="S", distance=5)
    return s, ok


def _volumen(s):
    return sum(geo.volumen(c.forma) for c in s.doc.estado_final.cuerpos.values())


def test_h79_un_agujero_en_un_perfil_ya_extruido_avisa_y_la_pieza_sigue_igual():
    s, ok = _placa()
    antes = _volumen(s)
    assert ok("draw_circle", sketch="S", center_x=10, center_y=10, radius=3)["avisos"] == [AVISO]
    assert _volumen(s) == pytest.approx(antes, rel=1e-6)
    # el círculo de antes no se vuelve a anunciar
    assert AVISO not in ok("draw_point", sketch="S", x=30, y=10)["avisos"]


def test_h79_el_contorno_que_se_cierra_con_el_ultimo_trazo_avisa_una_vez():
    _s, ok = _placa()
    esquinas = [(50, 0), (60, 0), (55, 8), (50, 0)]
    avisos = [ok("draw_line", sketch="S", start_x=a[0], start_y=a[1], end_x=b[0], end_y=b[1])["avisos"]
              for a, b in zip(esquinas, esquinas[1:], strict=False)]
    assert avisos == [[], [], [AVISO]]


def test_h79_una_oreja_pegada_al_borde_tambien_avisa():
    _s, ok = _placa()
    ok("draw_line", sketch="S", start_x=40, start_y=5, end_x=48, end_y=10)
    assert ok("draw_line", sketch="S", start_x=48, start_y=10, end_x=40, end_y=15)["avisos"] == [AVISO]


def test_h79_no_avisa_si_ningun_paso_usa_el_boceto():
    _s, ok = _placa(extruir=False)
    assert ok("draw_circle", sketch="S", center_x=10, center_y=10, radius=3)["avisos"] == []


def test_h79_no_avisa_si_no_se_agrego_un_contorno():
    _s, ok = _placa()
    assert ok("draw_line", sketch="S", start_x=-5, start_y=8, end_x=45, end_y=8)["avisos"] == []   # solo parte (B-329)
    assert ok("draw_line", sketch="S", start_x=50, start_y=0, end_x=60, end_y=0)["avisos"] == []   # abierta
    assert ok("draw_circle", sketch="S", center_x=70, center_y=0, radius=3, construction=True)["avisos"] == []


def test_h79_nombra_el_paso_que_rodea_al_agujero():
    s, ok = _sesion()
    ok("create_sketch", name="S", plane="XY")
    ok("draw_rectangle", sketch="S", x1=0, y1=0, x2=10, y2=10)
    ok("draw_rectangle", sketch="S", x1=20, y1=0, x2=30, y2=10)
    ok("extrude", sketch="S", profile=0, distance=5)
    ok("extrude", sketch="S", profile=1, distance=8)
    (aviso,) = ok("draw_circle", sketch="S", center_x=25, center_y=5, radius=2)["avisos"]
    assert aviso == AVISO.replace("Extrusión1", "Extrusión2")


def test_h79_no_avisa_si_el_contorno_nuevo_ya_se_usa():
    plano = geo.Plano.desde_marco((0, 0, 0), (0, 0, 1), (1, 0, 0), "XY")
    b = Boceto()
    lados = [b.agregar_linea(p, q) for p, q in (((0, 0), (40, 0)), ((40, 0), (40, 20)), ((40, 20), (0, 20)),
                                                ((0, 20), (0, 0)))]
    antes = detectar_boceto(b, plano)
    placa = referencia(antes[0])
    viejas = set(b.curvas)
    b.eliminar(lados[1])                       # el lado derecho se redibuja más afuera
    for p, q in (((40, 0), (50, 0)), ((50, 0), (50, 20)), ((50, 20), (40, 20))):
        b.agregar_linea(p, q)
    ahora, nuevas = detectar_boceto(b, plano), set(b.curvas) - viejas

    def paso(ref):
        return paso_sin_contorno_nuevo(plano, ahora, antes, nuevas, set(b.curvas), [("paso", [ref])])
    # el paso re-vincula su placa a la región agrandada: lo nuevo ya está en la pieza
    assert paso(placa) is None
    assert paso({"firma": [999], "centroide": [0.0, 0.0]}) == "paso"


def test_h79_solo_se_revisa_el_boceto_que_la_llamada_edita(monkeypatch):
    """Un recálculo (cambiar un parámetro) rehace el boceto resuelto pero nadie lo dibujó: no se revisa ni se avisa."""
    from omnicad.api import sesion as modulo
    _s, ok = _sesion()
    ok("create_parameter", name="ancho", expression="40 mm")
    ok("create_sketch", name="S", plane="XY")
    abajo = ok("draw_rectangle", sketch="S", x1=0, y1=0, x2=40, y2=20)["result"]["entities"][0]["id"]
    ok("add_dimension", sketch="S", type="distance", entities=[abajo], value="ancho")
    revisados = []
    monkeypatch.setattr(modulo, "aviso_contorno_fuera", lambda *a: revisados.append(a))
    ok("set_parameter", name="ancho", expression="60 mm")
    assert not revisados
    ok("draw_circle", sketch="S", center_x=10, center_y=10, radius=3)
    assert len(revisados) == 1


def test_h79_terminar_el_boceto_en_la_ventana_da_el_mismo_aviso_una_vez(ventana):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    s = api.Sesion(ventana.doc)
    for nombre, a in (("create_sketch", {"name": "S", "plane": "XY"}),
                      ("draw_rectangle", {"sketch": "S", "x1": 0, "y1": 0, "x2": 40, "y2": 20}),
                      ("extrude", {"sketch": "S", "distance": 5})):
        assert api.llamar(s, nombre, a)["ok"]
    boceto = ventana.doc.operaciones[0].id
    toast = ventana.area.toast

    def editar(dibujar):
        toast.hide()
        toast.texto.clear()
        ventana.editar_operacion(boceto)
        lz = ventana.modo_boceto.lienzo
        if dibujar:
            lz.set_herramienta("circulo")
            lz.encuadrar()
            for p in ((10, 10), (13, 10)):          # centro y borde, con el ratón
                QTest.mouseClick(lz, Qt.LeftButton, Qt.NoModifier, lz.a_px(*p).toPoint())
        assert ventana.modo_boceto.terminar()
        return toast.texto.text()

    assert editar(dibujar=True) == AVISO
    assert editar(dibujar=False) != AVISO           # sin agregar nada, no se repite


# ---------------------------------------------------------------- H122
_PRUEBAS_FALSAS = '''
def _ok(r):
    assert r["ok"], r


def test_solo_lo_nombra():
    _ok(llamar("sk_linea"))
    assert lienzo.entrada is not None


def test_mide():
    _ok(llamar("sk_circulo"))
    assert radio() == 3


_CASOS = ["sk_spline"]


@pytest.mark.parametrize("k", _CASOS)
def test_mide_con_datos_de_modulo(k):
    with pytest.raises(ValueError):
        llamar(k)
'''


def test_h122_nombrar_un_comando_no_alcanza_para_darlo_por_probado():
    ruta = Path(__file__).parents[2] / "scripts" / "cobertura_boceto.py"
    espec = importlib.util.spec_from_file_location("cobertura_boceto", ruta)
    cobertura = importlib.util.module_from_spec(espec)
    espec.loader.exec_module(cobertura)
    miden = "\n".join(cobertura.pruebas_que_miden(_PRUEBAS_FALSAS))
    assert "sk_circulo" in miden and "sk_spline" in miden
    assert "sk_linea" not in miden


def _placa_en_la_ventana(ventana):
    s = api.Sesion(ventana.doc)
    for nombre, a in (("create_sketch", {"name": "S", "plane": "XY"}),
                      ("draw_rectangle", {"sketch": "S", "x1": 0, "y1": 0, "x2": 40, "y2": 20}),
                      ("extrude", {"sketch": "S", "distance": 5})):
        assert api.llamar(s, nombre, a)["ok"]
    ventana.area.toast.hide()
    ventana.area.toast.texto.clear()
    ventana.editar_operacion(ventana.doc.operaciones[0].id)
    lz = ventana.modo_boceto.lienzo
    lz.aplicar_cambio(lambda: lz.b.agregar_circulo((10, 10), 3))


def test_h79_la_ventana_usa_los_perfiles_del_recalculo_y_no_vuelve_a_detectar(ventana, monkeypatch):
    """Detectar un boceto de 2000 curvas en el hilo de la ventana la congelaba decenas de segundos."""
    from omnicad.nucleo import perfiles
    from omnicad.ui import modo_boceto
    real, detectados = modo_boceto.aviso_contorno_fuera, []

    def sin_detectar(*a):
        with monkeypatch.context() as m:
            m.setattr(perfiles, "detectar_boceto", lambda *x, **k: detectados.append(x) or [])
            return real(*a)
    monkeypatch.setattr(modo_boceto, "aviso_contorno_fuera", sin_detectar)
    _placa_en_la_ventana(ventana)
    assert ventana.modo_boceto.terminar()
    assert ventana.area.toast.texto.text() == AVISO and not detectados


@pytest.mark.parametrize("otro_boceto", [False, True])
def test_h79_con_el_calculo_aparte_el_aviso_sale_al_entrar_y_no_si_ya_se_siguio(ventana, monkeypatch, otro_boceto):
    from PySide6.QtTest import QTest

    from omnicad.timeline.documento import CalculoDiferido
    _placa_en_la_ventana(ventana)
    real, veces = ventana.doc.reemplazar, []

    def la_primera_va_aparte(*a, **k):
        veces.append(1)
        if len(veces) == 1:
            raise CalculoDiferido("prueba", {})
        return real(*a, **k)
    monkeypatch.setattr(ventana.doc, "reemplazar", la_primera_va_aparte)
    monkeypatch.setattr(ventana.doc, "calcular_aparte",
                        lambda *a: {"parcial": True, "receta": {"marcador": 0}, "estados": []})
    assert ventana.modo_boceto.terminar()
    assert ventana.area.toast.texto.text() == "", "todavía se está calculando"
    if otro_boceto:
        ventana.modo_boceto._olvidar_aviso()          # lo que hace `iniciar` al abrir otro boceto
    for _ in range(200):
        if len(veces) == 2 and not ventana.timeline.espera.isVisible():
            break
        QTest.qWait(20)
    QTest.qWait(50)
    assert len(veces) == 2, "el boceto entró"
    assert ventana.area.toast.texto.text() == ("" if otro_boceto else AVISO)
    assert ventana.modo_boceto._espera_aviso is None

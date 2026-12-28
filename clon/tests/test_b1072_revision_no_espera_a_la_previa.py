"""B-1072: `check_geometry` tras Aceptar una solevación de superficie no espera a la previa cancelada del trabajador.

Aceptar deja al trabajador armando el documento (`precalentar`, plazo de 900 s). Una tarea sobre una forma
(la revisión de autointersecciones) esperaba su turno ahí, con la ventana sin repintar; ahora espera como mucho
`ESPERA_MAXIMA_FORMA` s y sigue en un hijo propio, sin cerrar al trabajador.
"""
import time

import pytest

from omnicad import api
from omnicad.nucleo import aislado, revision


class _Trabajador:
    """Un trabajador que no termina: lo que quedaría armando un documento pesado."""

    def termino(self):
        return False

    def perdido(self):
        return False


class _PreviaCancelada:
    def __init__(self, vence=5.0):
        self.trabajador = _Trabajador()
        self.limite = time.monotonic() + vence      # como el de `precalentar`: lejos


@pytest.fixture
def previa_larga(monkeypatch):
    previa = _PreviaCancelada()
    monkeypatch.setattr(aislado, "TRABAJADOR", True)
    monkeypatch.setattr(aislado, "_previa_en_curso", previa)
    monkeypatch.setattr(aislado, "ESPERA_MAXIMA_FORMA", 0.3, raising=False)
    return previa


def test_una_tarea_sobre_una_forma_no_espera_a_la_previa_cancelada(previa_larga, monkeypatch):
    llamadas = []
    monkeypatch.setattr(aislado, "_correr", lambda tarea, tope, datos, esperar=None: llamadas.append(tarea) or "hijo")
    inicio = time.monotonic()
    assert aislado.correr_json("con_forma", {"tarea": "x"}, 5) == "hijo"
    assert time.monotonic() - inicio < 2.0          # antes: hasta el límite de la previa (5 s aquí, 900 s en la app)
    assert llamadas == ["con_forma"]
    assert aislado._previa_en_curso is previa_larga   # el trabajador no se cierra: la previa sigue su curso


def test_las_demas_tareas_siguen_esperando_su_turno(previa_larga, monkeypatch):
    previa_larga.limite = time.monotonic() + 0.5       # vence pronto: `_soltar_previa(matar=True)` cierra al trabajador
    cierres = []
    monkeypatch.setattr(aislado, "cerrar_trabajador", lambda **kw: cierres.append(kw) or setattr(aislado, "_previa_en_curso", None))
    monkeypatch.setattr(aislado, "_correr", lambda *a, **k: "hijo")
    monkeypatch.setattr(aislado, "_pedir", lambda *a, **k: "trabajador")
    inicio = time.monotonic()
    assert aislado.correr_json("calentar", {}, 5) == "trabajador"
    assert time.monotonic() - inicio >= 0.4            # esperó hasta el límite de la previa, como siempre
    assert cierres


def test_revisar_un_cuerpo_ya_modificado_con_la_previa_en_curso_cae_al_hijo(previa_larga, monkeypatch):
    """Vía rápida sobre un cuerpo YA modificado por un paso anterior (solevación cerrada → normal invertida): el resultado es
    el mismo que sin la previa en curso, y no pasa del tope."""
    previa_larga.limite = time.monotonic() + 60       # armar la solevación en una máquina cargada pasa de los 5 s
    s = api.Sesion()
    api.llamar(s, "create_construction_plane", {"offset": 10, "name": "P2"})
    api.llamar(s, "create_construction_plane", {"offset": 20, "name": "P3"})
    for nombre, plano, radio in (("A", "XY", 10), ("B", "P2", 8), ("C", "P3", 6)):
        api.llamar(s, "create_sketch", {"name": nombre, "plane": plano})
        api.llamar(s, "draw_circle", {"radius": radio, "sketch": nombre})
    r = api.llamar(s, "create_surface_loft", {"profiles": [{"sketch": n, "profile": 0} for n in "ABC"], "closed": True})
    cuerpo = r["result"]["bodies_created"][0]["id"]
    r = api.llamar(s, "reverse_surface_normal", {"bodies": cuerpo})
    assert r["ok"], r
    forma = s.doc.estado_final.cuerpos[cuerpo].forma
    monkeypatch.setattr(aislado, "ESPERA_MAXIMA_FORMA", 0.3, raising=False)
    inicio = time.monotonic()
    informe = revision.revisar(forma, autointersecciones=True)
    assert time.monotonic() - inicio < 30
    assert informe["autointersecciones"] == 0 and informe["autointersecciones_completo"], informe
    assert aislado._previa_en_curso is previa_larga


def test_check_geometry_con_la_previa_en_curso_responde_acotado_y_igual(previa_larga, monkeypatch):
    """B-1072, la herramienta entera sobre una solevación de superficie Circ→Elip→Rect: con la previa del trabajador en
    curso responde en tiempo acotado, con autointersecciones revisadas (0) y sin el aviso de «omitida»."""
    previa_larga.limite = time.monotonic() + 60       # antes de B-1072 se esperaba hasta este límite (900 s en la app)
    inicio = time.monotonic()
    s = api.Sesion()
    api.llamar(s, "create_construction_plane", {"offset": 10, "name": "P2"})
    api.llamar(s, "create_construction_plane", {"offset": 20, "name": "P3"})
    api.llamar(s, "create_sketch", {"name": "A", "plane": "XY"})
    api.llamar(s, "draw_circle", {"radius": 10, "sketch": "A"})
    api.llamar(s, "create_sketch", {"name": "B", "plane": "P2"})
    api.llamar(s, "draw_ellipse", {"major_radius": 9, "minor_radius": 6, "sketch": "B"})
    api.llamar(s, "create_sketch", {"name": "C", "plane": "P3"})
    api.llamar(s, "draw_rectangle", {"x1": -6, "y1": -5, "x2": 6, "y2": 5, "sketch": "C"})
    r = api.llamar(s, "create_surface_loft", {"profiles": [{"sketch": n, "profile": 0} for n in "ABC"], "closed": False})
    assert r["ok"], r      # la solevación ya revisa autointersecciones al crearse: ahí esperaba la previa
    r = api.llamar(s, "check_geometry", {})
    assert time.monotonic() - inicio < 30
    assert r["ok"], r
    cuerpo = r["result"]["bodies"][0]
    assert cuerpo["self_intersections"] == 0
    assert all(i["kind"] != "self_intersection_skipped" for i in cuerpo["issues"]), cuerpo["issues"]

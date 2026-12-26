"""B-1924: los comandos de la cinta de Boceto que ninguna prueba medía. Cada uno se elige en la ventana y se comprueba
con un número: el largo, el área, la posición o el volumen de lo que queda elegido o movido."""
import numpy as np
import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import geometria as geo

GRUPOS = ("caras", "aristas", "vertices", "cuerpos", "bocetos", "construccion")


def _ok(s, herramienta, **argumentos):
    r = api.llamar(s, herramienta, argumentos)
    assert r["ok"], r
    return r["result"]


@pytest.fixture
def ventana(tmp_path):
    QApplication.instance() or QApplication([])
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1200, 800)
    v.show()
    v.nuevo()
    yield v
    for p in v._pestanas:
        p.doc.modificado = False
    v.close()
    v.deleteLater()
    QTest.qWait(10)


def _sesion(v):
    return api.Sesion(v.doc)


def _listo(v):
    QTest.qWait(100)
    v.visor.encuadrar()
    QTest.qWait(50)


def _clic(v, punto):
    """Clic real en la vista sobre `punto` de la pieza; devuelve lo que quedó elegido."""
    px = v.visor.proyectar(np.array(punto, float))
    QTest.mouseClick(v.visor, Qt.LeftButton, Qt.NoModifier, QPoint(round(px.x()), round(px.y())))
    QTest.qWait(20)
    return v.seleccion


def _caja(v):
    """Caja de 10 × 20 × 30 con una esquina en el origen."""
    _ok(_sesion(v), "create_box", length=10, width=20, height=30, anchor="corner")
    _listo(v)


def _solo(v, grupo):
    """SELECCIONAR › Filtros de selección: deja marcado nada más que `grupo`."""
    for otro in GRUPOS:
        if otro != grupo:
            v.acciones[f"filtro_{otro}"].trigger()
    assert [g for g in GRUPOS if v.acciones[f"filtro_{g}"].isChecked()] == [grupo]


def test_b1924_filtro_de_aristas_elige_la_arista_y_no_la_cara(ventana):
    _caja(ventana)
    _solo(ventana, "aristas")                                   # acciones["filtro_aristas"] queda marcada
    hit, = _clic(ventana, (5, 0, 30))
    assert hit["tipo"] == "arista" and geo.longitud(hit["forma"]) == pytest.approx(10)
    ventana._seleccionar([])
    assert _clic(ventana, (5, 10, 30)) == []                    # el medio de la tapa ya no se elige


def test_b1924_filtro_de_vertices_elige_la_esquina(ventana):
    _caja(ventana)
    _solo(ventana, "vertices")                                  # filtro_vertices
    hit, = _clic(ventana, (10, 0, 30))
    assert hit["tipo"] == "vertice"
    assert np.asarray(hit["punto"]) == pytest.approx([10, 0, 30], abs=1e-6)


def test_b1924_filtro_de_cuerpos_elige_el_cuerpo_entero(ventana):
    _caja(ventana)
    _solo(ventana, "cuerpos")                                   # filtro_cuerpos
    hit, = _clic(ventana, (5, 0, 30))                           # sobre una arista: igual elige el cuerpo
    assert hit["tipo"] == "cuerpo"
    assert geo.volumen(ventana.doc.estado_final.cuerpos[hit["cuerpo"]].forma) == pytest.approx(6000)


def test_b1924_filtro_de_bocetos_elige_el_perfil(ventana):
    _ok(_sesion(ventana), "sketch_from_spec", plane="XY",
        entities=[{"type": "rectangle", "center": [4, 2.5], "width": 8, "height": 5}])
    _listo(ventana)
    _solo(ventana, "bocetos")                                   # filtro_bocetos
    hit, = _clic(ventana, (3, 2, 0))
    assert hit["tipo"] == "perfil"
    br = ventana.doc.estado_final.bocetos[hit["ref"]["boceto"]]
    assert [p.area for p in br.perfiles] == [pytest.approx(40)]


def test_b1924_filtro_de_construccion_elige_el_plano(ventana):
    _caja(ventana)
    plano = _ok(_sesion(ventana), "create_construction_plane", plane="XY", offset=35)["plane"]["id"]
    _listo(ventana)
    _solo(ventana, "construccion")                              # filtro_construccion
    hit, = _clic(ventana, (5, 10, 35))                          # el rectángulo del plano se dibuja sobre la pieza
    assert hit["tipo"] == "plano" and hit["ref"]["id"] == plano
    assert ventana.doc.estado_final.planos[plano].origen[2] == pytest.approx(35)


def test_b1924_prioridad_de_cara_elige_la_cara_aunque_haya_una_arista(ventana):
    _caja(ventana)
    ventana.acciones["prioridad_cara"].trigger()
    hit, = _clic(ventana, (5, 2, 30))
    assert hit["tipo"] == "cara" and geo.area(hit["forma"]) == pytest.approx(200)


def test_b1924_prioridad_de_arista_elige_solo_aristas(ventana):
    _caja(ventana)
    ventana.acciones["prioridad_arista"].trigger()
    hit, = _clic(ventana, (10, 10, 30))
    assert hit["tipo"] == "arista" and geo.longitud(hit["forma"]) == pytest.approx(20)


def test_b1924_prioridad_de_cuerpo_elige_el_cuerpo(ventana):
    _caja(ventana)
    ventana.acciones["prioridad_cuerpo"].trigger()
    hit, = _clic(ventana, (5, 10, 30))
    assert hit["tipo"] == "cuerpo"
    assert geo.volumen(ventana.doc.estado_final.cuerpos[hit["cuerpo"]].forma) == pytest.approx(6000)


def test_b1924_prioridad_de_componente_elige_el_componente_entero(ventana):
    s = _sesion(ventana)
    a = _ok(s, "create_box", length=10, width=10, height=10, anchor="corner")["bodies_created"][0]["id"]
    b = _ok(s, "create_box", length=10, width=10, height=20, x=30, anchor="corner")["bodies_created"][0]["id"]
    _ok(s, "create_component", bodies=[a, b])
    _listo(ventana)
    ventana.acciones["prioridad_componente"].trigger()
    elegidos = _clic(ventana, (5, 5, 10))
    cuerpos = ventana.doc.estado_final.cuerpos
    assert sum(geo.volumen(cuerpos[h["cuerpo"]].forma) for h in elegidos) == pytest.approx(3000)


def test_b1924_grupos_de_caras_de_malla_pinta_un_color_por_cara(ventana):
    _caja(ventana)
    s = _sesion(ventana)
    cuerpo, = ventana.doc.estado_final.cuerpos
    malla = _ok(s, "tessellate", bodies=[cuerpo], keep_original=False)["bodies_created"][0]["id"]
    _listo(ventana)
    assert malla not in ventana.visor.mallas_analisis
    ventana.acciones["ver_grupos_caras"].trigger()
    vertices, _normales, colores = ventana.visor.mallas_analisis[malla]
    assert len(vertices) == 36                                  # 12 triángulos sueltos
    assert len(np.unique(colores, axis=0)) == 6                 # un color por cara de la caja
    ventana.acciones["ver_grupos_caras"].trigger()
    assert malla not in ventana.visor.mallas_analisis


def test_b1924_accionar_uniones_gira_el_componente(ventana):
    s = _sesion(ventana)
    base = _ok(s, "create_box", length=40, width=40, height=10, anchor="corner")["bodies_created"][0]["id"]
    brazo = _ok(s, "create_box", length=20, width=4, height=4, x=100, anchor="corner")["bodies_created"][0]["id"]
    _ok(s, "create_component", bodies=[base], grounded=True)
    _ok(s, "create_component", bodies=[brazo])
    union = _ok(s, "create_joint", origin1="<Z", body1=brazo, origin2=">Z", body2=base, joint_type="revolute")["joint"]["id"]
    _listo(ventana)

    def lados():
        (x0, y0, _), (x1, y1, _) = geo.caja_envolvente(ventana.doc.estado_final.cuerpos[brazo].forma)
        return x1 - x0, y1 - y0

    assert lados() == pytest.approx((20, 4), abs=1e-6)
    ventana.acciones["accionar_uniones"].trigger()
    ventana.panel.set_valor("union", union)
    ventana.panel.set_valor("giro", "90 deg")
    ventana.panel.aceptar()
    assert ventana.panel is None and lados() == pytest.approx((4, 20), abs=1e-6)

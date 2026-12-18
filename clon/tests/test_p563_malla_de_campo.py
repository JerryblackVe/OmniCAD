"""P-563 · SDK 1.79: `sdk.MallaDeCampo`, una malla pintada con un campo escalar (color por vértice de azul a rojo, con
leyenda): sus valores, sus errores en español, la herramienta `show_field_mesh` y la vista con evento simulado."""
import time

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from omnicad import api, sdk, sdk_vista
from omnicad.ui import temas
from test_sdk_campos import ventana  # noqa: F401  (fixture)

V = [(0, 0, 0), (10, 0, 0), (0, 10, 0), (10, 10, 0)]
T = [(0, 1, 2), (1, 3, 2)]


def _malla(campo=(0, 5, 10, 2), **kw):
    return sdk.MallaDeCampo(V, T, campo, **kw)


def _llamar(sesion, nombre, **argumentos):
    return api.llamar(sesion, nombre, argumentos)


def test_la_capacidad_y_el_rango():
    assert sdk.ofrece("malla_de_campo") and sdk.VERSION_SDK == "1.79"
    assert sdk_vista.rango_de_campo(_malla()) == (0.0, 10.0)                       # el menor y el mayor del campo
    assert sdk_vista.rango_de_campo(_malla(minimo=-5, maximo=20)) == (-5.0, 20.0)  # el que pone el plugin
    assert _malla(titulo="Tensión", unidad="MPa").a_dict() == {
        "tipo": "MallaDeCampo", "vertices": 4, "triangulos": 2, "minimo": 0.0, "maximo": 10.0,
        "titulo": "Tensión", "unidad": "MPa", "alfa": 1.0}


def test_color_de_un_vertice_en_el_minimo_el_maximo_y_el_medio():
    azul, rojo, medio = (temas.rgb_f(c) for c in (temas.RAMPA_CAMPO[0][1], temas.RAMPA_CAMPO[-1][1], temas.RAMPA_CAMPO[2][1]))
    rgb = sdk_vista.colores_de_campo([0, 10, 5, -3, 99], 0, 10)
    assert rgb[0] == pytest.approx(azul) and rgb[1] == pytest.approx(rojo) and rgb[2] == pytest.approx(medio)
    assert rgb[3] == pytest.approx(azul) and rgb[4] == pytest.approx(rojo)       # fuera del rango: en el extremo
    capas, rotulos = sdk_vista.primitivas((_malla(),))
    tipo, puntos, colores, alfa = capas[0]
    assert (tipo, puntos.shape, colores.shape, alfa, rotulos) == ("malla_color", (6, 3), (6, 4), 1.0, [])
    assert colores[0, :3] == pytest.approx(azul)                       # el vértice 0 vale el mínimo
    assert colores[2, :3] == pytest.approx(rojo)                       # el vértice 2 vale el máximo
    assert colores[3, :3] == pytest.approx(medio)                      # el 1 del 2.º triángulo vale 5
    assert puntos[1].tolist() == [10, 0, 0]


def test_campo_constante_va_al_color_del_medio():
    m = _malla(campo=(7, 7, 7, 7))
    assert sdk_vista.rango_de_campo(m) == (7.0, 7.0)
    colores = sdk_vista.primitivas((m,))[0][0][2]
    assert colores[:, :3] == pytest.approx(np.tile(temas.rgb_f(temas.RAMPA_CAMPO[2][1]), (6, 1)))


@pytest.mark.parametrize("hacer, texto", [
    (lambda: sdk.MallaDeCampo(V, [], [0, 0, 0, 0]), "no tiene triángulos"),
    (lambda: sdk.MallaDeCampo([], [], []), "puntos"),
    (lambda: _malla(campo=(0, float("nan"), 1, 2)), "NaN"),
    (lambda: _malla(campo=(0, float("inf"), 1, 2)), "NaN"),
    (lambda: _malla(campo=(0, 1, 2)), "3 valores y la malla 4 vértices"),
    (lambda: sdk.MallaDeCampo(V, [(0, 1, 9)], [0, 1, 2, 3]), "no existe"),
    (lambda: sdk.MallaDeCampo(V, [(0, 1, -1)], [0, 1, 2, 3]), "no existe"),
    (lambda: sdk.MallaDeCampo(V, [(0.5, 1, 2)], [0, 1, 2, 3]), "índices enteros"),
    (lambda: _malla(minimo=5, maximo=1), "pasa al máximo"),
    (lambda: _malla(alfa=0), "alfa"),
    (lambda: _malla(titulo="x" * 31), "título"),
    (lambda: _malla(pantalla=True), "no va en la pantalla"),
])
def test_errores_claros_en_espanol(hacer, texto):
    with pytest.raises(ValueError, match=texto):
        sdk_vista.validar((hacer(),))


def test_la_herramienta_pone_la_capa_y_los_errores_son_de_argumentos():
    s = api.Sesion()
    ok = _llamar(s, "show_field_mesh", vertices=[list(p) for p in V], triangles=[list(t) for t in T],
                 field=[0, 5, 10, 2], title="Tensión", unit="MPa")
    assert ok["ok"] and ok["result"] == {"layer": "field_mesh_main", "triangles": 2, "min": 0.0, "max": 10.0}
    capas = _llamar(s, "get_plugin_overlays")["result"]["layers"]
    assert capas[0]["drawings"][0]["tipo"] == "MallaDeCampo" and capas[0]["drawings"][0]["maximo"] == 10.0
    mala = _llamar(s, "show_field_mesh", vertices=[list(p) for p in V], triangles=[list(t) for t in T], field=[0, 1])
    assert not mala["ok"] and mala["error_kind"] == "INVALID_ARGUMENTS" and "uno por vértice" in mala["mensaje"]
    assert _llamar(s, "clear_plugin_overlays")["result"] == {"removed": 1}
    assert not sdk_vista.capas(s.doc)


def _plaza(n):
    x, y = np.meshgrid(np.linspace(0, 100, n + 1), np.linspace(0, 100, n + 1))
    v = np.stack([x.ravel(), y.ravel(), np.zeros(x.size)], 1)
    i = np.arange((n + 1) ** 2).reshape(n + 1, n + 1)
    a, b, c, d = i[:-1, :-1].ravel(), i[:-1, 1:].ravel(), i[1:, 1:].ravel(), i[1:, :-1].ravel()
    return v, np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)])


def test_cien_mil_triangulos_en_una_sola_pasada():
    v, t = _plaza(224)
    assert len(t) > 100_000
    m = sdk.MallaDeCampo(v, t, v[:, 0])
    t0 = time.perf_counter()
    capas, _ = sdk_vista.primitivas((m,))
    ms = (time.perf_counter() - t0) * 1e3
    print(f"P-563: {len(t)} triángulos → primitivas en {ms:.0f} ms")
    assert len(capas) == 1 and capas[0][1].shape == (3 * len(t), 3) and ms < 1000       # una capa, no una por triángulo
    with pytest.raises(ValueError, match="hasta 300000"):
        sdk_vista.validar((sdk.MallaDeCampo(v, np.tile(t, (3, 1)), v[:, 0]),))


def _boton_quitar(v):
    return next(b for b in v.visor.findChildren(QPushButton) if b.objectName() == "quitar_dibujos")


def test_la_ventana_dibuja_la_malla_con_su_leyenda_y_la_quita(ventana):  # noqa: F811
    v, visor = ventana, ventana.visor
    app = QApplication.instance()
    sdk_vista.poner_capa(v.doc, "plugin_x__campo", (_malla(titulo="Tensión", unidad="MPa"),))
    app.processEvents()
    assert [p[0] for p in visor._capas["plugin_x__campo"]] == ["malla_color"]
    leyenda = visor._leyendas_campo["plugin_x__campo"]
    assert leyenda.isVisible()
    assert [e.text() for e in leyenda.findChildren(QLabel) if e.text()] == ["Tensión", "0", "10 MPa"]
    assert leyenda.geometry().right() <= visor.width() and leyenda.geometry().bottom() <= visor.height()
    _boton_quitar(v).click()                                                        # «✕ Quitar dibujos»
    app.processEvents()
    assert "plugin_x__campo" not in visor._capas and not visor._leyendas_campo


def test_si_el_color_por_vertice_falla_cae_a_un_solo_color(monkeypatch):
    """La vía rápida (un color por vértice) que falla dibuja igual, con el color del medio, sin mostrar el error."""
    from omnicad.ui import visor3d
    llamadas = []

    class GLFalso:
        GL_FLOAT = GL_TRIANGLES = GL_COLOR_ARRAY = GL_POLYGON_OFFSET_FILL = GL_TRUE = GL_FALSE = 1

        def __getattr__(self, nombre):
            def f(*a):
                llamadas.append(nombre)
                if nombre == "glColorPointer":
                    raise RuntimeError("controlador viejo")
            return f

    monkeypatch.setattr(visor3d, "GL", GLFalso())
    capas, _ = sdk_vista.primitivas((_malla(),))
    visor3d.Visor3D._dibujar_malla_color(None, capas[0], 1.0)
    assert llamadas.count("glDrawArrays") == 1 and "glColor4f" in llamadas and llamadas[-1] == "glDisable"

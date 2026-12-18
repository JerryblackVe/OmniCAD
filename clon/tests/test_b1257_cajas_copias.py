"""B-1257 y B-1259: las cajas de valor de las asas esquivan las copias de la previa (comando y tarjeta de plugin) y las
asas dibujadas con relleno."""
from types import SimpleNamespace

import numpy as np
from PySide6.QtCore import QPointF, QRect

from omnicad import sdk
from omnicad.ui import manipuladores as mp
from omnicad.ui.comando import hit_desde_ref
from omnicad.ui.comandos.crear import PatronRectangular
from omnicad.ui.comandos.solido import Extruir
from omnicad.ui.vista_plugins import ControlesEnVista
from test_manipuladores import _doc_caja, _doc_rectangulo, _panel, _perfil, app_qt  # noqa: F401


def _sobre(gestor, rect, margen=60):
    """Dos triángulos del mundo, bien más grandes que `rect` (ninguna esquina cae dentro de la caja)."""
    visor = gestor.visor
    ancla = np.asarray(next(c.punto for c in gestor.cajas.values()), float)

    def mundo(x, y):
        o, r = (np.asarray(a, float) for a in visor.rayo(QPointF(x, y)))
        return o + r * ((ancla - o) @ r) / (r @ r)

    g = rect.adjusted(-margen, -margen, margen, margen)
    a, b, c, d = (mundo(*p) for p in ((g.left(), g.top()), (g.right(), g.top()), (g.right(), g.bottom()), (g.left(), g.bottom())))
    return [tuple(p) for p in (a, b, c, a, c, d)]


def _extruir():
    doc = _doc_rectangulo()
    panel, visor, _ = _panel(Extruir(), doc, {"perfiles": [_perfil(doc)], "distancia": "10 mm"})
    panel.manipuladores.comando.COPIAS_EN_PREVIA = True          # como en un patrón: su previa son copias
    panel.manipuladores.redibujar()
    (rect,) = panel.manipuladores.rectangulos_cajas().values()
    return panel, visor, panel.manipuladores, rect


def _tapa(gestor):
    copias, rellenos = gestor.copias_pantalla()
    return sum(mp._choques(r, copias) + mp._tapado(r, rellenos) for r in gestor.rectangulos_cajas().values())


def test_la_caja_sale_de_encima_de_una_copia_rellena_de_la_previa(app_qt):  # noqa: F811
    panel, visor, gestor, antes = _extruir()
    gestor.mostrar_previa([("tris", _sobre(gestor, antes), (1.0, 0.5, 0.0), 0.3)])
    (despues,) = gestor.rectangulos_cajas().values()
    assert despues != antes and _tapa(gestor) == 0
    gestor.mostrar_previa(None)
    assert list(gestor.rectangulos_cajas().values()) == [antes]          # sin copias, la caja vuelve a su lugar


def test_la_caja_sale_de_encima_de_una_copia_de_lineas(app_qt):  # noqa: F811
    panel, visor, gestor, antes = _extruir()
    a, b, c = _sobre(gestor, antes, 0)[:3]
    medio = [(np.add(a, np.subtract(c, a) * t)) for t in (-3.0, 4.0)]          # una arista larga que cruza la caja
    gestor.mostrar_previa([("lineas", medio, (1.0, 0.5, 0.0), 1.2)])
    assert _tapa(gestor) == 0 and list(gestor.rectangulos_cajas().values()) != [antes]


def test_la_caja_sale_de_encima_de_lo_que_dibuja_la_tarjeta_de_un_plugin(app_qt):  # noqa: F811
    panel, visor, gestor, antes = _extruir()
    v = _sobre(gestor, antes)
    fantasma = sdk.Fantasma(triangulos=v, alfa=0.3)
    tarjeta = SimpleNamespace(visor=visor, panel=panel, _aviso="", _poner_dinamicos=lambda botones: None,
                              comando=SimpleNamespace(dibujos=lambda valores, ctx: [fantasma]))
    ControlesEnVista._dibujar(tarjeta)
    assert visor._capas["plugin_tarjeta"] and _tapa(gestor) == 0
    assert list(gestor.rectangulos_cajas().values()) != [antes]


def test_si_la_pieza_ocupa_todo_lo_cercano_la_caja_va_al_lugar_libre_de_la_vista(app_qt):  # noqa: F811
    panel, visor, gestor, antes = _extruir()
    gestor.mostrar_previa([("tris", _sobre(gestor, antes, 250), (1.0, 0.5, 0.0), 0.3)])       # de cerca: más de 200 px
    (despues,) = gestor.rectangulos_cajas().values()
    assert _tapa(gestor) == 0 and not antes.adjusted(-200, -200, 200, 200).contains(despues.center())
    assert visor.rect().contains(despues)
    assert not any(despues.intersects(o) for o in gestor._obstaculos_fijos())


def test_con_copias_en_toda_la_vista_la_caja_no_se_mete_bajo_la_tarjeta_ni_las_asas(app_qt):  # noqa: F811
    panel, visor, gestor, _ = _extruir()
    gestor.mostrar_previa([("tris", _sobre(gestor, QRect(0, 0, visor.width(), visor.height())), (1, 1, 1), 0.3)])
    (rect,) = gestor.rectangulos_cajas().values()
    assert mp._choques(rect, gestor.huella_pantalla()) == 0
    assert not any(rect.intersects(o) for o in gestor._obstaculos_fijos())


def test_las_asas_rellenas_y_sus_marcas_cuentan_en_la_huella():
    tri = [(0, 0, 0), (40, 0, 0), (0, 40, 0)]
    for prim in (("tris", tri, None, 1.0), ("silueta", tri, None, 1.0)):
        puntos = mp._huella([prim])[:, :2]
        assert mp._choques(QRect(8, 8, 6, 6), puntos) > 0            # adentro del triángulo, lejos del borde
    assert len(mp._huella([("puntos", tri, None, 4)])) == 3


def _previa(panel):
    panel._t_previa.stop()
    panel._calcular_previa()


def test_en_un_patron_las_cajas_esquivan_los_cuerpos_tambien_despues_de_cambiar_la_separacion(app_qt):  # noqa: F811
    doc = _doc_caja()
    cuerpo = next(iter(doc.estado_final.cuerpos.values()))
    caja = hit_desde_ref({"tipo": "cuerpo", "cuerpo": cuerpo.id}, doc.estado_final)
    eje = hit_desde_ref({"tipo": "eje", "id": "X"}, doc.estado_final)
    panel, visor, _ = _panel(PatronRectangular(), doc, {"cuerpos": [caja], "dir1": [eje], "n1": 8, "d1": "45 mm",
                                                        "distribucion": "espaciado"})
    panel.previa.connect(visor.set_modelo)
    _previa(panel)
    gestor = panel.manipuladores
    assert len(visor.cuerpos_de_previa) == 7 and gestor.rectangulos_cajas()
    antes = gestor.copias_pantalla()[1]
    assert len(antes) > 0 and _tapa(gestor) == 0
    panel.valores["d1"] = "70 mm"
    _previa(panel)
    despues = gestor.copias_pantalla()[1]
    assert despues is not antes and despues[..., 0].max() != antes[..., 0].max() and _tapa(gestor) == 0


def test_fuera_de_un_patron_la_previa_del_comando_no_corre_la_caja(app_qt):  # noqa: F811
    panel, visor, gestor, antes = _extruir()
    gestor.comando.COPIAS_EN_PREVIA = False
    panel.previa.connect(visor.set_modelo)
    panel._t_previa.stop()
    panel._calcular_previa()
    (sin_copias,) = gestor.rectangulos_cajas().values()
    gestor.mostrar_previa([("tris", _sobre(gestor, sin_copias), (1, 0, 0), 0.3)])
    assert list(gestor.rectangulos_cajas().values()) == [sin_copias] and len(gestor.copias_pantalla()[1]) == 0


def test_una_copia_con_malla_grande_cuenta_como_su_caja():
    malla = np.random.default_rng(1).uniform((0, 0, 0), (10, 20, 30), (3000, 3))
    liviana = mp._liviana(malla)
    assert len(liviana) == 36
    assert np.allclose(liviana.min(0), malla.min(0)) and np.allclose(liviana.max(0), malla.max(0))
    assert len(mp._liviana(malla[:300])) == 300


def test_sin_cambios_las_copias_no_se_vuelven_a_proyectar(app_qt):  # noqa: F811
    panel, visor, gestor, antes = _extruir()
    gestor.mostrar_previa([("tris", _sobre(gestor, antes), (1, 1, 1), 0.3)])
    assert gestor.copias_pantalla() is gestor.copias_pantalla()

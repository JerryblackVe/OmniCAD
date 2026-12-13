"""P-498 · Experimento sin tocar el SDK: ¿alcanza un plugin de cajas modulares (tipo Gridfinity) con lo que ya hay?
Ejemplo 21_encaje_prueba: una acción que dibuja la cuadrícula de celdas y una herramienta compuesta que levanta un pie
en cada celda. Medidas del pie: Gridfinity (MIT), solo dimensiones."""
import math
import time

import pytest
from test_sdk_ejemplos import _llamar, activar  # noqa: F401 (activar es el fixture)

from omnicad import api
from omnicad.nucleo import geometria as geo

TIPO = "plugin_encaje_prueba__pie_v1"
ACCION = "plugin_encaje_prueba__cuadricula"
CELDA, HOLGURA, RADIO, BASE, PARED, TOPE = 42.0, 0.25, 3.75, 0.8, 1.8, 2.15
ALTO = BASE + PARED + TOPE


def _area(w, r):
    """Área de un cuadrado de lado w con las cuatro esquinas de radio r."""
    return w * w - (4 - math.pi) * r * r


def _volumen_pie(holgura=HOLGURA, celda=CELDA, radio=RADIO):
    """Integra el área de cada tramo con Simpson (el área es cuadrática en z: exacto). Chaflán de 45°: el lado y el
    radio cambian 2 y 1 por cada mm de altura."""
    arriba = celda - 2 * holgura
    medio, abajo = arriba - 2 * TOPE, arriba - 2 * TOPE - 2 * BASE

    def tramo(h, w0, r0, w1, r1):
        mitad = _area((w0 + w1) / 2, (r0 + r1) / 2)
        return h / 6 * (_area(w0, r0) + 4 * mitad + _area(w1, r1))

    r_medio = radio - TOPE
    return (tramo(BASE, abajo, r_medio - BASE, medio, r_medio) + tramo(PARED, medio, r_medio, medio, r_medio)
            + tramo(TOPE, medio, r_medio, arriba, radio))


def _cuerpos(sesion):
    return list(sesion.doc.estado_final.cuerpos.values())


def _celda(sesion, x0=0, y0=0, lado=CELDA):
    _llamar(sesion, "create_sketch", plane="XY")
    _llamar(sesion, "draw_rectangle", x1=x0, y1=y0, x2=x0 + lado, y2=y0 + lado)


def test_un_pie_1x1_es_exacto(activar):  # noqa: F811
    activar("21_encaje_prueba")
    sesion = api.Sesion()
    _celda(sesion)
    _llamar(sesion, "run_operation", type=TIPO, params={"perfiles": [{"sketch": "Boceto1", "profile": 0}]})
    [pie] = _cuerpos(sesion)
    assert geo.es_valida(pie.forma) and geo.volumen(pie.forma) == pytest.approx(_volumen_pie(), rel=1e-6)
    (x0, y0, z0), (x1, y1, z1) = geo.caja_envolvente(pie.forma)
    assert [x1 - x0, y1 - y0, z1 - z0] == pytest.approx([41.5, 41.5, ALTO], abs=1e-6)
    assert [(x0 + x1) / 2, (y0 + y1) / 2, z0] == pytest.approx([21, 21, 0], abs=1e-6)


def test_la_cuadricula_6x5_da_30_perfiles_y_cada_celda_lleva_su_pie(activar):  # noqa: F811
    activar("21_encaje_prueba")
    sesion = api.Sesion()
    hecho = _llamar(sesion, ACCION, values={"columnas": 6, "filas": 5, "paso": "42 mm"})["result"]
    assert hecho["profiles"] == 30
    perfiles = _llamar(sesion, "get_sketch", sketch=hecho["sketch"])["profiles"]
    assert len(perfiles) == 30 and {round(p["area"], 3) for p in perfiles} == {CELDA ** 2}
    assert len({tuple(p["centroid"]) for p in perfiles}) == 30        # 30 celdas distintas, todas elegibles

    elegidas = [{"sketch": hecho["sketch"], "profile": i} for i in range(30)]
    t0 = time.perf_counter()
    _llamar(sesion, "run_operation", type=TIPO, params={"perfiles": elegidas})
    segundos = time.perf_counter() - t0
    pies = _cuerpos(sesion)
    assert len(pies) == 30 and all(geo.es_valida(p.forma) for p in pies)
    assert sum(geo.volumen(p.forma) for p in pies) == pytest.approx(30 * _volumen_pie(), rel=1e-6)
    assert segundos < 30, f"30 pies tardaron {segundos:.1f} s"
    _llamar(sesion, "undo")                                           # los 30 pies son UN paso de deshacer
    assert not _cuerpos(sesion)


def _base_con_hueco(sesion, holgura):
    """Placa de 54 mm con el hueco del pie sin holgura; encima, el pie con `holgura`. Devuelve (placa, pie)."""
    _llamar(sesion, "run_operation", type="primitiva", params={
        "forma": "caja", "caja_centrada": True, "x": "21 mm", "y": "21 mm", "z": "-1.25 mm", "ancho": "54 mm",
        "largo": "54 mm", "alto": "6 mm"})
    placa = _cuerpos(sesion)[0].id
    perfiles = [{"sketch": "Boceto1", "profile": 0}]
    _llamar(sesion, "run_operation", type=TIPO, params={"perfiles": perfiles, "holgura": "0 mm"})
    hueco = _cuerpos(sesion)[-1].id
    _llamar(sesion, "run_operation", type="combinar", params={"objetivo": placa, "herramientas": [hueco],
                                                              "operacion": "cortar"})
    # el pie apoya en el fondo del hueco (distancia 0 por cara): un vaciado debajo lo despega para medir solo el costado
    _llamar(sesion, "run_operation", type="primitiva", params={
        "forma": "caja", "caja_centrada": True, "x": "21 mm", "y": "21 mm", "z": "-0.5 mm", "ancho": "38 mm",
        "largo": "38 mm", "alto": "0.5 mm", "operacion": "cortar", "objetivo": placa})
    _llamar(sesion, "run_operation", type=TIPO, params={"perfiles": perfiles, "holgura": holgura})
    pie = _cuerpos(sesion)[-1].id
    assert {c.id for c in _cuerpos(sesion)} == {placa, pie}
    return placa, pie


def _holgura_medida(sesion, placa, pie):
    return _llamar(sesion, "measure_distance", a=pie, b=placa)["distance"]


def test_caja_y_base_encajan_sin_interferencia_y_con_holgura_medida(activar):  # noqa: F811
    activar("21_encaje_prueba")
    sesion = api.Sesion()
    _celda(sesion)
    _llamar(sesion, "create_parameter", name="holgura_pie", expression="0.25 mm")
    placa, pie = _base_con_hueco(sesion, "holgura_pie")
    seno = math.sin(math.radians(45))

    def comprobar(h):
        assert geo.volumen(sesion.doc.estado_final.cuerpos[pie].forma) == pytest.approx(_volumen_pie(h), rel=1e-6)
        choques = _llamar(sesion, "check_interference", bodies=[placa, pie])
        assert choques["checked"] == 2 and not choques["interference"] and not choques["pairs"]
        # el punto más cercano está en los chaflanes de 45°: la holgura horizontal h se mide h·sen 45° en perpendicular
        assert _holgura_medida(sesion, placa, pie) == pytest.approx(h * seno, abs=1e-3)

    comprobar(0.25)
    _llamar(sesion, "set_parameter", name="holgura_pie", expression="0.4 mm")     # repetir tras cambiar un parámetro
    comprobar(0.4)


def test_con_holgura_negativa_el_pie_choca(activar):  # noqa: F811
    """La comprobación de interferencia sirve de verdad: un pie más ancho que el hueco choca."""
    activar("21_encaje_prueba")
    sesion = api.Sesion()
    _celda(sesion)
    placa, pie = _base_con_hueco(sesion, "-0.2 mm")
    choques = _llamar(sesion, "check_interference", bodies=[placa, pie])
    assert choques["interference"] and choques["pairs"][0]["volume"] > 0


def test_las_30_celdas_se_eligen_en_la_tarjeta_como_en_la_vista(activar):  # noqa: F811
    """La tarjeta recibe lo que arma el visor al hacer clic (`hit_desde_ref`): una celda por clic, todas distintas."""
    from omnicad import sdk
    from omnicad.ui.comando import ContextoComando, hit_desde_ref
    from omnicad.ui.comandos.plugins import crear_comando

    activar("21_encaje_prueba")
    sesion = api.Sesion()
    hecho = _llamar(sesion, ACCION, values={"columnas": 6, "filas": 5, "paso": "42 mm"})["result"]
    todas = [{"sketch": hecho["sketch"], "profile": i} for i in range(30)]
    _llamar(sesion, "run_operation", type=TIPO, params={"perfiles": todas})
    refs = sesion.doc.operaciones[-1].p["perfiles"]
    _llamar(sesion, "undo")
    estado = sesion.doc.estado_final
    hits = [hit_desde_ref(r, estado) for r in refs]
    assert len(refs) == 30 and all(h["tipo"] == "perfil" and h["forma"] is not None for h in hits)
    assert {round(geo.area(h["forma"]), 3) for h in hits} == {CELDA ** 2}
    # una sola celda por clic: la tarjeta arma el paso con la que se eligió
    comando = crear_comando(TIPO, sdk.COMANDOS_VISUALES[TIPO])()
    op = comando.construir({"perfiles": hits[7:8], "holgura": 0.25, "radio": 3.75}, ContextoComando(sesion.doc))
    sesion.doc.agregar(op)
    [pie] = _cuerpos(sesion)
    assert geo.volumen(pie.forma) == pytest.approx(_volumen_pie(), rel=1e-6)


def test_en_la_ventana_un_clic_por_celda_elige_30_perfiles_y_la_previa_los_levanta(activar, monkeypatch):  # noqa: F811
    """Como un usuario: se dibuja la cuadrícula, se abre la tarjeta y se hace clic en el centro de cada celda del visor."""
    import os

    import numpy as np
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from omnicad import sdk
    from omnicad.ui.comando import ContextoComando, PanelComando
    from omnicad.ui.comandos.plugins import crear_comando
    from omnicad.ui.visor3d import Visor3D
    QApplication.instance() or QApplication([])
    activar("21_encaje_prueba")
    sesion = api.Sesion()
    _llamar(sesion, ACCION, values={"columnas": 6, "filas": 5, "paso": "42 mm"})
    ctx, visor = ContextoComando(sesion.doc), Visor3D()
    visor.resize(1000, 800)
    visor.set_modelo(ctx.estado)
    visor.encuadrar()
    panel = PanelComando(crear_comando(TIPO, sdk.COMANDOS_VISUALES[TIPO])(), ctx, visor)
    panel._t_previa.stop()
    panel.show()
    assert panel.activa.clave == "perfiles"
    for fila in range(5):
        for col in range(6):
            pos = visor.proyectar(np.array([(col + 0.5) * CELDA, (fila + 0.5) * CELDA, 0.0]))
            hit = visor.elegir_entidad(pos, visor.filtro)
            assert hit is not None and hit["ref"]["tipo"] == "perfil", (col, fila, hit)
            panel._elegida(hit)
    assert len(panel.valores["perfiles"]) == 30
    previas = []
    panel.previa.connect(previas.append)
    panel._previa_aislada = True
    panel._calcular_previa()
    assert panel._previa_ok, panel.mensaje.text()
    assert len(previas[-1].cuerpos) == 30
    panel.deleteLater()
    visor.deleteLater()


def test_empaquetado_pasa_la_revision(tmp_path):
    from test_sdk_ejemplos import EJEMPLOS
    sesion = api.Sesion()
    armado = _llamar(sesion, "pack_plugin", folder=str(EJEMPLOS / "21_encaje_prueba"), output=str(tmp_path))
    revision = _llamar(sesion, "check_plugin_package", path=armado["path"])
    assert revision["id"] == "encaje_prueba" and revision["valid"], revision


def test_rechazos_claros(activar):  # noqa: F811
    activar("21_encaje_prueba")
    sesion = api.Sesion()
    _llamar(sesion, "create_sketch", plane="XZ")                      # celda en una pared: el pie sube por Z
    _llamar(sesion, "draw_rectangle", x1=0, y1=0, x2=42, y2=42)
    vertical = api.llamar(sesion, "run_operation", {"type": TIPO, "params": {"perfiles": [{"sketch": "Boceto1", "profile": 0}]}})
    assert not vertical["ok"] and "piso" in vertical["mensaje"]
    sin_celdas = api.llamar(sesion, "run_operation", {"type": TIPO, "params": {"perfiles": []}})
    assert not sin_celdas["ok"] and not _cuerpos(sesion)

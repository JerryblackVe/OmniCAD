# -*- coding: utf-8 -*-
"""P-76 · F2 de `docs/plan_boceto_caras_curvas.md`: la interfaz del boceto sobre una cara curva. Tocar el costado de un cilindro
en «Crear boceto», ver el dibujo puesto sobre la pieza en vivo (azul lo que cabe, rojo lo que pasa de media vuelta o se sale),
y «Relieve» / «Grabado» al terminar. Eventos simulados al visor, nunca el cursor real."""
import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QToolButton  # noqa: E402

from omnicad import api  # noqa: E402
from omnicad.nucleo import geometria as geo  # noqa: E402
from omnicad.timeline.operaciones import OpExtrusion  # noqa: E402
from omnicad.ui.comando import hit_desde_ref  # noqa: E402


@pytest.fixture
def ventana(tmp_path):
    QApplication.instance() or QApplication([])
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1200, 800)
    v.show()
    v.nuevo()
    api.llamar(api.Sesion(v.doc), "create_cylinder", {"height": 60, "radius": 10})
    QTest.qWait(300)
    yield v
    for p in v._pestanas:
        p.doc.modificado = False
    v.close()
    v.deleteLater()
    QTest.qWait(10)


def _tocar(v, punto):
    """El hit que da un clic sobre `punto` (x, y, z) de la pieza, como lo vería el usuario."""
    v.visor.encuadrar()
    return v.visor.elegir(v.visor.proyectar(np.array(punto, float)))


def _costado(v):
    """Entra a «Crear boceto» y toca el costado del cilindro."""
    v.crear_boceto()
    hit = _tocar(v, [0, -10, 30])
    assert hit is not None and hit.get("ancla") is not None
    v._plano_elegido(hit)
    QTest.qWait(100)
    assert v.modo_boceto.activo
    return hit


def _largo(v, capa):
    return [len(p[1]) for p in v.visor._capas.get(capa, [])]


def test_al_elegir_plano_el_costado_del_cilindro_da_su_hoja(ventana):
    v = ventana
    v.crear_boceto()
    hit = _tocar(v, [0, -10, 30])
    assert hit["ref"] == "cara" and hit["cara_ref"] and hit["plano"] is not None
    assert np.allclose(hit["plano"].origen[:2], [0, -10], atol=0.05) and abs(hit["plano"].origen[2] - 30) < 0.5      # el clic cae en la malla, no en la cara exacta
    v.visor.set_modo(None)                               # fuera de «elegir plano» la cara curva sigue sin hoja
    assert v.visor.elegir(v.visor.proyectar(np.array([0, -10, 30.0])))["plano"] is None


def test_el_dibujo_se_pone_sobre_la_cara_en_vivo_y_lo_que_se_pasa_va_en_rojo(ventana):
    v = ventana
    _costado(v)
    mb, visor = v.modo_boceto, v.visor
    assert mb._mapa.tipo == "cilindro" and _largo(v, "hoja_cara")[0] > 0       # el borde de la cara, desenrollado
    mb.boceto.agregar_rectangulo((-10, -5), (10, 5))
    mb._cambio()
    azul, rojo = _largo(v, "envuelto")
    assert azul > 0 and rojo == 0
    pts = visor._capas["envuelto"][0][1]
    assert np.allclose(np.hypot(pts[:, 0], pts[:, 1]), 10, atol=1e-3)           # todo el dibujo vive sobre el cilindro R=10
    mb.boceto.agregar_rectangulo((20, -5), (40, 5))                              # pasa de media vuelta (31,4 mm)
    mb._cambio()
    assert _largo(v, "envuelto")[1] > 0
    mb.cancelar()
    assert "envuelto" not in visor._capas and "hoja_cara" not in visor._capas    # al salir no queda nada en la vista


def test_un_boceto_plano_no_pone_capas_de_cara_curva(ventana):
    v = ventana
    v.crear_boceto()
    v._plano_elegido({"ref": "XY", "plano": geo.Plano("XY"), "marco": None})
    v.modo_boceto.boceto.agregar_rectangulo((0, 0), (10, 10))
    v.modo_boceto._cambio()
    assert v.modo_boceto._mapa is None and "envuelto" not in v.visor._capas and "hoja_cara" not in v.visor._capas
    v.modo_boceto.cancelar()


def test_terminar_deja_el_dibujo_envuelto_y_la_tira_ofrece_relieve_y_grabado(ventana):
    v = ventana
    _costado(v)
    mb = v.modo_boceto
    mb.boceto.agregar_rectangulo((-10, -5), (10, 5))
    mb._cambio()
    mb.terminar()
    QTest.qWait(500)
    op = v.doc.operaciones[-1]
    assert op.p["plano"] == "cara" and len(op.p["ancla"]) == 2
    br = v.doc.estado_final.bocetos[op.id]
    assert br.envuelto and br.mapa.tipo == "cilindro"
    from omnicad.ui.visor3d import polilineas_boceto
    pts = np.vstack(polilineas_boceto(br))
    assert np.allclose(np.hypot(pts[:, 0], pts[:, 1]), 10, atol=1e-3)           # ya terminado, se ve sobre la cara
    hit = hit_desde_ref({"tipo": "perfil", "boceto": op.id, **OpExtrusion.referencia_perfil(br.perfiles[0])}, v.doc.estado_final)
    v._seleccionar([hit])
    assert v.tira.claves == ["relieve_envuelto", "grabado_envuelto"]
    assert [b.text() for b in v.tira.findChildren(QToolButton)] == ["Relieve", "Grabado"]
    assert all(b.toolTip() and not b.icon().isNull() for b in v.tira.findChildren(QToolButton))      # UX-12: globo e ícono (el del Repujado)
    antes = sum(c["volume"] for c in api.llamar(api.Sesion(v.doc), "get_scene_info", {})["result"]["bodies"])
    v.tira.findChildren(QToolButton)[0].click()                                  # Relieve
    QTest.qWait(200)
    assert type(v.panel.comando).__name__ == "Repujado" and v.panel.valores["tipo"] == "relieve" and v.panel.valores["envolver"]
    assert not v.panel.seccion.boton.isChecked()                                # B-1376: «Más opciones» abre cerrado
    v.panel.aceptar()
    QTest.qWait(800)
    despues = sum(c["volume"] for c in api.llamar(api.Sesion(v.doc), "get_scene_info", {})["result"]["bodies"])
    assert despues - antes == pytest.approx(200 * (1 + 1 / 20), abs=0.05)       # 20×10 envuelto, 1 mm de relieve sobre R=10


def test_editar_el_boceto_vuelve_a_poner_el_dibujo_sobre_la_cara(ventana):
    v = ventana
    _costado(v)
    v.modo_boceto.boceto.agregar_rectangulo((-10, -5), (10, 5))
    v.modo_boceto._cambio()
    v.modo_boceto.terminar()
    QTest.qWait(500)
    op = v.doc.operaciones[-1]
    v.editar_operacion(op.id)
    QTest.qWait(100)
    mb = v.modo_boceto
    assert mb.activo and mb._mapa is not None and _largo(v, "envuelto")[0] > 0 and _largo(v, "hoja_cara")[0] > 0
    mb.cancelar()


def test_la_cara_que_no_es_cilindro_ni_cono_no_da_hoja():
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeSphere

    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo.envolver import hoja_de_cara_curva
    assert hoja_de_cara_curva(geo.caras(BRepPrimAPI_MakeSphere(20).Shape())[0], [20, 0, 0]) == (None, None)    # F4 del plan


def _cara_cilindro():
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder

    from omnicad.nucleo import envolver
    cara = next(c for c in geo.caras(BRepPrimAPI_MakeCylinder(10, 60).Shape()) if geo.plano_de_cara(c) is None)
    return cara, envolver.hoja_de_cara(cara, envolver.ancla_de_cara(cara, [10, 0, 30]))


def test_una_recta_envuelta_sigue_el_arco_y_su_largo():
    from omnicad.nucleo.envolver import densificar
    _, mapa = _cara_cilindro()
    p = mapa.a_cara(densificar([[-10, 0], [10, 0]], 0.8))
    assert np.allclose(np.hypot(p[:, 0], p[:, 1]), 10, atol=1e-9) and len(p) > 20
    assert np.linalg.norm(np.diff(p, axis=0), axis=1).sum() == pytest.approx(20, abs=0.02)     # un arco de 20 mm, no una cuerda


def test_los_triangulos_de_un_perfil_quedan_sobre_la_cara_con_su_area():
    from omnicad.nucleo.envolver import envolver_triangulos
    _, mapa = _cara_cilindro()
    hoja = mapa.plano_hoja()
    esq = [hoja.a_3d(x, y) for x, y in ((-10, -5), (10, -5), (10, 5), (-10, 5))]
    t = envolver_triangulos(np.array([[esq[0], esq[1], esq[2]], [esq[0], esq[2], esq[3]]]), mapa)
    assert t.ndim == 3 and envolver_triangulos(t.reshape(-1, 3), mapa).ndim == 2           # conserva la forma de lo que recibe (GL pide plano)
    assert np.allclose(np.hypot(t[..., 0], t[..., 1]), 10.2, atol=1e-9)         # levantado 0,2 mm: no parpadea con la malla
    area = 0.5 * np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1).sum()
    assert area == pytest.approx(200 * 10.2 / 10, rel=0.005)                                    # 20 × 10 mm sobre la cara (R=10 + 0,2 de levante)


def test_el_borde_desenrollado_no_dibuja_la_costura():
    from omnicad.nucleo.envolver import borde_en_hoja
    cara, mapa = _cara_cilindro()
    tramos = borde_en_hoja(mapa, cara)
    todo = np.vstack(tramos)
    assert todo[:, 0].min() == pytest.approx(-mapa.limite_x, abs=0.5) and todo[:, 0].max() == pytest.approx(mapa.limite_x, abs=0.5)
    assert todo[:, 1].min() == pytest.approx(0 - 30, abs=0.05) and todo[:, 1].max() == pytest.approx(30, abs=0.05)
    assert all(np.ptp(t[:, 1]) < 1e-6 for t in tramos)                                          # solo las dos tapas, ninguna recta vertical


def test_redefinir_el_plano_de_un_boceto_a_una_cara_curva_lleva_su_ancla(ventana):
    v = ventana
    sk = api.llamar(api.Sesion(v.doc), "create_sketch", {"plane": "XY"})["result"]["sketch"]["id"]
    v._elegir_plano(f"redefinir:{sk}", "Seleccione el nuevo plano")
    v._plano_elegido(_tocar(v, [0, -10, 30]))
    QTest.qWait(300)
    op = v.doc.operacion(sk)
    assert op.p["plano"] == "cara" and len(op.p["ancla"]) == 2 and v.doc.estado_final.bocetos[sk].mapa is not None


def test_con_demasiadas_curvas_no_se_dibuja_la_previa_envuelta(ventana, monkeypatch):
    import omnicad.ui.modo_boceto as mod
    v = ventana
    _costado(v)
    mb = v.modo_boceto
    mb.boceto.agregar_rectangulo((-10, -5), (10, 5))
    mb._cambio()
    assert _largo(v, "envuelto")[0] > 0
    monkeypatch.setattr(mod, "TOPE_CURVAS_ENVUELTAS", 2)
    mb._cambio()
    assert "envuelto" not in v.visor._capas
    mb.cancelar()


def test_deshacer_y_medidas_enormes_siguen_la_previa_sin_romper(ventana):
    v = ventana
    _costado(v)
    mb, lz = v.modo_boceto, v.modo_boceto.lienzo
    assert lz.aplicar_cambio(lambda: lz.b.agregar_rectangulo((-10, -5), (10, 5)))
    assert _largo(v, "envuelto")[0] > 0
    lz.deshacer()                                                 # Ctrl+Z dentro del boceto
    assert _largo(v, "envuelto") == [0, 0]
    lz.rehacer()
    assert _largo(v, "envuelto")[0] > 0
    assert lz.aplicar_cambio(lambda: lz.b.agregar_rectangulo((-1e5, -1e5), (1e5, 1e5)))      # un cuadrado de 200 m
    azul, rojo = _largo(v, "envuelto")
    assert rojo > 0 and azul + rojo < 20000                       # el dibujo es finito: cada tramo se parte en 200 como mucho
    mb.cancelar()


def test_el_boceto_envuelto_viaja_del_calculo_aislado_con_su_mapa():
    """El cálculo en otro proceso devuelve el estado por un grafo JSON: el mapa (solo números) tiene que ir y volver."""
    from omnicad.timeline import calculo_aislado as ca
    s = api.Sesion()
    api.llamar(s, "create_cylinder", {"height": 60, "radius": 10})
    cara = api.llamar(s, "find_faces", {"selector": "%CYLINDER"})["result"]["faces"][0]["id"]
    sk = api.llamar(s, "create_sketch", {"plane": cara, "face_point": [10, 0, 30]})["result"]["sketch"]["id"]
    api.llamar(s, "draw_rectangle", {"sketch": sk, "center_x": 0, "center_y": 0, "width": 20, "height": 10})
    antes = s.doc.estado_final.bocetos[sk]
    despues = ca._decodificar(ca._codificar(s.doc.estado_final, transporte=False)).bocetos[sk]
    assert despues.envuelto == antes.envuelto and despues.mapa.tipo == "cilindro"
    p = np.array([[3.0, 2.0], [-7.5, -4.0]])
    assert np.allclose(despues.mapa.a_cara(p), antes.mapa.a_cara(p), atol=1e-12)
    assert despues.mapa.limite_x == pytest.approx(antes.mapa.limite_x)
    assert antes.caja_hoja is not None and tuple(despues.caja_hoja) == pytest.approx(antes.caja_hoja)       # B-1466: el relleno se recorta con ella


def _px_rojos(lz):
    """Cuántos píxeles del lienzo (la capa que va ENCIMA del visor) son del rojo de «fuera»."""
    img = lz.grab().toImage()
    return sum(1 for x in range(0, img.width(), 2) for y in range(0, img.height(), 2)
               if (c := img.pixelColor(x, y)).red() > 200 and c.green() < 90 and c.blue() < 90)


def test_b1377_el_circulo_que_se_sale_de_la_cara_se_pinta_rojo_en_el_lienzo(ventana):
    """El lienzo va encima del visor: la capa roja del visor quedaba tapada por el color de la curva (verde si está fija)."""
    v = ventana
    _costado(v)
    mb, lz = v.modo_boceto, v.modo_boceto.lienzo
    assert lz.mapa is not None and lz.caja_hoja is not None
    assert lz.aplicar_cambio(lambda: lz.b.agregar_circulo((0, 0), 2))               # cabe: nada en rojo
    assert lz._tramos_fuera() is None
    base = _px_rojos(lz)
    assert lz.aplicar_cambio(lambda: lz.b.agregar_circulo((0, 0), 40))              # Ø80 sobre un cilindro Ø20×60: se sale
    a, b = lz._tramos_fuera()
    assert len(a) > 0 and (np.abs(a[:, 1]) > 30 - 1e-3).any()               # hay tramos que pasan del borde (y = ±30 desde el clic)
    assert _px_rojos(lz) > base
    mb.cancelar()


def test_b1377_un_texto_que_se_sale_de_la_cara_tambien_va_en_rojo(ventana):
    v = ventana
    _costado(v)
    lz = v.modo_boceto.lienzo
    assert lz.aplicar_cambio(lambda: lz.b.agregar_texto((-5, 0), "OMNI", 4))         # cabe en la hoja
    assert lz._tramos_fuera() is None
    assert lz.aplicar_cambio(lambda: lz.b.agregar_texto((-5, 28), "OMNI", 12))       # sube más allá de y = 30
    a, _ = lz._tramos_fuera()
    assert len(a) > 0 and a[:, 1].max() > 30
    v.modo_boceto.cancelar()


def test_b1377_la_previa_del_circulo_con_el_mouse_va_en_rojo_fuera_de_la_cara_y_avisa(ventana):
    """La previa que sigue al mouse (circulo ya con su centro) se pinta en rojo donde sale de la cara, y el aviso sale una sola vez."""
    v = ventana
    _costado(v)
    lz = v.modo_boceto.lienzo
    avisos = []
    lz.mensaje.connect(lambda t: avisos.append(t) if "rojo" in t else None)
    lz.set_herramienta("circulo")
    lz.clics = [(None, (0.0, 0.0))]
    lz.cursor = (2.0, 0.0)                                  # r = 2: cabe
    lz.update()
    base = _px_rojos(lz)
    assert not avisos
    lz.cursor = (40.0, 0.0)                                 # r = 40 sobre un cilindro Ø20×60: se sale
    lz.update()
    assert _px_rojos(lz) > base
    assert len(avisos) == 1 and "rojo" in avisos[0]
    lz.cursor = (41.0, 0.0)
    _px_rojos(lz)
    assert len(avisos) == 1                                 # sigue afuera: no se repite
    v.modo_boceto.cancelar()


def test_el_relleno_sigue_a_la_cara_aunque_la_hoja_quede_en_el_mismo_plano():
    """El cilindro crece sin mover la generatriz tocada: la hoja no se mueve, `detectar` devuelve los mismos perfiles y el
    relleno no puede salir de la caché hecha para el radio anterior."""
    from omnicad.ui.visor3d import tris_perfil_terminado

    s = api.Sesion()

    def ok(herramienta, **argumentos):
        r = api.llamar(s, herramienta, argumentos)
        assert r["ok"], r
        return r["result"]

    ok("create_cylinder", radius=10, height=60)
    cilindro = s.doc.operaciones[-1].id
    cara = ok("find_faces", selector="%CYLINDER")["faces"][0]["id"]
    boceto = ok("create_sketch", plane=cara, face_point=[10, 0, 30])["sketch"]["id"]
    ok("draw_rectangle", sketch=boceto, center_x=0, center_y=0, width=6, height=6)

    def radio(eje_x):
        t = np.concatenate([np.ravel(x) for x in tris_perfil_terminado(s.doc.estado_final.bocetos[boceto])]).reshape(-1, 3)
        return np.hypot(t[:, 0] - eje_x, t[:, 1]).max()

    antes = s.doc.estado_final.bocetos[boceto]
    assert radio(0) == pytest.approx(10.2, rel=1e-3)
    ok("edit_feature", feature=cilindro, params={"radio": "15 mm", "x": "-5"})
    assert s.doc.estado_final.bocetos[boceto].perfiles[0] is antes.perfiles[0]      # el caso: mismo perfil, otra cara
    assert radio(-5) == pytest.approx(15.3, rel=1e-3)


def test_b1423_el_relleno_del_boceto_va_sobre_la_cara_y_no_flota_fuera_de_la_pieza(ventana):
    """El relleno en vivo era plano en la hoja tangente: un círculo de r=40 dejaba un disco detrás del cilindro y un texto que
    se sale, letras flotando. Ahora se pone sobre la cara (R=10 + 0,2) y lo que cae fuera de la cara no se pinta."""
    v = ventana
    _costado(v)
    mb, lz = v.modo_boceto, v.modo_boceto.lienzo

    def relleno():
        mb._actualizar_perfiles()
        QTest.qWait(50)
        t = np.asarray(v.visor._perfiles, float).reshape(-1, 3)
        return t, np.hypot(t[:, 0], t[:, 1])

    try:
        assert lz.aplicar_cambio(lambda: lz.b.agregar_circulo((0, 0), 5))              # cabe: todo sobre la cara
        t, r = relleno()
        assert len(t) and np.allclose(r, 10.2, atol=1e-6), (len(t), r.min() if len(r) else None, r.max() if len(r) else None)
        assert t[:, 2].min() >= 0 and t[:, 2].max() <= 60
        assert lz.aplicar_cambio(lambda: lz.b.agregar_circulo((0, 0), 40))             # se sale: nada flota fuera de la pieza
        t, r = relleno()
        assert len(t) and np.allclose(r, 10.2, atol=1e-6) and t[:, 2].min() >= -1e-6 and t[:, 2].max() <= 60 + 1e-6
    finally:
        mb.cancelar()                                                                  # sin esto un fallo deja el boceto abierto y el cierre se cuelga


def _fan_del_circulo(mapa, radio, n=96):
    """Triángulos (en 3D, sobre la hoja) de un círculo de `radio` mm centrado en la hoja: abanico de `n` lados."""
    hoja = mapa.plano_hoja()
    ang = np.linspace(0, 2 * np.pi, n + 1)
    c = hoja.a_3d(0, 0)
    pts = [hoja.a_3d(radio * np.cos(a), radio * np.sin(a)) for a in ang]
    return np.array([[c, pts[i], pts[i + 1]] for i in range(n)])


@pytest.mark.parametrize("radio", [40.0, 1000.0, 100000.0])
def test_b1463_un_circulo_mucho_mas_grande_que_la_cara_la_rellena_entera(radio):
    """Sin recortar antes de partir, 6 vueltas no bastan para un triángulo de metros: a 1 m faltaba el 15 % y a 100 m no se veía nada."""
    from omnicad.nucleo.envolver import caja_de_hoja, envolver_triangulos
    cara, mapa = _cara_cilindro()
    caja = caja_de_hoja(mapa, cara)
    t = envolver_triangulos(_fan_del_circulo(mapa, radio), mapa, caja=caja)
    area = 0.5 * np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1).sum()
    esperada = 2 * np.pi * 10.2 * 60                                  # la cara entera, levantada 0,2 mm
    assert area == pytest.approx(esperada, rel=0.02 if radio > 40 else 0.5)
    if radio > 40:
        assert area > 0.98 * esperada
    assert np.allclose(np.hypot(t[..., 0], t[..., 1]), 10.2, atol=1e-6)
    assert t[..., 2].min() >= -1e-6 and t[..., 2].max() <= 60 + 1e-6


def test_b1466_el_relleno_del_boceto_terminado_no_flota_fuera_de_la_cara():
    """Con el boceto ya terminado el relleno no llevaba la caja de la hoja: un círculo r=40 en un cilindro Ø20×60 flotaba arriba y abajo."""
    from omnicad.ui.visor3d import tris_perfil_terminado
    s = api.Sesion()
    api.llamar(s, "create_cylinder", {"height": 60, "radius": 10})
    cara = api.llamar(s, "find_faces", {"selector": "%CYLINDER"})["result"]["faces"][0]["id"]
    sk = api.llamar(s, "create_sketch", {"plane": cara, "face_point": [10, 0, 30]})["result"]["sketch"]["id"]
    r = api.llamar(s, "draw_circle", {"sketch": sk, "center_x": 0, "center_y": 0, "radius": 40})
    assert r["ok"], r
    br = s.doc.estado_final.bocetos[sk]
    assert br.caja_hoja is not None and br.caja_hoja[3] - br.caja_hoja[2] == pytest.approx(60, abs=1e-6)
    t = np.concatenate([np.asarray(x, float).reshape(-1, 3) for x in tris_perfil_terminado(br)])
    assert len(t) and np.allclose(np.hypot(t[:, 0], t[:, 1]), 10.2, atol=1e-6)
    assert t[:, 2].min() >= -1e-6 and t[:, 2].max() <= 60 + 1e-6

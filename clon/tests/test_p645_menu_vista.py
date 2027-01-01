# -*- coding: utf-8 -*-
"""P-645: los tres botones al lado del cubo («Ver adentro», «Separar», «Solo esto») cambian solo la vista."""
import time

import numpy as np
import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QToolButton

from omnicad import api
from omnicad.nucleo.animacion import separar_piezas
from omnicad.timeline.documento import Documento
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def app_qt():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ventana(app_qt, tmp_path):
    v = VentanaPrincipal(Documento(), prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1100, 750)
    v.show()
    app_qt.processEvents()
    yield v
    v.doc.modificado = False
    v.close()


def _caja(x, y, z, a=10.0, b=10.0, h=10.0):
    v = np.array([(x + i * a, y + j * b, z + k * h) for i in (0, 1) for j in (0, 1) for k in (0, 1)], float)
    c = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4),
         (1, 5, 7), (1, 7, 3)]
    return v, np.array(c)


def test_separar_la_tapa_sale_para_arriba_y_la_base_no_se_mueve():
    base, tapa = _caja(0, 0, 0, 40, 40, 20), _caja(0, 0, 20, 40, 40, 2)
    quieta, sube = separar_piezas([base, tapa])
    diagonal = np.linalg.norm([40, 40, 22])
    assert np.allclose(quieta, 0)
    assert sube[2] == pytest.approx(0.08 * diagonal, abs=0.01) and np.allclose(sube[:2], 0)


def test_separar_una_sola_no_se_mueve_y_con_muchas_se_alejan_del_centro():
    assert np.allclose(separar_piezas([_caja(0, 0, 0)])[0], 0)
    muchas = [_caja(20 * i, 20 * j, 0) for i in range(20) for j in range(10)]
    t = time.perf_counter()
    corridas = separar_piezas(muchas)
    assert time.perf_counter() - t < 1.0
    centros = np.array([v.mean(0) for v, _c in muchas])
    radial = centros - centros.mean(0)
    assert all(float(c @ r) > 0 for c, r in zip(corridas, radial, strict=True))


def _armar(ventana):
    s = api.Sesion(ventana.doc)
    for x in (0, 30):
        assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 10, "x": x,
                                            "operation": "new_body"})["ok"]
    ventana._actualizar()
    ventana.visor.encuadrar()
    return list(ventana.doc.estado_final.cuerpos)


def _boton(ventana, clave):
    return next(b for b in ventana.menu_vista.barra.findChildren(QToolButton)
                if b.defaultAction() is ventana.acciones[clave])


def _clic(app, w):
    QTest.mouseClick(w, Qt.LeftButton)
    app.processEvents()


def _huella(ventana):
    d = ventana.doc
    return (d.modificado, d.a_dict(), d.pila_deshacer_largo() if hasattr(d, "pila_deshacer_largo") else len(d.operaciones),
            d.puede_deshacer(), sorted(ventana.ocultos))


def test_sin_piezas_los_tres_en_gris_con_motivo(ventana, app_qt):
    app_qt.processEvents()
    for clave in ("ver_adentro", "separar_vista", "solo_esto"):
        a = ventana.acciones[clave]
        assert not a.isEnabled() and a.toolTip().startswith("No disponible:")


def test_los_tres_cambian_solo_la_vista(ventana, app_qt):
    a, b = _armar(ventana)
    ventana.doc.modificado = False
    antes, m = _huella(ventana), ventana.menu_vista
    assert not ventana.acciones["solo_esto"].isEnabled()

    _clic(app_qt, _boton(ventana, "ver_adentro"))
    assert m.modo == "adentro" and len(ventana.visor.cortes) == 1 and m.tarjeta.isVisible()
    assert _huella(ventana) == antes and not ventana.doc.analisis
    _clic(app_qt, m.chips["XY"])
    assert np.allclose(ventana.visor.cortes[0][0], (0, 0, 1))

    _clic(app_qt, _boton(ventana, "separar_vista"))       # prender otro apaga el anterior
    assert m.modo == "separar" and not ventana.visor.cortes and ventana.visor.transformaciones
    corrido = max(np.linalg.norm(t[:3, 3]) for t in ventana.visor.transformaciones.values())
    assert corrido > 1
    m.cuanto.setValue(0)
    assert max(np.linalg.norm(t[:3, 3]) for t in ventana.visor.transformaciones.values()) == 0
    assert _huella(ventana) == antes

    QTest.keyClick(ventana.visor, Qt.Key_Escape)
    app_qt.processEvents()
    assert m.modo is None and not ventana.visor.transformaciones and not ventana.visor.separado
    assert not m.tarjeta.isVisible()

    ventana.seleccionar_cuerpos([a])
    app_qt.processEvents()
    _clic(app_qt, _boton(ventana, "solo_esto"))
    assert [x["id"] for x in ventana.visor._mallas] == [a] and "solo la pieza" in m.texto.text()
    assert _huella(ventana) == antes
    _clic(app_qt, _boton(ventana, "solo_esto"))            # otro clic apaga
    assert [x["id"] for x in ventana.visor._mallas] == [a, b]
    assert _huella(ventana) == antes


def test_solo_esto_devuelve_la_visibilidad_de_antes(ventana, app_qt):
    a, b = _armar(ventana)
    s = api.Sesion(ventana.doc)
    assert api.llamar(s, "create_box", {"length": 5, "width": 5, "height": 5, "x": 70, "operation": "new_body"})["ok"]
    ventana._actualizar()
    c = list(ventana.doc.estado_final.cuerpos)[-1]
    ventana._ojo(c)
    ventana.seleccionar_cuerpos([b])
    app_qt.processEvents()
    ventana.menu_vista.poner("solo")
    assert [x["id"] for x in ventana.visor._mallas] == [b]
    ventana.menu_vista.salir()
    assert [x["id"] for x in ventana.visor._mallas] == [a, b] and ventana.ocultos == {c}


def test_clic_con_las_piezas_separadas_elige_la_pieza_donde_se_ve(ventana, app_qt):
    a, b = _armar(ventana)
    ventana.menu_vista.poner("separar")
    ventana.visor.vista("arriba") if hasattr(ventana.visor, "vista") else None
    ventana.visor.terminar_animacion()
    app_qt.processEvents()
    movida = max(ventana.visor.transformaciones, key=lambda k: np.linalg.norm(ventana.visor.transformaciones[k][:3, 3]))
    v = ventana.visor.triangulos_cuerpo(movida)
    centro = (v.min(0) + v.max(0)) / 2 + ventana.visor.transformaciones[movida][:3, 3]
    p = ventana.visor.proyectar(centro)
    hit = ventana.visor.elegir_entidad(p)
    assert hit is not None and hit["tipo"] == "cuerpo" and hit["cuerpo"] == movida
    QTest.mouseClick(ventana.visor, Qt.LeftButton, Qt.NoModifier, QPoint(round(p.x()), round(p.y())))
    app_qt.processEvents()
    assert ventana.menu_vista.elegidas() == {movida} and ventana.menu_vista.modo == "separar"


@pytest.mark.parametrize("accion", ["comando", "deshacer", "pestana", "boceto"])
def test_nunca_queda_pegado(ventana, app_qt, accion):
    _armar(ventana)
    for modo in ("adentro", "separar"):
        ventana.menu_vista.poner(modo)
        assert ventana.menu_vista.modo == modo
        if accion == "comando":
            ventana.acciones["extruir"].trigger()
        elif accion == "deshacer":
            ventana.acciones["deshacer"].trigger()
        elif accion == "pestana":
            ventana.acciones["nuevo"].trigger()
        else:
            ventana.crear_boceto()
        app_qt.processEvents()
        v = ventana.visor
        assert ventana.menu_vista.modo is None and not v.transformaciones and not v.cortes and not v.separado
        if accion == "comando":
            assert not ventana.acciones["separar_vista"].isEnabled()
            ventana.panel.cancelar()
        elif accion == "deshacer":
            ventana.acciones["rehacer"].trigger()
        elif accion == "boceto":
            assert not ventana.menu_vista.barra.isVisible()
            ventana._esc_eleccion()
        else:
            ventana.cambiar_pestana(0)
        app_qt.processEvents()


def test_guardar_y_exportar_con_separar_sale_la_pieza_entera(ventana, app_qt, tmp_path):
    _armar(ventana)
    ventana.menu_vista.poner("separar")
    assert ventana._guardar_en(str(tmp_path / "a.omnicad"))
    assert ventana.menu_vista.modo == "separar" and ventana.visor.transformaciones and not ventana.doc.modificado
    s = api.Sesion(ventana.doc)
    r = api.llamar(s, "export", {"path": str(tmp_path / "a.stl")})
    assert r["ok"], r
    import struct
    crudo = (tmp_path / "a.stl").read_bytes()
    n = struct.unpack_from("<I", crudo, 80)[0]
    assert n * 50 + 84 == len(crudo)
    xs = [struct.unpack_from("<f", crudo, 84 + 50 * t + 12 + 12 * k)[0] for t in range(n) for k in range(3)]
    assert max(xs) - min(xs) == pytest.approx(50, abs=0.1)          # las dos cajas en su lugar


def test_mallas_copias_de_un_componente_y_cuatro_vistas(ventana, app_qt, tmp_path):
    s = api.Sesion(ventana.doc)
    assert api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10})["ok"]
    assert api.llamar(s, "export", {"path": str(tmp_path / "m.stl")})["ok"]
    assert api.llamar(s, "insert_file", {"path": str(tmp_path / "m.stl")})["ok"]
    primero = list(ventana.doc.estado_final.cuerpos)[0]
    assert api.llamar(s, "rectangular_pattern", {"bodies": [primero], "x_count": 3, "x_spacing": 30})["ok"]
    ventana._actualizar()
    ventana.acciones["vistas_multiples"].trigger() if "vistas_multiples" in ventana.acciones else (
        ventana.area.set_vistas_multiples(True, ventana._preparar_vista), ventana._refrescar_visibilidad())
    app_qt.processEvents()
    m, visores = ventana.menu_vista, ventana.area.visores
    assert len(visores) == 4 and {c.tipo for c in ventana.doc.estado_final.cuerpos.values()} == {"solido", "malla"}
    m.poner("separar")
    assert len(m._corridas) == 4 and all(x.transformaciones.keys() == m._corridas.keys() for x in visores)
    m.poner("adentro")
    assert all(len(x.cortes) == 1 and not x.transformaciones for x in visores)
    m.correr_corte(4)                                      # P-651: el corte se corre en las cuatro
    assert all(np.allclose(x.cortes[0][1], visores[0].cortes[0][1]) and x._capas.get("analisis") for x in visores)
    m.salir()
    assert not any(x.cortes or x.transformaciones for x in visores)


def test_no_se_encima_en_ventana_chica(ventana, app_qt):
    a, _b = _armar(ventana)
    ventana.resize(1024, 700)
    ventana.seleccionar_cuerpos([a])
    ventana.menu_vista.poner("adentro")
    app_qt.processEvents()
    m, area = ventana.menu_vista, ventana.area
    for w in (m.barra, m.tarjeta):
        assert w.isVisible() and area.rect().contains(w.geometry())
        for otro in (area.viewcube, area.barra, *area.arriba_izq):
            assert not (otro.isVisible() and w.geometry().intersects(otro.geometry())), otro
    assert not m.barra.geometry().intersects(m.tarjeta.geometry())


def test_la_herramienta_separa_sin_tocar_el_modelo():
    s = api.Sesion()
    for x in (0, 30):
        api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 10, "x": x, "operation": "new_body"})
    antes = s.doc.a_dict()
    r = api.llamar(s, "get_separated_image", {"width": 64, "height": 48})
    assert r["ok"], r
    assert len(r["result"]["bodies"]) == 2 and max(np.linalg.norm(v) for v in r["result"]["offsets"].values()) > 1
    assert s.doc.a_dict() == antes
    assert not api.llamar(s, "get_separated_image", {"amount": 2})["ok"]


def _x_corte(ventana):
    n, o = ventana.visor.cortes[0]
    return float(np.dot(n, o))


def test_ver_adentro_se_corre_con_la_flecha_la_barra_y_la_medida(ventana, app_qt):
    """P-651 (Gerardo: «debería haber un manejador para correr la sección»)."""
    _armar(ventana)                          # en X va de -10 a 40; el corte de costado nace en 15
    ventana.doc.modificado = False
    antes, m = _huella(ventana), ventana.menu_vista
    m.poner("adentro")
    _clic(app_qt, m.chips["YZ"])
    assert _x_corte(ventana) == pytest.approx(15) and m.medida.text() == "25 mm"
    flecha = m.asa.manips[0]
    (a, b), _ok = m.asa.pantalla(flecha.puntos(m.asa))
    medio, paso = (a + b) / 2, (b - a) / np.linalg.norm(b - a) * 40
    p, q = QPoint(*map(round, medio)), QPoint(*map(round, medio + paso))
    QTest.mousePress(ventana.visor, Qt.LeftButton, Qt.NoModifier, p)
    QTest.mouseMove(ventana.visor, q)
    QTest.mouseRelease(ventana.visor, Qt.LeftButton, Qt.NoModifier, q)
    app_qt.processEvents()
    assert _x_corte(ventana) > 16 and m.corrido == pytest.approx(_x_corte(ventana) + 10)
    assert m.asa.arrastrando is False and not m.medida.hasFocus()
    m.donde.setValue(0)
    assert _x_corte(ventana) == pytest.approx(-9.9)
    for texto, x in (("2 cm", 10), ("900", 39.9), ("-5", -9.9), ("cualquiera", -9.9), ("", -9.9)):
        m.medida.setText(texto)
        m.medida.editingFinished.emit()
        assert _x_corte(ventana) == pytest.approx(x), texto
    assert _huella(ventana) == antes and not ventana.doc.analisis
    with m.sin_vista():
        assert m.asa is None and not ventana.visor.cortes
    assert _x_corte(ventana) == pytest.approx(-9.9)
    _clic(app_qt, m.chips["XY"])             # otro lado: al medio de nuevo
    assert m.corrido == pytest.approx(5)
    m.salir()
    assert m.asa is None and not ventana.visor._capas.get("manipuladores")


def test_la_flecha_del_corte_no_gira_con_la_vista_y_de_frente_se_arrastra(ventana, app_qt):
    """P-653 (video de Gerardo: «¿no debería quedarse en su posición?»)."""
    _armar(ventana)
    m, visor = ventana.menu_vista, ventana.visor
    m.poner("adentro")
    flecha = m.asa.manips[0]
    for rumbo in (-90.0, -88.0, -80.0, -45.0, 30.0, 90.0):         # -90: justo de frente
        visor._fijar_direccion(rumbo, 0.0)
        cola, punta = flecha.puntos(m.asa)
        assert np.allclose((punta - cola) / np.linalg.norm(punta - cola), m.tramo.normal), rumbo
        assert np.allclose(cola, m.tramo.inicio + m.tramo.normal * m.corrido), rumbo
    visor._fijar_direccion(-90.0, 0.0)
    app_qt.processEvents()
    (cola, _punta), _ok = m.asa.pantalla(flecha.puntos(m.asa))
    p, antes = QPoint(*map(round, cola)), m.corrido
    QTest.mousePress(visor, Qt.LeftButton, Qt.NoModifier, p)
    QTest.mouseMove(visor, p + QPoint(20, -20))
    QTest.mouseRelease(visor, Qt.LeftButton, Qt.NoModifier, p + QPoint(20, -20))
    assert abs(m.corrido - antes) > 0.5 and np.isfinite(m.corrido)


def test_ver_adentro_se_invierte_sin_mover_el_corte(ventana, app_qt):
    """P-651 (Gerardo: «agrega también inversión en la vista de sección»)."""
    _armar(ventana)
    ventana.doc.modificado = False
    antes, m = _huella(ventana), ventana.menu_vista
    m.poner("adentro")
    m.cortar_desde("YZ")
    m.correr_corte(30)
    (n, o), = ventana.visor.cortes
    _clic(app_qt, m.b_invertir)
    (n2, o2), = ventana.visor.cortes
    assert np.allclose(n2, -n) and np.allclose(o2, o) and m.b_invertir.isChecked()
    m._costo_tapa = 1.0                      # pieza pesada: al correrlo sigue invertido
    m.correr_corte(35)
    assert np.allclose(ventana.visor.cortes[0][0], -n)
    m._cortar()
    assert np.allclose(ventana.visor.cortes[0][0], -n) and _huella(ventana) == antes
    m.salir()
    m.poner("adentro")                       # al volver a entrar arranca derecho
    assert not m.invertido and not m.b_invertir.isChecked() and np.allclose(ventana.visor.cortes[0][0], n)


def test_correr_el_corte_de_una_pieza_pesada_no_espera_la_cara(ventana, app_qt):
    _armar(ventana)
    m = ventana.menu_vista
    m.poner("adentro")
    m._costo_tapa = 1.0
    m.correr_corte(3)
    assert ventana.visor._capas.get("analisis") is None and m._tapa.isActive()
    x = _x_corte(ventana)
    QTest.qWait(250)
    assert ventana.visor._capas.get("analisis") and _x_corte(ventana) == pytest.approx(x)


def test_p659_la_solapa_repliega_la_barra_sin_apagar_la_herramienta(ventana, app_qt):
    _armar(ventana)
    m, area = ventana.menu_vista, ventana.area
    assert m.barra.isVisible() and m.solapa.isVisible() and m.solapa.text() == "Explorar ▲"
    assert not m.solapa.geometry().intersects(m.barra.geometry())
    m.poner("adentro")
    app_qt.processEvents()
    assert not m.tarjeta.geometry().intersects(m.solapa.geometry())
    _clic(app_qt, m.solapa)
    assert ventana.prefs["vista/barra_explorar_abierta"] is False
    assert not m.barra.isVisible() and m.solapa.isVisible() and "▼" in m.solapa.text()
    assert m.modo == "adentro" and m.tarjeta.isVisible()                       # se sigue pudiendo salir
    for w in (m.tarjeta, area.viewcube):
        assert not m.solapa.geometry().intersects(w.geometry())
    m.salir()
    _clic(app_qt, m.solapa)
    assert ventana.prefs["vista/barra_explorar_abierta"] is True and m.barra.isVisible()


@pytest.mark.parametrize("salida", ["mover_copiar", "patron_circular_3d", "esc"])
def test_al_apagar_separar_no_queda_el_resalte_en_el_lugar_separado(ventana, app_qt, salida):
    """F5 de la auditoría de Mover: la pieza elegida con «Separar» no deja una copia azul donde se veía."""
    _armar(ventana)
    ventana.menu_vista.poner("separar")
    ventana.visor.terminar_animacion()
    movida = max(ventana.visor.transformaciones, key=lambda k: np.linalg.norm(ventana.visor.transformaciones[k][:3, 3]))
    v = ventana.visor.triangulos_cuerpo(movida)
    p = ventana.visor.proyectar((v.min(0) + v.max(0)) / 2 + ventana.visor.transformaciones[movida][:3, 3])
    QTest.mouseClick(ventana.visor, Qt.LeftButton, Qt.NoModifier, QPoint(round(p.x()), round(p.y())))
    app_qt.processEvents()
    assert ventana.menu_vista.elegidas() == {movida}
    if salida == "esc":
        ventana.menu_vista.salir()
        capa = "preseleccion"
    else:
        assert ventana.ejecutar_comando(CATALOGO[salida]()) is not None
        capa = "seleccion"
    app_qt.processEvents()
    puntos = np.concatenate([np.asarray(x[1]).reshape(-1, 3) for x in ventana.visor._capas[capa]])
    # el resalte (relleno o contorno), donde está la pieza de verdad
    assert puntos.min(0) == pytest.approx(v.min(0), abs=0.01) and puntos.max(0) == pytest.approx(v.max(0), abs=0.01)


def test_con_separar_el_resalte_bajo_el_cursor_sigue_donde_se_ve(ventana, app_qt):
    _armar(ventana)
    ventana.menu_vista.poner("separar")
    ventana.visor.terminar_animacion()
    movida = max(ventana.visor.transformaciones, key=lambda k: np.linalg.norm(ventana.visor.transformaciones[k][:3, 3]))
    v = ventana.visor.triangulos_cuerpo(movida)
    d = ventana.visor.transformaciones[movida][:3, 3]
    p = ventana.visor.proyectar((v.min(0) + v.max(0)) / 2 + d)
    QTest.mouseMove(ventana.visor, QPoint(round(p.x()), round(p.y())))
    app_qt.processEvents()
    assert ventana.visor._hover_ent["cuerpo"] == movida
    assert ventana.visor._prims_hover()[0][1].min(0) == pytest.approx(v.min(0) + d, abs=0.01)

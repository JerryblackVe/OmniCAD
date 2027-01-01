# -*- coding: utf-8 -*-
# ruff: noqa: F811  (el arnés `abrir` se importa de test_mover_facil y pytest lo pide por nombre)
"""Lo que encontró en «Mover fácil» la prueba con mouse real en Windows (F1–F10 y detalles), con eventos simulados."""
import time

import numpy as np
import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QPolygonF
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import aislado
from omnicad.nucleo import mover_facil as mf
from omnicad.ui import temas
from omnicad.ui.comandos import CATALOGO
from test_mover_facil import (BASE, PIEZA, _arrastrar, _arrastrar_pieza, _asa, _boton, _ctrl_z, _encima_de, _escribir_en_tarjeta, _iso,  # noqa: F401
                              _pasar, _rect_pieza, _tocar, _toque, abrir)


def _recien_abierto(v):
    """Como un documento recién abierto: sin nada que deshacer, Deshacer apagado."""
    v.doc._deshacer.clear()
    v._actualizar_deshacer()
    assert not v.acciones["deshacer"].isEnabled()


@pytest.mark.parametrize("gesto", ["arrastre", "flecha"])
def test_f1_ctrl_z_en_un_documento_recien_abierto(abrir, gesto):
    v, p, c = abrir()
    _iso(v)
    _recien_abierto(v)
    c.elegir(PIEZA)
    if gesto == "arrastre":
        _arrastrar_pieza(v, c, 10, 25)
    else:
        _asa(v, c, "flecha", mm=10)
    assert c.movida() and v.acciones["deshacer"].isEnabled()
    _ctrl_z(v)
    assert v.panel is p and not c.movida()
    assert not v.acciones["deshacer"].isEnabled()                 # sin más gestos: como estaba
    _arrastrar_pieza(v, c, 10, 25)
    p.cancelar()
    QApplication.processEvents()
    assert not v.acciones["deshacer"].isEnabled()


@pytest.mark.parametrize("escrito", ["", "hola", "99"])
def test_f2_esc_en_el_numero_no_cancela(abrir, escrito):
    v, p, c = abrir()
    c.elegir(PIEZA)
    _arrastrar_pieza(v, c, 10, 25)
    antes = c.pos.copy()
    v.visor.setFocus()
    QTest.keyClick(v.visor, Qt.Key_1, Qt.NoModifier)
    caja = c.caja_medida
    caja.setText(escrito)
    caja.setModified(True)
    if escrito != "99":
        QTest.keyClick(caja, Qt.Key_Return)
    QTest.keyClick(caja, Qt.Key_Escape)
    QApplication.processEvents()
    assert v.panel is p and np.allclose(c.pos, antes)
    assert not caja.hasFocus() and not caja.isModified() and not caja.styleSheet() and not c.cartel


@pytest.mark.parametrize("tocada", [False, True])
def test_f3_un_toque_en_tu_pieza_cambia_tu_parte(abrir, tocada):
    v, _p, c = abrir()
    _iso(v)
    c.elegir(PIEZA)
    if tocada:
        _tocar(v, (83, 3, 15))
        c.juntar()
    else:
        c.juntar()
        _tocar(v, (83, 3, 15))
    primera = c.juntando["a"]
    for punto in ((85, -10, 6), (70, -10, 15), (83, 3, 15)):       # un lado, una esquina y otra vez el de arriba
        _pasar(v, punto)
        assert c.previa is None
        _tocar(v, punto)
        assert c.juntando is not None and np.allclose(c.pos, 0), c.cartel
        assert "cama" not in c.cartel and [t for t, _d in c.carteles if t.startswith("2 de 2")]
    assert np.allclose(c.juntando["a"]["p"], primera["p"])


def _gestos_de_la_barra(v, c):
    c.girar(90)
    QApplication.processEvents()
    _arrastrar_pieza(v, c, 5, 5)


def test_f4_la_barra_se_queda_donde_esta(abrir):
    v, _p, c = abrir()
    c.elegir(PIEZA)
    abajo = c.barra.pos()
    ppm, alto = v.visor.px_por_mm(), v.visor.height()
    c.escribir(np.array([-45.0, -(abajo.y() - alto / 2) / ppm - 10, 0, 0, 0, 0]))      # la pieza, donde está la barra
    QApplication.processEvents()
    arriba = c.barra.pos()
    assert arriba.y() < abajo.y()
    c.escribir(np.zeros(6))                   # ya no tapa: se queda arriba, no vuelve
    _gestos_de_la_barra(v, c)
    c.elegir(BASE)
    assert c.barra.pos().y() == arriba.y()
    v.visor.objetivo = np.array([35.0, 5.0, 0.0])
    v.visor.camara_cambiada.emit()
    QApplication.processEvents()
    assert c.barra.pos().y() == arriba.y()


def test_f5_al_arrastrar_no_queda_el_resaltado_en_el_lugar_viejo(abrir):
    v, _p, c = abrir()
    _iso(v)
    c.elegir(PIEZA)
    a = v.visor.proyectar((83, 3, 15))
    _encima_de(v, a)
    assert "mover_facil_resalte_parte" in v.visor._capas
    _arrastrar(v, a, a + QPointF(-80, 40))
    assert c.movida() and c.resalte is None and "mover_facil_resalte_parte" not in v.visor._capas
    _encima_de(v, v.visor.proyectar(np.array((83, 3, 15)) + c.pos[:3]))
    assert "mover_facil_resalte_parte" in v.visor._capas
    c.gesto(c.girar, 90)                       # con un botón de la barra, igual
    assert c.resalte is None and "mover_facil_resalte_parte" not in v.visor._capas


def _lineas(v, capa="mover_facil_elegida"):
    return np.asarray(v.visor._capas[capa][0][1]).reshape(-1, 2, 3)


def test_f6_la_esfera_se_marca_con_su_contorno(abrir, monkeypatch):
    monkeypatch.setattr(mf, "TOPE_TRIANGULOS", 40)

    def esfera(s):
        assert api.llamar(s, "create_sphere", {"radius": 10, "x": 40, "y": 40, "z": 10})["ok"]

    v, _p, c = abrir(extra=esfera)
    _iso(v)
    c.elegir("op3.c1")
    assert c.pieza.es_caja
    seg = _lineas(v)
    assert len(seg) > 20 and np.allclose(np.linalg.norm(seg - (40, 40, 10), axis=2), 10, atol=0.3)
    tris = np.asarray(v.visor._capas["mover_facil_tinte"][0][1])
    assert np.allclose(np.linalg.norm(tris - (40, 40, 10), axis=1), 10, atol=0.3)
    c.elegir(PIEZA)                                          # una caja pesada: sus 12 bordes, sin diagonales
    seg = _lineas(v)
    assert len(seg) and np.all((np.abs(seg[:, 1] - seg[:, 0]) > 1e-3).sum(1) == 1)


def _con_malla(tmp_path):
    def hacer(s):
        otra = api.Sesion()
        assert api.llamar(otra, "create_sphere", {"radius": 10})["ok"]
        ruta = str(tmp_path / "bola.stl")
        assert api.llamar(otra, "export", {"path": ruta})["ok"]
        assert api.llamar(s, "insert_file", {"path": ruta})["ok"]
    return hacer


def test_f7_una_malla_no_es_un_disco_y_un_toque_da_un_lado(abrir, tmp_path):
    v, _p, c = abrir(extra=_con_malla(tmp_path))
    _iso(v)
    malla = next(i for i, x in c.estado.cuerpos.items() if not hasattr(x.forma, "TShape"))
    c.elegir(malla)
    n = len(c._mallas[malla]) // 3
    assert 0 < len(_lineas(v)) < n / 4                        # el contorno, no todos sus triángulos
    centro = c.pieza.centro
    for corre in ((0, 0, 10), (-7, -7, 7), (7, -7, -7), (0, -10, 0), (10, 10, 10)):
        c.tocar_parte(None)
        if v.visor.cuerpo_bajo_cursor(v.visor.proyectar(centro + corre))[0] != malla:
            continue
        _tocar(v, centro + corre)
        assert c.parte is None or c.parte["tipo"] == "lado", (corre, c.parte)
    _tocar(v, centro + (0, 0, 10))
    assert c.parte["tipo"] == "lado" and c.asas["arco"]


def test_f8_en_una_pieza_chica_las_flechas_no_la_tapan(abrir):
    v, _p, c = abrir(length=2, width=2, height=2)
    _iso(v)
    c.elegir(PIEZA)
    _toque(v, v.visor.proyectar((80, 0, 2)))
    assert c.parte["tipo"] == "lado"
    pieza = _rect_pieza(v, c).adjusted(-6, -6, 6, 6)
    assert not QPolygonF(list(c.flecha)).boundingRect().adjusted(-13, -13, 13, 13).intersects(pieza)
    assert not any(pieza.contains(q.toPoint()) for q in c.asas["arco"])       # el anillo la rodea, no la cruza
    centro = v.visor.proyectar((80, 0, 1))
    assert c.que_hay(centro)[0] == "pieza"
    _arrastrar(v, centro, centro + QPointF(60, 20))
    assert c.movida() and c.parte is None


def _tarjeta(v, p):
    return QRect(v.visor.mapFromGlobal(p.mapToGlobal(QPoint(0, 0))), p.size())


def test_f9_en_una_ventana_chica_la_tarjeta_no_tapa_la_pieza(abrir):
    v, p, c = abrir()
    v.resize(1100, 720)
    QTest.qWait(60)
    v.visor.vista("arriba")
    v.visor.objetivo, v.visor.distancia = np.array([35.0, 0.0, 0.0]), 250.0
    v.visor.camara_cambiada.emit()
    c.elegir(PIEZA)
    QApplication.processEvents()
    tarjeta = _tarjeta(v, p)                                  # la pieza, justo debajo de la tarjeta
    o, d = v.visor.rayo(QPointF(tarjeta.center()))
    x = o + d * (-o[2] / d[2])
    _arrastrar_pieza(v, c, x[0] - 80, x[1])
    QTest.qWait(60)
    assert not _tarjeta(v, p).intersects(_rect_pieza(v, c)), (_tarjeta(v, p), _rect_pieza(v, c))
    c.elegir(PIEZA)


def test_f9_una_tarjeta_con_lugar_recordado_tambien_deja_ver_la_pieza(abrir):
    """Lo que pasaba en Windows: la persona había corrido antes una tarjeta, y con ese lugar recordado no se corría."""
    v, p, c = abrir()
    v.resize(1100, 720)
    QTest.qWait(60)
    v.visor.vista("arriba")
    v.visor.objetivo, v.visor.distancia = np.array([35.0, 0.0, 0.0]), 250.0
    v.visor.camara_cambiada.emit()
    v.area.posicion_panel = (4, 248)
    v.area.reubicar()
    c.elegir(PIEZA)
    QApplication.processEvents()
    recordada = _tarjeta(v, p)
    o, d = v.visor.rayo(QPointF(recordada.center()))
    x = o + d * (-o[2] / d[2])
    _arrastrar_pieza(v, c, x[0] - 80, x[1])
    QTest.qWait(60)
    assert not _tarjeta(v, p).intersects(_rect_pieza(v, c)), (_tarjeta(v, p), _rect_pieza(v, c))
    assert v.area.posicion_panel == (4, 248)              # lo recordado no se toca
    v.area.reubicar()                                     # y no vuelve encima con el próximo reacomodo
    assert not _tarjeta(v, p).intersects(_rect_pieza(v, c))
    p.posicion_usuario = recordada.topLeft() + v.visor.pos()      # la persona la vuelve a poner ahí: manda ella
    p.move(p.posicion_usuario)
    v.area.posicion_cambiada(p)
    v.area.reubicar()
    c.refrescar()
    assert _tarjeta(v, p).intersects(_rect_pieza(v, c))


def _numeros(op, *claves):
    return [float(op.p[k].split()[0]) for k in claves]


@pytest.mark.parametrize("copia", [False, True])
def test_supr_con_algo_movido_sin_aceptar_no_lo_pierde(abrir, copia):
    v, p, c = abrir()
    c.elegir(PIEZA)
    if copia:
        c.poner_copia(True)
    _arrastrar_pieza(v, c, 10, 25)
    movido = c.pos.copy()
    pasos = len(v.doc.operaciones)
    v.acciones["suprimir"].trigger()
    QApplication.processEvents()
    assert len(v.doc.operaciones) == pasos + 1                  # lo movido quedó como paso, se puede deshacer
    assert np.allclose(_numeros(v.doc.operaciones[-1], "dx", "dy"), movido[:2])
    s = v.panel
    assert s.comando.CLAVE == "suprimir"
    elegidas = [h["ref"]["cuerpo"] for h in s.valores["objetos"]]      # no abre vacío: trae lo que se estaba moviendo
    assert elegidas == ([list(v.doc.estado_final.cuerpos)[-1]] if copia else [PIEZA])


def test_supr_sin_nada_movido_trae_la_pieza_y_con_un_valor_malo_no_toca_nada(abrir):
    v, p, c = abrir()
    c.elegir(PIEZA)
    _escribir_en_tarjeta(p, "altura", "-5")
    pasos = len(v.doc.operaciones)
    c.pos = np.array([10.0, 0, 0, 0, 0, 0])
    v.acciones["suprimir"].trigger()
    QApplication.processEvents()
    assert v.panel is p and len(v.doc.operaciones) == pasos           # no se puede aceptar: sigue en la tarjeta
    c.pos = np.zeros(6)
    v.acciones["suprimir"].trigger()
    QApplication.processEvents()
    assert v.panel.comando.CLAVE == "suprimir" and len(v.doc.operaciones) == pasos
    assert [h["ref"]["cuerpo"] for h in v.panel.valores["objetos"]] == [PIEZA]


def test_dar_vuelta_despues_de_subirla_sigue_esquina_con_esquina(abrir):
    """«La subí para que no atraviese la cama» y «Dar vuelta»: quedaba flotando y sin coincidir las esquinas."""
    v, _p, c = abrir()
    _iso(v)
    c.elegir(PIEZA)
    c.juntar()
    _tocar(v, (70, -10, 15))                                    # arriba (z = 15) contra arriba de la base (z = 10)
    _tocar(v, (20, -15, 10))
    assert c.juntando is None and "La subí" in c.cartel, c.cartel

    def esquina():
        m = mf.matriz(c.pieza, c.pos)
        return m[:3, :3] @ (70, -10, 15) + m[:3, 3]

    subida = c.pos.copy()
    assert np.allclose(esquina(), (20, -15, 15))
    c.dar_vuelta()
    assert np.allclose(esquina(), (20, -15, 10)), (c.cartel, esquina())       # ya no hace falta subirla: coinciden
    c.dar_vuelta()
    assert np.allclose(c.pos, subida), c.cartel                  # y vuelve a como estaba, subida


@pytest.mark.parametrize("campo, malo", [("altura", "-5"), ("altura", "hola"), ("dx", "1e9"), ("giro", "")])
def test_un_valor_malo_se_lee_entero_y_marca_su_campo(abrir, campo, malo):
    v, p, c = abrir()
    v.resize(1920, 1040)
    c.elegir(PIEZA)
    _escribir_en_tarjeta(p, campo, malo)
    QTest.qWait(300)
    assert not p.boton_ok.isEnabled()
    texto = p.mensaje.text()
    assert 0 < len(texto) <= 45 and "…" not in texto, texto
    rojos = [k for k in ("dx", "dy", "altura", "giro") if temas.color("campo_error") in p.widgets[k].styleSheet()]
    assert rojos == [campo]
    _escribir_en_tarjeta(p, campo, "3")
    QTest.qWait(300)
    assert p.boton_ok.isEnabled() and not p.widgets[campo].styleSheet()


def test_supr_al_editar_una_copia_trae_solo_la_copia_de_ese_paso(abrir):
    v, p, c = abrir()
    c.elegir(PIEZA)
    c.poner_copia(True)
    p.aceptar()
    copia = list(v.doc.estado_final.cuerpos)[-1]
    paso = v.doc.operaciones[-1]
    assert api.llamar(api.Sesion(v.doc), "create_box", {"length": 5, "width": 5, "height": 5, "x": -60})["ok"]
    v.ejecutar_comando(CATALOGO["mover_facil"](), op=paso)
    QApplication.processEvents()
    v.acciones["suprimir"].trigger()
    QApplication.processEvents()
    assert [h["ref"]["cuerpo"] for h in v.panel.valores["objetos"]] == [copia]


def test_f10_esquina_con_esquina_no_gira(abrir):
    v, _p, c = abrir()
    _iso(v)
    c.elegir(PIEZA)
    c.juntar()
    _tocar(v, (70, -10, 15))
    _tocar(v, (20, -15, 10))
    assert c.juntando is None, c.cartel
    assert np.allclose(c.pos[3:], 0)
    for a in c.rasgos_de(PIEZA)[0]:
        for b in c.rasgos_de(BASE)[0]:
            if a["texto"] == b["texto"] == "Esta esquina":
                c.escribir(np.zeros(6))
                pos = c.resultado_de_juntar(a, b)[0]
                assert pos is None or np.allclose(pos[3:], 0), (a["p"], b["p"], pos)


def _numero_a_la_vista(c):
    return c.caja_medida.isVisible()


def test_nada_queda_suelto_al_soltar_ni_al_tocar_afuera(abrir):
    v, _p, c = abrir()
    c.elegir(PIEZA)
    _arrastrar_pieza(v, c, -39.5, 0)                          # con imán y sus líneas
    assert c.olvidar.isActive()
    c.olvidar.stop()
    c.olvidar.timeout.emit()
    assert _numero_a_la_vista(c)                              # el número queda abierto; lo dicho y las guías, no
    assert not c.cartel and not c.guias and "mover_facil_guias" not in v.visor._capas
    _arrastrar_pieza(v, c, 30, 20)
    vacio = QPointF(200, v.visor.height() - 200)
    _toque(v, vacio)
    assert not c.cartel and not c.guias and not _numero_a_la_vista(c)
    assert [t for t, _d in c.carteles] == []


def test_la_copia_nace_a_la_vista(abrir):
    v, _p, c = abrir()
    c.elegir(PIEZA)
    barra = max((x for x in c._cubierto() if x.center().y() > v.visor.height() / 2), key=lambda x: x.width())
    ppm = v.visor.px_por_mm()                  # la vista, para que al costado (x = 105) quede la barra «Vista»
    v.visor.objetivo = np.array([105.0 - (barra.center().x() - v.visor.width() / 2) / ppm,
                                 (barra.center().y() - v.visor.height() / 2) / ppm, 0.0])
    v.visor.camara_cambiada.emit()
    QApplication.processEvents()
    _boton(c, c.boton_copiar)
    r = _rect_pieza(v, c)
    assert v.visor.rect().contains(r) and not [x for x in c._cubierto() if x.intersects(r)], (r, c._cubierto())


def test_girar_desde_el_centro_deja_el_centro_quieto_y_dar_vuelta_y_unir_se_habilitan(abrir):
    v, _p, c = abrir()
    _iso(v)
    c.elegir(PIEZA)
    _tocar(v, (70, -10, 0))                              # una esquina: gira desde ahí
    centro = c.centro()
    _boton(c, c.boton_girar)
    assert not np.allclose(c.centro()[:2], centro[:2], atol=0.1)
    c.escribir(np.zeros(6))
    _tocar(v, (70, -10, 0))
    _boton(c, c.boton_centro)
    assert c.parte is None and not c.asas and c.cartel == "Gira desde el centro"
    _boton(c, c.boton_girar)
    assert np.allclose(c.centro(), centro, atol=1e-5)
    c.escribir(np.zeros(6))
    assert not c.boton_vuelta.isEnabled() and not c.boton_unir.isEnabled()
    c.juntar()
    _tocar(v, (70, -10, 15))                             # el lado de abajo no se ve: la esquina de arriba
    c.juntar(False)
    c.juntar()
    _tocar(v, (83, 3, 15))
    _tocar(v, (0, 0, 10))                                # lado con lado: queda arriba de la base
    assert c.juntando is None and c.boton_vuelta.isEnabled() and c.boton_unir.isEnabled(), c.cartel
    _toque(v, QPointF(200, v.visor.height() - 200))      # tocar afuera no se lleva la unión
    assert not c.cartel and c.boton_vuelta.isEnabled()


def test_el_contorno_de_una_malla_abierta_dibuja_su_borde_desde_cualquier_lado():
    hoja = mf.Contorno(np.array([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 0, 0), (1, 1, 0), (0, 1, 0)], float))
    for mirada in ((0, 0, -1.0), (0, 0, 1.0)):
        _frente, segmentos, _tris = hoja.visibles(np.identity(4), np.array(mirada))
        assert len(segmentos) == 8                        # los 4 lados, sin la diagonal


@pytest.mark.parametrize("copia", [False, True])
def test_supr_con_el_calculo_aparte_acepta_y_despues_abre_suprimir(abrir, copia, monkeypatch):
    """N1: con el cálculo en el proceso aparte, Aceptar termina más tarde y «Suprimir» no abría."""
    # la pieza es un componente: moverlo, en un documento grande, se calcula aparte (un cuerpo suelto, no: FL-5)
    v, p, c = abrir(lambda s: api.llamar(s, "create_component", {"bodies": [PIEZA], "name": "Palanca"}))
    monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 1)
    c.elegir(PIEZA)
    if copia:
        c.poner_copia(True)
    _arrastrar_pieza(v, c, 10, 25)
    pasos = len(v.doc.operaciones)
    v.acciones["suprimir"].trigger()
    assert v.panel is p                                         # todavía calculando
    limite = time.monotonic() + 60
    while (v.panel is None or v.panel.comando.CLAVE != "suprimir") and time.monotonic() < limite:
        QTest.qWait(20)
    assert v.panel is not None and v.panel.comando.CLAVE == "suprimir"
    assert len(v.doc.operaciones) == pasos + 1
    elegidas = [h["ref"]["cuerpo"] for h in v.panel.valores["objetos"]]
    assert elegidas == ([list(v.doc.estado_final.cuerpos)[-1]] if copia else [PIEZA])
    v.panel.cancelar()
    aislado.cerrar_trabajador()


def test_girar_90_sin_nada_tocado_gira_sobre_la_cama(abrir):
    """A5: después de inclinar desde un lado y tocar afuera, el botón volcaba sobre el último eje usado."""
    v, _p, c = abrir()
    c.elegir(PIEZA)
    assert c.girar(45, punto=c.centro(), u=(1, 0, 0))
    antes = mf.matriz(c.pieza, c.pos)[:3, :3]
    c.parte = None
    c.boton_girar.click()
    vertical = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]])
    assert np.allclose(mf.matriz(c.pieza, c.pos)[:3, :3], vertical @ antes, atol=1e-6), c.pos


@pytest.mark.parametrize("frena", [True, False])
def test_girar_90_respeta_frenar_al_tocar(abrir, frena):
    """V2: con el freno apagado el botón seguía contestando «No hay lugar»."""
    v, _p, c = abrir(x=30, length=10, width=60)      # una barra al lado de la base: girada, la cruza
    c.elegir(PIEZA)
    c.boton_frenar.setChecked(frena)
    c.boton_girar.click()
    if frena:
        assert not c.movida() and "No hay lugar" in c.cartel, c.cartel
    else:
        assert np.isclose(c.pos[5], 90) and "Quedó metida" in c.cartel, (c.pos, c.cartel)


@pytest.mark.parametrize("frena", [True, False])
def test_dar_vuelta_respeta_frenar_al_tocar(abrir, frena):
    otro = lambda s: api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 10, "x": 80, "y": 50})
    v, _p, c = abrir(otro, length=10, width=60)
    c.elegir(PIEZA)
    # una unión cerca de una punta de la barra: darla vuelta la lleva encima de la otra caja
    c.union = (np.array([80.0, 20.0, 0.0]), np.array([0.0, 0.0, 1.0]), "plano")
    c.boton_frenar.setChecked(frena)
    c.dar_vuelta()
    if frena:
        assert not c.movida() and "No hay lugar" in c.cartel, c.cartel
    else:
        assert c.movida() and "Quedó metida" in c.cartel, (c.pos, c.cartel)


def test_la_linea_del_iman_se_va_al_tocar_otra_cosa(abrir):
    v, _p, c = abrir()
    _arrastrar_pieza(v, c, -20, 6)
    assert c.guias and v.visor._capas.get("mover_facil_guias")
    mn, mx = mf.caja(c.pieza, c.pos)
    _toque(v, v.visor.proyectar(((mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2, mx[2])))
    assert c.parte is not None, c.cartel          # se tocó un lado: el tiempo de olvidar quedó parado
    assert not c.guias and not v.visor._capas.get("mover_facil_guias")


@pytest.mark.parametrize("giro", [90, -90])
def test_el_numero_junto_al_arco_no_pasa_de_una_vuelta(abrir, giro):
    v, _p, c = abrir()
    c.elegir(PIEZA)
    for _ in range(5):
        c.gesto(c.girar, giro)
    assert c.medidas()[0][2] == f"{(5 * giro) % 360}°", c.medidas()      # de 0 a 360
    assert np.isclose((c.pos[5] - giro + 180) % 360, 180)   # la pieza quedó donde la dejó el último cuarto
    assert c.escribir_medida("100")                         # lo escrito es en cuánto queda, de 0 a 360
    assert np.isclose((c.pos[5] - 100 + 180) % 360, 180), c.pos


@pytest.mark.parametrize("eje, grados", [(0, 135), (1, 135), (1, -135), (1, 180), (2, 135)])
def test_un_solo_giro_muestra_un_solo_numero(abrir, eje, grados):
    """A4: 135° sobre el eje Y salía como 180 / 45 / 180."""
    v, _p, c = abrir()
    c.elegir(PIEZA)
    u = np.identity(3)[eje]
    assert c.girar(grados, punto=c.centro() + (0, 0, 40), u=u)
    giros = (c.pos[3:] + 180) % 360 - 180
    assert np.allclose(np.abs(giros), np.abs(grados) * u, atol=1e-5), c.pos
    assert np.allclose(mf.matriz(c.pieza, c.pos)[:3, :3], mf.rotacion(u, grados), atol=1e-6)      # la pieza, igual


def test_frenar_al_tocar_recuerda_lo_elegido(abrir):
    """V3: se volvía a prender cada vez que se abría la herramienta."""
    v, p, c = abrir()
    assert c.boton_frenar.isChecked()
    c.boton_frenar.trigger()
    p.cancelar()
    p = v.ejecutar_comando(CATALOGO["mover_facil"]())
    QApplication.processEvents()
    assert not p.comando.control.boton_frenar.isChecked()


def test_despues_de_llevar_a_un_numero_gira_sobre_la_union(abrir):
    """V4: el número corría la pieza 30 mm y rompía la unión."""
    v, _p, c = abrir()
    _iso(v)
    c.elegir(PIEZA)
    c.juntar()
    _tocar(v, (70, -10, 15))
    _tocar(v, (20, -15, 10))
    assert c.juntando is None and c.union is not None, c.cartel

    def teclear_30():
        punto, u = np.asarray(c.union[0], float), np.asarray(c.union[1], float)
        antes = mf.matriz(c.pieza, c.pos)
        local = np.linalg.inv(antes) @ (*punto, 1)
        QTest.keyClick(v.visor, Qt.Key_3)                   # la primera tecla abre el número
        QTest.keyClicks(c.caja_medida, "0")
        assert c.caja_medida.text() == "30"
        QTest.keyClick(c.caja_medida, Qt.Key_Return)
        despues = mf.matriz(c.pieza, c.pos)
        assert np.allclose(despues[:3, :3], mf.rotacion(u, 30) @ antes[:3, :3], atol=1e-6), (c.pos, c.cartel)
        assert np.allclose(despues @ local, (*punto, 1), atol=1e-6)      # el punto de la unión no se corrió

    teclear_30()
    _ctrl_z(v)                                              # deshecho, el número sigue girando
    teclear_30()
    c.gesto(c.dar_vuelta)                                   # y después de «Dar vuelta» también
    teclear_30()

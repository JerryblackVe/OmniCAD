# -*- coding: utf-8 -*-
"""«Mover fácil»: arrastrar la pieza entera con imanes y freno, subir, girar, medir, Apoyar, Copiar, Unir y un solo
deshacer, con mouse y teclado simulados sobre el visor (nunca el cursor real)."""
import sys
import time

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPointF, QRect, QSettings, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QToolButton

from omnicad import api
from omnicad.io_archivos import proyecto
from omnicad.nucleo import consultas
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import mover_facil as mf
from omnicad.nucleo import mover_facil_juntar as mj
from omnicad.registro_uso.detector import UMBRALES
from omnicad.ui.comandos import CATALOGO, POR_TIPO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal

BASE, PIEZA = "op1.c1", "op2.c1"
from omnicad.ui.comandos import comando_para
from omnicad.timeline.ops_modificar import OpMover
from omnicad.ui.mover_facil import numero


@pytest.fixture
def abrir(tmp_path, monkeypatch):
    """Base de 40×30×10 en el centro y Pieza de 20×20×15 con centro en x = 80; la vista, desde arriba."""
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(VentanaPrincipal, "_preguntar", lambda *_a, **_k: 1)      # al cerrar, «No guardar»
    abiertas = []

    def hacer(extra=None, **pieza):
        s = api.Sesion()
        assert api.llamar(s, "create_box", {"length": 40, "width": 30, "height": 10})["ok"]
        assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 15, "x": 80} | pieza)["ok"]
        if extra:
            extra(s)
        v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
        v.resize(1366, 768)
        v.show()
        v.visor.vista("arriba")
        v.visor.set_ortografica(True)
        v.visor.objetivo = np.array([35.0, 0.0, 0.0])
        v.visor.distancia = 250.0
        app.processEvents()
        abiertas.append(v)
        p = v.ejecutar_comando(CATALOGO["mover_facil"]())
        app.processEvents()
        v.visor.distancia = 250.0        # unos 3 px por mm: el imán alcanza 3,5 mm
        v.visor.update()
        app.processEvents()
        return v, p, p.comando.control

    yield hacer
    for v in abiertas:
        v.doc.modificado = False
        v.close()
        v.deleteLater()           # si quedan vivas, cada ventana nueva tarda más en aplicar el tema
    QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()


def _mouse(v, tipo, pos, boton=Qt.LeftButton, mods=Qt.NoModifier):
    botones = Qt.NoButton if tipo == QEvent.MouseButtonRelease else Qt.LeftButton
    e = QMouseEvent(tipo, pos, v.visor.mapToGlobal(pos), boton, botones, mods)
    QApplication.sendEvent(v.visor, e)


def _arrastrar(v, desde, hasta, mods=Qt.NoModifier):
    _mouse(v, QEvent.MouseButtonPress, desde, mods=mods)
    for f in (0.3, 0.7, 1.0):
        _mouse(v, QEvent.MouseMove, desde + (hasta - desde) * f, mods=mods)
    _mouse(v, QEvent.MouseButtonRelease, hasta, mods=mods)
    QApplication.processEvents()


def _arrastrar_pieza(v, c, dx, dy, mods=Qt.NoModifier):
    """Agarra la pieza elegida (o la Pieza) por su centro de arriba y la lleva (dx, dy) milímetros."""
    pieza = c.pieza or c.preparar(PIEZA)
    mn, mx = mf.caja(pieza, c.pos if c.pieza else np.zeros(6))
    a = np.array([(mn[0] + mx[0]) / 2 + 3.0, (mn[1] + mx[1]) / 2 + 3.0, mx[2]])
    _arrastrar(v, v.visor.proyectar(a), v.visor.proyectar(a + (dx, dy, 0)), mods)


def _caja(v, cuerpo):
    return np.round(np.array(geo.caja_envolvente(v.doc.estado_final.cuerpo(cuerpo).forma)), 3)


def _girar(c, grados, eje):
    return c.girar(grados, c.centro(), np.identity(3)[eje])


def _encima_de(v, pos):
    """El mouse encima, sin apretar."""
    QApplication.sendEvent(v.visor, QMouseEvent(QEvent.MouseMove, pos, v.visor.mapToGlobal(pos), Qt.NoButton, Qt.NoButton,
                                                Qt.NoModifier))


def _toque(v, pos):
    """Apretar y soltar sin arrastrar: el asa de esa parte."""
    _mouse(v, QEvent.MouseButtonPress, pos)
    _mouse(v, QEvent.MouseButtonRelease, pos)
    QApplication.processEvents()


def _asa(v, c, clave, mm=0.0, px=None):
    """Arrastra la flecha `mm` en su dirección, o el arco `px` índices de su dibujo."""
    if clave == "flecha":
        a, b = c.asas["flecha"]
        medio = (a + b) / 2
        _arrastrar(v, medio, medio + c.asas["direccion"] * (mm * c.asas["ppm"]))
    else:
        _arrastrar(v, c.asas["arco"][px[0]], c.asas["arco"][px[1]])


def _boton(c, b):
    assert b.isEnabled(), b.toolTip()
    b.trigger() if hasattr(b, "trigger") else b.click()
    QApplication.processEvents()


def test_arrastrar_la_pieza_entera_sin_recalcular_y_un_solo_deshacer(abrir):
    v, p, c = abrir()
    pasos = len(v.doc.operaciones)
    _arrastrar_pieza(v, c, 10, 25)
    assert c.pieza.id == PIEZA and np.allclose(c.pos, [10, 25, 0, 0, 0, 0])
    assert (p.valores["dx"], p.valores["dy"], p.valores["altura"]) == ("10 mm", "25 mm", "0 mm")
    assert len(v.doc.operaciones) == pasos                       # nada se recalculó: solo el dibujo
    assert np.allclose(v.visor.transformaciones[PIEZA][:3, 3], [10, 25, 0])
    QTest.keyClick(v.visor, Qt.Key_Return)
    QApplication.processEvents()
    assert v.panel is None and len(v.doc.operaciones) == pasos + 1 and v.doc.operaciones[-1].TIPO == "mover"
    assert not v.visor.transformaciones
    assert np.allclose(_caja(v, PIEZA), [[80, 15, 0], [100, 35, 15]])
    v.doc.deshacer()
    assert np.allclose(_caja(v, PIEZA), [[70, -10, 0], [90, 10, 15]])


def test_con_alt_se_mueve_de_a_una_decima(abrir):
    v, _p, c = abrir()
    _arrastrar_pieza(v, c, 10.3, 25.6, Qt.AltModifier)
    assert np.allclose(c.pos[:2], [10.3, 25.6])


def test_iman_a_borde_y_centro_con_cartel_y_guia(abrir):
    v, _p, c = abrir()
    _arrastrar_pieza(v, c, -20, 6)                        # y de la pieza quedaría en [-4, 16]: el borde de la base es 15
    assert np.allclose(c.pos[:2], [-20, 5])
    assert "Parejas: borde de Cuerpo1" in c.cartel and "Pegada" not in c.cartel      # no se tocan
    assert "mover_facil_guias" in v.visor._capas
    _arrastrar_pieza(v, c, 0, -4)
    assert np.allclose(c.pos[:2], [-20, 0]) and "centro de" in c.cartel


def test_frena_al_tocar_y_no_se_mete(abrir):
    v, p, c = abrir()
    _arrastrar_pieza(v, c, -65, 0)                        # al centro de la base: tiene que quedar apoyada en su cara
    assert np.allclose(c.pos[:2], [-50, 0]) and "cara de Cuerpo1" in c.cartel
    p.aceptar()
    assert np.allclose(_caja(v, PIEZA), [[20, -10, 0], [40, 10, 15]])


def test_encimada_desde_antes_se_puede_sacar(abrir):
    v, _p, c = abrir(x=15)
    _arrastrar_pieza(v, c, 60, 0)
    assert np.allclose(c.pos[:2], [60, 0])


def test_la_pieza_limpia_no_muestra_nada_hasta_tocarla(abrir):
    v, _p, c = abrir()
    c.elegir(PIEZA)
    assert c.parte is None and c.asas is None and c.caja_medida.isHidden() and c.barra.isVisible()
    assert [t for t, _d in c.carteles] == ["Tocá un lado, un borde o una esquina"]
    _encima_de(v, v.visor.proyectar((85, 3, 15)))
    assert c.resalte["texto"] == "Esta cara" and c.parte is None        # se resalta lo que se va a tocar
    _toque(v, v.visor.proyectar((85, 3, 15)))
    assert c.parte["tipo"] == "lado" and c.asas["arco"] and np.allclose(c.pos, 0)
    assert c.asas["flecha"] is None          # desde arriba, el lado de arriba apunta a la cámara: no hay flecha
    assert c.caja_medida.isVisible() and c.caja_medida.text() == "0 mm"
    assert "Tocá un lado, un borde o una esquina" not in [t for t, _d in c.carteles]
    _toque(v, QPointF(30, v.visor.height() - 30))                       # afuera: se va el asa
    assert c.parte is None and c.asas is None and c.caja_medida.isHidden()


def test_arrastrar_sin_tocar_antes_mueve_todo_y_arrastrando_se_va_el_asa(abrir):
    v, _p, c = abrir()
    c.elegir(PIEZA)
    _toque(v, v.visor.proyectar((85, 3, 15)))
    desde = v.visor.proyectar((74, -6, 15))                              # lejos del asa
    _arrastrar(v, desde, v.visor.proyectar((79, 24, 15)))
    assert c.parte is None and np.allclose(c.pos, [5, 30, 0, 0, 0, 0])


def test_tocar_un_borde_y_una_esquina_dan_su_asa(abrir):
    v, _p, c = abrir(z=30)
    c.elegir(PIEZA)
    _toque(v, v.visor.proyectar((90, 4, 45)))                           # el borde derecho de arriba
    punto, u = c.eje_de_la_parte()
    assert c.parte["tipo"] == "borde" and c.asas["flecha"] is None
    assert np.allclose(np.abs(u), (0, 1, 0)) and np.allclose(punto[[0, 2]], (90, 45))
    _toque(v, v.visor.proyectar((90, 10, 45)))
    punto, u = c.eje_de_la_parte()
    assert c.parte["tipo"] == "punto" and np.allclose(punto, (90, 10, 45)) and np.allclose(u, (0, 0, 1))
    assert c.asas["punto"] is not None and np.allclose(c.pos, 0), "tocar no mueve"
    assert c.girar(90)                                                  # «Girar 90°»: desde esa esquina
    assert np.allclose(mf.caja(c.pieza, c.pos), [(90, -10, 30), (110, 10, 45)], atol=1e-6) or \
        np.allclose(mf.caja(c.pieza, c.pos), [(70, 10, 30), (90, 30, 45)], atol=1e-6)
    assert np.allclose(c.eje_de_la_parte()[0], (90, 10, 45))


def test_el_arco_gira_de_a_15_con_mayus_libre_y_se_escribe(abrir):
    v, p, c = abrir()
    c.elegir(PIEZA)
    _toque(v, v.visor.proyectar((85, 3, 15)))                           # lado de arriba: gira sobre la cama
    for mods, paso in ((Qt.NoModifier, 15), (Qt.ShiftModifier, 1)):
        c.escribir(np.zeros(6))
        c.tocar_parte(None)
        _toque(v, v.visor.proyectar((85, 3, 15)))
        _arrastrar(v, c.asas["arco"][3], c.asas["arco"][12], mods)
        assert abs(c.girado) > 14 and abs(c.girado / paso - round(c.girado / paso)) < 1e-6
        assert c.pos[5] == pytest.approx(c.girado % 360) and np.allclose(c.pos[3:5], 0)
    assert c.caja_medida.text() == f"{numero(abs(c.girado), 1)}°" and p.valores["giro"].endswith(" deg")
    signo = np.sign(c.girado)
    assert c.escribir_medida("30") and c.girado == pytest.approx(30)       # lo escrito es en cuánto queda
    assert c.escribir_medida("-30") and c.girado == pytest.approx(330) and signo


def test_mientras_se_arrastra_un_asa_un_fantasma_muestra_adonde_va(abrir):
    v, _p, c = abrir()
    c.elegir(PIEZA)
    _toque(v, v.visor.proyectar((85, 3, 15)))
    a, b = c.asas["arco"][3], c.asas["arco"][12]
    _mouse(v, QEvent.MouseButtonPress, a)
    _mouse(v, QEvent.MouseMove, b)
    assert c.pos[5] != 0 and PIEZA not in v.visor.transformaciones and c.fantasma is not None
    _mouse(v, QEvent.MouseButtonRelease, b)
    assert PIEZA in v.visor.transformaciones and c.fantasma is None and "mover_facil_fantasma" not in v.visor._capas


def test_no_gira_si_no_hay_lugar(abrir):
    v, _p, c = abrir(length=10, width=40, x=25)         # larga a lo ancho, pegada a la cara de la base (x = 20)
    c.elegir(PIEZA)
    _boton(c, c.boton_girar)                            # girada ocuparía x de 5 a 45: se metería
    assert np.allclose(c.pos, 0) and c.cartel.startswith("No hay lugar para girar")
    c.escribir([20, 0, 0, 0, 0, 0])
    _boton(c, c.boton_girar)
    assert c.pos[5] == 90


def test_la_medida_se_escribe_con_valores_raros(abrir):
    v, p, c = abrir()
    _arrastrar_pieza(v, c, 0, 30)

    def escribir(texto):
        c.caja_medida.setText(texto)
        QTest.keyClick(c.caja_medida, Qt.Key_Return)
        QApplication.processEvents()
        assert v.panel is p, "Enter en la medida no cierra la tarjeta"
        assert np.allclose(c.pos[3:], 0)
        return np.round(c.pos[:3], 3).tolist()
    assert escribir("20") == [0, 20, 0]
    assert escribir("1 cm") == [0, 10, 0]
    assert escribir("0") == [0, 0, 0]
    assert escribir("-5") == [0, -5, 0]
    assert escribir("12,5 mm") in ([0, 12.5, 0], [0, -5, 0])
    antes = np.round(c.pos[:3], 3).tolist()
    for malo, motivo in (("", "Escribí un número"), ("hola", "Escribí un número"), ("1e9", "muy grande")):
        assert escribir(malo) == antes and motivo in c.cartel, malo
    c.subir(3)
    assert c.valor_medida() == ("Altura sobre la cama", "3 mm")
    assert escribir("-2")[2] == 3 and "debajo de la cama" in c.cartel


@pytest.mark.parametrize("campo,texto", [("dx", ""), ("dx", "hola"), ("dy", "1e9"), ("altura", "-1"), ("giro", "")])
def test_un_valor_malo_en_la_tarjeta_no_mueve_ni_acepta(abrir, campo, texto):
    v, p, c = abrir()
    c.elegir(PIEZA)
    pasos = len(v.doc.operaciones)
    p.widgets[campo].setText(texto)
    p._calcular_previa()
    assert not p.boton_ok.isEnabled() and np.allclose(c.pos, 0)
    p.aceptar()
    assert len(v.doc.operaciones) == pasos and v.panel is p


def test_escribir_en_la_tarjeta_mueve_la_pieza(abrir):
    v, p, c = abrir()
    c.elegir(PIEZA)
    for campo, texto in (("dx", "10+5"), ("dy", "-1 cm"), ("altura", "7"), ("giro", "90")):
        p.widgets[campo].setText(texto)
    p._calcular_previa()
    assert np.allclose(c.pos, [15, -10, 7, 0, 0, 90]) and p.boton_ok.isEnabled()


def test_flecha_y_ctrl_flechas_suben_y_bajan(abrir):
    v, p, c = abrir()
    c.elegir(PIEZA)
    QTest.keyClick(v.visor, Qt.Key_Up, Qt.ControlModifier)
    QTest.keyClick(v.visor, Qt.Key_Up, Qt.ControlModifier | Qt.AltModifier)
    assert c.pos[2] == pytest.approx(1.1)
    for _ in range(3):
        QTest.keyClick(v.visor, Qt.Key_Down, Qt.ControlModifier)
    assert c.pos[2] == 0                                          # no atraviesa la cama
    v.visor.vista("iso")
    v.visor.objetivo = np.array([35.0, 0, 20])
    c.refrescar()
    QApplication.processEvents()
    _toque(v, v.visor.proyectar((85, 3, 15)))                     # el lado de arriba: la flecha sube
    _asa(v, c, "flecha", mm=20)
    assert c.pos[2] == pytest.approx(20) and p.valores["altura"] == "20 mm" and c.caja_medida.text() == "20 mm"
    assert c.escribir_medida("5") and c.pos[2] == pytest.approx(5)
    assert not c.escribir_medida("-2") and "debajo de la cama" in c.cartel


def test_la_flecha_de_un_costado_corre_por_su_perpendicular(abrir):
    v, _p, c = abrir()
    v.visor.vista("iso")
    v.visor.objetivo = np.array([35.0, 0, 0])
    c.elegir(PIEZA)
    _toque(v, v.visor.proyectar((90, 0, 7)))                      # el costado derecho
    assert c.parte["tipo"] == "lado" and np.allclose(c.eje_de_la_parte()[1], (1, 0, 0))
    _asa(v, c, "flecha", mm=15)
    assert np.allclose(c.pos, [15, 0, 0, 0, 0, 0]) and c.caja_medida.text() == "15 mm"
    _asa(v, c, "flecha", mm=-25)                                  # para el otro lado, sin negativos
    assert np.allclose(c.pos[0], -10) and c.caja_medida.text() == "10 mm"
    assert c.escribir_medida("4") and c.pos[0] == pytest.approx(-4)


def test_apoyar_baja_a_la_cama_o_sobre_lo_que_haya(abrir):
    v, _p, c = abrir(z=30)
    c.elegir(PIEZA)
    assert c.piso() == 0 and c.altura(c.pos) == 30
    _boton(c, c.boton_apoyar)
    assert c.pos[2] == -30 and c.cartel == "Apoyada en la cama"
    c.escribir([-80, 0, 0, 0, 0, 0])
    _boton(c, c.boton_apoyar)
    assert c.altura(c.pos) == 10 and c.cartel == "Quedó apoyada sobre Cuerpo1"


def test_copiar_deja_la_original_y_es_un_solo_paso(abrir):
    v, p, c = abrir()
    c.elegir(PIEZA)
    _boton(c, c.boton_copiar)
    assert c.copiar and np.allclose(c.pos, [25, 0, 0, 0, 0, 0])
    _arrastrar_pieza(v, c, 0, 30)
    p.aceptar()
    cuerpos = list(v.doc.estado_final.cuerpos)
    assert len(cuerpos) == 3
    assert np.allclose(_caja(v, PIEZA), [[70, -10, 0], [90, 10, 15]])
    nuevo = next(i for i in cuerpos if i not in (BASE, PIEZA))
    assert np.allclose(_caja(v, nuevo), [[95, 20, 0], [115, 40, 15]])
    v.doc.deshacer()
    assert len(v.doc.estado_final.cuerpos) == 2


def test_unir_solo_cuando_toca_y_un_solo_deshacer(abrir):
    v, p, c = abrir()
    c.elegir(PIEZA)
    assert not c.boton_unir.isEnabled() and c.boton_unir.toolTip() == "No disponible: no toca ninguna otra pieza"
    _arrastrar_pieza(v, c, -50, 0)
    pasos = len(v.doc.operaciones)
    _boton(c, c.boton_unir)
    assert v.panel is None and len(v.doc.estado_final.cuerpos) == 1
    assert geo.volumen(v.doc.estado_final.cuerpo(BASE).forma) == pytest.approx(40 * 30 * 10 + 20 * 20 * 15)
    assert len(v.doc.operaciones) == pasos + 2
    v.doc.deshacer()
    assert len(v.doc.operaciones) == pasos and len(v.doc.estado_final.cuerpos) == 2


def test_esc_vuelve_atras_del_todo(abrir):
    v, _p, c = abrir()
    pasos = len(v.doc.operaciones)
    _arrastrar_pieza(v, c, 10, 25)
    QTest.keyClick(v.visor, Qt.Key_Escape)
    QApplication.processEvents()
    assert v.panel is None and len(v.doc.operaciones) == pasos and not v.visor.transformaciones
    assert not any(k.startswith("mover_facil") for k in v.visor._capas)


def test_con_algo_pendiente_no_cambia_de_pieza(abrir):
    v, _p, c = abrir()
    _arrastrar_pieza(v, c, 0, 30)
    _arrastrar(v, v.visor.proyectar((0, 0, 10)), v.visor.proyectar((0, -20, 10)))
    assert c.pieza.id == PIEZA and np.allclose(c.pos[:2], [0, 30]) and "Enter" in c.cartel


def test_vista_casi_rasante_no_sale_disparada(abrir):
    v, _p, c = abrir()
    c.elegir(PIEZA)
    for elevacion in (0.0, 0.5, 3.0, 12.0):
        v.visor.vista("frente", encuadrar=False)
        v.visor.elevacion = elevacion
        c.escribir(np.zeros(6))
        a = v.visor.proyectar((80, 0, 7))
        _arrastrar(v, a, a + QPointF(60, -40))
        assert c.pieza.id == PIEZA
        assert np.linalg.norm(c.pos[:2]) <= 75 / v.visor.px_por_mm() / 0.19, (elevacion, c.pos)


def test_mover_copiar_sigue_igual_y_el_paso_se_edita_con_el(abrir):
    v, p, c = abrir()
    _arrastrar_pieza(v, c, 10, 25)
    p.aceptar()
    assert POR_TIPO["mover"] is CATALOGO["mover_copiar"]
    assert v.acciones["mover_copiar"].shortcut().toString() == "M"
    assert v.acciones["mover_facil"].shortcut().isEmpty()
    otro = v.ejecutar_comando(CATALOGO["mover_copiar"](), v.doc.operaciones[-1])
    assert otro.valores["dx"] == "10 mm" and otro.valores["dy"] == "25 mm"


def test_el_giro_guardado_es_el_que_se_vio(abrir):
    v, p, c = abrir(length=30, width=10)
    c.elegir(PIEZA)
    c.escribir([5, 40, 2, 0, 0, 30])
    visto = mf.caja(c.pieza, c.pos)
    p.aceptar()
    assert np.allclose(_caja(v, PIEZA), np.round(visto, 3), atol=2e-3)


# ------------------------------------------------------------ geometría pura
def _cubo(ident, x0, y0, z0, lado=10.0):
    from itertools import product
    p = np.array(list(product((0, 1), repeat=3)), float) * lado + (x0, y0, z0)
    caras = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return mf.Pieza(ident, ident, np.concatenate([p[[a, b, c, a, c, d]] for a, b, c, d in caras]))


def test_chocan_distingue_tocar_de_meterse():
    a, b = _cubo("a", 0, 0, 0), _cubo("b", 20, 0, 0)
    for dx, choca in ((0, False), (10, False), (10.02, True), (15, True), (20, True), (30, False), (31, False)):
        assert mf.chocan(a, (dx, 0, 0, 0, 0, 0), b) is choca, dx
    assert mf.chocan(_cubo("chico", 22, 2, 2, 3), (0, 0, 0, 0, 0, 0), b)          # entera adentro
    assert mf.se_tocan(a, (10, 0, 0, 0, 0, 0), b)
    assert not mf.se_tocan(a, (10, 10, 0, 0, 0, 0), b)                            # solo una arista


def test_frenar_desliza_contra_la_pared():
    a, b = _cubo("a", 0, 0, 0), _cubo("b", 20, 0, 0)
    pos, frena = mf.frenar(a, np.zeros(6), np.array([14.0, 3, 0, 0, 0, 0]), [b])
    assert np.allclose(pos, [10, 3, 0, 0, 0, 0]) and frena is b


def test_imanes_elige_la_cara_mas_cercana():
    corr, hallados = mf.imanes(np.array([0.0, 0, 0]), np.array([10.0, 10, 10]),
                               [("Caja", np.array([11.0, 40, 0]), np.array([30.0, 60, 10]))], 2.0)
    assert corr[0] == 1 and hallados[0][2] == "cara de Caja"


def test_una_malla_pesada_choca_como_su_caja(monkeypatch):
    monkeypatch.setattr(mf, "TOPE_TRIANGULOS", 4)
    b = _cubo("b", 20, 0, 0)
    assert b.es_caja and len(b.t) == 12
    assert mf.chocan(_cubo("a", 0, 0, 0), (15, 0, 0, 0, 0, 0), b) and not mf.chocan(_cubo("a", 0, 0, 0), (10, 0, 0, 0, 0, 0), b)


def test_escribir_en_la_tarjeta_avisa_si_queda_metida(abrir):
    _v, p, c = abrir(x=30)                             # pegada a la base
    c.elegir(PIEZA)
    p.widgets["dx"].setText("-20 mm")
    p._calcular_previa()
    assert c.cartel.startswith("Quedó metida en") and c.pos[0] == -20


def test_unir_con_una_malla_pesada_mira_la_forma_de_verdad(abrir, monkeypatch):
    monkeypatch.setattr(mf, "TOPE_TRIANGULOS", 4)       # todas chocan como su caja
    monkeypatch.setattr(consultas, "distancia", lambda *_a: 2.0)     # las formas de verdad están a 2 mm
    v, _p, c = abrir(x=30)                              # las cajas se tocan
    c.elegir(PIEZA)
    antes = len(v.doc.operaciones)
    _boton(c, c.boton_unir)
    assert c.cartel == "No se pueden unir: no llegan a tocarse" and len(v.doc.operaciones) == antes


def test_el_freno_mira_todo_el_camino_y_no_solo_el_final():
    a = _cubo("a", 0, 0, 0)                                              # 10×10×10
    pared = mf.Pieza("p", "p", _cubo("x", 0, 0, 0).tris.reshape(-1, 3) * (0.05, 3, 3) + (30, -10, -10))     # 0,5 de ancho
    pos, frena = mf.frenar(a, np.zeros(6), np.array([200.0, 0, 0, 0, 0, 0]), [pared])
    assert frena is pared and np.allclose(pos, [20, 0, 0, 0, 0, 0])      # del otro lado había lugar: no salta


def test_el_freno_mira_el_recorrido_del_giro():
    base = _cubo("a", 0, 0, 0).tris.reshape(-1, 3)
    barra = mf.Pieza("a", "a", base * (4, 0.2, 1) + (-20, -1, 0))        # 40×2×10 centrada en el origen
    poste = mf.Pieza("p", "poste", base * 0.2 + (9, 9, 0))               # 2×2×2 a 45°: a los 90° ya no está
    assert mf.giro_libre(barra, np.zeros(6), np.array([0.0, 0, 5]), (0, 0, 1), 90, [poste]) is poste
    assert mf.giro_libre(barra, np.zeros(6), np.array([0.0, 0, 5]), (0, 0, 1), -20, [poste]) is None


@pytest.mark.parametrize("pos", [(1, 2, 3, 30, 40, 50), (0, 0, 0, 90, 0, 0), (5, 0, 0, 0, 90, 0), (0, 0, 0, 10, 270, 20),
                                 (-4, 7, 1, 180, 45, 315)])
def test_la_posicion_y_la_matriz_van_y_vuelven(pos):
    a = _cubo("a", 3, 4, 5)
    m = mf.matriz(a, pos)
    assert np.allclose(mf.matriz(a, mf.posicion(a, m)), m, atol=1e-6)


@pytest.mark.parametrize("eje", [0, 1, 2])
def test_girar_en_cada_eje_guarda_y_reabre_igual(abrir, tmp_path, eje):
    v, p, c = abrir(z=30)
    c.elegir(PIEZA)
    assert _girar(c, 90, eje) and c.pos[3 + eje] == 90
    vista = mf.caja(c.pieza, c.pos)
    p.aceptar()
    cuerpo = v.doc.estado_en(v.doc.marcador).cuerpos[PIEZA]
    assert np.allclose(geo.caja_envolvente(cuerpo.forma), vista, atol=1e-4)
    ruta = tmp_path / "g.omnicad"
    proyecto.guardar(v.doc, ruta)
    otro = proyecto.abrir(ruta)
    assert np.allclose(geo.caja_envolvente(otro.estado_en(otro.marcador).cuerpos[PIEZA].forma), vista, atol=1e-4)


def test_girar_no_la_sube_ni_la_baja_aunque_pase_la_cama(abrir):
    _v, _p, c = abrir()                                  # 20×20×15 apoyada, sin nada tocado: sobre su centro
    c.elegir(PIEZA)
    assert _girar(c, 45, 0) and np.allclose(c.pos[:3], 0) and c.altura(c.pos) < -4
    assert c.cartel == "" and c.aviso_cama == "Pasa la cama" and c.boton_apoyar_aviso.isVisible()
    assert c.valor_medida() == ("Cuánto giró", "45°")
    assert c.escribir_medida("90") and c.pos[3] == pytest.approx(90) and np.allclose(c.pos[:3], 0)
    _boton(c, c.boton_apoyar_aviso)
    assert c.altura(c.pos) == pytest.approx(0, abs=1e-6) and c.aviso_cama == "" and c.boton_apoyar_aviso.isHidden()


def test_arrastrar_no_salta_una_pieza(abrir):
    v, _p, c = abrir()                                   # la base va de x −20 a 20; la pieza de 70 a 90
    c.elegir(PIEZA)
    _arrastrar_pieza(v, c, -150, 0)
    assert c.pos[0] == -50                               # frena contra la base, no aparece del otro lado


# ---------------------------------------------------------------- Juntar

def _r(clase, p, d=None):
    return mj.rasgo(clase, p, d, clase)


def _llevar(m, p):
    return m[:3, :3] @ p + m[:3, 3]


@pytest.mark.parametrize("a,b,queda", [
    (_r("punto", (1, 2, 3)), _r("punto", (4, 6, 8)), (4, 6, 8)),
    (_r("punto", (1, 2, 3)), _r("linea", (10, 0, 0), (0, 1, 0)), (10, 2, 0)),
    (_r("punto", (1, 2, 3)), _r("plano", (0, 0, 10), (0, 0, 1)), (1, 2, 10)),
    (_r("linea", (1, 2, 3), (0, 1, 0)), _r("punto", (5, 9, 7)), (5, 2, 7)),
    (_r("linea", (1, 2, 3), (1, 0, 0)), _r("linea", (10, 20, 30), (0, 1, 0)), (10, 20, 30)),
    (_r("linea", (1, 2, 3), (0, 0, 1)), _r("plano", (0, 0, 10), (0, 0, 1)), (1, 2, 10)),
    (_r("plano", (1, 2, 3), (1, 0, 0)), _r("punto", (5, 9, 7)), (5, 2, 3)),
    (_r("plano", (1, 2, 3), (1, 0, 0)), _r("plano", (20, 5, 5), (1, 0, 0)), (20, 2, 3)),      # arrima: no centra
])
def test_juntar_cada_combinacion(a, b, queda):
    matrices, _eje = mj.juntar(a, b)
    m = matrices[0]
    assert np.allclose(_llevar(m, a["p"]), queda) and np.isclose(np.linalg.det(m[:3, :3]), 1)
    d = None if a["d"] is None else m[:3, :3] @ a["d"]
    if a["clase"] == "linea" and b["clase"] == "linea":
        assert np.allclose(np.cross(d, b["d"]), 0)
    if a["clase"] == "linea" and b["clase"] == "plano":
        assert np.isclose(d @ b["d"], 0)                                  # acostada sobre la cara
    if a["clase"] == "plano" and b["clase"] == "plano":
        assert np.allclose(d, -b["d"])                                    # enfrentadas
    for otra in matrices:                                                 # todas respetan la unión
        assert b["clase"] != "plano" or np.isclose((_llevar(otra, a["p"]) - b["p"]) @ b["d"], 0)


def test_juntar_una_cara_con_un_borde_se_explica():
    with pytest.raises(ValueError, match="no va contra un borde"):
        mj.juntar(_r("plano", (0, 0, 0), (1, 0, 0)), _r("linea", (0, 0, 0), (0, 1, 0)))


def _iso(v):
    v.visor.vista("iso")
    v.visor.objetivo = np.array([35.0, 0.0, 0.0])
    v.visor.distancia = 250.0
    v.visor.update()
    QApplication.processEvents()


def _tocar(v, punto3d):
    pos = v.visor.proyectar(punto3d)
    _mouse(v, QEvent.MouseButtonPress, pos)
    _mouse(v, QEvent.MouseButtonRelease, pos)
    QApplication.processEvents()


def _pasar(v, punto3d):
    pos = v.visor.proyectar(punto3d)
    QApplication.sendEvent(v.visor, QMouseEvent(QEvent.MouseMove, pos, v.visor.mapToGlobal(pos), Qt.NoButton, Qt.NoButton,
                                                Qt.NoModifier))
    QApplication.processEvents()


def test_juntar_cara_con_cara_muestra_la_previa_y_queda_apoyada(abrir, tmp_path):
    v, p, c = abrir()
    _iso(v)
    c.elegir(PIEZA)
    _boton(c, c.boton_juntar)
    _pasar(v, (76, -4, 15))
    assert c.cartel == "Esta cara" and c.resalte["clase"] == "plano"
    _tocar(v, (76, -4, 15))                                       # paso 1: la cara de arriba de la pieza
    assert c.juntando["a"]["texto"] == "Esta cara" and np.allclose(c.pos, 0)
    _pasar(v, (-8, -5, 10))                                       # paso 2: la cara de arriba de la base
    assert c.previa is not None and np.allclose(c.pos, 0), "la previa no mueve nada todavía"
    assert np.allclose(mf.caja(c.pieza, c.previa), [(-10, -10, 10), (10, 10, 25)], atol=1e-6)
    _tocar(v, (-8, -5, 10))
    assert c.juntando is None and c.union is not None and c.boton_vuelta.isVisible()
    assert np.allclose(mf.caja(c.pieza, c.pos), [(-10, -10, 10), (10, 10, 25)], atol=1e-6)    # apoyada, sin meterse
    _boton(c, c.boton_girar)                                      # 90° sobre la unión
    assert np.allclose(mf.caja(c.pieza, c.pos), [(-10, -10, 10), (10, 10, 25)], atol=1e-6)
    _boton(c, c.boton_vuelta)
    assert np.isclose(c.altura(c.pos), 10, atol=1e-6)             # dada vuelta, sigue apoyada del mismo lado
    vista = mf.caja(c.pieza, c.pos)
    pasos = len(v.doc.operaciones)
    p.aceptar()
    assert len(v.doc.operaciones) == pasos + 1
    ruta = tmp_path / "j.omnicad"
    proyecto.guardar(v.doc, ruta)
    otro = proyecto.abrir(ruta)
    assert np.allclose(geo.caja_envolvente(otro.estado_en(otro.marcador).cuerpos[PIEZA].forma), vista, atol=1e-4)
    v.doc.deshacer()
    assert len(v.doc.operaciones) == pasos


@pytest.mark.parametrize("parte,destino,texto", [
    ((70, -10, 0), (20, -15, 10), "Esta esquina"),
    ((70, -5, 15), (20, -7, 10), "Este borde"),
])
def test_juntar_esquina_y_borde(abrir, parte, destino, texto):
    v, _p, c = abrir()
    _iso(v)
    c.elegir(PIEZA)
    c.juntar()
    _tocar(v, parte)
    a = c.juntando["a"]
    assert a["texto"] == texto
    _pasar(v, destino)
    b = c.resalte
    assert b["texto"] == texto
    _tocar(v, destino)
    assert c.juntando is None, c.cartel
    m = mf.matriz(c.pieza, c.pos)
    if texto == "Esta esquina":
        assert np.allclose(_llevar(m, a["p"]), b["p"], atol=1e-5)
    else:
        assert np.allclose(_llevar(m, a["p"]), b["p"], atol=1e-5) and np.allclose(np.cross(m[:3, :3] @ a["d"], b["d"]), 0)
    assert not any(mf.chocan(c.pieza, c.pos, o) for o in c.otras()) and c.altura(c.pos) >= -1e-6


def test_juntar_con_la_cama_y_esc_sale_solo_de_juntar(abrir):
    v, p, c = abrir(z=30)
    _iso(v)
    c.elegir(PIEZA)
    c.juntar()
    QTest.keyClick(v.visor, Qt.Key_Escape)
    assert v.panel is p and c.juntando is None and not c.boton_juntar.isChecked()
    c.juntar()
    _tocar(v, (76, -4, 45))
    _tocar(v, (50, -60, 0))
    assert np.isclose(c.altura(c.pos), 0, atol=1e-6) and np.isclose(abs(c.pos[3] - 180) % 180, 0, atol=1e-6)


def test_juntar_un_perno_con_su_agujero_queda_concentrico(abrir):
    def agujero(s):
        assert api.llamar(s, "create_cylinder", {"diameter": 8, "height": 10, "name": "broca"})["ok"]
        assert api.llamar(s, "boolean_operation", {"target": "op1.c1", "tools": ["broca"], "operation": "cut"})["ok"]
        assert api.llamar(s, "create_cylinder", {"diameter": 8, "height": 20, "x": -80, "name": "perno"})["ok"]
    _v, _p, c = abrir(extra=agujero)
    perno = next(i for i, cuerpo in c.estado.cuerpos.items() if cuerpo.nombre == "perno")
    c.elegir(perno)
    a = next(r for r in c.rasgos_de(perno)[2] if r["texto"] == "Este redondo")
    b = next(r for r in c.rasgos_de(BASE)[2] if r["texto"] == "Este redondo")
    pos, _union, motivo = c.resultado_de_juntar(a, b)
    assert pos is not None, motivo
    mn, mx = mf.caja(c.pieza, pos)
    assert np.allclose((mn + mx)[:2] / 2, 0, atol=1e-4)


def test_tarjeta_despues_medida_y_enter_aplica_sin_cerrar(abrir):
    v, p, c = abrir()
    c.elegir(PIEZA)

    def teclear(texto):
        for letra in texto:
            QTest.keyClicks(QApplication.focusWidget(), letra)

    def enter():
        QTest.keyClick(QApplication.focusWidget(), Qt.Key_Return)
        QApplication.processEvents()

    campo = p.widgets["dy"]
    campo.setFocus()
    campo.selectAll()
    teclear("35")
    assert np.allclose(c.pos, 0)                                     # se aplica al salir del campo, no con cada tecla
    v.visor.setFocus()
    QApplication.processEvents()
    assert np.allclose(c.pos[:2], (0, 35))
    QTest.mouseClick(c.caja_medida, Qt.LeftButton, pos=c.caja_medida.rect().center())
    QApplication.processEvents()
    teclear("20")
    enter()
    assert not p.cerrando and np.allclose(c.pos[:2], (0, 20))        # sigue para el mismo lado y no cierra
    v.visor.setFocus()                                               # y tecleando directo sobre el dibujo
    teclear("1 cm")
    enter()
    assert not p.cerrando and np.allclose(c.pos[:2], (0, 10))


def test_escrito_mal_en_la_tarjeta_se_explica_en_palabras_simples(abrir):
    _v, p, _c = abrir()
    _c.elegir(PIEZA)
    for mal in ("", "hola"):
        p.widgets["dx"].setText(mal)
        p._calcular_previa()
        assert p.mensaje.text() == "Escribí un número, por ejemplo 20"


def test_la_barra_no_salta_entre_clics(abrir):
    _v, _p, c = abrir()
    c.elegir(PIEZA)
    antes = c.barra.pos()
    for hacer in (lambda: c.girar(90), c.apoyar, lambda: c.girar(90)):
        hacer()
        QApplication.processEvents()
        assert c.barra.pos() == antes


def _barra(c):
    QApplication.processEvents()
    return c.caja_medida.text()


def _escribir_en_tarjeta(p, clave, texto):
    campo = p.widgets[clave]
    campo.setFocus()
    campo.selectAll()
    if not texto:                      # borrar el campo
        campo.clear()
        p._calcular_previa()
    for letra in texto:
        QTest.keyClicks(campo, letra)
        p._calcular_previa()           # como cuando vence la espera entre tecla y tecla
    p.visor.setFocus()                 # al salir del campo se aplica lo escrito
    QApplication.processEvents()


def test_el_numero_dice_lo_mismo_que_la_tarjeta(abrir):
    _v, p, c = abrir()
    c.elegir(PIEZA)
    _girar(c, 90, 2)
    _girar(c, 45, 2)
    assert _barra(c) == "135°" and p.widgets["giro"].text() == "135 deg"
    _escribir_en_tarjeta(p, "giro", "45")
    assert _barra(c) == "45°"
    QTest.mouseClick(c.caja_medida, Qt.LeftButton, pos=c.caja_medida.rect().center())     # con el foco en la medida
    _girar(c, 30, 0)                                                                      # cambia de eje
    assert _barra(c) == "30°"                                # lo girado, aunque la tarjeta reparta distinto el giro
    _escribir_en_tarjeta(p, "rx", "0")
    assert _barra(c) == "0°"
    c.elegir(BASE)
    assert c.caja_medida.isHidden()


def test_doble_clic_en_el_historial_abre_mover_facil(abrir):
    v, p, c = abrir()
    c.elegir(PIEZA)
    c.escribir(np.array([-10.0, 25, 0, 0, 0, 90]))
    p._calcular_previa()
    p.aceptar()
    QApplication.processEvents()
    op = v.doc.operaciones[-1]
    pasos, antes = len(v.doc.operaciones), geo.caja_envolvente(v.doc.estado_final.cuerpos[PIEZA].forma)
    assert op.nombre == "Mover fácil1" and comando_para(op).CLAVE == "mover_facil"

    v.editar_operacion(op.id)
    QApplication.processEvents()
    p = v.panel
    c = p.comando.control
    assert c.pieza.id == PIEZA and np.allclose(c.pos, (-10, 25, 0, 0, 0, 90))
    p.aceptar()                                                  # sin tocar nada queda igual
    assert len(v.doc.operaciones) == pasos and v.doc.operaciones[-1].p == op.p

    v.editar_operacion(op.id)
    QApplication.processEvents()
    p = v.panel
    assert p.etiquetas["dx"].text() == "A la izquierda" and p.widgets["dx"].text() == "10 mm"
    _escribir_en_tarjeta(p, "dx", "-30")                          # en contra de la palabra: 30 a la derecha
    p.aceptar()
    QApplication.processEvents()
    mn, _mx = geo.caja_envolvente(v.doc.estado_final.cuerpos[PIEZA].forma)
    assert len(v.doc.operaciones) == pasos and v.doc.operaciones[-1].id == op.id
    assert np.isclose(mn[0], antes[0][0] + 40, atol=1e-4) and np.isclose(mn[1], antes[0][1], atol=1e-4)


def test_un_mover_comun_o_cambiado_lo_edita_mover_copiar(abrir):
    v, _p, _c = abrir()
    base = {"cuerpos": [PIEZA], "dx": "5 mm"}
    assert comando_para(OpMover("a", "Mover1", **base)).CLAVE != "mover_facil"
    assert comando_para(OpMover("b", "Mover fácil1", **base)).CLAVE == "mover_facil"
    for cambio in ({"dx": "ancho * 2"}, {"pivote_xyz": [0, 0, 0]}, {"componentes": ["c1"]}):
        assert comando_para(OpMover("c", "Mover fácil1", **(base | cambio))).CLAVE != "mover_facil", cambio


def _cara_arriba(c, donde):
    """La cara de arriba de la base, tocada en `donde` (x, y)."""
    cara = next(r for r in c.rasgos_de(BASE)[2] if r["clase"] == "plano" and r["d"][2] > 0.9)
    return cara | {"toque": np.array([donde[0], donde[1], cara["p"][2]])}


def _centro_del_costado(c):
    return next(r for r in c.rasgos_de(PIEZA)[0] if r["texto"] == "El centro de esta cara" and r["d"][0] > 0.9)


def _encima(alto=15, largo=20, ancho=20):
    def poner(s):
        assert api.llamar(s, "create_box", {"length": largo, "width": ancho, "height": alto, "z": 10, "name": "Otra"})["ok"]
    return poner


def test_juntar_va_adonde_se_toco(abrir):
    _v, _p, c = abrir()
    c.elegir(PIEZA)
    for a in (_centro_del_costado(c), next(r for r in c.rasgos_de(PIEZA)[0] if r["texto"] == "Esta esquina"
                                          and r["p"][2] < 1 and r["p"][0] > 80 and r["p"][1] > 0)):
        pos, union, motivo = c.resultado_de_juntar(a, _cara_arriba(c, (8, 4)))
        assert pos is not None, motivo
        assert np.allclose(union[0], (8, 4, 10), atol=0.01), a["texto"]
        assert np.isclose(mf.caja(c.pieza, pos)[0][2], 10, atol=0.01) and c.tocando(pos)


def test_juntar_con_el_lugar_ocupado_busca_al_lado_sobre_la_misma_cara(abrir):
    _v, _p, c = abrir(extra=_encima())
    c.elegir(PIEZA)
    pos, _union, motivo = c.resultado_de_juntar(_centro_del_costado(c), _cara_arriba(c, (0, 0)))
    assert pos is not None, motivo
    mn, mx = mf.caja(c.pieza, pos)
    assert np.isclose(mn[2], 10, atol=0.01), "queda apoyada, no flotando"
    assert not any(mf.chocan(c.pieza, pos, o) for o in c.otras()) and c.tocando(pos)
    assert -20 <= (mn[0] + mx[0]) / 2 <= 20 and -15 <= (mn[1] + mx[1]) / 2 <= 15


def test_juntar_sin_lugar_en_la_cara_no_mueve_y_lo_dice(abrir):
    _v, _p, c = abrir(extra=_encima(largo=90, ancho=80))
    c.elegir(PIEZA)
    a, b = _centro_del_costado(c), _cara_arriba(c, (0, 0))
    assert c.resultado_de_juntar(a, b) == (None, None, "No hay lugar libre en esa cara: no la moví")


def _placa(s):
    assert api.llamar(s, "create_cylinder", {"diameter": 8, "height": 30, "x": 80, "z": -5, "name": "broca"})["ok"]
    assert api.llamar(s, "boolean_operation", {"target": PIEZA, "tools": ["broca"], "operation": "cut"})["ok"]


def test_el_borde_de_una_pieza_con_agujero_son_sus_aristas(abrir, monkeypatch):
    v, _p, c = abrir(extra=_placa)
    capas = {}
    monkeypatch.setattr(v.visor, "set_capa", lambda nombre, datos: capas.__setitem__(nombre, datos))
    c.elegir(PIEZA)
    dibujadas = np.asarray(capas["mover_facil_elegida"][0][1]).reshape(-1, 6)
    propias = {tuple(np.round(s, 3)) for s in np.asarray(c._aristas[PIEZA], float).reshape(-1, 6)}
    assert len(dibujadas) and all(tuple(np.round(s, 3)) in propias for s in dibujadas)


def test_inclinar_apoyada_en_otra_no_la_sube(abrir):
    _v, _p, c = abrir()
    c.elegir(PIEZA)
    c.escribir(np.array([-80.0, 0, 10, 0, 0, 0]))                  # parada sobre la base
    assert not _girar(c, 15, 0) and c.cartel.startswith("No hay lugar para girar")      # se metería: frena
    assert np.allclose(c.pos, [-80, 0, 10, 0, 0, 0])
    c.boton_frenar.setChecked(False)
    assert _girar(c, 15, 0) and np.allclose(c.pos[:3], (-80, 0, 10)) and c.cartel.startswith("Quedó metida")


def _rect_pieza(v, c):
    mn, mx = mf.caja(c.pieza, c.pos)
    q = [v.visor.proyectar((x, y, z)) for x in (mn[0], mx[0]) for y in (mn[1], mx[1]) for z in (mn[2], mx[2])]
    xs, ys = [p.x() for p in q], [p.y() for p in q]
    return QRect(int(min(xs)), int(min(ys)), int(max(xs) - min(xs)), int(max(ys) - min(ys)))


def test_la_barra_tiene_lugar_fijo_y_no_tapa_la_pieza(abrir):
    v, _p, c = abrir()
    lugares = []
    for pieza in (PIEZA, BASE, PIEZA):
        c.elegir(pieza)
        lugares.append(c.barra.pos())
        assert not c.barra.geometry().intersects(_rect_pieza(v, c))
    assert lugares[0] == lugares[1] == lugares[2]
    abajo = lugares[0].y()
    c.elegir(PIEZA)
    c.escribir(np.array([-45.0, -(abajo - v.visor.height() / 2) / v.visor.px_por_mm() - 10, 0, 0, 0, 0]))
    assert c.barra.y() < abajo and not c.barra.geometry().intersects(_rect_pieza(v, c))


def test_tocar_en_un_agujero_gira_desde_su_centro(abrir):
    v, _p, c = abrir(extra=_placa)
    c.elegir(PIEZA)
    _toque(v, v.visor.proyectar((82.5, 1.5, 15)))
    assert c.parte["tipo"] == "punto" and np.allclose(c.eje_de_la_parte()[0][:2], (80, 0), atol=0.01)


@pytest.mark.parametrize("escrito", ["", "0", "-5", "1e9", "hola"])
def test_valores_raros_en_cada_campo(abrir, escrito, monkeypatch):
    _v, p, c = abrir()
    c.elegir(PIEZA)
    fallas = []
    monkeypatch.setattr(sys, "excepthook", lambda *e: fallas.append(e))
    for clave in ("dx", "dy", "altura", "giro", "rx", "ry"):
        _escribir_en_tarjeta(p, clave, escrito)
        if escrito in ("", "hola", "1e9") or (escrito == "-5" and clave == "altura"):
            assert p.mensaje.text() and not p.boton_ok.isEnabled(), clave
        c.escribir(np.zeros(6))
        p._calcular_previa()
    for modo in ("plano", "altura", "giro"):
        c.parte = None
        c.modo = modo
        aplicado = c.escribir_medida(escrito)
        assert aplicado == (escrito in ("0", "-5") and not (modo == "altura" and escrito == "-5")), modo
        assert aplicado or c.cartel
        c.escribir(np.zeros(6))
    assert not fallas


def _perforadas(s):
    """La Base y la Pieza en el aire (así abajo también está libre), con un agujero de arriba abajo y otro de lado."""
    def agujero(cuerpo, nombre, d, largo, x, y, z, acostado):
        assert api.llamar(s, "create_cylinder", {"diameter": d, "height": largo, "name": nombre})["ok"]
        if acostado:
            assert api.llamar(s, "move_body", {"body": nombre, "rotate": [0, 90, 0]})["ok"]
        assert api.llamar(s, "move_body", {"body": nombre, "translate": [x, y, z]})["ok"]
        assert api.llamar(s, "boolean_operation", {"target": cuerpo, "tools": [nombre], "operation": "cut"})["ok"]
    for cuerpo in (BASE, PIEZA):
        assert api.llamar(s, "move_body", {"body": cuerpo, "translate": [0, 0, 40]})["ok"]
    agujero(BASE, "v1", 6, 30, 10, 7, 35, False)
    agujero(BASE, "h1", 4, 60, 0, -7, 15, True)
    agujero(PIEZA, "v2", 6, 40, 85, 4, 30, False)
    agujero(PIEZA, "h2", 4, 40, 80, -4, 27, True)


def _partes(c, ident):
    """{(lado, clase): rasgo} de una pieza: costado (+X), arriba y abajo."""
    puntos, lineas, caras = c.rasgos_de(ident)
    mn, mx = mf.caja(c.preparar(ident), np.zeros(6))
    r = {}
    for lado, eje, valor, sentido in (("costado", 0, mx[0], 1), ("arriba", 2, mx[2], 1), ("abajo", 2, mn[2], -1)):
        en_lado = lambda x, eje=eje, valor=valor: np.all(np.abs(np.atleast_2d(x)[:, eje] - valor) < 1e-3)  # noqa: E731
        r[lado, "punto"] = next(p for p in puntos if p["texto"] == "Esta esquina" and en_lado(p["p"]))
        r[lado, "arista"] = next(x for x in lineas if x["texto"] == "Este borde" and en_lado(x["dibujo"]))
        r[lado, "cara"] = next(x for x in caras if x["clase"] == "plano" and x["d"][eje] * sentido > 0.9)
        r[lado, "centro de cara"] = next(p for p in puntos if p["texto"] == "El centro de esta cara"
                                        and p["d"][eje] * sentido > 0.9)
        r[lado, "agujero"] = next(p for p in puntos if p["texto"] == "El centro del agujero" and en_lado(p["p"]))
    return r


def test_juntar_todas_las_combinaciones_con_el_destino_libre(abrir):
    _v, _p, c = abrir(extra=_perforadas)
    c.elegir(PIEZA)
    origenes, destinos = _partes(c, PIEZA), _partes(c, BASE)
    cama = np.array([-90.0, 0, 0])
    destinos["cama", "cama"] = mj.rasgo("plano", cama, (0, 0, 1), "La cama") | {"toque": cama}
    fallas = []
    for ka, a in origenes.items():
        for kb, b in destinos.items():
            pos, union, aviso = c.resultado_de_juntar(a, b)
            if pos is None:
                if not (ka[1] == "cara" and kb[1] == "arista"):            # eso no se junta, y lo dice
                    fallas.append((ka, kb, aviso))
                continue
            if any(mf.chocan(c.pieza, pos, o, 0.15) for o in c.otras()) or c.altura(pos) < -0.01:
                fallas.append((ka, kb, "quedó metida"))
            elif "cara" in ka[1] and "cara" in kb[1]:                      # apoyada cara con cara
                if not c.tocando(pos) and kb[0] != "cama":
                    fallas.append((ka, kb, "no se tocan"))
                elif kb[1] == "centro de cara" and not np.allclose(union[0], b["p"], atol=0.01):
                    fallas.append((ka, kb, "no quedó centrada"))
    assert not fallas, f"{len(fallas)}: {fallas[:20]}"


def test_copiar_una_pieza_recien_corrida_no_la_deja_metida(abrir):
    _v, _p, c = abrir()
    c.elegir(PIEZA)
    for corrida in ((0, 0), (4, 0), (-6, 3), (0, -20)):
        c.poner_copia(False)
        c.escribir(np.array([*corrida, 0, 0, 0, 0], float))
        c.poner_copia(True)
        assert not mf.chocan(c.pieza, c.pos, c.pieza, -mf.CERCA), corrida
        c.poner_copia(False)
        assert np.allclose(c.pos[:2], corrida), "al sacar «Copiar» vuelve adonde estaba"


def test_centro_de_cara_a_centro_de_cara_apoya_y_centra_sobre_la_cama(abrir):
    _v, _p, c = abrir()
    c.elegir(PIEZA)
    destino = next(r for r in c.rasgos_de(BASE)[0] if r["texto"] == "El centro de esta cara" and r["d"][2] > 0.9)
    pos, union, aviso = c.resultado_de_juntar(_centro_del_costado(c), destino)
    assert pos is not None and not aviso
    assert np.allclose(union[0], (0, 0, 10), atol=0.01) and c.tocando(pos)
    mn, mx = mf.caja(c.pieza, pos)
    assert np.allclose((mn + mx)[:2] / 2, 0, atol=0.01) and np.isclose(mn[2], 10, atol=0.01)


# ---------------------------------------------------------------- girar no sube ni baja («que quede en el lugar»)
@pytest.mark.parametrize("apoyo,dx", [(0, 0), (10, -80)])                  # en la cama / parada sobre la base
@pytest.mark.parametrize("pivote", [False, True])
def test_el_clavo_queda_quieto_en_todo_el_giro_y_vuelve_igual(abrir, apoyo, dx, pivote):
    _v, _p, c = abrir()
    c.elegir(PIEZA)
    c.escribir(np.array([dx, 0.0, apoyo, 0, 0, 0]))
    c.boton_frenar.setChecked(False)
    clavo = mf.caja(c.pieza, c.pos)[1] if pivote else c.centro()
    local = np.linalg.inv(mf.matriz(c.pieza, c.pos)) @ (*clavo, 1)
    antes = c.pos.copy()
    for grados in (-15, -15, -15, 15, 15, 15):
        assert c.girar(grados, clavo, (1, 0, 0)), c.cartel
        assert np.allclose(mf.matriz(c.pieza, c.pos) @ local, (*clavo, 1), atol=1e-6), (grados, c.pos)
    assert np.array_equal(c.pos, antes), c.pos


def test_girar_escrito_en_la_medida_y_en_la_tarjeta_no_la_sube(abrir):
    _v, p, c = abrir()
    c.elegir(PIEZA)
    _girar(c, 15, 0)
    for texto in ("45", "0"):
        assert c.escribir_medida(texto) and np.allclose(c.pos[:3], 0, atol=1e-6), texto
    assert np.allclose(c.pos, 0, atol=1e-5)
    for texto in ("1", "18", "0"):
        _escribir_en_tarjeta(p, "rx", texto)
        assert np.allclose(c.pos[:3], 0, atol=1e-6), (texto, c.pos)
    assert np.allclose(c.pos, 0, atol=1e-5)


def test_la_que_empezo_en_el_aire_gira_en_su_lugar(abrir):
    _v, _p, c = abrir()
    c.elegir(PIEZA)
    c.escribir(np.array([0.0, 0, 30, 0, 0, 0]))
    assert _girar(c, 45, 0) and np.allclose(c.pos[:3], (0, 0, 30)) and c.aviso_cama == "Quedó en el aire"
    assert _girar(c, -45, 0) and np.allclose(c.pos, [0, 0, 30, 0, 0, 0], atol=1e-5)
    c.escribir(np.array([0.0, 0, 1, 0, 0, 0]))                    # tan baja que el giro la hace pasar la cama
    assert _girar(c, 45, 0) and c.pos[2] == pytest.approx(1) and c.aviso_cama == "Pasa la cama"


# ---------------------------------------------------------------- B-2600: lo que se hizo, sin negativos
def _fila(p, clave):
    return p.etiquetas[clave].text(), p.widgets[clave].text()


def test_sin_negativos_la_palabra_dice_el_lado(abrir):
    _v, p, c = abrir()
    c.elegir(PIEZA)
    c.escribir(np.array([-29.0, -12, 0, 0, 0, 0]))
    assert _fila(p, "dx") == ("A la izquierda", "29 mm")
    assert _fila(p, "dy") == ("Hacia adelante", "12 mm")
    p._calcular_previa()
    assert np.allclose(c.pos[:2], [-29, -12]), "leer la tarjeta no cambia el lado"
    _escribir_en_tarjeta(p, "dx", "40")
    assert c.pos[0] == -40
    _escribir_en_tarjeta(p, "dx", "-5")                    # en contra de la palabra: pasa al otro lado
    assert c.pos[0] == 5
    c.completar()
    assert _fila(p, "dx") == ("A la derecha", "5 mm")


@pytest.mark.parametrize("eje,grados,clave,fila,al_derecho", [
    (0, 30, "rx", "Inclinada hacia adelante", "Inclinada hacia adelante"),
    (0, -30, "rx", "Inclinada hacia atrás", "Inclinada hacia adelante"),
    (1, -15, "ry", "Inclinada a la izquierda", "Inclinada a la derecha"),
    (2, 15, "giro", "Giro a la izquierda", "Giro a la izquierda"),
    (2, -15, "giro", "Giro a la derecha", "Giro a la izquierda")])
def test_el_numero_y_la_tarjeta_dicen_el_lado(abrir, eje, grados, clave, fila, al_derecho):
    v, p, c = abrir()
    c.elegir(PIEZA)
    _girar(c, grados, eje)
    numero_ = abs(grados)
    assert _barra(c) == f"{grados % 360}°" and _fila(p, clave) == (fila, f"{numero_} deg")      # el número, de 0 a 360
    if clave != "giro":
        assert p.seccion.resumen.text() == f"{fila}: {numero_} deg"
    assert c.escribir_medida("40") and _barra(c) == "40°" and _fila(p, clave) == (al_derecho, "40 deg")
    p.aceptar()
    assert v.panel is None


def test_la_barra_muestra_lo_girado_con_dos_giros(abrir):
    _v, _p, c = abrir()
    c.elegir(PIEZA)
    _girar(c, 45, 2)
    for _ in range(3):
        _girar(c, 15, 1)
    assert _barra(c) == "45°"


def test_volver_cambiando_de_eje_deja_la_cuenta_en_cero(abrir):
    _v, _p, c = abrir()
    c.elegir(PIEZA)
    for grados, eje in ((-30, 0), (15, 1), (-15, 1), (30, 0)):
        _girar(c, grados, eje)
    assert _barra(c) == "0°" and np.allclose(c.pos, 0, atol=1e-5)
    c.subir(1)
    _girar(c, 15, 0)
    assert _barra(c) == "15°"


# ---------------------------------------------------------------- B-2601: la flecha sigue la perpendicular del lado
def _rodar(v, grados):
    a, R = np.radians(grados), v.visor.R.copy()
    v.visor.R = np.array([np.cos(a) * R[0] + np.sin(a) * R[1], np.cos(a) * R[1] - np.sin(a) * R[0], R[2]])
    v.visor.camara_cambiada.emit()
    QApplication.processEvents()


@pytest.mark.parametrize("rodado", [0, 40, -90])
def test_la_flecha_sigue_al_lado_con_la_vista_rodada(abrir, rodado):
    v, _p, c = abrir()
    v.visor.vista("iso")
    v.visor.objetivo = np.array([35.0, 0, 20])
    c.elegir(PIEZA)
    _rodar(v, rodado)
    _toque(v, v.visor.proyectar((85, 3, 15)))
    centro = np.array([80.0, 0, 15])
    z = v.visor.proyectar(centro + (0, 0, 10)) - v.visor.proyectar(centro)
    base, punta = c.asas["flecha"]
    u, z = np.array([(punta - base).x(), (punta - base).y()]), np.array([z.x(), z.y()])
    assert u @ z / np.linalg.norm(u) / np.linalg.norm(z) == pytest.approx(1, abs=1e-3)
    assert c.que_hay((base + punta) / 2)[0] == "flecha"
    _asa(v, c, "flecha", mm=20)
    assert c.pos[2] == pytest.approx(20)


@pytest.mark.parametrize("ancho", [1280, 1400])
def test_la_barra_con_el_nombre_largo_no_queda_detras_de_ningun_panel(abrir, ancho):
    v, _p, c = abrir()
    v.resize(ancho, 720)
    QApplication.processEvents()
    c.elegir(PIEZA)
    _girar(c, -30, 0)
    for arriba in (False, True):
        v.visor.objetivo = np.array([35.0, -60.0 if arriba else 60.0, 0.0])      # la pieza abajo: la barra va arriba
        v.visor.camara_cambiada.emit()
        QApplication.processEvents()
        tapan = [r for r in c._cubierto() if r.intersects(c.barra.geometry())]
        assert not tapan and v.visor.rect().contains(c.barra.geometry()), (c.barra.geometry(), tapan)


def test_en_el_numero_un_negativo_gira_para_el_otro_lado_y_se_lee_de_0_a_360(abrir):
    _v, _p, c = abrir()
    c.elegir(PIEZA)
    _girar(c, 30, 0)
    assert c.escribir_medida("-45") and c.girado == pytest.approx(315) and _barra(c) == "315°"
    assert c.escribir_medida("10") and c.girado == pytest.approx(10)


# ---------------------------------------------------------------- ↶, Ctrl+Z y la barra
def _ctrl_z(v, donde=None):
    donde = donde or v.visor
    donde.setFocus()
    QTest.keyClick(donde, Qt.Key_Z, Qt.ControlModifier)
    QApplication.processEvents()


def test_la_barra_tiene_los_botones_aprobados_y_el_resto_en_mas(abrir):
    v, _p, c = abrir()
    c.elegir(PIEZA)
    textos = [b.text() for b in c.barra.findChildren(QToolButton)]
    assert textos[-5:] == ["Girar 90°", "Llevar a…", "Copiar", "↶", "Más…"]
    assert [a.text() for a in c.mas.actions()] == ["Apoyar", "Dar vuelta", "Unir", "Girar desde el centro",
                                                   "Frenar al tocar", "Como estaba"]
    assert all(b.toolTip() for b in c.barra.findChildren(QToolButton)) and all(a.toolTip() for a in c.mas.actions())
    _boton(c, c.boton_mas)
    assert c.mas.isVisible()
    c.mas.hide()


def test_ctrl_z_y_el_boton_deshacen_un_gesto_sin_cerrar(abrir):
    v, p, c = abrir()
    c.elegir(PIEZA)
    assert not c.boton_deshacer.isEnabled()
    _arrastrar_pieza(v, c, 5, 30)
    _boton(c, c.boton_girar)
    _arrastrar_pieza(v, c, 5, 0)
    assert np.allclose(c.pos, [10, 30, 0, 0, 0, 90])
    _ctrl_z(v)
    assert v.panel is p and np.allclose(c.pos, [5, 30, 0, 0, 0, 90])
    _boton(c, c.boton_deshacer)
    assert np.allclose(c.pos, [5, 30, 0, 0, 0, 0]) and p.valores["giro"] == "0 deg"
    v._deshacer()                                       # el botón Deshacer de la ventana hace lo mismo
    assert v.panel is p and np.allclose(c.pos, 0) and not c.boton_deshacer.isEnabled()
    pasos = len(v.doc.operaciones)
    _ctrl_z(v)                                          # sin nada que deshacer: como siempre, cierra la tarjeta
    assert v.panel is None and len(v.doc.operaciones) == pasos


def test_deshacer_un_numero_escrito_la_tarjeta_y_copiar(abrir):
    v, p, c = abrir()
    c.elegir(PIEZA)
    _toque(v, v.visor.proyectar((85, 3, 15)))
    c.caja_medida.setFocus()
    c.caja_medida.setText("12")
    c.caja_medida.setModified(True)
    QTest.keyClick(c.caja_medida, Qt.Key_Return)
    assert c.pos[2] == pytest.approx(12)
    _escribir_en_tarjeta(p, "dx", "25")                 # dos teclas, un solo gesto
    _boton(c, c.boton_copiar)
    assert c.copiar
    _ctrl_z(v)
    assert not c.copiar and not c.boton_copiar.isChecked() and c.pos[0] == pytest.approx(25)
    _ctrl_z(v)
    assert c.pos[0] == 0 and c.pos[2] == pytest.approx(12)
    _ctrl_z(v, c.caja_medida)                           # con el foco en el número
    assert v.panel is p and np.allclose(c.pos, 0)


def test_como_estaba_se_puede_deshacer_y_frenar_se_puede_apagar(abrir):
    v, _p, c = abrir()
    c.elegir(PIEZA)
    _arrastrar_pieza(v, c, -150, 0)
    assert c.pos[0] == -50
    _boton(c, c.boton_inicio)
    assert np.allclose(c.pos, 0) and c.cartel == "Como estaba"
    _boton(c, c.boton_deshacer)
    assert c.pos[0] == -50
    _boton(c, c.boton_inicio)
    c.boton_frenar.setChecked(False)
    _arrastrar_pieza(v, c, -80, 0)
    assert c.pos[0] == -80                              # se mete en la base: el freno está apagado


# ---------------------------------------------------------------- Llevar a…
def test_llevar_con_algo_ya_tocado_pide_solo_el_destino(abrir):
    v, _p, c = abrir()
    _iso(v)
    c.elegir(PIEZA)
    _tocar(v, (70, -10, 0))                                        # la esquina de abajo, con su asa
    assert c.parte["tipo"] == "punto"
    _boton(c, c.boton_juntar)
    assert c.juntando["a"]["texto"] == "Esta esquina" and c.asas is None
    assert [t for t, _d in c.carteles if t.startswith("2 de 2")]
    _pasar(v, (20, -15, 10))
    assert c.cartel == "Esquina con esquina" and c.fantasma is not None and np.allclose(c.pos, 0)
    assert np.allclose(c.marca, (20, -15, 10), atol=1e-5)
    _tocar(v, (20, -15, 10))
    assert c.juntando is None and c.fantasma is None and c.cartel == "Esquina con esquina"
    assert np.allclose(_llevar(mf.matriz(c.pieza, c.pos), np.array((70, -10, 0))), (20, -15, 10), atol=1e-5)
    _boton(c, c.boton_deshacer)
    assert np.allclose(c.pos, 0)


def test_llevar_un_lado_sobre_la_cama_y_al_medio_de_un_agujero(abrir):
    def base_con_agujero(s):
        assert api.llamar(s, "create_cylinder", {"diameter": 12, "height": 30, "x": 0, "z": -5, "name": "broca"})["ok"]
        assert api.llamar(s, "boolean_operation", {"target": BASE, "tools": ["broca"], "operation": "cut"})["ok"]

    v, _p, c = abrir(extra=base_con_agujero)
    _iso(v)
    c.elegir(PIEZA)
    c.juntar()
    _tocar(v, (70, -10, 15))
    _pasar(v, (1.5, 1.5, 10))                                      # adentro del agujero, lejos de su borde y centro
    assert c.cartel == "Esquina con agujero"
    _tocar(v, (1.5, 1.5, 10))
    assert np.allclose(_llevar(mf.matriz(c.pieza, c.pos), np.array((70, -10, 15)))[:2], (0, 0), atol=1e-5)


# ---------------------------------------------------------------- redondas, chicas y con cientos de bordes
def _forma(tipo, **args):
    """Suma otra forma detrás de la pieza (queda como el último cuerpo)."""
    def hacer(s):
        r = api.llamar(s, tipo, {"x": 40, "y": 40} | args)
        assert r["ok"], r
    return hacer


def _ultimo(v):
    return list(v.doc.estado_final.cuerpos)[-1]


@pytest.mark.parametrize("tipo,args,toque", [("create_cylinder", {"diameter": 20, "height": 15}, (40, 37, 15)),
                                             ("create_cylinder", {"diameter": 20, "height": 15}, (46, 32, 7)),
                                             ("create_sphere", {"diameter": 20}, (44, 34, 0))])
def test_una_pieza_redonda_siempre_tiene_que_tocar(abrir, tipo, args, toque):
    v, _p, c = abrir(extra=_forma(tipo, **args))
    _iso(v)
    ident = _ultimo(v)
    c.elegir(ident)
    mn, mx = mf.caja(c.pieza, c.pos)
    if tipo == "create_sphere":                          # un punto de la esfera que mira a la cámara, lejos de su costura
        centro = (mn + mx) / 2
        toque = centro + 10 * np.array([0.35, -0.75, 0.55]) / np.linalg.norm([0.35, -0.75, 0.55])
    _tocar(v, toque)
    assert c.parte is not None and c.parte["tipo"] == "lado" and c.asas["flecha"] and c.asas["arco"], c.parte
    _asa(v, c, "arco", px=(3, 12))
    assert not np.allclose(c.pos, 0)


def test_el_borde_redondo_gira_sobre_el_eje_del_circulo(abrir):
    v, _p, c = abrir(extra=_forma("create_cylinder", diameter=20, height=15))
    _iso(v)
    c.elegir(_ultimo(v))
    _tocar(v, (40 + 10 * np.cos(-1.9), 40 + 10 * np.sin(-1.9), 15))
    assert c.parte["tipo"] == "circulo"
    punto, u = c.eje_de_la_parte()
    assert np.allclose(punto, (40, 40, 15)) and np.allclose(np.abs(u), (0, 0, 1))


def test_una_pieza_de_pocos_pixeles_ofrece_los_lados_de_su_caja(abrir):
    v, _p, c = abrir(length=4, width=4, height=3)
    _iso(v)
    c.elegir(PIEZA)
    _tocar(v, (82, -2, 3))                               # una esquina: tan chica que vale como un lado
    assert c.parte["tipo"] == "lado"
    c.tocar_parte(None)
    _arrastrar(v, v.visor.proyectar((80.5, 0, 3)), v.visor.proyectar((80.5, 30, 3)))
    assert c.pos[1] == pytest.approx(30, abs=1) and c.parte is None


def test_con_cientos_de_bordes_se_puede_tocar_sin_demoras(abrir):
    def placa(s):
        assert api.llamar(s, "create_box", {"length": 70, "width": 70, "height": 3, "x": 40, "y": 70})["ok"]
        pieza = list(s.doc.estado_final.cuerpos)[-1]
        agujas = []
        for i in range(10):
            for j in range(10):
                r = api.llamar(s, "create_cylinder", {"diameter": 4, "height": 9, "x": 9 + 7 * i, "y": 39 + 7 * j,
                                                      "z": -3, "name": f"a{i}_{j}"})
                assert r["ok"]
                agujas.append(f"a{i}_{j}")
        assert api.llamar(s, "boolean_operation", {"target": pieza, "tools": agujas, "operation": "cut"})["ok"]

    v, _p, c = abrir(extra=placa)
    _iso(v)
    ident = _ultimo(v)
    c.elegir(ident)
    _pasar(v, (12.5, 42.5, 3))                          # la primera vez arma las partes
    empieza = time.perf_counter()
    for k in range(30):
        _pasar(v, (12.5 + k, 42.5, 3))
    assert (time.perf_counter() - empieza) / 30 < UMBRALES["bloqueo_ui_ms"] / 1000
    assert len(c.rasgos_de(ident)[1]) > 300
    _tocar(v, (75, 35, 3))
    assert c.parte["tipo"] == "punto" and c.asas["arco"]


# ---------------------------------------------------------------- pieza, conjunto, varias y las dos puertas
def _conjunto(s):
    """La Pieza y una tapa al lado quedan en un componente «Tapa»; la base queda suelta."""
    assert api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 5, "x": 110, "name": "tapita"})["ok"]
    r = api.llamar(s, "create_component", {"name": "Tapa", "bodies": [PIEZA, "tapita"]})
    assert r["ok"], r


def _tapa(c):
    return next(i for i in c.piezas if i not in (BASE, PIEZA))


def test_en_un_conjunto_el_primer_toque_es_todo_y_el_segundo_solo_esa(abrir):
    v, p, c = abrir(extra=_conjunto)
    _iso(v)
    _tocar(v, (76, -4, 15))
    assert sorted(c.grupo) == sorted([PIEZA, _tapa(c)]) and c.comp and c.parte["tipo"] == "lado"
    assert "Se mueven las 2 piezas. Tocá otra vez para mover solo esta." in [t for t, _d in c.carteles]
    assert c.boton_que.text() == "Mover: Tapa ▾"                  # el nombre real, que entra
    _tocar(v, (74, 4, 15))
    assert c.grupo == [PIEZA] and c.comp is None and c.parte["tipo"] == "lado"
    assert c.boton_que.text() == "Mover: La pieza ▾"


@pytest.mark.parametrize("copiar", [False, True])
def test_mover_el_conjunto_guarda_lo_que_se_vio_y_se_vuelve_a_editar(abrir, tmp_path, copiar):
    v, p, c = abrir(extra=_conjunto)
    _iso(v)
    tapa = _tapa(c)
    antes = _caja(v, tapa)
    _tocar(v, (76, -4, 15))
    if copiar:
        _boton(c, c.boton_copiar)
        c.escribir(np.zeros(6))
    c.girar(90, c.centro(), (0, 0, 1))                              # alrededor del medio del conjunto
    c.escribir(c.pos + (0, 40, 0, 0, 0, 0))
    assert set(v.visor.transformaciones) == {PIEZA, tapa}
    vistas = {i: v.visor.transformaciones[i] for i in c.grupo}
    p.aceptar()
    QApplication.processEvents()
    op = v.doc.operaciones[-1]
    assert op.TIPO == "mover" and op.p["componentes"] and not op.p["cuerpos"] and op.p["copiar"] == copiar
    cuerpos = v.doc.estado_en(v.doc.marcador).cuerpos
    nuevos = [i for i in cuerpos if i not in (BASE, PIEZA, tapa)] if copiar else [PIEZA, tapa]
    assert len(nuevos) == 2
    m = vistas[tapa]
    esperado = np.sort(antes @ m[:3, :3].T + m[:3, 3], axis=0)
    cajas = [_caja(v, i) for i in nuevos]
    assert any(np.allclose(q, esperado, atol=1e-2) for q in cajas), (esperado, cajas)
    assert comando_para(op) is CATALOGO["mover_facil"]
    ruta = tmp_path / "c.omnicad"
    proyecto.guardar(v.doc, ruta)
    assert proyecto.abrir(ruta).operaciones[-1].p == op.p
    v.editar_operacion(op.id)
    QApplication.processEvents()
    c2 = v.panel.comando.control
    assert c2.comp and len(c2.grupo) == 2 and c2.copiar == copiar and np.isclose(c2.pos[5], 90)
    v.panel.aceptar()
    assert v.doc.operaciones[-1].p == op.p                          # aceptar sin tocar no cambia nada


def test_varias_piezas_elegidas_van_juntas(abrir):
    v, p, c = abrir()
    p.cancelar()
    v.seleccionar_cuerpos([BASE, PIEZA])
    p = v.ejecutar_comando(CATALOGO["mover_facil"]())
    QApplication.processEvents()
    c = p.comando.control
    assert sorted(c.grupo) == [BASE, PIEZA] and c.boton_que.text() == "Mover: 2 piezas ▾"
    antes = {i: _caja(v, i) for i in (BASE, PIEZA)}
    c.escribir(np.array([0.0, 30, 0, 0, 0, 0]))
    p.aceptar()
    assert sorted(v.doc.operaciones[-1].p["cuerpos"]) == [BASE, PIEZA]
    for i in (BASE, PIEZA):
        assert np.allclose(_caja(v, i), antes[i] + (0, 30, 0), atol=1e-3)


def test_ctrl_clic_suma_y_saca_piezas(abrir):
    v, _p, c = abrir()
    c.elegir(PIEZA)
    pos = v.visor.proyectar((0, 0, 10))
    for tipo in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease):
        _mouse(v, tipo, pos, mods=Qt.ControlModifier)
    assert sorted(c.grupo) == [BASE, PIEZA]
    for tipo in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease):
        _mouse(v, tipo, pos, mods=Qt.ControlModifier)
    assert c.grupo == [PIEZA]


def _menu(c):
    c.armar_menu_que()
    return {a.text(): a for a in c.menu_que.actions()}


def test_el_menu_mover_dice_por_que_no_en_gris(abrir):
    v, _p, c = abrir()
    c.elegir(PIEZA)
    m = _menu(c)
    assert list(m) == ["La pieza", "El conjunto", "Solo este lado", "El dibujo"]
    assert m["La pieza"].isEnabled() and not m["El conjunto"].isEnabled()
    assert m["El conjunto"].toolTip() == "No disponible: esta pieza no está en un conjunto"
    assert m["Solo este lado"].toolTip() == "No disponible: primero tocá un lado plano"
    assert m["El dibujo"].toolTip() == "No disponible: esta pieza no salió de un dibujo"
    _arrastrar_pieza(v, c, 5, 30)
    assert all(a.toolTip().startswith("No disponible") for a in _menu(c).values())
    c.abrir_que()
    assert c.menu_que.isVisible()
    c.menu_que.hide()


def test_solo_este_lado_abre_pulsar_tirar_con_ese_lado(abrir):
    v, _p, c = abrir()
    _iso(v)
    c.elegir(PIEZA)
    _tocar(v, (76, -4, 15))
    _menu(c)["Solo este lado"].trigger()
    QTest.qWait(50)
    assert v.panel.comando.CLAVE == "pulsar_tirar"
    elegidos = v.panel.valores["objetos"]
    assert len(elegidos) == 1 and elegidos[0]["ref"]["tipo"] == "cara" and elegidos[0]["ref"]["cuerpo"] == PIEZA


def test_el_dibujo_abre_el_boceto_con_mover(abrir):
    def dibujada(s):
        assert api.llamar(s, "create_sketch", {"plane": "XY", "name": "dibujo"})["ok"]
        assert api.llamar(s, "draw_rectangle", {"sketch": "dibujo", "x1": 20, "y1": 30, "x2": 40, "y2": 40})["ok"]
        r = api.llamar(s, "extrude", {"sketch": "dibujo", "distance": 5})
        assert r["ok"], r

    v, _p, c = abrir(extra=dibujada)
    c.elegir(_ultimo(v))
    _menu(c)["El dibujo"].trigger()
    QTest.qWait(50)
    assert v.panel is None and v.modo_boceto.activo and v.modo_boceto.lienzo.herramienta == "mover"


def test_tocar_afuera_saca_el_asa_sin_mover(abrir):
    v, _p, c = abrir()
    _iso(v)
    c.elegir(PIEZA)
    _tocar(v, (76, -4, 15))
    assert c.parte is not None
    _tocar(v, (40, -60, 0))                                          # la cama vacía
    assert c.parte is None and not c.asas and not c.pendiente()


@pytest.mark.parametrize("azimut,elevacion", [(40, 30), (170, 60), (-100, 20)])
def test_con_la_camara_girada_se_toca_lo_que_se_ve(abrir, azimut, elevacion):
    v, _p, c = abrir()
    c.elegir(PIEZA)
    _iso(v)
    v.visor.azimut, v.visor.elevacion = azimut, elevacion
    v.visor.camara_cambiada.emit()
    QTest.qWait(20)
    ojo = -np.array(v.visor.rayo(v.visor.proyectar((80, 0, 7.5)))[1])  # de la pieza hacia quien mira
    k = int(np.argmax(np.abs(ojo[:2])))                              # el costado que más se ve
    centro = np.array([80.0, 0, 7.5])
    centro[k] += np.sign(ojo[k]) * 10
    _tocar(v, tuple(centro + (3 * (k == 1), 3 * (k == 0), 0)))
    assert c.parte["tipo"] == "lado" and np.isclose(c.parte["r"]["d"][k], np.sign(ojo[k]))
    assert c.asas["flecha"] and c.asas["arco"]


@pytest.mark.parametrize("ancho,alto", [(1280, 720), (1400, 850)])
def test_la_barra_no_queda_detras_del_navegador_con_letra_grande(abrir, ancho, alto):
    v, _p, c = abrir()
    v.resize(ancho, alto)
    c.barra.setStyleSheet("QToolButton { font-size: 20px; padding: 6px 14px; }")    # como con la letra al 150 %
    QTest.qWait(50)
    c.elegir(PIEZA)
    _iso(v)
    c.refrescar()
    assert not [r for r in c._cubierto() if r.intersects(c.barra.geometry())], (c.barra.geometry(), c._cubierto())


@pytest.mark.parametrize("vista,punto", [("frente", (83, -10, 7)), ("derecha", (90, 3, 7)), ("arriba", (83, 3, 15))])
def test_en_las_vistas_rectas_el_asa_esta_a_la_vista(abrir, vista, punto):
    v, _p, c = abrir()
    c.elegir(PIEZA)
    v.visor.vista(vista)
    v.visor.objetivo, v.visor.distancia = np.array([50.0, 0, 5]), 250.0
    v.visor.camara_cambiada.emit()
    QTest.qWait(400)                                                 # la vista llega animada
    _tocar(v, punto)
    assert c.parte["tipo"] == "lado" and c.asas["flecha"] is None       # apunta a la cámara: no se ofrece
    pts = c.asas["arco"]
    assert max(np.hypot(q.x() - pts[0].x(), q.y() - pts[0].y()) for q in pts) > 40


def test_editar_no_pierde_la_pieza_del_paso_que_quedo_oculta(abrir):
    v, p, c = abrir()
    c.elegir(BASE, ids=[BASE, PIEZA])
    c.escribir(np.array([0.0, 30, 0, 0, 0, 0]))
    p.aceptar()
    op = v.doc.operaciones[-1]
    v.mostrar_elementos([BASE], False)
    v.editar_operacion(op.id)
    QApplication.processEvents()
    c = v.panel.comando.control
    assert c.grupo == [PIEZA] and sorted(c.todos) == [BASE, PIEZA]
    c.escribir(c.pos + (5, 0, 0, 0, 0, 0))
    v.panel.aceptar()
    assert sorted(v.doc.operaciones[-1].p["cuerpos"]) == [BASE, PIEZA]


def test_ctrl_z_en_medio_de_un_arrastre_no_cierra_la_herramienta(abrir):
    v, p, c = abrir()
    c.elegir(PIEZA)
    _iso(v)
    pos = v.visor.proyectar((80, 0, 15))
    _mouse(v, QEvent.MouseButtonPress, pos)
    _mouse(v, QEvent.MouseMove, pos + QPointF(40, 0))
    v._deshacer()
    assert v.panel is p
    _mouse(v, QEvent.MouseButtonRelease, pos + QPointF(40, 0))

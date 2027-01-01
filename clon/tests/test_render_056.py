# -*- coding: utf-8 -*-
"""Fallas del espacio Render de la auditoría del 31/12 (B-2523 a B-2530)."""
import io

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QToolButton

from omnicad import api
from omnicad.api import atajos
from omnicad.nucleo import render_cpu as rc
from omnicad.ui import render as ur


def _llamar(s, nombre, **argumentos):
    r = api.llamar(s, nombre, argumentos)
    assert r["ok"], r
    return r["result"]


def _bytes(resultado):
    return resultado["image"].png


@pytest.fixture
def ventana(monkeypatch):
    QApplication.instance() or QApplication([])
    s = api.Sesion()
    _llamar(s, "create_box", length=20, width=20, height=10)
    v = ur.VentanaRender(s.doc)
    v.sesion, v.avisos = s, []
    monkeypatch.setattr(QMessageBox, "warning", lambda _p, _titulo, texto: v.avisos.append(texto))
    yield v
    s.doc.modificado = False
    v.close()


@pytest.mark.parametrize("desde", ["galeria", "visor"])
def test_guardar_como_pone_png_si_la_extension_no_es_de_una_imagen(ventana, monkeypatch, tmp_path, desde):
    """B-2525: «foto.xyz» quedaba con contenido PNG y sin extensión no se agregaba «.png»."""
    r = ventana.renderizar(64, 48, "cpu", 1)
    for nombre in ("sin_extension", "foto.xyz"):
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a, n=nombre: (str(tmp_path / n), ""))
        if desde == "galeria":
            ventana.guardar_render(0)
        else:
            ur.VisorImagen(ventana, r)._guardar()
        assert (tmp_path / f"{nombre}.png").is_file() and not (tmp_path / nombre).exists()
        assert r["ruta"] == str(tmp_path / f"{nombre}.png")
    monkeypatch.setattr(ventana, "isVisible", lambda: True)
    (tmp_path / "carpeta").write_text("x")
    ventana.guardar_render(0, str(tmp_path / "carpeta" / "a.png"))
    assert len(ventana.avisos) == 1 and "Errno" not in ventana.avisos[0]


def _guardar_en(v):
    """Lo que hace la ventana principal al recibir `cambiado`."""
    v.cambiado.connect(lambda: v.doc.espacios.__setitem__("render", v.a_dict()))


def _arrastrar(lienzo, boton, dx):
    for tipo, x, botones in ((QEvent.MouseButtonPress, 60, boton), (QEvent.MouseMove, 60 + dx, boton),
                             (QEvent.MouseButtonRelease, 60 + dx, Qt.NoButton)):
        QApplication.sendEvent(lienzo, QMouseEvent(tipo, QPointF(x, 60), QPointF(x, 60), boton, botones, Qt.NoModifier))


def test_la_camara_se_guarda_con_solo_moverla(ventana):
    """B-2524: orbitar y «Terminar renderizar» no guardaba nada. Un clic sin mover no cambia el documento."""
    _guardar_en(ventana)
    ventana.show()
    accion = ventana.lienzo.accion_raton(Qt.MiddleButton, Qt.NoModifier)
    assert accion in ("orbita", "encuadre", "zoom")
    _arrastrar(ventana.lienzo, Qt.MiddleButton, 0)
    assert "render" not in ventana.doc.espacios
    _arrastrar(ventana.lienzo, Qt.MiddleButton, 80)
    assert ventana.doc.espacios["render"]["camara"] == ventana.lienzo.camara_dict()
    ventana.doc.espacios.clear()
    centro = QPointF(60, 60)
    QApplication.sendEvent(ventana.lienzo, QWheelEvent(centro, centro, QPoint(), QPoint(0, 120), Qt.NoButton,
                                                       Qt.NoModifier, Qt.NoScrollPhase, False))
    ventana.close()                     # antes de que venza la espera de la rueda
    assert ventana.doc.espacios["render"]["camara"] == ventana.lienzo.camara_dict()


def test_una_imagen_enorme_se_rechaza_y_el_suavizado_se_baja_para_entrar(ventana, monkeypatch, tmp_path):
    """B-2527: 8000 × 8000 usaba 5,3 GB y la etiqueta decía «3×» aunque se suavizara menos. El lienzo es de mentira:
    no se calcula ninguna imagen grande."""
    pedidos = []

    def falsa(ancho, alto, ss, *_a, **_k):
        pedidos.append((ancho, alto, ss))
        ventana.lienzo.ultimo_ss = ss
        return np.zeros((2, 2, 4), np.uint8)
    monkeypatch.setattr(ventana.lienzo, "renderizar_imagen", falsa)
    assert ventana.renderizar(8000, 8000, "cpu", 1) is None and not pedidos and not ventana.renders
    r = ventana.renderizar(3000, 2000, "cpu", 3)
    assert pedidos == [(3000, 2000, 2)] and "2×" in r["motor"] and r["supermuestreo"] == 3
    d = ur.DialogoRenderizar(None, (640, 480), tmp_path / "a.png")
    d.preset.setCurrentIndex(len(ur.PRESETS) - 1)
    d.bloquear.setChecked(False)
    d.ancho.setValue(8000)
    d.alto.setValue(8000)
    assert "25" in d.mensaje.text() and not d.aceptar.isEnabled()
    d.alto.setValue(3000)
    assert d.aceptar.isEnabled()


def test_la_galeria_guarda_las_imagenes_comprimidas_sin_perder_nada(ventana):
    """B-2527: dos renders ocupaban 252 MB."""
    r = ventana.renderizar(320, 240, "cpu", 1)
    img = r["imagen"]
    assert img.shape == (240, 320, 4) and len(dict.__getitem__(r, "imagen")) < img.nbytes / 5
    assert np.array_equal(img, ventana.lienzo.renderizar_imagen(320, 240, 1, "cpu"))


def _dos_cuerpos(s):
    _llamar(s, "create_cylinder", diameter=10, height=30, x=40, operation="new_body")
    return [c.id for c in s.doc.estado_final.cuerpos.values()]


def test_un_cuerpo_oculto_no_sale_en_el_render(ventana):
    """B-2523: con el ojo apagado se dibujaba igual en la ventana y en render_image."""
    s = ventana.sesion
    caja, cilindro = _dos_cuerpos(s)
    ventana.actualizar()
    assert set(ventana.lienzo.objetos) == {caja, cilindro}
    solo_caja = _llamar(s, "render_image", width=200, height=150, bodies=[caja], view="front")
    s.doc.propiedades["__navegador__"] = {"ocultos": [cilindro]}
    assert _bytes(_llamar(s, "render_image", width=200, height=150, view="front")) == _bytes(solo_caja)
    ventana.show()                      # el ojo se apagó en Diseño sin recalcular: se relee al volver a la ventana
    assert set(ventana.lienzo.objetos) == {caja}
    _llamar(s, "set_render_camera")
    assert s.doc.espacios["render"]["camara"]["objetivo"][0] == pytest.approx(0, abs=1e-6)
    pedido = _llamar(s, "render_image", width=200, height=150, bodies=[cilindro])   # pedido por nombre: sale
    assert pedido["width"] == 200
    s.doc.propiedades["__navegador__"]["ocultos"] = [caja, cilindro]
    assert api.llamar(s, "render_image", {})["error_kind"] == "NOTHING_TO_RENDER"


def test_la_ventana_corta_con_la_seccion_y_usa_la_opacidad_como_la_api(ventana):
    """B-2526: la misma pieza daba dos imágenes distintas."""
    s = ventana.sesion
    _llamar(s, "set_render_scene", ground=False, shadows=False, ambient_occlusion=False)
    ventana.desde_dict(s.doc.espacios["render"])
    ventana.lienzo.vista("frente")
    entera = ventana.renderizar(160, 120, "cpu", 1)["imagen"]
    _llamar(s, "section_view", plane="XY", offset=5)
    cuerpo = next(iter(s.doc.estado_final.cuerpos))
    s.doc.propiedades.setdefault(cuerpo, {})["opacidad"] = 0.5
    ventana.show()
    QApplication.processEvents()                  # el encuadre de apertura
    ventana.lienzo.vista("frente")
    z = max(float(m["v"][:, 2].max()) for m in ventana.lienzo._mallas)
    assert z == pytest.approx(5, abs=1e-3) and ventana.lienzo.opacidad == {cuerpo: 0.5}
    assert any(m.get("emisivo") for m in ventana.lienzo._mallas)                     # la tapa del corte
    cortada = ventana.renderizar(160, 120, "cpu", 1)
    assert not np.array_equal(cortada["imagen"], entera)
    s.doc.espacios["render"] = ventana.a_dict()
    api_img = np.asarray(Image.open(io.BytesIO(_bytes(_llamar(s, "render_image", width=160, height=120,
                                                                quality="draft")))).convert("RGB")).astype(int)
    distintos = (np.abs(api_img - cortada["imagen"][..., :3].astype(int)).sum(axis=2) > 24).mean()
    assert distintos < 0.02, distintos


def test_volver_a_renderizar_repite_el_motor_y_guarda_un_archivo_nuevo(ventana, monkeypatch, tmp_path):
    """B-2528: un render por CPU se repetía por placa y no se guardaba."""
    motores = []
    original = ventana.lienzo.renderizar_imagen
    monkeypatch.setattr(ventana.lienzo, "renderizar_imagen",
                        lambda a, h, ss, motor, *r: (motores.append(motor), original(a, h, ss, "cpu", *r))[1])
    (tmp_path / "foto_2.png").write_bytes(b"ajeno")
    ventana.renderizar(64, 48, "cpu", 1, ruta=str(tmp_path / "foto.png"))
    otro = ventana.volver_a_renderizar(0)
    assert motores == ["cpu", "cpu"] and otro["ruta"] == str(tmp_path / "foto_3.png")
    assert (tmp_path / "foto_3.png").is_file() and (tmp_path / "foto_2.png").read_bytes() == b"ajeno"
    ventana.renderizar(64, 48, "gl", 1)
    assert ventana.volver_a_renderizar(len(ventana.renders) - 1)["ruta"] is None and motores[-1] == "gl"


def test_la_camara_de_la_api_no_acepta_una_distancia_absurda_y_encuadra_para_el_tamano_pedido(ventana):
    """B-2529: distance=1e12 dejaba la imagen vacía sin aviso y el encuadre 16:9 cortaba la pieza en una vertical."""
    s = ventana.sesion
    assert api.llamar(s, "set_render_camera", {"distance": 1e12})["error_kind"] == "INVALID_ARGUMENTS"
    assert "render" not in s.doc.espacios
    for distancia, palabra in ((3000, "diminuta"), (5, "cortada")):
        r = api.llamar(s, "set_render_camera", {"distance": distancia})
        assert r["ok"] and palabra in " ".join(r["avisos"]), r
    _llamar(s, "set_render_scene", ground=False, shadows=False, background="color", background_color=[0, 0, 0])
    _llamar(s, "set_render_camera", view="front")
    img = np.asarray(Image.open(io.BytesIO(_bytes(_llamar(s, "render_image", width=100, height=400)))).convert("RGB"))
    columnas = np.nonzero((img.astype(int).sum(axis=2) > 30).any(axis=0))[0]
    assert 0 < columnas[0] and columnas[-1] < 99, columnas[[0, -1]]


@pytest.mark.parametrize("hay_gl", [False, True])
def test_sin_opengl_el_dialogo_ofrece_solo_el_procesador(ventana, monkeypatch, hay_gl):
    """B-2530: sin placa de video quedaba elegido «OpenGL (rápido)» y se usaba el procesador sin decirlo."""
    monkeypatch.setattr(ventana.lienzo, "gl_disponible", lambda: hay_gl)
    vistos = []
    monkeypatch.setattr(ur.DialogoRenderizar, "exec", lambda d: vistos.append(d) or 0)
    ventana.dialogo_renderizar()
    ventana.dialogo_capturar()
    for d in vistos:
        assert d.valores()["motor"] == ("gl" if hay_gl else "cpu")
        assert d.motor.model().item(0).isEnabled() == hay_gl
        assert ("No disponible: sin placa de video" in d.motor.itemText(0)) != hay_gl


def test_la_calcomania_en_gris_dice_donde_se_agrega(ventana):
    """P-660: decía «No disponible en OmniCAD», pero existe en Diseño."""
    accion = next(a for a in ventana.cinta.no_disponibles if a.text() == "Calcomanía")
    assert not accion.isEnabled() and "Diseño › Insertar › Calcomanía" in accion.toolTip()
    assert "No disponible en OmniCAD" not in accion.toolTip()


def test_la_api_tiene_los_mismos_tamanos_fijos_que_la_ventana():
    """P-663: faltaban Cuadrado e Impresión."""
    from omnicad.api import herramientas_render as hr
    assert set(hr._PRESETS.values()) == {(w, h) for _n, w, h in ur.PRESETS if w > 0}
    assert hr._tamano(0, 0, "square", "standard")[:2] == (1080, 1080)
    assert hr._tamano(0, 0, "print", "standard")[:3] == (3000, 2000, 2)


def test_render_image_guarda_jpg_por_la_extension(ventana, tmp_path):
    """P-665."""
    s = ventana.sesion
    for nombre in ("a.jpg", "b.JPEG"):
        r = _llamar(s, "render_image", width=64, height=48, path=str(tmp_path / nombre))
        with Image.open(r["path"]) as im:
            assert (im.format, im.size) == ("JPEG", (64, 48))
        assert _bytes(r)[:4] == b"\x89PNG"                      # la imagen que ve el agente sigue siendo PNG
    r = api.llamar(s, "render_image", {"path": str(tmp_path / "c.jpg"), "transparent_background": True})
    assert r["error_kind"] == "INVALID_ARGUMENTS" and not (tmp_path / "c.jpg").exists()


def test_la_ventana_guarda_jpg(ventana, tmp_path, monkeypatch):
    """P-665 en la ventana: el filtro ofrece JPG y con fondo transparente se avisa antes."""
    ventana.renderizar(64, 48, "cpu", 1, ruta=str(tmp_path / "a.jpg"))
    ventana.guardar_render(0, str(tmp_path / "b.jpeg"))
    for nombre in ("a.jpg", "b.jpeg"):
        with Image.open(tmp_path / nombre) as im:
            assert im.format == "JPEG"
    d = ur.DialogoRenderizar(None, (640, 480), tmp_path / "c.jpg")
    assert d.aceptar.isEnabled()
    d.transparente.setChecked(True)
    assert "JPG" in d.mensaje.text() and not d.aceptar.isEnabled()
    d.ruta.setText(str(tmp_path / "c.png"))
    d._mirar_carpeta()
    assert d.aceptar.isEnabled()
    monkeypatch.setattr(ventana, "isVisible", lambda: True)
    ventana.renderizar(64, 48, "cpu", 1, True, str(tmp_path / "t.jpg"), a_galeria=False)
    assert "transparencia" in ventana.avisos[-1] and not (tmp_path / "t.jpg").exists()


def test_las_vistas_estandar_de_la_ventana_giran_la_camara_y_la_guardan(ventana):
    """P-663: la ventana solo dejaba orbitar."""
    _guardar_en(ventana)
    for clave, adelante in (("vista_frente", [0, -1, 0]), ("vista_arriba", [0, 0, 1]), ("vista_derecha", [1, 0, 0])):
        ventana.acciones[clave].trigger()
        assert np.allclose(ventana.doc.espacios["render"]["camara"]["R"][2], adelante, atol=0.01)
    ventana.acciones["vista_iso"].trigger()
    assert min(np.abs(ventana.lienzo.R[2])) > 0.4


def test_renderizar_recuerda_tamano_calidad_motor_y_carpeta(ventana, monkeypatch, tmp_path):
    """P-662: cada vez volvía a Full HD, 2×, OpenGL y la carpeta del diseño."""
    ajustes = QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat)
    ventana.prefs = type("P", (), {"q": ajustes})()
    (tmp_path / "fotos").mkdir()
    vistos = []

    def aceptar(d):
        vistos.append(d.valores())
        if len(vistos) == 1:
            d.preset.setCurrentIndex(d.preset.findText("Personalizado"))
            d.bloquear.setChecked(False)
            d.ancho.setValue(300)
            d.alto.setValue(200)
            d.calidad.setCurrentIndex(0)
            d.motor.setCurrentIndex(1)
            d.ruta.setText(str(tmp_path / "fotos" / "uno.png"))
        d.accept()
        return d.result()

    monkeypatch.setattr(ur.DialogoRenderizar, "exec", aceptar)
    monkeypatch.setattr(ventana, "renderizar", lambda **_v: None)
    ventana.dialogo_renderizar()
    ventana.dialogo_renderizar()
    v = vistos[1]
    assert (v["ancho"], v["alto"], v["supermuestreo"], v["motor"]) == (300, 200, 1, "cpu")
    assert v["ruta"].startswith(str(tmp_path / "fotos"))


def test_la_rueda_no_cambia_la_escena_sin_foco_un_clic_usa_el_entorno_y_esc_cierra(ventana):
    """P-661: la rueda cambiaba un valor que nadie había tocado, el entorno pedía doble clic y Esc no cerraba."""
    ventana.show()
    ventana.activateWindow()
    ventana.mostrar_escena()
    p = ventana.panel_escena
    antes = (p.brillo.valor(), p.preset.currentIndex())
    for w in (p.brillo.slider, p.brillo.caja, p.preset):
        QApplication.sendEvent(w, QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, 120), Qt.NoButton,
                                              Qt.NoModifier, Qt.NoScrollPhase, False))
    assert (p.brillo.valor(), p.preset.currentIndex()) == antes
    it = next(p.lista_entornos.item(i) for i in range(p.lista_entornos.count())
              if p.lista_entornos.item(i).data(Qt.UserRole) != ventana.lienzo.escena["entorno"])
    p.lista_entornos.itemClicked.emit(it)
    assert ventana.lienzo.escena["entorno"] == it.data(Qt.UserRole)
    ventana.activateWindow()
    p.brillo.caja.setFocus()
    QApplication.processEvents()
    QTest.keyClick(p.brillo.caja, Qt.Key_Escape)
    assert p.isHidden()


@pytest.mark.parametrize("forma", [16 / 9, 1.0, 3.0])
def test_el_marco_muestra_lo_que_entra_en_la_foto(ventana, forma):
    """P-666: no se sabía qué quedaba adentro. Las esquinas de la foto caen en las esquinas del marco."""
    lienzo = ventana.lienzo
    lienzo.resize(800, 500)
    lienzo.set_marco(forma)
    lienzo.marco.resize(lienzo.size())
    hueco = lienzo.marco.hueco()
    assert hueco.width() / hueco.height() == pytest.approx(forma)
    proy, vista = rc.matrices_camara(lienzo.camara_dict(), forma)          # las de la imagen final
    inversa = np.linalg.inv(proy @ vista)
    for x, y, esquina in ((-1, 1, hueco.topLeft()), (1, -1, hueco.bottomRight())):
        punto = inversa @ (x, y, 0.5, 1.0)
        en_pantalla = lienzo.proyectar(punto[:3] / punto[3])
        assert (en_pantalla.x(), en_pantalla.y()) == pytest.approx((esquina.x(), esquina.y()), abs=0.5)


def test_cada_vista_tiene_su_icono(ventana):
    """P-663: las cuatro vistas llevaban el ícono del lienzo."""
    claves = ["vista_iso", "vista_frente", "vista_arriba", "vista_derecha", "lienzo"]
    dibujos = {bytes(ventana.acciones[c].icon().pixmap(32, 32).toImage().constBits()) for c in claves}
    assert len(dibujos) == len(claves)


def test_foto_de_la_pieza_en_un_clic_y_por_la_api(ventana, monkeypatch, tmp_path):
    """P-668: publicar una pieza pedía elegir tamaño, fondo y encuadre."""
    monkeypatch.setattr(ventana, "_ruta_defecto", lambda *_a, **_k: tmp_path / "foto.png")
    ventana.lienzo.vista("frente")
    antes, escena = ventana.lienzo.camara_dict(), ventana.lienzo.escena
    ventana.acciones["foto"].trigger()
    assert ventana.lienzo.camara_dict() == antes and ventana.lienzo.escena == escena       # no mueve lo que se ve
    api_ = _llamar(ventana.sesion, "render_image", photo=True, view="front", path=str(tmp_path / "api.png"))
    for ruta in (tmp_path / "foto.png", tmp_path / "api.png"):
        with Image.open(ruta) as im:
            assert im.size == (1600, 1200)
            a = np.asarray(im.convert("RGB"), int)
        assert (a[5, 5] > 200).all()                                          # fondo claro
        pieza = np.abs(a - a[5, 5]).sum(axis=2) > 30
        columnas = np.flatnonzero(pieza[:600].any(axis=0))
        assert 40 < columnas[0] < 500 and 1100 < columnas[-1] < 1560           # grande, entera y con aire
    assert api_["width"] == 1600


def test_sin_placa_el_panel_de_escena_muestra_una_miniatura(ventana, monkeypatch):
    """P-667: sin placa de video la escena se ajustaba a ciegas."""
    monkeypatch.setattr(ventana.lienzo, "gl_disponible", lambda: False)
    ventana.mostrar_escena()
    etiqueta = ventana.panel_escena.miniatura
    QTest.qWait(600)
    assert not etiqueta.isHidden() and etiqueta.pixmap().size().width() == 320
    antes = etiqueta.pixmap().toImage()
    ventana.panel_escena.exposicion.caja.setValue(3.0)
    QTest.qWait(600)
    assert etiqueta.pixmap().toImage() != antes


def test_con_placa_no_hay_miniatura(ventana, monkeypatch):
    monkeypatch.setattr(ventana.lienzo, "gl_disponible", lambda: True)
    ventana.mostrar_escena()
    QTest.qWait(500)
    assert ventana.panel_escena.miniatura.isHidden()


def test_hay_aspectos_de_filamento():
    """P-670: ningún aspecto se parecía a una pieza impresa."""
    s = api.Sesion()
    _llamar(s, "create_box", length=10, width=10, height=10)
    for nombre in ("Filamento - PLA mate", "Filamento - PLA seda", "Filamento - PETG translúcido"):
        _llamar(s, "set_appearance", appearance=nombre, bodies=list(s.doc.estado_final.cuerpos))
    assert rc.aspecto("Filamento - PETG translúcido")[1]["transparencia"] > 0


def test_los_botones_llevan_nombre_y_los_atajos_se_pueden_elegir(ventana, monkeypatch):
    """P-671: botones sin nombre y ningún comando con atajo."""
    textos = {b.text() for b in ventana.cinta.findChildren(QToolButton)
              if b.toolButtonStyle() == Qt.ToolButtonTextUnderIcon}
    assert {"Aspecto", "Escena", "Renderizar", "Foto", "Terminar"} <= textos
    assert ventana.acciones["aspecto"].shortcut().toString() == "A"
    assert "render_escena" in atajos.CATALOGO and not ventana.acciones["escena"].shortcut().toString()
    ventana.prefs = {"atajos/teclas": '{"render_escena": "E", "render_vista_frente": "1"}'}
    ventana._aplicar_atajos()
    ventana.show()
    ventana.activateWindow()
    ventana.lienzo.setFocus()
    QApplication.processEvents()
    QTest.keyClick(ventana.lienzo, Qt.Key_E)
    assert not ventana.panel_escena.isHidden()
    QTest.keyClick(ventana.lienzo, Qt.Key_1)
    assert np.allclose(ventana.lienzo.R[2], [0, -1, 0], atol=0.01)


def test_una_preferencia_rota_no_impide_saber_la_forma_de_la_foto(ventana, tmp_path):
    ajustes = QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)
    ajustes.setValue("render/tamano", "cualquier cosa")
    ventana.prefs = type("P", (), {"q": ajustes})()
    assert ventana._marco_recordado() == pytest.approx(16 / 9)


def test_la_miniatura_sigue_los_cambios_del_diseno(ventana, monkeypatch):
    monkeypatch.setattr(ventana.lienzo, "gl_disponible", lambda: False)
    ventana.mostrar_escena()
    QTest.qWait(600)
    antes = ventana.panel_escena.miniatura.pixmap().toImage()
    _llamar(ventana.sesion, "create_cylinder", diameter=8, height=30, x=25)
    ventana.actualizar()
    QTest.qWait(600)
    assert ventana.panel_escena.miniatura.pixmap().toImage() != antes

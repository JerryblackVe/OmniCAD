"""B-2365: elegir una imagen grande en Calcomanía o Lienzo no frena la ventana más que `bloqueo_ui_ms`."""
import base64
import gc
import time

import numpy as np
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from test_b2364_calcomania_previa import _cara_de_arriba, _sesion  # noqa: E402

from omnicad.registro_uso.detector import UMBRALES  # noqa: E402
from omnicad.ui import comando, visor3d  # noqa: E402
from omnicad.ui.comando import hit_desde_ref  # noqa: E402
from omnicad.ui.comandos import CATALOGO  # noqa: E402
from omnicad.ui.comandos.insertar import _proporcion_sin_decodificar  # noqa: E402
from omnicad.ui.preferencias import Preferencias  # noqa: E402
from omnicad.ui.ventana import VentanaPrincipal  # noqa: E402


@pytest.fixture(scope="module")
def grande(tmp_path_factory):
    """PNG de ruido de ~31 MB, rojo arriba de todo para reconocerlo."""
    ruta = tmp_path_factory.mktemp("b2365") / "grande.png"
    a = np.random.default_rng(1).integers(0, 255, (3200, 3300, 3), np.uint8)
    QImage(a.tobytes(), 3300, 3200, 3300 * 3, QImage.Format_RGB888).copy().save(str(ruta))
    assert 30 << 20 < ruta.stat().st_size < 32 << 20
    return ruta


def _girar(app, seg):
    """Gira el bucle de eventos y devuelve el tramo más largo sin volver a él, en ms."""
    t0 = antes = time.perf_counter()
    peor = 0.0
    while antes - t0 < seg:
        app.processEvents()
        time.sleep(0.005)
        ahora = time.perf_counter()
        peor, antes = max(peor, ahora - antes), ahora
    return peor * 1000


@pytest.mark.parametrize("clave", ["calcomania", "lienzo"])
def test_b2365_elegir_una_imagen_grande_no_frena_la_ventana(clave, grande, tmp_path, monkeypatch):
    monkeypatch.setattr(comando, "PREVIA_APARTE", True)     # como en la app: la previa no va dentro de `set_valor`
    app = QApplication.instance() or QApplication([])
    s = _sesion()
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        v.show()
        chica = QImage(40, 20, QImage.Format_RGB32)
        chica.fill(QColor("red"))
        chica.save(str(tmp_path / "chica.png"))

        def abrir():
            p = v.ejecutar_comando(CATALOGO[clave](), valores={
                "plano": [hit_desde_ref(_cara_de_arriba(s), s.doc.estado_final)]})
            _girar(app, 1)
            return p

        p = abrir()         # una pasada con una chica: los `import` de la primera vez no dependen del tamaño
        p.set_valor("archivo", str(tmp_path / "chica.png"))
        _girar(app, 1)
        p.cancelar()
        for _intento in range(3):        # con la máquina cargada una pasada suelta puede dar de más
            p = abrir()
            v.visor._texturas.clear()
            gc.collect()        # la basura de pruebas anteriores no es parte del tirón
            t = time.perf_counter()
            p.set_valor("archivo", str(grande))
            peor = max((time.perf_counter() - t) * 1000, _girar(app, 3))
            if peor < UMBRALES["bloqueo_ui_ms"]:
                break
            p.cancelar()
            _girar(app, 1)
        assert peor < UMBRALES["bloqueo_ui_ms"]
        assert v.visor.config.lienzos
        gl = v.visor.isValid()      # sin OpenGL (offscreen, la suite de Windows) el visor no pinta: no hay textura
        if gl:
            assert not v.visor._preparando
            assert len(v.visor._texturas) == 1 and None not in v.visor._texturas.values()    # la imagen quedó en el visor
        assert p.comando._b64 == base64.b64encode(grande.read_bytes()).decode()   # sin perder calidad
        if gl:
            v.visor._texturas.clear()
            v.visor.grabFramebuffer()       # una captura apenas cargada sale con la imagen
            assert len(v.visor._texturas) == 1 and None not in v.visor._texturas.values()
    finally:
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        app.processEvents()


def test_b2365_pixeles_aparte_iguales_a_los_de_qt(tmp_path):
    for formato in ("png", "jpg", "bmp"):
        img = QImage(7, 5, QImage.Format_RGB32)
        img.fill(QColor("blue"))
        img.setPixelColor(0, 0, QColor("red"))
        ruta = tmp_path / f"i.{formato}"
        img.save(str(ruta))
        datos = ruta.read_bytes()
        ancho, alto, rgba = visor3d._pixeles_textura(base64.b64encode(datos).decode())
        qt = QImage.fromData(datos).convertToFormat(QImage.Format_RGBA8888).mirrored(False, True)
        assert (ancho, alto) == (7, 5) and rgba == bytes(qt.constBits())[: 7 * 5 * 4]
        assert _proporcion_sin_decodificar(datos) == (pytest.approx(5 / 7), 35)


def test_b2365_una_imagen_rota_la_decide_qt(tmp_path):
    img = QImage(64, 64, QImage.Format_RGB32)
    img.fill(QColor("red"))
    ruta = tmp_path / "i.png"
    img.save(str(ruta))
    datos = ruta.read_bytes()
    assert _proporcion_sin_decodificar(datos[:len(datos) // 2]) is None
    assert _proporcion_sin_decodificar(b"no es una imagen") is None

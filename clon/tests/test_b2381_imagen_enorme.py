"""B-2381: una imagen enorme se achica solo para dibujarla; si igual no entra, un aviso de un renglón y sin reintentar."""
import base64
import io
import zlib

import pytest

pytest.importorskip("PySide6")

from PIL import Image  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from test_b2364_calcomania_previa import _cara_de_arriba, _sesion  # noqa: E402
from test_p23_navegador import ventana as ventana  # noqa: E402

from omnicad.ui import comando, visor3d  # noqa: E402
from omnicad.ui.comandos.insertar import _proporcion_sin_decodificar  # noqa: E402
from omnicad.ui.comando import ErrorComando, hit_desde_ref  # noqa: E402
from omnicad.ui.comandos import CATALOGO  # noqa: E402


def _bytes(modo, medidas, formato, color=0):
    b = io.BytesIO()
    Image.new(modo, medidas, color).save(b, formato)
    return b.getvalue()


@pytest.mark.parametrize("modo,formato,medidas,esperado", [
    ("RGB", "JPEG", (12000, 9000), (2048, 1536)),
    ("CMYK", "JPEG", (6000, 3000), (2048, 1024)),
    ("I;16", "PNG", (3000, 3000), (2048, 2048)),
    ("RGB", "PNG", (20000, 2500), (2048, 256)),
    ("P", "PNG", (100, 50), (100, 50)),
])
def test_b2381_la_textura_entra_en_el_limite(modo, formato, medidas, esperado):
    b64 = base64.b64encode(_bytes(modo, medidas, formato)).decode()
    ancho, alto, datos = visor3d._pixeles_textura(b64, 2048)
    assert (ancho, alto) == esperado and len(datos) == ancho * alto * 4
    assert visor3d._medidas(b64) == medidas


def test_b2381_pasado_el_tope_de_pixeles_la_tarjeta_la_rechaza_en_un_renglon():
    datos = _bytes("1", (20000, 20000), "PNG")
    assert len(datos) < visor3d.IMAGEN_GRANDE
    with pytest.raises(ErrorComando, match="demasiados píxeles"):
        _proporcion_sin_decodificar(datos)


@pytest.mark.parametrize("medidas,hay_textura", [((12000, 12000), True), ((20000, 20000), False)])
def test_b2381_en_el_visor_con_un_diseno_ya_hecho(medidas, hay_textura, ventana):
    from omnicad.timeline.ops_insertar import OpLienzo
    s = _sesion()
    b64 = base64.b64encode(_bytes("1", medidas, "PNG")).decode()      # como la trae un diseño guardado
    s.doc.agregar(OpLienzo(s.doc.nuevo_id(), "Lienzo", False, plano=_cara_de_arriba(s), calcomania=True, imagen=b64))
    avisos = []
    ventana.visor.aviso.connect(avisos.append)
    ventana.visor._texturas.clear()
    ventana.set_documento(s.doc)
    ventana.visor._lado_textura = 2048                                 # como una placa chica
    ventana.show()
    if not ventana.visor.isValid():
        pytest.skip("Sin OpenGL (offscreen) el visor no sube texturas.")
    for _ in range(2):
        ventana.visor.grabFramebuffer()
        ventana.visor.repaint()
        QTest.qWait(50)
    (tex,) = ventana.visor._texturas.values()
    assert (tex is not None) is hay_textura and not ventana.visor._preparando
    assert avisos == ([] if hay_textura else [visor3d.AVISO_IMAGEN])
    assert len(visor3d.AVISO_IMAGEN) <= 60


def test_b2381_png_danado_por_dentro_avisa_en_la_tarjeta_y_apaga_aceptar(ventana, tmp_path, monkeypatch):
    b = io.BytesIO()
    Image.effect_noise((2500, 2000), 90).convert("RGB").save(b, "PNG")
    datos = bytearray(b.getvalue())
    i = datos.index(b"IDAT")
    largo = int.from_bytes(datos[i - 4:i], "big")
    datos[i + 4:i + 40] = bytes(36)                     # el flujo comprimido queda roto, con la suma del trozo al día
    datos[i + 4 + largo:i + 8 + largo] = zlib.crc32(bytes(datos[i:i + 4 + largo])).to_bytes(4, "big")
    ruta = tmp_path / "rota.png"
    ruta.write_bytes(datos)
    assert len(datos) > visor3d.IMAGEN_GRANDE and _proporcion_sin_decodificar(bytes(datos)) is not None
    monkeypatch.setattr(comando, "PREVIA_APARTE", True)
    s = _sesion()
    ventana.visor._texturas.clear()
    ventana.set_documento(s.doc)
    ventana.show()
    if not ventana.visor.isValid():
        pytest.skip("Sin OpenGL (offscreen) el visor no sube texturas.")
    p = ventana.ejecutar_comando(CATALOGO["calcomania"](), valores={
        "plano": [hit_desde_ref(_cara_de_arriba(s), s.doc.estado_final)]})
    p.set_valor("archivo", str(ruta))
    QTest.qWait(1500)
    assert not p.boton_ok.isEnabled() and p.mensaje.text().endswith(visor3d.AVISO_IMAGEN)
    p.cancelar()

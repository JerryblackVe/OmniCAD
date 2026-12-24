# -*- coding: utf-8 -*-
"""B-1693: Insertar DXF y SVG muestran el error de lectura como error y no releen el archivo que ya falló."""
import builtins
import errno
import io
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.ui.comando import ErrorComando, hit_desde_ref  # noqa: E402
from omnicad.ui.comandos.insertar import InsertarDXF, InsertarSVG, VectorizarImagen  # noqa: E402
from omnicad.ui.comandos.insertar_en_boceto import InsertarEnBoceto  # noqa: E402
from omnicad.ui.ventana import VentanaPrincipal  # noqa: E402

LINEA = "0\nSECTION\n2\nENTITIES\n0\nLINE\n8\n0\n10\n0\n20\n0\n11\n10\n21\n5\n0\nENDSEC\n0\nEOF\n"


@pytest.fixture
def ventana():
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal()
    v.show()
    app.processEvents()
    yield v
    if v.panel is not None:
        v.panel.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _contar(monkeypatch, clase):
    lecturas, leer = [], clase.leer
    monkeypatch.setattr(clase, "leer", lambda self, ruta, v=None: (lecturas.append(ruta), leer(self, ruta, v))[1])
    return lecturas


@pytest.mark.parametrize("clase,nombre,roto", [(InsertarDXF, "d.dxf", "hola\nmundo\n"), (InsertarSVG, "d.svg", "<svg")])
def test_el_error_de_lectura_es_un_error_y_no_se_relee(ventana, tmp_path, monkeypatch, clase, nombre, roto):
    ruta = tmp_path / nombre
    ruta.write_text(roto, encoding="utf-8")
    lecturas = _contar(monkeypatch, clase)
    plano = hit_desde_ref({"tipo": "plano", "id": "XY"}, ventana.doc.estado_final)
    ventana.ejecutar_comando(clase(), valores={"plano": [plano], "archivo": str(ruta)})
    QTest.qWait(300)
    p = ventana.panel
    assert p.mensaje.property("tipo") == "error" and not p.boton_ok.isEnabled()
    for clave, valor in (("escala", "2"), ("dx", "5 mm"), ("angulo", "30 deg")):
        p.set_valor(clave, valor)
        QTest.qWait(300)
    assert len(lecturas) == 1 and p.mensaje.property("tipo") == "error"


def test_dentro_del_boceto_tampoco_relee_y_lee_de_nuevo_si_cambia_el_archivo(tmp_path, monkeypatch):
    ruta = tmp_path / "d.dxf"
    ruta.write_text("hola\nmundo\n", encoding="utf-8")
    lecturas = _contar(monkeypatch, InsertarDXF)
    dentro, v = InsertarEnBoceto(InsertarDXF(), None), {"archivo": str(ruta)}
    for _ in range(3):
        with pytest.raises(ErrorComando, match="No se pudo leer"):
            dentro.primitivas(v)
    assert len(lecturas) == 1
    ruta.write_text(LINEA, encoding="utf-8")
    os.utime(ruta, (ruta.stat().st_atime, ruta.stat().st_mtime + 5))
    assert len(dentro.primitivas(v)) == 1 and len(lecturas) == 2


def _escribir(ruta):
    if ruta.suffix == ".png":
        from PIL import Image, ImageDraw
        img = Image.new("L", (40, 40), 255)
        ImageDraw.Draw(img).rectangle([10, 10, 30, 30], fill=0)
        img.save(ruta)
    else:
        ruta.write_text(LINEA if ruta.suffix == ".dxf" else
                        '<svg xmlns="http://www.w3.org/2000/svg"><line x1="0" y1="0" x2="10" y2="5" stroke="#000"/></svg>',
                        encoding="utf-8")


@pytest.mark.parametrize("clase,nombre", [(InsertarDXF, "d.dxf"), (InsertarSVG, "d.svg"), (VectorizarImagen, "d.png")])
def test_un_archivo_tomado_por_otro_programa_se_lee_al_soltarse(tmp_path, monkeypatch, clase, nombre):
    ruta = tmp_path / nombre
    _escribir(ruta)
    abrir_real = io.open

    def abrir(archivo, *a, **k):
        if str(archivo) == str(ruta):
            raise PermissionError(errno.EACCES, "Permiso denegado", str(archivo))
        return abrir_real(archivo, *a, **k)

    cmd, v = clase(), {"archivo": str(ruta)}
    with monkeypatch.context() as tomado:
        tomado.setattr(io, "open", abrir)           # pathlib
        tomado.setattr(builtins, "open", abrir)     # Pillow
        with pytest.raises(ErrorComando, match="No se pudo leer"):
            cmd.primitivas(v)
    assert len(cmd.primitivas(v))                   # mismo archivo, misma fecha: se reintenta


def test_una_imagen_rota_no_se_relee(tmp_path, monkeypatch):
    ruta = tmp_path / "d.png"
    ruta.write_bytes(b"esto no es una imagen")      # Pillow lanza un OSError sin errno
    lecturas, cmd = _contar(monkeypatch, VectorizarImagen), VectorizarImagen()
    for _ in range(3):
        with pytest.raises(ErrorComando, match="No se pudo leer"):
            cmd.primitivas({"archivo": str(ruta)})
    assert len(lecturas) == 1

"""B-2521: si la imagen de Render no se puede guardar, se avisa en castellano y queda en la galería."""
import pytest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from omnicad import api
from omnicad.ui import render as ur


@pytest.fixture
def ventana(monkeypatch):
    QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 10})["ok"]
    v = ur.VentanaRender(s.doc)
    v.avisos = []
    monkeypatch.setattr(v, "isVisible", lambda: True)
    monkeypatch.setattr(QMessageBox, "warning", lambda _p, _titulo, texto: v.avisos.append(texto))
    monkeypatch.setattr(ur.DialogoRenderizar, "exec", lambda _d: QDialog.Accepted)
    yield v
    s.doc.modificado = False
    v.close()


def _pedir(v, monkeypatch, accion, ruta):
    valores = {"ancho": 64, "alto": 48, "motor": "cpu", "supermuestreo": 1, "fondo_transparente": False, "ruta": ruta}
    monkeypatch.setattr(ur.DialogoRenderizar, "valores", lambda _d: valores)
    getattr(v, accion)()


@pytest.mark.parametrize("accion", ["dialogo_renderizar", "dialogo_capturar"])
@pytest.mark.parametrize("vacia", [False, True])
def test_sin_guardar_avisa_y_queda_en_la_galeria(ventana, monkeypatch, tmp_path, accion, vacia):
    (tmp_path / "archivo").write_text("x")
    ruta = "" if vacia else str(tmp_path / "archivo" / "foto.png")      # carpeta imposible
    _pedir(ventana, monkeypatch, accion, ruta)
    assert len(ventana.avisos) == 1 and "Errno" not in ventana.avisos[0] and "Galería" in ventana.avisos[0]
    assert ("no escribiste" if vacia else "no una carpeta") in ventana.avisos[0]
    assert len(ventana.renders) == 1 and ventana.galeria.lista.count() == 1
    ventana.guardar_render(0, str(tmp_path / "bien.png"))
    assert (tmp_path / "bien.png").is_file() and len(ventana.avisos) == 1
    ventana.guardar_render(0, str(tmp_path / "archivo" / "foto.png"))   # guardar desde la galería tampoco explota
    assert len(ventana.avisos) == 2


def test_captura_guardada_no_va_a_la_galeria(ventana, monkeypatch, tmp_path):
    _pedir(ventana, monkeypatch, "dialogo_capturar", str(tmp_path / "c.png"))
    assert (tmp_path / "c.png").is_file() and not ventana.renders and not ventana.avisos

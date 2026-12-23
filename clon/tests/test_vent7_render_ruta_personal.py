"""VENT-7: una ruta de Render con «~» va a la carpeta personal, no crea una carpeta «~»."""
from pathlib import Path

from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.ui.render import VentanaRender


def _sesion(tmp_path, monkeypatch):
    casa = tmp_path / "casa"
    casa.mkdir()
    monkeypatch.setenv("HOME", str(casa))
    monkeypatch.setenv("USERPROFILE", str(casa))      # Windows
    monkeypatch.chdir(tmp_path)
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 10})["ok"]
    return s, casa


def test_la_ventana_de_render_guarda_en_la_carpeta_personal(tmp_path, monkeypatch):
    QApplication.instance() or QApplication([])
    s, casa = _sesion(tmp_path, monkeypatch)
    v = VentanaRender(s.doc)
    try:
        render = v.renderizar(64, 48, "cpu", 1, ruta="~/foto.png")
        assert Path(render["ruta"]) == casa / "foto.png" and (casa / "foto.png").is_file()
        assert not (tmp_path / "~").exists()
    finally:
        s.doc.modificado = False
        v.close()


def test_render_image_guarda_en_la_carpeta_personal(tmp_path, monkeypatch):
    s, casa = _sesion(tmp_path, monkeypatch)
    r = api.llamar(s, "render_image", {"width": 64, "height": 48, "quality": "draft", "path": "~/foto.png"})
    assert r["ok"], r
    assert (casa / "foto.png").is_file()

"""B-2103: el diálogo de guardar no abre en la carpeta del programa: abre en la del último proyecto o en Documentos."""
import os
from types import SimpleNamespace

from omnicad.ui import guardar_archivo as g


def _sugerida(monkeypatch, padre, nombre):
    visto = []
    monkeypatch.setattr(g.QFileDialog, "getSaveFileName", lambda _p, _t, s, _f: (visto.append(s), ("", ""))[1])
    g.pedir_ruta(padre, "Guardar", nombre, "OmniCAD (*.omnicad)")
    return visto[0]


def test_documentos_o_la_carpeta_del_ultimo_proyecto(monkeypatch, tmp_path):
    documentos, obra = tmp_path / "Documentos", tmp_path / "obra"
    documentos.mkdir()
    obra.mkdir()
    monkeypatch.setattr(g.QStandardPaths, "writableLocation", lambda _cual: str(documentos))
    prefs = SimpleNamespace(recientes=lambda: [])
    padre = SimpleNamespace(prefs=prefs)
    assert _sugerida(monkeypatch, padre, "pieza.omnicad") == os.path.join(str(documentos), "pieza.omnicad")
    prefs.recientes = lambda: [str(obra / "a.omnicad")]
    assert _sugerida(monkeypatch, padre, "pieza.omnicad") == os.path.join(str(obra), "pieza.omnicad")
    prefs.recientes = lambda: [str(tmp_path / "borrada" / "a.omnicad")]
    assert _sugerida(monkeypatch, padre, "pieza.omnicad") == os.path.join(str(documentos), "pieza.omnicad")
    completa = str(obra / "otra.omnicad")                       # una ruta entera se respeta
    assert _sugerida(monkeypatch, padre, completa) == completa

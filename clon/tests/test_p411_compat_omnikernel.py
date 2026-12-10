# -*- coding: utf-8 -*-
"""P-411: el kernel propio (OmniKernel) se sacó. Lo que se guardó con él abre y se calcula con OpenCascade."""
import json
import os
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad import api  # noqa: E402
from omnicad.io_archivos import proyecto  # noqa: E402
from omnicad.nucleo import geometria as geo  # noqa: E402


def _caja():
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 10, "height": 5})["ok"]
    return s.doc


def _volumenes(doc):
    assert [r.estado for r in doc.resultados] == ["ok"]
    return [round(geo.volumen(c.forma)) for c in doc.estado_final.cuerpos.values()]


def test_proyecto_guardado_con_omnikernel_abre_con_opencascade(tmp_path):
    ruta = proyecto.guardar(_caja(), tmp_path / "viejo.omnicad", incluir_cache=False)
    with zipfile.ZipFile(ruta, "a") as z:       # lo que dejaba OmniKernel: solo su caché, en su propio formato
        z.writestr("cache/omnikernel/pasos.json", json.dumps(
            {"version": 1, "motor": "omnikernel", "huella": "x", "pasos": [{"indice": 0, "formas": [0]}]}))
        z.writestr("cache/omnikernel/0.v1", b"formato de otro kernel")
    assert _volumenes(proyecto.abrir(ruta)) == [1000]


def test_la_preferencia_de_omnikernel_se_ignora(tmp_path, monkeypatch):
    from omnicad.ui.preferencias import PAGINAS, DialogoPreferencias, Preferencias

    QApplication.instance() or QApplication([])
    monkeypatch.setenv("OMNICAD_MOTOR", "omnikernel")
    q = QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat)
    q.setValue("geometria/motor", "omnikernel")
    dialogo = DialogoPreferencias(Preferencias(q), inicial="geometria")     # una página que ya no está: va a General
    assert "geometria" not in [p[0] for p in PAGINAS]
    assert dialogo.arbol.currentItem().text(0) == "General"
    assert _volumenes(_caja()) == [1000]

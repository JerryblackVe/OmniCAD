# -*- coding: utf-8 -*-
"""B-920: rugosidad y metalicidad cambian los píxeles, no solo los datos guardados."""
import json

import numpy as np
import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QWidget

from omnicad import api
from omnicad.nucleo import aspectos as asp
from omnicad.ui.visor3d import Visor3D

AZUL = (0.04, 0.24, 0.85)


def _distancia(a, b):
    return np.abs(a.astype(np.int16) - b.astype(np.int16)).mean()


def test_b920_esfera_metalica_no_se_apaga_y_el_brillo_responde():
    pulido, mate, plastico, plastico_mate = [
        asp.miniatura_rgba(dict(color=AZUL, metalico=m, aspereza=r), 96)[24:72, 24:72, :3]
        for m, r in ((1, 0), (1, 1), (0, 0), (0, 1))]
    assert _distancia(pulido, mate) > 10
    assert _distancia(pulido, plastico) > 10
    assert np.percentile(np.abs(plastico.astype(int) - plastico_mate), 98) > 20
    # Fuera del brillo puntual, el cielo reflejado conserva el azul, sin convertirlo en negro.
    assert np.median(pulido[:16, 32:, 2]) > 175
    assert np.median(pulido[-16:, 32:, 2]) < 110
    assert int(pulido[..., 1].max()) > int(mate[..., 1].max()) + 30


@pytest.mark.parametrize("cara", [False, True], ids=["cuerpo", "cara"])
def test_b920_visor_sombrea_el_acabado_propio(cara):
    app = QApplication.instance() or QApplication([])
    if app.platformName() in ("offscreen", "minimal"):
        pytest.skip("Hace falta un contexto OpenGL de ventana (Xvfb con QT_QPA_PLATFORM=xcb en Linux).")
    sesion = api.Sesion()
    assert api.llamar(sesion, "create_sphere", {"radius": 40})["ok"]
    ventana = QWidget()
    ventana.doc = sesion.doc
    estado = sesion.doc.estado_final
    cid = next(iter(estado.cuerpos))
    ref = {"tipo": "cara", "cuerpo": cid}
    visor = Visor3D(ventana)
    visor.config.estilo_visual = "sombreado"
    visor.config.entorno = "fotomaton"
    visor.config.rejilla = False
    visor.config.visibilidad = dict.fromkeys(visor.config.visibilidad, False)
    visor.config.efectos = dict.fromkeys(visor.config.efectos, False)
    ventana.resize(240, 240)
    visor.setGeometry(0, 0, 240, 240)
    try:
        ventana.show()
        app.processEvents()
        assert visor.isValid()
        visor.set_modelo(estado, apariencias={cid: AZUL})
        visor.encuadrar()
        malla = visor._mallas[0]
        v, n = malla["v"], malla["n"]

        def pixeles(metal, rugosidad, previa=False):
            acabado = {"metalico": metal, "rugosidad": rugosidad}
            props = dict(apariencia=AZUL, acabado=acabado)
            ventana._previa_aspecto = {}
            if cara:
                if previa:
                    clave = (cid, json.dumps(ref, sort_keys=True))
                    ventana._previa_aspecto = {"acabados_caras": {clave: acabado}}
                else:
                    ventana.doc.propiedades[cid] = dict(apariencia=AZUL, caras=[dict(props, ref=ref)])
                visor.set_caras_pintadas([(cid, v, n, AZUL)])
                visor.set_opacidad_caras_aspecto({id(v): (ref, 1.0)}, {})
            else:
                if previa:
                    ventana._previa_aspecto = {"cuerpos": {cid: AZUL}, "acabados": {cid: acabado}}
                else:
                    ventana.doc.propiedades[cid] = props
                visor.set_colores_aspecto({cid: AZUL})
            img = visor.grabFramebuffer().convertToFormat(QImage.Format_RGBA8888)
            rgba = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.width(), 4)
            y, x = img.height() // 2, img.width() // 2
            d = min(y, x) * 3 // 10
            return rgba[y-d:y+d, x-d:x+d, :3].copy()

        pulido, mate, plastico, plastico_mate = (pixeles(m, r) for m, r in ((1, 0), (1, 1), (0, 0), (0, 1)))
        assert _distancia(pulido, mate) > 7
        assert _distancia(pulido, plastico) > 14
        assert np.percentile(np.abs(plastico.astype(int) - plastico_mate), 98) > 20
        assert _distancia(pulido, pixeles(1, 0, previa=True)) < 1
        assert _distancia(plastico_mate, pixeles(0, 1, previa=True)) < 1
    finally:
        ventana.close()
        app.processEvents()

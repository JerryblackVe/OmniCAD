"""B-1058: en la tarjeta Combinar, una superficie como herramienta dice en el mensaje de la tarjeta que es superficie y
manda a Dividir cuerpo (antes: «falló en el kernel»). El núcleo lo cubre `test_b1240_cortar_con_cara`."""
import time

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.ui.comando import hit_desde_ref
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 10})["ok"]
    assert api.llamar(s, "offset_surface", {"faces": ">Z", "distance": -5, "body": "Cuerpo1"})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1280, 800)
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    app.processEvents()


@pytest.mark.parametrize("operacion", ["unir", "cortar", "intersecar"])
def test_la_previa_de_combinar_con_una_superficie_dice_que_es_superficie(ventana, operacion):
    p = ventana.ejecutar_comando(CATALOGO["combinar"]())
    estado = ventana.doc.estado_final
    solido, superficie = list(estado.cuerpos)
    p.set_valor("objetivo", [hit_desde_ref({"tipo": "cuerpo", "cuerpo": solido}, estado)])
    p.set_valor("herramientas", [hit_desde_ref({"tipo": "cuerpo", "cuerpo": superficie}, estado)])
    p.set_valor("operacion", operacion)
    texto = ""
    for _ in range(50):
        QApplication.processEvents()
        texto = p.mensaje.text()
        if texto:
            break
        time.sleep(0.1)
    assert "es superficie" in texto and "Dividir cuerpo" in texto and "kernel" not in texto, texto

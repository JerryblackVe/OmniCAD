"""B-1374: aplicar un tema no se arrastra cuando otro hilo tiene ocupado el intérprete."""
import sys

from PySide6.QtWidgets import QApplication

from omnicad.ui import temas


def test_b1374_mientras_aplica_el_tema_el_turno_del_interprete_es_corto_y_despues_vuelve(monkeypatch):
    app = QApplication.instance() or QApplication([])
    antes, vistos = sys.getswitchinterval(), []
    qss = temas.qss_activo()

    def espiar():
        vistos.append(sys.getswitchinterval())
        return qss

    monkeypatch.setattr(temas, "qss_activo", espiar)
    temas.aplicar_a_app(app)
    assert vistos and vistos[0] < antes / 10
    assert sys.getswitchinterval() == antes
    assert type(app._estilo_omni).__module__.startswith("PySide6")     # sin estilo en Python: Qt no vuelve a preguntarle

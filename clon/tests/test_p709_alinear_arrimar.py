# -*- coding: utf-8 -*-
"""P-709: Alinear cara con cara puede solo arrimar, sin centrar la pieza sobre la otra."""
from omnicad import api
from omnicad.nucleo import geometria as geo


def _alinear(**extra):
    s = api.Sesion()
    for nombre, x, alto in (("Base", 0, 10), ("Pieza", 60, 15)):
        assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": alto, "x": x, "name": nombre})["ok"]
    r = api.llamar(s, "align_bodies", dict({"bodies": "Pieza", "source": "<X", "source_body": "Pieza",
                                           "destination": ">X", "destination_body": "Base"}, **extra))
    assert r["ok"], r
    pieza = next(c for c in s.doc.estado_final.cuerpos.values() if c.nombre == "Pieza")
    return [[round(x, 3) for x in p] for p in geo.caja_envolvente(pieza.forma)]


def test_sin_centrar_solo_arrima():
    assert _alinear(center=False) == [[10, -10, 0], [30, 10, 15]]      # toca la base y sigue apoyada en el piso


def test_por_defecto_sigue_centrando():
    assert _alinear() == [[10, -10, -2.5], [30, 10, 12.5]]


def test_punto_a_posicion_nace_en_el_punto_elegido(tmp_path):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from omnicad.ui.comando import hit_desde_ref
    from omnicad.ui.comandos import CATALOGO
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal

    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 10, "x": 60})["ok"]
    assert api.llamar(s, "create_sketch", {"plane": "XY"})["ok"]
    assert api.llamar(s, "draw_point", {"x": 70, "y": 10})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        v.show()
        estado = v.doc.estado_final
        p = v.ejecutar_comando(CATALOGO["mover_copiar"]())
        p.set_valor("tipo", "punto_a_posicion")
        p._activar(next(c for c in p.campos if c.clave == "origen"))
        boceto, br = next(iter(estado.bocetos.items()))
        punto = next(i for i, q in br.boceto.puntos.items() if abs(q.x - 70) < 1e-6)
        p._activar(next(c for c in p.campos if c.clave == "origen"))
        p._elegida(hit_desde_ref({"tipo": "punto_boceto", "boceto": boceto, "punto": punto}, estado))
        assert [p.valores[k] for k in "xyz"] == ["70 mm", "10 mm", "0 mm"]
        otro = api.llamar(s, "draw_point", {"x": 40, "y": 5})
        assert otro["ok"], otro
        estado = v.doc.estado_final
        boceto, br = next(iter(estado.bocetos.items()))
        punto = next(i for i, q in br.boceto.puntos.items() if abs(q.x - 40) < 1e-6)
        p._activar(next(c for c in p.campos if c.clave == "origen"))
        p._elegida(hit_desde_ref({"tipo": "punto_boceto", "boceto": boceto, "punto": punto}, estado))
        assert [p.valores[k] for k in "xyz"] == ["40 mm", "5 mm", "0 mm"]      # otro punto: la posición lo sigue
    finally:
        v.doc.modificado = False
        v.close()
        app.processEvents()


def test_la_tarjeta_alinear_arrima_y_los_pasos_de_antes_siguen_centrados():
    from omnicad.ui.comandos import CATALOGO
    campo = next(c for c in CATALOGO["alinear"]().campos(type("C", (), {"op": None})()) if c.clave == "centrar")
    assert campo.defecto is False

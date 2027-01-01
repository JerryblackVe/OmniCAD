# -*- coding: utf-8 -*-
"""P-732 a P-734: pared que la boquilla no imprime, redondeo apoyado en la cama y piezas que quedan al dividir."""
from omnicad import api
from omnicad.nucleo import geometria as geo, impresion


def ok(s, herramienta, **a):
    r = api.llamar(s, herramienta, a)
    assert r["ok"], r
    return r


def _avisos(r):
    return " ".join(r.get("warnings") or r.get("avisos") or r["result"].get("warnings") or [])


def _caja():
    s = api.Sesion()
    ok(s, "create_box", length=40, width=30, height=20, name="A")
    return s


def test_funciones_puras():
    assert impresion.aviso_pared(0.2) == "Pared de 0,2 mm: la boquilla de 0,4 no la imprime."
    assert impresion.aviso_pared(0.4) is None
    n, mayor, entran = impresion.resumen_piezas([geo.caja(300, 10, 10), geo.caja(20, 20, 20)])
    assert (n, entran) == (2, False)


def test_vaciado_avisa_la_pared_fina():
    assert "boquilla" in _avisos(ok(_caja(), "shell", body="A", faces=">Z", thickness=0.2))
    assert "boquilla" not in _avisos(ok(_caja(), "shell", body="A", faces=">Z", thickness=1))


def test_empalme_avisa_el_borde_de_la_cama():
    assert "cama" in _avisos(ok(_caja(), "fillet", edges="<Z", radius=1))
    assert "cama" not in _avisos(ok(_caja(), "fillet", edges=">Z", radius=1))


def test_dividir_dice_cuantas_piezas_quedan():
    r = ok(_caja(), "split_body", body="A", tool="YZ")["result"]
    assert r["pieces"] == 2 and r["largest_size"] == [20, 30, 20] and r["fits_bed"] is True


def _tarjeta(s, tmp_path, comando, **valores):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from omnicad.ui.comando import hit_desde_ref
    from omnicad.ui.comandos import CATALOGO
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal

    QApplication.instance() or QApplication([])
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    p = v.ejecutar_comando(CATALOGO[comando]())
    for clave, valor in valores.items():
        if callable(valor):
            valor = [hit_desde_ref(r, v.doc.estado_final) for r in valor(v.doc.estado_final)]
        p.set_valor(clave, valor)
    _previa(p)
    return v, p


def _previa(p):
    p._t_previa.stop()
    p._calcular_previa(en_ventana=True)


def _cuerpo(estado):
    return [{"tipo": "cuerpo", "cuerpo": next(iter(estado.cuerpos))}]


def _cerrar(v):
    v.doc.modificado = False
    v.close()


def test_tarjeta_vaciado_ofrece_dos_pasadas(tmp_path):
    v, p = _tarjeta(_caja(), tmp_path, "vaciado", caras=_cuerpo, espesor_interior="0.2")
    assert "boquilla" in p.mensaje.text() and "Usar 0,8 mm" in p.mensaje.text()
    p.mensaje.linkActivated.emit("#")
    _previa(p)
    assert p.valores["espesor_interior"] == "0.8 mm" and "boquilla" not in p.mensaje.text()
    _cerrar(v)


def test_tarjeta_empalme_cambia_a_chaflan(tmp_path):
    from omnicad import api as a

    def borde(estado):
        from omnicad.api import selectores as sl
        c = next(iter(estado.cuerpos.values()))
        s = a.Sesion()
        s.doc = v_doc[0]
        return [sl.referencia(c, e) for c, e in sl.elegir(s, "<Z", "arista", c.id)][:1]

    sesion, v_doc = _caja(), []
    v_doc.append(sesion.doc)
    v, p = _tarjeta(sesion, tmp_path, "empalme_3d", aristas=borde)
    assert "Cambiar a chaflán" in p.mensaje.text()
    p.mensaje.linkActivated.emit("#")
    assert v.panel.comando.CLAVE == "chaflan_3d" and len(v.panel.valores["aristas"]) == 1
    assert v.panel.valores["distancia"] == "1 mm"
    _cerrar(v)


def test_tarjeta_empalme_avisa_por_un_borde_de_otro_conjunto(tmp_path):
    from omnicad.api import selectores as sl
    sesion = _caja()

    def aristas(selector, estado):
        from omnicad.ui.comando import hit_desde_ref
        c = next(iter(estado.cuerpos.values()))
        return [hit_desde_ref(sl.referencia(x, y), estado) for x, y in sl.elegir(sesion, selector, "arista", c.id)][:1]

    v, p = _tarjeta(sesion, tmp_path, "empalme_3d", aristas=lambda e: [h["ref"] for h in aristas(">Z", e)])
    assert "cama" not in p.mensaje.text()
    p.comando._agregar_conjunto(p)
    p.set_valor("c_aristas", aristas("<Z", v.doc.estado_final))
    _previa(p)
    assert "cama" in p.mensaje.text() and "Cambiar a chaflán" not in p.mensaje.text()
    _cerrar(v)


def test_tarjeta_dividir_dice_las_piezas(tmp_path):
    v, p = _tarjeta(_caja(), tmp_path, "dividir_cuerpo", cuerpo=_cuerpo,
                    herramienta=lambda e: [{"tipo": "plano", "id": "YZ"}])
    assert "Quedan 2 piezas · la mayor 20 × 30 × 20 mm" in p.mensaje.text() and "Entra en" in p.mensaje.text()
    _cerrar(v)


def test_split_body_de_una_superficie_no_se_cae():
    s = api.Sesion()
    assert api.llamar(s, "create_surface_box", {"length": 20, "width": 20, "height": 20})["ok"]
    r = api.llamar(s, "split_body", {"body": next(iter(s.doc.estado_final.cuerpos)), "tool": "YZ"})
    assert r["ok"], r

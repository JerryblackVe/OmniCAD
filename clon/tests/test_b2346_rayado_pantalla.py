# -*- coding: utf-8 -*-
"""B-2346: el rayado del corte se ve como una raya cada 10 px en pantalla (con cualquier zoom, cámara y corte inclinado),
el zoom no recalcula el corte, y si se borraron todos los cuerpos elegidos la sección avisa en vez de no cortar."""
import numpy as np
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo.render_estilos import capas_a_objetos, paso_rayado, rayado_diagonal
from omnicad.timeline import analisis_vista as av
from omnicad.timeline import entidades as ent
from omnicad.ui.comandos.inspeccionar import ANALISIS_POR_TIPO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal

# tapa de 40 x 40 mm centrada, sobre el plano
CUADRADO = np.array([[-20, -20], [20, -20], [20, 20], [-20, -20], [20, 20], [-20, 20]], float)
ALTO = 900


def _camara(distancia, orto):
    a, b = np.radians(35), np.radians(25)
    atras = np.array([np.cos(b) * np.sin(a), -np.cos(b) * np.cos(a), np.sin(b)])
    derecha = np.cross([0, 0, 1], atras)
    derecha /= np.linalg.norm(derecha)
    return {"R": np.array([derecha, np.cross(atras, derecha), atras]), "objetivo": np.zeros(3), "distancia": distancia,
            "fov": 40.0, "ortografica": orto}


def _en_pantalla(puntos, cam):
    R = np.asarray(cam["R"], float)
    p = (puntos - cam["objetivo"] - R[2] * cam["distancia"]) @ R.T
    prof = cam["distancia"] if cam["ortografica"] else -p[:, 2:3]
    return p[:, :2] / prof * ALTO / (2 * np.tan(np.radians(cam["fov"]) / 2))


@pytest.mark.parametrize("orto", [True, False])
@pytest.mark.parametrize("distancia", [120.0, 600.0])
@pytest.mark.parametrize("giro", [0.0, 50.0])
def test_las_rayas_quedan_a_10_px_en_pantalla(orto, distancia, giro):
    plano = geo.Plano("XY").girado(giro)
    tris = (CUADRADO[:, :1] * plano.u + CUADRADO[:, 1:] * plano.v + plano.origen).reshape(-1, 3, 3)
    cam = _camara(distancia, orto)
    segs = rayado_diagonal(tris, plano, paso_rayado(tris, plano, cam, ALTO))
    pantalla = _en_pantalla(segs, cam).reshape(-1, 2, 2)
    largos = pantalla[:, 1] - pantalla[:, 0]
    pantalla = pantalla[np.linalg.norm(largos, axis=1) > 5]
    # distancia de cada raya a la que pasa por el centro, medida perpendicular a ella
    cerca = pantalla[np.argsort(np.linalg.norm(pantalla.mean(1), axis=1))]
    d = cerca[0, 1] - cerca[0, 0]
    normal = np.array([-d[1], d[0]]) / np.linalg.norm(d)
    niveles = np.unique(np.round(cerca.mean(1) @ normal, 1))
    saltos = np.diff(niveles)
    saltos = saltos[saltos > 1]                             # las dos mitades de una raya comparten nivel
    medio = len(saltos) // 2
    assert saltos[max(medio - 1, 0):medio + 2] == pytest.approx(10.0, abs=1.0)


def test_de_canto_no_se_dibujan_rayas_y_con_zoom_extremo_hay_tope():
    tris = (CUADRADO[:, :1] * [1, 0, 0] + CUADRADO[:, 1:] * [0, 1, 0]).reshape(-1, 3, 3)
    frente = {"R": np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], float), "objetivo": np.zeros(3), "distancia": 100.0,
              "fov": 40.0, "ortografica": True}
    assert paso_rayado(tris, geo.Plano("XY"), frente, ALTO) is None
    assert not len(rayado_diagonal(tris, geo.Plano("XY"), None))
    assert len(rayado_diagonal(tris, geo.Plano("XY"), 1e-9)) < 40000


def test_un_vertice_justo_en_una_raya_no_rompe_el_recorte():
    v = 7 * 0.02                                            # (7 * 0.02) / 0.02 da 7.000000000000001
    a, b, c = (v, 0.0), (v + 1, 0.0), (v - 1, 1.0)          # triángulo de área 0,5 en coordenadas (s, t)
    seg = rayado_diagonal(None, geo.Plano("XY"), 0.02, np.array([[a, b], [b, c], [c, a]])).reshape(-1, 2, 3)
    assert np.linalg.norm(seg[:, 1] - seg[:, 0], axis=1).sum() == pytest.approx(0.5 / 0.02, rel=0.05)


def _llamar(s, nombre, **argumentos):
    r = api.llamar(s, nombre, argumentos)
    assert r["ok"], r
    return r["result"]


def _dos_cajas():
    s = api.Sesion()
    _llamar(s, "create_box", length=10, width=10, height=10)
    cid = _llamar(s, "create_box", length=10, width=10, height=10, x=30)["bodies_created"][0]["id"]
    return s, cid


def test_la_tapa_guarda_triangulos_y_la_imagen_los_raya():
    s, _cid = _dos_cajas()
    datos = av.calcular("seccion", {"plano": {"tipo": "plano", "id": "XY"}, "desfase_mm": 5.0, "rayado": True},
                        s.doc.estado_final)
    rayados = [c for c in datos["capas"] if c[0] == "rayado"]
    assert len(rayados) == 2 and len(rayados[0][1]) % 3 == 0
    cam = _camara(100.0, False)
    assert len(capas_a_objetos(rayados, cam, ALTO)[0]["v"]) > 6


def test_con_dos_cortes_el_rayado_se_recorta_como_la_tapa():
    s, _cid = _dos_cajas()
    cortes = [av.calcular("seccion", {"plano": {"tipo": "plano", "id": p}, "desfase_mm": d, "rayado": True}, s.doc.estado_final)
              for p, d in (("XY", 5.0), ("XZ", 0.0))]
    total = av.combinar(cortes)
    normal, origen = cortes[1]["cortes"][0]
    tapa_xy = next(c for c in total["capas"] if c[0] == "rayado")      # la primera: del corte XY, recortada por el XZ
    assert len(tapa_xy[1]) % 3 == 0 and ((tapa_xy[1] - origen) @ normal <= 2e-3).all()
    seg = rayado_diagonal(tapa_xy[1], tapa_xy[3], 1.0)
    assert len(seg) and ((seg - origen) @ normal <= 2e-3).all()


def test_si_se_borraron_todos_los_cuerpos_elegidos_avisa(tmp_path):
    app = QApplication.instance() or QApplication([])
    s, cid = _dos_cajas()
    params = {"plano": {"tipo": "plano", "id": "XY"}, "desfase_mm": 5.0, "cuerpos": [cid], "rayado": True}
    s.doc.agregar_analisis("seccion", params, "Corte")
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    avisos = []
    v.aviso_flotante = lambda texto, *a, **k: avisos.append(texto)
    try:
        v.aplicar_analisis()
        visor = v.visor
        tapa = next(c for c in visor._capas["analisis"] if c[0] == "rayado")
        pocas = len(visor._rayado(tapa[1], tapa[3]))
        visor.acercar(6)
        assert len(visor._rayado(tapa[1], tapa[3])) > 1.5 * pocas > 0      # el zoom rehace las rayas, no el corte
        assert next(c for c in visor._capas["analisis"] if c[0] == "rayado")[1] is tapa[1]

        v.doc.eliminar(cid.split(".c")[0])
        app.processEvents()
        v.aplicar_analisis()
        v.aplicar_analisis()
        assert [a for a in avisos if "Corte" in a] == ["«Corte» no se ve: falta lo que usaba. Editalo."]
        with pytest.raises(ent.ErrorReferencia, match="cuerpos elegidos"):
            av.calcular("seccion", params, v.doc.estado_final)

        comando = ANALISIS_POR_TIPO["seccion"]()
        comando.editando = "Corte"
        from omnicad.ui.comando import ContextoComando
        panel = v.ejecutar_comando(comando, valores=comando.desde_params(params, ContextoComando(v.doc, v)))
        for _ in range(100):
            panel._calcular_previa()
            app.processEvents()
            if "cuerpos" in panel.mensaje.text():
                break
        assert "Se borraron los cuerpos elegidos" in panel.mensaje.text() and not panel.boton_ok.isEnabled()
        panel.cancelar()
    finally:
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        app.processEvents()

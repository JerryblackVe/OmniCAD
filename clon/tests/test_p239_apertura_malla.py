# -*- coding: utf-8 -*-
"""P-239: abrir una malla grande rápido. Unir vértices en Rust (con caída a numpy), la malla sin el proceso aparte y la
receta comprimida igual que antes. Banco por etapa: `evidencias/apertura_malla/medir.py`."""
import numpy as np
import pytest

from omnicad import nativo
from omnicad.io_archivos import exportar as ex
from omnicad.io_archivos.abrir_externo import documento_desde_archivo
from omnicad.nucleo import geometria as g
from omnicad.nucleo import malla as ml


class _Cuerpo:
    def __init__(self, forma):
        self.forma, self.tipo, self.nombre, self.apariencia, self.id = forma, "solido", "caja", None, "c1"


def _como_antes(tris):
    """La versión anterior a P-239 (np.unique por filas), de referencia."""
    p = np.asarray(tris, float).reshape(-1, 3)
    unicos, primero, inv = np.unique(p, axis=0, return_index=True, return_inverse=True)
    orden = np.argsort(primero)
    rango = np.empty_like(orden)
    rango[orden] = np.arange(len(orden))
    return unicos[orden], rango[inv.reshape(-1)].reshape(-1, 3)


def _tris_modificados():
    """Triángulos de un cuerpo ya modificado por pasos anteriores: caja agujereada (booleana), mallada y refinada."""
    forma = g.cortar_varias(g.caja(20, 10, 6, (0, 0, 0)), [g.cilindro(2, 10, (10, 5, -2))])
    m = ml.refinar_triangulos(ml.desde_brep(forma), longitud_maxima=2.0)
    assert len(m.caras) > 500
    return m.triangulos()


@pytest.mark.skipif(not hasattr(nativo.disponible(), "unir_vertices"), reason="sin el módulo Rust con unir_vertices")
def test_rust_igual_a_numpy_y_a_lo_de_antes():
    tris = _tris_modificados()
    m = ml.Malla.desde_triangulos(tris)
    v, c = _como_antes(tris)
    assert np.array_equal(m.vertices, v) and np.array_equal(m.caras, c)
    u, i = ml._unir_vertices(np.ascontiguousarray(tris.reshape(-1, 3)))
    assert np.array_equal(u, v) and np.array_equal(i.reshape(-1, 3), c)


@pytest.mark.parametrize("motor", [None, object()], ids=["sin_modulo", "modulo_viejo"])
def test_sin_rust_cae_a_numpy(monkeypatch, motor):
    tris = _tris_modificados()
    monkeypatch.setattr(nativo, "disponible", lambda: motor)
    m = ml.Malla.desde_triangulos(tris)
    v, c = _como_antes(tris)
    assert np.array_equal(m.vertices, v) and np.array_equal(m.caras, c)


@pytest.mark.parametrize("sin_rust", [False, True])
def test_cero_negativo_es_el_mismo_vertice(monkeypatch, sin_rust):
    if sin_rust:
        monkeypatch.setattr(nativo, "disponible", lambda: None)
    tris = np.array([[[0.0, 0, 0], [1, 0, 0], [0, 1, 0]], [[-0.0, 0, -0.0], [0, 1, 0], [0, 0, 1]]])
    m = ml.Malla.desde_triangulos(tris)
    assert len(m.vertices) == 4 and m.caras.tolist() == [[0, 1, 2], [0, 2, 3]]


def test_receta_de_la_malla_ida_y_vuelta():
    m = ml.desde_brep(g.caja(10, 20, 30, (5, 0, 0)))
    otra = ml.Malla.desde_dict(m.a_dict())
    assert np.array_equal(otra.vertices, m.vertices) and np.array_equal(otra.caras, m.caras)
    assert np.array_equal(otra.grupos, m.grupos)


def test_con_ventana_la_malla_no_va_al_proceso_aparte(tmp_path, monkeypatch):
    """La malla no usa OpenCascade: mandarla al proceso aparte y traerla costaba 4,7 s de 15,6 (STL de 100 MB)."""
    from omnicad.nucleo import aislado
    ruta = tmp_path / "caja.stl"
    ex.exportar([_Cuerpo(g.caja(10, 20, 30, (5, 0, 0)))], ruta)
    monkeypatch.setattr(aislado, "correr_json", lambda *a, **k: pytest.fail("mandó la malla al proceso aparte"))
    doc, avisos = documento_desde_archivo(ruta, esperar=lambda _s: None)
    c = next(iter(doc.estado_final.cuerpos.values()))
    assert avisos == [] and doc.resultados[0].estado == "ok" and c.tipo == "malla"
    assert c.forma.volumen() == pytest.approx(6000, rel=1e-6)

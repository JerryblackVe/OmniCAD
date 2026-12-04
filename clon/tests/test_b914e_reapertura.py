# -*- coding: utf-8 -*-
"""B-914e: al reabrir «paleta lucia» (19 pasos, un proyecto chico) se rehacían las proyecciones de Boceto4 con una búsqueda
cuadrática (2,1 M de `hypot`) y la ventana mallaba los 40 cuerpos (1,65 s en Windows): la caché local de mallas era solo
de los proyectos grandes."""
import numpy as np

from omnicad import api
from omnicad.io_archivos import proyecto
from omnicad.nucleo import aislado
from omnicad.restricciones.boceto import Boceto
from omnicad.timeline import calculo_aislado, documento


def test_proyeccion_comparte_el_primer_punto_a_menos_de_1e6():
    """La búsqueda por celdas da lo mismo que la lineal: comparte el PRIMER proyectado a menos de 1e-6 (también del otro
    lado del borde de una celda) y no uno a 1,5e-6."""
    b = Boceto()
    borde = 2e-6 * 7                                  # x * 5e5 = 7: borde exacto de una celda
    (l1,) = b.agregar_proyeccion([("linea", None, (borde - 4e-7, 0), (10, 0))])
    (l2,) = b.agregar_proyeccion([("linea", None, (borde - 4e-7 + 1.5e-6, 0), (10, 5))])
    (l3,) = b.agregar_proyeccion([("linea", None, (borde + 4e-7, 0), (0, 5))])
    (l4,) = b.agregar_proyeccion([("linea", None, (10, 3e-7), (20, 0))])
    p1, p2, p3, p4 = (b.curvas[i].puntos()[0] for i in (l1, l2, l3, l4))
    assert p2 != p1 and p3 == p1                      # p3 está a 8e-7 de p1 y a 7e-7 de p2: gana el primero
    assert p4 == b.curvas[l1].puntos()[1]


def test_reapertura_de_un_proyecto_chico_toma_las_mallas_de_la_cache(tmp_path, monkeypatch):
    """La primera apertura pide guardar las mallas que se ven; la segunda (desde la caché local) las trae y no pide nada.
    Cuerpo ya modificado por un paso anterior (caja con empalme)."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "datos"))
    monkeypatch.setattr(documento, "_SEGUNDOS_CACHE", 0)
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 30, "width": 20, "height": 10, "name": "Caja"})["ok"]
    assert api.llamar(s, "fillet", {"edges": "|Z", "radius": 2, "body": "Caja"})["ok"]
    ruta = tmp_path / "pieza.omnicad"
    proyecto.guardar(s.doc, ruta, incluir_cache=False)
    mallar = (None, 0.5)
    monkeypatch.setattr(aislado, "MALLAR", mallar)
    primera = proyecto.abrir(ruta)
    destino = proyecto.ruta_mallas_local(ruta, mallar)
    assert primera._mallas_por_guardar == destino
    ((cid, cuerpo),) = primera.estado_final.cuerpos.items()
    malla = calculo_aislado._malla(cuerpo.forma, *mallar)
    proyecto.guardar_mallas_local(destino, {cid: malla}, {cid: cuerpo})     # lo que hace la ventana (`_abierto`)
    segunda = proyecto.abrir(ruta)
    assert not hasattr(segunda, "_mallas_por_guardar")
    assert all(np.array_equal(x, y) for x, y in zip(malla, segunda.estado_final._mallas_hijo[cid], strict=True))
    assert segunda.estado_final.cuerpos[cid].forma is not None and len(segunda.estado_final._mallas_hijo) == 1

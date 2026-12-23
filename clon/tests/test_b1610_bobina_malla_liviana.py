"""B-1610: la malla del visor de una Bobina fina (Ø20, sección 2, 5 vueltas) tenía 93 000 triángulos y tardaba 1,4 s."""
import time

import numpy as np

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import render_cpu as rc
from omnicad.nucleo import solidos_crear as sc

_ACABADO = {"metalico": 1.0, "rugosidad": 0.2, "nombre": "", "categoria": "", "transparencia": 0.0, "barniz": 0.0,
            "patron": "", "color2": None}


def _bobina():
    return sc.bobina((0, 0, 0), (0, 0, 1), diametro=20, revoluciones=5, altura=30, tamano_seccion=2)


def _imagen(v, n):
    cam = rc.camara(np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], float), (0, -10, 15), 40, 40)
    obj = [{"v": v.astype(float), "n": n.astype(float), "color": [0.74, 0.76, 0.79], "acabado": _ACABADO}]
    return rc.renderizar(obj, cam, ancho=320, alto=320, supermuestreo=1)[..., :3].astype(float)


def test_bobina_con_pocos_triangulos_y_brillo_liso():
    forma = _bobina()
    t = time.perf_counter()
    v, n = rc.malla_suave(forma, rc.deflexion_automatica(forma), 0.3, rehacer=True)
    assert time.perf_counter() - t < 1.0                    # antes 1,4 s (0,18 s medido en Oracle)
    assert 15000 < len(v) // 3 < 60000                      # antes 93 000
    ref = _imagen(*rc.malla_suave(forma, 0.01, 0.06, rehacer=True))        # malla muy fina: la imagen «verdadera»
    error = np.abs(_imagen(v, n) - ref).max(2)
    assert np.sqrt((error ** 2).mean()) < 2.0               # la de 93 000 triángulos daba 1,3; BRepMesh con 21 000, 2,1
    assert np.abs(n).sum(1).min() > 0.9                     # normales de la superficie en cada nodo, no promediadas


def test_la_grilla_cubre_toda_la_bobina_y_solo_se_usa_para_dibujar():
    forma = _bobina()
    liso = sum(np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1).sum() / 2
               for _c, t in _por_cara(forma, liso=True))
    assert abs(liso - geo.area(forma)) < 0.01 * geo.area(forma)
    solto = sum(len(t) for _c, t in geo.teselar_por_cara(forma, 0.0168, 0.3, rehacer=True))
    assert solto > 60000                                    # `teselar_por_cara` (mallas para soldar) sigue con BRepMesh


def _por_cara(forma, liso):
    agrupadas = {}
    for cara, parche, tri, loc in geo._triangulaciones_vista(forma, 0.0168, 0.3, True, liso=liso):
        agrupadas.setdefault(cara, []).append(geo._triangulos_cara(parche, tri, loc))
    return [(c, np.concatenate(p)) for c, p in agrupadas.items()]


def test_bobina_ya_cortada_cae_al_mallado_normal():
    forma = geo.cortar_varias(_bobina(), [geo.caja(30, 30, 10, (-15, -15, 5))])
    partes = _por_cara(forma, liso=True)
    assert sum(len(t) for _c, t in partes) > 1000
    assert geo.es_valida(forma)


def test_una_bobina_recalculada_reusa_su_malla_y_la_seleccion_usa_la_que_se_ve():
    """B-1610: rehacer tras Deshacer devuelve otra forma con el mismo contenido: el visor no la vuelve a mallar."""
    from PySide6.QtWidgets import QApplication

    from omnicad.ui.visor3d import Visor3D
    QApplication.instance() or QApplication([])
    visor = Visor3D()
    primera = visor.datos_cuerpo(_bobina())
    otra = _bobina()
    t = time.perf_counter()
    repetida = visor.datos_cuerpo(otra)
    assert time.perf_counter() - t < 0.05
    assert repetida[0] is otra and repetida[1] is primera[1]
    # una forma cambiada por un paso posterior no hereda la malla vieja
    cortada = geo.cortar_varias(_bobina(), [geo.caja(30, 30, 10, (-15, -15, 5))])
    assert visor.datos_cuerpo(cortada)[1] is not primera[1]
    visor.invalidar_teselado()                      # cambiar la calidad de gráficos sí vuelve a mallar
    assert visor.datos_cuerpo(_bobina())[1] is not primera[1]
    visor._formas = {1: otra}
    assert 15000 < len(visor._datos_pick(1)[1]) < 60000      # la misma grilla que se dibuja, no los 93 000 de BRepMesh
    visor.deleteLater()


def test_sin_huella_se_malla_como_siempre():
    assert geo.huella_forma(None) is None
    assert geo.huella_forma(geo.caja(1, 1, 1)) == geo.huella_forma(geo.caja(1, 1, 1))
    muchas = geo.compuesto([geo.caja(1, 1, 1, (i * 3, 0, 0)) for i in range(4)])
    assert geo.huella_forma(muchas) is None          # 24 caras: fuera del tope

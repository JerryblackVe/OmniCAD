"""B-2368 y B-2369: la calcomanía queda donde se puso. Gira y se mueve con su cuerpo, y un paso posterior que corta o
agranda la cara no la vuelve a centrar. Lo guardado con la 0.4.0 (sin «version_calcomania») sigue como estaba."""
import numpy as np
import pytest
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from PIL import Image

from omnicad import api
from omnicad.nucleo import aislado
from omnicad.nucleo import geometria as geo
from omnicad.nucleo.intercambio import brep_a_texto
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import Contexto, EstadoModelo, OpCongelada
from omnicad.timeline.ops_insertar import calcomanias_vigentes


@pytest.fixture
def imagen(tmp_path):
    ruta = tmp_path / "imagen.png"
    Image.new("RGBA", (80, 40), (255, 0, 0, 255)).save(ruta)
    return str(ruta)


def llamar(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def caja(imagen, cara=">Z", **decal):
    """Caja 40×30×20 (centro en (0, 0, 10)) con una calcomanía corrida y girada, para que se note cualquier cambio."""
    s = api.Sesion()
    llamar(s, "create_box", length=40, width=30, height=20)
    llamar(s, "set_decal", image=imagen, face=cara, **{"width": 12, "x": 5, "y": 2, "angle": 20, **decal})
    return s, s.doc.operaciones[-1].id


def cuerpo(s):
    return next(iter(s.doc.estado_final.cuerpos))


def vista(s, ident):
    v = dict(calcomanias_vigentes(s.doc, s.doc.estado_final))
    assert ident in v, f"la calcomanía desapareció: {list(v)}"
    return v[ident]


def donde_cae(d):
    """Matriz que lleva (u, v, 1) de la imagen al punto 3D, sobre una cara plana."""
    uv = np.c_[d["malla"]["uv"], np.ones(len(d["malla"]["uv"]))]
    return np.linalg.lstsq(uv, d["malla"]["vertices"], rcond=None)[0]


def giro(rx=0, ry=0, rz=0, centro=(0, 0, 10), mas=(0, 0, 0)):
    """La matriz de «Mover › Movimiento libre»: gira en X, Y, Z alrededor de `centro` y después suma `mas`."""
    m = np.identity(3)
    for eje, grados in enumerate((rx, ry, rz)):
        c, s = np.cos(np.radians(grados)), np.sin(np.radians(grados))
        r = np.identity(3)
        a, b = (eje + 1) % 3, (eje + 2) % 3
        r[a, a], r[a, b], r[b, a], r[b, b] = c, -s, s, c
        m = r @ m
    return m, np.asarray(centro) - m @ centro + mas


def sigue_al_cuerpo(antes, despues, m, t):
    """Cada vértice de la imagen movida está donde quedó el suyo y muestra el mismo punto de la imagen."""
    v0, v1 = antes["malla"]["vertices"] @ m.T + t, despues["malla"]["vertices"]
    assert len(v0) == len(v1)
    distancia = np.linalg.norm(v1[:, None] - v0[None], axis=2)
    cerca = distancia.argmin(axis=1)
    assert distancia.min(axis=1).max() < 1e-3
    # lejos de la costura del cilindro de radio 20 (±62,8 mm, atrás de la imagen): ahí un triángulo vale por cualquier lado
    fuera = np.abs(despues["malla"]["coordenadas"][:, 0]) < 55
    assert fuera.any()
    assert np.allclose(despues["malla"]["uv"][fuera], antes["malla"]["uv"][cerca][fuera], atol=1e-3)


GIROS = [dict(rz=30), dict(rz=90), dict(rz=180), dict(rx=90), dict(rx=180), dict(ry=30), dict(rx=90, ry=90, rz=90)]


@pytest.mark.parametrize("g", GIROS, ids=[str(g) for g in GIROS])
def test_gira_con_el_cuerpo(imagen, g):
    s, ident = caja(imagen)
    antes = vista(s, ident)
    llamar(s, "move_body", body=[cuerpo(s)], rotate=[g.get(k, 0) for k in ("rx", "ry", "rz")])
    sigue_al_cuerpo(antes, vista(s, ident), *giro(**g))


def test_encadenado_trasladar_girar_y_cortar_en_proceso_aparte(imagen, monkeypatch):
    s, ident = caja(imagen)
    antes = vista(s, ident)
    llamar(s, "move_body", body=[cuerpo(s)], translate=[50, 7, 3])
    llamar(s, "move_body", body=[cuerpo(s)], rotate=[90, 0, 0])
    m, t = giro(rx=90, centro=(50, 7, 13))
    t = m @ (50, 7, 3) + t
    sigue_al_cuerpo(antes, vista(s, ident), m, t)
    llamar(s, "create_box", length=10, width=10, height=4, x=60, y=20, z=21, operation="cut")    # y le cortan la cara
    esperado = donde_cae(vista(s, ident))
    assert np.allclose(esperado, donde_cae(antes) @ m.T + [[0, 0, 0], [0, 0, 0], t], atol=1e-6)
    # otra vez con todo recalculado en el proceso aparte (B-48): el padre no corre el kernel
    monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 2)
    s.doc.recalcular()
    assert np.allclose(donde_cae(vista(s, ident)), esperado, atol=1e-6)


def test_cilindro_y_esfera_giran_con_el_cuerpo(imagen):
    for crear, cara, centro in (("create_cylinder", "%CYLINDER", (0, 0, 20)), ("create_sphere", "%SPHERE", None)):
        s = api.Sesion()
        llamar(s, crear, **({"radius": 20, "height": 40} if centro else {"radius": 20}))
        llamar(s, "set_decal", image=imagen, face=cara, width=15, x=6, y=3, angle=15)
        ident = s.doc.operaciones[-1].id
        antes = vista(s, ident)
        caja_ = geo.caja_envolvente(s.doc.estado_final.cuerpos[cuerpo(s)].forma)
        centro = centro or tuple((np.array(caja_[0]) + caja_[1]) / 2)
        llamar(s, "move_body", body=[cuerpo(s)], rotate=[90, 0, 30], translate=[5, 0, 0])
        sigue_al_cuerpo(antes, vista(s, ident), *giro(rx=90, rz=30, centro=centro, mas=(5, 0, 0)))


CAMBIOS = {
    "cortar_esquina": dict(length=10, width=40, height=10, x=20, y=0, z=15, operation="cut"),
    "cortar_medio_lado": dict(length=30, width=60, height=10, x=-25, y=0, z=15, operation="cut"),
    "agrandar_derecha": dict(length=20, width=30, height=20, x=30, y=0, z=0, operation="join"),
    "agrandar_izquierda": dict(length=100, width=30, height=20, x=-70, y=0, z=0, operation="join"),
}


def test_subir_la_cara_la_lleva_sin_correrla(imagen):
    s, ident = caja(imagen)
    antes = donde_cae(vista(s, ident))
    llamar(s, "move_faces", faces=">Z", translate=[0, 0, 5])
    assert np.allclose(donde_cae(vista(s, ident)), antes + [[0, 0, 0], [0, 0, 0], [0, 0, 5]], atol=1e-6)


@pytest.mark.parametrize("cambio", CAMBIOS)
def test_cortar_o_agrandar_la_cara_no_la_corre(imagen, cambio):
    s, ident = caja(imagen)
    antes = donde_cae(vista(s, ident))
    llamar(s, "create_box", **CAMBIOS[cambio])
    assert np.allclose(donde_cae(vista(s, ident)), antes, atol=1e-6)


def test_cortar_un_cilindro_no_la_corre(imagen):
    s = api.Sesion()
    llamar(s, "create_cylinder", radius=20, height=40)
    llamar(s, "set_decal", image=imagen, face="%CYLINDER", width=15)
    ident = s.doc.operaciones[-1].id

    def ajuste(d):
        v = d["malla"]["vertices"]
        return np.c_[np.arctan2(v[:, 1], v[:, 0]), v[:, 2], np.ones(len(v))]

    antes = vista(s, ident)
    lejos = np.abs(np.arctan2(antes["malla"]["vertices"][:, 1], antes["malla"]["vertices"][:, 0])
                   - np.arctan2(*antes["malla"]["plano"].origen[1::-1])) < 1.5        # sin la costura
    mapa = np.linalg.lstsq(ajuste(antes)[lejos], antes["malla"]["uv"][lejos], rcond=None)[0]
    llamar(s, "create_box", length=60, width=60, height=10, x=0, y=0, z=35, operation="cut")       # recorta arriba
    llamar(s, "create_box", length=10, width=60, height=60, x=20, y=0, z=0, operation="cut")       # y un costado
    despues = vista(s, ident)
    v = despues["malla"]["vertices"]
    cerca = np.abs(np.arctan2(v[:, 1], v[:, 0]) - np.arctan2(*antes["malla"]["plano"].origen[1::-1])) < 1.5
    assert cerca.sum() > 10
    assert np.allclose((ajuste(despues) @ mapa)[cerca], despues["malla"]["uv"][cerca], atol=1e-2)


def test_copia_trasladada_y_simetria_llevan_la_imagen_en_su_lugar(imagen):
    s, ident = caja(imagen, angle=0)
    antes = donde_cae(vista(s, ident))
    original = cuerpo(s)
    llamar(s, "move_body", body=[original], translate=[100, 0, 0], copy=True)
    llamar(s, "mirror", bodies=[original], plane="YZ")
    copias = [d for i, d in calcomanias_vigentes(s.doc, s.doc.estado_final) if i.startswith(ident + "@")]
    assert len(copias) == 2
    movida, espejada = sorted(copias, key=lambda d: -donde_cae(d)[2][0])
    assert np.allclose(donde_cae(movida), antes + [[0, 0, 0], [0, 0, 0], [100, 0, 0]], atol=1e-6)
    # la simetría: en el lugar reflejado y legible (la imagen no sale al revés)
    u, v, o = donde_cae(espejada)
    medio = antes.T @ (0.5, 0.5, 1)
    assert np.allclose((u + v) / 2 + o, medio * (-1, 1, 1), atol=1e-6)
    assert np.cross(u, v)[2] > 0 and np.allclose(u, antes[0]) and np.allclose(v, antes[1])


def test_escalar_lleva_la_imagen_sin_perderla(imagen):
    s, ident = caja(imagen)
    antes = donde_cae(vista(s, ident)).T @ (0.5, 0.5, 1)
    llamar(s, "scale_body", bodies=[cuerpo(s)], factor=2)
    # el centro de la imagen se va con la escala desde el origen; los tamaños los mira el test que sigue
    assert np.allclose(donde_cae(vista(s, ident)).T @ (0.5, 0.5, 1), antes * 2, atol=0.03)
    llamar(s, "scale_body", bodies=[cuerpo(s)], scale_type="non_uniform", factor_y=2)
    vista(s, ident)      # sin un marco que conservar, se vuelve a poner sobre la cara como antes: no desaparece


@pytest.mark.parametrize("factor", [2, 0.5])
def test_b2383_la_imagen_crece_y_se_achica_con_la_pieza(imagen, factor):
    s, ident = caja(imagen)
    antes = vista(s, ident)
    llamar(s, "scale_body", bodies=[cuerpo(s)], factor=factor)      # desde el origen
    despues = vista(s, ident)
    for clave in ("ancho", "alto", "dx", "dy"):
        assert despues[clave] == pytest.approx(antes[clave] * factor), clave
    assert np.allclose(donde_cae(despues), donde_cae(antes) * factor, atol=0.03)      # el despegue de la cara no escala
    llamar(s, "move_body", body=[cuerpo(s)], translate=[30, 0, 0], rotate=[0, 0, 90])      # y mover después
    movida = vista(s, ident)
    assert movida["ancho"] == pytest.approx(antes["ancho"] * factor)
    m, t = giro(rz=90, centro=(0, 0, 10 * factor), mas=(30, 0, 0))
    assert np.allclose(donde_cae(movida), donde_cae(despues) @ m.T + [[0, 0, 0], [0, 0, 0], t], atol=1e-6)


@pytest.mark.parametrize("factor", [2, 0.5])
def test_b2383_en_un_cilindro(imagen, factor):
    s = api.Sesion()
    llamar(s, "create_cylinder", radius=20, height=40)
    llamar(s, "set_decal", image=imagen, face="%CYLINDER", width=20, x=3, y=2)
    ident = s.doc.operaciones[-1].id
    antes = vista(s, ident)
    llamar(s, "scale_body", bodies=[cuerpo(s)], factor=factor)
    despues = vista(s, ident)
    assert despues["ancho"] == pytest.approx(20 * factor)
    for extremo in (np.min, np.max):
        np.testing.assert_allclose(extremo(despues["malla"]["vertices"], 0),
                                   extremo(antes["malla"]["vertices"], 0) * factor, atol=0.1)


def test_b2383_escala_despareja_y_0_4_0_conservan_sus_mm(imagen):
    s, ident = caja(imagen)
    llamar(s, "scale_body", bodies=[cuerpo(s)], scale_type="non_uniform", factor_y=2)
    assert vista(s, ident)["ancho"] == pytest.approx(12)
    s, ident = caja(imagen)
    s.doc.operacion(ident).p["version_calcomania"] = 1      # como la trae la migración de un archivo viejo
    s.doc.recalcular()
    llamar(s, "scale_body", bodies=[cuerpo(s)], factor=2)
    assert vista(s, ident)["ancho"] == pytest.approx(12)


def test_un_archivo_de_la_0_4_0_abre_igual(imagen):
    s, ident = caja(imagen)
    antes = donde_cae(vista(s, ident))
    llamar(s, "move_body", body=[cuerpo(s)], rotate=[0, 0, 90])
    nueva = donde_cae(vista(s, ident))
    receta = s.doc.a_dict()
    paso = next(o for o in receta["operaciones"] if o["id"] == ident)
    assert paso["params"].pop("version_calcomania") == 2
    viejo = Documento.desde_dict(receta)
    assert viejo.operacion(ident).p["version_calcomania"] == 1
    d = dict(calcomanias_vigentes(viejo, viejo.estado_final))[ident]
    assert not np.allclose(donde_cae(d), nueva)                    # la regla de antes: ejes del mundo
    assert np.allclose(donde_cae(d)[:2], antes[:2], atol=1e-6)     # la imagen no gira con el cuerpo, como la guardó


def test_copia_hecha_antes_de_pegarla_la_sigue_llevando(imagen):
    s = api.Sesion()
    llamar(s, "create_box", length=40, width=30, height=20)
    original = cuerpo(s)
    llamar(s, "move_body", body=[original], translate=[100, 0, 0], copy=True)
    llamar(s, "set_decal", image=imagen, face=">Z", body=original, width=12, x=5)
    ident = s.doc.operaciones[-1].id
    copia = [d for i, d in calcomanias_vigentes(s.doc, s.doc.estado_final) if i.startswith(ident + "@")]
    assert len(copia) == 1
    assert np.allclose(donde_cae(copia[0]), donde_cae(vista(s, ident)) + [[0, 0, 0], [0, 0, 0], [100, 0, 0]], atol=1e-6)


def test_sin_calcomania_los_cuerpos_movidos_no_anotan_nada_y_la_cache_los_guarda():
    s = api.Sesion()
    llamar(s, "create_box", length=40, width=30, height=20)
    llamar(s, "move_body", body=[cuerpo(s)], rotate=[0, 0, 90])
    assert all("pose" not in vars(c) for c in s.doc.estado_final.cuerpos.values())
    assert len(s.doc.pasos_para_cache(minimo=0)) == 2


def test_guardar_y_reabrir_con_la_cache_la_deja_igual(imagen, tmp_path, monkeypatch):
    from omnicad.io_archivos import proyecto
    from omnicad.timeline import documento

    monkeypatch.setattr(documento, "_SEGUNDOS_CACHE", 0.0)       # que se guarde todo paso que la caché acepte
    s, ident = caja(imagen)
    llamar(s, "move_body", body=[cuerpo(s)], rotate=[90, 0, 0])
    llamar(s, "create_box", length=10, width=10, height=4, x=15, y=0, z=23, operation="cut")
    esperado = donde_cae(vista(s, ident))
    ruta = tmp_path / "pegada.omnicad"
    proyecto.guardar(s.doc, ruta)
    abierto = proyecto.abrir(ruta)
    d = dict(calcomanias_vigentes(abierto, abierto.estado_final))[ident]
    assert np.allclose(donde_cae(d), esperado, atol=1e-6)


def test_pegarla_antes_de_un_giro_ya_hecho_tambien_gira(imagen):
    s = api.Sesion()
    llamar(s, "create_box", length=40, width=30, height=20)
    llamar(s, "move_body", body=[cuerpo(s)], rotate=[0, 0, 90])
    s.doc.mover_marcador(1)                     # volver atrás en la línea de tiempo y pegarla antes del giro
    llamar(s, "set_decal", image=imagen, face=">Z", width=12, x=5, y=2)
    ident = s.doc.operaciones[1].id
    antes = vista(s, ident)
    s.doc.mover_marcador(len(s.doc.operaciones))
    sigue_al_cuerpo(antes, vista(s, ident), *giro(rz=90))


def test_mover_el_componente_la_lleva(imagen):
    s, ident = caja(imagen)
    antes = vista(s, ident)
    llamar(s, "create_component", bodies=[cuerpo(s)], name="Tapa")
    llamar(s, "move_body", components=["Tapa"], rotate=[0, 0, 90], translate=[10, 0, 0], pivot="origin")
    sigue_al_cuerpo(antes, vista(s, ident), *giro(rz=90, centro=(0, 0, 0), mas=(10, 0, 0)))


def test_simetria_de_un_cilindro_lleva_la_imagen_reflejada_y_legible(imagen):
    s = api.Sesion()
    llamar(s, "create_cylinder", radius=20, height=40)
    llamar(s, "set_decal", image=imagen, face="%CYLINDER", width=15, x=6, y=3, angle=15)
    ident = s.doc.operaciones[-1].id
    antes = vista(s, ident)
    llamar(s, "move_body", body=[cuerpo(s)], translate=[60, 0, 0])
    llamar(s, "mirror", bodies=[cuerpo(s)], plane="YZ")
    copia = next(d for i, d in calcomanias_vigentes(s.doc, s.doc.estado_final) if i.startswith(ident + "@"))

    def punto(d, uv):
        """El vértice que muestra el punto de la imagen más cercano a `uv`."""
        return d["malla"]["vertices"][np.linalg.norm(d["malla"]["uv"] - uv, axis=1).argmin()]

    for uv in ((0.5, 0.5), (0.9, 0.5), (0.5, 0.9)):
        u, v = uv
        # legible: el punto (u, v) de la copia está en el reflejo del punto (1 − u, v) del original
        esperado = (punto(antes, (1 - u, v)) + (60, 0, 0)) * (-1, 1, 1)
        assert np.linalg.norm(punto(copia, uv) - esperado) < 2.5      # la malla del cilindro pasa cada ~1,5 mm


def test_paso_de_plugin_congelado_no_pierde_la_pose_del_cuerpo():
    """Sin el plugin, la foto repone el cuerpo: la pose anotada sigue, o la calcomanía volvería a su lugar viejo."""
    estado = EstadoModelo()
    cid = estado.nuevo_cuerpo("p1", BRepPrimAPI_MakeBox(10, 10, 10).Shape(), "solido")
    c = estado.cuerpos[cid]
    c.pose = tuple(float(v) for v in np.identity(4).ravel())
    m = {"id": cid, "nombre": c.nombre, "op_id": c.op_id, "tipo": c.tipo, "componente": c.componente,
         "apariencia": c.apariencia, "material": c.material, "origen": [], "brep": brep_a_texto(c.forma)}
    OpCongelada({"id": "p2", "tipo": "plugin_x__paso", "congelado": {"cuerpos": [m]}}).ejecutar(estado, Contexto({}))
    assert estado.cuerpos[cid].pose == c.pose

"""Pruebas de Patrones PRO: motor puro + integración real (empaquetar, instalar,
activar y correr como en clon/tests/test_sdk_ejemplos.py).

Correr con el venv de OmniCAD: pytest tests/test_patrones_pro.py -q
"""
import importlib.util
import math
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

CARPETA = Path(__file__).resolve().parents[1]
MODULO = CARPETA / "omnicad_plugin_patrones_pro.py"
TIPO = "plugin_patrones_pro__patron_v1"


def _mod():
    spec = importlib.util.spec_from_file_location("patrones_pro_directo", MODULO)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


P = _mod()


# ------------------------------------------------------------------ motor puro
def test_extension_5_en_100_da_25():
    assert P._paso_de("extension", 5, 100) == 25
    assert P._paso_de("espaciado", 5, 30) == 30
    assert P._paso_de("extension", 1, 100) == 0


def test_simetrico_con_5_da_dos_a_cada_lado():
    assert P._offsets(5, 20, True) == [-40, -20, 0, 20, 40]
    assert P._offsets(5, 20, False) == [0, 20, 40, 60, 80]
    # par: una posición coincide con el original (el total visible es la cantidad)
    assert P._offsets(4, 20, True) == [-40, -20, 0, 20]
    assert P._offsets(6, 60, True) == [-180, -120, -60, 0, 60, 120]


def test_perpendicular_derivada_es_la_nativa():
    """Regresión (sección Referencia): la 2ª dirección derivada iba espejada."""
    assert P._perpendicular((1.0, 0.0, 0.0)) == (0.0, 1.0, 0.0)       # X → Y
    assert P._perpendicular((0.0, 1.0, 0.0)) == (-1.0, 0.0, 0.0)      # Y → −X
    assert P._perpendicular((0.0, 0.0, 1.0)) == (0.0, -1.0, 0.0)      # Z → −Y


def test_bordes_solo_visible_en_cara():
    """«Bordes» aparece solo con una cara en Referencia (patrón rectangular);
    llegan hits de tarjeta, refs guardadas o params: los tres formatos."""
    cara_plana_hit = {"ref": {"tipo": "cara", "firma": {"geom": "plano"}}, "plano": object()}
    assert P._bordes_visible({"patron": "rectangular", "referencia": [cara_plana_hit]})
    assert P._bordes_visible({"patron": "rectangular",
                              "referencia": {"tipo": "cara", "firma": {"geom": "plano"}}})
    assert not P._bordes_visible({"patron": "rectangular", "referencia": [{"ref": {"tipo": "eje", "id": "Y"}}]})
    assert not P._bordes_visible({"patron": "rectangular", "referencia": {"tipo": "plano", "id": "YZ"}})
    assert P._bordes_visible({"patron": "rectangular",      # una cara curva también es «En cara» (desde 1.15.0)
                              "referencia": {"tipo": "cara", "firma": {"geom": "cilindro"}}})
    assert not P._bordes_visible({"patron": "circular", "referencia": [cara_plana_hit]})
    assert not P._bordes_visible({"patron": "rectangular"})


def test_puntos_prueba_reusa_la_ultima_forma():
    from omnicad.sdk import geo

    caja = geo.caja(10, 10, 10)
    unos = P._puntos_prueba(caja)
    assert P._puntos_prueba(caja) is unos                             # misma forma: no remuestrea
    assert P._puntos_prueba(geo.caja(10, 10, 10)) is not unos         # otra forma: recalcula


def test_suprimidas_se_ordenan_y_vuelven():
    assert P._suprimidas("r_2_0, r_1_0,,") == {"r_1_0", "r_2_0"}
    assert P._clave_suprimidas(P._suprimidas("r_2_0,r_1_0")) == "r_1_0,r_2_0"
    assert P._suprimidas("") == set()


def test_punto_en_cara_con_hueco_borde_y_afuera():
    desde = __import__("omnicad.sdk", fromlist=["geo"]).geo
    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo import referencias as refs

    placa = geo.booleano(geo.caja(40, 30, 5), geo.cilindro(2.5, 20, base=(13, 12, -5)), "cortar")
    top = max(refs.subformas(placa, "cara"), key=lambda f: geo.centro_masa(f, superficie=True)[2])
    plano = geo.Plano.desde_marco((0, 0, 5), (0, 0, 1), (1, 0, 0))
    assert P._punto_en_cara_uv(top, plano.a_uv((5, 5, 5)))
    assert not P._punto_en_cara_uv(top, plano.a_uv((13, 12, 5)))     # cae en el hueco
    assert not P._punto_en_cara_uv(top, plano.a_uv((45, 15, 5)))     # afuera
    assert P._punto_en_cara_uv(top, plano.a_uv((40, 15, 5)))         # el borde cuenta
    assert desde.es_valida(desde.caja(1, 1, 1))


def test_ruta_circular_reparte_por_largo_real():
    from omnicad.sdk import geo
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    cil = geo.cilindro(10, 5)
    from OCP.GeomAbs import GeomAbs_Circle
    exp = TopExp_Explorer(cil, TopAbs_EDGE)
    arista = None
    while exp.More():
        cand = TopoDS.Edge(exp.Current())
        if BRepAdaptor_Curve(cand).GetType() == GeomAbs_Circle:
            arista = cand
            break
        exp.Next()
    assert arista is not None
    ruta = P._Ruta([arista])
    assert ruta.total == pytest.approx(2 * math.pi * 10, rel=0.02)
    punto, tangente = ruta.punto_en(10.0)                       # 10 mm = 1 rad en r=10 (arista de arriba, z=5)
    assert punto == pytest.approx((10 * math.cos(1), 10 * math.sin(1), 5), abs=0.05)
    assert tangente[2] == pytest.approx(0, abs=0.05)
    assert round(math.hypot(*tangente), 6) == pytest.approx(1)
    ad = BRepAdaptor_Curve(arista)
    assert ad.FirstParameter() == pytest.approx(0)


def test_ruta_cualquier_orden_y_transporte_paralelo():
    """Regresión: la cadena arrancaba del primer tramo (medio o al revés fallaba)
    y perdía un segmento en cada unión (total corto, copias corridas)."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCP.GC import GC_MakeArcOfCircle
    from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

    def linea(a, b):
        return BRepBuilderAPI_MakeEdge(gp_Pnt(*a), gp_Pnt(*b)).Edge()

    a, b, c = linea((0, 0, 0), (10, 0, 0)), linea((10, 0, 0), (20, 0, 0)), linea((20, 0, 0), (30, 0, 0))
    for orden in ([a, b, c], [b, a, c], [c, b, a]):
        ruta = P._Ruta(list(orden))
        assert ruta.total == pytest.approx(30, abs=0.01)
        assert ruta.punto_en(20.0)[0] == pytest.approx((20, 0, 0), abs=0.01)
        assert ruta.punto_en(30.0)[0] == pytest.approx((30, 0, 0), abs=0.01)
    # semicírculo: al punto opuesto el transporte paralelo da 180° sobre Z (sin eje arbitrario)
    arco = BRepBuilderAPI_MakeEdge(
        GC_MakeArcOfCircle(gp_Circ(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 50.0), 0.0, math.pi, False).Value()).Edge()
    ruta = P._Ruta([arco])
    eje, ang = ruta.rotacion_desde(ruta.total / 2)
    assert ang == pytest.approx(90, abs=2) and abs(eje[2]) == pytest.approx(1)
    eje, ang = ruta.rotacion_desde(ruta.total)
    assert ang == pytest.approx(180, abs=2) and abs(eje[2]) == pytest.approx(1)


def test_expresion_invalida_reporta_el_campo():
    """Regresión: una expresión que no evalúa dejaba `None` y explotaba con TypeError."""
    from omnicad.sdk import geo

    class Ent:
        pass

    orig_resolver, orig_forma = P._resolver, P._forma_origen
    P._resolver = lambda valor, estado, tipo, campo: [Ent()] if valor == "OBJ" else []
    P._forma_origen = lambda ent, estado: (geo.caja(1, 1, 1), "solido", "Caja")
    try:
        valores = dict(P.PatronPro.PARAMS, objetos="OBJ", cantidad=3)
        with pytest.raises(P.ErrorOperacion) as exc:
            P._calcular(P._evaluar_valores(valores, lambda v, t: None), None)
        assert exc.value.campo == "distancia"
        with pytest.raises(P.ErrorOperacion) as exc:
            P._calcular(P._evaluar_valores(dict(valores, objetos=[]), lambda v, t: None), None)
        assert exc.value.campo == "objetos"
    finally:
        P._resolver, P._forma_origen = orig_resolver, orig_forma


# ------------------------------------------------------------------ integración
def _purgar_plugins():
    """El proceso puede traer plugins de la carpeta real (catálogo ya cargado):
    sin purgar, el alta se repite. Espejo mínimo de clon/tests/conftest.py."""
    from omnicad.api import registro
    from omnicad.timeline import operaciones

    for clave in [c for c in registro._CATALOGO if c.startswith("plugin_")]:
        del registro._CATALOGO[clave]
    for clave in [c for c in operaciones.TIPOS_OPERACION if c.startswith("plugin_")]:
        del operaciones.TIPOS_OPERACION[clave]


@pytest.fixture(scope="module")
def activar(tmp_path_factory):
    """Empaqueta e instala una sola vez por módulo (repetirlo en cada prueba
    agota la memoria del proceso: la instalación lee el paquete entero)."""
    from omnicad import api, sdk
    from omnicad import sdk_macros
    from omnicad.api import registro
    from omnicad.nucleo import aislado
    from omnicad.timeline import operaciones

    tmp_path = tmp_path_factory.mktemp("datos_plugin")
    mp = pytest.MonkeyPatch()
    _purgar_plugins()
    # LOCALAPPDATA y carpeta_datos apuntan al mismo lugar: el subproceso de la
    # previa (ventana) hereda el entorno y encuentra ahí el plugin instalado.
    mp.setenv("LOCALAPPDATA", str(tmp_path))
    mp.setattr(sdk_macros, "ruta", lambda: tmp_path / "macros_de_la_prueba.json")
    mp.setattr(sdk, "carpeta_datos", lambda: tmp_path / "OmniCAD")
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("UBICACIONES", {}), ("SIGUIENTES", {}),
                          ("CARGADOS", {}), ("ERRORES_CARGA", {}),
                          ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        mp.setattr(sdk, nombre, valor)
    mp.setattr(aislado, "UMBRAL_COSTO_AISLAR_S", float("inf"))
    mp.delenv("OMNICAD_PLUGINS", raising=False)
    r = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(CARPETA), "output": str(tmp_path / "dist")})
    assert r["ok"], r
    nombre = sdk.instalar_plugin(r["result"]["path"])
    fecha = 1_700_000_000
    os.utime(tmp_path / "OmniCAD" / "plugins" / f"{nombre}.whl", (fecha, fecha))
    sdk.guardar_autorizados([nombre])
    _purgar_plugins()
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    assert sdk.ERRORES_CARGA == {} and nombre in sdk.CARGADOS, sdk.ERRORES_CARGA
    yield
    _purgar_plugins()
    sys.modules.pop(f"omnicad_plugin_{nombre}", None)
    mp.undo()


def _llamar(sesion, nombre, **kw):
    from omnicad import api
    r = api.llamar(sesion, nombre, kw)
    assert r["ok"], r
    return r["result"]


def _falla(sesion, nombre, **kw):
    from omnicad import api
    r = api.llamar(sesion, nombre, kw)
    assert not r["ok"], r
    return r


def _primitiva(sesion, **params):
    base = {"forma": "caja", "ancho": "10 mm", "largo": "10 mm", "alto": "10 mm",
            "x": "0", "y": "0", "z": "0", "caja_centrada": False}
    base.update(params)
    _llamar(sesion, "run_operation", type="primitiva", params=base)
    return sesion.doc.operaciones[-1].id + ".c1"


def _patron(sesion, **params):
    base = {"patron": "rectangular", "en": "espacio", "modo": "espaciado",
            "cantidad": 3, "distancia": "20 mm", "angulo": "90 deg", "completo": True,
            "simetrico": False, "invertir": False, "orientacion": "identica", "inicio": "0 mm",
            "cantidad2": 1, "distancia2": "20 mm", "cantidad3": 1, "distancia3": "20 mm",
            "cantidad4": 1, "distancia4": "20 mm", "bordes": "dentro", "unir": False, "suprimidas": ""}
    base.update(params)
    return _llamar(sesion, "run_operation", type=TIPO, params=base)


def _cuerpos_del(sesion, op_id):
    return [c for c in sesion.doc.estado_final.cuerpos.values() if c.op_id == op_id]


def _volumen(sesion):
    from omnicad.nucleo import geometria as geo
    return sum(geo.volumen(c.forma) for c in sesion.doc.estado_final.cuerpos.values()
               if getattr(c, "tipo", "solido") == "solido")


def test_rectangular_5x4_y_campos_de_salida(activar):
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    _patron(sesion, objetos=[caja], cantidad=5, distancia="20 mm", cantidad2=4, distancia2="20 mm")
    op = sesion.doc.operaciones[-1]
    assert len(_cuerpos_del(sesion, op.id)) == 19                      # 20 posiciones - el original
    assert _volumen(sesion) == pytest.approx(20 * 1000)
    for c in _cuerpos_del(sesion, op.id):
        assert geo.es_valida(c.forma)
    todas = [geo.caja_envolvente(c.forma) for c in sesion.doc.estado_final.cuerpos.values()]
    assert min(b[0][0] for b in todas) == pytest.approx(0)
    assert max(b[1][0] for b in todas) == pytest.approx(90)


def test_rectangular_3x3x3_y_4_direcciones_de_2(activar):
    from omnicad import api

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    _patron(sesion, objetos=[caja], cantidad=3, cantidad2=3, cantidad3=3,
            distancia="15 mm", distancia2="15 mm", distancia3="15 mm")
    assert len(_cuerpos_del(sesion, sesion.doc.operaciones[-1].id)) == 26
    _patron(sesion, objetos=[caja], cantidad=2, cantidad2=2, cantidad3=2, cantidad4=2,
            referencia4={"tipo": "punto", "id": "O"},          # diagonal: vector desde la pieza al origen
            distancia="15 mm", distancia2="15 mm", distancia3="15 mm", distancia4="15 mm")
    assert len(_cuerpos_del(sesion, sesion.doc.operaciones[-1].id)) == 15


def test_extension_5_en_100_separa_25_y_guardar_reabrir(activar, tmp_path):
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    _patron(sesion, objetos=[caja], cantidad=5, modo="extension", distancia="100 mm")
    xs = sorted(geo.caja_envolvente(c.forma)[0][0] for c in sesion.doc.estado_final.cuerpos.values())
    assert xs == pytest.approx([0, 25, 50, 75, 100])
    ruta = str(tmp_path / "pieza.omnicad")
    _llamar(sesion, "save_document", path=ruta)
    otra = api.Sesion()
    _llamar(otra, "open_document", path=ruta)
    assert otra.doc.operaciones[-1].p["cantidad"] == 5
    assert _volumen(otra) == pytest.approx(5 * 1000)


def test_circular_8_en_360_sin_duplicar_y_simetrico_5(activar):
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    caja = _primitiva(sesion, x="20 mm")                                # separada 20 del eje Z
    _patron(sesion, objetos=[caja], patron="circular", cantidad=8, modo="extension",
            angulo="360 deg", completo=True, referencia={"tipo": "eje", "id": "Z"},
            orientacion="seguir")
    op = sesion.doc.operaciones[-1]
    cuerpos = _cuerpos_del(sesion, op.id)
    assert len(cuerpos) == 7                                            # 8 únicas - el original
    centros = sorted(tuple(round(v) for v in geo.centro_masa(c.forma)) for c in cuerpos)
    assert len(set(centros)) == 7
    assert _volumen(sesion) == pytest.approx(8 * 1000)
    _patron(sesion, objetos=[caja], cantidad=5, simetrico=True, distancia="20 mm")
    xs = sorted(geo.caja_envolvente(c.forma)[0][0]
                for c in _cuerpos_del(sesion, sesion.doc.operaciones[-1].id))
    assert xs == pytest.approx([-20, 0, 40, 60])                        # offset 20: centro en 20
    # pieza centrada en el eje: girar no mueve el centro y aun así son 8 copias únicas
    centrada = _primitiva(sesion, caja_centrada=True, ancho="10 mm", largo="10 mm", alto="10 mm",
                          x="0", y="0", z="0")
    _patron(sesion, objetos=[centrada], patron="circular", cantidad=8, modo="extension",
            angulo="360 deg", completo=True, referencia={"tipo": "eje", "id": "Z"},
            orientacion="seguir")
    assert len(_cuerpos_del(sesion, sesion.doc.operaciones[-1].id)) == 7


def test_suprimir_3_de_20_recuperar_y_conservar_al_cambiar(activar):
    from omnicad import api

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    _patron(sesion, objetos=[caja], cantidad=5, distancia="20 mm", cantidad2=4, distancia2="20 mm",
            suprimidas="r_1_0_0_0,r_2_1_0_0,r_4_3_0_0")
    op = sesion.doc.operaciones[-1]
    assert len(_cuerpos_del(sesion, op.id)) == 16                       # 19 - 3 suprimidas
    _llamar(sesion, "edit_feature", feature=op.id, params={"suprimidas": ""})
    assert len(_cuerpos_del(sesion, op.id)) == 19
    _llamar(sesion, "edit_feature", feature=op.id, params={"suprimidas": "r_1_0_0_0,r_4_3_0_0"})
    _llamar(sesion, "edit_feature", feature=op.id, params={"cantidad": 3})
    assert len(_cuerpos_del(sesion, op.id)) == 10                       # 3x4-1=11 - 1 que sigue existiendo


def test_cambiar_el_original_recalcula(activar):
    from omnicad import api

    sesion = api.Sesion()
    caja = _primitiva(sesion, ancho="10 mm", largo="10 mm", alto="10 mm")
    _patron(sesion, objetos=[caja], cantidad=3, distancia="20 mm")
    assert _volumen(sesion) == pytest.approx(3000)
    paso_caja = caja.split(".c")[0]
    _llamar(sesion, "edit_feature", feature=paso_caja, params={"ancho": "20 mm"})
    assert _volumen(sesion) == pytest.approx(6000)


def test_trayectoria_curva_por_largo_real(activar):
    from omnicad import api
    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo import referencias as refs
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GeomAbs import GeomAbs_Circle

    sesion = api.Sesion()
    cil = _primitiva(sesion, forma="cilindro", radio="10 mm", alto="5 mm")
    forma = sesion.doc.estado_final.cuerpos[cil].forma
    arista = next(s for s in refs.subformas(forma, "arista")
                  if BRepAdaptor_Curve(s).GetType() == GeomAbs_Circle)
    ref_arista = refs.referencia(cil, arista, forma)
    caja = _primitiva(sesion, x="10 mm", z="5 mm", ancho="4 mm", largo="4 mm", alto="4 mm")
    largo = f"{2 * math.pi * 10} mm"
    _patron(sesion, objetos=[caja], patron="trayectoria", cantidad=4, modo="extension",
            distancia=largo, trayectoria_ref=[ref_arista], orientacion="seguir")
    op = sesion.doc.operaciones[-1]
    cuerpos = _cuerpos_del(sesion, op.id)
    # 4 posiciones; la última cierra el círculo sobre el original (giro de 360° = misma pose) y se descarta
    assert len(cuerpos) == 2
    for c in cuerpos:
        caja_e = geo.caja_envolvente(c.forma)
        centro = tuple((a + b) / 2 for a, b in zip(caja_e[0], caja_e[1], strict=True))
        # la caja original tiene su centro en (12, 2): al seguir la ruta gira con él
        assert math.hypot(centro[0], centro[1]) == pytest.approx(math.hypot(12, 2), abs=0.6)
        assert geo.volumen(c.forma) == pytest.approx(64)


def _cara_superior(sesion, cuerpo_id):
    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo import referencias as refs

    forma = sesion.doc.estado_final.cuerpos[cuerpo_id].forma
    caras = refs.subformas(forma, "cara")
    top = max(caras, key=lambda f: geo.centro_masa(f, superficie=True)[2])
    return refs.referencia(cuerpo_id, top, forma)


def test_en_cara_dentro_y_recortar_con_hueco(activar):
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    placa = _primitiva(sesion, ancho="40 mm", largo="30 mm", alto="5 mm")
    # agujero pasante en (13, 12), entre las cuatro primeras copias
    ag = _primitiva(sesion, forma="cilindro", radio="2.5 mm", alto="20 mm", x="13 mm", y="12 mm", z="-5 mm")
    _llamar(sesion, "run_operation", type="combinar",
            params={"objetivo": placa, "herramientas": [ag], "operacion": "cortar"})
    cara = _cara_superior(sesion, placa)
    taco = _primitiva(sesion, x="6 mm", y="6 mm", z="5 mm", ancho="6 mm", largo="6 mm", alto="3 mm")
    comun = {"objetos": [taco], "en": "cara", "referencia": cara,
             "cantidad": 3, "distancia": "15 mm", "cantidad2": 2, "distancia2": "12 mm"}
    _patron(sesion, bordes="recortar", **comun)
    op = sesion.doc.operaciones[-1]
    cuerpos = _cuerpos_del(sesion, op.id)
    # posiciones: (6,6) orig, (21,6), (36,6), (6,18), (21,18), (36,18); las de (36,*) cortan el borde
    # derecho: volumen menor que la copia entera (108); ninguna toca el hueco con un vértice adentro
    volumenes = sorted(round(geo.volumen(c.forma)) for c in cuerpos)
    assert volumenes[0] < 108
    assert volumenes[-1] == pytest.approx(108, abs=1)
    for c in cuerpos:
        caja_e = geo.caja_envolvente(c.forma)
        assert caja_e[0][0] >= -0.01 and caja_e[1][0] <= 40.01
        assert caja_e[0][1] >= -0.01 and caja_e[1][1] <= 30.01
        assert geo.es_valida(c.forma)
    # una copia apoya una esquina sobre el hueco: el recorte le quita un cuarto de cilindro
    sobre_hueco = dict(comun, distancia="7 mm", distancia2="6 mm")
    _patron(sesion, bordes="recortar", **sobre_hueco)
    vols = sorted(geo.volumen(c.forma) for c in _cuerpos_del(sesion, sesion.doc.operaciones[-1].id))
    assert vols[0] == pytest.approx(108 - math.pi * 2.5**2 * 3 / 4, abs=2)
    _patron(sesion, bordes="dentro", **comun)
    dentro = _cuerpos_del(sesion, sesion.doc.operaciones[-1].id)
    # adentro quedan (21,6), (6,18) y (21,18): las de (36,*) se salen de la placa (x>40)
    assert len(dentro) == 3
    assert all(round(geo.volumen(c.forma)) == 108 for c in dentro)


def test_en_cara_dentro_excluye_esfera_que_sobresale(activar):
    """Regresión: «Dentro» probaba solo vértices; una esfera apoyada adentro pero
    con la panza fuera de la cara se creaba igual."""
    from omnicad import api

    sesion = api.Sesion()
    placa = _primitiva(sesion, ancho="40 mm", largo="30 mm", alto="5 mm")
    cara = _cara_superior(sesion, placa)
    esf = _primitiva(sesion, forma="esfera", radio="10 mm", x="10 mm", y="15 mm", z="5 mm")
    _patron(sesion, objetos=[esf], en="cara", referencia=cara, bordes="dentro",
            cantidad=2, distancia="25 mm")          # la copia centrada en x=35 sobresale a x=45
    assert _cuerpos_del(sesion, sesion.doc.operaciones[-1].id) == []


# ------------------------------------------------------------------ «En cara» sobre una cara curva (P-543 F4)
def _cara_curva(sesion, cuerpo_id, tipo=None):
    """La referencia de la primera cara no plana del cuerpo (o de la del `tipo` de OpenCascade dado)."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Plane
    from omnicad.nucleo import referencias as refs

    forma = sesion.doc.estado_final.cuerpos[cuerpo_id].forma
    cara = next(c for c in refs.subformas(forma, "cara") if BRepAdaptor_Surface(c).GetType() != GeomAbs_Plane)
    return refs.referencia(cuerpo_id, cara, forma)


def _centros(sesion, op_id):
    from omnicad.nucleo import geometria as geo
    return [tuple((a + b) / 2 for a, b in zip(*geo.caja_envolvente(c.forma), strict=True))
            for c in _cuerpos_del(sesion, op_id)]


def test_en_cara_cilindro_sigue_la_curva_y_gira_con_la_cara(activar):
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    cil = _primitiva(sesion, forma="cilindro", radio="20 mm", alto="60 mm")
    taco = _primitiva(sesion, x="19 mm", y="-3 mm", z="20 mm", ancho="3 mm", largo="6 mm", alto="3 mm")
    cara = _cara_curva(sesion, cil)
    _patron(sesion, objetos=[taco], en="cara", referencia=cara, cantidad=4, distancia="10 mm", orientacion="seguir")
    op = sesion.doc.operaciones[-1]
    cuerpos = _cuerpos_del(sesion, op.id)
    assert len(cuerpos) == 3 and all(geo.es_valida(c.forma) and geo.volumen(c.forma) == pytest.approx(54, abs=1e-3) for c in cuerpos)
    # 10 mm medidos sobre la cara de R = 20 son 0,5 rad: cada copia es el taco girado alrededor del eje Z
    angulos = sorted(abs(math.atan2(c[1], c[0])) for c in _centros(sesion, op.id))
    assert angulos == pytest.approx([0.5, 1.0, 1.5], abs=2e-3)
    assert all(math.hypot(c[0], c[1]) == pytest.approx(20.5, abs=2e-3) and c[2] == pytest.approx(21.5, abs=1e-3)
               for c in _centros(sesion, op.id))
    # «Iguales» (identica): sin girar, solo se traslada el centro por la cuerda
    _patron(sesion, objetos=[taco], en="cara", referencia=cara, cantidad=2, distancia="10 mm", orientacion="identica")
    caja = geo.caja_envolvente(_cuerpos_del(sesion, sesion.doc.operaciones[-1].id)[0].forma)
    assert (caja[1][0] - caja[0][0], caja[1][1] - caja[0][1]) == pytest.approx((3, 6), abs=1e-6)


def _separacion(a, b):
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    return BRepExtrema_DistShapeShape(a, b).Value()


def test_en_cara_pared_extruida_abierta_no_pone_copias_en_el_aire(activar):
    """B-2207: pasado el borde de una pared extruida abierta la hoja sigue derecho; la copia que caería ahí no se hace."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Plane
    from omnicad import api
    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo import referencias as refs

    sesion = api.Sesion()
    a = [[0, 0], [20, 8], [40, 0], [60, 6]]
    b = [[x, y + 5] for x, y in a]
    for nombre, args in (("sketch_from_spec", {"plane": "XY", "entities": [
            {"type": "spline", "points": a}, {"type": "spline", "points": b},
            {"type": "line", "start": a[0], "end": b[0]}, {"type": "line", "start": a[-1], "end": b[-1]}]}),
            ("extrude", {"profile": 0, "distance": 40})):
        if nombre == "extrude":
            args["sketch"] = sesion.doc.operaciones[-1].id
        r = api.llamar(sesion, nombre, args)
        assert r["ok"], r
    pared, = sesion.doc.estado_final.cuerpos
    forma = sesion.doc.estado_final.cuerpos[pared].forma
    cara = min((c for c in refs.subformas(forma, "cara") if BRepAdaptor_Surface(c).GetType() != GeomAbs_Plane),
               key=lambda c: _separacion(c, geo.caja(0.1, 0.1, 0.1, (19.95, 7.95, 19.95))))
    taco = _primitiva(sesion, x="19 mm", y="7 mm", z="19 mm", ancho="2 mm", largo="2 mm", alto="2 mm")
    for distancia in ("38 mm", "-38 mm"):          # a un lado queda dentro de la cara; al otro, pasado su borde
        _patron(sesion, objetos=[taco], en="cara", referencia=refs.referencia(pared, cara, forma), cantidad=2,
                distancia=distancia, orientacion="seguir", bordes="libre")
        for copia in _cuerpos_del(sesion, sesion.doc.operaciones[-1].id):
            assert _separacion(copia.forma, cara) < 0.5, (distancia, geo.caja_envolvente(copia.forma))
    copias = [len(_cuerpos_del(sesion, op.id)) for op in sesion.doc.operaciones[-2:]]
    assert sorted(copias) == [0, 1], copias


def _relieve_en_cara_curva(sesion, superficie, operacion):
    """Una pared en S o un cilindro con un rectángulo de 6 × 6 dibujado en su cara curva y extruido 1 mm. Devuelve
    (volumen antes, forma antes, id del paso Extruir)."""
    from omnicad.nucleo import geometria as geo

    if superficie == "cilindro":
        _primitiva(sesion, forma="cilindro", radio="30 mm", alto="40 mm")
        selector = "%CYLINDER"
    else:
        a = [[0, 0], [20, 8], [40, 0], [60, 6]]
        b = [[x, y + 5] for x, y in a]
        _llamar(sesion, "sketch_from_spec", plane="XY", entities=[
            {"type": "spline", "points": a}, {"type": "spline", "points": b},
            {"type": "line", "start": a[0], "end": b[0]}, {"type": "line", "start": a[-1], "end": b[-1]}])
        _llamar(sesion, "extrude", sketch=sesion.doc.operaciones[-1].id, profile=0, distance=40)
        selector = "%OTHER"
    cuerpo, = sesion.doc.estado_final.cuerpos.values()
    base, forma = geo.volumen(cuerpo.forma), cuerpo.forma
    cara = _llamar(sesion, "find_faces", selector=selector)["faces"][0]["id"]
    boceto = _llamar(sesion, "create_sketch", plane=cara)["sketch"]["id"]
    _llamar(sesion, "draw_rectangle", sketch=boceto, center_x=0, center_y=0, width=6, height=6)
    _llamar(sesion, "extrude", sketch=boceto, distance=1, operation=operacion)
    return base, forma, sesion.doc.operaciones[-1].id


@pytest.mark.parametrize("operacion", ["join", "cut"])
@pytest.mark.parametrize("superficie", ["pared", "cilindro"])
def test_repetir_el_extruir_hecho_sobre_una_cara_curva(activar, tmp_path, monkeypatch, superficie, operacion):
    """El paso no crea un cuerpo: se repite su herramienta, sobre la cara y con la misma operación."""
    from omnicad import api
    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo import referencias as refs
    from omnicad.timeline import documento

    monkeypatch.setattr(documento, "_barata", lambda d: False)      # todo paso va a la caché del proyecto
    sesion = api.Sesion()
    base, original, paso = _relieve_en_cara_curva(sesion, superficie, operacion)
    (cid, cuerpo), = sesion.doc.estado_final.cuerpos.items()
    con_uno, v1 = cuerpo.forma, geo.volumen(cuerpo.forma)
    cara = max((c for c in refs.subformas(con_uno, "cara") if geo.plano_de_cara(c) is None), key=geo.area)
    _patron(sesion, objetos=[{"tipo": "operacion", "id": paso, "nombre": "Extrusión"}], en="auto",
            referencia=refs.referencia(cid, cara, con_uno), cantidad=2, distancia="10 mm", orientacion="seguir")
    despues, = sesion.doc.estado_final.cuerpos.values()
    assert geo.es_valida(despues.forma) and len(geo.solidos(despues.forma)) == 1
    proporcion = (geo.volumen(despues.forma) - v1) / (v1 - base)
    # la copia es rígida: en el cilindro entra justa; en la S, donde la curva cambia, queda en parte hundida
    assert proporcion == pytest.approx(1, rel=0.02) if superficie == "cilindro" else 0.5 < proporcion < 1.25, proporcion
    signo = 1 if operacion == "join" else -1
    assert (v1 - base) * signo > 30
    copia = geo.booleano(despues.forma, con_uno, "cortar") if operacion == "join" else geo.booleano(con_uno, despues.forma, "cortar")
    assert _separacion(copia, original) < 1e-3                                        # ninguna en el aire
    assert max(_separacion(_vertice(v), original) for v in _vertices_de(copia)) < 1.6  # sobre la cara, no lejos
    ruta = str(tmp_path / "copia.omnicad")
    _llamar(sesion, "save_document", path=ruta)
    otra = api.Sesion()
    _llamar(otra, "open_document", path=ruta)                      # la herramienta no se guarda: el paso se recalcula
    assert [r.estado for r in otra.doc.resultados] == [r.estado for r in sesion.doc.resultados]
    assert _volumen(otra) == pytest.approx(_volumen(sesion), abs=1e-6)


@pytest.mark.parametrize("nombre,volumen", [("agujero", 5937.2), ("resalte", 6050.3)])
def test_un_paso_guardado_antes_abre_igual(activar, tmp_path, monkeypatch, nombre, volumen):
    """Archivos guardados con patrones_pro 1.15.1: repetir la herramienta del paso es solo de los pasos nuevos."""
    from omnicad import api
    from omnicad.timeline import operaciones

    viejo = str(Path(__file__).parent / "datos" / f"b2254_{nombre}.omnicad")

    def comprobar(sesion):
        r = sesion.doc.resultados[-1]
        assert _volumen(sesion) == pytest.approx(volumen, abs=0.1)
        assert r.estado == "aviso" and "2 lugar(es) sin pieza" in r.mensaje, r.mensaje

    sesion = api.Sesion()
    _llamar(sesion, "open_document", path=viejo)
    comprobar(sesion)
    op = sesion.doc.operaciones[-1]
    _llamar(sesion, "edit_feature", feature=op.id, params={"distancia": "20 mm"})      # editarlo no lo pasa a lo nuevo
    comprobar(sesion)
    ruta = str(tmp_path / "otra_vez.omnicad")
    _llamar(sesion, "save_document", path=ruta)
    otra = api.Sesion()
    _llamar(otra, "open_document", path=ruta)
    comprobar(otra)

    with monkeypatch.context() as sin_plugin:        # abierto sin el plugin (congelado) y activado después
        sin_plugin.delitem(operaciones.TIPOS_OPERACION, TIPO)
        congelado = api.Sesion()
        _llamar(congelado, "open_document", path=viejo)
    congelado.doc.recargar_plugin("patrones_pro")
    comprobar(congelado)


def test_la_copia_del_paso_no_toca_una_pieza_distinta(activar):
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    a = _primitiva(sesion)
    b = _primitiva(sesion, ancho="30 mm", x="15 mm")          # otra medida, justo donde caería la copia
    _llamar(sesion, "create_hole", body=a, face=">Z", points=[[3.0, 3.0, 10.0]], diameter="4 mm", depth="5 mm")
    op = sesion.doc.operaciones[-1]
    _patron(sesion, objetos=[{"tipo": "operacion", "id": op.id, "nombre": op.nombre}], cantidad=2, distancia="20 mm")
    assert geo.volumen(sesion.doc.estado_final.cuerpos[b].forma) == pytest.approx(3000)
    assert "1 lugar(es) sin pieza" in sesion.doc.resultados[-1].mensaje


@pytest.mark.parametrize("paso,params", [("create_hole", {"face": ">Z", "points": [[3.0, 3.0, 10.0]], "diameter": "4 mm",
                                                           "depth": "5 mm"}),
                                         ("chamfer", {"edges": "|Z", "distance": "1 mm"}),
                                         ("fillet", {"edges": "|Z", "radius": "1 mm"})])
def test_un_cilindro_de_la_misma_caja_no_es_una_pieza_igual(activar, paso, params):
    """Cubo de 10 y cilindro ⌀10×10 justo donde cae la copia: tienen la misma caja, y el cilindro pasaba a ser el cubo."""
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    a = _primitiva(sesion)
    b = _primitiva(sesion, forma="cilindro", radio="5 mm", x="25 mm", y="5 mm")
    _llamar(sesion, paso, body=a, **params)
    op = sesion.doc.operaciones[-1]
    _patron(sesion, objetos=[{"tipo": "operacion", "id": op.id, "nombre": op.nombre}], cantidad=2, distancia="20 mm")
    assert geo.volumen(sesion.doc.estado_final.cuerpos[b].forma) == pytest.approx(math.pi * 25 * 10, abs=0.01)
    assert "1 lugar(es) sin pieza" in sesion.doc.resultados[-1].mensaje


def test_un_bloque_liso_no_es_igual_a_una_pieza_escalonada_de_la_misma_caja(activar):
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    a = _primitiva(sesion)
    _primitiva(sesion, ancho="5 mm", alto="5 mm", x="5 mm", z="5 mm", operacion="cortar", objetivo=a)     # en L
    b = _primitiva(sesion, x="20 mm")
    _llamar(sesion, "create_hole", body=a, face=">Z", points=[[2.0, 5.0, 10.0]], diameter="2 mm", depth="3 mm")
    op = sesion.doc.operaciones[-1]
    _patron(sesion, objetos=[{"tipo": "operacion", "id": op.id, "nombre": op.nombre}], cantidad=2, distancia="20 mm")
    assert geo.volumen(sesion.doc.estado_final.cuerpos[b].forma) == pytest.approx(1000, abs=0.01)


@pytest.mark.parametrize("otra,cantidad,agujeros_b", [({"y": "100 mm"}, 3, 0), ({"x": "60 mm"}, 4, 1)])
def test_una_pieza_igual_no_impide_repetir_en_la_propia(activar, otra, cantidad, agujeros_b):
    """Otra barra igual, lejos o justo en el 4.º lugar: la propia recibe sus copias y la otra solo la que le toca."""
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    a = _primitiva(sesion, ancho="60 mm")
    b = _primitiva(sesion, ancho="60 mm", **otra)
    _llamar(sesion, "create_hole", body=a, face=">Z", points=[[10.0, 5.0, 10.0]], diameter="4 mm", depth="5 mm")
    op = sesion.doc.operaciones[-1]
    _patron(sesion, objetos=[{"tipo": "operacion", "id": op.id, "nombre": op.nombre}], cantidad=cantidad,
            distancia="20 mm")
    cuerpos, agujero = sesion.doc.estado_final.cuerpos, math.pi * 4 * 5
    assert geo.volumen(cuerpos[a].forma) == pytest.approx(6000 - 3 * agujero, abs=0.01)
    assert geo.volumen(cuerpos[b].forma) == pytest.approx(6000 - agujeros_b * agujero, abs=0.01)
    assert sesion.doc.resultados[-1].estado == "ok" or "sin pieza" not in sesion.doc.resultados[-1].mensaje


def test_piezas_iguales_en_circulo_sin_girar(activar):
    """Cada pieza igual recibe el agujero en su mismo lugar, aunque el círculo no gire las copias."""
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    ids = [_primitiva(sesion, x=x, y=y) for x, y in (("20 mm", "-5 mm"), ("-5 mm", "20 mm"),
                                                     ("-30 mm", "-5 mm"), ("-5 mm", "-30 mm"))]
    _llamar(sesion, "create_hole", body=ids[0], face=">Z", points=[[23.0, -2.0, 10.0]], diameter="4 mm", depth="5 mm")
    op = sesion.doc.operaciones[-1]
    _patron(sesion, objetos=[{"tipo": "operacion", "id": op.id, "nombre": op.nombre}], patron="circular",
            cantidad=4, angulo="360 deg", orientacion="identica", referencia={"tipo": "eje", "id": "Z"})
    vols = [geo.volumen(sesion.doc.estado_final.cuerpos[i].forma) for i in ids]
    assert vols == pytest.approx([1000 - math.pi * 4 * 5] * 4, abs=0.01)


def _vertices_de(forma):
    return P._vertices(forma)


def _vertice(p):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.gp import gp_Pnt
    return BRepBuilderAPI_MakeVertex(gp_Pnt(*p)).Vertex()


def test_en_cara_esfera_y_forma_libre_dejan_las_copias_en_la_cara(activar):
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    esf = _primitiva(sesion, forma="esfera", radio="30 mm")
    taco = _primitiva(sesion, x="-2 mm", y="-2 mm", z="29 mm", ancho="4 mm", largo="4 mm", alto="4 mm")
    _patron(sesion, objetos=[taco], en="cara", referencia=_cara_curva(sesion, esf), orientacion="seguir",
            cantidad=3, distancia="12 mm", cantidad2=2, distancia2="12 mm")
    op = sesion.doc.operaciones[-1]
    assert len(_cuerpos_del(sesion, op.id)) == 5                         # 6 lugares menos el original
    assert all(math.dist(c, (0, 0, 0)) == pytest.approx(31, abs=2e-3) for c in _centros(sesion, op.id))
    assert all(geo.es_valida(c.forma) for c in _cuerpos_del(sesion, op.id))
    toro = _primitiva(sesion, forma="toroide", radio_mayor="30 mm", radio_menor="8 mm")
    tope = _primitiva(sesion, x="36 mm", y="-2 mm", z="-2 mm", ancho="4 mm", largo="4 mm", alto="4 mm")
    _patron(sesion, objetos=[tope], en="cara", referencia=_cara_curva(sesion, toro), orientacion="seguir",
            cantidad=3, distancia="6 mm")
    op = sesion.doc.operaciones[-1]
    centros = _centros(sesion, op.id)
    assert len(centros) == 2
    assert all(math.hypot(math.hypot(c[0], c[1]) - 30, c[2]) == pytest.approx(8, abs=2e-3) for c in centros)   # sobre el toro
    assert sorted(round(c[1], 1) for c in centros) == [pytest.approx(5.9, abs=0.3), pytest.approx(11.5, abs=0.5)]


def test_en_cara_curva_dentro_libre_y_errores(activar):
    from omnicad import api

    sesion = api.Sesion()
    cil = _primitiva(sesion, forma="cilindro", radio="20 mm", alto="30 mm")
    taco = _primitiva(sesion, x="19 mm", y="-3 mm", z="25 mm", ancho="3 mm", largo="6 mm", alto="3 mm")
    cara = _cara_curva(sesion, cil)
    comun = {"objetos": [taco], "en": "cara", "referencia": cara, "cantidad": 3, "distancia": "10 mm", "cantidad2": 3, "distancia2": "5 mm"}
    # hacia arriba (eje del cilindro) las copias de z = 30 y 35 se salen del borde de la cara
    _patron(sesion, bordes="dentro", **dict(comun, cantidad=1, distancia="0 mm"))
    op_dentro = sesion.doc.operaciones[-1].id
    assert _cuerpos_del(sesion, op_dentro) == []
    _patron(sesion, bordes="libre", **dict(comun, cantidad=1, distancia="0 mm"))
    assert len(_cuerpos_del(sesion, sesion.doc.operaciones[-1].id)) == 2
    # pasar de media vuelta (π·R = 62,8 mm) sigue por el otro lado (B-2549): x = 70 también se crea; un paso de antes, no
    _patron(sesion, bordes="libre", **dict(comun, cantidad=8, cantidad2=1, distancia2="5 mm"))
    assert len(_cuerpos_del(sesion, sesion.doc.operaciones[-1].id)) == 7
    _patron(sesion, bordes="libre", version_repetir=2, **dict(comun, cantidad=8, cantidad2=1, distancia2="5 mm"))
    assert len(_cuerpos_del(sesion, sesion.doc.operaciones[-1].id)) == 6
    assert "recortar" in _falla(sesion, "run_operation", type=TIPO, params=dict(comun, bordes="recortar"))["mensaje"].lower()
    assert "rectangular" in _falla(sesion, "run_operation", type=TIPO, params=dict(comun, patron="circular"))["mensaje"]
    assert "3ª y la 4ª" in _falla(sesion, "run_operation", type=TIPO, params=dict(comun, cantidad3=2))["mensaje"]


def test_la_tarjeta_pide_una_cara_cualquiera_y_el_patron_la_entiende(activar):
    """Sin preguntar «dónde»: en rectangular una cara (plana o curva) es el destino «En cara»; en circular, una cara redonda
    es el eje de giro. La tarjeta ya no pide `cara_plana`: con eso una cara curva no se podía elegir (P-543 F4, tarjeta)."""
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    tipos = next(c[2] for c in P._CAMPOS if c[0] == "referencia")
    assert "cara" in tipos and "cara_plana" not in tipos
    curva = {"ref": {"tipo": "cara", "firma": {"geom": "cilindro"}}}
    assert P._bordes_visible({"patron": "rectangular", "referencia": [curva]})           # «Bordes» sale también en una cara curva
    assert not P._bordes_visible({"patron": "circular", "referencia": [curva]})

    sesion = api.Sesion()
    cil = _primitiva(sesion, forma="cilindro", radio="20 mm", alto="60 mm")
    taco = _primitiva(sesion, x="19 mm", y="-3 mm", z="20 mm", ancho="3 mm", largo="6 mm", alto="3 mm")
    cara = _cara_curva(sesion, cil)
    assert P.PatronPro.PARAMS["en"] == "auto"                                   # lo que trae la tarjeta, sin campo para elegirlo
    _patron(sesion, objetos=[taco], referencia=cara, cantidad=4, distancia="10 mm", orientacion="seguir", en="auto")
    cuerpos = _cuerpos_del(sesion, sesion.doc.operaciones[-1].id)
    assert len(cuerpos) == 3 and all(geo.es_valida(c.forma) for c in cuerpos)
    assert all(math.hypot(c[0], c[1]) == pytest.approx(20.5, abs=2e-3) for c in _centros(sesion, sesion.doc.operaciones[-1].id))
    assert sorted(abs(c[1]) for c in _centros(sesion, sesion.doc.operaciones[-1].id))[-1] > 5      # van girando por la cara
    # un paso viejo (en="espacio") con la misma cara curva sigue como antes: la cara marca su eje, no es destino
    _patron(sesion, objetos=[taco], referencia=cara, cantidad=3, distancia="10 mm", en="espacio")
    assert all(abs(c[1]) < 1e-6 for c in _centros(sesion, sesion.doc.operaciones[-1].id))
    # en circular la misma cara redonda es el eje del cilindro: las copias giran alrededor de él
    _patron(sesion, objetos=[taco], patron="circular", referencia=cara, cantidad=4, modo="extension", angulo="270 deg",
            orientacion="seguir", en="auto")
    centros = _centros(sesion, sesion.doc.operaciones[-1].id)
    assert len(centros) == 3 and all(math.hypot(c[0], c[1]) == pytest.approx(math.hypot(20.5, 0), abs=2e-3) for c in centros)


def test_circular_simetrico_par_no_suma_el_original(activar):
    """Regresión: simétrico par no coincidía con el original y se veían n+1 piezas."""
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    caja = _primitiva(sesion, x="20 mm")
    _patron(sesion, objetos=[caja], patron="circular", cantidad=6, modo="extension",
            angulo="360 deg", completo=True, simetrico=True,
            referencia={"tipo": "eje", "id": "Z"}, orientacion="seguir")
    assert len(_cuerpos_del(sesion, sesion.doc.operaciones[-1].id)) == 5   # 6 posiciones - el original
    assert _volumen(sesion) == pytest.approx(6 * 1000)
    assert geo.es_valida(sesion.doc.estado_final.cuerpos[caja].forma)


def test_segundo_patron_circular_sobre_rectangular(activar):
    """Patrón sobre patrón: la grilla rectangular se repite en círculo (12 posiciones, 11 nuevas)."""
    from omnicad import api

    sesion = api.Sesion()
    caja = _primitiva(sesion, x="20 mm")                                # separada del eje Z
    _patron(sesion, objetos=[caja], cantidad=3, distancia="20 mm",
            patron_b="circular", cantidad_b=4, angulo_b="360 deg", modo_b="extension",
            completo_b=True, referencia_b={"tipo": "eje", "id": "Z"})
    op = sesion.doc.operaciones[-1]
    assert len(_cuerpos_del(sesion, op.id)) == 11                       # 3 × 4 únicas − el original
    assert _volumen(sesion) == pytest.approx(12 * 1000)
    r = _falla(sesion, "run_operation", type=TIPO,
               params={"objetos": [caja], "patron": "rectangular", "cantidad": 500,
                       "patron_b": "rectangular", "cantidad_b": 3, "referencia_b": {"tipo": "eje", "id": "Y"}})
    assert "tope" in r["mensaje"]                                       # el tope cuenta las dos capas


def test_segundo_patron_circular_identico_por_copia(activar):
    """«Iguales» del segundo patrón: cada copia sale sin girar, en su propio centro girado (no el del primero)."""
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    caja = _primitiva(sesion, x="20 mm")
    _patron(sesion, objetos=[caja], cantidad=2, distancia="20 mm",
            patron_b="circular", cantidad_b=2, angulo_b="180 deg", modo_b="extension",
            completo_b=False, orientacion_b="identica", referencia_b={"tipo": "eje", "id": "Z"})
    assert _volumen(sesion) == pytest.approx(4 * 1000)
    xs = [geo.caja_envolvente(c.forma) for c in sesion.doc.estado_final.cuerpos.values()]
    assert min(b[0][0] for b in xs) == pytest.approx(-50, abs=0.01)     # la copia de x=40..50 quedó en −50..−40


def test_tope_errores_y_cancelar_deshacer(activar):
    from omnicad import api

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    r = _falla(sesion, "run_operation", type=TIPO,
               params={"objetos": [caja], "patron": "rectangular",
                       "en": "espacio", "cantidad": 500, "cantidad2": 500})
    assert "tope" in r["mensaje"]
    r = _falla(sesion, "run_operation", type=TIPO,
               params={"objetos": [caja], "patron": "rectangular",
                       "en": "espacio", "cantidad": 3, "distancia": "0 mm"})
    assert "0" in r["mensaje"]
    r = _falla(sesion, "run_operation", type=TIPO,
               params={"objetos": ["opQueNoExiste.c1"], "patron": "rectangular",
                       "en": "espacio", "cantidad": 2})
    assert "no existe" in r["mensaje"] or "Elegí" in r["mensaje"]
    _patron(sesion, objetos=[caja], cantidad=2, distancia="20 mm")
    assert _volumen(sesion) == pytest.approx(2000)
    sesion.doc.deshacer()
    assert _volumen(sesion) == pytest.approx(1000)
    sesion.doc.rehacer()
    assert _volumen(sesion) == pytest.approx(2000)


def test_supresion_por_clic_con_tarjeta_real(activar):
    from omnicad import api

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    tarjeta = {"command": TIPO, "values": {"patron": "rectangular",
                                           "objetos": [caja], "cantidad": 3,
                                           "distancia": "20 mm"}}
    # copia r_1_0_0_0: centro (25, 5, 5)
    rayo1 = {"tipo": "presionar", "boton": "izquierdo", "rayo": [[25, 5, 100], [0, 0, -1]],
             "mm_por_pixel": 1.0}
    r = _llamar(sesion, "send_plugin_input", events=[rayo1, {"tipo": "soltar"}], card=tarjeta)
    assert r["events"][0]["claimed"] is True
    assert r["card"]["values"]["suprimidas"] == "r_1_0_0_0"
    # otro clic sobre la misma tarjeta (ya suprimida) recupera
    tarjeta_sup = {"command": TIPO, "values": dict(tarjeta["values"], suprimidas="r_1_0_0_0")}
    r = _llamar(sesion, "send_plugin_input", events=[rayo1, {"tipo": "soltar"}], card=tarjeta_sup)
    assert r["card"]["values"]["suprimidas"] == ""
    # arrastrar pinta dos copias
    rayo2 = {"tipo": "arrastrar", "boton": "izquierdo", "rayo": [[45, 5, 100], [0, 0, -1]],
             "mm_por_pixel": 1.0}
    r = _llamar(sesion, "send_plugin_input", events=[rayo1, rayo2, {"tipo": "soltar"}], card=tarjeta)
    assert r["card"]["values"]["suprimidas"] == "r_1_0_0_0,r_2_0_0_0"
    # aceptar con una suprimida: entra 1 copia sola
    aceptar = dict(tarjeta, accept=True)
    aceptar["values"] = dict(tarjeta["values"], suprimidas="r_1_0_0_0")
    r = _llamar(sesion, "send_plugin_input", events=[{"tipo": "mover", "rayo": [[0, 0, 100], [0, 0, -1]]}],
                card=aceptar)
    assert _volumen(sesion) == pytest.approx(2000)
    # Esc a mitad de un gesto lo cancela y revierte lo que tocó (la tarjeta
    # arranca con r_1_0_0_0 suprimida y el clic la había recuperado)
    tarjeta_sup = {"command": TIPO, "values": dict(tarjeta["values"], suprimidas="r_1_0_0_0")}
    r = _llamar(sesion, "send_plugin_input",
                events=[rayo1, {"tecla": "Esc"}], card=tarjeta_sup)
    assert r["card"]["values"]["suprimidas"] == "r_1_0_0_0"


def test_angulo_tope_360_y_default(activar):
    """El ángulo arranca en 360° y no pasa de ahí (por teclado o por API); menos se escribe a gusto."""
    from omnicad import api

    assert P.PatronPro.PARAMS["angulo"] == "360 deg"
    assert P._paso_angular("espaciado", True, 360, 6, False, "angulo") == 60
    assert P._paso_angular("extension", True, 360, 6, False, "angulo") == 60
    assert P._paso_angular("extension", False, 180, 3, True, "angulo") == -90
    sesion = api.Sesion()
    caja = _primitiva(sesion, x="20 mm")
    for grados in ("720 deg", "-720 deg", "-90 deg"):
        r = _falla(sesion, "run_operation", type=TIPO,
                   params={"objetos": [caja], "patron": "circular", "cantidad": 6, "modo": "extension",
                           "angulo": grados, "completo": True, "referencia": {"tipo": "eje", "id": "Z"}})
        assert "360" in r["mensaje"]


def test_circular_360_entre_copias_reparte_y_centrada_igual_falla(activar):
    """360° «Entre copias» = círculo completo repartido (como SolidCraft/Fusion), no copias apiladas."""
    from omnicad import api

    sesion = api.Sesion()
    cil = _primitiva(sesion, forma="cilindro", radio="10 mm", alto="20 mm")
    eje_z = {"tipo": "eje", "id": "Z"}
    _patron(sesion, objetos=[cil], patron="circular", modo="espaciado", cantidad=6,
            angulo="360 deg", referencia=eje_z, orientacion="seguir")
    assert len(_cuerpos_del(sesion, sesion.doc.operaciones[-1].id)) == 5   # 6 posiciones − el original
    assert _volumen(sesion) == pytest.approx(6 * math.pi * 100 * 20)
    r = _falla(sesion, "run_operation", type=TIPO,
               params={"objetos": [cil], "patron": "circular", "en": "espacio",
                       "modo": "extension", "cantidad": 6, "angulo": "360 deg", "completo": True,
                       "referencia": eje_z, "orientacion": "identica"})
    assert "en el centro del eje" in r["mensaje"]
    # direcciones paralelas: las posiciones repetidas se descartan (2x3 sobre la misma recta = 4 lugares)
    _patron(sesion, objetos=[cil], cantidad=3, distancia="20 mm", cantidad2=2, distancia2="20 mm",
            referencia2={"tipo": "eje", "id": "X"})
    assert len(_cuerpos_del(sesion, sesion.doc.operaciones[-1].id)) == 3


def test_referencia_un_cuerpo_entero_marca_la_direccion(activar):
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    caja = _primitiva(sesion, x="0 mm")
    otra = _primitiva(sesion, x="60 mm")
    _patron(sesion, objetos=[caja], cantidad=3, distancia="20 mm", referencia=otra)
    cuerpos = _cuerpos_del(sesion, sesion.doc.operaciones[-1].id)
    assert len(cuerpos) == 2
    xs = sorted(geo.caja_envolvente(c.forma)[0][0] for c in cuerpos)
    assert xs == pytest.approx([20, 40])                       # hacia el otro cuerpo (+X)


def test_referencia_plano_reparte_sobre_el_plano(activar):
    """Regresión (uso real): Plano YZ no cambiaba nada (daba su normal +X, igual
    que sin referencia). Un plano en Referencia reparte sobre el plano: YZ → +Y
    y +Z; XY → +X y +Y (la 2ª derivada ya no va espejada a −Y)."""
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    _patron(sesion, objetos=[caja], cantidad=3, distancia="20 mm",
            referencia={"tipo": "plano", "id": "YZ"})
    ys = sorted(round(geo.caja_envolvente(c.forma)[0][1]) for c in sesion.doc.estado_final.cuerpos.values())
    xs = sorted(round(geo.caja_envolvente(c.forma)[0][0]) for c in sesion.doc.estado_final.cuerpos.values())
    assert ys == [0, 20, 40] and xs == [0, 0, 0]                     # hacia +Y, como con el Eje Y
    _patron(sesion, objetos=[caja], cantidad=2, distancia="20 mm", cantidad2=2, distancia2="20 mm",
            referencia={"tipo": "plano", "id": "XY"})
    ys = sorted(round(geo.caja_envolvente(c.forma)[0][1]) for c in _cuerpos_del(sesion, sesion.doc.operaciones[-1].id))
    assert ys == [0, 20, 20]                                         # 2ª dirección del plano XY: +Y, no −Y
    # una arista curva como Referencia rectangular no da dirección única: error claro
    from omnicad.nucleo import referencias as refs
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GeomAbs import GeomAbs_Circle

    cil = _primitiva(sesion, forma="cilindro", radio="10 mm", alto="5 mm")
    forma = sesion.doc.estado_final.cuerpos[cil].forma
    arista = next(s for s in refs.subformas(forma, "arista")
                  if BRepAdaptor_Curve(s).GetType() == GeomAbs_Circle)
    r = _falla(sesion, "run_operation", type=TIPO,
               params={"objetos": [caja], "patron": "rectangular", "cantidad": 2,
                       "referencia": refs.referencia(cil, arista, forma)})
    assert "dirección única" in r["mensaje"]


def test_trayectoria_compat_la_curva_vieja_en_referencia(activar):
    """Compat invisible (1.9.2): la tarjeta no muestra Referencia en trayectoria, pero un paso
    viejo o un llamado por API con la curva en Referencia sigue calculando igual."""
    from omnicad import api
    from omnicad.nucleo import referencias as refs
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GeomAbs import GeomAbs_Circle

    sesion = api.Sesion()
    cil = _primitiva(sesion, forma="cilindro", radio="10 mm", alto="5 mm")
    forma = sesion.doc.estado_final.cuerpos[cil].forma
    arista = next(s for s in refs.subformas(forma, "arista")
                  if BRepAdaptor_Curve(s).GetType() == GeomAbs_Circle)
    caja = _primitiva(sesion, x="10 mm", z="5 mm", ancho="4 mm", largo="4 mm", alto="4 mm")
    _patron(sesion, objetos=[caja], patron="trayectoria", cantidad=3, distancia="20 mm",
            referencia=refs.referencia(cil, arista, forma), orientacion="seguir")
    assert len(_cuerpos_del(sesion, sesion.doc.operaciones[-1].id)) == 2


def test_nombres_simples_y_objetos_por_operacion(activar):
    """El navegador muestra «Cuerpo1 1», «Cuerpo1 2» (sin el código r_i_j), y Objetos acepta
    el id de un paso (por API): se expande a los cuerpos que ese paso dejó."""
    from omnicad import api

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    base = sesion.doc.estado_final.cuerpos[caja].nombre
    _patron(sesion, objetos=[caja.split(".c")[0]], cantidad=3, distancia="20 mm")
    nombres = sorted(c.nombre for c in _cuerpos_del(sesion, sesion.doc.operaciones[-1].id))
    assert nombres == [f"{base} 1", f"{base} 2"]


def test_patron_de_operacion_que_modifica_en_sitio(activar):
    """El chaflán modifica el cuerpo en sitio (no crea uno con su id): patronar la operación
    chaflana los objetos que ya están en cada posición, sin crear cuerpos nuevos (pedido de uso)."""
    from omnicad import api
    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo import referencias as refs

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    _primitiva(sesion, x="20 mm")
    _primitiva(sesion, x="40 mm")
    forma = sesion.doc.estado_final.cuerpos[caja].forma
    arista = max(refs.subformas(forma, "arista"), key=lambda a: geo.centro_masa(a, superficie=True)[2])
    _llamar(sesion, "run_operation", type="chaflan",
            params={"aristas": [refs.referencia(caja, arista, forma)], "distancia": "2 mm"})
    op_ch = sesion.doc.operaciones[-1].id
    assert sesion.doc.operaciones[-1].TIPO == "chaflan"
    nombre_ch = sesion.doc.operaciones[-1].nombre
    ids_antes = set(sesion.doc.estado_final.cuerpos)
    _patron(sesion, objetos=[{"tipo": "operacion", "id": op_ch, "nombre": nombre_ch}],
            cantidad=3, distancia="20 mm")
    assert set(sesion.doc.estado_final.cuerpos) == ids_antes          # ningún cuerpo nuevo
    assert _cuerpos_del(sesion, sesion.doc.operaciones[-1].id) == []
    vols = [round(geo.volumen(c.forma), 3) for c in sesion.doc.estado_final.cuerpos.values()]
    assert vols[0] < 999 and vols == [vols[0]] * 3, vols


def test_patron_de_un_agujero_baja_el_volumen_de_las_copias(activar):
    """Video de Gerardo (1.13.1): 3 cubos, agujero solo en el primero, patrón del paso del agujero.
    La previa mostraba los agujeros pero Aceptar dejaba las copias enteras y sin aviso."""
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    _primitiva(sesion, x="20 mm")
    _primitiva(sesion, x="40 mm")
    _llamar(sesion, "create_hole", body=caja, face=">Z", points=[[3.0, 3.0, 10.0]], diameter="4 mm", depth="5 mm")
    op_ag = sesion.doc.operaciones[-1]
    cuerpos = sesion.doc.estado_final.cuerpos
    v_orig = geo.volumen(cuerpos[caja].forma)
    assert v_orig < 1000 - 1                                   # el agujero sí bajó el volumen del original
    _patron(sesion, objetos=[{"tipo": "operacion", "id": op_ag.id, "nombre": op_ag.nombre}],
            cantidad=3, distancia="20 mm")
    vols = sorted(round(geo.volumen(c.forma), 3) for c in sesion.doc.estado_final.cuerpos.values())
    assert vols == [round(v_orig, 3)] * 3, vols


def test_patron_de_un_corte_extruido_sin_cuerpo_elegido(activar):
    """Boceto + Extruir › Cortar con el cuerpo automático: los parámetros del paso no nombran el cuerpo cortado."""
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    _patron(sesion, objetos=[caja], cantidad=3, distancia="20 mm")
    boceto = _llamar(sesion, "create_sketch", plane="XY")["sketch"]["id"]
    _llamar(sesion, "draw_circle", radius=2.0, center_x=3.0, center_y=3.0)
    _llamar(sesion, "extrude", sketch=boceto, distance="5 mm", operation="cut")
    op_c = sesion.doc.operaciones[-1]
    v_orig = geo.volumen(sesion.doc.estado_final.cuerpos[caja].forma)
    assert v_orig < 999
    _patron(sesion, objetos=[{"tipo": "operacion", "id": op_c.id, "nombre": op_c.nombre}],
            cantidad=3, distancia="20 mm")
    vols = [round(geo.volumen(c.forma), 3) for c in sesion.doc.estado_final.cuerpos.values()]
    assert vols == [round(v_orig, 3)] * 3, vols


def test_patron_de_un_paso_que_agrega_material_en_sitio(activar):
    """Un paso que suma material sin cambiar la caja (rellena parte de un hueco) también llega a las copias (Unir)."""
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    _primitiva(sesion, ancho="4 mm", largo="4 mm", alto="4 mm", x="3 mm", y="3 mm", z="6 mm",
               operacion="cortar", objetivo=caja)
    _patron(sesion, objetos=[caja], cantidad=3, distancia="20 mm")
    _primitiva(sesion, ancho="2 mm", largo="2 mm", alto="2 mm", x="4 mm", y="4 mm", z="7 mm",
               operacion="unir", objetivo=caja)
    op_un = sesion.doc.operaciones[-1]
    _patron(sesion, objetos=[{"tipo": "operacion", "id": op_un.id, "nombre": op_un.nombre}],
            cantidad=3, distancia="20 mm")
    vols = [round(geo.volumen(c.forma), 3) for c in sesion.doc.estado_final.cuerpos.values()]
    assert vols == [944.0] * 3, vols                          # 1000 − 64 del hueco + 8 del relleno


def test_flechas_arrastrables_declaradas(activar):
    from omnicad import api, sdk

    asas = dict(sdk.asas_declaradas(TIPO))
    assert isinstance(asas["distancia"], sdk.AsaPropia) and asas["distancia"].ancla == "objetos" \
        and asas["distancia"].direccion_de == "referencia"
    assert asas["distancia"].agarre >= 20                      # fácil de agarrar con el mouse
    assert isinstance(asas["angulo"], sdk.AnilloAngulo) and asas["angulo"].ancla == "referencia"
    for clave in ("cantidad", "cantidad2", "distancia2"):
        assert isinstance(asas[clave], sdk.AsaPropia)
    # la flecha va después de la última copia; soltarla en 35 + margen escribe 35 mm (2 copias)
    sesion = api.Sesion()
    caja = _primitiva(sesion)
    # Sin escena, también en el proceso aislado: una vista que no se puede calcular (circular sin eje) la vacía; la
    # previa de una prueba anterior (la supresión por clic) dejaba «lo»/«hi» de 3 copias y la flecha medía 40 mm.
    _llamar(sesion, "send_plugin_input", events=[{"tipo": "mover", "rayo": [[0, 0, 100], [0, 0, -1]]}],
            card={"command": TIPO, "values": {"objetos": [caja], "patron": "circular"}})
    P._ESCENA.update(P._SIN_ESCENA)
    r = _llamar(sesion, "drag_plugin_handle", operation=TIPO, field="distancia", measure=[35.0 + 10 + 22],
                values={"objetos": [caja], "cantidad": 2, "referencia": {"tipo": "eje", "id": "X"}})
    assert r["writes"]["distancia"] == "35 mm"
    # sin paneles flotantes: nada queda encima de la pieza
    from omnicad import sdk_vista

    assert not list(sdk_vista.controles_de(P._CAMPOS))


def test_asas_fuera_de_la_pieza_y_de_las_copias():
    """La flecha arranca después de la última copia y el «+» después de la flecha; ida y vuelta exacta."""
    P._ESCENA.update(c0=(0.0, 0.0, 5.0), semi=(10.0, 10.0, 5.0), dirs=((1.0, 0.0, 0.0),))
    v = {"patron": "rectangular", "modo": "espaciado", "cantidad": 4, "distancia": 30.0, "_mm_por_pixel": 0.5,
         "referencia": []}
    donde_d, mover_d = P._asa_distancia("cantidad", "distancia", P._dir_de_ref)
    donde_n, mover_n = P._asa_cuenta("cantidad", "distancia", P._dir_de_ref)
    fin = 3 * 30 + 10                                                  # borde de la última copia
    assert donde_d(v) - 22 * 0.5 > fin and donde_n(v) - 16 * 0.5 > donde_d(v) + 22 * 0.5
    assert mover_d(donde_d(v), v) == {"distancia": 30.0}
    assert mover_n(donde_n(v), v) == {"cantidad": 4}
    assert mover_n(donde_n(v) + 60, v) == {"cantidad": 6}              # dos pasos más afuera: dos copias más
    negativa = dict(v, distancia=-30.0)
    assert donde_d(negativa) < -fin and mover_d(donde_d(negativa), negativa) == {"distancia": -30.0}
    for patron in ("circular", "trayectoria"):
        otro = dict(v, patron=patron, cantidad=6)
        assert mover_n(donde_n(otro), otro) == {"cantidad": 6}
    # el dibujo va sobre la línea de la pieza aunque el programa mida desde un eje lejano
    dib = P._dibujos_distancia(P._dir_de_ref)((donde_d(v), 80.0, 5.0), v)
    assert {round(p[1]) for d in dib for p in getattr(d, "vertices", None) or d.puntos} <= set(range(-6, 7))


def test_con_una_cara_de_referencia_el_regulador_queda_cerca_de_la_pieza():
    """El programa mide ahí por la normal: el asa no puede irse lejos con la separación, y vuelve exacta."""
    P._ESCENA.update(c0=(0.0, 0.0, 5.0), semi=(5.0, 5.0, 5.0), dirs=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)))
    v = {"patron": "rectangular", "modo": "espaciado", "cantidad": 3, "distancia": 200.0, "_mm_por_pixel": 0.5}

    def normal(_v):
        return (0.0, 0.0, 1.0)

    donde, mover = P._asa_distancia("cantidad", "distancia", normal)
    assert donde(v) == pytest.approx(200 * 0.25 + 5 + 22) and mover(donde(v), v) == {"distancia": 200.0}
    donde, mover = P._asa_cuenta("cantidad", "distancia", normal)
    assert donde(v) < 200 and mover(donde(v), v) == {"cantidad": 3}
    distancia, _ = P._asa_distancia("cantidad", "distancia", normal)
    assert donde(v) - 16 * 0.5 > distancia(v) + 22 * 0.5              # las dos asas no se enciman


@pytest.mark.parametrize("ref", [("eje", "X"), ("eje", "Y"), ("eje", "Z"),
                                 ("plano", "XY"), ("plano", "XZ"), ("plano", "YZ")])
@pytest.mark.parametrize("distancia", [30.0, -30.0])
def test_ningun_asa_tapa_copias_con_cualquier_referencia(ref, distancia):
    """Las flechas de las dos direcciones quedan fuera de la pieza y de las copias, elija la Referencia que elija."""
    from omnicad import api

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    v = dict(P.PatronPro.PARAMS, objetos=[caja], patron="rectangular", modo="espaciado", en="espacio", cantidad=4,
             cantidad2=3, distancia=distancia, distancia2=30.0, referencia={"tipo": ref[0], "id": ref[1]},
             _mm_por_pixel=0.5)
    P._vista(v, sesion.doc.estado_final)
    c0, semi = P._ESCENA["c0"], P._ESCENA["semi"]
    filas = P._ESCENA["dirs"][:2]
    centros = [tuple(c0[k] + filas[0][k] * i * distancia + filas[1][k] * j * 30.0 for k in range(3))
               for i in range(4) for j in range(3)]
    asas = {c[0]: c[3]["asa"] for c in P._CAMPOS if "asa" in c[3]}   # las del mismo módulo que la previa
    for clave in ("cantidad", "distancia", "cantidad2", "distancia2"):
        asa = asas[clave]
        direccion = P._dir_de_ref(v) if asa.direccion_de else asa.direccion
        punto = tuple(c0[k] + direccion[k] * asa.donde(v) for k in range(3))
        vertices = [p for d in asa.dibujos(punto, v) for p in getattr(d, "vertices", None) or d.puntos]
        bajo = [min(p[k] for p in vertices) for k in range(3)]
        alto = [max(p[k] for p in vertices) for k in range(3)]
        for c in centros:
            assert not all(bajo[k] < c[k] + semi[k] - 1e-6 and alto[k] > c[k] - semi[k] + 1e-6 for k in range(3)), \
                f"el asa de {clave} tapa la copia en {c}"
        # soltar el asa donde está no cambia el valor
        assert asa.mover(asa.donde(v), v) == {clave: v[clave]}


def test_arrastrar_hasta_el_fondo_nunca_deja_la_distancia_en_cero_ni_baja_un_valor_escrito():
    P._ESCENA.update(c0=(0.0, 0.0, 0.0), semi=(10.0, 10.0, 10.0), dirs=((1.0, 0.0, 0.0),))
    v = {"patron": "rectangular", "modo": "espaciado", "cantidad": 300, "distancia": 20.0, "_mm_por_pixel": 0.5}
    _donde, mover = P._asa_distancia("cantidad", "distancia", P._dir_de_ref)
    assert mover(0.0, v)["distancia"] >= 0.1
    donde, mover = P._asa_cuenta("cantidad", "distancia", P._dir_de_ref)
    assert mover(donde(v), v) == {"cantidad": 300}


def test_circular_con_un_plano_pide_un_eje(activar):
    """Como Fusion: el centro del circular es un eje. Un plano pasaba su normal por la pieza y las copias giraban en el lugar."""
    from omnicad import api

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    r = api.llamar(sesion, "run_operation", {"type": TIPO, "params": {
        "patron": "circular", "objetos": [caja], "cantidad": 3, "angulo": "360 deg", "completo": True,
        "referencia": {"tipo": "plano", "id": "YZ"}}})
    assert not r["ok"] and "eje" in r["mensaje"] and "plano no sirve" in r["mensaje"]


def test_contorno_de_las_asas_para_que_la_caja_no_las_tape():
    P._ESCENA.update(c0=(0.0, 0.0, 0.0), semi=(5.0, 5.0, 5.0), dirs=((1.0, 0.0, 0.0),))
    v = {"patron": "rectangular", "cantidad": 3, "distancia": 20.0, "_mm_por_pixel": 0.5}
    for dibujos in (P._dibujos_distancia(P._dir_de_ref), P._dibujos_cuenta(P._dir_de_ref)):
        tipos = [type(d).__name__ for d in dibujos((30.0, 0.0, 0.0), v)]
        assert tipos.count("Polilinea") == tipos.count("Relleno") > 0


def test_vista_guias_y_tope():
    from omnicad import api

    sesion = api.Sesion()
    caja = _primitiva(sesion, x="20 mm")
    base = dict(P.PatronPro.PARAMS)

    def valores(**kw):
        v = dict(base)
        v.update({"objetos": [caja], "distancia": 20.0, "angulo": 90.0, "inicio": 0.0,
                  "distancia2": 20.0, "distancia3": 20.0, "distancia4": 20.0,
                  "cantidad": 4, "cantidad2": 1, "cantidad3": 1, "cantidad4": 1,
                  "referencia": {"tipo": "eje", "id": "Z"}, "modo": "espaciado",
                  "patron": "rectangular", "en": "espacio",
                  "completo": True, "simetrico": False, "invertir": False,
                  "orientacion": "seguir", "bordes": "dentro", "unir": False, "suprimidas": ""})
        v.update(kw)
        return v

    estado = sesion.doc.estado_final
    dibujos = P._vista(valores(), estado)
    tipos = {type(d).__name__ for d in dibujos}
    assert "Fantasma" in tipos and "Medida" not in tipos       # copias; la medida la dice la caja de la flecha
    assert "Polilinea" not in tipos
    circ = P._vista(valores(patron="circular", cantidad=4), estado)
    aro = next(d for d in circ if type(d).__name__ == "Circunferencia")
    assert aro.centro[:2] == pytest.approx((0.0, 0.0))          # sobre el eje Z, no sobre la pieza
    assert aro.radio > 20                                      # y por fuera de las copias (pieza en x=20)
    grande = P._vista(valores(cantidad=50, cantidad2=50, distancia=5.0, distancia2=5.0), estado)
    assert "Fantasma" not in {type(d).__name__ for d in grande}   # tope de la previa simplificada


def test_vista_solo_con_campos_de_la_tarjeta(activar):
    """Regresión: la previa del framework trae solo las claves de _CAMPOS (sin
    cantidad4/inicio/completo) y `_vista` devolvía () en rectangular/trayectoria;
    en circular completo dibujaba el paso equivocado (72° en vez de 60°)."""
    from omnicad import api

    sesion = api.Sesion()
    caja = _primitiva(sesion, x="20 mm")
    estado = sesion.doc.estado_final
    solo_campos = {"patron": "rectangular", "objetos": [caja], "referencia": {"tipo": "eje", "id": "Z"},
                   "cantidad": 4, "distancia": 20.0, "modo": "espaciado", "angulo": 90.0,
                   "simetrico": False, "trayectoria_ref": [], "bordes": "dentro",
                   "cantidad2": 1, "distancia2": 20.0, "cantidad3": 1, "distancia3": 20.0, "suprimidas": ""}
    dibujos = P._vista(dict(solo_campos), estado)
    assert "Fantasma" in {type(d).__name__ for d in dibujos}
    circ = dict(solo_campos, patron="circular", cantidad=6, modo="extension", angulo=360.0)
    ev = lambda v, t: float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None  # noqa: E731
    calc = P._calcular(P._evaluar_valores(circ, ev), estado)
    assert sorted(round(t[1][2]) for _pid, t in calc["posiciones"]) == [0, 60, 120, 180, 240, 300]


def test_copias_de_cara_se_pueden_extruir(activar):
    """Regresión de uso real: las copias de una cara son superficies extruibles
    por la operación nativa (carril `caras`), con el volumen exacto."""
    from omnicad import api
    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo import referencias as refs

    sesion = api.Sesion()
    cil = _primitiva(sesion, forma="cilindro", radio="10 mm", alto="20 mm", x="30 mm")
    forma = sesion.doc.estado_final.cuerpos[cil].forma
    top = max(refs.subformas(forma, "cara"), key=lambda f: geo.centro_masa(f, superficie=True)[2])
    ref_top = refs.referencia(cil, top, forma)
    _patron(sesion, objetos=[ref_top], patron="circular", cantidad=4, modo="extension",
            angulo="360 deg", completo=True, referencia={"tipo": "eje", "id": "Z"},
            orientacion="seguir")
    op = sesion.doc.operaciones[-1]
    copias = _cuerpos_del(sesion, op.id)
    assert len(copias) == 3 and all(c.tipo == "superficie" for c in copias)
    ref_copia = refs.referencia(copias[0].id, refs.subformas(copias[0].forma, "cara")[0], copias[0].forma)
    _llamar(sesion, "run_operation", type="extrusion",
            params={"caras": [ref_copia], "distancia": "15 mm"})
    nueva = _cuerpos_del(sesion, sesion.doc.operaciones[-1].id)
    assert len(nueva) == 1 and nueva[0].tipo == "solido"
    assert geo.volumen(nueva[0].forma) == pytest.approx(math.pi * 100 * 15, rel=0.01)


def test_objetos_ya_no_aceptan_boceto(activar):
    """Pedido de uso real: repetir desde el boceto salía como superficies planas
    y no se usa. Objetos ya no acepta perfiles ni curvas de boceto (error claro)."""
    from omnicad import api

    sesion = api.Sesion()
    boceto_id = _llamar(sesion, "create_sketch", plane="XY")["sketch"]["id"]
    curva = _llamar(sesion, "draw_circle", sketch=boceto_id, center_x=30, center_y=0, radius=10)["entities"][0]["id"]
    for ref in ({"tipo": "curva_boceto", "boceto": boceto_id, "curva": curva},
                {"tipo": "perfil", "boceto": boceto_id, "firma": [curva], "centroide": [30.0, 0.0]}):
        r = _falla(sesion, "run_operation", type=TIPO,
                   params={"objetos": [ref], "patron": "rectangular", "cantidad": 2})
        assert "Se esperaba" in r["mensaje"]


def test_tarjeta_en_dos_pasos_5_visibles_y_describir(activar):
    from omnicad import api

    sesion = api.Sesion()
    r = _llamar(sesion, "describe_plugin_card", command=TIPO)
    assert r["visible_per_step"] == 5
    assert [s["name"] for s in r["steps"]] == ["Patrón", "Segundo patrón"]   # el 2º patrón va en su paso (tope de 15)
    assert [f["key"] for f in r["fields"][:6]] == ["patron", "objetos", "referencia", "trayectoria_ref", "cantidad",
                                                   "distancia"]        # 3 y 4 no se ven a la vez: 5 a la vista
    assert len(r["fields"]) == 22                              # 14 + 7 del segundo + suprimidas (oculto)


# ------------------------------------------------------------------ tarjeta real (framework, sin ventana)
# La VentanaPrincipal completa no se abre en esta máquina de prueba (se queda
# sin memoria, igual que las pruebas de ventana del propio repo acá); la
# tarjeta sí se construye de verdad con el framework de UI, como en
# clon/tests/test_p510_pasos.py::test_la_tarjeta_muestra_cinco_campos...
def test_tarjeta_real_del_framework_cinco_visibles_sin_pasos(activar):
    pytest.importorskip("PySide6.QtWidgets")
    from omnicad import sdk
    from omnicad.timeline.documento import Documento
    from omnicad.ui.comando import ContextoComando
    from omnicad.ui.comandos.plugins import crear_comando

    comando = crear_comando(TIPO, sdk.COMANDOS_VISUALES[TIPO])()
    campos = comando.campos(ContextoComando(Documento()))
    assert campos[0].clave == "_paso"                        # selector de paso del framework
    assert [c.clave for c in campos if not c.avanzado][:7] == ["_paso", "patron", "objetos", "referencia",
                                                               "trayectoria_ref", "cantidad", "distancia"]
    visibles = [c.clave for c in campos if c.visible_si is None or c.visible_si({"patron": "circular"})]
    assert "angulo" in visibles and "trayectoria_ref" not in visibles and "cantidad2" not in visibles
    visibles_tray = [c.clave for c in campos if c.visible_si is None
                     or c.visible_si({"patron": "trayectoria"})]
    assert "trayectoria_ref" in visibles_tray and "angulo" not in visibles_tray
    assert "referencia" not in visibles_tray                     # en trayectoria solo va Trayectoria
    por_clave = {c.clave: c for c in campos}                       # prototipo UI: grupos y etiqueta dinámica
    assert type(por_clave["objetos"]).__name__ == "Seleccion"      # como Referencia: sin caja de lista ni +/✕/▲▼
    assert por_clave["cantidad2"].grupo == "Dirección 2" and por_clave["distancia3"].grupo == "Dirección 3"
    assert por_clave["distancia"].etiqueta_si({"patron": "rectangular"}) == "Separación"
    assert por_clave["distancia"].etiqueta_si({"patron": "trayectoria"}) == "Medida"
    assert por_clave["cantidad"].grupo({"patron": "rectangular"}) == "Dirección 1"
    assert por_clave["cantidad"].grupo({"patron": "circular"}) == "Repetición"
    assert por_clave["cantidad"].al_lado and por_clave["cantidad"].etiqueta_arriba
    assert por_clave["cantidad2"].grupo_hint({"cantidad2": 1}) == "Sin repetición"
    assert por_clave["cantidad2"].grupo_hint({"cantidad2": 3}) == ""


def _esperar_previa(panel):
    import time

    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    fin = time.time() + 60
    while time.time() < fin and "Calculando" in panel.mensaje.text():
        QApplication.processEvents()
        QTest.qWait(250)


def _aceptar(ventana, panel):
    import time

    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    _esperar_previa(panel)
    panel.aceptar()
    fin = time.time() + 60
    while time.time() < fin and ventana.panel is not None:
        QApplication.processEvents()
        QTest.qWait(250)
    QApplication.processEvents()


def test_ventana_rectangular_circular_y_extruir_todo(ventana):
    """El flujo completo de uso real, con clics y sin boceto: cilindro → patrón
    rectangular y circular sobre su tapa → Extruir selecciona las 4 copias
    clickeándolas (tras borrar la preselección con la ✕) y las extruye."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QPushButton, QToolButton
    from omnicad import api
    from omnicad.nucleo import geometria as geo
    from omnicad.ui.comandos import CATALOGO

    def clic(punto):
        QTest.mouseClick(ventana.visor, Qt.LeftButton, Qt.NoModifier, ventana.visor.proyectar(punto).toPoint())
        QApplication.processEvents()
        QTest.qWait(250)
        QApplication.processEvents()

    sesion = api.Sesion(ventana.doc)
    _primitiva(sesion, forma="cilindro", radio="10 mm", alto="20 mm", x="30 mm", y="0 mm", z="0 mm")
    QApplication.processEvents()
    # rectangular: clic en la tapa (centro corrido, no el borde)
    panel = ventana.ejecutar_comando(CATALOGO[TIPO]())
    QApplication.processEvents()
    # Prototipo UI: Cantidad y Separación lado a lado, con encabezado «Dirección 1»
    assert ("cantidad", "distancia") in panel._parejas.values()
    QTest.qWait(300)
    QApplication.processEvents()
    w_cant, w_dist = panel.widgets["cantidad"], panel.widgets["distancia"]
    assert w_dist.mapToGlobal(w_dist.rect().topLeft()).x() > w_cant.mapToGlobal(w_cant.rect().topLeft()).x()
    assert abs(w_dist.mapToGlobal(w_dist.rect().topLeft()).y()
               - w_cant.mapToGlobal(w_cant.rect().topLeft()).y()) <= 2
    from PySide6.QtWidgets import QLabel

    assert "Dirección 1" in [lb.text() for lb in panel.findChildren(QLabel) if lb.objectName() == "grupo_cmd"]
    clic([32, 0, 20])
    assert panel.valores.get("objetos")
    claves = {m.clave for m in panel.comando.manipuladores(panel.ctx, panel.valores)}
    assert {"cantidad", "distancia", "cantidad2"} <= claves          # las tres asas, sin paneles flotantes
    _aceptar(ventana, panel)
    assert len(_cuerpos_del(sesion, sesion.doc.operaciones[-1].id)) == 2
    # circular: clic en el ícono Circular del mosaico y Referencia = Eje Z por hit del panel
    panel = ventana.ejecutar_comando(CATALOGO[TIPO]())
    QApplication.processEvents()
    clic([32, 0, 20])
    wpat = panel.widgets.get("patron")
    botones = wpat.findChildren(QPushButton) + wpat.findChildren(QToolButton)
    circular = next(b for b in botones if b.toolTip() == "Circular")
    QTest.mouseClick(circular, Qt.LeftButton, Qt.NoModifier, circular.rect().center())
    QApplication.processEvents()
    assert panel.valores.get("patron") == "circular"
    campo_ref = next(c for c in panel.campos if c.clave == "referencia")
    panel._activar(campo_ref)
    from omnicad.ui.comando import hit_desde_ref

    panel.elegir_varias([hit_desde_ref({"tipo": "eje", "id": "Z"}, panel.ctx.estado)])
    QApplication.processEvents()
    assert panel.valores.get("referencia")
    # Arranca en 360° entre copias (error claro hasta bajar el ángulo): acá se escribe 90° a gusto (1.9.9)
    panel.set_valor("angulo", "90 deg")
    QApplication.processEvents()
    _aceptar(ventana, panel)
    assert len(_cuerpos_del(sesion, sesion.doc.operaciones[-1].id)) == 2
    # extruir todo: la tarjeta puede traer algo preseleccionado; se borra con la ✕
    panel = ventana.ejecutar_comando(CATALOGO["extruir"]())
    QApplication.processEvents()
    wperf = panel.widgets.get("perfiles")
    for b in wperf.findChildren(QPushButton) + wperf.findChildren(QToolButton):
        if b.text().strip() == "✕":
            QTest.mouseClick(b, Qt.LeftButton, Qt.NoModifier, b.rect().center())
            break
    QApplication.processEvents()
    for punto in ([50, 0, 20], [70, 0, 20], [0, 30, 20], [-30, 0, 20]):
        clic(list(punto))
    assert len(panel.valores.get("perfiles") or []) == 4
    w = panel.widgets.get("distancia")
    w.setText("15 mm")
    w.editingFinished.emit()
    QApplication.processEvents()
    _aceptar(ventana, panel)
    extruidos = _cuerpos_del(sesion, sesion.doc.operaciones[-1].id)
    assert len(extruidos) == 4
    assert all(geo.volumen(c.forma) == pytest.approx(math.pi * 100 * 15, rel=0.01) for c in extruidos)


# ------------------------------------------------------------------ ventana real (mouse, previa en subproceso, Aceptar)
@pytest.fixture
def ventana(activar, monkeypatch, tmp_path):
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from omnicad import sdk
    from omnicad.timeline.documento import Documento
    from omnicad.ui.comandos import CATALOGO, POR_TIPO
    from omnicad.ui.comandos.plugins import crear_comando
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal

    monkeypatch.setenv("OMNICAD_PREAJUSTES", str(tmp_path / "preajustes.json"))
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", str(tmp_path / "p.ini"))
    for tipo, declaracion in sdk.COMANDOS_VISUALES.items():
        clase = crear_comando(tipo, declaracion)
        monkeypatch.setitem(CATALOGO, tipo, clase)
        if clase.CLASE_OP is not None:       # como `registrar`: con POR_TIPO se abre la tarjeta al editar un paso
            monkeypatch.setitem(POR_TIPO, clase.CLASE_OP.TIPO, clase)
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(Documento(), prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1100, 750)
    v.show()
    app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()


def test_ventana_clic_en_el_modelo_previa_y_aceptar(ventana):
    import time

    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from omnicad import api
    from omnicad.ui.comandos import CATALOGO

    sesion = api.Sesion(ventana.doc)
    _primitiva(sesion)                                # caja 10 mm en el origen
    QApplication.processEvents()
    panel = ventana.ejecutar_comando(CATALOGO[TIPO]())
    QApplication.processEvents()
    visibles = [c.clave for c in panel.campos if not c.avanzado and panel._visible(c)]
    assert visibles == ["_paso", "patron", "objetos", "referencia", "cantidad", "distancia"]
    # tocar el paso de la caja en el timeline lo carga en Objetos como operación (SDK 1.66)
    ventana.timeline.tocado.emit(sesion.doc.operaciones[-1].id)
    QApplication.processEvents()
    QTest.qWait(200)
    QApplication.processEvents()
    assert panel.valores.get("objetos") and panel.valores["objetos"][0]["ref"]["tipo"] == "operacion"
    # el manipulador de la Medida sale del objeto: existe aunque Referencia esté vacía
    assert any(m.clave == "distancia" for m in panel.comando.manipuladores(panel.ctx, panel.valores))
    # y el clic en la vista sigue eligiendo el cuerpo como antes
    panel._limpiar(next(c for c in panel.campos if c.clave == "objetos"))
    QTest.mouseClick(ventana.visor, Qt.LeftButton, Qt.NoModifier, ventana.visor.proyectar([5, 0, 5]).toPoint())
    QApplication.processEvents()
    QTest.qWait(200)
    QApplication.processEvents()
    assert panel.valores.get("objetos")
    fin = time.time() + 60                            # la previa corre en un proceso aparte
    while time.time() < fin and "Calculando" in panel.mensaje.text():
        QApplication.processEvents()
        QTest.qWait(250)
    assert "Falta plugin" not in panel.mensaje.text()
    panel.aceptar()
    QApplication.processEvents()
    QTest.qWait(500)
    QApplication.processEvents()
    assert ventana.panel is None
    assert len(ventana.doc.estado_final.cuerpos) == 3  # la caja + 2 copias (cantidad 3 por defecto)


def test_ventana_tocar_el_paso_del_agujero_agujerea_las_copias(ventana):
    """Video de Gerardo (1.13.1): caja + 2 copias de un patrón, agujero en la primera, tarjeta nueva, tocar el paso
    del agujero en el timeline y Aceptar: las 3 quedan agujereadas (antes, solo la previa)."""
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from omnicad import api
    from omnicad.nucleo import geometria as geo
    from omnicad.ui.comandos import CATALOGO

    sesion = api.Sesion(ventana.doc)
    caja = _primitiva(sesion)
    _patron(sesion, objetos=[caja], cantidad=3, distancia="20 mm")
    _llamar(sesion, "create_hole", body=caja, face=">Z", points=[[3.0, 3.0, 10.0]], diameter="4 mm", depth="5 mm")
    v_orig = geo.volumen(ventana.doc.estado_final.cuerpos[caja].forma)
    QApplication.processEvents()
    panel = ventana.ejecutar_comando(CATALOGO[TIPO]())
    QApplication.processEvents()
    ventana.timeline.tocado.emit(sesion.doc.operaciones[-1].id)
    QApplication.processEvents()
    QTest.qWait(200)
    QApplication.processEvents()
    assert panel.valores["objetos"][0]["ref"]["tipo"] == "operacion"
    _aceptar(ventana, panel)
    assert ventana.panel is None
    vols = [round(geo.volumen(c.forma), 3) for c in ventana.doc.estado_final.cuerpos.values()]
    assert v_orig < 999 and vols == [round(v_orig, 3)] * 3, vols


def test_ventana_tocar_el_extruir_de_una_cara_curva_en_el_historial_deja_aceptar(ventana):
    """Falla en Windows: al tocar ese paso la tarjeta decía «Volvé a elegir» y Aceptar quedaba apagado."""
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from omnicad import api
    from omnicad.ui.comandos import CATALOGO

    sesion = api.Sesion(ventana.doc)
    _base, _forma, paso = _relieve_en_cara_curva(sesion, "pared", "join")
    pasos = len(ventana.doc.operaciones)
    QApplication.processEvents()
    panel = ventana.ejecutar_comando(CATALOGO[TIPO]())
    QApplication.processEvents()
    ventana.timeline.tocado.emit(paso)
    QApplication.processEvents()
    QTest.qWait(200)
    _esperar_previa(panel)
    assert panel.boton_ok.isEnabled(), panel.mensaje.text()
    _aceptar(ventana, panel)
    assert ventana.panel is None and len(ventana.doc.operaciones) == pasos + 1
    assert ventana.doc.resultados[-1].estado in ("ok", "aviso"), ventana.doc.resultados[-1].mensaje


def test_ventana_editar_un_paso_guardado_antes_no_lo_cambia(ventana):
    """Doble clic en el paso viejo, cambiar la cantidad y Aceptar: sigue con las reglas con que se guardó."""
    from PySide6.QtWidgets import QApplication
    from omnicad import api

    ventana.abrir_ruta(str(Path(__file__).parent / "datos" / "b2254_agujero.omnicad"), preguntar=False)
    QApplication.processEvents()
    sesion = api.Sesion(ventana.doc)
    paso = ventana.doc.operaciones[-1].id
    ventana.editar_operacion(paso)
    QApplication.processEvents()
    panel = ventana.panel
    w = panel.widgets["cantidad"]
    w.setValue(4)
    QApplication.processEvents()
    _aceptar(ventana, panel)
    assert ventana.panel is None and ventana.doc.operacion(paso).p["version_repetir"] == 1
    assert _volumen(sesion) == pytest.approx(5937.2, abs=0.1)
    assert "3 lugar(es) sin pieza" in ventana.doc.resultados[-1].mensaje, ventana.doc.resultados[-1].mensaje


def test_ventana_lugar_sin_pieza_se_avisa(ventana, monkeypatch):
    """Si en un lugar del patrón no hay pieza, al Aceptar la ventana lo anuncia (no queda en silencio)."""
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from omnicad import api
    from omnicad.ui.comandos import CATALOGO

    anuncios = []
    monkeypatch.setattr(ventana, "aviso_flotante", lambda texto, *a, **k: anuncios.append(texto))
    sesion = api.Sesion(ventana.doc)
    caja = _primitiva(sesion)
    _primitiva(sesion, x="20 mm")
    _llamar(sesion, "create_hole", body=caja, face=">Z", points=[[3.0, 3.0, 10.0]], diameter="4 mm", depth="5 mm")
    QApplication.processEvents()
    panel = ventana.ejecutar_comando(CATALOGO[TIPO]())
    QApplication.processEvents()
    ventana.timeline.tocado.emit(sesion.doc.operaciones[-1].id)
    QApplication.processEvents()
    QTest.qWait(200)
    _aceptar(ventana, panel)
    assert ventana.panel is None
    assert any("sin pieza" in t for t in anuncios), anuncios


def test_tocar_un_paso_que_crea_cuerpos_los_copia(activar):
    """Tocar en el historial el paso que creó la pieza (referencia de operación) tiene que copiarla, no quedar en nada."""
    from omnicad import api

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    _patron(sesion, objetos=[{"tipo": "operacion", "id": caja.split(".")[0]}], patron="rectangular",
            cantidad=3, distancia="40 mm")
    assert len(_cuerpos_del(sesion, sesion.doc.operaciones[-1].id)) == 2


def test_un_cuerpo_de_superficie_se_repite_en_circulo(activar):
    """Patrón circular (P-572 lo ocultó de Superficie › Crear): un CUERPO de superficie entero se repite con el plugin."""
    from omnicad import api
    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo import referencias as refs

    sesion = api.Sesion()
    cil = _primitiva(sesion, forma="cilindro", radio="10 mm", alto="20 mm", x="30 mm")
    forma = sesion.doc.estado_final.cuerpos[cil].forma
    top = max(refs.subformas(forma, "cara"), key=lambda f: geo.centro_masa(f, superficie=True)[2])
    _patron(sesion, objetos=[refs.referencia(cil, top, forma)], patron="circular", cantidad=2, modo="extension",
            angulo="90 deg", completo=False, referencia={"tipo": "eje", "id": "Z"}, orientacion="seguir")
    superficie = _cuerpos_del(sesion, sesion.doc.operaciones[-1].id)[0]
    assert superficie.tipo == "superficie"                                           # un cuerpo de superficie suelto
    _patron(sesion, objetos=[superficie.id], patron="circular", cantidad=6, modo="extension", angulo="360 deg",
            completo=True, referencia={"tipo": "eje", "id": "Z"}, orientacion="seguir")
    copias = _cuerpos_del(sesion, sesion.doc.operaciones[-1].id)
    assert len(copias) == 5 and all(c.tipo == "superficie" for c in copias)
    centros = {tuple(round(v) for v in geo.centro_masa(c.forma, superficie=True)) for c in copias}
    assert len(centros) == 5


def test_en_cara_curva_dentro_con_muchas_copias_es_rapido(activar):
    """100 copias «Dentro» sobre un toro (cara libre): cada copia prueba ~100 puntos contra la cara; con la superficie y los límites
    calculados una vez por cara tiene que andar en pocos segundos (medido: ver el informe)."""
    import time

    from omnicad import api

    sesion = api.Sesion()
    toro = _primitiva(sesion, forma="toroide", radio_mayor="30 mm", radio_menor="8 mm")
    tope = _primitiva(sesion, x="36 mm", y="-1 mm", z="-1 mm", ancho="3 mm", largo="2 mm", alto="2 mm")
    t0 = time.perf_counter()
    _patron(sesion, objetos=[tope], en="cara", referencia=_cara_curva(sesion, toro), cantidad=10, distancia="2 mm",
            cantidad2=10, distancia2="1 mm", simetrico=True, bordes="dentro")
    demora = time.perf_counter() - t0
    print(f"100 copias dentro en toro: {demora:.2f} s")
    assert len(_cuerpos_del(sesion, sesion.doc.operaciones[-1].id)) >= 20      # las de más de 8 mm hacia arriba no tocan el tubo
    assert demora < 20


# B-2548: «Dentro» preguntaba a la cara con las coordenadas del plano (otro origen): descartaba todo salvo arriba y en el origen
GIROS = {"arriba": (0, 0, 0), "lateral_x": (0, 90, 0), "lateral_y": (-90, 0, 0), "abajo": (180, 0, 0),
         "inclinada_x": (35, 0, 0), "inclinada_y": (0, 25, 0)}


@pytest.mark.parametrize("bordes", ["dentro", "recortar"])
@pytest.mark.parametrize("cuantas, esperadas", [(3, 5), (7, 9)])
@pytest.mark.parametrize("cual", list(GIROS))
def test_en_cara_lejos_del_origen_quedan_las_copias_que_entran(activar, cual, cuantas, esperadas, bordes):
    import numpy as np
    from scipy.spatial.transform import Rotation

    from omnicad import api
    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo import referencias as refs

    sesion = api.Sesion()
    placa = _primitiva(sesion, ancho="50 mm", largo="30 mm", alto="4 mm", x="100 mm", y="50 mm", z="20 mm")
    taco = _primitiva(sesion, ancho="4 mm", largo="4 mm", alto="3 mm", x="102 mm", y="52 mm", z="24 mm")

    def centro(cuerpo):
        a, b = geo.caja_envolvente(sesion.doc.estado_final.cuerpos[cuerpo].forma)
        return (np.array(a) + np.array(b)) / 2

    giro = dict(zip(("rx", "ry", "rz"), (f"{g} deg" for g in GIROS[cual]), strict=True))
    _llamar(sesion, "run_operation", type="mover", params={"cuerpos": [placa, taco], **giro})
    giro_m = Rotation.from_euler("xyz", GIROS[cual], degrees=True).as_matrix()
    forma = sesion.doc.estado_final.cuerpos[placa].forma
    cara = max(refs.subformas(forma, "cara"),       # la que era la de arriba, ahora girada
               key=lambda f: float((np.array(geo.centro_masa(f, superficie=True)) - centro(placa)) @ giro_m[:, 2]))
    ref = refs.referencia(placa, cara, forma)
    plano = geo.plano_de_cara(cara)
    # los ejes X e Y de la placa girada, escritos en los ejes (u, v) de la cara
    x, y, u, v = giro_m[:, 0], giro_m[:, 1], np.array(plano.u), np.array(plano.v)
    if abs(float(u @ x)) > 0.9:
        dirs = dict(cantidad=cuantas, distancia=f"{9 * np.sign(u @ x)} mm",
                    cantidad2=2, distancia2=f"{8 * np.sign(v @ y)} mm")
    else:
        dirs = dict(cantidad=2, distancia=f"{8 * np.sign(u @ y)} mm",
                    cantidad2=cuantas, distancia2=f"{9 * np.sign(v @ x)} mm")
    _patron(sesion, objetos=[taco], en="cara", referencia=ref, bordes=bordes, **dirs)
    cuerpos = _cuerpos_del(sesion, sesion.doc.operaciones[-1].id)
    enteras = [c for c in cuerpos if geo.volumen(c.forma) == pytest.approx(48, abs=0.01)]
    assert len(enteras) == esperadas, (len(cuerpos), len(enteras))
    if bordes == "dentro":
        assert len(cuerpos) == esperadas


@pytest.mark.parametrize("patron", ["rectangular", "circular", "trayectoria"])
def test_b2574_arrastrar_la_flecha_de_cantidad_deja_un_entero(ventana, patron):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from omnicad import api
    from omnicad.ui.comando import hit_desde_ref
    from omnicad.ui.comandos import CATALOGO

    sesion = api.Sesion(ventana.doc)
    cuerpo = _primitiva(sesion, ancho="6 mm", largo="6 mm", alto="6 mm", x="30 mm")
    _llamar(sesion, "create_box", name="riel", length=100, width=4, height=2, x=30, y=40)
    ventana.visor.encuadrar()
    QTest.qWait(200)
    panel = ventana.ejecutar_comando(CATALOGO[TIPO]())
    QApplication.processEvents()
    panel.set_valor("objetos", [hit_desde_ref({"tipo": "cuerpo", "cuerpo": cuerpo}, panel.ctx.estado)])
    panel.set_valor("patron", patron)
    if patron != "rectangular":
        if patron == "circular":
            panel.set_valor("referencia", [hit_desde_ref({"tipo": "eje", "id": "Z"}, panel.ctx.estado)])
        else:           # la ruta: una arista larga de otra pieza
            from omnicad.api.herramientas_modificar import _refs
            from omnicad.ui.comando import hits

            panel.set_valor("trayectoria_ref", list(hits(_refs(sesion, "|X and >Y and >Z", "arista", "riel")[0],
                                                          ventana.doc.estado_final)))
    panel.set_valor("angulo" if patron == "circular" else "distancia", "90 deg" if patron == "circular" else "10 mm")
    ventana.visor.encuadrar()
    QTest.qWait(300)
    g = panel.manipuladores
    asa = next(m for m in g.manips if m.ident == "propia:cantidad")

    def raton(tipo, p, boton, botones):
        p = QPointF(float(p[0]), float(p[1]))
        QApplication.sendEvent(ventana.visor, QMouseEvent(tipo, p, ventana.visor.mapToGlobal(p), boton, botones, Qt.NoModifier))

    antes = panel.valores["cantidad"]
    (p,), _ = g.pantalla([asa._donde(g)[2]])
    raton(QEvent.MouseButtonPress, p, Qt.LeftButton, Qt.LeftButton)
    assert g.arrastrando
    (centro,), _ = g.pantalla([(33.0, 3.0, 3.0)])
    paso = (p - centro) / max(1.0, float(((p - centro) ** 2).sum()) ** 0.5) * 40        # hacia afuera: más copias
    for k in range(1, 13):
        raton(QEvent.MouseMove, p + paso * k, Qt.NoButton, Qt.LeftButton)
        assert type(panel.valores["cantidad"]) is int, panel.valores["cantidad"]
        if k == 4:
            g.previa_calculada(True)        # hasta acá la vista previa andaba...
        if k == 8:
            g.previa_calculada(False)       # ...y acá falla: el freno (B-345) vuelve al último valor bueno (era 6.0)
            assert type(panel.valores["cantidad"]) is int, panel.valores["cantidad"]
    raton(QEvent.MouseButtonRelease, p + paso * 12, Qt.LeftButton, Qt.NoButton)
    QTest.qWait(300)
    assert type(panel.valores["cantidad"]) is int and panel.valores["cantidad"] != antes
    # desde cualquier valor malo, escribir el número la recupera
    for malo in (6.0, 2.4, "7"):
        panel.set_valor("cantidad", malo)
        assert type(panel.valores["cantidad"]) is int and panel.valores["cantidad"] == panel.widgets["cantidad"].value()
    panel.widgets["cantidad"].setValue(4)
    QTest.qWait(300)
    assert panel.valores["cantidad"] == 4 and panel.boton_ok.isEnabled(), panel.mensaje.text()
    panel.cancelar()


def _clic(v, punto):
    """Clic simulado al visor sobre un punto 3D del modelo (nunca el cursor real)."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.mouseClick(v.visor, Qt.LeftButton, Qt.NoModifier, v.visor.proyectar(punto).toPoint())
    QTest.qWait(150)


def _ids_elegidos(panel):
    return [h["ref"].get("cuerpo") for h in panel.valores.get("objetos") or []]


def test_un_clic_en_una_copia_la_apaga_y_no_cambia_lo_elegido(ventana):
    """B-2547: en la ventana lo elegido son clics (con la forma del núcleo), y el plugin tiene que poder leerlo."""
    from omnicad import api
    from omnicad.ui.comando import hits_cuerpos
    from omnicad.ui.comandos import CATALOGO
    caja = _primitiva(api.Sesion(ventana.doc))
    ventana.visor.encuadrar()
    panel = ventana.ejecutar_comando(CATALOGO[TIPO]())
    panel.set_valor("objetos", hits_cuerpos(caja, panel.ctx.estado))
    _clic(ventana, (25, 5, 5))                       # el centro de la primera copia
    assert panel.valores["suprimidas"] == "r_1_0_0_0" and _ids_elegidos(panel) == [caja]
    _clic(ventana, (25, 5, 5))
    assert panel.valores["suprimidas"] == "" and _ids_elegidos(panel) == [caja]
    _clic(ventana, (48, 8, 10))                      # lejos del centro, pero sobre la segunda copia
    assert panel.valores["suprimidas"] == "r_2_0_0_0" and _ids_elegidos(panel) == [caja]
    _esperar_previa(panel)
    _aceptar(ventana, panel)
    assert _volumen(api.Sesion(ventana.doc)) == pytest.approx(2000)      # original + 1 copia


def test_un_clic_en_la_pieza_elige_el_cuerpo_y_la_cara_se_ofrece_manteniendo_apretado(ventana):
    """B-2576: un clic elegía la cara y el patrón creaba discos o superficies sueltas."""
    from PySide6.QtWidgets import QApplication

    from omnicad import api
    from omnicad.ui.comandos import CATALOGO
    caja = _primitiva(api.Sesion(ventana.doc))
    ventana.visor.encuadrar()
    panel = ventana.ejecutar_comando(CATALOGO[TIPO]())
    QApplication.processEvents()
    _clic(ventana, (5, 5, 10))                       # la tapa de la caja
    assert [h["ref"]["tipo"] for h in panel.valores["objetos"]] == ["cuerpo"] and _ids_elegidos(panel) == [caja]
    q = ventana.visor.proyectar((5, 5, 10))
    ofrecido = {h["tipo"] for h in ventana.visor.entidades_bajo_cursor(q)}
    assert {"cara", "cuerpo"} <= ofrecido
    _aceptar(ventana, panel)
    assert [c.tipo for c in ventana.doc.estado_final.cuerpos.values()] == ["solido"] * 3
    assert _volumen(api.Sesion(ventana.doc)) == pytest.approx(3000)


def test_en_trayectoria_el_campo_esta_a_la_vista_y_recibe_el_clic_en_la_curva(ventana):
    """B-2575: el campo estaba en «Más opciones» y el clic en la curva iba a Objetos («No sé repetir lo elegido»)."""
    from PySide6.QtWidgets import QApplication

    from omnicad import api
    from omnicad.ui.comando import hits_cuerpos
    from omnicad.ui.comandos import CATALOGO
    sesion = api.Sesion(ventana.doc)
    caja = _primitiva(sesion)
    _llamar(sesion, "create_sketch", plane="XY")
    _llamar(sesion, "draw_spline_3d", points=[[20, 0, 0], [40, 15, 0], [60, 0, 0]])
    ventana.visor.encuadrar()
    panel = ventana.ejecutar_comando(CATALOGO[TIPO]())
    panel.set_valor("objetos", hits_cuerpos(caja, panel.ctx.estado))
    panel.set_valor("patron", "trayectoria")
    QApplication.processEvents()
    campo = next(c for c in panel.campos if c.clave == "trayectoria_ref")
    assert not campo.avanzado and panel.widgets["trayectoria_ref"].isVisible() and panel.activa is campo
    assert [c.clave for c in panel.campos if not c.avanzado and panel._visible(c)][1:] == [
        "patron", "objetos", "trayectoria_ref", "cantidad", "distancia"]
    _clic(ventana, (40, 15, 0))
    assert [h["ref"]["tipo"] for h in panel.valores["trayectoria_ref"]] == ["curva_boceto"]
    assert _ids_elegidos(panel) == [caja]
    QApplication.processEvents()                     # la tarjeta entra sin correrla: la lista mide un renglón
    assert panel.widgets["trayectoria_ref"].tabla.height() < 40
    assert panel.desplazador.verticalScrollBar().maximum() == 0
    # y con Objetos activo, el clic en la curva también va a Trayectoria
    panel._limpiar(campo)
    panel._activar(next(c for c in panel.campos if c.clave == "objetos"))
    _clic(ventana, (40, 15, 0))
    assert len(panel.valores["trayectoria_ref"]) == 1 and _ids_elegidos(panel) == [caja]


@pytest.mark.parametrize("tipo, params", [("chaflan", {"distancia": "2 mm"}), ("empalme", {"radio": "3 mm"})])
def test_repetir_un_chaflan_o_un_empalme_en_la_misma_pieza(activar, tmp_path, tipo, params):
    """B-2550: no dejan herramienta y no se hacía nada («3 lugar(es) sin pieza» y un falso «copias se tocan»). Un paso
    guardado antes (version_repetir 2) sigue dando lo mismo."""
    from omnicad import api
    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo import referencias as refs

    sesion = api.Sesion()
    caja = _primitiva(sesion, ancho="20 mm", largo="20 mm", x="-10 mm", y="-10 mm")
    forma = sesion.doc.estado_final.cuerpos[caja].forma
    arista = next(a for a in refs.subformas(forma, "arista")
                  if geo.caja_envolvente(a)[0] == pytest.approx((10, 10, 0), abs=1e-6))
    _llamar(sesion, "run_operation", type=tipo, params={"aristas": [refs.referencia(caja, arista, forma)], **params})
    uno = 4000 - _volumen(sesion)
    paso = sesion.doc.operaciones[-1]
    ref = {"tipo": "operacion", "id": paso.id, "nombre": paso.nombre}
    r = _patron(sesion, objetos=[ref], patron="circular", cantidad=4, angulo="90 deg", orientacion="seguir",
                referencia={"tipo": "eje", "id": "Z"})
    assert r["status"] == "ok", r["message"]
    assert _volumen(sesion) == pytest.approx(4000 - 4 * uno) and len(sesion.doc.estado_final.cuerpos) == 1
    _llamar(sesion, "save_document", path=str(tmp_path / "p.omnicad"))
    otra = api.Sesion()                                   # al reabrir, el chaflán se recalcula y el patrón lo encuentra
    _llamar(otra, "open_document", path=str(tmp_path / "p.omnicad"))
    assert _volumen(otra) == pytest.approx(4000 - 4 * uno)
    _llamar(sesion, "edit_feature", feature=sesion.doc.operaciones[-1].id, params={"version_repetir": 2})
    assert _volumen(sesion) == pytest.approx(4000 - uno)


def test_en_cara_cilindrica_la_fila_da_la_vuelta_entera(activar):
    """B-2549: pasada la media vuelta las copias se daban por «fuera de la cara» (salían 5 de 11). Un paso guardado
    antes (version_repetir 2) sigue dando lo mismo."""
    from omnicad import api

    sesion = api.Sesion()
    cil = _primitiva(sesion, forma="cilindro", radio="20 mm", alto="20 mm")
    taco = _primitiva(sesion, x="19 mm", y="-3 mm", z="5 mm", ancho="3 mm", largo="6 mm", alto="3 mm")
    paso = f"{2 * math.pi * 20 / 12} mm"
    r = _patron(sesion, objetos=[taco], referencia=_cara_curva(sesion, cil, "cilindro"), en="auto", cantidad=12,
                distancia=paso, orientacion="seguir")
    assert r["status"] == "ok", r["message"]
    op = sesion.doc.operaciones[-1].id
    angulos = sorted(round(math.degrees(math.atan2(y, x)) % 360) for x, y, _z in _centros(sesion, op))
    assert angulos == list(range(30, 360, 30))
    _llamar(sesion, "edit_feature", feature=op, params={"cantidad": 14})       # la 13ª cae en el original: no se repite
    assert len(_cuerpos_del(sesion, op)) == 11
    _llamar(sesion, "edit_feature", feature=op, params={"cantidad": 12, "version_repetir": 2})
    assert len(_cuerpos_del(sesion, op)) == 5


# ------------------------------------------------------------------ 0.5.6: lo que quedó de la auditoría del 31/12
def _paso_viejo(sesion, **cambios):
    """El último paso, recalculado como uno guardado antes (`version_repetir` 3)."""
    op = sesion.doc.operaciones[-1].id
    _llamar(sesion, "edit_feature", feature=op, params={"version_repetir": 3, **cambios})
    return op


def test_b2551_repetir_un_paso_con_varios_cuerpos(activar):
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    _patron(sesion, objetos=[caja], cantidad=3, distancia="20 mm")      # este paso deja 2 cuerpos
    paso = sesion.doc.operaciones[-1].id
    _patron(sesion, objetos=[{"tipo": "operacion", "id": paso}], cantidad=2, distancia="100 mm")
    copias = _cuerpos_del(sesion, sesion.doc.operaciones[-1].id)
    assert [len(geo.solidos(c.forma)) for c in copias] == [1, 1]
    assert [geo.volumen(c.forma) for c in copias] == pytest.approx([1000, 1000])
    op = _paso_viejo(sesion)
    assert [len(geo.solidos(c.forma)) for c in _cuerpos_del(sesion, op)] == [2]


@pytest.mark.parametrize("cantidad, distancia, se_tocan", [(2, "5 mm", True), (2, "10 mm", False), (3, "20 mm", False)])
def test_b2552_el_aviso_cuenta_el_original(activar, cantidad, distancia, se_tocan):
    from omnicad import api

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    r = _patron(sesion, objetos=[caja], cantidad=cantidad, distancia=distancia)
    assert ("se tocan" in str(r)) is se_tocan, r


def test_b2552_sin_aviso_falso_cuando_solo_se_cruzan_las_cajas(activar):
    from omnicad import api

    sesion = api.Sesion()
    cil = _primitiva(sesion, forma="cilindro", radio="5 mm", alto="10 mm")
    # en diagonal: las cajas se pisan (8 mm en X y en Y) y los cilindros quedan a 1,3 mm
    r = _patron(sesion, objetos=[cil], cantidad=2, distancia="8 mm", cantidad2=2, distancia2="8 mm", suprimidas="r_1_0_0_0,r_0_1_0_0")
    assert "se tocan" not in str(r), r


@pytest.mark.parametrize("ref", [("eje", "X"), ("plano", "XY"), ("punto", "O")])
def test_b2553_repetir_construccion_no_deja_hojas_para_imprimir(activar, tmp_path, ref):
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    _primitiva(sesion)
    _patron(sesion, objetos=[{"tipo": ref[0], "id": ref[1]}], cantidad=2, distancia="40 mm")
    copia = _cuerpos_del(sesion, sesion.doc.operaciones[-1].id)
    assert len(copia) == 1 and not geo.caras(copia[0].forma)          # sin caras: no hay triángulos que exportar
    stl = tmp_path / "a.stl"
    _llamar(sesion, "export", path=str(stl))
    assert int.from_bytes(stl.read_bytes()[80:84], "little") == 12    # solo la caja
    if ref[0] == "plano":                                             # un paso de antes sigue dejando la hoja
        assert len(geo.caras(_cuerpos_del(sesion, _paso_viejo(sesion))[0].forma)) == 1


def test_b2554_unir_junta_con_el_original_y_deja_sueltas_las_separadas(activar):
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    _patron(sesion, objetos=[caja], cantidad=3, distancia="5 mm", unir=True)        # encimadas: una sola pieza
    cuerpos = list(sesion.doc.estado_final.cuerpos.values())
    assert [c.id for c in cuerpos] == [caja]
    assert geo.volumen(cuerpos[0].forma) == pytest.approx(2000)
    op = _paso_viejo(sesion)
    assert len(sesion.doc.estado_final.cuerpos) == 2 and len(_cuerpos_del(sesion, op)) == 1

    _llamar(sesion, "edit_feature", feature=op, params={"version_repetir": 4, "distancia": "20 mm"})
    cuerpos = list(sesion.doc.estado_final.cuerpos.values())                        # separadas: cada una su cuerpo
    assert [len(geo.solidos(c.forma)) for c in cuerpos] == [1, 1, 1]
    # copias que se tocan entre sí pero no al original: juntas entre ellas, aparte de él
    _llamar(sesion, "edit_feature", feature=op, params={"cantidad": 5, "distancia": "20 mm", "simetrico": False,
                                                        "cantidad2": 2, "distancia2": "5 mm", "suprimidas": "r_1_0_0_0"})
    volumenes = sorted(round(geo.volumen(c.forma)) for c in sesion.doc.estado_final.cuerpos.values())
    assert volumenes == [1000, 1500, 1500, 1500, 1500] and caja in sesion.doc.estado_final.cuerpos, volumenes


@pytest.mark.parametrize("patron_b", [False, True])
def test_b2554_invertir_en_trayectoria_no_suma_una_copia(activar, patron_b):
    from omnicad import api
    from omnicad.api.herramientas_modificar import _refs

    sesion = api.Sesion()
    cubo = _primitiva(sesion, ancho="4 mm", largo="4 mm", alto="4 mm")
    _llamar(sesion, "create_box", name="riel", length=100, width=4, height=2, x=0, y=40)
    riel = _refs(sesion, "|X and >Y and >Z", "arista", "riel")[0]
    base = {"objetos": [cubo], "patron": "trayectoria", "trayectoria_ref": riel, "cantidad": 3, "distancia": "20 mm"}
    if patron_b:
        base.update(patron="rectangular", cantidad=1, patron_b="trayectoria", cantidad_b=3, distancia_b="20 mm",
                    trayectoria_ref_b=riel)
    _patron(sesion, **base, **({"invertir_b": True} if patron_b else {"invertir": True}))
    op = sesion.doc.operaciones[-1].id
    assert len(_cuerpos_del(sesion, op)) == 2
    _paso_viejo(sesion)
    assert len(_cuerpos_del(sesion, op)) == 3


@pytest.mark.parametrize("valor, copias", [("no", 2), ("false", 2), ("sí", 2), (False, 2)])
def test_b2554_simetrico_escrito_no_es_no(activar, valor, copias):
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    _patron(sesion, objetos=[caja], cantidad=3, distancia="20 mm", simetrico=valor)
    xs = sorted(round(geo.caja_envolvente(c.forma)[0][0]) for c in sesion.doc.estado_final.cuerpos.values())
    assert xs == ([-20, 0, 20] if valor == "sí" else [0, 20, 40])


def test_b2554_una_casilla_que_no_se_entiende_se_rechaza(activar):
    from omnicad import api

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    r = _falla(sesion, "run_operation", type=TIPO, params={"objetos": [caja], "simetrico": "quizás"})
    assert "sí o no" in str(r)


def test_b2555_el_aviso_de_previa_no_queda_en_el_paso(activar):
    from omnicad import api

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    r = _patron(sesion, objetos=[caja], cantidad=201, distancia="20 mm")
    assert "previa" not in str(r), r


@pytest.mark.parametrize("distancia", ["0.0001 mm", "0.0004 mm"])
def test_b2555_un_paso_diminuto_avisa(activar, distancia):
    from omnicad import api

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    r = api.llamar(sesion, "run_operation", {"type": TIPO, "params": {"objetos": [caja], "cantidad": 3, "distancia": distancia}})
    print(r)
    assert "descartaron" in str(r) or "0,001" in str(r), r


def test_b2577_enter_en_la_caja_del_anillo_acepta_sin_errores(ventana, caplog, monkeypatch):
    """Enter en una caja de valor aplica y acepta en toda la app (B-468); el error interno de la auditoría era del arnés,
    que le pedía la previa a la tarjeta ya cerrada."""
    import sys

    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from omnicad import api
    from omnicad.ui.comando import hit_desde_ref, hits_cuerpos
    from omnicad.ui.comandos import CATALOGO
    from omnicad.ui.manipuladores import CajaValor

    errores = []
    monkeypatch.setattr(sys, "excepthook", lambda *e: errores.append(e))
    caja = _primitiva(api.Sesion(ventana.doc), x="30 mm")
    panel = ventana.ejecutar_comando(CATALOGO[TIPO]())
    QApplication.processEvents()
    panel.set_valor("objetos", hits_cuerpos(caja, panel.ctx.estado))
    panel.set_valor("patron", "circular")
    panel.set_valor("referencia", [hit_desde_ref({"tipo": "eje", "id": "Z"}, panel.ctx.estado)])
    panel.set_valor("angulo", "40 deg")
    ventana.visor.encuadrar()
    QTest.qWait(600)
    _esperar_previa(panel)
    QTest.qWait(600)
    g = panel.manipuladores                  # la caja del anillo aparece al agarrarlo
    anillo = next(m for m in g.manips if "Anillo" in type(m).__name__)
    p = QPointF(*map(float, g.pantalla([anillo.asa(g)])[0][0]))
    for tipo, q, boton, botones in ((QEvent.MouseButtonPress, p, Qt.LeftButton, Qt.LeftButton),
                                    (QEvent.MouseMove, p + QPointF(30, 20), Qt.NoButton, Qt.LeftButton),
                                    (QEvent.MouseButtonRelease, p + QPointF(30, 20), Qt.LeftButton, Qt.NoButton)):
        QApplication.sendEvent(ventana.visor, QMouseEvent(tipo, q, ventana.visor.mapToGlobal(q), boton, botones, Qt.NoModifier))
        QTest.qWait(100)
    _esperar_previa(panel)
    QTest.qWait(600)
    q = QPointF(*map(float, g.pantalla([anillo.asa(g)])[0][0]))
    QApplication.sendEvent(ventana.visor, QMouseEvent(QEvent.MouseMove, q, ventana.visor.mapToGlobal(q), Qt.NoButton, Qt.NoButton, Qt.NoModifier))
    QTest.qWait(600)
    angulo = next(c for c in ventana.visor.findChildren(CajaValor) if c.isVisible() and "deg" in c.text())
    angulo.setFocus()
    angulo.selectAll()
    QTest.keyClicks(angulo, "72")
    QTest.keyClick(angulo, Qt.Key_Return)
    QTest.qWait(600)
    assert str(ventana.doc.operaciones[-1].p["angulo"]).startswith("72") and len(ventana.doc.estado_final.cuerpos) == 3
    assert not errores and not [r for r in caplog.records if r.levelname == "ERROR"], (errores, caplog.text)


@pytest.mark.parametrize("cantidad, distancia", [(6, "8 mm"), (6, "3 mm"), (9, "12 mm")])
def test_p681_repetir_un_corte_en_una_sola_pasada_da_lo_mismo(activar, cantidad, distancia):
    """Agujeros separados, pisados (de a uno) y algunos fuera de la pieza: igual que el paso de antes, corte por corte."""
    from omnicad import api
    from omnicad.nucleo import geometria as geo

    sesion = api.Sesion()
    placa = _primitiva(sesion, ancho="80 mm", largo="20 mm", alto="5 mm")
    _llamar(sesion, "create_hole", face=">Z", points=[[5.0, 10.0, 5.0]], diameter="4 mm", through_all=True)
    h = sesion.doc.operaciones[-1]
    r = _patron(sesion, objetos=[{"tipo": "operacion", "id": h.id, "nombre": h.nombre}], cantidad=cantidad, distancia=distancia)

    def medir():
        forma = sesion.doc.estado_final.cuerpos[placa].forma
        return geo.volumen(forma), len(geo.caras(forma)), geo.es_valida(forma)

    ahora = medir()
    _paso_viejo(sesion)
    antes = medir()
    assert ahora[0] == pytest.approx(antes[0]) and ahora[1:] == antes[1:] and ahora[2]
    assert ("sin pieza" in str(r)) is (cantidad == 9), r


def test_p681_muchos_agujeros_son_rapidos(activar):
    import time

    from omnicad import api

    sesion = api.Sesion()
    _llamar(sesion, "create_cylinder", radius=60, height=6)
    _llamar(sesion, "create_hole", face=">Z", points=[[50.0, 0.0, 6.0]], diameter="4 mm", through_all=True)
    h = sesion.doc.operaciones[-1]
    t = time.time()
    _patron(sesion, objetos=[{"tipo": "operacion", "id": h.id, "nombre": h.nombre}], patron="circular", cantidad=48,
            modo="extension", angulo="360 deg", referencia={"tipo": "eje", "id": "Z"})
    assert time.time() - t < 3          # eran 6,6 s


def test_p683_los_errores_se_entienden(activar):
    from omnicad import api

    sesion = api.Sesion()
    caja = _primitiva(sesion)
    r = _falla(sesion, "run_operation", type=TIPO, params={"objetos": [caja], "distancia": "1e9 mm"})
    assert "demasiado grande" in str(r), r


def test_p683_la_guia_sin_objetos_entra_en_un_renglon(ventana):
    from PySide6.QtTest import QTest

    from omnicad.ui.comandos import CATALOGO

    panel = ventana.ejecutar_comando(CATALOGO[TIPO]())
    panel.aceptar()
    QTest.qWait(200)
    assert panel.mensaje.text() == "Elegí: Objetos"


def test_p700_el_paso_elegido_se_llama_por_su_nombre_y_el_anillo_no_cae_en_cero(ventana):
    from omnicad import api
    from omnicad.ui.comando import hit_desde_ref
    from omnicad.ui.comandos import CATALOGO

    sesion = api.Sesion(ventana.doc)
    caja = _primitiva(sesion)
    paso = ventana.doc.operaciones[-1]
    panel = ventana.ejecutar_comando(CATALOGO[TIPO]())
    panel.set_valor("objetos", [hit_desde_ref({"tipo": "operacion", "id": paso.id}, panel.ctx.estado)])
    assert paso.nombre in panel.filas_sel["objetos"].boton.text() and caja
    angulo = next(c for c in P._CAMPOS if c[0] == "angulo")[3]["asa"]
    assert angulo.minimo == 1


def test_p704_herramienta_para_agentes(activar):
    from omnicad import api

    sesion = api.Sesion()
    caja = _primitiva(sesion, x="20 mm")
    _llamar(sesion, "plugin_patrones_pro__pattern", objects=[caja], count=3, count2=2)
    assert len(sesion.doc.estado_final.cuerpos) == 6
    _llamar(sesion, "undo")
    nombre = sesion.doc.estado_final.cuerpos[caja].nombre
    _llamar(sesion, "plugin_patrones_pro__pattern", objects=[nombre], pattern="circular", count=4, reference="Z",
            total_distance=True)
    assert len(sesion.doc.estado_final.cuerpos) == 4
    r = _falla(sesion, "plugin_patrones_pro__pattern", objects=[caja], pattern="circular")
    assert "eje" in str(r), r


def test_p682_la_flecha_salta_de_a_un_milimetro():
    _donde, mover = P._asa_distancia("cantidad", "distancia", lambda _v: (1, 0, 0))
    valores = {"patron": "rectangular", "cantidad": 3, "distancia": "20 mm", "_mm_por_pixel": 0.3}
    assert mover(87.53, valores)["distancia"] == round(mover(87.53, valores)["distancia"])
    cerca = mover(87.53, {**valores, "_mm_por_pixel": 0.01})["distancia"]
    assert cerca == round(cerca, 1)
    assert mover(-1000, valores)["distancia"] == 1.0


# ------------------------------------------------- P-684: la cantidad acepta parámetros y cuentas
def test_cantidad_con_cuenta_sigue_al_parametro(activar, tmp_path):
    from omnicad import api
    sesion = api.Sesion()
    base = _primitiva(sesion)
    _llamar(sesion, "create_parameter", name="n", expression="3", kind="scalar")
    _llamar(sesion, "plugin_patrones_pro__pattern", objects=[base], count="n", count2="1+1", reference="X")
    paso = sesion.doc.operaciones[-1]
    assert paso.p["cantidad"] == "n" and len(_cuerpos_del(sesion, paso.id)) == 5
    _llamar(sesion, "set_parameter", name="n", expression="4")
    assert len(_cuerpos_del(sesion, paso.id)) == 7
    sesion.doc.renombrar_parametro("n", "filas")
    assert sesion.doc.operaciones[-1].p["cantidad"] == "filas"
    ruta = str(tmp_path / "c.omnicad")
    _llamar(sesion, "save_document", path=ruta)
    otra = api.Sesion()
    _llamar(otra, "open_document", path=ruta)
    assert otra.doc.operaciones[-1].p["cantidad"] == "filas" and len(otra.doc.estado_final.cuerpos) == 8


def test_cantidad_infinita_no_es_un_error_inesperado(activar):
    from omnicad import api
    sesion = api.Sesion()
    base = _primitiva(sesion)
    for mala in (float("inf"), float("nan")):
        r = api.llamar(sesion, "run_operation", {"type": TIPO, "params": {"patron": "rectangular", "en": "espacio",
                                                                         "objetos": [base], "cantidad": mala}})
        assert not r["ok"] and "no es un número válido" in r["mensaje"], r


@pytest.mark.parametrize("cantidad", ["5/2", "0", "2-3", "nada", "2.5"])
def test_cantidad_que_no_sirve_avisa_en_un_renglon(activar, cantidad):
    from omnicad import api
    sesion = api.Sesion()
    base = _primitiva(sesion)
    r = _falla(sesion, "plugin_patrones_pro__pattern", objects=[base], count=cantidad, reference="X")
    mensaje = r["mensaje"]
    assert "cantidad" in mensaje.lower() or "nada" in mensaje, mensaje
    assert len(mensaje.split(": ")[-1]) <= 45, mensaje


def test_la_tarjeta_acepta_la_cuenta_en_cantidad(activar, tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from omnicad import sdk
    from omnicad.timeline.documento import Documento
    from omnicad.ui.comandos import CATALOGO
    from omnicad.ui.comandos.plugins import crear_comando
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal

    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(Documento(), prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1100, 750)
    v.show()
    clase = crear_comando(TIPO, sdk.COMANDOS_VISUALES[TIPO])
    antes = CATALOGO.get(TIPO)
    CATALOGO[TIPO] = clase
    try:
        from omnicad.api import llamar
        from omnicad.api.sesion import Sesion
        sesion = Sesion(v.doc)
        assert llamar(sesion, "create_box", {"length": 10, "width": 10, "height": 10})["ok"]
        assert llamar(sesion, "create_parameter", {"name": "n", "expression": "3", "kind": "scalar"})["ok"]
        cuerpo = next(iter(v.doc.estado_final.cuerpos))

        def teclear(panel, texto):
            caja = panel.widgets["cantidad"]
            caja.setFocus()
            caja.selectAll()
            QTest.keyClicks(caja.lineEdit(), texto)
            app.processEvents()
            panel._calcular_previa_ahora()
            return caja

        panel = v.ejecutar_comando(clase())
        app.processEvents()
        panel.set_valor("objetos", [{"ref": {"tipo": "cuerpo", "cuerpo": cuerpo}}])
        caja = teclear(panel, "n/2")
        assert not panel.boton_ok.isEnabled() and "número entero" in caja.toolTip(), caja.toolTip()
        caja = teclear(panel, "n*2")
        assert panel.boton_ok.isEnabled(), panel.mensaje.text()
        assert caja.text() == "n*2" and panel.valores["cantidad"] == "n*2"
        caja.stepBy(1)                                   # las flechas siguen desde lo que da la cuenta
        assert panel.valores["cantidad"] == 7 and caja.text() == "7"
        teclear(panel, "n*2")
        QTest.keyClick(caja, Qt.Key_Tab)
        for _ in range(200):                             # la previa puede venir del proceso aparte
            if v.panel is None:
                break
            if panel.boton_ok.isEnabled():
                panel.aceptar()
            QTest.qWait(100)
        assert v.panel is None, panel.mensaje.text()
        paso = v.doc.operaciones[-1]
        assert paso.p["cantidad"] == "n*2" and len([c for c in v.doc.estado_final.cuerpos.values()]) == 6
        v.editar_operacion(paso.id)                      # al editar se ve la cuenta, no el número
        app.processEvents()
        assert v.panel.widgets["cantidad"].text() == "n*2" and v.panel.boton_ok.isEnabled(), v.panel.mensaje.text()
    finally:
        if antes is None:
            CATALOGO.pop(TIPO, None)
        else:
            CATALOGO[TIPO] = antes
        v.doc.modificado = False
        v.close()

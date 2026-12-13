"""P-396: el protocolo de motor externo y el ejemplo 11_ (la misma tarjeta con el motor en Python y en Rust).

Siempre corre `python/motor.py` de verdad (con un lanzador falso en lugar del aislamiento). Los dos .omplugin de punta a
punta piden: el de Rust, `cargo build --release` en su carpeta; el de Python, las tres variables OMNICAD_PYTHON_*."""
import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace as N

import pytest
from OCP.BRep import BRep_Builder
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.BRepTools import BRepTools
from OCP.gp import gp_Pnt
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_FACE
from OCP.TopoDS import TopoDS_Iterator, TopoDS_Shape

from omnicad import api, sdk, sdk_motor
from omnicad import sdk_ejecutor_nativo as ejecutor
from omnicad import sdk_gestor_nativo as gestor
from omnicad import sdk_paquetes_nativos as paquetes
from omnicad.api.herramientas_boceto import boceto_activo, seleccionar_perfiles
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import malla as ml
from omnicad.nucleo import referencias as refs
from omnicad.sdk_puertos_nativos import preparar_archivos, validar_puertos
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OPERACIONES_CUERPO, TIPOS_OPERACION, OpExtrusion, OpPrimitiva
from test_sdk_ejemplos import activar  # noqa: F401 (fixture: instala y activa ejemplos)

EJEMPLO = Path(__file__).resolve().parents[2] / "clon" / "tests" / "plugins_prueba" / "11_motor_externo"
INICIAR = ejecutor.iniciar_tarea      # el de verdad, antes de que la fixture ponga el falso
EXE = EJEMPLO / "rust" / "target" / "release" / ("motor_torsion" + (".exe" if os.name == "nt" else ""))
TIPO = "plugin_torsion__extrusion_v1"


def _manifiesto(permisos=("motores", "datos", "mallas", "aplicar_resultados")):
    return {"permissions": list(permisos),
            "tasks": {"calcular": {"engine": "motor", "inputs": {"pedido": {"format": "json", "source": "file"}},
                                   "outputs": {"resultado": {"format": "stl", "label": "Sólido"}}}}}


class _Falsa:
    """Lo que `OperacionMotor` usa de una `Ejecucion`: corre motor.py sin aislamiento, con la misma carpeta de salida."""

    def __init__(self, trabajo, entradas):
        (trabajo / "salida").mkdir(parents=True)
        entradas["pedido"](trabajo / "pedido.json")
        self.pedido = json.loads((trabajo / "pedido.json").read_text(encoding="utf-8"))
        self.carpeta = trabajo
        hecho = subprocess.run([sys.executable, str(EJEMPLO / "python/motor.py"), "calcular",
                                str(trabajo / "pedido.json"), str(trabajo / "salida/resultado.stl")],
                               capture_output=True, text=True, encoding="utf-8", timeout=60,
                               env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        self.salida_motor = hecho.stdout + hecho.stderr
        self.estado = "terminado" if hecho.returncode == 0 else "fallido"
        self.mensaje = f"El motor terminó con código {hecho.returncode}"
        self.descartada = False

    def esperar(self, timeout=None):
        return self.estado

    def cancelar(self):
        pass

    def descartar(self):
        self.descartada = True


@pytest.fixture
def falso(activar, monkeypatch, tmp_path):  # noqa: F811
    """La tarjeta del ejemplo activada y el motor de Python corriendo sin instalar el .omplugin."""
    activar("11_motor_externo/tarjeta")
    corridas = []
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor_torsion": {"manifest": _manifiesto()}})

    def iniciar(nombre, tarea, entradas=None, **_):
        assert (nombre, tarea) == ("motor_torsion", "calcular")
        assert set(entradas) == {"pedido"}      # sin puertos brep o step en la tarea, todo como antes
        corridas.append(_Falsa(tmp_path / f"trabajo{len(corridas)}", entradas))
        return corridas[-1]

    monkeypatch.setattr(ejecutor, "iniciar_tarea", iniciar)
    return corridas


def _perfil():
    """Rectángulo 40 × 30 con un agujero de radio 5: la sesión y la referencia de su perfil."""
    sesion = api.Sesion()
    for nombre, args in (("create_sketch", {"plane": "XY", "name": "Perfil"}),
                         ("draw_rectangle", {"x1": 0, "y1": 0, "x2": 40, "y2": 30}),
                         ("draw_circle", {"center_x": 20, "center_y": 15, "radius": 5})):
        r = api.llamar(sesion, nombre, args)
        assert r["ok"], r
    op = sesion.paso("Perfil")
    soporte, boceto = boceto_activo(sesion, op.id)
    anillo = max(seleccionar_perfiles(boceto, soporte, "all"), key=lambda x: len(x.firma))
    return sesion, {"tipo": "perfil", "boceto": op.id, **OpExtrusion.referencia_perfil(anillo)}


def _torcer(sesion, **params):
    return api.llamar(sesion, "run_operation", {"type": TIPO, "params": params})


def _cuerpo(sesion):
    return next(iter(sesion.doc.estado_final.cuerpos.values()))


def test_run_operation_recibe_el_perfil_en_forma_corta(falso):
    sesion, _ = _perfil()
    r = _torcer(sesion, caras=[{"sketch": "Perfil", "profile": 0}], altura="10 mm", giro="0 deg")
    assert r["ok"], r
    assert falso[0].pedido["valores"]["caras"][0]["tipo"] == "perfil"


def _sesion_con_cara(lado=20):
    """Una caja: su cara de arriba es la selección (tipo «cara_plana»)."""
    sesion = api.Sesion()
    sesion.doc.agregar(OpPrimitiva(sesion.doc.nuevo_id(), forma="caja", ancho=str(lado), largo=str(lado), alto="5"))
    cuerpo = _cuerpo(sesion)
    arriba = next(c for c in refs.subformas(cuerpo.forma, "cara")
                  if geo.centro_masa(c, superficie=True)[2] == pytest.approx(5))
    return sesion, refs.referencia(cuerpo.id, arriba, cuerpo.forma)


def test_sin_giro_es_una_extrusion_exacta_y_con_giro_no(falso):
    sesion, cara = _sesion_con_cara()
    respuesta = _torcer(sesion, caras=[cara], altura="10 mm", giro="0 deg")
    assert respuesta["ok"], respuesta
    nuevos = [c for c in sesion.doc.estado_final.cuerpos.values() if c.tipo == "malla"]
    assert len(nuevos) == 1 and abs(nuevos[0].forma.volumen()) == pytest.approx(20 * 20 * 10, rel=1e-5)
    assert falso[0].descartada
    pedido = falso[0].pedido
    assert pedido["protocolo"] == 1 and pedido["operacion"] == TIPO
    assert pedido["valores"]["altura"] == 10 and pedido["valores"]["giro"] == 0
    cara_pedida = pedido["valores"]["caras"][0]
    assert cara_pedida["plano"]["normal"] == pytest.approx([0, 0, 1])
    assert cara_pedida["vertices"] and cara_pedida["triangulos"]

    paso = sesion.doc.operaciones[-1]
    respuesta = api.llamar(sesion, "edit_feature", {"feature": paso.id, "params": {"giro": "90 deg"}})
    assert respuesta["ok"], respuesta
    torcida = next(c for c in sesion.doc.estado_final.cuerpos.values() if c.tipo == "malla")
    assert abs(torcida.forma.volumen()) == pytest.approx(4000, rel=0.02)
    assert torcida.forma.vertices[:, 2].max() == pytest.approx(15)    # la cara está en z = 5
    assert falso[-1].pedido["valores"]["giro"] == 90


def test_perfil_de_boceto_con_agujero(falso):
    sesion, perfil = _perfil()
    respuesta = _torcer(sesion, caras=[perfil], altura="10", giro="0")
    assert respuesta["ok"], respuesta
    malla = next(c for c in sesion.doc.estado_final.cuerpos.values() if c.tipo == "malla").forma
    assert abs(malla.volumen()) == pytest.approx((40 * 30 - math.pi * 25) * 10, rel=2e-3)
    assert falso[0].pedido["valores"]["caras"][0]["tipo"] == "perfil"


def test_el_paso_depende_del_cuerpo_elegido(falso):
    sesion, cara = _sesion_con_cara()
    base = sesion.doc.operaciones[-1].id
    assert _torcer(sesion, caras=[cara], altura="2", giro="10")["ok"]
    assert base in {d.split(".")[0] for d in sesion.doc.operaciones[-1].dependencias()}


@pytest.mark.parametrize("params,texto", [({"altura": "0", "giro": "10"}, "altura"),
                                          ({"altura": "5", "giro": "10", "caras": []}, "")])
def test_el_error_del_motor_llega_al_paso_y_no_cambia_nada(falso, params, texto):
    sesion, cara = _sesion_con_cara()
    antes = len(sesion.doc.operaciones)
    respuesta = _torcer(sesion, **({"caras": [cara]} | params))
    assert respuesta["error_kind"] == "OPERATION_FAILED" and texto in respuesta["mensaje"].lower(), respuesta
    assert len(sesion.doc.operaciones) == antes
    assert all(c.descartada for c in falso)


def test_sin_permiso_o_sin_instalar_el_motor_no_corre(falso, monkeypatch):
    sesion, cara = _sesion_con_cara()
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor_torsion": {"manifest": _manifiesto(("motores",))}})
    respuesta = _torcer(sesion, caras=[cara], altura="5", giro="10")
    assert not respuesta["ok"] and "permiso" in respuesta["mensaje"] and not falso
    monkeypatch.setattr(ejecutor, "iniciar_tarea", INICIAR)
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    monkeypatch.setattr(gestor, "instalados", dict)
    respuesta = _torcer(sesion, caras=[cara], altura="5", giro="10")
    assert not respuesta["ok"] and "no está instalado" in respuesta["mensaje"], respuesta


def test_motor_mal_declarado():
    with pytest.raises(TypeError, match="MOTOR"):
        type("Mala", (sdk.OperacionMotor,), {"MOTOR": "motor"})


def test_con_ventana_ni_la_previa_ni_el_calculo_se_hacen_en_su_hilo(falso):
    """Previa: la manda `_previa_pesada` al trabajador. Aceptar y recalcular: `_tarda_por_si` pide el proceso aparte."""
    from omnicad.ui.comando import PREVIA_APARTE, PanelComando

    op = sdk_motor.OperacionMotor.__subclasses__()[-1]("op9", caras=[], altura="5", giro="0")
    panel = N(ctx=N(doc=N(motor="opencascade")))
    assert PanelComando._previa_pesada(panel, op) == PREVIA_APARTE
    assert not Documento()._tarda_por_si([op])                      # sin ventana (CLI, MCP) se calcula ahí mismo
    doc = Documento()
    doc.al_esperar = lambda: None
    assert doc._tarda_por_si([op]) and not doc._tarda_por_si([OpPrimitiva("op1")])


def test_la_previa_aproximada_se_lo_avisa_al_motor_y_aceptar_no(falso, monkeypatch):
    """P-440: «previa» viaja solo en la vista previa de una clase que la admite; Aceptar y reconstruir piden lo exacto."""
    sesion, cara = _sesion_con_cara()
    clase = TIPOS_OPERACION[TIPO]
    op = clase(sesion.doc.nuevo_id(), caras=[cara], altura="10", giro="0")
    monkeypatch.setattr(clase, "PREVIA_APROXIMADA", True)
    sesion.doc.previsualizar(op, en_vivo=True, aproximada=True)
    assert len(falso) == 1 and falso[-1].pedido["previa"] is True
    sesion.doc.previsualizar(op, en_vivo=True)                        # sin pedir la aproximada
    assert len(falso) == 2 and "previa" not in falso[-1].pedido
    monkeypatch.setattr(clase, "PREVIA_APROXIMADA", False)            # una clase que no la admite
    op.p["altura"] = "11"                                             # otro valor: la previa exacta anterior no se reusa
    sesion.doc.previsualizar(op, en_vivo=True, aproximada=True)
    assert len(falso) == 3 and "previa" not in falso[-1].pedido
    assert _torcer(sesion, caras=[cara], altura="10 mm", giro="0 deg")["ok"]
    assert len(falso) == 4 and "previa" not in falso[-1].pedido


# --- P-439: Nuevo / Unir / Cortar / Intersecar -------------------------------------------------------------------
class _Bloque(sdk.OperacionMotor):
    TIPO, ETIQUETA = "plugin_prueba__bloque", "Bloque"
    PARAMS = {"operacion": "nuevo", "objetivos": []}
    MOTOR = ("motor_torsion", "calcular")


_CAMPOS_BLOQUE = (("operacion", "Operación", "opciones", {"opciones": dict(OPERACIONES_CUERPO)}),
                  ("objetivos", "Cuerpos", "cuerpos",
                   {"opcional": True, "visible_si": {"operacion": ("unir", "cortar", "intersecar")}}))


@pytest.fixture
def bloque(monkeypatch, tmp_path):
    """Un motor que devuelve un bloque de 100 × 100 desde z = 3 hasta z = 8, en el formato que pida la prueba."""
    pedidos, formato = [], ["brep"]
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, _Bloque.TIPO, (_Bloque, _CAMPOS_BLOQUE, "extruir", "Bloque"))
    monkeypatch.setitem(TIPOS_OPERACION, _Bloque.TIPO, _Bloque)

    def iniciar(nombre, tarea, entradas=None, **_):
        trabajo = tmp_path / f"trabajo{len(pedidos)}"
        (trabajo / "salida").mkdir(parents=True)
        entradas["pedido"](trabajo / "pedido.json")
        pedidos.append(json.loads((trabajo / "pedido.json").read_text(encoding="utf-8")))
        salida = trabajo / "salida" / f"resultado.{formato[0]}"
        caja = BRepPrimAPI_MakeBox(gp_Pnt(-50, -50, 3), gp_Pnt(50, 50, 8)).Shape()
        if formato[0] == "brep":
            assert BRepTools.Write_s(caja, str(salida))
        else:
            vertices, caras = geo.triangulos_indexados(caja, 0.1)
            ml.escribir_stl(ml.Malla(vertices, caras), salida)
        return N(carpeta=trabajo, salida_motor="", mensaje="", esperar=lambda: "terminado",
                 cancelar=lambda: None, descartar=lambda: None)

    def instalados():
        manifiesto = _manifiesto()
        manifiesto["tasks"]["calcular"]["outputs"]["resultado"]["format"] = formato[0]
        return {"motor_torsion": {"manifest": manifiesto}}

    monkeypatch.setattr(gestor, "instalados", instalados)
    monkeypatch.setattr(ejecutor, "iniciar_tarea", iniciar)
    return N(pedidos=pedidos, formato=formato)


def _bloque(sesion, **params):
    return api.llamar(sesion, "run_operation", {"type": _Bloque.TIPO, "params": params})


@pytest.mark.parametrize("operacion,volumen", [("cortar", 1200), ("unir", 51200), ("intersecar", 800)])
def test_la_booleana_con_el_solido_del_motor(bloque, operacion, volumen):
    sesion, _cara = _sesion_con_cara()          # caja de 20 × 20 × 5
    base = sesion.doc.operaciones[-1].id
    respuesta = _bloque(sesion, operacion=operacion)
    assert respuesta["ok"], respuesta
    cuerpos = list(sesion.doc.estado_final.cuerpos.values())
    assert len(cuerpos) == 1 and geo.es_valida(cuerpos[0].forma)
    assert geo.volumen_exacto(cuerpos[0].forma) == pytest.approx(volumen, rel=1e-6)
    assert base in sesion.doc.operaciones[-1].dependencias()          # automático: depende del que tocó
    assert bloque.pedidos[-1]["valores"] == {}                        # la booleana es de OmniCAD, no del motor


def test_la_booleana_con_cuerpos_elegidos(bloque):
    sesion, _cara = _sesion_con_cara()
    cuerpo = _cuerpo(sesion).id
    sesion.doc.agregar(OpPrimitiva(sesion.doc.nuevo_id(), forma="caja", ancho="6", largo="6", alto="6"))
    respuesta = _bloque(sesion, operacion="cortar", objetivos=[cuerpo])
    assert respuesta["ok"], respuesta
    volumenes = sorted(geo.volumen_exacto(c.forma) for c in sesion.doc.estado_final.cuerpos.values())
    assert volumenes == pytest.approx([216, 1200])                    # el no elegido queda entero


@pytest.mark.parametrize("formato,operacion,texto", [("stl", "cortar", "BREP"), ("brep", "restar", "restar")])
def test_la_booleana_que_no_se_puede_hacer_no_cambia_nada(bloque, formato, operacion, texto):
    sesion, _cara = _sesion_con_cara()
    bloque.formato[0] = formato
    antes = len(sesion.doc.operaciones)
    respuesta = _bloque(sesion, operacion=operacion)
    assert respuesta["error_kind"] == "OPERATION_FAILED" and texto in respuesta["mensaje"], respuesta
    assert len(sesion.doc.operaciones) == antes
    assert not bloque.pedidos          # se sabe antes: el motor ni arranca


def test_un_campo_operacion_propio_del_plugin_sigue_yendo_al_motor():
    propio = [("operacion", "opciones", {"opciones": {"liso": "Liso", "rugoso": "Rugoso"}})]
    fusion = [("operacion", "opciones", {"opciones": dict(OPERACIONES_CUERPO)})]
    assert not _Bloque("op1")._booleana(propio) and _Bloque("op1")._booleana(fusion)


# --- los dos .omplugin, instalados y aislados de verdad ------------------------------------------------------------
def _real(monkeypatch, tmp_path, paquete):
    if sys.platform == "linux":      # conftest finge win-amd64
        monkeypatch.setattr(paquetes, "plataforma_actual", lambda: "linux-x64")
    if not gestor.disponible():
        pytest.skip("Sin controles nativos disponibles")
    monkeypatch.setattr(gestor, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setattr(ejecutor, "carpeta_trabajos", lambda: tmp_path / "trabajos")
    assert gestor.instalar(paquete)["id"] == "motor_torsion"
    gestor.conceder("motor_torsion")


def _torsion_real(sesion_y_cara):
    sesion, cara = sesion_y_cara
    inicio = time.perf_counter()
    respuesta = _torcer(sesion, caras=[cara], altura="10 mm", giro="90 deg")
    assert respuesta["ok"], respuesta
    ms = (time.perf_counter() - inicio) * 1000
    torcida = next(c for c in sesion.doc.estado_final.cuerpos.values() if c.tipo == "malla")
    assert abs(torcida.forma.volumen()) == pytest.approx(4000, rel=0.02)
    print(f"\nmotor aislado: {ms:.0f} ms")


def _empaquetar(*args):
    subprocess.run([sys.executable, str(EJEMPLO / "empaquetar.py"), *args], check=True, timeout=300)


@pytest.mark.skipif(not EXE.is_file(), reason="Falta compilar el ejemplo: cargo build --release")
def test_rust_de_punta_a_punta(activar, monkeypatch, tmp_path):  # noqa: F811
    activar("11_motor_externo/tarjeta")
    paquete = tmp_path / "rust.omplugin"
    _empaquetar("rust", str(paquete))
    _real(monkeypatch, tmp_path, paquete)
    _torsion_real(_sesion_con_cara())


def test_python_de_punta_a_punta(activar, monkeypatch, tmp_path):  # noqa: F811
    runtime, licencia, version = (os.environ.get(f"OMNICAD_PYTHON_{x}") for x in ("RUNTIME", "LICENSE", "VERSION"))
    if not all((runtime, licencia, version)):
        pytest.skip("Falta runtime Python relocatable de prueba y su licencia/versión")
    activar("11_motor_externo/tarjeta")
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    clave = tmp_path / "clave.pem"
    clave.write_bytes(ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    paquete = tmp_path / "python.omplugin"
    _empaquetar("python", str(paquete), "--runtime", runtime, "--licencia", licencia, "--version", version,
                "--clave", str(clave), "--publicador", "Publicador de prueba")
    _real(monkeypatch, tmp_path, paquete)
    _torsion_real(_sesion_con_cara())


@pytest.mark.skipif(not EXE.is_file(), reason="Falta compilar el ejemplo: cargo build --release")
def test_con_ventana_el_motor_corre_en_el_proceso_aparte(activar, monkeypatch, tmp_path):  # noqa: F811
    """El documento de una ventana (con `al_esperar`) calcula en el trabajador, que carga la tarjeta y lanza el motor
    aislado; el proceso de la ventana no lo lanza nunca y sigue avisando mientras espera."""
    activar("11_motor_externo/tarjeta")
    datos = tmp_path / "local" / "OmniCAD"          # el trabajador no ve los monkeypatch: se instala donde él mira
    shutil.copytree(tmp_path / "plugins", datos / "plugins")
    shutil.copy(tmp_path / "plugins.json", datos / "plugins.json")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    paquete = tmp_path / "rust.omplugin"
    _empaquetar("rust", str(paquete))
    if not gestor.disponible():
        pytest.skip("Sin controles nativos disponibles")
    gestor.instalar(paquete)
    gestor.conceder("motor_torsion")
    monkeypatch.setattr(ejecutor, "iniciar_tarea", lambda *a, **k: pytest.fail("la ventana lanzó el motor ella misma"))
    sesion, cara = _sesion_con_cara()
    avisos = []
    sesion.doc.al_esperar = lambda segundos: avisos.append(segundos)
    respuesta = _torcer(sesion, caras=[cara], altura="10", giro="90")
    assert respuesta["ok"], respuesta
    torcida = next(c for c in sesion.doc.estado_final.cuerpos.values() if c.tipo == "malla")
    assert abs(torcida.forma.volumen()) == pytest.approx(4000, rel=0.02)
    assert avisos


# --- P-441: la geometría exacta de lo elegido, en puertos brep o step ---------------------------------------------
class _Exacta(sdk.OperacionMotor):
    TIPO, ETIQUETA = "plugin_prueba__exacta", "Exacta"
    PARAMS = {"caras": [], "guia": None}
    MOTOR = ("motor_torsion", "calcular")


_CAMPOS_EXACTA = (("caras", "Caras", "caras_planas"), ("guia", "Guía", "cuerpo", {"opcional": True}))


@pytest.fixture
def exacta(monkeypatch, tmp_path):
    """Un motor que declara puertos exactos. La carpeta la arma `preparar_archivos`, el de verdad."""
    manifiesto = _manifiesto(("motores", "datos", "mallas", "solidos", "aplicar_resultados"))
    tarea = manifiesto["tasks"]["calcular"]
    tarea["inputs"]["pedido"] |= {"label": "Pedido"}
    tarea["inputs"]["caras"] = {"format": "brep", "label": "Caras", "required": False}
    tarea["inputs"]["guia"] = {"format": "step", "label": "Guía", "required": False}
    tarea["command"] = ["calcular", "{pedido}", "{resultado}", "{caras}", "{guia}"]
    corridas = []
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, _Exacta.TIPO, (_Exacta, _CAMPOS_EXACTA, "extruir", "Exacta"))
    monkeypatch.setitem(TIPOS_OPERACION, _Exacta.TIPO, _Exacta)
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor_torsion": {"manifest": manifiesto}})

    def iniciar(nombre, tarea_id, entradas=None, **_):
        trabajo = tmp_path / f"trabajo{len(corridas)}"
        trabajo.mkdir()
        comando, salidas = preparar_archivos(trabajo, tarea, paquetes.EXTENSIONES, entradas, {})
        caja = BRepPrimAPI_MakeBox(1, 1, 1).Shape()
        assert BRepTools.Write_s(caja, str(salidas["resultado"].with_suffix(".stl")))
        vertices, caras = geo.triangulos_indexados(caja, 0.1)
        ml.escribir_stl(ml.Malla(vertices, caras), salidas["resultado"])
        corridas.append(N(trabajo=trabajo, comando=comando, claves=set(entradas),
                          pedido=json.loads((trabajo / "entrada" / "pedido.json").read_text(encoding="utf-8"))))
        return N(carpeta=trabajo, salida_motor="", mensaje="", esperar=lambda: "terminado",
                 cancelar=lambda: None, descartar=lambda: None)

    monkeypatch.setattr(ejecutor, "iniciar_tarea", iniciar)
    return N(corridas=corridas, tarea=tarea)


def _correr_exacta(sesion, **params):
    return api.llamar(sesion, "run_operation", {"type": _Exacta.TIPO, "params": params})


def _brep(ruta):
    forma = TopoDS_Shape()
    assert BRepTools.Read_s(forma, str(ruta), BRep_Builder())
    hijos, iterador = [], TopoDS_Iterator(forma)
    while iterador.More():
        hijos.append(iterador.Value())
        iterador.Next()
    return hijos


def _dos_caras():
    sesion, arriba = _sesion_con_cara()
    cuerpo = _cuerpo(sesion)
    lado = next(c for c in refs.subformas(cuerpo.forma, "cara")
                if geo.centro_masa(c, superficie=True)[0] == pytest.approx(10))
    return sesion, [arriba, refs.referencia(cuerpo.id, lado, cuerpo.forma)]


def test_las_caras_exactas_van_en_el_orden_del_pedido(exacta):
    sesion, caras = _dos_caras()
    for orden in (caras, caras[::-1]):
        respuesta = _correr_exacta(sesion, caras=orden)
        assert respuesta["ok"], respuesta
        corrida = exacta.corridas[-1]
        hijos = _brep(corrida.trabajo / "entrada" / "caras.brep")
        assert [h.ShapeType() for h in hijos] == [TopAbs_FACE, TopAbs_FACE]
        for hijo, pedida in zip(hijos, corrida.pedido["valores"]["caras"], strict=True):
            assert geo.es_valida(hijo)
            assert geo.centro_masa(hijo, superficie=True) == pytest.approx(
                [sum(v[i] for v in pedida["vertices"]) / len(pedida["vertices"]) for i in range(3)], abs=1e-6)
        assert corrida.comando[-1].endswith("caras.brep")          # «guia» quedó vacío: su marcador no va
        assert corrida.claves == {"pedido", "caras"}


def test_un_cuerpo_va_por_step_y_una_malla_no(exacta):
    sesion, caras = _dos_caras()
    solido = _cuerpo(sesion).id
    assert _correr_exacta(sesion, caras=caras[:1], guia=solido)["ok"]
    lector = STEPControl_Reader()
    assert lector.ReadFile(str(exacta.corridas[-1].trabajo / "entrada" / "guia.step")) == IFSelect_RetDone
    lector.TransferRoots()
    assert geo.volumen_exacto(lector.OneShape()) == pytest.approx(20 * 20 * 5, rel=1e-6)

    malla = next(c.id for c in sesion.doc.estado_final.cuerpos.values() if c.tipo == "malla")
    respuesta = _correr_exacta(sesion, caras=caras[:1], guia=malla)
    assert respuesta["ok"], respuesta
    assert exacta.corridas[-1].claves == {"pedido", "caras"}        # opcional: sigue con los triángulos
    assert exacta.corridas[-1].pedido["valores"]["guia"]["triangulos"]

    exacta.tarea["inputs"]["guia"]["required"] = True
    corridas = len(exacta.corridas)
    respuesta = _correr_exacta(sesion, caras=caras[:1], guia=malla)
    assert respuesta["error_kind"] == "OPERATION_FAILED" and "geometría exacta" in respuesta["mensaje"], respuesta
    assert len(exacta.corridas) == corridas


def test_un_puerto_exacto_pide_el_permiso_solidos():
    tarea = {"inputs": {"caras": {"format": "brep", "label": "Caras"}},
             "outputs": {"resultado": {"format": "stl", "label": "Sólido"}}}
    formatos = {n: f["permiso"] for n, f in paquetes.REGISTRO_FORMATOS.items()}
    with pytest.raises(ValueError, match="Falta permiso"):
        validar_puertos(tarea, ["mallas"], formatos, 4)
    validar_puertos(tarea, ["mallas", "solidos"], formatos, 4)

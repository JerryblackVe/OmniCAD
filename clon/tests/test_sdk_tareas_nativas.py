"""P-268 etapa 3a: la geometría de un plugin nativo entra como copia y vuelve validada; aplicarla es UN paso que
guarda la geometría en la receta (el documento se abre sin el plugin) y pide «aplicar_resultados»."""
import importlib.util
import sys
from pathlib import Path

import pytest

from omnicad import api
from omnicad import sdk_ejecutor_nativo as ejecutor
from omnicad import sdk_gestor_nativo as gestor
from omnicad import sdk_tareas_nativas as tareas
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import malla as ml
from omnicad.timeline.documento import Documento


def _caja():
    sesion = api.Sesion()
    resultado = api.llamar(sesion, "create_box", {"length": 10, "width": 10, "height": 10})
    assert resultado["ok"], resultado
    return sesion


@pytest.fixture
def plugin(monkeypatch):
    """Un plugin instalado y autorizado; `permisos` y `autorizado` se cambian por prueba."""
    estado = {"permisos": ["motores", "solidos", "mallas", "aplicar_resultados"], "autorizado": True}
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor": {"manifest": {"permissions": estado["permisos"]}}})
    monkeypatch.setattr(gestor, "concedido", lambda nombre: estado["autorizado"] and nombre == "motor")
    return estado


@pytest.mark.parametrize("formato", ["step", "stl"])
def test_la_entrada_es_una_copia_que_se_lee_de_vuelta(tmp_path, formato):
    sesion = _caja()
    ruta = tmp_path / f"entrada.{formato}"
    tareas.escribir_entrada(list(sesion.doc.estado_final.cuerpos.values()), formato)(ruta)
    resultado = tareas.leer_resultado(ruta, formato)
    if formato == "step":
        assert geo.volumen(resultado) == pytest.approx(1000)
    else:
        assert resultado.volumen() == pytest.approx(1000) and len(resultado.caras) == 12
    with pytest.raises(ValueError, match="al menos un cuerpo"):
        tareas.escribir_entrada([], formato)


def test_aplicar_step_es_un_paso_que_se_deshace_y_se_abre_sin_plugin(tmp_path, plugin):
    sesion = _caja()
    ruta = tmp_path / "salida.step"
    tareas.escribir_entrada(list(sesion.doc.estado_final.cuerpos.values()), "step")(ruta)
    pasos = len(sesion.doc.operaciones)
    op = tareas.aplicar(sesion.doc, "motor", tareas.leer_resultado(ruta, "step"), "Resultado")
    cuerpos = sesion.doc.estado_final.cuerpos
    assert len(sesion.doc.operaciones) == pasos + 1 and len(cuerpos) == 2      # el original queda
    nuevo = next(c for c in cuerpos.values() if c.nombre == "Resultado")
    assert nuevo.tipo == "solido" and geo.volumen(nuevo.forma) == pytest.approx(1000)
    reabierto = Documento.desde_dict(sesion.doc.a_dict())                      # sin el plugin: la receta basta
    assert len(reabierto.estado_final.cuerpos) == 2 and reabierto.resultado(op.id).estado != "error"
    sesion.doc.deshacer()
    assert len(sesion.doc.operaciones) == pasos and len(sesion.doc.estado_final.cuerpos) == 1


def test_aplicar_stl_agrega_una_malla(tmp_path, plugin):
    sesion = _caja()
    malla = ml.Malla.desde_triangulos([[(0, 0, 0), (10, 0, 0), (0, 10, 0)]])
    tareas.aplicar(sesion.doc, "motor", malla, "Malla del motor")
    nuevo = next(c for c in sesion.doc.estado_final.cuerpos.values() if c.nombre == "Malla del motor")
    assert nuevo.tipo == "malla" and len(nuevo.forma.caras) == 1


def test_sin_aplicar_resultados_se_ve_pero_no_se_aplica(tmp_path, plugin):
    sesion = _caja()
    ruta = tmp_path / "salida.stl"
    tareas.escribir_entrada(list(sesion.doc.estado_final.cuerpos.values()), "stl")(ruta)
    plugin["permisos"] = ["motores", "mallas"]
    malla = tareas.leer_resultado(ruta, "stl")                  # se puede ver o exportar
    ml.escribir_stl(malla, tmp_path / "exportado.stl")
    assert ml.leer_stl(tmp_path / "exportado.stl").volumen() == pytest.approx(1000, rel=1e-4)
    with pytest.raises(PermissionError, match="ver o exportar"):
        tareas.aplicar(sesion.doc, "motor", malla, "Resultado")
    plugin["permisos"].append("aplicar_resultados")
    plugin["autorizado"] = False
    with pytest.raises(PermissionError, match="no está autorizado"):
        tareas.aplicar(sesion.doc, "motor", malla, "Resultado")
    with pytest.raises(PermissionError):
        tareas.aplicar(sesion.doc, "otro", malla, "Resultado")
    assert len(sesion.doc.estado_final.cuerpos) == 1


def _stl_ascii(ruta, puntos):
    ruta.write_text("solid x\nfacet normal 0 0 1\nouter loop\n" + "".join(f"vertex {x} {y} {z}\n" for x, y, z in puntos)
                    + "endloop\nendfacet\nendsolid x\n")
    return ruta


def test_rechaza_resultados_que_no_sirven(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="sin dejar resultado"):
        tareas.leer_resultado(tmp_path / "no_esta.stl", "stl")
    (tmp_path / "basura.stl").write_bytes(b"hola")
    with pytest.raises(ValueError, match="no se pudo leer"):
        tareas.leer_resultado(tmp_path / "basura.stl", "stl")
    (tmp_path / "basura.step").write_bytes(b"hola")
    with pytest.raises(ValueError, match="no se pudo leer"):
        tareas.leer_resultado(tmp_path / "basura.step", "step")
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCP.gp import gp_Pnt

    from omnicad.nucleo import intercambio
    intercambio.escribir_step(BRepBuilderAPI_MakeEdge(gp_Pnt(0, 0, 0), gp_Pnt(1, 0, 0)).Edge(), tmp_path / "linea.step")
    with pytest.raises(ValueError, match="con caras"):                    # solo una línea: sería un cuerpo invisible
        tareas.leer_resultado(tmp_path / "linea.step", "step")
    lejos = _stl_ascii(tmp_path / "lejos.stl", [(0, 0, 0), (2e6, 0, 0), (0, 1, 0)])
    with pytest.raises(ValueError, match="lejos del origen"):
        tareas.leer_resultado(lejos, "stl")
    no_finito = _stl_ascii(tmp_path / "nan.stl", [(0, 0, 0), ("nan", 0, 0), (0, 1, 0)])
    with pytest.raises(ValueError, match="no se pudo leer"):
        tareas.leer_resultado(no_finito, "stl")
    bueno = _stl_ascii(tmp_path / "bueno.stl", [(0, 0, 0), (1, 0, 0), (0, 1, 0)])
    monkeypatch.setitem(tareas.TOPE_RESULTADO, "stl", 10)
    with pytest.raises(ValueError, match="pesa más"):
        tareas.leer_resultado(bueno, "stl")
    monkeypatch.setattr(tareas, "TOPE_TRIANGULOS", 0)
    monkeypatch.setitem(tareas.TOPE_RESULTADO, "stl", 2**20)
    with pytest.raises(ValueError, match="triángulos"):
        tareas.leer_resultado(bueno, "stl")


_EJEMPLO = Path(__file__).resolve().parents[2] / "ejemplos" / "plugins" / "motor_nativo"


@pytest.mark.skipif(sys.platform != "win32", reason="Los motores nativos corren en Windows")
@pytest.mark.skipif(not (_EJEMPLO / "target" / "release" / "motor.exe").is_file(),
                    reason="Falta compilar el ejemplo: cargo build --release --offline en ejemplos/plugins/motor_nativo")
def test_de_punta_a_punta_con_el_ejemplo_rust(monkeypatch, tmp_path):
    from omnicad import sdk
    carpeta = tmp_path / "datos"
    for modulo in (sdk, gestor, ejecutor):
        monkeypatch.setattr(modulo, "carpeta_datos", lambda: carpeta)
    especificacion = importlib.util.spec_from_file_location("empaquetar", _EJEMPLO / "empaquetar.py")
    modulo = importlib.util.module_from_spec(especificacion)
    especificacion.loader.exec_module(modulo)
    gestor.instalar(modulo.empaquetar(tmp_path / "motor_nativo.omplugin"))
    gestor.conceder("motor_nativo")
    sesion = _caja()
    entrada = tareas.escribir_entrada(list(sesion.doc.estado_final.cuerpos.values()), "stl")
    ejecucion = ejecutor.iniciar_tarea("motor_nativo", "escalar", {"escala": 2.0}, entrada)
    assert ejecucion.esperar(60) == "terminado", ejecucion.salida_motor
    malla = tareas.leer_resultado(ejecucion.salida, "stl")
    ejecucion.descartar()
    # la caja va de (-5, -5, 0) a (5, 5, 10): escaló ×2 alrededor de su centro (0, 0, 5)
    assert sum(malla.caja(), ()) == pytest.approx((-10, -10, -5, 10, 10, 15))
    tareas.aplicar(sesion.doc, "motor_nativo", malla, "Escalada")
    assert len(sesion.doc.estado_final.cuerpos) == 2
    assert not any((carpeta / "trabajos").iterdir())

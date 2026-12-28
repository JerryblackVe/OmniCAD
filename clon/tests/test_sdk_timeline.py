"""Integración real del SDK con receta, API y reconstrucción sin ventana."""
import copy
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from omnicad import api, sdk
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias
from omnicad.timeline import operaciones
from omnicad.timeline.parametros import TablaParametros

TIPO = "plugin_prueba_timeline__caja_v1"
TIPO_CORTE = "plugin_prueba_timeline__corte_v1"
TIPO_HOJA = "plugin_prueba_timeline__hoja_v1"
TIPO_MARCO = "plugin_prueba_timeline__marco_v1"
CODIGO = '''from omnicad.sdk import Plugin
import numpy as np
from omnicad.timeline.operaciones import BocetoResuelto
from omnicad.restricciones import Boceto, resolver
from omnicad.nucleo.perfiles import detectar_boceto
from omnicad.timeline.operaciones import Operacion, aplicar_resultado
from omnicad.nucleo import geometria as geo

plugin = Plugin(2)

@plugin.operacion
class Caja(Operacion):
    """Crea una caja cúbica de prueba."""
    TIPO = "plugin_prueba_timeline__caja_v1"
    ETIQUETA = "Caja de prueba"
    ICONO = "C"
    PARAMS = {"lado": "10 mm"}
    EXPRESIONES = ("lado",)

    def ejecutar(self, estado, ctx):
        lado = ctx.evaluar(self.p["lado"])
        estado.nuevo_cuerpo(self.id, geo.caja(lado, lado, lado))

@plugin.operacion
class Corte(Operacion):
    """Corta una columna de 5×5 de un cuerpo ajeno."""
    TIPO = "plugin_prueba_timeline__corte_v1"
    ETIQUETA = "Corte de prueba"
    PARAMS = {"cuerpo": ""}

    def ejecutar(self, estado, ctx):
        aplicar_resultado(estado, ctx, self.id, geo.caja(5, 5, 40, (0, 0, -20)), "cortar", objetivo=self.p["cuerpo"])

@plugin.operacion
class Hoja(Operacion):
    """Un cilindro, un boceto de 6×6 sobre su cara curva y, con `cambio`, una booleana que cambia esa cara."""
    TIPO = "plugin_prueba_timeline__hoja_v1"
    ETIQUETA = "Hoja de prueba"
    PARAMS = {"cambio": "", "cuerpo": ""}

    def ejecutar(self, estado, ctx):
        from omnicad.nucleo import envolver, referencias
        from omnicad.timeline.operaciones import OpBoceto
        cuerpo = estado.cuerpos[self.p["cuerpo"] or estado.nuevo_cuerpo(self.id, geo.cilindro(10, 30))]
        cara = max(geo.caras(cuerpo.forma), key=geo.area)
        boceto = Boceto()
        boceto.agregar_rectangulo((-3, -3), (3, 3))
        OpBoceto(self.id, self.nombre, plano="cara", cara=referencias.referencia(cuerpo.id, cara, cuerpo.forma),
                 ancla=envolver.ancla_de_cara(cara, (10, 0, 15)), boceto=boceto).ejecutar(estado, ctx)
        if self.p["cambio"]:
            forma = geo.cilindro(12, 30) if self.p["cambio"] == "unir" else geo.caja(6, 6, 30, (-3, -3, 0))
            aplicar_resultado(estado, ctx, self.id, forma, self.p["cambio"], objetivo=cuerpo.id)

@plugin.operacion
class Marco(Operacion):
    """Deja un plano, un punto, un boceto y un componente, sin cuerpos."""
    TIPO = "plugin_prueba_timeline__marco_v1"
    ETIQUETA = "Marco de prueba"

    def ejecutar(self, estado, ctx):
        plano = geo.Plano("XY", 5)
        boceto = Boceto()
        boceto.agregar_rectangulo((0, 0), (10, 30))
        estado.planos[self.id] = plano
        estado.puntos[self.id] = ((1.0, 2.0, 3.0), "Punto")
        estado.bocetos[self.id] = BocetoResuelto(self.id, self.nombre, boceto, plano, detectar_boceto(boceto, plano),
                                                 resolver(boceto, {}))
        matriz = np.eye(4)
        matriz[0, 3] = 7
        estado.componentes["comp_marco"] = {"nombre": "Marco", "padre": "", "matriz": matriz, "fijo": False}
        estado.grupos_rigidos.append(["comp_marco"])
'''


@pytest.fixture
def plugin_timeline(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setenv("OMNICAD_PLUGINS", "prueba_timeline")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setenv("PYTHONPATH", str(tmp_path), prepend=os.pathsep)
    (tmp_path / "omnicad_prueba_timeline.py").write_text(CODIGO, encoding="utf-8")
    metadatos = tmp_path / "omnicad_prueba_timeline-1.0.dist-info"
    metadatos.mkdir()
    (metadatos / "METADATA").write_text("Name: omnicad-prueba-timeline\nVersion: 1.0\n", encoding="utf-8")
    (metadatos / "entry_points.txt").write_text(
        "[omnicad.plugins]\nprueba_timeline = omnicad_prueba_timeline:plugin\n", encoding="utf-8")
    from omnicad.api import registro
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    try:
        assert TIPO in operaciones.TIPOS_OPERACION
        yield tmp_path
    finally:
        operaciones.TIPOS_OPERACION.pop(TIPO, None)
        operaciones.TIPOS_OPERACION.pop(TIPO_CORTE, None)
        operaciones.TIPOS_OPERACION.pop(TIPO_MARCO, None)
        operaciones.TIPOS_OPERACION.pop(TIPO_HOJA, None)
        sys.modules.pop("omnicad_prueba_timeline", None)


def _llamar(sesion, nombre, **argumentos):
    respuesta = api.llamar(sesion, nombre, argumentos)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


def _volumen(sesion, esperado):
    cuerpos = list(sesion.doc.estado_final.cuerpos.values())
    assert len(cuerpos) == 1
    assert geo.es_valida(cuerpos[0].forma)
    assert geo.volumen(cuerpos[0].forma) == pytest.approx(esperado)


def test_timeline_plugin_crear_editar_deshacer_y_guardar(plugin_timeline):
    sesion = api.Sesion()
    assert TIPO in {t["type"] for t in _llamar(sesion, "list_operation_types")["types"]}
    info = _llamar(sesion, "describe_operation", type=TIPO)
    assert "lado" in info["expressions"]
    paso = _llamar(sesion, "run_operation", type=TIPO)["id"]
    _volumen(sesion, 1000)
    _llamar(sesion, "edit_feature", feature=paso, params={"lado": "20 mm"})
    _volumen(sesion, 8000)
    _llamar(sesion, "undo")
    _volumen(sesion, 1000)
    _llamar(sesion, "redo")
    _volumen(sesion, 8000)
    ruta = plugin_timeline / "caja.omnicad"
    _llamar(sesion, "save_document", path=str(ruta))

    # Un trabajador nuevo no pasa por el arranque de la API antes de reconstruir.
    entorno = dict(os.environ, PYTHONPATH=os.pathsep.join((str(plugin_timeline),
                   str(Path(__file__).resolve().parents[1]))))
    codigo = '''import sys
from omnicad.io_archivos import proyecto
from omnicad.nucleo import geometria as geo

doc = proyecto.abrir(sys.argv[1])
assert doc.operaciones[0].TIPO == "plugin_prueba_timeline__caja_v1"
forma = next(iter(doc.estado_final.cuerpos.values())).forma
assert geo.es_valida(forma)
assert abs(geo.volumen(forma) - 8000) < 1e-6
'''
    resultado = subprocess.run([sys.executable, "-c", codigo, str(ruta)], env=entorno,
                               capture_output=True, text=True, timeout=90)
    assert resultado.returncode == 0, resultado.stderr
    entorno["OMNICAD_PLUGINS"] = ""
    codigo = '''import sys
from omnicad.io_archivos import proyecto
from omnicad.nucleo import geometria as geo

doc = proyecto.abrir(sys.argv[1])     # P-404: sin el plugin abre, se ve igual y avisa
assert type(doc.operaciones[0]).__name__ == "OpCongelada"
assert abs(geo.volumen(next(iter(doc.estado_final.cuerpos.values())).forma) - 8000) < 1e-6
assert "prueba_timeline" in doc.aviso_congelados() and not doc.modificado
'''
    resultado = subprocess.run([sys.executable, "-c", codigo, str(ruta)], env=entorno,
                               capture_output=True, text=True, timeout=90)
    assert resultado.returncode == 0, resultado.stderr


def test_cache_guardada_no_reutiliza_codigo_anterior(plugin_timeline, monkeypatch):
    from omnicad.timeline.documento import Documento

    sesion = api.Sesion()
    _llamar(sesion, "run_operation", type=TIPO)
    cache = {datos["indice"]: (datos, formas) for datos, formas in sesion.doc.pasos_para_cache(minimo=0)}
    assert cache, "La prueba necesita un paso cacheado"

    def ejecutar_nuevo(self, estado, ctx):
        lado = 2 * ctx.evaluar(self.p["lado"])
        estado.nuevo_cuerpo(self.id, geo.caja(lado, lado, lado))

    monkeypatch.setattr(operaciones.TIPOS_OPERACION[TIPO], "ejecutar", ejecutar_nuevo)
    sesion.doc = Documento.desde_dict(sesion.doc.a_dict(), cache)
    _volumen(sesion, 8000)


def _sin_plugin():
    """Como si el plugin no estuviera activo: saca sus operaciones y las devuelve para volver a registrarlas."""
    return {tipo: operaciones.TIPOS_OPERACION.pop(tipo) for tipo in (TIPO, TIPO_CORTE, TIPO_MARCO, TIPO_HOJA)}


def _forma(doc):
    return next(iter(doc.estado_final.cuerpos.values())).forma


def test_sin_plugin_abre_igual_no_se_edita_y_al_volver_recalcula(plugin_timeline, monkeypatch):
    from omnicad.io_archivos import proyecto
    from omnicad.timeline.documento import ErrorDocumento

    sesion = api.Sesion()
    paso = _llamar(sesion, "run_operation", type=TIPO)["id"]
    _llamar(sesion, "create_parameter", name="doble", expression="d1 * 2")     # cita el parámetro del paso
    ruta = plugin_timeline / "a.omnicad"
    _llamar(sesion, "save_document", path=str(ruta))
    original, parametros = sesion.doc.a_dict()["operaciones"][0], sesion.doc.parametros.a_lista()
    clases = _sin_plugin()

    for destino in (plugin_timeline / "b.omnicad", plugin_timeline / "c.omnicad"):    # dos vueltas sin el plugin
        doc = proyecto.abrir(ruta)
        _volumen(SimpleNamespace(doc=doc), 1000)
        assert isinstance(doc.operaciones[0], operaciones.OpCongelada)
        assert doc.resultados[0].estado == "aviso" and "prueba_timeline" in doc.resultados[0].mensaje
        assert doc.parametros.a_lista() == parametros and not doc.modificado
        assert {k: v for k, v in doc.a_dict()["operaciones"][0].items() if k != "congelado"} == original
        proyecto.guardar(doc, destino)
        ruta = destino

    sesion = api.Sesion()
    _llamar(sesion, "open_document", path=str(ruta))
    assert _llamar(sesion, "get_timeline")["steps"][0]["frozen"]
    respuesta = api.llamar(sesion, "edit_feature", {"feature": paso, "params": {"lado": "20 mm"}})
    assert not respuesta["ok"] and "congelado" in respuesta["mensaje"], respuesta
    assert not api.llamar(sesion, "run_operation", {"type": TIPO})["ok"]     # sin plugin no se crean pasos nuevos
    doc = sesion.doc
    with pytest.raises(ErrorDocumento, match="no se pega"):
        doc.pegar(doc.operaciones[0].a_dict())
    tabla = TablaParametros.desde_lista(doc.parametros.a_lista())
    tabla.obtener("d1").expresion = "30 mm"
    with pytest.raises(ErrorDocumento, match="congelado"):
        doc.aplicar_parametros(tabla)
    _llamar(sesion, "suppress_feature", feature=paso)
    assert not sesion.doc.estado_final.cuerpos
    _llamar(sesion, "undo")
    _volumen(sesion, 1000)
    _llamar(sesion, "redo")
    _llamar(sesion, "undo")
    assert sesion.doc.operaciones[0].p == original["params"]

    # Vuelve el plugin, con otro código: recalcula, no usa la foto.
    operaciones.TIPOS_OPERACION.update(clases)
    monkeypatch.setattr(clases[TIPO], "ejecutar", lambda op, estado, ctx: estado.nuevo_cuerpo(
        op.id, geo.caja(*(3 * [2 * ctx.evaluar(op.p["lado"])]))))
    doc = proyecto.abrir(ruta)
    assert type(doc.operaciones[0]) is clases[TIPO] and doc.operaciones[0].p == original["params"]
    _volumen(SimpleNamespace(doc=doc), 8000)


def test_sin_plugin_el_corte_de_un_cuerpo_ajeno_y_los_pasos_siguientes(plugin_timeline):
    from omnicad.io_archivos import proyecto

    sesion = api.Sesion()
    caja = _llamar(sesion, "create_box", length=10, width=10, height=10)["feature"]["id"]
    cuerpo = next(iter(sesion.doc.estado_final.cuerpos))
    corte = _llamar(sesion, "run_operation", type=TIPO_CORTE, params={"cuerpo": cuerpo})["id"]
    _llamar(sesion, "move_body", body=cuerpo, translate=[100, 0, 0])
    volumen, limites = geo.volumen(_forma(sesion.doc)), geo.caja_envolvente(_forma(sesion.doc))
    assert volumen < 999
    ruta = plugin_timeline / "corte.omnicad"
    _llamar(sesion, "save_document", path=str(ruta))
    _sin_plugin()

    doc = proyecto.abrir(ruta)
    assert [r.estado for r in doc.resultados] == ["ok", "aviso", "ok"]
    assert geo.volumen(_forma(doc)) == pytest.approx(volumen)
    assert sum(geo.caja_envolvente(_forma(doc)), ()) == pytest.approx(sum(limites, ()))
    assert doc.estado_final.herramientas[corte] and caja in doc.operacion(corte).dependencias()

    sesion = api.Sesion()
    _llamar(sesion, "open_document", path=str(ruta))
    respuesta = api.llamar(sesion, "suppress_feature", {"feature": caja})     # el congelado no revive lo que cambiaba
    assert not respuesta["ok"] and "Falta un cuerpo de este paso" in respuesta["mensaje"], respuesta
    assert geo.volumen(_forma(sesion.doc)) == pytest.approx(volumen)


def test_sin_foto_o_sin_calcular_tambien_abre(plugin_timeline, monkeypatch):
    """Archivo guardado antes de P-404 (sin foto), y pasos suprimidos o después del marcador."""
    from omnicad.io_archivos import proyecto
    from omnicad.timeline.documento import Documento

    sesion = api.Sesion()
    _llamar(sesion, "run_operation", type=TIPO)
    otro = _llamar(sesion, "run_operation", type=TIPO)["id"]
    _llamar(sesion, "suppress_feature", feature=otro)
    _llamar(sesion, "run_operation", type=TIPO)
    sesion.doc.mover_marcador(2)
    ruta, vieja = plugin_timeline / "d.omnicad", plugin_timeline / "vieja.omnicad"
    proyecto.guardar(sesion.doc, ruta)
    with monkeypatch.context() as m:      # como lo guardaba la versión anterior: sin foto
        m.setattr(Documento, "anotar_congelados", lambda doc, datos: None)
        proyecto.guardar(sesion.doc, vieja)
    receta = sesion.doc.a_dict()
    _sin_plugin()

    doc = proyecto.abrir(ruta)
    assert [r.estado for r in doc.resultados] == ["aviso", "suprimida", "retrocedida"]
    doc.mover_marcador(3)
    assert doc.resultados[2].estado == "aviso" and "sin geometría" in doc.resultados[2].mensaje     # nunca se calculó

    doc = proyecto.abrir(vieja)
    assert doc.resultados[0].estado == "error" and "Sin geometría guardada" in doc.resultados[0].mensaje
    assert [{k: v for k, v in op.items() if k != "congelado"} for op in doc.a_dict()["operaciones"]] == receta["operaciones"]
    doc.mover_marcador(3)      # la receta se relee sin el plugin y no se rompe
    with pytest.raises(operaciones.ErrorOperacion, match="Falta plugin"):     # una receta aplicada a mano, como antes
        Documento.desde_dict(receta)


def test_foto_danada_abre_con_el_paso_en_error_y_no_se_rehace_al_guardar(plugin_timeline, monkeypatch):
    from omnicad.nucleo import intercambio
    from omnicad.timeline.documento import Documento

    sesion = api.Sesion()
    _llamar(sesion, "run_operation", type=TIPO)
    veces, original = [], intercambio.brep_a_texto
    monkeypatch.setattr(intercambio, "brep_a_texto", lambda *a, **k: veces.append(1) or original(*a, **k))
    primera, segunda = sesion.doc.a_dict(), sesion.doc.a_dict()
    sesion.doc.anotar_congelados(primera)
    sesion.doc.anotar_congelados(segunda)
    assert len(veces) == 1 and primera == segunda      # el autoguardado no repite el BREP

    def fallar(*a, **k):
        raise RuntimeError("OpenCascade no pudo")

    with monkeypatch.context() as m:      # si la foto falla, se guarda igual
        m.setattr(intercambio, "brep_a_texto", fallar)
        del sesion.doc._textos_foto
        sin_foto = sesion.doc.a_dict()
        sesion.doc.anotar_congelados(sin_foto)
        assert sin_foto == sesion.doc.a_dict()
    _sin_plugin()

    for clave, valor in (("brep", "basura"), ("nombre", 5), ("componente", [])):
        datos = copy.deepcopy(primera)
        datos["operaciones"][0]["congelado"]["cuerpos"][0][clave] = valor
        doc = Documento.desde_dict(datos)
        assert doc.resultados[0].estado == "error" and "dañada" in doc.resultados[0].mensaje, clave
        assert not doc.estado_final.cuerpos
    for clave, valor in (("cuerpos", 5), ("contador", "x"), ("herramientas", [{}])):
        datos = copy.deepcopy(primera)
        datos["operaciones"][0]["congelado"][clave] = valor
        assert Documento.desde_dict(datos).resultados[0].estado == "error", clave


def test_sin_plugin_se_ven_tambien_planos_bocetos_y_componentes(plugin_timeline, monkeypatch):
    from omnicad.io_archivos import proyecto

    sesion = api.Sesion()
    paso = _llamar(sesion, "run_operation", type=TIPO_MARCO)["id"]
    ruta = plugin_timeline / "a.omnicad"
    _llamar(sesion, "save_document", path=str(ruta))
    antes = sesion.doc.estado_final
    _sin_plugin()
    for destino in (plugin_timeline / "b.omnicad", plugin_timeline / "c.omnicad"):
        doc = proyecto.abrir(ruta)
        e = doc.estado_final
        assert isinstance(doc.operaciones[0], operaciones.OpCongelada) and doc.resultados[0].estado == "aviso"
        assert e.planos[paso].origen[2] == 5 and e.puntos[paso][1] == "Punto" and tuple(e.puntos[paso][0]) == (1, 2, 3)
        assert e.componentes["comp_marco"]["matriz"][0, 3] == 7 and e.grupos_rigidos == [["comp_marco"]]
        br, original = e.bocetos[paso], antes.bocetos[paso]
        assert [p.area for p in br.perfiles] == [p.area for p in original.perfiles] and br.solver.gdl == original.solver.gdl
        proyecto.guardar(doc, destino)
        ruta = destino
    datos = proyecto.abrir(ruta).a_dict()
    datos["operaciones"][0]["congelado"]["otros"]["bocetos"]["poner"][paso] = {"~boceto": {}}
    from omnicad.timeline.documento import Documento
    roto = Documento.desde_dict(datos)
    assert roto.resultados[0].estado == "error" and "dañada" in roto.resultados[0].mensaje
    datos["operaciones"][0]["congelado"]["otros"] = {"componentes": {"poner": {}, "previos": ["no_esta"]}}
    assert "Falta algo" in Documento.desde_dict(datos).resultados[0].mensaje


def test_sin_plugin_un_boceto_en_cara_curva_conserva_su_hoja(plugin_timeline):
    """Lo que el plugin dibujó sobre la cara curva sigue envuelto: extruirlo sin el plugin da el mismo volumen."""
    from omnicad.io_archivos import proyecto

    sesion = api.Sesion()
    paso = _llamar(sesion, "run_operation", type=TIPO_HOJA)["id"]
    br = sesion.doc.estado_final.bocetos[paso]
    perfil = operaciones.OpExtrusion.referencia_perfil(br.perfiles[0])
    sesion.doc.agregar(operaciones.OpExtrusion(sesion.doc.nuevo_id(), "E", boceto=paso, perfiles=[perfil], distancia="2 mm",
                                               operacion="unir"))
    assert [r.estado for r in sesion.doc.resultados] == ["ok", "ok"], sesion.doc.resultados[-1].mensaje
    ruta = plugin_timeline / "a.omnicad"
    _llamar(sesion, "save_document", path=str(ruta))
    antes = sesion.doc.estado_final
    volumen = sum(geo.volumen(c.forma) for c in antes.cuerpos.values())
    _sin_plugin()
    doc = proyecto.abrir(ruta)
    br, original = doc.estado_final.bocetos[paso], antes.bocetos[paso]
    assert br.envuelto == original.envuelto and br.caja_hoja == original.caja_hoja
    assert np.allclose(br.mapa.a_cara([3.0, 3.0]), original.mapa.a_cara([3.0, 3.0]), rtol=0, atol=1e-9)
    assert sum(geo.volumen(c.forma) for c in doc.estado_final.cuerpos.values()) == pytest.approx(volumen, abs=1e-6)


@pytest.mark.parametrize("cambio", ["intersecar", "unir"])
def test_sin_plugin_la_hoja_no_depende_de_la_cara_que_el_mismo_paso_cambio(plugin_timeline, cambio):
    """`intersecar` hace desaparecer la cara dibujada y `unir` deja otra curva (r 12) en su lugar: sin el plugin quedan
    el cuerpo, el boceto y la hoja sobre la cara de r 10."""
    from omnicad.io_archivos import proyecto

    sesion = api.Sesion()
    paso = _llamar(sesion, "run_operation", type=TIPO_HOJA, params={"cambio": cambio})["id"]
    antes = sesion.doc.estado_final
    ruta = plugin_timeline / "a.omnicad"
    _llamar(sesion, "save_document", path=str(ruta))
    _sin_plugin()
    doc = proyecto.abrir(ruta)
    resultado = doc.resultados[0]
    assert resultado.estado != "error", resultado.mensaje
    br, original = doc.estado_final.bocetos[paso], antes.bocetos[paso]
    assert br.caja_hoja == pytest.approx(original.caja_hoja, abs=1e-9)
    assert np.allclose(br.mapa.a_cara([3.0, 3.0]), original.mapa.a_cara([3.0, 3.0]), rtol=0, atol=1e-9)
    assert np.hypot(*br.mapa.a_cara([3.0, 3.0])[:2]) == pytest.approx(10)
    _volumen(sesion, sum(geo.volumen(c.forma) for c in doc.estado_final.cuerpos.values()))


def _radio_de_la_hoja(doc, paso):
    return np.hypot(*doc.estado_final.bocetos[paso].mapa.a_cara([3.0, 3.0])[:2])


def _radio_del_relleno(doc, paso):
    from omnicad.ui.visor3d import tris_perfil_terminado
    t = np.concatenate([np.ravel(x) for x in tris_perfil_terminado(doc.estado_final.bocetos[paso])]).reshape(-1, 3)
    return np.hypot(t[:, 0], t[:, 1]).max()


def test_sin_plugin_la_hoja_sigue_al_cuerpo_que_el_paso_no_toco(plugin_timeline, monkeypatch):
    """El paso solo dibuja sobre un cilindro anterior: editarlo mueve la hoja; si la cara ya no está, queda la guardada
    y se avisa."""
    sesion = api.Sesion()
    cilindro = operaciones.OpPrimitiva(sesion.doc.nuevo_id(), "c", forma="cilindro", radio="10 mm", alto="30 mm")
    sesion.doc.agregar(cilindro)
    cuerpo = next(iter(sesion.doc.estado_final.cuerpos))
    paso = _llamar(sesion, "run_operation", type=TIPO_HOJA, params={"cuerpo": cuerpo})["id"]
    ruta = plugin_timeline / "a.omnicad"
    _llamar(sesion, "save_document", path=str(ruta))
    _sin_plugin()
    _llamar(sesion, "open_document", path=str(ruta))
    for medida, radio in (("15 mm", 15), ("10 mm", 10)):
        _llamar(sesion, "edit_feature", feature=cilindro.id, params={"radio": medida})
        assert _radio_de_la_hoja(sesion.doc, paso) == pytest.approx(radio)
        assert _radio_del_relleno(sesion.doc, paso) == pytest.approx(radio * 1.02, rel=1e-3)   # va un 2 % sobre la cara
        assert "cara" not in sesion.doc.resultados[1].mensaje.split("Congelado")[0]
    with monkeypatch.context() as m:                      # una cara tomada con duda avisa, como con el plugin activo
        real = operaciones.ent.resolver

        def con_duda(ref, estado):
            referencias._anotar_si_es_dudosa(ref, 0, [1.0, 1.0], True)
            return real(ref, estado)

        m.setattr(operaciones.ent, "resolver", con_duda)
        _llamar(sesion, "edit_feature", feature=cilindro.id, params={"radio": "12 mm"})
        assert "puede haber tomado" in sesion.doc.resultados[1].mensaje, sesion.doc.resultados[1].mensaje
    _llamar(sesion, "edit_feature", feature=cilindro.id, params={"forma": "caja"})
    resultado = sesion.doc.resultados[1]
    assert resultado.estado == "aviso" and "no se encontró su cara curva" in resultado.mensaje, resultado.mensaje
    assert _radio_de_la_hoja(sesion.doc, paso) == pytest.approx(10)


@pytest.mark.parametrize("dano", ["corrupta", "ausente"])
def test_sin_plugin_una_hoja_que_no_se_puede_rehacer_avisa_y_no_tira_el_paso(plugin_timeline, dano):
    """Cara guardada corrupta, o foto sin ella (puntas anteriores de la rama): quedan cuerpo y boceto, con aviso."""
    from omnicad.io_archivos import proyecto

    sesion = api.Sesion()
    paso = _llamar(sesion, "run_operation", type=TIPO_HOJA)["id"]
    volumen = sum(geo.volumen(c.forma) for c in sesion.doc.estado_final.cuerpos.values())
    ruta = plugin_timeline / "a.omnicad"
    _llamar(sesion, "save_document", path=str(ruta))
    _sin_plugin()
    doc = proyecto.abrir(ruta)
    datos = doc.a_dict()
    boceto = datos["operaciones"][0]["congelado"]["otros"]["bocetos"]["poner"][paso]["~boceto"]
    if dano == "corrupta":
        boceto["cara"]["~forma"]["brep"] = "basura"
    else:
        del boceto["cara"]
    doc = type(doc).desde_dict(datos)
    resultado = doc.resultados[0]
    assert resultado.estado == "aviso", resultado.mensaje
    assert "quedó plano" in resultado.mensaje and "\n" not in resultado.mensaje, resultado.mensaje
    assert doc.estado_final.bocetos[paso].mapa is None
    assert sum(geo.volumen(c.forma) for c in doc.estado_final.cuerpos.values()) == pytest.approx(volumen)

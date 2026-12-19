"""P23e: efectos del menú del boceto y límites visibles fuera de su editor."""
import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QInputDialog

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.restricciones import Boceto
from omnicad.timeline.operaciones import OpBoceto
from test_p23_navegador import ventana as ventana, v as v, menu_de, accion


@pytest.fixture
def boceto(v):
    b = Boceto()
    b.agregar_rectangulo((50, 20), (70, 30))
    ident = v.doc.nuevo_id()
    v.doc.agregar(OpBoceto(ident, "Boceto de prueba", plano="XY", boceto=b))
    return v, ident


def test_grupo_y_conjunto_desde_menu_boceto(boceto, monkeypatch):
    v, ident = boceto
    s = api.Sesion(v.doc)
    r = api.llamar(s, "manage_browser", {"action": "create_group", "name": "Bocetos"})
    gid = r["result"]["id"]
    accion(accion(menu_de(v, ident), "Desplazar al grupo").menu(), "Bocetos").trigger()
    assert v.navegador.item(ident).parent().data(0, Qt.UserRole) == gid
    assert v.navegador.item(gid).parent() is v.navegador.item("__bocetos__")
    monkeypatch.setattr(QInputDialog, "getText", lambda *_a, **_kw: ("Conjunto de boceto", True))
    accion(menu_de(v, ident), "Crear conjunto de selección").trigger()
    assert api.llamar(s, "get_browser_state", {})["result"]["selection_sets"][0]["items"] == [ident]


@pytest.mark.parametrize("primero, carpeta", [("cuerpo", "Cuerpos"), ("boceto", "Bocetos")])
def test_b915_grupo_mixto_avisa_y_respeta_el_primer_elemento(boceto, monkeypatch, primero, carpeta):
    from test_p23_navegador import clicar_fila, elegidos

    v, ident = boceto
    cid = next(iter(v.doc.estado_final.cuerpos))
    ids = [cid, ident] if primero == "cuerpo" else [ident, cid]
    clicar_fila(v, ids[0])
    clicar_fila(v, ids[1], Qt.ControlModifier)
    assert elegidos(v) == set(ids)
    monkeypatch.setattr(QInputDialog, "getText", lambda *_: ("Mixto", True))

    # El clic derecho sobre el segundo no cambia el orden que se eligió.
    accion(menu_de(v, ids[1]), "Nuevo grupo").trigger()
    grupos = api.llamar(api.Sesion(v.doc), "get_browser_state", {})["result"]["groups"]
    assert len(grupos) == 1 and grupos[0]["items"] == ids
    grupo = v.navegador.item(grupos[0]["id"])
    assert grupo.parent().text(0) == carpeta
    assert [grupo.child(i).data(0, Qt.UserRole) for i in range(grupo.childCount())] == ids
    assert v.timeline.estado.text() == f"⚠ Mezcla de tipos: el grupo va en {carpeta}."


def test_extruir_del_menu_usa_perfiles_y_crea_volumen(boceto):
    v, ident = boceto
    accion(menu_de(v, ident), "Extruir").trigger()
    assert v.panel.comando.CLAVE == "extruir"
    assert v.panel.valores["perfiles"][0]["ref"]["boceto"] == ident
    v.panel.set_valor("distancia", "5 mm")
    v.panel.aceptar()
    creados = [c for c in v.doc.estado_final.cuerpos.values() if c.op_id == v.doc.operaciones[-1].id]
    assert len(creados) == 1 and geo.es_valida(creados[0].forma)
    assert geo.volumen(creados[0].forma) == pytest.approx(1000)


def test_plano_desfase_del_boceto_crea_plano_en_su_normal(boceto):
    v, ident = boceto
    accion(menu_de(v, ident), "Plano de desfase").trigger()
    assert v.panel.comando.CLAVE == "plano_desfase"
    v.panel.set_valor("distancia", "7 mm")
    v.panel.aceptar()
    plano = v.doc.estado_final.planos[v.doc.operaciones[-1].id]
    assert plano.origen[2] == pytest.approx(7)


def test_editar_y_redefinir_plano_sin_cambiar_geometria_2d(boceto):
    v, ident = boceto
    accion(menu_de(v, ident), "Editar boceto").trigger()
    assert v.modo_boceto.activo and v.modo_boceto.datos["op"].id == ident
    v.modo_boceto.cancelar()
    accion(menu_de(v, ident), "Redefinir el plano de boceto").trigger()
    assert v.visor.modo == "elegir_plano"
    v.visor.plano_elegido.emit({"ref": "XZ", "plano": geo.Plano("XZ"), "marco": None})
    assert v.doc.operacion(ident).p["plano"] == "XZ"
    br = v.doc.estado_final.bocetos[ident]
    assert np.allclose(br.plano.normal, [0, -1, 0])
    assert sum(p.area for p in br.perfiles) == pytest.approx(200)


def test_seleccionar_plano_mirar_encuadrar_y_encontrar_timeline(boceto):
    v, ident = boceto
    accion(menu_de(v, ident), "Seleccionar el plano de boceto").trigger()
    assert v.seleccion[0]["tipo"] == "plano" and np.allclose(v.seleccion[0]["plano"].normal, [0, 0, 1])
    accion(menu_de(v, ident), "Mirar a").trigger()
    assert np.allclose(v.visor.R[2], [0, 0, 1])
    accion(menu_de(v, ident), "Buscar en la ventana").trigger()
    assert np.allclose(v.visor.objetivo, [60, 25, 0])
    accion(menu_de(v, ident), "Buscar en la secuencia temporal").trigger()
    assert v.timeline.lista.currentItem().data(Qt.UserRole) == ident


def test_configurar_aplica_variante_con_misma_accion(boceto, monkeypatch):
    from omnicad.ui.administrar import DialogoConfiguraciones
    v, ident = boceto
    datos = {"activa": "Sin boceto", "columnas": [{"tipo": "suprimir", "op": ident}],
             "filas": [{"nombre": "Sin boceto", "valores": ["sí"]}]}
    monkeypatch.setattr(DialogoConfiguraciones, "exec", lambda _: 1)
    monkeypatch.setattr(DialogoConfiguraciones, "datos", lambda _: datos)
    accion(menu_de(v, ident), "Configurar").trigger()
    assert v.doc.configuraciones["activa"] == "Sin boceto"
    assert ident not in v.doc.estado_final.bocetos
    v.doc.deshacer()
    assert ident in v.doc.estado_final.bocetos


def test_exportar_dxf_renombrar_visibilidad_y_suprimir_boceto(boceto, tmp_path, monkeypatch):
    v, ident = boceto
    ruta = tmp_path / "boceto.dxf"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a, **_kw: (str(ruta), "DXF"))
    accion(menu_de(v, ident), "Exportar DXF").trigger()
    assert ruta.is_file() and b"LINE" in ruta.read_bytes()
    accion(menu_de(v, ident), "Cambiar nombre").trigger()
    v.navegador.item(ident).setText(0, "Renombrado")
    assert v.doc.operacion(ident).nombre == "Renombrado"
    accion(menu_de(v, ident), "Mostrar/ocultar").trigger()
    assert ident in v.ocultos
    assert ident not in {b.op_id for b in v.visor._bocetos_visibles()}
    accion(menu_de(v, ident), "Suprimir").trigger()
    assert ident not in v.doc.estado_final.bocetos


CAPAS = [("profile", "perfil", "Ocultar perfil", "Mostrar perfil"),
         ("dimensions", "cotas", "Ocultar cota", "Mostrar cota"),
         ("projected", "proyectadas", "Ocultar las geometrías proyectadas", "Mostrar las geometrías proyectadas"),
         ("construction", "construccion", "Ocultar geometrías de construcción", "Mostrar geometrías de construcción")]


@pytest.mark.parametrize("_api,clave,ocultar,mostrar", CAPAS)
def test_capas_en_el_editor_siguen_la_paleta(boceto, _api, clave, ocultar, mostrar):
    v, ident = boceto
    v.editar_operacion(ident)
    check = v.modo_boceto.paleta.checks[clave]
    assert check.isChecked()
    accion(menu_de(v, ident), ocultar).trigger()
    assert not check.isChecked()
    assert v.visor.opciones_boceto["perfil"] is False if clave == "perfil" else v.modo_boceto.lienzo.mostrar[clave] is False
    accion(menu_de(v, ident), mostrar).trigger()
    assert check.isChecked()


@pytest.fixture
def boceto_con_capas(v):
    """Un rectángulo con una cota, una línea de construcción y una curva proyectada, sin ningún paso que lo use."""
    b = Boceto()
    lados = b.agregar_rectangulo((50, 20), (70, 30))
    b.agregar_cota("distancia", [lados[0]], "20")
    construccion = b.agregar_linea((0, 0), (10, 0), construccion=True)
    proyectada = b.agregar_linea((0, 5), (10, 5))
    b.curvas[proyectada].proyectada = True
    ident = v.doc.nuevo_id()
    v.doc.agregar(OpBoceto(ident, "Con capas", plano="XY", boceto=b))
    return v, ident, construccion


def test_capas_fuera_del_editor_se_guardan_y_las_dibuja_el_visor(boceto_con_capas):
    """P-23e2: perfil, cotas, proyectadas y construcción se cambian con el boceto terminado."""
    v, ident, _ = boceto_con_capas
    visor = v.visor
    assert len(visor._perfiles_hechos) and len(visor._construccion) and visor.textos_etiquetas("cotas_bocetos") == []
    segmentos = len(visor._bocetos)
    for texto in ("Ocultar perfil", "Mostrar cota", "Ocultar las geometrías proyectadas",
                  "Ocultar geometrías de construcción"):
        assert accion(menu_de(v, ident), texto).isEnabled()
        accion(menu_de(v, ident), texto).trigger()
    assert v.doc.propiedad(ident, "capas_boceto") == {"perfil": False, "cotas": True, "proyectadas": False,
                                                       "construccion": False}
    assert len(visor._perfiles_hechos) == 0 and len(visor._construccion) == 0
    assert len(visor._bocetos) < segmentos                        # la línea proyectada ya no se dibuja
    assert visor.textos_etiquetas("cotas_bocetos") == ["20 mm"] and visor._capas["cotas_bocetos"]
    assert {"Mostrar perfil", "Ocultar cota", "Mostrar las geometrías proyectadas",
            "Mostrar geometrías de construcción"} <= {a.text() for a in menu_de(v, ident).actions()}
    for texto in ("Mostrar perfil", "Ocultar cota", "Mostrar las geometrías proyectadas",
                  "Mostrar geometrías de construcción"):
        accion(menu_de(v, ident), texto).trigger()
    assert len(visor._perfiles_hechos) and len(visor._construccion) and len(visor._bocetos) == segmentos
    assert visor.textos_etiquetas("cotas_bocetos") == [] and "cotas_bocetos" not in visor._capas
    v.doc.deshacer()                                              # es una propiedad del documento: deshace como todas
    assert v.doc.propiedad(ident, "capas_boceto")["construccion"] is False


def test_capas_ocultar_el_boceto_o_editarlo_quita_sus_cotas_del_visor(boceto_con_capas):
    v, ident, _ = boceto_con_capas
    accion(menu_de(v, ident), "Mostrar cota").trigger()
    assert v.visor.textos_etiquetas("cotas_bocetos")
    accion(menu_de(v, ident), "Mostrar/ocultar").trigger()
    assert v.visor.textos_etiquetas("cotas_bocetos") == []


def test_capas_van_a_la_receta_y_vuelven(boceto_con_capas):
    from omnicad.timeline.capas_boceto import elegidas
    from omnicad.timeline.documento import Documento
    v, ident, _ = boceto_con_capas
    accion(menu_de(v, ident), "Mostrar cota").trigger()
    otro = Documento.desde_dict(v.doc.a_dict())
    assert elegidas(otro, ident) == {"cotas": True}


def test_api_sketch_view_actua_en_la_ventana(boceto, tmp_path):
    from omnicad.ui.puente import PuenteAgentes
    v, ident = boceto
    puente = PuenteAgentes(v, archivo=tmp_path / "puente.json")
    assert puente.ejecutar("sketch_view", {"sketch": ident, "action": "find_in_window"})["ok"]
    assert np.allclose(v.visor.objetivo, [60, 25, 0])
    r = puente.ejecutar("sketch_view", {"sketch": ident, "action": "dimensions"})      # terminado: se guarda en el documento
    assert r["ok"] and r["result"]["visible"] is True and v.doc.propiedad(ident, "capas_boceto") == {"cotas": True}
    assert puente.ejecutar("sketch_view", {"sketch": ident, "action": "edit"})["ok"]
    assert puente.ejecutar("sketch_view", {"sketch": ident, "action": "projected", "visible": False})["ok"]
    assert v.modo_boceto.lienzo.mostrar["proyectadas"] is False


def test_api_sketch_view_opciones_de_la_paleta_y_terminar(boceto, tmp_path):
    """MCP-55 y MCP-77: rejilla, forzar, corte, puntos y restricciones se alternan por la API y «finish» guarda."""
    from omnicad.ui.puente import PuenteAgentes
    v, ident = boceto
    puente = PuenteAgentes(v, archivo=tmp_path / "puente.json")
    r = puente.ejecutar("sketch_view", {"sketch": ident, "action": "grid"})
    assert r["ok"] is False and r["error_kind"] == "INVALID_ARGUMENTS"          # fuera del editor
    assert puente.ejecutar("sketch_view", {"sketch": ident, "action": "edit"})["ok"]
    paleta = v.modo_boceto.paleta
    for accion_api, clave in (("grid", "rejilla"), ("snap", "forzar"), ("cut", "corte"), ("points", "puntos"),
                              ("constraints", "restricciones")):
        antes = paleta.checks[clave].isChecked()
        r = puente.ejecutar("sketch_view", {"sketch": ident, "action": accion_api})
        assert r["ok"] and r["result"]["visible"] is (not antes) and paleta.checks[clave].isChecked() is (not antes)
        r = puente.ejecutar("sketch_view", {"sketch": ident, "action": accion_api, "visible": antes})
        assert r["ok"] and paleta.checks[clave].isChecked() is antes
    assert v.modo_boceto.activo
    assert puente.ejecutar("sketch_view", {"sketch": ident, "action": "finish"})["ok"]
    assert not v.modo_boceto.activo                                              # salió del editor guardando
    assert puente.ejecutar("sketch_view", {"sketch": ident, "action": "finish"})["ok"] is False

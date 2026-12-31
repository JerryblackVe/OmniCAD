"""P-403: herramienta compuesta (`sdk.Compuesta`): extruir + empalme + agujero en UN paso editable, con el ejemplo
08_compuesta de punta a punta y los rechazos de un paso mal declarado."""
import asyncio
import json
import math

import pytest
from test_sdk_ejemplos import EJEMPLOS, _boceto, _llamar, activar  # noqa: F401 (activar es el fixture)

from omnicad import api, sdk
from omnicad.nucleo import geometria as geo
from omnicad.timeline import operaciones

TIPO = "plugin_soporte__soporte_v1"
PERFIL = {"sketch": "Boceto1", "profile": 0}


def _volumen(ancho=40, largo=30, alto=10, radio=4, diametro=6):
    return alto * (ancho * largo - (4 - math.pi) * radio ** 2 - math.pi * diametro ** 2 / 4)


def _soporte(sesion, **params):
    return _llamar(sesion, "run_operation", type=TIPO, params={"perfil": PERFIL, **params})


def _del_soporte(sesion):
    [c] = [c for c in sesion.doc.estado_final.cuerpos.values() if c.op_id == sesion.doc.operaciones[-1].id]
    assert geo.es_valida(c.forma)
    return geo.volumen(c.forma)


def _cuerpos(sesion):
    return [round(geo.volumen(c.forma), 3) for c in sesion.doc.estado_final.cuerpos.values()]


@pytest.fixture
def pieza(activar):  # noqa: F811
    activar("08_compuesta")
    sesion, cotas = _boceto((0, 0, 40, 30), acotar=True)
    return sesion, cotas[0]["dimension"]["id"]


def test_empaquetado_pasa_la_revision(tmp_path):
    sesion = api.Sesion()
    armado = _llamar(sesion, "pack_plugin", folder=str(EJEMPLOS / "08_compuesta"), output=str(tmp_path))
    revision = _llamar(sesion, "check_plugin_package", path=armado["path"])
    assert revision["id"] == "soporte" and revision["valid"], revision


def test_es_un_solo_paso_y_un_solo_deshacer(pieza):
    sesion, _ = pieza
    _soporte(sesion)
    assert [o.TIPO for o in sesion.doc.operaciones] == ["boceto", TIPO]
    assert _del_soporte(sesion) == pytest.approx(_volumen())
    _llamar(sesion, "undo")
    assert [o.TIPO for o in sesion.doc.operaciones] == ["boceto"] and not sesion.doc.estado_final.cuerpos


def test_se_edita_recalcula_y_se_reabre(pieza, tmp_path):
    sesion, ancho = pieza
    _llamar(sesion, "create_parameter", name="alto_soporte", expression="10 mm")
    paso = _soporte(sesion, alto="alto_soporte")["id"]

    _llamar(sesion, "edit_feature", feature=paso, params={"radio": "6 mm", "diametro": "10 mm"})
    assert _del_soporte(sesion) == pytest.approx(_volumen(radio=6, diametro=10))
    _llamar(sesion, "set_parameter", name="alto_soporte", expression="20 mm")
    assert _del_soporte(sesion) == pytest.approx(_volumen(alto=20, radio=6, diametro=10))
    _llamar(sesion, "edit_dimension", sketch="Boceto1", dimension=ancho, value=50)     # el agujero sigue al centro
    assert _del_soporte(sesion) == pytest.approx(_volumen(ancho=50, alto=20, radio=6, diametro=10))

    ruta = str(tmp_path / "soporte.omnicad")
    _llamar(sesion, "save_document", path=ruta)
    otra = api.Sesion()
    _llamar(otra, "open_document", path=ruta)
    assert _del_soporte(otra) == pytest.approx(_volumen(ancho=50, alto=20, radio=6, diametro=10))


def test_sin_el_plugin_abre_congelado_y_se_ve_igual(pieza, tmp_path, monkeypatch):
    """P-404: la herramienta compuesta también deja su foto."""
    sesion, _ = pieza
    _soporte(sesion)
    ruta = str(tmp_path / "soporte.omnicad")
    _llamar(sesion, "save_document", path=ruta)
    with monkeypatch.context() as sin_plugin:      # se repone acá: el fixture limpia los tipos al terminar
        sin_plugin.delitem(operaciones.TIPOS_OPERACION, TIPO)
        otra = api.Sesion()
        _llamar(otra, "open_document", path=ruta)
        assert otra.doc.aviso_congelados() and _del_soporte(otra) == pytest.approx(_volumen())


def test_el_agujero_no_toca_otro_cuerpo_y_entra_al_componente_activo(pieza):
    sesion, _ = pieza
    _llamar(sesion, "create_box", length=40, width=30, height=10, z=-10)      # justo debajo
    otro = _cuerpos(sesion)
    _llamar(sesion, "create_component", name="Piezas")
    _llamar(sesion, "activate_component", component="Piezas")
    _soporte(sesion)
    assert _cuerpos(sesion)[:1] == otro and _del_soporte(sesion) == pytest.approx(_volumen())
    assert list(sesion.doc.estado_final.cuerpos.values())[-1].componente


def test_un_paso_posterior_depende_del_compuesto_y_este_del_boceto(pieza):
    sesion, _ = pieza
    _soporte(sesion)
    compuesto = sesion.doc.operaciones[-1]
    assert "op1" in compuesto.dependencias()
    _llamar(sesion, "chamfer", edges="%CIRCLE and >Z", distance="0.5 mm")
    assert compuesto.id in sesion.doc.operaciones[-1].dependencias()
    assert len(sesion.doc.estado_final.cuerpos) == 1


def test_un_error_dice_que_paso_fallo_y_no_cambia_nada(pieza):
    sesion, _ = pieza
    r = api.llamar(sesion, "run_operation", {"type": TIPO, "params": {"perfil": PERFIL, "radio": "30 mm"}})
    assert not r["ok"] and "Paso 2 (Empalme)" in r["mensaje"], r
    assert [o.TIPO for o in sesion.doc.operaciones] == ["boceto"]


def test_perfil_en_otro_plano_se_rechaza(activar):  # noqa: F811
    activar("08_compuesta")
    sesion = api.Sesion()
    _llamar(sesion, "create_sketch", plane="XZ")
    _llamar(sesion, "draw_rectangle", x1=0, y1=0, x2=40, y2=30)
    r = api.llamar(sesion, "run_operation", {"type": TIPO, "params": {"perfil": PERFIL}})
    assert not r["ok"] and "plano XY" in r["mensaje"], r


def test_desde_la_tarjeta(pieza):
    from omnicad.ui.comando import ContextoComando, hit_desde_ref
    from omnicad.ui.comandos.plugins import crear_comando

    sesion, _ = pieza
    _soporte(sesion)
    perfil = sesion.doc.operaciones[-1].p["perfil"]
    _llamar(sesion, "undo")
    comando = crear_comando(TIPO, sdk.COMANDOS_VISUALES[TIPO])()
    valores = {"perfil": [hit_desde_ref(perfil, sesion.doc.estado_final)], "alto": "8 mm", "radio": "4 mm",
               "diametro": "6 mm"}
    op = comando.construir(valores, ContextoComando(sesion.doc))
    estado, _ = sesion.doc.previsualizar(op)
    assert geo.volumen(next(iter(estado.cuerpos.values())).forma) == pytest.approx(_volumen(alto=8))


def test_por_cli_y_por_mcp(pieza, tmp_path, capsys):
    from mcp.client import Client
    from omnicad.cli import main
    from omnicad.servidor_mcp import crear_servidor

    sesion, _ = pieza
    ruta = str(tmp_path / "boceto.omnicad")
    _llamar(sesion, "save_document", path=ruta)
    params = json.dumps({"perfil": PERFIL})
    assert main(["call", "run_operation", "--doc", ruta, f"type={TIPO}", f"params={params}"]) == 0, capsys.readouterr()
    otra = api.Sesion()
    _llamar(otra, "open_document", path=ruta)
    assert _del_soporte(otra) == pytest.approx(_volumen())

    async def caso():
        async with Client(crear_servidor(sesion)) as cliente:
            return await cliente.call_tool("run_operation", {"type": TIPO, "params": {"perfil": PERFIL}})

    respuesta = asyncio.run(asyncio.wait_for(caso(), 60))
    assert not respuesta.is_error and json.loads(respuesta.content[0].text)["ok"], respuesta.content
    assert _del_soporte(sesion) == pytest.approx(_volumen())


# ---------------------------------------------------------------- una compuesta mal declarada

def _correr(*pasos):
    class Prueba(sdk.Compuesta):
        TIPO, ETIQUETA = "plugin_prueba__compuesta", "Prueba"

        def pasos(self, v, estado):
            return list(pasos)

    estado = operaciones.EstadoModelo()
    Prueba("op1").calcular(estado, operaciones.Contexto({}))
    return estado


CAJA = {"tipo": "primitiva", "params": {"forma": "caja"}}


@pytest.mark.parametrize("pasos, mensaje", [
    ((), "al menos un paso"),
    (("empalme",), "cada paso es"),
    (({"tipo": "no_existe"},), "desconocido"),
    (({"tipo": "boceto"},), "no puede ir dentro"),
    (({"tipo": "derivacion"},), "no puede ir dentro"),
    ((CAJA, {"tipo": "empalme", "params": {"radios": 1}}), "no tiene el parámetro «radios»"),
    ((CAJA, {"tipo": "empalme", "params": {"aristas": {"edges": "%CIRCLE"}}}), "no eligió ninguna"),
    (({"tipo": "empalme", "params": {"aristas": {"edges": "|Z"}}},), "todavía no hay cuerpos"),
    ((CAJA, {"tipo": "agujero", "params": {"puntos_cara": [{"cara": {"faces": "#Z"}, "punto": [0, 0, 0]}]}}),
     "se eligieron 4"),
    (({"tipo": "plano", "params": {}}, {"tipo": "plano", "params": {}}), "uno de cada"),
    (({"tipo": "scu"}, {"tipo": "scu", "params": {"dx": "5 mm"}}), "uno de cada"),     # claves con sufijo
    ((CAJA, {"tipo": "empalme", "params": {"aristas": {"edges": "|Z", "body": "$cuerpo[1]"}}}), "tiene 1 cuerpo"),
    ((CAJA, {"tipo": "empalme", "params": {"aristas": {"edges": "|Z", "body": "$cuerpo[-2]"}}}), "tiene 1 cuerpo"),
])
def test_rechazos(pasos, mensaje):
    with pytest.raises(operaciones.ErrorOperacion, match=mensaje):
        _correr(*pasos)


def test_depende_de_los_cuerpos_que_elige_la_tarjeta():
    class Prueba(sdk.Compuesta):
        TIPO, ETIQUETA = "plugin_prueba__compuesta", "Prueba"
        PARAMS = {"cuerpo": "op7.c1", "caras": [{"tipo": "cara", "cuerpo": "op8.c2"}]}

    assert Prueba("op9").dependencias() == {"op7", "op8"}


def test_varios_cuerpos_y_formas_cortas():
    estado = _correr(CAJA, {"tipo": "primitiva", "params": {"forma": "caja", "x": "50 mm"}},
                     {"tipo": "empalme", "params": {"aristas": {"edges": "|Z"}, "radio": "1 mm"}})
    assert len(estado.cuerpos) == 2 and set(estado.cuerpos) == {"op1.c1", "op1.c2"}
    quitada = 4 * (1 - math.pi / 4)     # por cuerpo y por mm de alto
    for c in estado.cuerpos.values():
        (_, _, z0), (_, _, z1) = geo.caja_envolvente(c.forma)
        (x0, y0, _), (x1, y1, _) = geo.caja_envolvente(c.forma)
        assert geo.volumen(c.forma) == pytest.approx((z1 - z0) * ((x1 - x0) * (y1 - y0) - quitada))


# ---------------------------------------------------------------- P-523: «$cuerpo[N]» cita un cuerpo propio por orden

def _caja(x, lado=10):
    return {"tipo": "primitiva", "params": {"forma": "caja", "ancho": f"{lado} mm", "largo": f"{lado} mm",
                                            "alto": f"{lado} mm", "x": f"{x} mm"}}


def test_cuerpo_por_orden_une_dos_cuerpos_propios_que_no_son_el_ultimo():
    """Tres cajas de 10 mm: la 1.ª y la 2.ª se pisan 5 mm y la 3.ª queda lejos, o sea que «$cuerpo» (la 3.ª) no sirve."""
    estado = _correr(_caja(0), _caja(5), _caja(100),
                     {"tipo": "combinar", "params": {"objetivo": "$cuerpo[0]", "herramientas": ["$cuerpo[1]"],
                                                     "operacion": "unir"}})
    assert set(estado.cuerpos) == {"op1.c1", "op1.c3"}
    assert geo.volumen(estado.cuerpos["op1.c1"].forma) == pytest.approx(1500)       # 10·10·15
    assert geo.volumen(estado.cuerpos["op1.c3"].forma) == pytest.approx(1000)


def test_cuerpo_por_orden_cuenta_desde_el_final_y_sirve_de_cuerpo_de_una_forma_corta():
    estado = _correr(_caja(0), _caja(50), _caja(100),
                     {"tipo": "empalme", "params": {"aristas": {"edges": "|Z", "body": "$cuerpo[-3]"}, "radio": "1 mm"}})
    primero, segundo, tercero = (geo.volumen(estado.cuerpos[f"op1.c{k}"].forma) for k in (1, 2, 3))
    assert primero == pytest.approx(1000 - 10 * 4 * (1 - math.pi / 4))      # solo la 1.ª perdió las cuatro esquinas
    assert segundo == pytest.approx(1000) and tercero == pytest.approx(1000)


def test_cuerpo_por_orden_no_cuenta_el_cuerpo_que_otro_paso_se_comio():
    """Después de unir, la 2.ª caja ya no existe: la 3.ª pasa a ser «$cuerpo[1]»."""
    estado = _correr(_caja(0), _caja(5), _caja(100),
                     {"tipo": "combinar", "params": {"objetivo": "$cuerpo[0]", "herramientas": ["$cuerpo[1]"],
                                                     "operacion": "unir"}},
                     {"tipo": "combinar", "params": {"objetivo": "$cuerpo[0]", "herramientas": ["$cuerpo[1]"],
                                                     "operacion": "unir"}})
    assert set(estado.cuerpos) == {"op1.c1"}
    assert geo.volumen(estado.cuerpos["op1.c1"].forma) == pytest.approx(2500)           # unir con una caja lejana da un cuerpo de dos sólidos


def test_la_sintaxis_de_cuerpo_por_orden_se_anuncia_como_capacidad():
    assert sdk._version(sdk.VERSION_SDK) >= sdk._version("1.52") and sdk.ofrece("cuerpo_por_orden")


def test_un_chaflan_de_toda_la_altura_lo_rechaza_el_kernel():
    """Límite que documenta docs/plugins/README.md: la salida es hacer el cuerpo más alto y cortar lo que sobra."""
    base = {"tipo": "primitiva", "params": {"forma": "caja", "ancho": "10 mm", "largo": "10 mm", "alto": "2 mm"}}
    with pytest.raises(operaciones.ErrorOperacion, match="Paso 2 .*Chaflán.*distancia"):
        _correr(base, {"tipo": "chaflan", "params": {"aristas": {"edges": "<Z"}, "distancia": "2 mm"}})
    # B-2474: justo por debajo de la altura el respaldo sí lo hace (tronco de pirámide de 10 × 10 a 6 × 6)
    casi = _correr(base, {"tipo": "chaflan", "params": {"aristas": {"edges": "<Z"}, "distancia": "1.9999 mm"}})
    assert geo.volumen(casi.cuerpos["op1.c1"].forma) == pytest.approx(130.673, abs=1e-2)

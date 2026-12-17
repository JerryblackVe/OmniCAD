"""P-442 (SDK 1.30): la tarjeta y las asas de una operación con motor externo, como datos del manifiesto `.omplugin`."""
import copy
from types import SimpleNamespace as N

import pytest
from _omplugin import escribir, id_valido, manifiesto

from omnicad import api, sdk, sdk_recarga
from omnicad import sdk_ejecutor_nativo as ejecutor
from omnicad import sdk_gestor_nativo as gestor
from omnicad.api import registro
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import malla as ml
from omnicad.sdk_paquetes_nativos import inspeccionar
from omnicad.timeline import operaciones

TIPO = "plugin_motor__caja_v1"
_TAREA = {"engine": "motor", "title": "Caja", "inputs": {"pedido": {"format": "json", "label": "Pedido", "source": "file"}},
          "outputs": {"resultado": {"format": "stl", "label": "Resultado"}},
          "command": ["calcular", "{pedido}", "{resultado}"], "limits": {"seconds": 60, "memory_mb": 256, "disk_mb": 64}}
_COMANDO = {
    "title": "Caja con motor", "task": "calcular", "help": "Una caja que calcula un motor externo.",
    "icon": "extruir", "tab": "SÓLIDO", "group": "CREAR", "context": ["perfil"],
    "fields": [
        {"key": "caras", "label": "Caras", "type": ["perfiles", "caras_planas"], "help": "Perfiles o caras planas."},
        {"key": "ancho", "label": "Ancho", "type": "longitud", "default": "20 mm",
         "handle": {"type": "Flecha", "anchor": "caras", "direction": "normal", "min": 1}},
        {"key": "giro", "label": "Giro", "type": "angulo", "default": "90 deg",
         "handle": [{"type": "Angulo", "anchor": "caras", "min": -720, "max": 720}, {"type": "CajaValor", "anchor": [0, 0, 5]}]},
        {"key": "modo", "label": "Modo", "type": "opciones", "default": "a", "options": {"a": "A", "b": "B"}},
        {"key": "lados", "label": "Lados", "type": "entero", "default": 4, "min": 3, "max": 12,
         "visible_if": {"modo": ["b"]}},
    ],
}


def _manifiesto(comandos=None, **cambios):
    archivos = {"engines/motor.exe": b"No se ejecuta"}
    datos = {"format": 3, "permissions": ["motores", "datos", "mallas", "aplicar_resultados"],
             "tasks": {"calcular": copy.deepcopy(_TAREA)}, "commands": {"caja_v1": copy.deepcopy(comandos or _COMANDO)},
             **cambios}
    return archivos, manifiesto(archivos, **datos)


def _paquete(tmp_path, comandos=None, **cambios):
    archivos, datos = _manifiesto(comandos, **cambios)
    return escribir(tmp_path / "motor.omplugin", archivos, datos)


def test_el_paquete_con_la_tarjeta_se_acepta(tmp_path):
    datos = inspeccionar(_paquete(tmp_path), id_valido)
    assert datos["commands"]["caja_v1"]["fields"][1]["handle"]["type"] == "Flecha"


def _con(**campo):
    def cambiar(comando):
        comando["fields"][1].update(campo)
    return cambiar


@pytest.mark.parametrize("cambiar,texto", [
    (lambda c: c.update(task="otra"), "no está entre las tareas"),
    (lambda c: c.update(extra=1), "Claves inválidas"),
    (lambda c: c.update(tab="SÓLIDO", group="NO_EXISTE"), "no existe la sección"),
    (lambda c: c["fields"].append(dict(c["fields"][1])), "repetido"),
    (lambda c: c["fields"][1].pop("default"), "falta «default»"),
    (lambda c: c["fields"][0].update(default=[]), "sin «default»"),
    (lambda c: c["fields"][1].update(type="archivo"), "sin «archivo»"),
    (lambda c: c["fields"][1].update(type="inventado"), "desconocido"),
    (lambda c: c["fields"][3].update(default="z"), "no coincide"),
    (lambda c: c["fields"][1].update(handle={"type": "AsaPropia", "anchor": "caras"}), "«type»"),
    (lambda c: c["fields"][1].update(handle={"type": "Flecha", "anchor": "ancho"}), "ancla"),
    (lambda c: c["fields"][1].update(handle={"type": "Flecha"}), "necesita «anchor»"),
    (lambda c: c["fields"][1].update(handle={"type": "Flecha", "anchor": "caras", "start": [1, 0, 0]}), "admite solo"),
    (lambda c: c["fields"][1].update(handle={"type": "Flecha", "anchor": "caras", "factor": 0}), "factor"),
    (lambda c: c["fields"][2].update(handle={"type": "Flecha", "anchor": "caras"}), "va en un campo"),
    (lambda c: c["fields"][4].update(visible_if={"ancho": 1}), "visible_si"),
    (lambda c: c.update(approximate_preview="si"), "true o false"),
    (lambda c: c.update(help=""), "textos"),
], ids=lambda x: x if isinstance(x, str) else "")
def test_lo_mal_declarado_se_rechaza_al_instalar(tmp_path, cambiar, texto):
    comando = copy.deepcopy(_COMANDO)
    cambiar(comando)
    with pytest.raises(ValueError, match=texto):
        inspeccionar(_paquete(tmp_path, comando), id_valido)


def test_sin_permiso_para_aplicar_o_sin_tarea_de_pedido_se_rechaza(tmp_path):
    with pytest.raises(ValueError, match="aplicar_resultados"):
        inspeccionar(_paquete(tmp_path, permissions=["motores", "datos", "mallas"]), id_valido)
    tareas = {"calcular": {**_TAREA, "inputs": {"otro": _TAREA["inputs"]["pedido"]}}}
    with pytest.raises(ValueError, match="pedido"):
        inspeccionar(_paquete(tmp_path, tasks=tareas), id_valido)


def test_commands_no_cambia_el_formato_y_un_nombre_de_comando_invalido_se_rechaza(tmp_path):
    archivos, datos = _manifiesto()
    datos["commands"] = {"Mal Nombre": datos["commands"]["caja_v1"]}
    with pytest.raises(ValueError, match="Comandos inválidos"):
        inspeccionar(escribir(tmp_path / "x.omplugin", archivos, datos), id_valido)


@pytest.fixture
def nativo(monkeypatch, tmp_path):
    """Un `.omplugin` con tarjeta «instalado»; `concedido` lo decide cada prueba. Al terminar se quita de los registros."""
    _archivos, datos = _manifiesto()
    datos["id"] = "motor"
    estado = N(concedido=True, manifiesto=datos)
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setattr(gestor, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setattr(ejecutor, "carpeta_trabajos", lambda: tmp_path / "trabajos")
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [])
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor": {"manifest": estado.manifiesto}})
    monkeypatch.setattr(gestor, "concedido", lambda nombre: estado.concedido and nombre == "motor")
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("UBICACIONES", {}), ("CARGADOS", {}), ("ERRORES_CARGA", {}),
                          ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        monkeypatch.setattr(sdk, nombre, valor)
    yield estado
    sdk_recarga._quitar("motor")


def _cargar():
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)


def test_al_arrancar_carga_la_tarjeta_y_las_asas_sin_python_ni_segundo_paquete(nativo):
    _cargar()
    assert sdk.ERRORES_CARGA == {} and "motor" in sdk.CARGADOS
    clase = operaciones.TIPOS_OPERACION[TIPO]
    assert clase.MOTOR == ("motor", "calcular") and clase.PARAMS["ancho"] == "20 mm"
    assert clase.EXPRESIONES == ("ancho", "giro")
    campos = sdk.COMANDOS_VISUALES[TIPO][1]
    assert [c[0] for c in campos] == ["caras", "ancho", "giro", "modo", "lados"]
    assert sdk.tipos_seleccion(campos[0][2]) == (("perfil", "cara_plana"), True)
    asas = sdk.asas_declaradas(TIPO)
    assert [(c, type(a).__name__) for c, a in asas] == [("ancho", "Flecha"), ("giro", "Angulo"), ("giro", "CajaValor")]
    assert asas[0][1].minimo == 1 and asas[1][1].maximo == 720 and asas[2][1].ancla == (0, 0, 5)
    assert sdk.UBICACIONES[TIPO] == ("SÓLIDO/CREAR", ("perfil",))
    assert sdk._campos_activos(campos, {"modo": "a"}) == {"caras", "ancho", "giro", "modo"}


def test_sin_autorizar_no_carga_nada(nativo):
    nativo.concedido = False
    _cargar()
    assert TIPO not in operaciones.TIPOS_OPERACION and not sdk.COMANDOS_VISUALES


def test_un_paquete_sin_commands_no_cambia_nada(nativo):
    del nativo.manifiesto["commands"]
    _cargar()
    assert not sdk.CARGADOS and not sdk.ERRORES_CARGA


def test_recargar_toma_el_cambio_de_la_tarjeta(nativo):
    _cargar()
    assert sdk.COMANDOS_VISUALES[TIPO][1][1][1] == "Ancho"
    nativo.manifiesto["commands"]["caja_v1"]["fields"][1]["label"] = "Ancho total"
    assert sdk_recarga.recargar("motor")["operations"] == [TIPO]
    assert sdk.COMANDOS_VISUALES[TIPO][1][1][1] == "Ancho total"
    nativo.concedido = False
    with pytest.raises(ValueError, match="no está activado"):
        sdk_recarga.recargar("motor")


def test_la_operacion_generada_corre_el_motor_con_los_valores_de_la_tarjeta(nativo, monkeypatch, tmp_path):
    nativo.manifiesto["commands"]["caja_v1"]["fields"] = [
        {"key": "ancho", "label": "Ancho", "type": "longitud", "default": "20 mm",
         "handle": {"type": "CajaValor", "anchor": [0, 0, 0]}}]
    _cargar()
    pedidos = []

    def iniciar(plugin, tarea, entradas=None, **_):
        assert (plugin, tarea) == ("motor", "calcular") and set(entradas) == {"pedido"}
        trabajo = tmp_path / f"trabajo{len(pedidos)}"
        (trabajo / "salida").mkdir(parents=True)
        entradas["pedido"](trabajo / "pedido.json")
        pedido = __import__("json").loads((trabajo / "pedido.json").read_text(encoding="utf-8"))
        pedidos.append(pedido)
        ancho = pedido["valores"]["ancho"]
        vertices, caras = geo.triangulos_indexados(geo.caja(ancho, 10, 5), 0.1)
        ml.escribir_stl(ml.Malla(vertices, caras), trabajo / "salida" / "resultado.stl")
        return N(carpeta=trabajo, salida_motor="", mensaje="", esperar=lambda: "terminado",
                 cancelar=lambda: None, descartar=lambda: None)

    monkeypatch.setattr(ejecutor, "iniciar_tarea", iniciar)
    sesion = api.Sesion()
    respuesta = api.llamar(sesion, "run_operation", {"type": TIPO, "params": {"ancho": "30 mm"}})
    assert respuesta["ok"], respuesta
    assert pedidos[0]["operacion"] == TIPO and pedidos[0]["valores"] == {"ancho": 30.0}
    cuerpo = next(iter(sesion.doc.estado_final.cuerpos.values()))
    assert abs(cuerpo.forma.volumen()) == pytest.approx(30 * 10 * 5, rel=0.01)


def test_el_ejemplo_con_tarjeta_arma_un_solo_paquete_valido(tmp_path):
    import importlib.util
    from pathlib import Path
    ruta = Path(__file__).resolve().parents[2] / "clon" / "tests" / "plugins_prueba" / "11_motor_externo" / "empaquetar.py"
    espec = importlib.util.spec_from_file_location("empaquetar_motor", ruta)
    ejemplo = importlib.util.module_from_spec(espec)
    espec.loader.exec_module(ejemplo)
    compilado = tmp_path / "release"
    compilado.mkdir()
    elf = b"\x7fELF\x02\x01\x01" + bytes(11) + b"\x3e\x00" + bytes(44)    # en Linux el paquete exige cabecera ELF x86-64
    (compilado / ("motor_torsion" + ("" if ejemplo.LINUX else ".exe"))).write_bytes(elf if ejemplo.LINUX else b"No se ejecuta")
    solo = ejemplo.empaquetar_rust(tmp_path / "solo.omplugin", compilado, con_tarjeta=True)
    datos = inspeccionar(solo, id_valido, plataforma=ejemplo.PLATAFORMA)
    comando = datos["commands"]["extrusion_v1"]
    assert [c["key"] for c in comando["fields"]] == ["caras", "altura", "giro"]
    sin = ejemplo.empaquetar_rust(tmp_path / "sin.omplugin", compilado)
    assert "commands" not in inspeccionar(sin, id_valido, plataforma=ejemplo.PLATAFORMA)

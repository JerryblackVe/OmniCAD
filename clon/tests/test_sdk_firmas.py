"""P-405: la API pública de plugins (`omnicad.sdk`). Si una firma cambia, este test falla: un plugin ya instalado se
rompe con el cambio. Agregar un nombre o un parámetro opcional es compatible: se anota acá y sube `VERSION_SDK`."""
import ast
import inspect
import re
import subprocess
import sys
from pathlib import Path

import pytest
from test_sdk_ejemplos import EJEMPLOS, _llamar, activar  # noqa: F401 (activar es el fixture)

from omnicad import api, sdk, sdk_geo
from omnicad.nucleo import geometria
from omnicad.timeline import entidades, operaciones

RAIZ = Path(__file__).resolve().parents[2]

FIRMAS = {
    "geo.caja": "(ancho, largo, alto, origen=(0, 0, 0))",
    "geo.cilindro": "(radio, alto, base=(0, 0, 0), eje=(0, 0, 1))",
    "geo.extruir": "(caras, normal, distancia, simetrica=False)",
    "geo.cortar_varias": "(objetivo, formas, avisos=None)",
    "geo.unir_todos": "(formas)",
    "geo.trasladar": "(forma, vector)",
    "geo.rotar": "(forma, punto, eje, angulo_grados)",
    "geo.transformar": "(forma, matriz)",
    "geo.volumen": "(forma)",
    "geo.centro_masa": "(forma, superficie=False)",
    "geo.es_valida": "(forma)",
    "geo.longitud": "(forma)",
    "geo.caja_envolvente": "(forma)",
    "geo.booleano": "(objetivo, herramienta, operacion, avisos=None)",
    "geo.desfasar_cara": "(cara, distancia, esquinas='redondas')",
    "geo.solevar": "(secciones, reglada=False, cerrada=False)",
    "geo.texto_a_caras": "(texto, fuente='Arial', altura=5.0, negrita=False, cursiva=False)",
    "geo.cara_plana": "(contorno, plano='XY', desplazamiento=0.0)",
    "geo.chaflan": "(forma, distancia, aristas=None)",
    "geo.empalme": "(forma, radio, aristas=None)",
    "geo.largo_ruta": "(aristas)",
    "geo.punto_en_ruta": "(aristas, distancia, absoluta=False)",
    "geo.dividir_cuerpo": "(forma, herramienta, *, extender=True)",
    "geo.mapa_de_cara": "(cara, ancla)",
    "geo.muestrear_cara": "(cara, punto)",
    "geo.compuesto": "(formas)",
    "geo.se_tocan": "(a, b, tolerancia=1e-06)",
    "aplicar_resultado": "(estado, ctx, op_id, herramienta, operacion, objetivo='', tipo='solido', apoyos=None, "
                         "limites=None)",
    "dependencias_de": "(*listas)",
    "como_plano": "(ent)",
    "como_eje": "(ent)",
    "como_punto": "(ent)",
    "error": "(error_kind, mensaje, *pistas_extra)",
    "resolver_perfiles": "(valor, estado)",
    "resolver_seleccion": "(valor, estado, tipo)",
    "Plugin": "(version_api: int, *, sdk_minimo=None, descripcion='')",
    "Plugin.preferencia": "(self, clave, etiqueta, defecto, *, ayuda='', tipo=None, opciones=None)",     # SDK 1.54: se sumaron al final
    "Plugin.evento": "(self, nombre)",
    "Plugin.panel": "(self, nombre, titulo, *, icono='caja', ayuda, contexto=())",
    "Plugin.operacion": "(self, clase)",
    "Plugin.comando": "(self, clase, campos, *, icono, ayuda, pestana=None, grupo=None, contexto=None, vista=None, siguiente=None)",
    "Plugin.herramienta": "(self, nombre, descripcion, *, modifica=False)",
    "Plugin.accion": "(self, nombre, titulo, campos=(), *, icono='caja', ayuda, valores=None, vista=None, "
                     "contexto=None, viva=False, botones=())",
    # SDK 1.23: barras de botones y datos de un panel
    "Plugin.barra": "(self, nombre, titulo, botones, *, icono='caja', ayuda)",
    "Tabla": "(columnas: tuple, filas: tuple, al_elegir: str = '') -> None",
    "Grafico": "(etiquetas: tuple, valores: tuple, tipo: str = 'barras', titulo: str = '') -> None",
    "Imagen": "(png: bytes, texto: str = '') -> None",
    "llamar": "(sesion, nombre, args=None)",
    "Plugin.requiere": "(self, plugin, herramientas, *, version_minima=None)",       # SDK 1.34
    "Plugin.llamar": "(self, sesion, plugin, herramienta, args=None)",
    "Plugin.datos": "(self, sesion, cuerpo=None)",
    "Plugin.guardar_datos": "(self, sesion, datos, cuerpo=None)",
    "Plugin.formato": "(self, extension, etiqueta, *, importar=None, exportar=None, opciones_exportar=None)",
    "Flecha": "(ancla: str | tuple, direccion: str | tuple = 'normal', factor: float = 1.0, "
              "minimo: float | None = None, maximo: float | None = None, sobre_resultado: bool = False) -> None",
    "AsaRadial": "(ancla: str | tuple, eje: str | tuple = 'normal', factor: float = 1.0, "
                 "minimo: float | None = 0.0, maximo: float | None = None) -> None",
    "Angulo": "(ancla: str | tuple, eje: str | tuple = 'normal', inicio: tuple | None = None, "
              "minimo: float = -360.0, maximo: float = 360.0) -> None",
    "AnilloAngulo": "(ancla: str | tuple, eje: str | tuple = 'normal', inicio: tuple | None = None, "
                    "minimo: float = -360.0, maximo: float = 360.0) -> None",
    "CajaValor": "(ancla: str | tuple) -> None",
    # SDK 1.14: herramientas de boceto, dibujos y controles en la vista
    "Plugin.boceto": "(self, nombre, titulo, campos=(), *, puntos=2, icono='caja', ayuda, valores=None, asas=None)",
    "Plugin.mostrar": '(self, doc, nombre, dibujos, fija=False)',
    "Polilinea": "(puntos: tuple, cerrada: bool = False, discontinua: bool = False, ancho: float = 2.0, alfa: float = 1.0, *, color: str = 'acento', pantalla: bool = False) -> None",
    "Marcas": "(puntos: tuple, tamano: float = 6.0, alfa: float = 1.0, *, color: str = 'acento', pantalla: bool = False) -> None",
    "Relleno": "(vertices: tuple, alfa: float = 0.25, *, color: str = 'acento', pantalla: bool = False) -> None",
    "Circunferencia": "(centro: tuple, radio: float, normal: tuple = (0.0, 0.0, 1.0), ancho: float = 2.0, alfa: float = 1.0, *, color: str = 'acento', pantalla: bool = False) -> None",
    "Vector": "(desde: tuple, hasta: tuple, ancho: float = 2.0, alfa: float = 1.0, *, color: str = 'acento', pantalla: bool = False) -> None",
    "Medida": "(desde: tuple, hasta: tuple, texto: str | None = None, *, color: str = 'acento', pantalla: bool = False) -> None",
    "Rotulo": "(punto: tuple, texto: str, letra: float = 0.0, fondo: str | None = None, *, color: str = 'acento', pantalla: bool = False) -> None",
    "EnVista": '(ancla: str | tuple, grupo: str | None = None, desplazamiento: tuple = (16, 16), maximo: float | None = None) -> None',
    "BotonVista": '(ancla: str | tuple, texto: str, poner: dict, grupo: str | None = None, desplazamiento: tuple = (16, 16)) -> None',
    # SDK 1.24: asas propias y de boceto, fantasmas, siluetas y dibujos de plano
    "AsaPropia": "(ancla: str | tuple, guia: str = 'recta', direccion: str | tuple = 'normal', direccion_de: str | None = None, donde: object = None, mover: object = None, dibujos: object = None, radio: float = 20.0, agarre: float = 10.0, minimo: float | None = None, maximo: float | None = None, enganche: str = '') -> None",
    "AsaBoceto": '(campo: str, posicion: object, valor: object) -> None',
    "Fantasma": "(triangulos: object, alfa: float = 0.2, *, color: str = 'acento', pantalla: bool = False) -> None",
    "Silueta": "(triangulos: object, ancho: float = 2.0, *, color: str = 'acento', pantalla: bool = False) -> None",
    "fantasma": '(forma, deflexion=0.2, **kw)',
    "silueta": '(forma, deflexion=0.2, **kw)',
    "en_plano": '(plano, *dibujos)',
    "a_pantalla": "(puntos, camara)",
    "simplificar_trazo": "(puntos, tolerancia_px)",
    "rayo_contra_cuerpos": "(doc, rayo)",
    "en_ventana": "(puntos, camara, esquina_a, esquina_b)",
    "Operacion": "(id, nombre=None, suprimida=False, **params)",
    "Operacion.ejecutar": "(self, estado, ctx)",
    "Operacion.dependencias": "(self)",
    "Compuesta": "(id, nombre=None, suprimida=False, **params)",
    "Compuesta.pasos": "(self, v, estado)",
    "OperacionMotor": "(id, nombre=None, suprimida=False, **params)",
    "OperacionMotor.pedido": "(self, estado, ctx)",
}
# Nombres que un plugin escribe en `@plugin.evento`: quitar o renombrar uno lo rompe.
EVENTOS = ("documento_abierto", "documento_guardado", "paso_agregado", "paso_editado", "paso_borrado", "paso_suprimido",
           "cambio_deshecho", "cambio_rehecho", "parametro_cambiado", "seleccion_cambiada", "documento_cerrado",
           "tarjeta_abierta", "tarjeta_cambiada", "tarjeta_aceptada", "tarjeta_cancelada",
           "boceto_abierto", "boceto_cambiado", "boceto_cerrado")
# Lo que OmniCAD le pasa al código de un plugin y la guía enseña a usar.
FIRMAS_DE_OBJETOS = {
    (operaciones.EstadoModelo, "nuevo_cuerpo"):
        "(self, op_id, forma, tipo='solido', nombre=None, k=None, copia_de=None, movimiento=None, "
        "**atributos)",
    (operaciones.Contexto, "evaluar"): "(self, expr, tipo='longitud')",
    (api.Sesion, "cuerpo"): "(self, ref)",
    (api.Sesion, "paso"): "(self, ref)",
    (sdk.Trazo, "candidatos"): "(self, xy, tolerancia=1e-06, rejilla=None)",
    (sdk.Trazo, "candidato"): "(self, xy, tolerancia=1e-06, rejilla=None)",
    (sdk.Trazo, "enganchar"): "(self, xy, tolerancia=1e-06)",
}


def _publico(nombre):
    objeto = sdk
    for parte in nombre.split("."):
        objeto = getattr(objeto, parte)
    return objeto


def test_las_firmas_publicas_no_cambian():
    assert {n: str(inspect.signature(_publico(n))) for n in FIRMAS} == FIRMAS
    assert {c: str(inspect.signature(getattr(*c))) for c in FIRMAS_DE_OBJETOS} == FIRMAS_DE_OBJETOS
    assert set(EVENTOS) <= set(sdk.EVENTOS)
    assert issubclass(sdk.ErrorOperacion, RuntimeError)
    for atributo in ("TIPO", "ETIQUETA", "ICONO", "PARAMS", "EXPRESIONES", "PREVIA_APROXIMADA"):
        assert hasattr(sdk.Operacion, atributo)


def test_todo_lo_publicado_tiene_firma_y_es_el_mismo_objeto():
    nombres = {f"geo.{n}" for n in sdk._GEO + sdk._GEO_SDK} | set(sdk._PUBLICOS)
    assert nombres - set(FIRMAS) == {"ErrorOperacion"}     # sin firma propia: se mira su base
    assert vars(sdk.geo) == {n: getattr(geometria, n) for n in sdk._GEO} | {n: getattr(sdk_geo, n) for n in sdk._GEO_SDK}
    assert sdk.Operacion is operaciones.Operacion and sdk.ErrorOperacion is operaciones.ErrorOperacion
    assert sdk.dependencias_de is entidades.dependencias_de
    with pytest.raises(AttributeError):
        sdk.no_existe  # noqa: B018


@pytest.mark.parametrize("primero", ["omnicad.sdk", "omnicad.api", "omnicad.timeline.documento",
                                     "omnicad.io_archivos.proyecto"])
def test_sin_ciclo_de_imports_en_un_proceso_nuevo(primero):
    codigo = f"import {primero}\nfrom omnicad.sdk import Operacion, aplicar_resultado, como_eje, error, geo"
    resultado = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ / "clon", capture_output=True, text=True,
                               timeout=120, check=False)
    assert resultado.returncode == 0, resultado.stderr


def _internos(codigo):
    """Los módulos de OmniCAD que importa `codigo` fuera de `omnicad.sdk`."""
    malos = []
    for nodo in ast.walk(ast.parse(codigo)):
        if isinstance(nodo, ast.ImportFrom):
            modulos = [f"omnicad.{a.name}" for a in nodo.names] if nodo.module == "omnicad" else [nodo.module or ""]
        elif isinstance(nodo, ast.Import):
            modulos = [a.name for a in nodo.names]
        else:
            continue
        malos += [m for m in modulos if m.split(".")[0] == "omnicad" and m != "omnicad.sdk"]
    return malos


def test_los_ejemplos_y_la_guia_importan_solo_el_sdk():
    fuentes = {str(r): r.read_text(encoding="utf-8") for r in EJEMPLOS.glob("[0-9]*/*.py")}
    guia = (RAIZ / "docs" / "plugins" / "README.md").read_text(encoding="utf-8")
    bloques = re.findall(r"^```python\n(.*?)^```", guia, re.M | re.S)
    fuentes |= {f"guía, bloque {i}": b for i, b in enumerate(bloques) if "import" in b}
    assert len(fuentes) >= 6
    assert {n: m for n, c in fuentes.items() if (m := _internos(c))} == {}


def test_un_plugin_con_los_imports_viejos_sigue_cargando(activar, tmp_path):  # noqa: F811
    carpeta = tmp_path / "viejo"
    carpeta.mkdir()
    (carpeta / "pyproject.toml").write_text(
        '[project]\nname = "omnicad-plugin-viejo"\nversion = "1.0"\n'
        '[project.entry-points."omnicad.plugins"]\nviejo = "omnicad_plugin_viejo:plugin"\n', encoding="utf-8")
    (carpeta / "omnicad_plugin_viejo.py").write_text('''"""Plugin anterior al SDK 1.8."""
from omnicad.nucleo import geometria as geo
from omnicad.sdk import Plugin
from omnicad.timeline import entidades as ent
from omnicad.timeline.operaciones import Operacion

plugin = Plugin(2, sdk_minimo="1.1")


@plugin.operacion
class Cubo(Operacion):
    TIPO = "plugin_viejo__cubo_v1"
    ETIQUETA, ICONO = "Cubo", "C"
    PARAMS = {"cara": None}

    def dependencias(self):
        return super().dependencias() | ent.dependencias(self.p["cara"])

    def ejecutar(self, estado, ctx):
        estado.nuevo_cuerpo(self.id, geo.caja(2, 2, 2))
''', encoding="utf-8")
    activar(str(carpeta))
    sesion = api.Sesion()
    _llamar(sesion, "run_operation", type="plugin_viejo__cubo_v1", params={})
    assert sdk.geo.volumen(next(iter(sesion.doc.estado_final.cuerpos.values())).forma) == pytest.approx(8)

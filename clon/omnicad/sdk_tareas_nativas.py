"""P-268 etapa 3a: la geometría de las tareas de plugins nativos. El motor recibe una copia STEP o STL de los cuerpos
elegidos (nunca el objeto vivo) y su resultado se valida antes de verse; aplicarlo agrega UN paso del timeline que
guarda la geometría en la receta (el de Crear operación base, o el de Insertar malla): el documento se abre igual sin
el plugin y se deshace con un Ctrl+Z."""
import math
from pathlib import Path

from . import sdk_gestor_nativo as gestor
from .io_archivos import exportar
from .nucleo import geometria as geo
from .nucleo import intercambio
from .nucleo import malla as ml
from .nucleo.comparar_malla import TOPE_TRIANGULOS
from .timeline.operaciones import OpOperacionBase
from .timeline.ops_malla import OpInsertarMalla

CAJA_MAXIMA = 1e6           # mm: un resultado que llega a 1 km del origen es basura del motor
TOPE_RESULTADO = {"stl": 84 + 50 * TOPE_TRIANGULOS,      # un STL binario con el tope de triángulos (~95 MiB)
                  "step": 256 * 2**20}


def escribir_entrada(cuerpos, formato):
    """La función que deja la copia de `cuerpos` en la carpeta del trabajo (`iniciar_tarea(..., entrada=)`)."""
    if not cuerpos:
        raise ValueError("Elegí al menos un cuerpo para la tarea")
    if formato == "step":
        return lambda ruta: exportar.exportar_step(cuerpos, ruta)
    return lambda ruta: exportar.exportar_stl(cuerpos, ruta)


def leer_resultado(ruta, formato):
    """Lee y valida lo que dejó el motor: una forma OCC (STEP) o una `Malla` (STL). ValueError si no sirve."""
    ruta = Path(ruta)
    if not ruta.is_file():
        raise ValueError("El motor terminó sin dejar resultado")
    if ruta.stat().st_size > TOPE_RESULTADO[formato]:
        raise ValueError(f"El resultado pesa más de {TOPE_RESULTADO[formato] // 2**20} MiB")
    try:
        if formato == "stl":
            resultado = ml.leer_stl(ruta)
            if len(resultado.caras) > TOPE_TRIANGULOS:
                raise ValueError(f"El resultado tiene más de {TOPE_TRIANGULOS:,} triángulos".replace(",", "."))
            caja = resultado.caja()
        else:
            resultado = intercambio.leer_step(ruta)
            if not geo.caras(resultado) or not geo.es_valida(resultado):     # sin caras sería un cuerpo invisible
                raise ValueError("El resultado del motor no es una geometría válida con caras")
            caja = geo.caja_envolvente(resultado)
    except geo.ErrorGeometria as e:
        raise ValueError(f"El resultado del motor no se pudo leer: {e}") from e
    if caja is None or not all(math.isfinite(v) and abs(v) <= CAJA_MAXIMA for punto in caja for v in punto):
        raise ValueError("El resultado del motor está vacío o lejos del origen (más de 1 km)")
    return resultado


def aplicar(doc, plugin, resultado, nombre):
    """Agrega `resultado` (de `leer_resultado`) como un paso nuevo llamado `nombre`; los cuerpos de antes quedan.
    Pide el permiso «aplicar_resultados» del plugin y que siga autorizado; sin él, el resultado solo se ve o se
    exporta. Devuelve el paso."""
    registro = gestor.instalados().get(plugin)
    if registro is None or "aplicar_resultados" not in registro["manifest"]["permissions"]:
        raise PermissionError(f"El plugin {plugin} no pide permiso para cambiar el documento: el resultado se puede "
                              "ver o exportar, no aplicar")
    if not gestor.concedido(plugin):
        raise PermissionError(f"El plugin {plugin} no está autorizado: autorizalo en Archivo › Plugins")
    op_id = doc.nuevo_id()
    if isinstance(resultado, ml.Malla):
        op = OpInsertarMalla(op_id, nombre, archivo=nombre, datos=resultado.a_dict())
    else:
        tipo = "solido" if geo.solidos(resultado) else "superficie"
        op = OpOperacionBase(op_id, nombre, cuerpos=[{"id": f"{op_id}.plugin", "nombre": nombre, "tipo": tipo,
                                                      "apariencia": None, "brep": intercambio.brep_a_texto(resultado)}])
    doc.agregar(op)
    return op

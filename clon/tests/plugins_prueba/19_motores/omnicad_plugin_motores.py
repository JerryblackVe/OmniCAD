"""Plugin de ejemplo «motores»: un plugin usa los motores de la app (revisión de impresión, render y estudio de
movimiento) sin traer uno propio: solo `sdk.llamar` a herramientas que ya existen (docs/plugins/README.md › «Motores
de la app»). Deformación, pincel de malla y cargas FEA no tienen motor todavía: no se exponen (seguimiento, P-397)."""
from omnicad import sdk

plugin = sdk.Plugin(2, sdk_minimo="1.7", descripcion="Ficha de fabricación y recorrido de una unión con los motores de la app.")


@plugin.herramienta("ficha_de_fabricacion", "Revisa si un cuerpo se puede imprimir y, si se pide, guarda su imagen.")
def ficha_de_fabricacion(sesion, cuerpo: str = "", espesor_minimo: float = 0.8, imagen: str = ""):
    """
    cuerpo: id o nombre del cuerpo; vacío = todos.
    espesor_minimo: espesor de pared mínimo en mm.
    imagen: ruta .png donde guardar una vista del modelo; vacío = no guarda nada.
    """
    revision = sdk.llamar(sesion, "check_printability", {"body": cuerpo or None, "min_thickness": espesor_minimo})
    ficha = {"printable": all(c["printable"] for c in revision["bodies"]), "bodies": len(revision["bodies"])}
    if imagen:
        sdk.llamar(sesion, "render_image", {"width": 320, "height": 200, "quality": "draft", "path": imagen,
                                            "overwrite": True, "bodies": [cuerpo] if cuerpo else None})
        ficha["image"] = imagen
    return ficha


@plugin.herramienta("recorrer_union", "Recorre una unión en varios pasos y dice dónde queda cada componente.")
def recorrer_union(sesion, union: str, pasos: int = 5):
    """
    union: id o nombre de la unión.
    pasos: cantidad de posiciones a probar (2 a 360).
    """
    estudio = sdk.llamar(sesion, "motion_study", {"joint": union, "steps": pasos})
    return {"steps": len(estudio["steps"])}

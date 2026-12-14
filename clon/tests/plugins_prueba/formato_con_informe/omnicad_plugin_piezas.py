"""Ejemplo «piezas» (SDK 1.56): el formato .pzs abre cajas con nombre, color y grupos, y deja un informe de importación.

Cada renglón del archivo es `grupo/subgrupo; nombre; largo; ancho; alto; #rrggbb`. `importar` devuelve cuerpos con su
nombre, su color y su «grupo» (un componente por nivel, como un ensamble) y un informe: lo que no se pudo leer no tira la
importación, se omite y queda como aviso. `exportar` declara dos opciones (unidades y si lleva colores) que la ventana
pide al exportar y el MCP recibe en `options`."""
from omnicad import sdk
from omnicad.sdk import geo

plugin = sdk.Plugin(2, sdk_minimo="1.56", descripcion="Formato .pzs: cajas con nombre, color, grupos e informe.")


def _color(texto):
    return tuple(int(texto[i:i + 2], 16) / 255 for i in (1, 3, 5))


def leer_pzs(datos):
    cuerpos, informe = [], []
    for n, linea in enumerate(datos.decode("utf-8").splitlines(), 1):
        if not linea.strip() or linea.startswith("#"):
            continue
        campos = [c.strip() for c in linea.split(";")]
        try:
            grupo, nombre, *medidas, color = campos
            largo, ancho, alto = (float(m) for m in medidas)
            cuerpo = {"forma": geo.caja(largo, ancho, alto), "nombre": nombre, "grupo": grupo, "color": _color(color)}
        except (ValueError, TypeError, IndexError, RuntimeError) as e:
            informe.append({"severidad": "error", "grupo": "Renglones ilegibles",
                            "mensaje": f"Renglón {n}: no se pudo leer ({e})."})
            continue
        if largo * ancho * alto > 1e6:
            informe.append({"severidad": "aviso", "grupo": "Medidas", "mensaje": f"«{nombre}» es muy grande."})
        cuerpos.append(cuerpo)
    informe.append({"severidad": "info", "mensaje": f"{len(cuerpos)} pieza(s) leída(s)."})
    return {"cuerpos": cuerpos, "informe": informe}


def escribir_pzs(cuerpos, opciones):
    factor = {"mm": 1.0, "cm": 0.1}[opciones["unidades"]]
    renglones = []
    for c in cuerpos:
        (x0, y0, z0), (x1, y1, z1) = geo.caja_envolvente(c.forma)
        medidas = "; ".join(f"{d * factor:g}" for d in (x1 - x0, y1 - y0, z1 - z0))
        color = "#%02x%02x%02x" % tuple(round(v * 255) for v in c.color) if opciones["colores"] else "#cccccc"
        renglones.append(f"Exportado; {c.nombre}; {medidas}; {color}")
    return "\n".join(renglones) + "\n"


plugin.formato(".pzs", "Piezas de prueba", importar=leer_pzs, exportar=escribir_pzs, opciones_exportar={
    "unidades": {"etiqueta": "Unidades", "tipo": "opciones", "opciones": {"mm": "Milímetros", "cm": "Centímetros"},
                 "defecto": "mm"},
    "colores": {"etiqueta": "Con colores", "tipo": "casilla", "defecto": True},
})

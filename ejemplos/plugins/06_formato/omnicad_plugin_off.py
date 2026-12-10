"""Ejemplo: un formato de archivo propio. Agrega la malla OFF a Archivo › Abrir, Insertar y Exportar (y a MCP/CLI).

`importar` recibe los bytes del archivo y devuelve (vértices en mm, triángulos); `exportar` recibe los cuerpos y
devuelve el texto. El archivo puede ser de cualquiera: lo que no cierra se rechaza con un mensaje."""
from omnicad import sdk

plugin = sdk.Plugin(1, sdk_minimo="1.9", descripcion="Abre, inserta y exporta mallas OFF.")


def leer_off(datos):
    """(vértices, triángulos) de un OFF de texto; las caras de más de 3 vértices se parten en abanico."""
    campos = " ".join(linea.split("#")[0] for linea in datos.decode("utf-8").splitlines()).split()
    if len(campos) < 4 or campos[0] != "OFF":
        raise ValueError("falta el encabezado «OFF vértices caras aristas»")
    n_vertices, n_caras = int(campos[1]), int(campos[2])
    i = 4 + 3 * n_vertices
    if n_vertices < 0 or n_caras < 0 or i > len(campos):
        raise ValueError("faltan vértices")
    vertices = [[float(c) for c in campos[j:j + 3]] for j in range(4, i, 3)]
    triangulos = []
    for _ in range(n_caras):
        n = int(campos[i]) if i < len(campos) else 0
        cara = [int(c) for c in campos[i + 1:i + 1 + n]]
        if n < 3 or len(cara) < n:
            raise ValueError("hay una cara incompleta")
        triangulos += [(cara[0], cara[k], cara[k + 1]) for k in range(1, n - 1)]
        i += 1 + n
    return vertices, triangulos


def escribir_off(cuerpos):
    vertices, triangulos = [], []
    for cuerpo in cuerpos:
        v, t = cuerpo.triangulos()
        triangulos += (t + len(vertices)).tolist()
        vertices += v.tolist()
    return "\n".join(["OFF", f"{len(vertices)} {len(triangulos)} 0",
                      *(" ".join(f"{c:.9g}" for c in p) for p in vertices),
                      *(f"3 {a} {b} {c}" for a, b, c in triangulos)]) + "\n"


plugin.formato(".off", "Malla OFF", importar=leer_off, exportar=escribir_off)

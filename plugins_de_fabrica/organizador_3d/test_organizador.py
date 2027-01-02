"""Prueba del acomodo y de la acción completa: desde esta carpeta, `<python de OmniCAD> test_organizador.py`."""
import atexit
import os
import shutil
import struct
import time
import sys
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from xml.etree import ElementTree
from zipfile import ZipFile

import numpy as np
from scipy.spatial import ConvexHull

# Antes de importar OmniCAD: carpeta de datos propia, para no cargar ni tocar los plugins instalados.
os.environ["LOCALAPPDATA"] = mkdtemp(prefix="prueba_organizador_")
atexit.register(shutil.rmtree, os.environ["LOCALAPPDATA"], ignore_errors=True)
_clon = next((str(p / "clon") for p in Path(__file__).resolve().parents if (p / "clon" / "omnicad").is_dir()),
             os.environ.get("OMNICAD_CLON", r"D:\PROGRAMA\clon"))      # dentro del repo, su clon; suelto, OMNICAD_CLON
sys.path.insert(0, _clon)
import omnicad_plugin_organizador_3d as org  # noqa: E402

# Una varilla de 250 × 30 inclinada 37°: se endereza y vuelve a medir lo mismo.
esquinas = np.array([[0, 0, 0], [250, 0, 0], [250, 30, 0], [0, 30, 0]], float) @ org._giro_z(37)
angulo = org.enderezar(esquinas[:, :2], 328, 318)
medidas = sorted(np.ptp(esquinas @ org._giro_z(angulo), axis=0)[:2])
assert np.allclose(medidas, [30, 250]), medidas

# Lo que no entra en una placa pasa a la siguiente.
pieza = {"nombre": "losa", "bounding_box": {"min": [0, 0, 0], "max": [200, 200, 4]}}
puestos = org.organizar([pieza], {"impresora": "a2l", "cantidad": 3})
assert [p["placa"] for p in puestos] == [0, 1, 2]
assert org.origen_placa(2, 3, 330, 320) == (0.0, -384.0)
# P-693: el aviso dice qué pieza y qué le pasa, y el 3MF lleva la misma altura con la que se acomodó.
for medidas, esperado in (([10, 10, 300], "«Torre» es muy alta: el tope es 256 mm."), ([10, 10, 0], "«Torre» es plana: no se puede imprimir."),
                          ([300, 300, 5], "«Torre» no entra: placa de 256 × 256.")):
    try:
        org.organizar([{"nombre": "Torre", "bounding_box": {"min": [0, 0, 0], "max": medidas}}], {"impresora": "a1"})
    except ValueError as e:
        assert str(e) == esperado, e
    else:
        raise AssertionError(medidas)
for boquilla, alto in (("ambas", 256), ("primera", 260)):
    assert org.perfil({"impresora": "x2d", "boquilla": boquilla})[2] == alto
# El 3MF lleva las placas SIN tocar los perfiles del laminador: va como archivo «publicado» (sin impresora, proceso
# ni filamentos). Con un `project_settings.config` parcial OrcaSlicer inventaba un perfil con anchos de línea en 0.
with TemporaryDirectory() as carpeta:
    tres = Path(carpeta) / "dos.3mf"
    with ZipFile(tres, "w") as z:
        z.writestr("3D/3dmodel.model", '<model><metadata name="Application">OmniCAD</metadata><resources>'
                   '<object id="1" type="model" name="a"/><object id="2" type="model" name="b"/></resources></model>')
    org.marcar_placas(str(tres), [0, 1])
    with ZipFile(tres) as z:
        assert "Metadata/project_settings.config" not in z.namelist(), z.namelist()
        raiz = ElementTree.fromstring(z.read("3D/3dmodel.model"))
        datos = {m.get("name"): m.text for m in raiz.iter("metadata")}
        assert datos["orca_published"] == "1" and datos["orca_published_config"].startswith("printable_height = "), datos
        assert datos["Application"].startswith("BambuStudio-") and datos["OrcaSlicer"] == org.VERSION_ORCA, datos
        placas = ElementTree.fromstring(z.read("Metadata/model_settings.config")).findall("plate")
        assert [[m.get("value") for m in p.findall("model_instance/metadata") if m.get("key") == "object_id"]
                for p in placas] == [["1"], ["2"]]


def hoja(giro):
    """Una hoja de abanico como la de la persona (220 × 45, punta angosta), tirada en cualquier ángulo."""
    a = np.radians(np.arange(0, 360, 15))
    circulos = np.concatenate([22.5 * np.stack([np.cos(a), np.sin(a)], 1),
                               6 * np.stack([np.cos(a), np.sin(a)], 1) + [191.5, 0]])
    borde = circulos[ConvexHull(circulos).vertices]
    tri = np.array([[borde[0], borde[i], borde[i + 1]] for i in range(1, len(borde) - 1)])
    tri = np.concatenate([tri, np.zeros((*tri.shape[:2], 1))], 2)
    tri[0, 0, 2] = 3.7
    return {"id": f"h{giro}", "nombre": "hoja", "tri": tri @ org._giro_z(giro)}


# P-692: llenar con un disco de 40 en una A1 mini: entran 4 × 4 (encastrando quedaban 14).
a = np.linspace(0, 2 * np.pi, 72, endpoint=False)
borde = 20 * np.stack([np.cos(a), np.sin(a), np.zeros(72)], 1)
disco = np.array([[borde[0], borde[i], borde[i + 1]] for i in range(1, 71)])
disco[0, 0, 2] = 10
assert len(org.organizar([{"nombre": "disco", "tri": disco}], {"impresora": "a1_mini", "modo": "llenar"})) == 16


def sin_pisarse(hojas, puestos, esquina=(0, 0)):
    """Cada placa dibujada a 0,25 mm: ninguna celda de dos piezas."""
    for k in {p["placa"] for p in puestos}:
        veces = np.zeros((8200, 8200), np.uint8)   # a 0,25 mm: la placa más grande de la prueba (2000 × 2000)
        veces[:esquina[1] * 4, :esquina[0] * 4] += 1   # la esquina que la impresora no usa
        for p in (p for p in puestos if p["placa"] == k):
            tri = hojas[p["i"]]["tri"]
            minimo, _ = org._limites(tri, p["ang"])
            planta = (tri @ org._giro_z(p["ang"]) - minimo)[..., :2] + [p["x"], p["y"]]
            celdas = org._celdas(planta, 0.25)
            veces[:celdas.shape[0], :celdas.shape[1]] += celdas
        assert veces.max() == 1, (k, veces.max())


# El abanico de 10 hojas: comparando siluetas entra en una A2L; en 256 × 256 no hay lugar físico y va en dos.
hojas = [hoja(36 * n + 7) for n in range(10)]
for valores, placas in (({"impresora": "a2l"}, 1), ({"impresora": "a1"}, 2),
                        ({"impresora": "personalizada", "ancho": 600, "fondo": 400, "alto": 100}, 1),
                        ({"impresora": "personalizada", "ancho": 2000, "fondo": 2000, "alto": 100}, 1),
                        ({"impresora": "p1s"}, 2)):
    valores |= {"separacion": 1.0, "margen": 1.0}
    inicio = time.perf_counter()
    puestos = org.organizar(hojas, valores)
    por_placa = [sum(p["placa"] == k for p in puestos) for k in range(max(p["placa"] for p in puestos) + 1)]
    print(valores["impresora"], por_placa, f"{time.perf_counter() - inicio:.1f} s")
    assert len(puestos) == 10 and len(por_placa) == placas, (valores, por_placa)
    sin_pisarse(hojas, puestos, (18, 28) if valores["impresora"] == "p1s" else (0, 0))


def hueco_minimo(hojas, puestos, res=0.5):
    """Distancia mínima (mm) entre dos piezas de una misma placa, con las siluetas a `res` mm."""
    from scipy import ndimage
    menor = np.inf
    for k in {p["placa"] for p in puestos}:
        mascaras = []
        for p in (q for q in puestos if q["placa"] == k):
            tri = hojas[p["i"]]["tri"]
            minimo, _ = org._limites(tri, p["ang"])
            celdas = org._celdas((tri @ org._giro_z(p["ang"]) - minimo)[..., :2] + [p["x"], p["y"]], res)
            mascara = np.zeros((int(700 / res),) * 2, bool)
            mascara[:celdas.shape[0], :celdas.shape[1]] = celdas > 0
            mascaras.append(mascara)
        for i, a in enumerate(mascaras):
            lejos = ndimage.distance_transform_edt(~a) * res
            for b in mascaras[i + 1:]:
                menor = min(menor, lejos[b].min())
    return menor


# «Entre piezas»: el hueco pedido se respeta. «Desde el borde»: ninguna pieza se acerca más. «Girar» apagado: nada gira.
for entre in (1.0, 8.0):
    puestos = org.organizar(hojas[:4], {"impresora": "a2l", "separacion": entre, "margen": 0.0})
    assert hueco_minimo(hojas, puestos) >= entre - 0.75, (entre, hueco_minimo(hojas, puestos))
    print("entre piezas", entre, "→ hueco medido", round(hueco_minimo(hojas, puestos), 2), "mm")
for borde in (0.0, 15.0):
    puestos = org.organizar(hojas[:4], {"impresora": "a2l", "separacion": 1.0, "margen": borde})
    assert min(min(q["x"], q["y"]) for q in puestos) >= borde - 0.3, (borde, [(q["x"], q["y"]) for q in puestos])
    print("desde el borde", borde, "→ más cerca:", round(min(min(q["x"], q["y"]) for q in puestos), 2), "mm")
    assert max(q["x"] + q["w"] for q in puestos) <= 330 - borde + 0.3 and max(q["y"] + q["d"] for q in puestos) <= 320 - borde + 0.3
fijas = org.organizar(hojas[:4], {"impresora": "a2l", "separacion": 1.0, "margen": 1.0, "girar": False})
assert all(abs(q["ang"]) < 1e-9 for q in fijas), [q["ang"] for q in fijas]
# Tocar una copia en «Piezas que van más veces» vale por su original.
fichas = [{"id": i, "name": n, "type": "solid", "volume": 5.0} for i, n in (("a", "X"), ("b", "X · copia 1"))]
assert org.al_original(fichas, {"repetir": ["b"]})["repetir"] == ["b"]                      # sin registro no se reconoce nada
assert org.copias_anteriores(fichas) == {} and org.piezas_elegidas(fichas, None) == (["a", "b"], [])
# Con lo que el plugin anotó en el archivo manda el registro, no el nombre: una pieza renombrada a mano no es copia.
assert org.copias_anteriores(fichas, {}) == {}
assert org.copias_anteriores(fichas, {"b": "a", "z": "a"}) == {"b": "a"}                    # lo borrado se ignora
renombradas = [fichas[0], {**fichas[1], "name": "Mia"}]        # el plugin la anotó, pero la persona la renombró
assert org.copias_anteriores(renombradas, {"b": "a"}) == {}
assert org.piezas_elegidas(renombradas, None, {"b": "a"}) == (["a", "b"], [])        # no se rehace (ni se borra)
assert org.copias_anteriores([{**fichas[0], "name": "Mia"}, fichas[1]], {"b": "a"}) == {"b": "a"}   # renombrar el original no la suelta
assert org.piezas_elegidas(fichas, None, {}) == (["a", "b"], [])
assert org.piezas_elegidas(fichas, None, {"b": "a"}) == (["a"], ["b"])
# B-2131: la copia que la persona cambió (forma, lugar, algo encima) ya es suya; lo anotado lleva su caja y volumen.
caja = {"min": [0.0, 0.0, 0.0], "max": [10.0, 10.0, 5.0]}
anotado = {"o": "a", "b": [0.0, 0.0, 0.0, 10.0, 10.0, 5.0], "v": 500.0}
def con(**cambios):
    return [fichas[0], {**fichas[1], "bounding_box": caja, "volume": 500.0, **cambios}]
assert org.copias_anteriores(con(), {"b": anotado}) == {"b": "a"}                             # intacta: se rehace
assert org.copias_anteriores(con(bounding_box={"min": [5.0, 0.0, 0.0], "max": [15.0, 10.0, 5.0]}), {"b": anotado}) == {}   # la movió
assert org.copias_anteriores(con(volume=480.0), {"b": anotado}) == {}                         # le hizo algo encima
# B-2568: si el original pasó de 500 a 800 mm³ y la copia quedó igual, cambió con él; si no, le hicieron algo encima.
def par(v_original, v_copia):
    return [{**fichas[0], "volume": v_original}, con(volume=v_copia)[1]]
assert org.copias_anteriores(par(800.0, 800.0), {"b": anotado}) == {"b": "a"} and org.copias_cambiadas(par(800.0, 800.0), {"b": anotado}) == {}
assert org.copias_anteriores(par(800.0, 480.0), {"b": anotado}) == {} and org.copias_cambiadas(par(800.0, 480.0), {"b": anotado}) == {"b": "a"}
# La copia cambiada no se copia ni se borra, y cuenta: pedidas 3, ya hay 1 → el plugin pone 2 (nunca menos del original).
assert org.piezas_elegidas(par(500.0, 480.0), None, {"b": anotado}) == (["a"], [])
assert org.piezas_elegidas(par(500.0, 480.0), ["b"], {"b": anotado}) == (["a"], [])                  # tocarla es tocar su original
assert org.cantidades({"cantidad": 3, "_hechas": {"a": 1}}, ["a"]) == [2] and org.cantidades({"cantidad": 1, "_hechas": {"a": 2}}, ["a"]) == [1]
# Una pieza hecha a mano y llamada «X · copia 2» (no anotada) no se borra aunque el plugin anote otras.
manual = [*con(), {"id": "c", "name": "X · copia 2", "type": "solid", "volume": 5.0}]
assert org.piezas_elegidas(manual, None, {"b": anotado}) == (["a", "c"], ["b"])
# B-2132: lo que no se eligió ocupa su lugar; la grilla de placas cambia con el total.
chicas = hojas[:3]
sin = org.organizar(chicas, {"impresora": "a2l", "separacion": 1.0})
def choca(plan, fijas, total):
    for q in plan:
        ox, oy = org.origen_placa(q["placa"], total, 330, 320)
        for x0, y0, x1, y1 in fijas:
            if ox + q["x"] < x1 and ox + q["x"] + q["w"] > x0 and oy + q["y"] < y1 and oy + q["y"] + q["d"] > y0:
                return True
    return False
assert choca(sin, [(0, 0, 330, 320)], 1)                                                      # sin esquivar, pisa
libre = org.organizar_libre(chicas, {"impresora": "a2l", "separacion": 1.0}, [(0, 0, 150, 320)])
assert not choca(libre, [(0, 0, 150, 320)], max(q["placa"] for q in libre) + 1), libre
lleno = org.organizar_libre(chicas, {"impresora": "a2l", "separacion": 1.0}, [(0, 0, 330, 320)])
assert min(q["placa"] for q in lleno) >= 1 and not choca(lleno, [(0, 0, 330, 320)], max(q["placa"] for q in lleno) + 1)
# «Piezas que van más veces»: solo las elegidas cambian de cantidad.
assert org.cantidades({"cantidad": 1, "repetir": ["b"], "veces": 4}, ["a", "b", "c"]) == [1, 4, 1]


def de_punta_a_punta(carpeta):
    """La acción dentro de OmniCAD (proceso aparte) con un sólido y una malla: lo que las pruebas de arriba no miran."""
    from omnicad import api, sdk
    from omnicad.api import registro
    from omnicad.timeline import operaciones

    def pedir(sesion, nombre, **args):
        r = api.llamar(sesion, nombre, args)
        assert r["ok"], (nombre, r.get("mensaje"))
        return r["result"]

    rueda = pedir(api.Sesion(), "pack_plugin", folder=str(Path(__file__).parent), output=str(carpeta))["path"]
    sdk.guardar_autorizados([sdk.instalar_plugin(rueda)])
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    # STL de un prisma de 100 × 10 × 5 inclinado 30°: la malla también se endereza y vuelve a medir 100.
    v = np.array([[x, y, z] for z in (0, 5) for y in (0, 10) for x in (0, 100)], float) @ org._giro_z(30)
    caras = ((0, 2, 3), (0, 3, 1), (4, 5, 7), (4, 7, 6), (0, 1, 5), (0, 5, 4), (2, 6, 7), (2, 7, 3), (0, 4, 6), (0, 6, 2), (1, 3, 7), (1, 7, 5))
    stl = carpeta / "malla.stl"
    stl.write_bytes(bytes(80) + struct.pack("<I", len(caras)) + b"".join(
        struct.pack("<12fH", 0, 0, 0, *v[list(cara)].ravel(), 0) for cara in caras))
    sesion = api.Sesion()
    pedir(sesion, "insert_file", path=str(stl))
    pedir(sesion, "create_box", length=40, width=20, height=5, x=300)
    salida = carpeta / "placas.3mf"
    # En Linux el plugin aislado no ve la carpeta del archivo (chroot): ahí se prueba el 3MF aparte, abajo.
    hecho = pedir(sesion, "plugin_organizador_3d__organizar", values={"cantidad": 2, **({"archivo": str(salida)} if sys.platform == "win32" else {})})
    hecho = hecho.get("result", hecho)
    assert hecho["pieces"] == 4 and hecho["plates"] == 1 and (salida.is_file() or sys.platform != "win32"), hecho
    # El 3MF multi-placa: lo que el exportador de OmniCAD escribe, marcado con las placas de OrcaSlicer.
    hojas3mf = carpeta / "dos.3mf"
    pedir(sesion, "export_mesh", path=str(hojas3mf), bodies=hecho["bodies"][:2], format="3mf", units="mm", structure="un_archivo")
    org.marcar_placas(str(hojas3mf), [0, 1])
    with ZipFile(hojas3mf) as z:
        modelo = z.read("Metadata/model_settings.config").decode()
        assert modelo.count("<plate>") == 2 and "OrcaSlicer" in z.read("3D/3dmodel.model").decode(), modelo
        assert "Metadata/project_settings.config" not in z.namelist()
    cajas = [c["bounding_box"] for c in pedir(sesion, "get_scene_info")["bodies"]]
    largos = sorted(round(max(b["max"][k] - b["min"][k] for k in (0, 1)), 1) for b in cajas)
    assert largos == [40.0, 40.0, 100.0, 100.0], largos
    # El resumen de la tarjeta también cuenta el STL, y reconoce sus copias (no promete 8).
    org._ANOTADO[0] = pedir(sesion, "get_plugin_data", plugin="organizador_3d")["data"].get("copias")   # lo que los eventos le dan a la tarjeta
    assert org.resumen({**org.VALORES, "cantidad": 2}, sesion.doc.estado_final) == "4 piezas en 1 placa"
    # La vista dibuja tantas placas como dice el Resultado, también justo después de cambiar la cantidad.
    for cantidad in (2, 60, 2):
        valores_vista = {**org.VALORES, "cantidad": cantidad}
        dibujos = org.vista(valores_vista, sesion.doc.estado_final)
        piezas = [d for d in dibujos if hasattr(d, "discontinua") and not d.discontinua]
        assert len(piezas) == 2 * cantidad, (cantidad, len(piezas))      # P-701: un recuadro por pieza (son 2 piezas)
        dibujos = [d for d in dibujos if d not in piezas]
        placas = int(org.resumen(valores_vista, sesion.doc.estado_final).split(" en ")[1].split()[0])
        assert len(dibujos) == 2 * placas, (cantidad, placas, len(dibujos))
    # P-692: al llenar con otra pieza en la placa, se avisa que saca lugar.
    otra_sesion = api.Sesion()
    primera = pedir(otra_sesion, "create_box", length=40, width=40, height=5)["bodies_created"][0]["id"]
    pedir(otra_sesion, "create_box", length=40, width=40, height=5, x=100)
    hecho = api.llamar(otra_sesion, "plugin_organizador_3d__organizar", {"values": {"modo": "llenar", "cuerpos": [primera]}})
    assert "Las otras piezas le sacan lugar en la placa." in str(hecho), hecho
    # Con un aviso en vez de plan (Llenar sin pieza, más del máximo) la vista no deja las placas de antes.
    for aviso in ({"modo": "llenar"}, {"cantidad": org.LIMITE + 1}):
        org.vista({**org.VALORES, "cantidad": 60}, sesion.doc.estado_final)          # antes: 3 placas
        dibujos = org.vista({**org.VALORES, **aviso}, sesion.doc.estado_final)
        assert org.resumen({**org.VALORES, **aviso}, sesion.doc.estado_final).startswith("⚠"), aviso
        assert len(dibujos) == 2, (aviso, len(dibujos))

    def cuerpos():
        return sorted(c["name"] for c in pedir(sesion, "get_scene_info")["bodies"])

    def otra_vez(cantidad):
        r = pedir(sesion, "plugin_organizador_3d__organizar", values={"cantidad": cantidad})
        return r.get("result", r)["pieces"], cuerpos()

    # Correrlo de nuevo reacomoda: no duplica, sube y baja la cantidad, rehace una copia borrada y se deshace de una.
    primera = cuerpos()
    assert otra_vez(2) == (4, primera), cuerpos()
    for cantidad in (3, 1):
        total, nombres = otra_vez(cantidad)
        assert total == len(nombres) == 2 * cantidad, (cantidad, total, nombres)
    pedir(sesion, "undo")
    assert len(cuerpos()) == 6, cuerpos()
    pedir(sesion, "remove_bodies", bodies=next(c for c in cuerpos() if "copia" in c))
    assert otra_vez(3)[0] == 6 and len(cuerpos()) == 6, cuerpos()
    # Una copia hecha a mano (sin la marca) es una pieza más: no se borra.
    caja = next(c for c in pedir(sesion, "get_scene_info")["bodies"] if c["type"] == "solid" and "copia" not in c["name"])
    pedir(sesion, "move_body", body=caja["id"], translate=[0, 300, 0], copy=True)
    assert otra_vez(1)[0] == 3, cuerpos()
    # Una pieza que la persona nombró «X · copia 9» a mano, igual a una de las suyas, tampoco se borra.
    por_mano = pedir(sesion, "move_body", body=caja["id"], translate=[0, 600, 0], copy=True)["bodies_created"][0]["id"]
    pedir(sesion, "rename", target=por_mano, new_name=f"{caja['name']} · copia 9")
    assert otra_vez(1)[0] == 4 and f"{caja['name']} · copia 9" in cuerpos(), cuerpos()

    # B-2131: una copia del plugin que la persona renombra a mano ya es suya: al reacomodar no se borra.
    otra_vez(2)
    mia = next(c["id"] for c in pedir(sesion, "get_scene_info")["bodies"] if c["name"].endswith(" · copia 1"))
    pedir(sesion, "rename", target=mia, new_name="Mia")
    otra_vez(1)
    assert "Mia" in cuerpos(), cuerpos()

    # B-2132: lo que no se eligió ocupa su lugar: la pieza elegida no queda encima.
    sesion = api.Sesion()
    elegida = pedir(sesion, "create_box", length=40, width=20, height=5, x=300)
    pedir(sesion, "create_box", length=60, width=60, height=8)
    pedir(sesion, "plugin_organizador_3d__organizar", values={"cantidad": 1, "cuerpos": [next(c["id"] for c in pedir(sesion, "get_scene_info")["bodies"] if c["bounding_box"]["max"][0] - c["bounding_box"]["min"][0] == 40)]})
    a, b = [c["bounding_box"] for c in sorted(pedir(sesion, "get_scene_info")["bodies"], key=lambda c: c["bounding_box"]["max"][0] - c["bounding_box"]["min"][0])]
    assert elegida and (a["max"][0] <= b["min"][0] or b["max"][0] <= a["min"][0] or a["max"][1] <= b["min"][1] or b["max"][1] <= a["min"][1]), (a, b)

    # Sin nada anotado en el archivo no se borra NADA: una «X · copia 2» hecha a mano (igual a X) sobrevive.
    sesion = api.Sesion()
    base = pedir(sesion, "create_box", length=40, width=20, height=5)
    caja = next(c for c in pedir(sesion, "get_scene_info")["bodies"])
    manual = pedir(sesion, "move_body", body=caja["id"], translate=[0, 100, 0], copy=True)["bodies_created"][0]["id"]
    pedir(sesion, "rename", target=manual, new_name=f"{caja['name']} · copia 2")
    assert base and otra_vez(1)[0] == 2 and f"{caja['name']} · copia 2" in cuerpos(), cuerpos()

    # «Resultado» cuenta lo que queda: con una copia movida a mano cuenta como una de las pedidas, igual que al aceptar; y Ctrl+Z.
    sesion = api.Sesion()
    pedir(sesion, "create_box", length=40, width=20, height=5)
    otra_vez(2)
    org._ANOTADO[0] = pedir(sesion, "get_plugin_data", plugin="organizador_3d")["data"].get("copias")
    assert org.resumen({**org.VALORES, "cantidad": 2}, sesion.doc.estado_final) == "2 piezas en 1 placa"
    movida = next(c["id"] for c in pedir(sesion, "get_scene_info")["bodies"] if c["name"].endswith(" · copia 1"))
    pedir(sesion, "move_body", body=movida, translate=[0, 300, 0])
    previsto = org.resumen({**org.VALORES, "cantidad": 2}, sesion.doc.estado_final)
    assert previsto == "2 piezas en 1 placa", previsto
    assert otra_vez(2)[0] == 2 and len(cuerpos()) == 2, cuerpos()
    pedir(sesion, "undo")
    pedir(sesion, "undo")
    assert len(cuerpos()) == 2, cuerpos()

    # Borrada la original, sus copias pasan a ser piezas y correrlo dos veces no las multiplica. Y el renglón «Resultado»
    # de la tarjeta dice lo mismo que sale al aceptar.
    sesion = api.Sesion()
    pedir(sesion, "create_box", length=40, width=20, height=5)
    assert org.resumen({**org.VALORES, "cantidad": 3}, sesion.doc.estado_final) == "3 piezas en 1 placa"
    assert otra_vez(2)[0] == 2
    pedir(sesion, "remove_bodies", bodies=next(c for c in cuerpos() if "copia" not in c))
    assert otra_vez(2)[0] == 2
    assert otra_vez(2)[0] == 2 and len(cuerpos()) == 2, cuerpos()

    # «Piezas» (solo algunas): las copias de las demás conservan su nota y la vuelta siguiente no las duplica.
    sesion = api.Sesion()
    pedir(sesion, "create_box", length=40, width=20, height=5)
    pedir(sesion, "create_box", length=30, width=30, height=8, x=300)
    pedir(sesion, "plugin_organizador_3d__organizar", values={"cantidad": 2})
    primera_pieza = next(c["id"] for c in pedir(sesion, "get_scene_info")["bodies"] if "copia" not in c["name"])
    assert len(cuerpos()) == 4, cuerpos()
    for valores in ({"cantidad": 2, "cuerpos": [primera_pieza]}, {"cantidad": 2}):
        pedir(sesion, "plugin_organizador_3d__organizar", values=valores)
        assert len(cuerpos()) == 4, (valores, cuerpos())

    # B-2568: cambiar una medida del original arrastra a sus copias; siguen siendo del plugin: 4 piezas, no 16.
    sesion = api.Sesion()
    paso = pedir(sesion, "create_box", length=60, width=40, height=10, name="Caja")
    pedidas = ["Caja", "Caja · copia 1", "Caja · copia 2", "Caja · copia 3"]
    assert paso and otra_vez(4) == (4, pedidas), cuerpos()
    pedir(sesion, "edit_feature", feature="op1", params={"length": 100})
    for _ in range(2):
        assert otra_vez(4) == (4, pedidas), cuerpos()

    # B-2568: una copia que la persona subió 25 mm no se mueve ni se borra, cuenta como una de las 3 y se avisa.
    sesion = api.Sesion()
    pedir(sesion, "create_box", length=60, width=40, height=10, name="Caja")
    otra_vez(3)
    def ficha(nombre):
        return next(c for c in pedir(sesion, "get_scene_info")["bodies"] if c["name"] == nombre)
    subida = ficha("Caja · copia 1")["id"]
    pedir(sesion, "move_body", body=subida, translate=[0, 0, 25])
    antes = ficha("Caja · copia 1")["bounding_box"]
    for _ in range(2):
        r = api.llamar(sesion, "plugin_organizador_3d__organizar", {"values": {"cantidad": 3}})
        assert r["ok"] and cuerpos() == pedidas[:3], (r, cuerpos())
        assert ficha("Caja · copia 1")["id"] == subida and ficha("Caja · copia 1")["bounding_box"] == antes
        assert any("Caja · copia 1" in a for a in r.get("avisos", ())), r
    # Pedir menos de las que hay cambiadas: se conservan igual.
    assert otra_vez(1) == (2, pedidas[:2]), cuerpos()

    # Llenar la placa dos veces seguidas deja la misma cantidad.
    sesion = api.Sesion()
    pedir(sesion, "create_box", length=40, width=40, height=5)
    for vuelta in (1, 2):
        inicio = time.perf_counter()
        r = pedir(sesion, "plugin_organizador_3d__organizar", values={"modo": "llenar"})
        total = r.get("result", r)["pieces"]
        assert total == len(cuerpos()) == 36, (vuelta, total, len(cuerpos()))
        boceto = [b for b in pedir(sesion, "get_scene_info")["sketches"] if b["name"] == org.NOMBRE_PLACAS]
        assert len(boceto) == 1, boceto
        print(f"llenar, vuelta {vuelta}: {total} piezas en {time.perf_counter() - inicio:.1f} s")

    # B-2569: el hueco más grande de la tarjeta y muchas piezas distintas, con el tope de memoria del plugin.
    sesion = api.Sesion()
    pedir(sesion, "create_box", length=20, width=20, height=5)
    hecho = pedir(sesion, "plugin_organizador_3d__organizar", values={"impresora": "a1_mini", "cantidad": 2, "separacion": 50})
    assert hecho.get("result", hecho)["pieces"] == 2, hecho
    sesion = api.Sesion()
    for k in range(100):
        pedir(sesion, "create_box", length=8 + k * 7 % 33, width=8 + k * 11 % 31, height=3 + k % 17, x=k % 15 * 45, y=k // 15 * 45)
    hecho = pedir(sesion, "plugin_organizador_3d__organizar", values={"impresora": "a1"})
    assert hecho.get("result", hecho)["pieces"] == 100, hecho


# UX-1: a la vista, 5 controles como mucho en cada modo (los 5 primeros campos, más los de a_la_vista).
primeros = [c for c in org.CAMPOS if not c[3].get("a_la_vista")][:5]
for modo in ("cantidad", "llenar"):
    vistos = [c[0] for c in primeros + [c for c in org.CAMPOS if c[3].get("a_la_vista")]
              if all(modo in ([v] if isinstance(v, str) else v) for k, v in c[3].get("visible_si", {}).items() if k == "modo")]
    assert len(vistos) <= 5, (modo, vistos)
assert "margen" not in [c[0] for c in primeros]


# En Linux el plugin aislado tiene su propio /tmp: la carpeta de la prueba va en el home, que sí ve.
with TemporaryDirectory(ignore_cleanup_errors=True, dir=None if sys.platform == "win32" else Path.home()) as temporal:
    de_punta_a_punta(Path(temporal))
print("OK")

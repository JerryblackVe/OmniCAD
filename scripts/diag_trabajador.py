# -*- coding: utf-8 -*-
"""B-1045 (VEL-24): qué tenía el proceso aparte al llegar cada pedido, sin caché de apertura y con ella.

    clon/.venv/Scripts/python.exe scripts/diag_trabajador.py "ruta/paleta lucia.omnicad" [--boceto Boceto4] [--mm 2]
    clon/.venv/bin/python scripts/diag_trabajador.py --sintetico          # sin proyecto

Corre `medir_unir.py` dos veces sobre el mismo archivo con una caché de apertura temporal (la primera vacía, la
segunda con la que dejó la primera; la caché real y el resto de los datos de la app no se tocan) y, por cada pedido al trabajador, imprime cómo estaba (documento ya
armado, pasos en memoria, caras con malla) y en qué se fue el tiempo. No toca la app: envuelve el proceso hijo."""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

AQUI = Path(__file__).resolve()
sys.path.insert(0, str(AQUI.parent.parent / "clon"))
sys.path.insert(0, str(AQUI.parent))


def apartar_cache():
    """La caché de apertura (y sus mallas), en la carpeta de la corrida."""
    from omnicad.io_archivos import proyecto
    proyecto.carpeta_datos = lambda: Path(os.environ["OMNICAD_DIAG_DATOS"])


def hijo(argv):
    """El proceso aparte de siempre, con cada tarea anotada."""
    from omnicad.nucleo import aislado, geometria as geo
    from omnicad.timeline import calculo_aislado
    from omnicad.timeline.operaciones import Operacion

    apartar_cache()
    partes = []                                     # (nombre, ms) de lo que hizo el pedido en curso

    def cronometrar(objeto, nombre, rotulo=None):
        original = getattr(objeto, nombre)

        def medido(*args, **kwargs):
            t = time.perf_counter()
            try:
                return original(*args, **kwargs)
            finally:
                texto = rotulo(*args) if rotulo else nombre
                partes.append((texto, round((time.perf_counter() - t) * 1000)))

        setattr(objeto, nombre, medido)

    cronometrar(Operacion, "calcular", lambda op, *a: f"paso {op.TIPO}")
    # Unir entra por `_booleana` (pegado), no por `booleano`; lo demás de un paso es casi siempre revisar el resultado
    for nombre in ("booleano", "_booleana", "_brepcheck_estable"):
        cronometrar(geo, nombre)
    for nombre in ("_empaquetar", "_mallar_juntos", "_mallas_repartidas", "_codificar"):
        cronometrar(calculo_aislado, nombre)

    def estado():
        from OCP.BRep import BRep_Tool
        from OCP.TopLoc import TopLoc_Location

        from omnicad.nucleo.render_cpu import es_malla
        doc = aislado.documento_vivo
        if doc is None:
            return {"documento": "no"}
        caras = [c for cuerpo in doc.estado_final.cuerpos.values() if not es_malla(cuerpo.forma)
                 for c in geo.caras(cuerpo.forma)]
        con_malla = sum(BRep_Tool.Triangulation_s(c, TopLoc_Location()) is not None for c in caras)
        return {"documento": f"{len(doc.operaciones)} pasos", "en memoria": len(doc._memo),
                "caras con malla": f"{con_malla}/{len(caras)}"}

    def envolver(tarea, funcion):
        def con_registro(**args):
            partes.clear()
            antes = estado()
            receta = args.get("receta")
            if isinstance(receta, dict) and aislado.documento_vivo is not None:
                suya = aislado.documento_vivo.a_dict()
                antes["receta igual"] = suya == receta
                if suya != receta:                       # qué claves, y en cuántos pasos, difieren
                    antes["distinta en"] = sorted(k for k in {*suya, *receta} if suya.get(k) != receta.get(k))
                    pasos = zip(suya.get("operaciones", []), receta.get("operaciones", []), strict=False)
                    antes["pasos distintos"] = [(i, y.get("tipo"), sorted(k for k in {*x, *y} if x.get(k) != y.get(k)))
                                                for i, (x, y) in enumerate(pasos) if x != y][:5]
            if "previa" in args:
                antes["previa"] = args["previa"]
            inicio, t = time.time(), time.perf_counter()
            try:
                return funcion(**args)
            finally:
                sumas = {}
                for nombre, ms in partes:
                    sumas[nombre] = sumas.get(nombre, 0) + ms
                linea = {"a las": round(inicio, 2), "pid": os.getpid(), "tarea": tarea, "al llegar": antes,
                         "ms": round((time.perf_counter() - t) * 1000),
                         "partes": {n: ms for n, ms in sumas.items() if ms >= 20}, "al terminar": estado()}
                with open(os.environ["OMNICAD_DIAG_LOG"], "a", encoding="utf-8") as f:
                    f.write(json.dumps(linea, ensure_ascii=False) + "\n")

        return con_registro

    for tarea, funcion in list(aislado._TAREAS_JSON.items()):
        aislado._TAREAS_JSON[tarea] = envolver(tarea, funcion)
    aislado.atarse_al_padre()
    return aislado.principal(argv)


def medir(argv):
    """`medir_unir.py` de siempre, con el proceso hijo envuelto."""
    from omnicad.nucleo import aislado

    apartar_cache()
    aislado._comando = lambda tarea, carpeta: [sys.executable, str(AQUI), "--hijo", tarea, str(carpeta)]
    import medir_unir

    sys.argv = ["medir_unir.py", *argv]
    medir_unir.main()


def main(argv):
    sys.stdout.reconfigure(errors="replace")       # consola de Windows
    carpeta = Path(tempfile.mkdtemp(prefix="diag_trabajador_"))
    if "--sintetico" in argv:                       # el mismo archivo las dos veces, si no la caché no vale
        import medir_unir
        ruta = carpeta / "sintetico.omnicad"
        medir_unir.sintetico(str(ruta))
        argv = [str(ruta)] + [a for a in argv if a != "--sintetico"]
    salida = []
    for rotulo in ("SIN caché de apertura", "CON caché de apertura"):
        registro = carpeta / f"{len(salida)}.jsonl"
        entorno = dict(os.environ, OMNICAD_DIAG_DATOS=str(carpeta / "datos"), OMNICAD_DIAG_LOG=str(registro),
                       PYTHONIOENCODING="utf-8")
        inicio = time.time()
        r = subprocess.run([sys.executable, str(AQUI), "--medir", *argv], env=entorno, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        lineas = [f"===== {rotulo} =====", r.stdout.strip()]
        if r.returncode:
            lineas.append(f"⚠ terminó con {r.returncode}:\n{r.stderr.strip()[-2000:]}")
        lineas.append("--- pedidos al proceso aparte (segundos desde que arrancó la corrida) ---")
        for texto in registro.read_text(encoding="utf-8").splitlines() if registro.exists() else []:
            d = json.loads(texto)
            lineas.append(f"  {d['a las'] - inicio:6.1f} s  pid {d['pid']}  {d['tarea']}: {d['ms']} ms\n"
                          f"           al llegar {d['al llegar']}\n           partes {d['partes']}\n"
                          f"           al terminar {d['al terminar']}")
        salida.append("\n".join(lineas))
        print(salida[-1], flush=True)
    informe = carpeta / "diag_trabajador.txt"
    informe.write_text("\n\n".join(salida) + "\n", encoding="utf-8")
    print(f"\ninforme: {informe}")
    return 0


if __name__ == "__main__":
    modo, resto = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("", [])
    if modo == "--hijo":
        sys.exit(hijo(resto))
    sys.exit(medir(resto) if modo == "--medir" else main(sys.argv[1:]))

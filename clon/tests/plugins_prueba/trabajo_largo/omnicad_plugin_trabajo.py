"""Ejemplo de trabajo largo con avance y cancelar (SDK 1.43).

- Trabajo «contar»: cuenta los primos hasta un tope, avisa cómo va y se corta al cancelar. Corre en un hilo, sin el
  diseño: solo calcula y devuelve un dict.
- Acción «aplicar»: lee el resultado con `get_plugin_job` y levanta una caja de ese alto (aplicarlo es un paso de
  deshacer, como cualquier acción)."""
import time

from omnicad import sdk

plugin = sdk.Plugin(sdk.VERSION_API, sdk_minimo="1.43", descripcion="Un trabajo largo con avance y cancelar.")


@plugin.trabajo("contar", "Contar primos", [("tope", "Contar hasta", "entero", {"minimo": 2, "maximo": 100000}),
                                           ("pausa", "Pausa por paso (ms)", "entero", {"minimo": 0, "maximo": 1000})],
                ayuda="Cuenta los primos hasta un tope, con avance; cancelable.", valores={"tope": 200, "pausa": 5})
def contar(trabajo, v):
    primos = 0
    for n in range(2, v["tope"] + 1):
        primos += all(n % d for d in range(2, int(n ** 0.5) + 1))
        if n % 10 == 0:                       # avisar cada tanto: es también donde corta si se canceló
            trabajo.avance(n / v["tope"], f"{primos} primos hasta {n}")
            time.sleep(v["pausa"] / 1000)
    return {"primos": primos}


@plugin.accion("aplicar", "Aplicar el conteo", [("job", "Trabajo", "texto")], ayuda="Levanta una caja de tantos mm como primos.",
               valores={"job": ""})
def aplicar(sesion, v):
    r = sdk.llamar(sesion, "get_plugin_job", {"job": v["job"]})
    if r["state"] != "done":
        raise ValueError(f"El trabajo {v['job']} no terminó ({r['state']})")
    sdk.llamar(sesion, "create_box", {"length": "10 mm", "width": "10 mm", "height": f"{r['result']['primos']} mm"})

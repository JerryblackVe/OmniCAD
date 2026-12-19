# -*- coding: utf-8 -*-
"""Diario del solver de bocetos (P-22b): graba cada llamada de `solver.resolver` y la reproduce después.

Cada línea del archivo `.jsonl` es una llamada: el boceto ANTES de resolver, los valores de las cotas, las opciones y
lo que devolvió el solver (estado, grados de libertad, residuo). Sirve de corpus para comparar el solver de Python con
el de Rust (docs/plan_rust.md §6, punto 3) y para repetir un caso en el que algo salió mal.

- No graba los eventos de arrastre (`arrastrado`): son cientos por segundo y no se resuelven sin su `previo`.
- Un fallo del diario (disco lleno, ruta que no se puede escribir) lo apaga solo y se ve en `estado()`: nunca
  rompe el dibujo.
- Sin Qt y sin importar el solver al cargar (el solver es quien lo importa).
"""
import json
import time
from pathlib import Path

TOPE_LLAMADAS = 5000          # el diario se detiene solo al llegar acá (~ decenas de MB con bocetos grandes)
TOLERANCIA_REPRODUCIR = 1e-6  # mm: residuo máximo que se acepta como «el mismo» al reproducir

_ruta = None
_grabadas = 0
_error = ""


def activo():
    return _ruta is not None


def iniciar(ruta, sobrescribir=True):
    """Empieza a grabar en `ruta` (`.jsonl`). Con `sobrescribir=False` agrega al final de un diario existente."""
    global _ruta, _grabadas, _error
    p = Path(ruta)
    p.parent.mkdir(parents=True, exist_ok=True)
    if sobrescribir:
        p.write_text("", encoding="utf-8")
    _ruta, _grabadas, _error = p, 0, ""
    return p


def detener():
    """Deja de grabar. Devuelve cuántas llamadas se grabaron."""
    global _ruta
    n, _ruta = _grabadas, None
    return n


def estado():
    return {"activo": activo(), "ruta": str(_ruta) if _ruta else "", "llamadas": _grabadas, "error": _error}


def entrada(boceto, valores_cotas, menor_cambio, quieta, tangentes):
    """El pedido al solver, antes de resolver (el boceto se modifica en el lugar). None si no hay que grabar."""
    try:
        return {"boceto": boceto.a_dict(), "valores": {str(k): v for k, v in (valores_cotas or {}).items()},
                "menor_cambio": bool(menor_cambio), "quieta": quieta,
                "tangentes": [list(t) for t in tangentes or ()]}
    except Exception as e:   # noqa: BLE001 — el diario nunca rompe la resolución
        _apagar(e)
        return None


def anotar(pedido, resultado, segundos):
    """Agrega la llamada al archivo con lo que devolvió el solver."""
    global _grabadas
    if pedido is None or _ruta is None:
        return
    try:
        pedido["resultado"] = {"estado": resultado.estado, "gdl": resultado.gdl, "residuo": resultado.residuo_max,
                               "mensaje": resultado.mensaje, "ms": round(segundos * 1000, 3)}
        with _ruta.open("a", encoding="utf-8") as f:
            f.write(json.dumps(pedido, separators=(",", ":")) + "\n")
        _grabadas += 1
        if _grabadas >= TOPE_LLAMADAS:
            detener()
    except Exception as e:   # noqa: BLE001
        _apagar(e)


def _apagar(e):
    global _ruta, _error
    _ruta, _error = None, f"{type(e).__name__}: {e}"


def reproducir(ruta, tolerancia=TOLERANCIA_REPRODUCIR):
    """Vuelve a resolver cada llamada del diario y compara con lo grabado.

    Devuelve {"llamadas", "coinciden", "diferencias": [{"n", "campo", "grabado", "ahora"}], "ms_grabado", "ms_ahora"}.
    Coincide si el estado es igual, los grados de libertad son iguales y el residuo de los dos queda bajo `tolerancia`.
    Mientras reproduce, el diario activo se pausa (no se graba a sí mismo)."""
    global _ruta
    from . import solver
    from .boceto import Boceto
    pausado, _ruta = _ruta, None
    try:
        dif, coinciden, n, ms_ant, ms_ahora = [], 0, 0, 0.0, 0.0
        with Path(ruta).open(encoding="utf-8") as f:
            for n, linea in enumerate((x for x in f if x.strip()), 1):
                p = json.loads(linea)
                b = Boceto.desde_dict(p["boceto"])
                t0 = time.perf_counter()
                r = solver.resolver(b, {int(k): v for k, v in p["valores"].items()}, menor_cambio=p["menor_cambio"],
                                    quieta=p["quieta"], tangentes=tuple(tuple(t) for t in p["tangentes"]))
                ms_ahora += (time.perf_counter() - t0) * 1000
                g = p["resultado"]
                ms_ant += g.get("ms", 0.0)
                malos = [(c, g[c], a) for c, a in (("estado", r.estado), ("gdl", r.gdl)) if g[c] != a]
                if r.ok and g["estado"] == "ok" and r.residuo_max > tolerancia:
                    malos.append(("residuo", g["residuo"], r.residuo_max))
                if malos:
                    dif += [{"n": n, "campo": c, "grabado": a, "ahora": d} for c, a, d in malos]
                else:
                    coinciden += 1
        return {"llamadas": n, "coinciden": coinciden, "diferencias": dif,
                "ms_grabado": round(ms_ant, 1), "ms_ahora": round(ms_ahora, 1)}
    finally:
        _ruta = pausado

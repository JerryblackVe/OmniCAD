"""Grilla y control de presupuesto: sin Qt, CAD ni motor nativo."""
from types import SimpleNamespace

import pytest

from omnicad import sdk_barrido_nativo as b

DECL = {"pasos": {"type": "int"}, "factor": {"type": "float"}}
BASE = {"pasos": 1, "factor": 1.0}


def validar(n, d, v):
    if d["type"] == "int" and type(v) is not int or d["type"] == "float" and type(v) not in (int, float):
        raise ValueError(n)
    return str(v) if d["type"] == "int" else repr(float(v))


def plan(grilla, n=20, s=300):
    return b.planificar(DECL, BASE, grilla, n, s, validar)


def test_producto_y_defaults():
    assert plan({"pasos": [1, 2], "factor": [3, 4]}) == [
        {"pasos": 1, "factor": 3}, {"pasos": 1, "factor": 4},
        {"pasos": 2, "factor": 3}, {"pasos": 2, "factor": 4}]
    assert plan({"pasos": [3]}) == [{"pasos": 3, "factor": 1.0}]


@pytest.mark.parametrize("grilla,n,s", [({}, 20, 300), ({"otro": [1]}, 20, 300),
    ({"pasos": []}, 20, 300), ({"pasos": 1}, 20, 300), ({"pasos": [True]}, 20, 300),
    ({"factor": [1, 1.0]}, 20, 300), ({"pasos": [1, 2]}, 1, 300),
    ({"pasos": [1]}, 51, 300), ({"pasos": [1]}, True, 300),
    ({"pasos": [1]}, 20, 0), ({"pasos": [1]}, 20, 3601), ({"pasos": [1]}, 20, True)])
def test_rechazo(grilla, n, s):
    with pytest.raises(ValueError):
        plan(grilla, n, s)


@pytest.mark.parametrize("v", [None, True, "5", float("nan"), float("inf"), {}, 10**400])
def test_medida_invalida(v):
    with pytest.raises(ValueError, match="finito"):
        b.valor_objetivo({"error": v}, "error")


def test_medida():
    assert b.valor_objetivo({"error": 0}, "error") == 0
    assert b.valor_objetivo({"error": -1.25}, "error") == -1.25


def ejecutar(control, al_lanzar=None, al_publicar=None):
    filas = []

    def publicar(fila, nueva):
        if nueva:
            filas.append(dict(fila))
        else:
            filas[-1] = dict(fila)
        if al_publicar:
            al_publicar(fila)

    def lanzar(args, control):
        if al_lanzar:
            al_lanzar(args, control)
        return SimpleNamespace(id=str(args["pasos"]), estado="listo", mensaje="", args=args)

    estado = b.recorrer(plan({"pasos": [1, 2, 3, 4, 5]}), control, lanzar,
                        lambda t: (t.args["pasos"] - 3)**2, publicar)
    return estado, filas


def test_optimo_y_empate():
    estado, filas = ejecutar(b.Control(300))
    assert estado == "listo" and len(filas) == 5
    assert b.mejor(filas, "min")["args"]["pasos"] == 3
    assert b.mejor(filas, "min")["value"] == 0
    assert b.mejor(filas, "max")["args"]["pasos"] == 1
    assert b.mejor([], "min") is None


def test_cancelar_conserva_filas():
    c = b.Control(300)
    estado, filas = ejecutar(c, al_publicar=lambda f: c.set() if f["state"] == "listo" and f["job"] == "2" else None)
    assert estado == "cancelado" and [f["job"] for f in filas] == ["1", "2"]
    assert b.mejor(filas, "min")["value"] == 1


def test_tiempo_conserva_filas():
    reloj = [0]
    c = b.Control(2, lambda: reloj[0])
    def publicar(f):
        if f["state"] == "listo" and f["value"] is not None:
            reloj[0] += 1
    estado, filas = ejecutar(c, al_publicar=publicar)
    assert estado == "tiempo" and len(filas) == 2


def test_fallo_lanzamiento_no_pierde_resultados():
    def lanzar(args, _):
        if args["pasos"] == 2:
            raise PermissionError("Revocado")
    estado, filas = ejecutar(b.Control(300), al_lanzar=lanzar)
    assert estado == "fallido" and filas[0]["value"] == 4 and filas[1]["job"] is None


def test_cancelar_motor_activo():
    c = b.Control(300)
    filas = []
    class Motor:
        id, estado, mensaje = "1", "en_cola", ""
        def cancelar(self):
            self.estado = "cancelado"
        def esperar(self, _):
            c.set()
    motor = Motor()
    def publicar(f, nueva):
        if nueva:
            filas.append(dict(f))
        else:
            filas[-1] = dict(f)
    assert b.recorrer(plan({"pasos": [1, 2]}), c, lambda *_: motor, lambda _: 0, publicar) == "cancelado"
    assert len(filas) == 1 and filas[0]["state"] == "cancelado"


def test_medida_fallida_continua():
    filas = []
    def publicar(f, nueva):
        if nueva:
            filas.append(dict(f))
        else:
            filas[-1] = dict(f)
    def lanzar(args, _):
        return SimpleNamespace(id=str(args["pasos"]), estado="listo", mensaje="", args=args)
    def medir(t):
        return b.valor_objetivo({"error": None if t.id == "1" else 5}, "error")
    assert b.recorrer(plan({"pasos": [1, 2]}), b.Control(300), lanzar, medir, publicar) == "listo"
    assert filas[0]["state"] == "sin_medida" and b.mejor(filas, "min")["value"] == 5

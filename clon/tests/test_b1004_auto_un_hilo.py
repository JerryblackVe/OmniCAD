"""B-1004: AutoConstrain hace miles de productos chicos (`_GradosAuto`); con los hilos de OpenBLAS sin tope y la
máquina cargada, un boceto de 376 entidades tardaba 27,9 s en vez de 1,1 s. Todo AutoConstrain corre con un hilo."""
from omnicad import hilos_blas
from omnicad.restricciones import Boceto
from omnicad.restricciones import solver


def test_autoconstrain_cuenta_con_un_solo_hilo_de_openblas(monkeypatch):
    b = Boceto()
    b.agregar_rectangulo((0, 0), (20, 15))
    b.agregar_circulo(b.agregar_punto(10, 7), 4)
    profundidades = []
    original = solver._GradosAuto.__call__

    def anotar(self, *a, **k):
        profundidades.append(hilos_blas._estado["profundidad"])
        return original(self, *a, **k)
    monkeypatch.setattr(solver._GradosAuto, "__call__", anotar)
    assert solver.auto_restringir(b)
    assert profundidades and min(profundidades) >= 1
    assert hilos_blas._estado["profundidad"] == 0          # al salir, los hilos de antes

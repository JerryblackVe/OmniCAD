# -*- coding: utf-8 -*-
"""B-2056: con la PC cargada el resultado no cambia: esperar CPU no gasta el presupuesto de reintentos de una booleana."""
import itertools

from omnicad.nucleo import geometria as geo


def test_los_reintentos_de_una_booleana_no_se_cortan_por_esperar_cpu(monkeypatch):
    reloj = itertools.count(0.0, 10.0)                    # cada mirada: 10 s de pared…
    monkeypatch.setattr(geo.time, "monotonic", lambda: next(reloj))
    monkeypatch.setattr(geo.time, "process_time", lambda: 0.0)      # …sin que el proceso haya trabajado nada
    pasadas = []
    monkeypatch.setattr(geo, "_booleana", lambda *a, **k: pasadas.append(1) or (geo.caja(1, 1, 1), ()))
    monkeypatch.setattr(geo, "_problema_booleana",
                        lambda *a, **k: None if len(pasadas) == 8 else (1, "2 libres", 2))
    a, b = geo.caja(10, 10, 10), geo.caja(5, 5, 5)
    assert geo._booleana_verificada(a, b, "unir", None, None) is not None
    assert len(pasadas) == 8             # con el reloj solo, se cortaba tras la primera

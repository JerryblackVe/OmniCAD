# -*- coding: utf-8 -*-
"""P-99: CPU del hilo principal por clic de perfil en Extruir (ventana real offscreen).
Desde clon/: OMNICAD_CODIGO=$PWD python ../scripts/medir_clic_perfil.py <archivo.omnicad> [perfil]
Con `perfil` imprime el cProfile del clic 12."""
import cProfile, io, os, pstats, sys, time
sys.path.insert(0, os.environ["OMNICAD_CODIGO"])
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "prueba_ui"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
import arnes as A
from omnicad.api.sesion import Sesion
from omnicad.timeline.operaciones import OpBoceto
from omnicad.ui import ventana as mod_ventana
from omnicad.ui.preferencias import Preferencias

app = QApplication.instance() or QApplication([])
v = mod_ventana.VentanaPrincipal(prefs=Preferencias(QSettings(os.path.join(os.environ.get("TEMP", "/tmp"), "p99.ini"), QSettings.IniFormat)))
v.show()
v.abrir_ruta(sys.argv[1], preguntar=False)
A.esperar(500)
s = Sesion(); s.doc = v.doc
bol = [o for o in v.doc.operaciones if isinstance(o, OpBoceto)][0].nombre
p = A.abrir(v, "extruir"); p.set_valor("distancia", "3 mm")
res = []
for i in range(16):
    h = A.hit_perfil(v, s, bol, i)
    pr = cProfile.Profile() if i == 11 and sys.argv[2:3] == ["perfil"] else None
    c0 = time.thread_time()
    if pr: pr.enable()
    A.elegir(p, "perfiles", h)
    QTest.qWait(600)
    if pr:
        pr.disable(); o = io.StringIO(); pstats.Stats(pr, stream=o).sort_stats("cumulative").print_stats(30); print(o.getvalue()[:6000])
    res.append((time.thread_time() - c0) * 1e3)
    print(f"clic {i+1}: cpu hilo ppal {res[-1]:.0f} ms", flush=True)
print("ultimos 5, media CPU ms: %.0f" % (sum(res[-5:]) / 5))

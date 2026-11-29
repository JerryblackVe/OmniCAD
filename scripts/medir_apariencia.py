# -*- coding: utf-8 -*-
"""FL-8c: tiempo de la 1.ª vista de Preferencias › Apariencia, por etapa (ventana real offscreen).
Desde clon/: OMNICAD_CODIGO=$PWD python ../scripts/medir_apariencia.py [sin_hoja]"""
import os, sys, time
sys.path.insert(0, os.environ["OMNICAD_CODIGO"])
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from omnicad.ui import ventana as mod_ventana, preferencias as P
from omnicad.ui.preferencias import Preferencias

app = QApplication.instance() or QApplication([])
v = mod_ventana.VentanaPrincipal(prefs=Preferencias(QSettings(os.path.join(os.environ.get("TEMP", "/tmp"), "fl8c.ini"), QSettings.IniFormat)))
v.show(); QTest.qWait(500)
print("hoja de estilo global: %d caracteres" % len(app.styleSheet()))
if sys.argv[1:2] == ["sin_hoja"]:
    app.setStyleSheet(""); QTest.qWait(200)
d = P.DialogoPreferencias(v.prefs, v) if hasattr(P, "DialogoPreferencias") else None
d.show(); QTest.qWait(500)
indice = d._indice_de_clave["interfaz/perfil"]
t = time.perf_counter(); d._armar(indice); t1 = (time.perf_counter() - t) * 1e3
t = time.perf_counter(); d.pila.setCurrentIndex(indice); QTest.qWait(1); t2 = (time.perf_counter() - t) * 1e3
print(f"armar página Apariencia {t1:.0f} ms; mostrarla {t2:.0f} ms")
# por pieza (cada una en una página vacía, ya con la hoja puesta)
from PySide6.QtWidgets import QWidget, QVBoxLayout
cont = QWidget(); cont.setLayout(QVBoxLayout()); d.pila.addWidget(cont)
def tiempo(nombre, fabrica):
    t = time.perf_counter(); w = fabrica()
    if not isinstance(w, QWidget):
        l = w; w = QWidget(); w.setLayout(l)
    cont.layout().addWidget(w); QTest.qWait(1)
    print(f"  {nombre}: {(time.perf_counter() - t) * 1e3:.0f} ms")
tiempo("combo de fuentes", lambda: P._combo_fuentes(v.prefs["interfaz/fuente"]))
tiempo("2.º combo de fuentes", lambda: P._combo_fuentes(v.prefs["boceto/fuente_cotas"], "La de la interfaz"))
tiempo("combo de temas", lambda: P._combo_temas(v.prefs["general/tema"]))
c = P._combo_temas(v.prefs["general/tema"])
tiempo("SelectorTemas", lambda: P.SelectorTemas(c))
tiempo("CampoColor", lambda: P.CampoColor("texto", "", "Color"))
tiempo("acciones_tema", d._acciones_tema)
tiempo("acciones_apariencia", d._acciones_apariencia)
from PySide6.QtWidgets import QSlider, QLabel
from PySide6.QtCore import Qt
tiempo("slider+etiqueta", lambda: (lambda w: (w.setLayout(__import__("PySide6.QtWidgets", fromlist=["QHBoxLayout"]).QHBoxLayout()), w.layout().addWidget(QSlider(Qt.Horizontal)), w.layout().addWidget(QLabel("100 %")), w)[-1])(QWidget()))
tiempo("_EtiquetaFila", lambda: P._EtiquetaFila("Tamaño del texto"))
def sin_hoja_propia():
    c = P._combo_fuentes(v.prefs["interfaz/fuente"]); c.setStyleSheet(""); return c
tiempo("combo de fuentes (hoja propia vacía, ya creado)", sin_hoja_propia)
import re
_src = open(P.__file__, encoding="utf8").read()

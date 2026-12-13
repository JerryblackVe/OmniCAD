"""P-506 · Avance y cancelar de los trabajos largos de los plugins (`@plugin.trabajo`), en la barra del timeline.

Una fila: el título, la barra de avance y «Cancelar»; el texto del trabajo va en el tooltip. Con varios trabajos
muestra el primero y cuántos más hay. Al terminar deja un aviso: terminó, falló (con el motivo) o se canceló."""
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QPushButton, QWidget

from .. import sdk_trabajos as trabajos

_FINALES = {trabajos.LISTO: "terminó", trabajos.CANCELADO: "se canceló", trabajos.FALLO: "falló"}
_PAUSA = 4          # sin trabajos, se pregunta cada 4 vueltas del reloj (los plugins aislados contestan por su proceso)


class BarraTrabajos(QWidget):
    def __init__(self, ventana):
        super().__init__(ventana)
        self.ventana = ventana
        self._vistos = {}            # id → título de los que vimos corriendo
        self._activos = []           # lo último que se supo, para el botón Cancelar
        self._futuro, self._vuelta = None, 0
        self._hilos = ThreadPoolExecutor(max_workers=2, thread_name_prefix="trabajos-plugins")   # nunca en el hilo de la ventana
        fila = QHBoxLayout(self)
        fila.setContentsMargins(0, 0, 6, 0)
        self.texto = QLabel(maximumWidth=180)
        self.barra = QProgressBar(textVisible=False, maximumWidth=120, maximumHeight=12)
        self.barra.setRange(0, 100)
        self.cancelar = QPushButton("Cancelar", toolTip="Corta el trabajo del plugin")
        self.cancelar.clicked.connect(self._cancelar)
        for w in (self.texto, self.barra, self.cancelar):
            fila.addWidget(w)
        self.hide()
        self._reloj = QTimer(self)
        self._reloj.timeout.connect(self.actualizar)
        self._reloj.start(300)

    def _cancelar(self):
        if self._activos:
            self._hilos.submit(self._cortar, self._activos[0]["job"])

    @staticmethod
    def _cortar(ident):
        try:
            trabajos.consultar("cancelar", ident)
        except Exception:       # ya terminó o el plugin se cerró: no hay nada que cortar
            pass

    def actualizar(self):
        """Pone lo último que se supo y pide lo siguiente en otro hilo: la ventana no espera a ningún plugin."""
        if self._futuro is not None and self._futuro.done():
            try:
                self._mostrar(self._futuro.result())
            except Exception:       # un plugin que no contesta no apaga la barra: sigue la próxima vuelta
                pass
            self._futuro = None
        self._vuelta += 1
        if self._futuro is None and (self._activos or self._vuelta % _PAUSA == 0):
            self._futuro = self._hilos.submit(trabajos.consultar, "lista")

    def _mostrar(self, lista):
        self._activos = [t for t in lista if t["state"] == trabajos.ACTIVO]
        corriendo = {t["job"] for t in self._activos}
        for t in lista:
            if t["state"] in _FINALES and self._vistos.pop(t["job"], None) is not None:
                motivo = f": {t['error']}" if t.get("error") else ""
                self.ventana.mensaje(f"«{t['title']}» {_FINALES[t['state']]}{motivo}", 8000)
        for t in self._activos:
            self._vistos[t["job"]] = t["title"]
        for ident in [i for i in self._vistos if i not in corriendo and not any(t["job"] == i for t in lista)]:
            del self._vistos[ident]      # el plugin lo olvidó o se cerró: no se avisa de lo que no se sabe cómo terminó
        if not self._activos:
            self.hide()
            return
        t = self._activos[0]
        mas = f" (+{len(self._activos) - 1})" if len(self._activos) > 1 else ""
        titulo = f"{t['title']}{mas}"
        self.texto.setText(self.texto.fontMetrics().elidedText(titulo, Qt.ElideRight, 180))
        self.setToolTip(f"{titulo} · {round(t['progress'] * 100)} %" + (f" · {t['text']}" if t["text"] else ""))
        self.barra.setValue(round(t["progress"] * 100))
        self.show()

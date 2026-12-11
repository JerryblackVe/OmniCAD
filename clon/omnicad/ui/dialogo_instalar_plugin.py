"""Antes de instalar un `.whl` de otra persona (o de una IA): qué toca, con los mismos íconos que la galería (P-465)."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QLabel, QPlainTextEdit, QVBoxLayout

from . import temas
from .dialogo_galeria import _permiso
from .dialogo_plugins import _motivo, _pie
from .formulario import Seccion


class DialogoInstalarPlugin(QDialog):
    """Lo que el plugin dice que toca (leído de su código, no es un límite) y los avisos del paquete.
    Instalar es decisión de la persona: Cancelar es lo que responde Enter, igual que la pregunta de antes."""

    def __init__(self, nombre, permisos, avisos, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Instalar plugin")
        self.setObjectName("dlg_instalar_plugin")
        self.ensurePolished()     # con la letra del tema: un aviso de 60 letras entra en un renglón (UX-9)
        self.setMinimumWidth(self.fontMetrics().averageCharWidth() * 60)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"«{nombre}» va a poder:", textFormat=Qt.PlainText))   # el nombre viene de un paquete ajeno
        for permiso in permisos:
            layout.addWidget(_permiso(permiso), 0, Qt.AlignLeft)
        if not permisos:
            layout.addWidget(QLabel("No se pudo ver qué toca."))
        for texto in ("Se lee de su código; no es un límite.", "Instalá solo si confiás en quien lo hizo."):
            nota = QLabel(texto)
            temas.poner_rol(nota, "tenue")
            layout.addWidget(nota)
        self.aviso = QLabel(textFormat=Qt.PlainText)
        self.detalle = QPlainTextEdit(readOnly=True)       # los avisos pueden ser varios: con su propia barra
        if avisos:
            self.aviso.setText(_motivo(f"⚠ {avisos[0][0]}", 60))
            self.detalle.setPlainText("\n".join(" — ".join(a) for a in avisos))
            temas.poner_rol(self.aviso, "error")
            mas = Seccion("Más opciones", parent=self)
            mas.grilla.addWidget(self.detalle, 0, 0, 1, 2)
            mas.set_resumen(f"{len(avisos)} aviso{'s' if len(avisos) > 1 else ''} del paquete")
            layout.addWidget(self.aviso)
            layout.addWidget(mas)
        _pie(self, layout, "Instalar no activa el plugin: lo marcás vos en la lista.", self.accept)
        self.boton_ok.setText("Instalar")
        self.boton_ok.setToolTip("Instalar este plugin")
        self.boton_ok.setDefault(False)
        self.boton_cancelar.setDefault(True)
        self.boton_cancelar.setToolTip("Cancelar (Esc, Enter)")

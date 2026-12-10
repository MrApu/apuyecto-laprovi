from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QFrame, QMessageBox
)
from PySide6.QtCore import Qt


class MotivoDialog(QDialog):
    """
    Solicita un motivo obligatorio y claro antes de editar o anular un registro auditado.
    """
    def __init__(self, titulo: str, descripcion: str, placeholder: str = "Ej: Error de digitación, cliente canceló...", color: str = "#DC2626", parent=None):
        super().__init__(parent)
        self.setWindowTitle(titulo)
        self.setMinimumWidth(440)
        self.setStyleSheet(f"""
            QDialog {{ background-color: #0A0A0A; color: #FFFFFF; }}
            QLabel {{ color: #E4E4E7; font-size: 12px; font-weight: 700; }}
            QLineEdit {{
                background-color: #18181B; color: #FFFFFF;
                border: 1px solid #27272A; border-radius: 6px;
                padding: 8px 10px; font-size: 13px;
            }}
            QLineEdit:focus {{ border: 1px solid {color}; }}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        card = QFrame()
        card.setStyleSheet(f"background-color: #141414; border-left: 4px solid {color}; border-radius: 6px; padding: 10px;")
        cl = QVBoxLayout(card)
        lbl = QLabel(descripcion)
        lbl.setWordWrap(True)
        lbl.setStyleSheet("color: #F4F4F5; font-size: 12px; font-weight: 600;")
        cl.addWidget(lbl)
        layout.addWidget(card)

        layout.addWidget(QLabel("Motivo obligatorio (para Auditoría):"))
        self.txt_motivo = QLineEdit()
        self.txt_motivo.setPlaceholderText(placeholder)
        self.txt_motivo.returnPressed.connect(self._validar)
        layout.addWidget(self.txt_motivo)

        btns = QHBoxLayout()
        btn_c = QPushButton("Cancelar")
        btn_c.setCursor(Qt.PointingHandCursor)
        btn_c.setStyleSheet("background-color: #27272A; color: #FFFFFF; border-radius: 6px; padding: 8px 14px; font-weight: 700;")
        btn_c.clicked.connect(self.reject)
        btns.addWidget(btn_c)
        btns.addStretch()

        btn_ok = QPushButton("Confirmar con Motivo")
        btn_ok.setCursor(Qt.PointingHandCursor)
        btn_ok.setStyleSheet(f"background-color: {color}; color: #FFFFFF; border-radius: 6px; padding: 8px 16px; font-weight: 900;")
        btn_ok.clicked.connect(self._validar)
        btns.addWidget(btn_ok)
        layout.addLayout(btns)
        self.txt_motivo.setFocus()

    def _validar(self):
        if len(self.txt_motivo.text().strip()) < 3:
            QMessageBox.warning(self, "Motivo Obligatorio", "Debe ingresar un motivo descriptivo (mínimo 3 caracteres) para dejar constancia en la auditoría.")
            self.txt_motivo.setFocus()
            return
        self.accept()

    def get_motivo(self) -> str:
        return self.txt_motivo.text().strip()

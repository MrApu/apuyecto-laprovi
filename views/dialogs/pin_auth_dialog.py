from typing import Optional
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QLineEdit, QCheckBox, QFrame, QMessageBox
)
from PySide6.QtCore import Qt
from models.usuario import Usuario, ROL_LABELS
from views.styles.theme import ARROW_QSS


class PinAuthDialog(QDialog):
    """
    Modal de autorización por PIN:
    - Muestra únicamente a Caja 1 (Encargado) en la lista visible.
    - Permite el ingreso discreto del PIN maestro oculto ('apu') sin exponer que existe administrador.
    """
    def __init__(
        self,
        auth_service,
        required_permiso: str,
        action_label: str = "esta operación",
        allow_keep_session: bool = True,
        parent=None
    ):
        super().__init__(parent)
        self.auth_service = auth_service
        self.required_permiso = required_permiso
        self.action_label = action_label
        self.allow_keep_session = allow_keep_session
        self.authorized_user: Optional[Usuario] = None
        self.keep_session_active: bool = False

        self.setWindowTitle("🔐 Autorización Requerida — Control de Seguridad")
        self.setMinimumWidth(420)
        self.setStyleSheet("""
            QDialog { background-color: #0A0A0A; color: #FFFFFF; }
            QLabel { color: #E4E4E7; font-size: 12px; font-weight: 700; }
            QComboBox, QLineEdit {
                background-color: #18181B; color: #FFFFFF;
                border: 1px solid #27272A; border-radius: 6px;
                padding: 8px 10px; font-size: 13px;
            }
            QComboBox:focus, QLineEdit:focus { border: 1px solid #DC2626; }
            QCheckBox { color: #A1A1AA; font-size: 11px; }
        """ + ARROW_QSS)
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        card = QFrame()
        card.setStyleSheet("background-color: #141414; border-left: 4px solid #DC2626; border-radius: 6px; padding: 10px;")
        cl = QVBoxLayout(card)
        cl.setSpacing(4)
        lbl_t = QLabel("🔒 ACCIÓN PROTEGIDA POR PIN")
        lbl_t.setStyleSheet("color: #EF4444; font-size: 13px; font-weight: 900;")
        candidates = self.auth_service.get_visible_candidates(self.required_permiso)
        if not candidates:
            # Si la acción es restringida, mantener visible únicamente al Encargado (ocultando al admin)
            candidates = [
                u for u in self.auth_service.repo.get_all(solo_activos=True)
                if u.rol == "ENCARGADO"
            ]
        lbl_d = QLabel(f"Se requiere autorización (Encargado) para:\n• {self.action_label}")
        lbl_d.setWordWrap(True)
        lbl_d.setStyleSheet("color: #E4E4E7; font-size: 12px; font-weight: 600;")
        cl.addWidget(lbl_t)
        cl.addWidget(lbl_d)
        layout.addWidget(card)

        layout.addWidget(QLabel("Operador que autoriza:"))
        self.cmb_user = QComboBox()
        for u in candidates:
            rol_txt = ROL_LABELS.get(u.rol, u.rol)
            self.cmb_user.addItem(f"{u.nombre_completo} ({rol_txt})", u.username)
        layout.addWidget(self.cmb_user)

        layout.addWidget(QLabel("PIN de Seguridad:"))
        self.txt_pin = QLineEdit()
        self.txt_pin.setEchoMode(QLineEdit.Password)
        self.txt_pin.setPlaceholderText("Ingrese su PIN de seguridad")
        self.txt_pin.returnPressed.connect(self._validar)
        layout.addWidget(self.txt_pin)

        self.chk_keep = QCheckBox("Mantener sesión desbloqueada mientras dure el turno")
        self.chk_keep.setChecked(True)
        self.chk_keep.setVisible(self.allow_keep_session)
        layout.addWidget(self.chk_keep)

        btns = QHBoxLayout()
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.setCursor(Qt.PointingHandCursor)
        btn_cancel.setStyleSheet("background-color: #27272A; color: #FFFFFF; border-radius: 6px; padding: 8px 16px; font-weight: 700;")
        btn_cancel.clicked.connect(self.reject)
        btns.addWidget(btn_cancel)

        btns.addStretch()

        btn_ok = QPushButton("🔓 Autorizar")
        btn_ok.setCursor(Qt.PointingHandCursor)
        btn_ok.setStyleSheet("background-color: #DC2626; color: #FFFFFF; border-radius: 6px; padding: 8px 18px; font-weight: 900;")
        btn_ok.clicked.connect(self._validar)
        btns.addWidget(btn_ok)
        layout.addLayout(btns)

        self.txt_pin.setFocus()

    def _validar(self):
        username = self.cmb_user.currentData()
        pin = self.txt_pin.text()
        hidden_admin = self.auth_service.authenticate_hidden_admin_pin(pin, required_permiso=self.required_permiso)
        if hidden_admin is not None:
            self.authorized_user = hidden_admin
            self.keep_session_active = self.chk_keep.isChecked() if self.allow_keep_session else False
            self.accept()
            return

        ok, msg, user = self.auth_service.authenticate_pin(username, pin, required_permiso=self.required_permiso)
        if not ok:
            QMessageBox.warning(self, "Acceso Denegado", msg)
            self.txt_pin.selectAll()
            self.txt_pin.setFocus()
            return
        self.authorized_user = user
        self.keep_session_active = self.chk_keep.isChecked() if self.allow_keep_session else False
        self.accept()

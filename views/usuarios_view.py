from typing import Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QHeaderView, QDialog, QFormLayout, QLineEdit,
    QComboBox, QCheckBox, QFrame, QMessageBox
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont

from models.usuario import Usuario, ROLES_VALIDOS, ROL_LABELS, PERMISOS_POR_ROL
from services.auth_service import AuthService
from views.components.toast import ToastManager
from views.styles.theme import ARROW_QSS


class UsuarioFormDialog(QDialog):
    def __init__(self, usuario: Optional[Usuario] = None, parent=None):
        super().__init__(parent)
        self.usuario = usuario
        self.setWindowTitle("✏️ Editar Usuario" if usuario else "➕ Nuevo Usuario / Operador")
        self.setMinimumWidth(420)
        self.setStyleSheet("""
            QDialog { background-color: #0A0A0A; color: #FFFFFF; }
            QLabel { color: #E4E4E7; font-size: 12px; font-weight: 700; }
            QLineEdit, QComboBox {
                background-color: #18181B; color: #FFFFFF;
                border: 1px solid #27272A; border-radius: 6px;
                padding: 7px 10px; font-size: 13px;
            }
            QLineEdit:focus, QComboBox:focus { border: 1px solid #DC2626; }
            QCheckBox { color: #FFFFFF; font-weight: 700; }
        """ + ARROW_QSS)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)

        self.txt_user = QLineEdit(usuario.username if usuario else "")
        self.txt_user.setPlaceholderText("Ej: cajero1, juanp...")
        form.addRow("👤 Usuario:", self.txt_user)

        self.txt_nombre = QLineEdit(usuario.nombre_completo if usuario else "")
        self.txt_nombre.setPlaceholderText("Nombre y apellido")
        form.addRow("🏷️ Nombre Completo:", self.txt_nombre)

        self.cmb_rol = QComboBox()
        for r in ROLES_VALIDOS:
            self.cmb_rol.addItem(ROL_LABELS.get(r, r), r)
        if usuario:
            idx = self.cmb_rol.findData(usuario.rol)
            if idx >= 0:
                self.cmb_rol.setCurrentIndex(idx)
        form.addRow("🛡️ Rol y Permisos:", self.cmb_rol)

        self.txt_pin = QLineEdit()
        self.txt_pin.setEchoMode(QLineEdit.Password)
        self.txt_pin.setPlaceholderText("Dejar vacío para mantener PIN actual" if usuario else "Mínimo 4 dígitos o caracteres")
        form.addRow("🔑 PIN:" if not usuario else "🔑 Nuevo PIN (opcional):", self.txt_pin)

        self.chk_activo = QCheckBox("Usuario Activo")
        self.chk_activo.setChecked(bool(usuario.activo) if usuario else True)
        form.addRow("Estado:", self.chk_activo)

        layout.addLayout(form)

        btns = QHBoxLayout()
        btn_c = QPushButton("Cancelar")
        btn_c.setStyleSheet("background-color: #27272A; color: #FFFFFF; border-radius: 6px; padding: 8px 14px; font-weight: 700;")
        btn_c.clicked.connect(self.reject)
        btns.addWidget(btn_c)
        btns.addStretch()

        btn_g = QPushButton("💾 Guardar Usuario")
        btn_g.setStyleSheet("background-color: #DC2626; color: #FFFFFF; border-radius: 6px; padding: 8px 16px; font-weight: 900;")
        btn_g.clicked.connect(self.accept)
        btns.addWidget(btn_g)
        layout.addLayout(btns)

    def get_data(self) -> dict:
        return {
            "username": self.txt_user.text().strip(),
            "nombre_completo": self.txt_nombre.text().strip(),
            "rol": self.cmb_rol.currentData(),
            "pin": self.txt_pin.text().strip(),
            "activo": 1 if self.chk_activo.isChecked() else 0,
        }


class UsuariosView(QWidget):
    """
    Módulo de Usuarios, Roles y Control de Permisos (Versión 2.0):
    - apu (control total oculto en ventanas PIN), Caja 1 (Encargado) e Invitado (Solo Lectura).
    - Administración de PINs de seguridad y permisos por rol.
    """
    def __init__(self, auth_service: Optional[AuthService] = None, parent=None):
        super().__init__(parent)
        self.auth_service = auth_service or AuthService()
        self._init_ui()
        self.cargar_datos()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        header = QHBoxLayout()
        lbl_title = QLabel("👥 USUARIOS, ROLES Y PERMISOS")
        lbl_title.setStyleSheet("font-size: 18px; font-weight: 900; color: #FFFFFF;")
        header.addWidget(lbl_title)
        header.addStretch()

        btn_add = QPushButton("➕ Nuevo Usuario")
        btn_add.setCursor(Qt.PointingHandCursor)
        btn_add.setStyleSheet("background-color: #DC2626; color: #FFFFFF; font-weight: 800; padding: 7px 14px; border-radius: 6px;")
        btn_add.clicked.connect(self._on_nuevo)
        header.addWidget(btn_add)

        btn_edit = QPushButton("✏️ Editar / Cambiar PIN")
        btn_edit.setCursor(Qt.PointingHandCursor)
        btn_edit.setStyleSheet("background-color: #18181B; color: #FFFFFF; border: 1px solid #3F3F46; font-weight: 800; padding: 7px 14px; border-radius: 6px;")
        btn_edit.clicked.connect(self._on_editar)
        header.addWidget(btn_edit)

        layout.addLayout(header)

        info = QFrame()
        info.setStyleSheet("background-color: #141414; border-left: 4px solid #DC2626; border: 1px solid #262626; border-radius: 6px; padding: 10px;")
        il = QVBoxLayout(info)
        il.setSpacing(4)
        lbl_i = QLabel(
            "🛡️ <b>Niveles de Acceso:</b> "
            "<b>apu</b> (acceso total oculto en ventanas PIN, Control & Seguridad, auditoría, backups y configuración) · "
            "<b>Caja 1 (Encargado)</b> (operación diaria y edición/anulación de registros con PIN y motivo) · "
            "<b>Invitado (Solo Lectura)</b> (solo visualización de vistas y datos; requiere PIN para editar)."
        )
        lbl_i.setWordWrap(True)
        lbl_i.setStyleSheet("color: #D4D4D8; font-size: 12px;")
        il.addWidget(lbl_i)
        layout.addWidget(info)

        self.table = QTableWidget()
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(["ID", "Usuario", "Nombre Completo", "Rol", "Estado", "Permisos Activos"])
        self.table.setColumnHidden(0, True)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.cellDoubleClicked.connect(lambda r, c: self._on_editar())
        layout.addWidget(self.table)

    def cargar_datos(self):
        usuarios = self.auth_service.get_usuarios()
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(usuarios))
        for r, u in enumerate(usuarios):
            self.table.setItem(r, 0, QTableWidgetItem(str(u.id or "")))
            it_u = QTableWidgetItem(u.username)
            it_u.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table.setItem(r, 1, it_u)
            self.table.setItem(r, 2, QTableWidgetItem(u.nombre_completo))

            it_rol = QTableWidgetItem(ROL_LABELS.get(u.rol, u.rol))
            it_rol.setFont(QFont("Segoe UI", 9, QFont.Bold))
            if u.rol == "ADMINISTRADOR":
                it_rol.setForeground(QColor("#EF4444"))
            elif u.rol == "ENCARGADO":
                it_rol.setForeground(QColor("#FBBF24"))
            else:
                it_rol.setForeground(QColor("#34D399"))
            self.table.setItem(r, 3, it_rol)

            it_est = QTableWidgetItem("ACTIVO" if u.activo else "INACTIVO")
            it_est.setForeground(QColor("#10B981") if u.activo else QColor("#EF4444"))
            self.table.setItem(r, 4, it_est)

            perms = sorted(list(PERMISOS_POR_ROL.get(u.rol, set())))
            self.table.setItem(r, 5, QTableWidgetItem(", ".join(perms)))
        self.table.setUpdatesEnabled(True)

    def _on_nuevo(self):
        actor = self.auth_service.require_permission(self, "gestionar_usuarios", "Crear usuario del sistema")
        if not actor:
            return
        dlg = UsuarioFormDialog(parent=self)
        if dlg.exec():
            d = dlg.get_data()
            ok, msg, _ = self.auth_service.crear_usuario(d["username"], d["nombre_completo"], d["rol"], d["pin"], actor=actor)
            if ok:
                ToastManager.show_success(msg, self)
                self.cargar_datos()
            else:
                QMessageBox.warning(self, "Error", msg)

    def _on_editar(self):
        row = self.table.currentRow()
        if row < 0:
            QMessageBox.information(self, "Atención", "Seleccione un usuario para editar.")
            return
        uid = int(self.table.item(row, 0).text())
        target = self.auth_service.repo.get_by_id(uid)
        if not target:
            return
        actor = self.auth_service.require_permission(self, "gestionar_usuarios", f"Editar usuario {target.username}")
        if not actor:
            return
        dlg = UsuarioFormDialog(usuario=target, parent=self)
        if dlg.exec():
            d = dlg.get_data()
            ok, msg = self.auth_service.actualizar_usuario(
                uid, d["username"], d["nombre_completo"], d["rol"], d["activo"], nuevo_pin=d["pin"] or None, actor=actor
            )
            if ok:
                ToastManager.show_success(msg, self)
                self.cargar_datos()
            else:
                QMessageBox.warning(self, "Error", msg)

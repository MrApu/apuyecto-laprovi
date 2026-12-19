from typing import Dict, Iterable, Optional, Set, Tuple

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QLineEdit, QPushButton, QWidget
try:
    from shiboken6 import isValid as _qt_is_valid
except Exception:
    def _qt_is_valid(obj) -> bool:
        return obj is not None

from database.connection import DatabaseManager
from models.usuario import ROL_ADMIN, ROL_ENCARGADO, ROL_PERSONAL, Usuario
from services.auth_service import AuthService


class AccessController:
    """
    Controlador MVC de accesos por rol (Administrador, Encargado e Invitado Solo Lectura).

    Reglas clave:
    - Invitado (Solo Lectura, sin PIN) únicamente visualiza módulos e información;
      no puede crear, editar, guardar ni eliminar registros.
    - Encargado NO tiene acceso al módulo Control & Seguridad
      (Conciliación, Auditoría, Usuarios/PIN) ni a las herramientas admin de
      Reportes & Ajustes (Reportes PDF/Excel, Observaciones, Configuración Precios, Backups),
      pero sí puede operar diariamente y editar la base operativa.
    - Administrador tiene visibilidad y acceso completo desde Control & Seguridad y el botón
      exclusivo en Dashboard Modular BI.
    """

    CONTROL_SEGURIDAD_INDICES: Set[int] = {13, 14, 15}
    ADMIN_REPORTES_AJUSTES_INDICES: Set[int] = {9, 10, 11, 12}

    VIEW_REQUIRED_PERMISSION: Dict[int, str] = {
        9: "ver_reportes_admin",
        10: "ver_reportes_admin",
        11: "configurar_sistema",
        12: "crear_backup",
        13: "ver_control_seguridad",
        14: "ver_auditoria",
        15: "gestionar_usuarios",
    }

    def __init__(self, db: Optional[DatabaseManager] = None, auth_service: Optional[AuthService] = None):
        self.db = db or DatabaseManager.get_instance()
        self.auth_service = auth_service or AuthService(db=self.db)

    def get_current_user(self) -> Usuario:
        return AuthService.get_active_user(self.db)

    def is_admin(self, user: Optional[Usuario] = None) -> bool:
        u = user or self.get_current_user()
        return bool(u and u.activo and u.rol == ROL_ADMIN)

    def is_encargado(self, user: Optional[Usuario] = None) -> bool:
        u = user or self.get_current_user()
        return bool(u and u.activo and u.rol == ROL_ENCARGADO)

    def is_guest_readonly(self, user: Optional[Usuario] = None) -> bool:
        """Retorna True cuando el usuario activo está en Modo Invitado (Solo Lectura)."""
        u = user or self.get_current_user()
        return not bool(u and u.activo and u.tiene_permiso("operar_diario"))

    def can_write(self, user: Optional[Usuario] = None) -> bool:
        return not self.is_guest_readonly(user)

    @staticmethod
    def apply_readonly_widgets(
        readonly: bool,
        buttons: Iterable[Optional[QPushButton]] = (),
        inputs: Iterable[Optional[QWidget]] = (),
    ) -> None:
        """Bloquea o desbloquea de forma uniforme botones e inputs editables según modo Invitado."""
        ro = bool(readonly)
        for btn in buttons:
            if btn is not None and _qt_is_valid(btn):
                btn.setEnabled(not ro)

        for inp in inputs:
            if inp is None or not _qt_is_valid(inp):
                continue
            if isinstance(inp, QAbstractSpinBox):
                inp.setReadOnly(ro)
                inp.setButtonSymbols(QAbstractSpinBox.NoButtons if ro else QAbstractSpinBox.UpDownArrows)
                inp.setFocusPolicy(Qt.NoFocus if ro else Qt.StrongFocus)
            elif isinstance(inp, QLineEdit):
                inp.setReadOnly(ro)
            elif isinstance(inp, QComboBox):
                inp.setEnabled(not ro)
            else:
                inp.setEnabled(not ro)

    def ensure_write_access(
        self,
        parent_widget,
        accion_label: str,
        permiso: str = "operar_diario",
        db: Optional[DatabaseManager] = None,
    ) -> Optional[Usuario]:
        """Exige autorización Encargado/Admin cuando se intenta escribir o editar en modo Invitado."""
        auth = self.auth_service if db is None else AuthService(db=db)
        return auth.require_permission(parent_widget, permiso, accion_label)

    def can_see_control_seguridad(self, user: Optional[Usuario] = None) -> bool:
        u = user or self.get_current_user()
        return bool(u and u.tiene_permiso("ver_control_seguridad"))

    def can_see_admin_tools(self, user: Optional[Usuario] = None) -> bool:
        u = user or self.get_current_user()
        return bool(u and u.rol == ROL_ADMIN and u.tiene_permiso("ver_reportes_admin"))

    def can_access_view(self, view_index: int, user: Optional[Usuario] = None) -> bool:
        u = user or self.get_current_user()
        req = self.VIEW_REQUIRED_PERMISSION.get(view_index)
        if not req:
            return True
        if view_index in self.CONTROL_SEGURIDAD_INDICES and not self.can_see_control_seguridad(u):
            return False
        if view_index in self.ADMIN_REPORTES_AJUSTES_INDICES and not self.is_admin(u):
            return False
        return u.tiene_permiso(req)

    def authorize_view_navigation(self, parent_widget, view_index: int) -> Tuple[bool, Optional[Usuario]]:
        user = self.get_current_user()
        if self.can_access_view(view_index, user):
            return True, user

        req = self.VIEW_REQUIRED_PERMISSION.get(view_index, "ver_control_seguridad")
        actor = self.auth_service.require_permission(
            parent_widget,
            req,
            "Acceder a módulo de control restringido",
        )
        if not actor:
            return False, None
        return self.can_access_view(view_index, actor), actor

    def apply_role_visibility(self, main_window, dashboard_view=None):
        user = self.get_current_user()
        show_sec = self.can_see_control_seguridad(user)
        show_admin = self.can_see_admin_tools(user)
        guest_readonly = self.is_guest_readonly(user)

        if hasattr(main_window, "sec_seguridad") and main_window.sec_seguridad is not None:
            main_window.sec_seguridad.setVisible(show_sec)

        if hasattr(main_window, "set_readonly_mode"):
            main_window.set_readonly_mode(guest_readonly)

        for view_attr in (
            "view_policias",
            "view_calendario",
            "view_tickets",
            "view_vales",
            "view_pagos",
            "view_ventas",
            "view_egresos",
            "view_cal_financiero",
            "view_control_tapers",
            "view_impresion_vales",
        ):
            v = getattr(main_window, view_attr, None)
            if v is not None and hasattr(v, "set_readonly_mode"):
                v.set_readonly_mode(guest_readonly)

        target_dash = dashboard_view or getattr(main_window, "view_dashboard", None)
        if target_dash and hasattr(target_dash, "set_admin_mode"):
            target_dash.set_admin_mode(show_admin)

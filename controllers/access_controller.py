from typing import Dict, Optional, Set, Tuple

from database.connection import DatabaseManager
from models.usuario import ROL_ADMIN, ROL_ENCARGADO, ROL_PERSONAL, Usuario
from services.auth_service import AuthService


class AccessController:
    """
    Controlador MVC de accesos por rol (Administrador, Encargado y Personal Autorizado).

    Reglas clave:
    - Personal Autorizado y Encargado NO tienen acceso al módulo Control & Seguridad
      (Conciliación, Auditoría, Usuarios/PIN) ni a las herramientas admin de
      Reportes & Ajustes (Reportes PDF/Excel, Observaciones, Configuración Precios, Backups).
    - Administrador tiene visibilidad y acceso completo desde Control & Seguridad y el botón
      exclusivo en Dashboard Modular BI.
    """

    CONTROL_SEGURIDAD_INDICES: Set[int] = {14, 15, 16}
    ADMIN_REPORTES_AJUSTES_INDICES: Set[int] = {10, 11, 12, 13}

    VIEW_REQUIRED_PERMISSION: Dict[int, str] = {
        10: "ver_reportes_admin",
        11: "ver_reportes_admin",
        12: "configurar_sistema",
        13: "crear_backup",
        14: "ver_control_seguridad",
        15: "ver_auditoria",
        16: "gestionar_usuarios",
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
            "Acceder a módulo exclusivo de Administrador",
        )
        if not actor:
            return False, None
        return self.can_access_view(view_index, actor), actor

    def apply_role_visibility(self, main_window, dashboard_view=None):
        user = self.get_current_user()
        show_sec = self.can_see_control_seguridad(user)
        show_admin = self.can_see_admin_tools(user)

        if hasattr(main_window, "sec_seguridad") and main_window.sec_seguridad is not None:
            main_window.sec_seguridad.setVisible(show_sec)

        target_dash = dashboard_view or getattr(main_window, "view_dashboard", None)
        if target_dash and hasattr(target_dash, "set_admin_mode"):
            target_dash.set_admin_mode(show_admin)

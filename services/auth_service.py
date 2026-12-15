from typing import List, Optional, Tuple
from database.connection import DatabaseManager
from database.migrations import hash_pin
from models.usuario import Usuario, ROL_ADMIN, ROL_ENCARGADO, ROL_PERSONAL, ROLES_VALIDOS, PERMISOS_POR_ROL
from repositories.usuario_repository import UsuarioRepository
from repositories.auditoria_repository import AuditoriaRepository


class AuthService:
    """
    Gestor centralizado de usuarios, roles y autorizacion por PIN.
    La aplicacion abre directamente en sesion 'PERSONAL' (Invitado Solo Lectura) y solicita PIN de
    'ENCARGADO' o 'ADMINISTRADOR' solo para habilitar edicion, operaciones diarias o herramientas administrativas.
    """
    _active_user: Optional[Usuario] = None
    _active_db_path: Optional[str] = None

    def __init__(
        self,
        repo: Optional[UsuarioRepository] = None,
        audit_repo: Optional[AuditoriaRepository] = None,
        db: Optional[DatabaseManager] = None
    ):
        self.db = db or DatabaseManager.get_instance()
        self.repo = repo or UsuarioRepository(self.db)
        self.audit_repo = audit_repo or AuditoriaRepository(self.db)

    @classmethod
    def get_active_user(cls, db: Optional[DatabaseManager] = None) -> Usuario:
        mgr = db or DatabaseManager.get_instance()
        if cls._active_db_path != mgr.db_path:
            cls._active_user = None
            cls._active_db_path = mgr.db_path
        if cls._active_user is None:
            repo = UsuarioRepository(mgr)
            personal = repo.get_by_username("personal")
            cls._active_user = personal or Usuario(
                username="personal",
                nombre_completo="Invitado (Solo Lectura)",
                rol=ROL_PERSONAL,
                activo=1
            )
        return cls._active_user

    @classmethod
    def set_active_user(cls, user: Usuario, db: Optional[DatabaseManager] = None):
        mgr = db or DatabaseManager.get_instance()
        cls._active_db_path = mgr.db_path
        cls._active_user = user

    @classmethod
    def lock_to_personal(cls, db: Optional[DatabaseManager] = None) -> Usuario:
        mgr = db or DatabaseManager.get_instance()
        repo = UsuarioRepository(mgr)
        personal = repo.get_by_username("personal") or Usuario(
            username="personal",
            nombre_completo="Invitado (Solo Lectura)",
            rol=ROL_PERSONAL,
            activo=1
        )
        cls.set_active_user(personal, mgr)
        return personal

    @classmethod
    def reset_session(cls):
        cls._active_user = None
        cls._active_db_path = None

    def has_permission(self, permiso: str) -> bool:
        return self.get_active_user(self.db).tiene_permiso(permiso)

    def get_authorized_candidates(self, permiso: str) -> List[Usuario]:
        activos = self.repo.get_all(solo_activos=True)
        return [u for u in activos if u.tiene_permiso(permiso)]

    def get_visible_candidates(self, permiso: str) -> List[Usuario]:
        """Retorna únicamente candidatos visibles (oculta usuarios ADMINISTRADOR como apu)."""
        return [u for u in self.get_authorized_candidates(permiso) if u.rol != ROL_ADMIN]

    def authenticate_hidden_admin_pin(self, pin: str, required_permiso: Optional[str] = None) -> Optional[Usuario]:
        """Autentica de forma silenciosa al usuario administrador oculto ('apu') sin exponerlo en listas."""
        if not pin or not pin.strip():
            return None
        hashed = hash_pin(pin)
        for u in self.repo.get_all(solo_activos=True):
            if u.rol == ROL_ADMIN and u.pin_hash == hashed:
                if not required_permiso or u.tiene_permiso(required_permiso):
                    return u
        return None

    def authenticate_pin(self, username: str, pin: str, required_permiso: Optional[str] = None) -> Tuple[bool, str, Optional[Usuario]]:
        if not username or not pin or not pin.strip():
            return False, "Ingrese usuario y PIN.", None
        user = self.repo.get_by_username(username)
        if not user or not user.activo:
            return False, "Usuario no encontrado o inactivo.", None
        if user.pin_hash != hash_pin(pin):
            self.audit_repo.registrar(
                accion="INTENTO_PIN_INVALIDO",
                entidad="usuarios",
                entidad_id=user.username,
                usuario=user.username,
                rol=user.rol,
                detalles=f"Intento fallido de autenticación PIN para permiso '{required_permiso or 'LOGIN'}'."
            )
            return False, "PIN incorrecto.", None
        if required_permiso and not user.tiene_permiso(required_permiso):
            return False, f"El rol '{user.rol}' no tiene permiso para '{required_permiso}'.", None
        return True, "Autorizado correctamente.", user

    def require_permission(self, parent_widget, permiso: str, action_label: str = "esta operación") -> Optional[Usuario]:
        """
        Verifica si el usuario activo tiene el permiso. Si no lo tiene, abre PinAuthDialog.
        Retorna el Usuario autorizado o None si el usuario cancela.
        """
        current = self.get_active_user(self.db)
        if current.tiene_permiso(permiso):
            return current

        from views.dialogs.pin_auth_dialog import PinAuthDialog
        dlg = PinAuthDialog(
            auth_service=self,
            required_permiso=permiso,
            action_label=action_label,
            parent=parent_widget
        )
        if dlg.exec():
            auth_user = dlg.authorized_user
            keep_session = dlg.keep_session_active
            if auth_user:
                self.audit_repo.registrar(
                    accion="AUTORIZACION_PIN",
                    entidad="usuarios",
                    entidad_id=auth_user.username,
                    usuario=auth_user.username,
                    rol=auth_user.rol,
                    detalles=f"Autorización PIN concedida para: {action_label} ({permiso}). Mantener sesión: {keep_session}"
                )
                if keep_session:
                    self.set_active_user(auth_user, self.db)
                return auth_user
        return None

    # --- CRUD Usuarios ---
    def get_usuarios(self) -> List[Usuario]:
        return self.repo.get_all(solo_activos=False)

    def crear_usuario(self, username: str, nombre_completo: str, rol: str, pin: str, actor: Optional[Usuario] = None) -> Tuple[bool, str, Optional[int]]:
        username = username.strip()
        nombre_completo = nombre_completo.strip()
        if not username or not nombre_completo:
            return False, "Usuario y nombre completo son obligatorios.", None
        if rol not in ROLES_VALIDOS:
            return False, "Rol inválido.", None
        if len(pin.strip()) < 4:
            return False, "El PIN debe tener al menos 4 caracteres o dígitos.", None
        if self.repo.get_by_username(username):
            return False, f"El usuario '{username}' ya existe.", None

        u = Usuario(username=username, nombre_completo=nombre_completo, rol=rol, pin_hash=hash_pin(pin), activo=1)
        new_id = self.repo.create(u)
        who = actor.username if actor else self.get_active_user(self.db).username
        who_rol = actor.rol if actor else self.get_active_user(self.db).rol
        self.audit_repo.registrar(
            accion="CREAR_USUARIO",
            entidad="usuarios",
            entidad_id=str(new_id),
            usuario=who,
            rol=who_rol,
            datos_nuevos={"username": username, "nombre_completo": nombre_completo, "rol": rol},
            detalles=f"Creado usuario '{username}' con rol {rol}."
        )
        return True, f"Usuario '{username}' creado con éxito.", new_id

    def actualizar_usuario(self, user_id: int, username: str, nombre_completo: str, rol: str, activo: int, nuevo_pin: Optional[str] = None, actor: Optional[Usuario] = None) -> Tuple[bool, str]:
        actual = self.repo.get_by_id(user_id)
        if not actual:
            return False, "Usuario no encontrado."
        if rol not in ROLES_VALIDOS:
            return False, "Rol inválido."
        username = username.strip()
        nombre_completo = nombre_completo.strip()
        if not username or not nombre_completo:
            return False, "Usuario y nombre completo son obligatorios."
        dup = self.repo.get_by_username(username)
        if dup and dup.id != user_id:
            return False, f"El nombre de usuario '{username}' ya está en uso."
        if actual.username.lower() in ("admin", "apu") and (rol != ROL_ADMIN or not activo):
            return False, "El usuario maestro ('apu') no puede desactivarse ni cambiar de rol."

        antes = {"username": actual.username, "nombre_completo": actual.nombre_completo, "rol": actual.rol, "activo": actual.activo}
        actual.username = username
        actual.nombre_completo = nombre_completo
        actual.rol = rol
        actual.activo = 1 if activo else 0
        self.repo.update(actual)

        pin_msg = ""
        if nuevo_pin and nuevo_pin.strip():
            if len(nuevo_pin.strip()) < 4:
                return False, "El nuevo PIN debe tener al menos 4 caracteres."
            self.repo.update_pin(user_id, hash_pin(nuevo_pin))
            pin_msg = " (PIN actualizado)"

        who = actor.username if actor else self.get_active_user(self.db).username
        who_rol = actor.rol if actor else self.get_active_user(self.db).rol
        self.audit_repo.registrar(
            accion="ACTUALIZAR_USUARIO",
            entidad="usuarios",
            entidad_id=str(user_id),
            usuario=who,
            rol=who_rol,
            datos_anteriores=antes,
            datos_nuevos={"username": username, "nombre_completo": nombre_completo, "rol": rol, "activo": actual.activo},
            detalles=f"Actualizado usuario '{username}'{pin_msg}."
        )
        return True, f"Usuario '{username}' actualizado correctamente{pin_msg}."

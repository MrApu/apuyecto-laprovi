from dataclasses import dataclass
from typing import Optional, Dict, FrozenSet


ROL_ADMIN = "ADMINISTRADOR"
ROL_ENCARGADO = "ENCARGADO"
ROL_PERSONAL = "PERSONAL"

ROLES_VALIDOS = (ROL_ADMIN, ROL_ENCARGADO, ROL_PERSONAL)

ROL_LABELS: Dict[str, str] = {
    ROL_ADMIN: "Administrador",
    ROL_ENCARGADO: "Encargado",
    ROL_PERSONAL: "Personal Autorizado",
}

PERMISOS_POR_ROL: Dict[str, FrozenSet[str]] = {
    ROL_ADMIN: frozenset({
        "ver_dashboard",
        "ver_manual",
        "ver_control_tapers",
        "operar_diario",
        "editar_base_datos",
        "editar_registros",
        "anular_registros",
        "eliminar_registros",
        "ver_control_seguridad",
        "ver_conciliacion",
        "ver_auditoria",
        "ver_reportes_admin",
        "crear_backup",
        "restaurar_backup",
        "configurar_sistema",
        "gestionar_usuarios",
        "cerrar_mes",
    }),
    ROL_ENCARGADO: frozenset({
        "ver_dashboard",
        "ver_manual",
        "ver_control_tapers",
        "operar_diario",
        "editar_base_datos",
        "editar_registros",
        "anular_registros",
        "eliminar_registros",
    }),
    ROL_PERSONAL: frozenset({
        "ver_dashboard",
        "ver_manual",
        "ver_control_tapers",
        "operar_diario",
    }),
}


@dataclass
class Usuario:
    id: Optional[int] = None
    username: str = ""
    nombre_completo: str = ""
    rol: str = ROL_PERSONAL
    pin_hash: str = ""
    activo: int = 1
    fecha_creacion: Optional[str] = None
    fecha_actualizacion: Optional[str] = None

    def tiene_permiso(self, permiso: str) -> bool:
        if not self.activo:
            return False
        return permiso in PERMISOS_POR_ROL.get(self.rol, frozenset())

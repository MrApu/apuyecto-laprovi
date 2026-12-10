from dataclasses import dataclass
from typing import Optional

@dataclass
class Auditoria:
    id: Optional[int] = None
    fecha: Optional[str] = None
    usuario: str = "USUARIO"
    rol: str = "SISTEMA"
    accion: str = ""
    entidad: str = ""
    entidad_id: Optional[str] = None
    local_id: Optional[str] = None
    motivo: Optional[str] = None
    datos_anteriores: Optional[str] = None
    datos_nuevos: Optional[str] = None
    detalles: Optional[str] = None

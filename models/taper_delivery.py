from dataclasses import dataclass
from typing import Optional


@dataclass
class TaperDelivery:
    id: Optional[int] = None
    fecha: str = ""
    local_id: str = "restaurante"
    cantidad_tapers: int = 0
    precio_taper: float = 0.0
    pago_efectivo: float = 0.0
    pago_yape: float = 0.0
    total_cobrado: float = 0.0
    gasto_delivery: float = 0.0
    medio_pago_gasto: str = "EFECTIVO"
    descripcion: Optional[str] = None
    estado: str = "ACTIVO"
    creado_por: Optional[str] = "USUARIO"
    modificado_por: Optional[str] = None
    motivo_modificacion: Optional[str] = None
    fecha_registro: Optional[str] = None
    fecha_modificacion: Optional[str] = None

    def recalcular(self):
        self.pago_efectivo = round(max(0.0, float(self.pago_efectivo or 0.0)), 2)
        self.pago_yape = round(max(0.0, float(self.pago_yape or 0.0)), 2)
        self.total_cobrado = round(self.pago_efectivo + self.pago_yape, 2)
        self.gasto_delivery = round(max(0.0, float(self.gasto_delivery or 0.0)), 2)

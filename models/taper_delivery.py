from dataclasses import dataclass
from typing import Optional


@dataclass
class TaperDelivery:
    id: Optional[int] = None
    fecha: str = ""
    local_id: str = "restaurante"
    cantidad_tapers: int = 0
    precio_taper: float = 0.0
    tickets_local: int = 0
    tickets_delivery: int = 0
    tapers_efectivo_cant: int = 0
    tapers_yape_cant: int = 0
    vales_canjeados_local: int = 0
    vales_canjeados_delivery: int = 0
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

    @property
    def total_tickets(self) -> int:
        return int(self.tickets_local or 0) + int(self.tickets_delivery or 0)

    @property
    def total_vales_canjeados(self) -> int:
        return int(self.vales_canjeados_local or 0) + int(self.vales_canjeados_delivery or 0)

    @property
    def total_tapers_cant(self) -> int:
        sum_cant = int(self.tapers_efectivo_cant or 0) + int(self.tapers_yape_cant or 0)
        return sum_cant if sum_cant > 0 else int(self.cantidad_tapers or 0)

    @property
    def total_delivery_cant(self) -> int:
        tap = self.total_tapers_cant
        return tap if tap > 0 else int(self.tickets_delivery or 0)

    def recalcular(self):
        self.tickets_local = max(0, int(self.tickets_local or 0))
        self.tickets_delivery = max(0, int(self.tickets_delivery or 0))
        self.tapers_efectivo_cant = max(0, int(self.tapers_efectivo_cant or 0))
        self.tapers_yape_cant = max(0, int(self.tapers_yape_cant or 0))
        self.vales_canjeados_local = max(0, int(self.vales_canjeados_local or 0))
        self.vales_canjeados_delivery = max(0, int(self.vales_canjeados_delivery or 0))

        sum_ef_yp = self.tapers_efectivo_cant + self.tapers_yape_cant
        if sum_ef_yp > 0:
            self.cantidad_tapers = sum_ef_yp
        else:
            self.cantidad_tapers = max(0, int(self.cantidad_tapers or 0))

        self.pago_efectivo = round(max(0.0, float(self.pago_efectivo or 0.0)), 2)
        self.pago_yape = round(max(0.0, float(self.pago_yape or 0.0)), 2)
        self.total_cobrado = round(self.pago_efectivo + self.pago_yape, 2)
        self.gasto_delivery = round(max(0.0, float(self.gasto_delivery or 0.0)), 2)

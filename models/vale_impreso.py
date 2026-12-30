from dataclasses import dataclass
from typing import Optional


PREFIJO_CODIGO_VALE = "BLP-"


def formatear_codigo_blp(correlativo: int) -> str:
    """Genera el código correlativo oficial de vale policial: BLP-000001."""
    numero = max(1, int(correlativo))
    return f"{PREFIJO_CODIGO_VALE}{numero:06d}"


@dataclass
class ValeImpreso:
    id: Optional[int] = None
    codigo: str = ""
    correlativo: int = 0
    lote_id: str = ""
    policia_id: Optional[int] = None
    apellidos_impresos: str = ""
    sin_nombre: bool = False
    atiende: str = "CAJA 1"
    fecha_emision: str = ""
    hora_emision: str = ""
    fecha_valido_hasta: str = ""
    local_id: str = "restaurante"
    vale_policia_id: Optional[int] = None
    impresora: Optional[str] = None
    estado: str = "EMITIDO"  # EMITIDO | ANULADO
    motivo_anulacion: Optional[str] = None
    creado_por: str = "USUARIO"
    fecha_registro: Optional[str] = None

    # Campos auxiliares de visualización (JOIN policias)
    policia_codigo: str = ""
    policia_apellidos_raw: str = ""
    policia_nombres: str = ""
    policia_area: str = ""

    @property
    def etiqueta_historial(self) -> str:
        if self.sin_nombre or not self.policia_id:
            return "🪪 SIN NOMBRE (En Blanco)"
        return self.apellidos_impresos or self.policia_apellidos_raw or "-"


@dataclass
class ItemBloqueImpresion:
    policia_id: Optional[int] = None
    policia_codigo: str = "-"
    apellidos: str = ""
    nombres: str = ""
    area: str = ""
    cantidad: int = 1
    tickets_por_vale: int = 1
    incluir_nombres: bool = False
    sin_nombre: bool = False

    @property
    def nombre_impreso(self) -> str:
        if self.sin_nombre:
            return ""
        ap = (self.apellidos or "").strip()
        nom = (self.nombres or "").strip()
        if self.incluir_nombres and nom:
            return f"{ap} {nom}".strip().upper()
        return (ap or nom).strip().upper()

    @property
    def nombre_en_cola(self) -> str:
        if self.sin_nombre:
            return "🪪 SIN NOMBRE (Ticket en Blanco)"
        return self.nombre_impreso

from typing import List, Optional, Tuple, Dict, Any
from datetime import datetime
from repositories.vale_repository import ValeRepository
from repositories.auditoria_repository import AuditoriaRepository
from repositories.vale_policia_repository import ValePoliciaRepository
from repositories.policia_repository import PoliciaRepository
from repositories.ticket_repository import TicketRepository
from models.vale import Vale
from models.vale_policia import ValePolicia
from models.ticket import TicketDiario, DIAS_SEMANA_ES
from models.local import LOCAL_RESTAURANTE

class ValeService:
    def __init__(
        self,
        vale_repo: Optional[ValeRepository] = None,
        audit_repo: Optional[AuditoriaRepository] = None,
        vale_policia_repo: Optional[ValePoliciaRepository] = None,
        policia_repo: Optional[PoliciaRepository] = None,
        ticket_repo: Optional[TicketRepository] = None
    ):
        self.repo = vale_repo or ValeRepository()
        self.audit_repo = audit_repo or AuditoriaRepository()
        self.vale_policia_repo = vale_policia_repo or ValePoliciaRepository()
        self.policia_repo = policia_repo or PoliciaRepository()
        self.ticket_repo = ticket_repo or TicketRepository()

    def _eff_local(self, local_id: Optional[str]) -> str:
        return local_id or LOCAL_RESTAURANTE

    def _get_ticket_repo(self) -> TicketRepository:
        if self.ticket_repo.db is not self.repo.db:
            self.ticket_repo.db = self.repo.db
        return self.ticket_repo

    def _sync_ticket_diario_vales(self, fecha: str, local_id: str, vales_canjeados: int):
        """Mantiene sincronizado tickets_diarios.vales_policiales con los vales canjeados del día."""
        eff_local = self._eff_local(local_id)
        t_repo = self._get_ticket_repo()
        td = t_repo.get_ticket_diario_by_fecha(fecha, local_id=eff_local)
        if td:
            td.vales_policiales = vales_canjeados
        else:
            dt = datetime.strptime(fecha, "%Y-%m-%d")
            td = TicketDiario(
                fecha=fecha,
                local_id=eff_local,
                anio=dt.year,
                mes=dt.month,
                dia=dt.day,
                dia_semana=DIAS_SEMANA_ES[dt.weekday()],
                para_unidad=0,
                local=0,
                total_policias=0,
                vales_policiales=vales_canjeados
            )
        t_repo.save_ticket_diario(td)

    def _aplicar_delta_vale_diario(self, fecha: str, local_id: str, tipo_operacion: str, delta: int):
        """
        Efectúa un incremento/decremento en la tabla diaria `vales` y sincroniza `tickets_diarios`,
        asegurando cuadratura entre Vales Policiales y Calendario de Tickets.
        """
        if delta == 0:
            return
        eff_local = self._eff_local(local_id)
        actual = self.repo.get_by_fecha(fecha, local_id=eff_local)
        t_repo = self._get_ticket_repo()
        td = t_repo.get_ticket_diario_by_fecha(fecha, local_id=eff_local)

        ent = actual.vales_entregados if actual else 0
        canj = actual.vales_consumidos if actual else (td.vales_policiales if td else 0)
        obs = actual.observacion if actual else None

        op = (tipo_operacion or "ENTREGA").upper()
        if op == "CANJE":
            canj = max(0, canj + delta)
        else:
            ent = max(0, ent + delta)

        v = Vale(
            fecha=fecha,
            local_id=eff_local,
            vales_entregados=ent,
            vales_consumidos=canj,
            saldo=ent - canj,
            observacion=obs
        )
        self.repo.save(v)
        self._sync_ticket_diario_vales(fecha, eff_local, canj)

    # --- Métodos Diarios ---
    def get_by_fecha(self, fecha: str, local_id: str = "restaurante") -> Optional[Vale]:
        return self.repo.get_by_fecha(fecha, local_id=local_id)

    def get_by_mes(self, anio: int, mes: int, local_id: str = "restaurante") -> List[Vale]:
        return self.repo.get_by_mes(anio, mes, local_id=local_id)

    def get_resumen_mes(self, anio: int, mes: int, local_id: str = "restaurante") -> dict:
        return self.repo.get_resumen_mes(anio, mes, local_id=local_id)

    def guardar_vale(
        self,
        fecha: str,
        vales_entregados: int,
        vales_canjeados: int,
        observacion: Optional[str] = None,
        usuario: str = "USUARIO",
        local_id: str = "restaurante"
    ) -> Tuple[bool, str, Vale]:
        if vales_entregados < 0 or vales_canjeados < 0:
            return False, "Las cantidades de vales no pueden ser negativas.", None

        eff_local = self._eff_local(local_id)
        saldo = vales_entregados - vales_canjeados
        v = Vale(
            fecha=fecha,
            local_id=eff_local,
            vales_entregados=vales_entregados,
            vales_consumidos=vales_canjeados,
            saldo=saldo,
            observacion=observacion
        )

        self.repo.save(v)
        self._sync_ticket_diario_vales(fecha, eff_local, vales_canjeados)

        msg = "Vales guardados exitosamente y cuadrados con Calendario de Tickets."
        if saldo < 0:
            msg += " ⚠️ Advertencia: El saldo es negativo (se canjearon más vales de los entregados)."

        self.audit_repo.registrar(
            accion="GUARDAR_VALE",
            entidad="vales",
            entidad_id=fecha,
            local_id=eff_local,
            detalles=f"Fecha {fecha}: Entregados={vales_entregados}, Canjeados={vales_canjeados}, Saldo={saldo}",
            usuario=usuario
        )

        return True, msg, v

    # --- Vales por Policía (Entregas y Canjes efectuados por policía o sin nombre) ---
    def registrar_vale_policia(
        self,
        policia_id: Optional[int],
        fecha: str,
        cantidad_vales: int,
        tickets_equivalentes: int,
        local_id: str = "restaurante",
        tipo_operacion: str = "ENTREGA",
        observacion: Optional[str] = None,
        usuario: str = "USUARIO"
    ) -> Tuple[bool, str, Optional[int]]:
        if cantidad_vales <= 0:
            return False, "La cantidad de vales debe ser mayor a 0.", None

        pid_clean = int(policia_id) if (policia_id is not None and int(policia_id) > 0) else None
        if pid_clean is not None:
            policia = self.policia_repo.get_by_id(pid_clean)
            if not policia:
                return False, "Policía no encontrado.", None
            det_pol = f"Policía: {policia.apellidos}, {policia.nombres} ({policia.codigo})"
        else:
            det_pol = "Policía: SIN NOMBRE (VALES EN BLANCO)"

        eff_local = self._eff_local(local_id)
        op = (tipo_operacion or "ENTREGA").upper()

        vale = ValePolicia(
            policia_id=pid_clean,
            fecha=fecha,
            local_id=eff_local,
            tipo_operacion=op,
            cantidad_vales=cantidad_vales,
            tickets_equivalentes=tickets_equivalentes,
            observacion=observacion
        )
        vale_id = self.vale_policia_repo.registrar(vale)

        # Cuadrar automáticamente con la tabla diaria vales y el Calendario de Tickets
        self._aplicar_delta_vale_diario(fecha, eff_local, op, cantidad_vales)

        self.audit_repo.registrar(
            accion="REGISTRAR_VALE_POLICIA",
            entidad="vales_policias",
            entidad_id=str(vale_id),
            local_id=eff_local,
            detalles=f"{det_pol} | {cantidad_vales} vales ({tickets_equivalentes} tickets) | Op: {op}",
            usuario=usuario
        )
        accion_txt = "Canje efectuado" if op == "CANJE" else "Entrega registrada"
        return True, f"{accion_txt}: {cantidad_vales} vales cuadrados con Calendario de Tickets.", vale_id

    def actualizar_vale_policia(
        self,
        vale_id: int,
        policia_id: Optional[int],
        fecha: str,
        cantidad_vales: int,
        tickets_equivalentes: int,
        local_id: str = "restaurante",
        tipo_operacion: str = "ENTREGA",
        observacion: Optional[str] = None,
        usuario: str = "USUARIO"
    ) -> Tuple[bool, str]:
        if cantidad_vales <= 0:
            return False, "La cantidad de vales debe ser mayor a 0."

        vale_anterior = self.vale_policia_repo.get_by_id(vale_id)
        if not vale_anterior:
            return False, "El registro de vale no existe."

        eff_local = self._eff_local(local_id)
        op = (tipo_operacion or "ENTREGA").upper()
        pid_clean = int(policia_id) if (policia_id is not None and int(policia_id) > 0) else None

        # Revertir efecto anterior y aplicar el nuevo
        self._aplicar_delta_vale_diario(
            vale_anterior.fecha,
            vale_anterior.local_id or eff_local,
            vale_anterior.tipo_operacion or "ENTREGA",
            -(vale_anterior.cantidad_vales or 0)
        )

        vale = ValePolicia(
            id=vale_id,
            policia_id=pid_clean,
            fecha=fecha,
            local_id=eff_local,
            tipo_operacion=op,
            cantidad_vales=cantidad_vales,
            tickets_equivalentes=tickets_equivalentes,
            observacion=observacion
        )
        self.vale_policia_repo.actualizar(vale)

        self._aplicar_delta_vale_diario(fecha, eff_local, op, cantidad_vales)

        self.audit_repo.registrar(
            accion="ACTUALIZAR_VALE_POLICIA",
            entidad="vales_policias",
            entidad_id=str(vale_id),
            local_id=eff_local,
            detalles=f"Modificado vale ID {vale_id}: {cantidad_vales} vales ({op}) por {tickets_equivalentes} tickets, fecha {fecha}.",
            usuario=usuario
        )
        return True, "Registro de vale actualizado y cuadrado correctamente."

    def eliminar_vale_policia(self, vale_id: int, usuario: str = "USUARIO") -> Tuple[bool, str]:
        vale = self.vale_policia_repo.get_by_id(vale_id)
        if not vale:
            return False, "El registro de vale no existe."

        self._aplicar_delta_vale_diario(
            vale.fecha,
            vale.local_id or "restaurante",
            vale.tipo_operacion or "ENTREGA",
            -(vale.cantidad_vales or 0)
        )

        self.vale_policia_repo.eliminar(vale_id)
        self.audit_repo.registrar(
            accion="ELIMINAR_VALE_POLICIA",
            entidad="vales_policias",
            entidad_id=str(vale_id),
            local_id=vale.local_id,
            detalles=f"Eliminado vale ID {vale_id} ({vale.cantidad_vales} vales - {vale.tipo_operacion}) de policía ID {vale.policia_id}.",
            usuario=usuario
        )
        return True, "Registro de vale eliminado y descontado correctamente."

    def get_vales_policias(self, busqueda: Optional[str] = None, mes_prefijo: Optional[str] = None) -> List[ValePolicia]:
        return self.vale_policia_repo.get_all(busqueda=busqueda, mes_prefijo=mes_prefijo)

    def get_vales_by_policia(self, policia_id: int) -> List[ValePolicia]:
        return self.vale_policia_repo.get_by_policia(policia_id)

    def get_resumen_policias_vales(self, mes_prefijo: Optional[str] = None) -> List[Dict[str, Any]]:
        """Resumen por policía de vales entregados, canjeados (efectuados) y pendientes."""
        movs = self.vale_policia_repo.get_all(mes_prefijo=mes_prefijo)
        resumen: Dict[int, Dict[str, Any]] = {}
        for m in movs:
            pid = m.policia_id if m.policia_id is not None else 0
            if pid not in resumen:
                resumen[pid] = {
                    "policia_id": pid,
                    "codigo": m.policia_codigo or ("SIN NOMBRE" if m.policia_id is None else "-"),
                    "nombre": m.policia_nombre_completo,
                    "area": m.policia_area or "-",
                    "entregados": 0,
                    "canjeados": 0,
                    "pendientes": 0
                }
            if (m.tipo_operacion or "ENTREGA").upper() == "CANJE":
                resumen[pid]["canjeados"] += (m.cantidad_vales or 0)
            else:
                resumen[pid]["entregados"] += (m.cantidad_vales or 0)
            resumen[pid]["pendientes"] = resumen[pid]["entregados"] - resumen[pid]["canjeados"]
        return list(resumen.values())

from typing import List, Optional, Tuple, Dict, Any
from models.cuenta_ticket import MovimientoTicket, ResumenCuentaPolicia
from repositories.cuenta_ticket_repository import CuentaTicketRepository
from repositories.policia_repository import PoliciaRepository
from repositories.auditoria_repository import AuditoriaRepository
from backups.backup_manager import BackupManager


class CuentaTicketService:
    def __init__(
        self,
        repo: Optional[CuentaTicketRepository] = None,
        policia_repo: Optional[PoliciaRepository] = None,
        audit_repo: Optional[AuditoriaRepository] = None
    ):
        self.repo = repo or CuentaTicketRepository()
        self.policia_repo = policia_repo or PoliciaRepository(self.repo.db)
        self.audit_repo = audit_repo or AuditoriaRepository(self.repo.db)

    def registrar_deuda(
        self,
        policia_id: int,
        fecha: str,
        cantidad_tickets: int,
        precio_unitario: float = 12.0,
        monto_total: Optional[float] = None,
        observacion: Optional[str] = None,
        usuario: str = "USUARIO",
        rol: str = "PERSONAL",
        cantidad_tapers: int = 0,
        precio_taper: float = 1.0,
    ) -> Tuple[bool, str, Optional[int]]:
        cant_tk = max(0, int(cantidad_tickets or 0))
        cant_tap = max(0, int(cantidad_tapers or 0))
        if cant_tk <= 0 and cant_tap <= 0:
            return False, "La cantidad de tickets o tapers debe ser mayor a 0.", None

        policia = self.policia_repo.get_by_id(policia_id)
        if not policia:
            return False, "El policía seleccionado no existe.", None

        if monto_total is None or monto_total <= 0:
            monto_total = round(cant_tk * precio_unitario + cant_tap * precio_taper, 2)

        mov = MovimientoTicket(
            policia_id=policia_id,
            fecha=fecha,
            tipo_movimiento="DEBE",
            cantidad_tickets=cant_tk,
            cantidad_tapers=cant_tap,
            precio_unitario=precio_unitario,
            monto_total=monto_total,
            medio_pago=None,
            observacion=observacion,
            creado_por=usuario
        )
        mov_id = self.repo.registrar_movimiento(mov)

        det_items = []
        if cant_tk > 0:
            det_items.append(f"{cant_tk} tickets")
        if cant_tap > 0:
            det_items.append(f"{cant_tap} tapers")
        resumen_items = " + ".join(det_items)

        self.audit_repo.registrar(
            accion="REGISTRAR_DEUDA_TICKETS",
            entidad="policias_cuentas_tickets",
            entidad_id=str(mov_id),
            rol=rol,
            datos_nuevos={
                "policia_id": policia_id, "fecha": fecha, "tipo": "DEBE",
                "cantidad_tickets": cant_tk, "cantidad_tapers": cant_tap,
                "monto_total": monto_total, "observacion": observacion
            },
            detalles=f"Policía: {policia.apellidos}, {policia.nombres} ({policia.codigo}) DEBE {resumen_items} (S/ {monto_total:.2f}) en fecha {fecha}.",
            usuario=usuario
        )
        return True, f"Deuda de {resumen_items} (S/ {monto_total:.2f}) registrada a {policia.apellidos}.", mov_id

    def registrar_pago(
        self,
        policia_id: int,
        fecha: str,
        cantidad_tickets: int,
        monto_total: float,
        medio_pago: str = "TICKETS",
        observacion: Optional[str] = None,
        usuario: str = "USUARIO",
        rol: str = "PERSONAL",
        cantidad_tapers: int = 0,
    ) -> Tuple[bool, str, Optional[int]]:
        cant_tk = max(0, int(cantidad_tickets or 0))
        cant_tap = max(0, int(cantidad_tapers or 0))
        if cant_tk <= 0 and cant_tap <= 0 and (monto_total or 0) <= 0:
            return False, "Debe ingresar al menos tickets o tapers para compensar la deuda.", None

        policia = self.policia_repo.get_by_id(policia_id)
        if not policia:
            return False, "El policía seleccionado no existe.", None

        medio_norm = (medio_pago or "TICKETS").strip().upper() or "TICKETS"
        precio_unitario = round(monto_total / cant_tk, 2) if cant_tk > 0 else 12.0

        mov = MovimientoTicket(
            policia_id=policia_id,
            fecha=fecha,
            tipo_movimiento="PAGO",
            cantidad_tickets=cant_tk,
            cantidad_tapers=cant_tap,
            precio_unitario=precio_unitario,
            monto_total=monto_total,
            medio_pago=medio_norm,
            observacion=observacion,
            creado_por=usuario
        )
        mov_id = self.repo.registrar_movimiento(mov)

        det_items = []
        if cant_tk > 0:
            det_items.append(f"{cant_tk} tickets")
        if cant_tap > 0:
            det_items.append(f"{cant_tap} tapers")
        resumen_items = " + ".join(det_items) if det_items else "abono"

        self.audit_repo.registrar(
            accion="REGISTRAR_PAGO_TICKETS",
            entidad="policias_cuentas_tickets",
            entidad_id=str(mov_id),
            rol=rol,
            datos_nuevos={
                "policia_id": policia_id, "fecha": fecha, "tipo": "PAGO",
                "cantidad_tickets": cant_tk, "cantidad_tapers": cant_tap,
                "monto_total": monto_total, "medio_pago": medio_pago, "observacion": observacion
            },
            detalles=f"Policía: {policia.apellidos}, {policia.nombres} ({policia.codigo}) PAGÓ {resumen_items} (S/ {monto_total:.2f}) vía {medio_pago}.",
            usuario=usuario
        )
        return True, f"Pago de {resumen_items} (S/ {monto_total:.2f}) registrado con éxito.", mov_id

    def eliminar_movimiento(self, mov_id: int, usuario: str = "USUARIO", rol: str = "ADMINISTRADOR", motivo: Optional[str] = None) -> Tuple[bool, str]:
        mov = self.repo.get_by_id(mov_id)
        if not mov:
            return False, "El registro de movimiento no existe."

        self.repo.eliminar_movimiento(mov_id)
        self.audit_repo.registrar(
            accion="ELIMINAR_MOVIMIENTO_TICKETS",
            entidad="policias_cuentas_tickets",
            entidad_id=str(mov_id),
            rol=rol,
            motivo=motivo or "Eliminación directa",
            datos_anteriores={
                "policia_id": mov.policia_id, "fecha": mov.fecha, "tipo": mov.tipo_movimiento,
                "cantidad_tickets": mov.cantidad_tickets, "monto_total": mov.monto_total
            },
            detalles=f"Eliminado movimiento {mov.tipo_movimiento} de {mov.cantidad_tickets} tickets (S/ {mov.monto_total:.2f}) de policía ID {mov.policia_id}.",
            usuario=usuario
        )
        return True, "Registro eliminado correctamente."

    def actualizar_movimiento(
        self,
        mov_id: int,
        fecha: str,
        cantidad_tickets: int,
        precio_unitario: float = 12.0,
        monto_total: Optional[float] = None,
        medio_pago: Optional[str] = None,
        observacion: Optional[str] = None,
        usuario: str = "USUARIO",
        rol: str = "ENCARGADO",
        motivo: Optional[str] = None,
        cantidad_tapers: Optional[int] = None,
        precio_taper: float = 1.0,
    ) -> Tuple[bool, str]:
        mov_actual = self.repo.get_by_id(mov_id)
        if not mov_actual:
            return False, "El registro de movimiento no existe."
        if mov_actual.estado == "ANULADO":
            return False, "No se puede editar un movimiento que ya fue ANULADO."

        cant_tk = max(0, int(cantidad_tickets or 0))
        cant_tap = max(
            0,
            int(mov_actual.cantidad_tapers or 0) if cantidad_tapers is None else int(cantidad_tapers or 0),
        )

        if mov_actual.tipo_movimiento == "DEBE":
            if cant_tk <= 0 and cant_tap <= 0:
                return False, "La cantidad de tickets o tapers debe ser mayor a 0."
            if monto_total is None or monto_total <= 0:
                monto_calc = round(cant_tk * precio_unitario + cant_tap * precio_taper, 2)
            else:
                monto_calc = round(monto_total, 2)
            precio_eff = precio_unitario if precio_unitario > 0 else (round(monto_calc / cant_tk, 2) if cant_tk > 0 else 12.0)
            medio_eff = None
        else:
            if cant_tk <= 0 and cant_tap <= 0 and (monto_total is None or monto_total <= 0):
                return False, "Debe ingresar al menos tickets, tapers pagados o monto."
            if monto_total is None or monto_total <= 0:
                monto_calc = round(cant_tk * precio_unitario + cant_tap * precio_taper, 2)
            else:
                monto_calc = round(monto_total, 2)
            precio_eff = round(monto_calc / cant_tk, 2) if cant_tk > 0 else precio_unitario
            medio_eff = medio_pago or mov_actual.medio_pago or "EFECTIVO"

        motivo_final = (motivo or "").strip() or "Corrección administrativa"

        antes = {
            "fecha": mov_actual.fecha,
            "tipo_movimiento": mov_actual.tipo_movimiento,
            "cantidad_tickets": mov_actual.cantidad_tickets,
            "cantidad_tapers": getattr(mov_actual, "cantidad_tapers", 0),
            "monto_total": mov_actual.monto_total,
            "medio_pago": mov_actual.medio_pago,
            "observacion": mov_actual.observacion,
        }

        mov_editado = MovimientoTicket(
            id=mov_actual.id,
            policia_id=mov_actual.policia_id,
            fecha=fecha,
            tipo_movimiento=mov_actual.tipo_movimiento,
            cantidad_tickets=cant_tk,
            cantidad_tapers=cant_tap,
            precio_unitario=precio_eff,
            monto_total=monto_calc,
            medio_pago=medio_eff,
            observacion=observacion,
            modificado_por=usuario,
            motivo_modificacion=motivo_final,
        )
        self.repo.actualizar_movimiento(mov_editado)

        despues = {
            "fecha": fecha,
            "tipo_movimiento": mov_actual.tipo_movimiento,
            "cantidad_tickets": cant_tk,
            "cantidad_tapers": cant_tap,
            "monto_total": monto_calc,
            "medio_pago": medio_eff,
            "observacion": observacion,
        }

        self.audit_repo.registrar(
            accion="EDITAR_MOVIMIENTO_TICKETS",
            entidad="policias_cuentas_tickets",
            entidad_id=str(mov_id),
            rol=rol,
            motivo=motivo_final,
            datos_anteriores=antes,
            datos_nuevos=despues,
            detalles=(
                f"Editado movimiento {mov_actual.tipo_movimiento} #{mov_id} (Policía ID {mov_actual.policia_id}): "
                f"antes {mov_actual.cantidad_tickets} tk / {getattr(mov_actual, 'cantidad_tapers', 0)} tap (S/ {mov_actual.monto_total:.2f}) en {mov_actual.fecha}; "
                f"ahora {cant_tk} tk / {cant_tap} tap (S/ {monto_calc:.2f}) en {fecha}. Motivo: {motivo_final}"
            ),
            usuario=usuario
        )
        return True, f"Registro {mov_actual.tipo_movimiento} actualizado ({cant_tk} tk, {cant_tap} tap — S/ {monto_calc:.2f})."

    def anular_movimiento(
        self,
        mov_id: int,
        motivo: str,
        usuario: str = "USUARIO",
        rol: str = "ENCARGADO",
        crear_backup: bool = True
    ) -> Tuple[bool, str]:
        """Anula lógicamente un movimiento DEBE o PAGO sin borrarlo del historial permanente."""
        motivo_limpio = (motivo or "").strip()
        if len(motivo_limpio) < 3:
            return False, "Debe ingresar un motivo descriptivo (mínimo 3 caracteres) para anular el movimiento."

        mov = self.repo.get_by_id(mov_id)
        if not mov:
            return False, "El registro de movimiento no existe."
        if mov.estado == "ANULADO":
            return False, "Este movimiento ya se encuentra ANULADO."

        if crear_backup:
            BackupManager(db=self.repo.db).crear_backup_preventivo("anular_cobranza", usuario=usuario, rol=rol)

        antes = {
            "estado": mov.estado,
            "policia_id": mov.policia_id,
            "fecha": mov.fecha,
            "tipo_movimiento": mov.tipo_movimiento,
            "cantidad_tickets": mov.cantidad_tickets,
            "monto_total": mov.monto_total,
        }
        self.repo.anular_movimiento(mov_id, motivo_limpio, usuario)
        despues = {**antes, "estado": "ANULADO", "motivo_anulacion": motivo_limpio}

        self.audit_repo.registrar(
            accion="ANULAR_MOVIMIENTO_TICKETS",
            entidad="policias_cuentas_tickets",
            entidad_id=str(mov_id),
            rol=rol,
            motivo=motivo_limpio,
            datos_anteriores=antes,
            datos_nuevos=despues,
            detalles=f"ANULADO {mov.tipo_movimiento} #{mov_id} ({mov.cantidad_tickets} tk / S/ {mov.monto_total:.2f}) de policía {mov.policia_nombre_completo}. Motivo: {motivo_limpio}",
            usuario=usuario
        )
        return True, f"Movimiento #{mov_id} anulado con constancia en auditoría."

    def get_resumen_cuentas(self, busqueda: Optional[str] = None, solo_deudores: bool = False) -> List[ResumenCuentaPolicia]:
        return self.repo.get_resumen_cuentas(busqueda=busqueda, solo_deudores=solo_deudores)

    def get_resumen_policia_individual(self, policia_id: int) -> Optional[ResumenCuentaPolicia]:
        return self.repo.get_resumen_policia_individual(policia_id)

    def get_movimientos_by_policia(self, policia_id: int, solo_activos: bool = False) -> List[MovimientoTicket]:
        return self.repo.get_movimientos_by_policia(policia_id, solo_activos=solo_activos)

    def get_movimientos_pagos(self, busqueda: Optional[str] = None) -> List[MovimientoTicket]:
        return self.repo.get_movimientos_todos(tipo="PAGO", busqueda=busqueda, solo_activos=True)

    def get_movimientos_deudas(self, busqueda: Optional[str] = None) -> List[MovimientoTicket]:
        return self.repo.get_movimientos_todos(tipo="DEBE", busqueda=busqueda, solo_activos=True)

    def get_deudores_activos(self, busqueda: Optional[str] = None) -> List[ResumenCuentaPolicia]:
        """Retorna únicamente los policías que mantienen saldo pendiente (>0 tickets activos que deben)."""
        return self.repo.get_resumen_cuentas(busqueda=busqueda, solo_deudores=True)

    def get_historial_completo(
        self,
        tipo: Optional[str] = None,
        busqueda: Optional[str] = None,
        fecha_desde: Optional[str] = None,
        fecha_hasta: Optional[str] = None
    ) -> List[MovimientoTicket]:
        """Retorna el historial completo inmutable (activos y anulados) en orden descendente."""
        return self.repo.get_movimientos_todos(
            tipo=tipo,
            busqueda=busqueda,
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            solo_activos=False
        )

    def get_deudas_pendientes_por_fecha(
        self,
        fecha_desde: Optional[str] = None,
        fecha_hasta: Optional[str] = None
    ) -> Dict[str, List[Dict[str, Any]]]:
        """
        Calcula mediante liquidación FIFO cronológica por policía las deudas ACTIVAS aún pendientes.
        Ignora movimientos con estado ANULADO.
        """
        todos = self.repo.get_movimientos_todos(solo_activos=True)
        todos_asc = sorted(todos, key=lambda m: (m.fecha or "", m.id or 0))

        debes_por_pol: Dict[int, List[MovimientoTicket]] = {}
        pagos_tk_por_pol: Dict[int, int] = {}
        pagos_tap_por_pol: Dict[int, int] = {}
        pagos_monto_por_pol: Dict[int, float] = {}

        for m in todos_asc:
            pid = m.policia_id
            if m.tipo_movimiento == "PAGO":
                pagos_tk_por_pol[pid] = pagos_tk_por_pol.get(pid, 0) + (m.cantidad_tickets or 0)
                pagos_tap_por_pol[pid] = pagos_tap_por_pol.get(pid, 0) + (getattr(m, "cantidad_tapers", 0) or 0)
                pagos_monto_por_pol[pid] = round(pagos_monto_por_pol.get(pid, 0.0) + (m.monto_total or 0.0), 2)
            else:
                debes_por_pol.setdefault(pid, []).append(m)

        pendientes_por_fecha: Dict[str, List[Dict[str, Any]]] = {}

        for pid, debe_list in debes_por_pol.items():
            tot_debe_tk = sum(d.cantidad_tickets or 0 for d in debe_list)
            tot_debe_tap = sum(getattr(d, "cantidad_tapers", 0) or 0 for d in debe_list)
            tot_debe_monto = sum(d.monto_total or 0.0 for d in debe_list)
            pagado_tk_rem = pagos_tk_por_pol.get(pid, 0)
            pagado_tap_rem = pagos_tap_por_pol.get(pid, 0)
            pagado_monto_rem = pagos_monto_por_pol.get(pid, 0.0)

            all_tk_paid = pagado_tk_rem >= tot_debe_tk
            all_tap_paid = pagado_tap_rem >= tot_debe_tap
            cash_paid_only = (tot_debe_tap == 0 and tot_debe_monto > 0 and pagado_monto_rem >= tot_debe_monto - 0.01)
            if (all_tk_paid and all_tap_paid) or cash_paid_only:
                continue

            for m in debe_list:
                cant = m.cantidad_tickets or 0
                cant_tap = getattr(m, "cantidad_tapers", 0) or 0
                monto = m.monto_total or 0.0
                if pagado_tk_rem >= cant and pagado_tap_rem >= cant_tap:
                    pagado_tk_rem -= cant
                    pagado_tap_rem -= cant_tap
                    pagado_monto_rem = max(0.0, round(pagado_monto_rem - monto, 2))
                    continue

                used_tk = min(cant, pagado_tk_rem)
                used_tap = min(cant_tap, pagado_tap_rem)
                rem_tk = max(0, cant - used_tk)
                rem_tap = max(0, cant_tap - used_tap)
                pagado_tk_rem = max(0, pagado_tk_rem - used_tk)
                pagado_tap_rem = max(0, pagado_tap_rem - used_tap)

                tot_items = cant + cant_tap
                rem_items = rem_tk + rem_tap
                if monto > 0 and tot_items > 0:
                    if cant_tap == 0 and cant > 0:
                        rem_monto = round(rem_tk * (monto / cant), 2)
                    else:
                        rem_monto = round(monto * (rem_items / tot_items), 2)
                else:
                    rem_monto = max(0.0, round(monto - pagado_monto_rem, 2))
                pagado_monto_rem = max(0.0, round(pagado_monto_rem - (monto - rem_monto), 2))

                f = m.fecha
                if fecha_desde and f < fecha_desde:
                    continue
                if fecha_hasta and f > fecha_hasta:
                    continue

                pendientes_por_fecha.setdefault(f, []).append({
                    "policia_id": pid,
                    "codigo": m.policia_codigo or "",
                    "nombre": m.policia_nombre_completo,
                    "tickets": rem_tk,
                    "tickets_original": cant,
                    "tapers": rem_tap,
                    "tapers_original": cant_tap,
                    "monto": rem_monto,
                    "medio": "PENDIENTE",
                    "obs": m.observacion or ""
                })

        return pendientes_por_fecha

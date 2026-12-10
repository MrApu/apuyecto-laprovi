from typing import List, Optional, Tuple, Dict, Any
from models.taper_delivery import TaperDelivery
from repositories.taper_delivery_repository import TaperDeliveryRepository
from repositories.auditoria_repository import AuditoriaRepository
from backups.backup_manager import BackupManager


class TaperDeliveryService:
    def __init__(
        self,
        repo: Optional[TaperDeliveryRepository] = None,
        audit_repo: Optional[AuditoriaRepository] = None
    ):
        self.repo = repo or TaperDeliveryRepository()
        self.audit_repo = audit_repo or AuditoriaRepository(self.repo.db)

    def registrar_envio(
        self,
        item: TaperDelivery,
        usuario: str = "USUARIO",
        rol: str = "PERSONAL"
    ) -> Tuple[bool, str, Optional[int]]:
        if (item.cantidad_tapers or 0) < 0 or (item.pago_efectivo or 0.0) < 0 or (item.pago_yape or 0.0) < 0 or (item.gasto_delivery or 0.0) < 0:
            return False, "Las cantidades y montos no pueden ser negativos.", None
        if (item.cantidad_tapers or 0) == 0 and (item.pago_efectivo or 0.0) == 0 and (item.pago_yape or 0.0) == 0 and (item.gasto_delivery or 0.0) == 0:
            return False, "Ingrese al menos cantidad de tapers, pago o gasto de delivery.", None

        item.creado_por = usuario
        new_id = self.repo.create(item)
        self.audit_repo.registrar(
            accion="REGISTRAR_TAPER_DELIVERY",
            entidad="tapers_delivery",
            entidad_id=str(new_id),
            local_id=item.local_id,
            rol=rol,
            datos_nuevos={
                "fecha": item.fecha, "cantidad_tapers": item.cantidad_tapers,
                "pago_efectivo": item.pago_efectivo, "pago_yape": item.pago_yape,
                "gasto_delivery": item.gasto_delivery, "medio_pago_gasto": item.medio_pago_gasto,
                "descripcion": item.descripcion
            },
            detalles=(
                f"Envío #{new_id} ({item.fecha}): {item.cantidad_tapers} tapers | "
                f"Cobro EF S/ {item.pago_efectivo:.2f}, Yape S/ {item.pago_yape:.2f} | "
                f"Gasto delivery S/ {item.gasto_delivery:.2f} ({item.medio_pago_gasto})."
            ),
            usuario=usuario
        )
        return True, f"Registro de {item.cantidad_tapers} tapers guardado correctamente.", new_id

    def actualizar_envio(
        self,
        item: TaperDelivery,
        motivo: str,
        usuario: str = "USUARIO",
        rol: str = "ENCARGADO",
        crear_backup: bool = True
    ) -> Tuple[bool, str]:
        if not item.id:
            return False, "ID de registro no especificado."
        motivo_limpio = (motivo or "").strip()
        if len(motivo_limpio) < 3:
            return False, "Debe ingresar un motivo descriptivo (mínimo 3 caracteres)."

        anterior = self.repo.get_by_id(item.id)
        if not anterior:
            return False, "Registro no encontrado."
        if anterior.estado == "ANULADO":
            return False, "No se puede editar un registro ya ANULADO."

        if crear_backup:
            BackupManager(db=self.repo.db).crear_backup_preventivo("editar_taper_delivery", usuario=usuario, rol=rol)

        antes = {
            "fecha": anterior.fecha, "local_id": anterior.local_id,
            "cantidad_tapers": anterior.cantidad_tapers,
            "pago_efectivo": anterior.pago_efectivo, "pago_yape": anterior.pago_yape,
            "gasto_delivery": anterior.gasto_delivery, "medio_pago_gasto": anterior.medio_pago_gasto,
            "descripcion": anterior.descripcion
        }

        item.modificado_por = usuario
        item.motivo_modificacion = motivo_limpio
        self.repo.update(item)

        despues = {
            "fecha": item.fecha, "local_id": item.local_id,
            "cantidad_tapers": item.cantidad_tapers,
            "pago_efectivo": item.pago_efectivo, "pago_yape": item.pago_yape,
            "gasto_delivery": item.gasto_delivery, "medio_pago_gasto": item.medio_pago_gasto,
            "descripcion": item.descripcion
        }
        self.audit_repo.registrar(
            accion="EDITAR_TAPER_DELIVERY",
            entidad="tapers_delivery",
            entidad_id=str(item.id),
            local_id=item.local_id,
            rol=rol,
            motivo=motivo_limpio,
            datos_anteriores=antes,
            datos_nuevos=despues,
            detalles=f"Editado Tapers/Delivery #{item.id} ({item.fecha}): {item.cantidad_tapers} tapers, Cobro S/ {item.total_cobrado:.2f}, Gasto S/ {item.gasto_delivery:.2f}.",
            usuario=usuario
        )
        return True, f"Registro #{item.id} actualizado correctamente."

    def anular_envio(
        self,
        item_id: int,
        motivo: str,
        usuario: str = "USUARIO",
        rol: str = "ENCARGADO",
        crear_backup: bool = True
    ) -> Tuple[bool, str]:
        motivo_limpio = (motivo or "").strip()
        if len(motivo_limpio) < 3:
            return False, "Debe ingresar un motivo descriptivo (mínimo 3 caracteres)."

        anterior = self.repo.get_by_id(item_id)
        if not anterior:
            return False, "Registro no encontrado."
        if anterior.estado == "ANULADO":
            return False, "Este registro ya está ANULADO."

        if crear_backup:
            BackupManager(db=self.repo.db).crear_backup_preventivo("anular_taper_delivery", usuario=usuario, rol=rol)

        antes = {
            "estado": anterior.estado, "fecha": anterior.fecha,
            "cantidad_tapers": anterior.cantidad_tapers,
            "total_cobrado": anterior.total_cobrado, "gasto_delivery": anterior.gasto_delivery
        }
        self.repo.anular(item_id, motivo_limpio, usuario)
        self.audit_repo.registrar(
            accion="ANULAR_TAPER_DELIVERY",
            entidad="tapers_delivery",
            entidad_id=str(item_id),
            local_id=anterior.local_id,
            rol=rol,
            motivo=motivo_limpio,
            datos_anteriores=antes,
            datos_nuevos={**antes, "estado": "ANULADO", "motivo_modificacion": motivo_limpio},
            detalles=f"ANULADO Tapers/Delivery #{item_id} ({anterior.cantidad_tapers} tapers, S/ {anterior.total_cobrado:.2f}). Motivo: {motivo_limpio}",
            usuario=usuario
        )
        return True, f"Registro #{item_id} anulado con constancia en auditoría."

    def get_mes(self, anio: int, mes: int, local_id: Optional[str] = None, incluir_anulados: bool = True) -> List[TaperDelivery]:
        return self.repo.get_by_mes(anio, mes, local_id=local_id, incluir_anulados=incluir_anulados)

    def get_resumen_mes(self, anio: int, mes: int, local_id: Optional[str] = None) -> Dict[str, Any]:
        return self.repo.get_resumen_mes(anio, mes, local_id=local_id)

    def get_mapa_mes(self, anio: int, mes: int, local_id: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
        return self.repo.get_mapa_mes(anio, mes, local_id=local_id)

    def guardar_o_actualizar_dia(
        self,
        fecha: str,
        cantidad_tapers: int,
        pago_efectivo: float,
        pago_yape: float,
        gasto_delivery: float,
        medio_pago_gasto: str = "EFECTIVO",
        local_id: str = "restaurante",
        observacion: Optional[str] = None,
        usuario: str = "USUARIO",
        rol: str = "PERSONAL",
        motivo: Optional[str] = None,
    ) -> Tuple[bool, str, Optional[int]]:
        """
        Guarda o actualiza el registro diario de tapers (conteo, cobros EF/Yape y gasto delivery)
        desde Calendario de Tickets y su modal del día.
        """
        if cantidad_tapers < 0 or pago_efectivo < 0 or pago_yape < 0 or gasto_delivery < 0:
            return False, "Los valores de tapers y montos no pueden ser negativos.", None

        eff_local = "restaurante" if (not local_id or local_id == "consolidado") else local_id
        medio_eff = (medio_pago_gasto or "EFECTIVO").strip().upper()
        existentes = self.repo.get_activos_by_fecha(fecha, eff_local)
        todo_cero = (
            cantidad_tapers == 0
            and round(pago_efectivo, 2) == 0.0
            and round(pago_yape, 2) == 0.0
            and round(gasto_delivery, 2) == 0.0
        )

        if not existentes:
            if todo_cero:
                return True, "Sin datos de tapers por registrar.", None
            item = TaperDelivery(
                fecha=fecha,
                local_id=eff_local,
                cantidad_tapers=cantidad_tapers,
                pago_efectivo=round(pago_efectivo, 2),
                pago_yape=round(pago_yape, 2),
                gasto_delivery=round(gasto_delivery, 2),
                medio_pago_gasto=medio_eff,
                descripcion=observacion,
            )
            return self.registrar_envio(item, usuario=usuario, rol=rol)

        principal = existentes[-1]
        for extra in existentes[:-1]:
            # Unifica si hubiese registros previos fragmentados en la misma fecha/sede
            self.anular_envio(
                extra.id,
                motivo=motivo or "Consolidado en registro único del día (Calendario Tickets)",
                usuario=usuario,
                rol=rol,
                crear_backup=False,
            )

        cambio = (
            principal.cantidad_tapers != cantidad_tapers
            or round(principal.pago_efectivo, 2) != round(pago_efectivo, 2)
            or round(principal.pago_yape, 2) != round(pago_yape, 2)
            or round(principal.gasto_delivery, 2) != round(gasto_delivery, 2)
            or (principal.medio_pago_gasto or "EFECTIVO").upper() != medio_eff
            or (observacion is not None and (principal.descripcion or "") != (observacion or ""))
        )
        if not cambio:
            return True, "Registro de tapers sin cambios.", principal.id

        if todo_cero:
            ok_an, msg_an = self.anular_envio(
                principal.id,
                motivo=(motivo or "").strip() or "Registro puesto en 0 desde Calendario Tickets",
                usuario=usuario,
                rol=rol,
                crear_backup=False,
            )
            return ok_an, msg_an, principal.id

        principal.cantidad_tapers = cantidad_tapers
        principal.pago_efectivo = round(pago_efectivo, 2)
        principal.pago_yape = round(pago_yape, 2)
        principal.gasto_delivery = round(gasto_delivery, 2)
        principal.medio_pago_gasto = medio_eff
        if observacion is not None:
            principal.descripcion = observacion

        ok_up, msg_up = self.actualizar_envio(
            principal,
            motivo=(motivo or "").strip() or "Actualización de tapers desde Calendario Tickets",
            usuario=usuario,
            rol=rol,
            crear_backup=False,
        )
        return ok_up, msg_up, principal.id

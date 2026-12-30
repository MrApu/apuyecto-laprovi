from datetime import datetime, timedelta
from typing import List, Optional, Tuple, Dict, Any

from database.connection import DatabaseManager
from models.vale_impreso import ValeImpreso, ItemBloqueImpresion, formatear_codigo_blp
from repositories.vale_impreso_repository import ValeImpresoRepository
from repositories.vale_repository import ValeRepository
from repositories.vale_policia_repository import ValePoliciaRepository
from repositories.policia_repository import PoliciaRepository
from repositories.ticket_repository import TicketRepository
from repositories.auditoria_repository import AuditoriaRepository
from services.vale_service import ValeService
from services.thermal_printer_service import ThermalPrinterService, ThermalPrinterConfig


class ValeImpresoService:
    """
    Orquesta la generación correlativa (BLP-000001+), impresión por bloque con corte individual,
    reimpresión, anulación y enlace automático con Vales Entregados (Calendario de Tickets).
    """

    def __init__(
        self,
        db: Optional[DatabaseManager] = None,
        repo: Optional[ValeImpresoRepository] = None,
        vale_service: Optional[ValeService] = None,
        printer_service: Optional[ThermalPrinterService] = None,
        auditoria_repo: Optional[AuditoriaRepository] = None,
    ):
        self.db = db or DatabaseManager.get_instance()
        self.repo = repo or ValeImpresoRepository(self.db)
        self.auditoria_repo = auditoria_repo or AuditoriaRepository(self.db)
        self.vale_pol_repo = ValePoliciaRepository(self.db)
        self.vale_service = vale_service or ValeService(
            vale_repo=ValeRepository(self.db),
            audit_repo=self.auditoria_repo,
            vale_policia_repo=self.vale_pol_repo,
            policia_repo=PoliciaRepository(self.db),
            ticket_repo=TicketRepository(self.db),
        )
        self.printer_service = printer_service or ThermalPrinterService()

    def get_next_codigo(self) -> str:
        return self.repo.get_next_codigo()

    def get_all(self, **kwargs) -> List[ValeImpreso]:
        return self.repo.get_all(**kwargs)

    def get_resumen(self, fecha_hoy: Optional[str] = None, local_id: str = "restaurante") -> Dict[str, Any]:
        return self.repo.get_resumen(fecha_hoy=fecha_hoy, local_id=local_id)

    def generar_lote(
        self,
        items: List[ItemBloqueImpresion],
        fecha_emision: str,
        hora_emision: str,
        fecha_valido_hasta: str,
        atiende: str = "CAJA 1",
        local_id: str = "restaurante",
        enlazar_calendario: bool = True,
        impresora: Optional[str] = None,
        usuario: str = "USUARIO",
        observacion_lote: Optional[str] = None,
    ) -> Tuple[bool, str, List[ValeImpreso]]:
        """
        Genera los registros BLP-XXXXXX por bloque (uno por cada vale individual),
        y si enlazar_calendario=True registra automáticamente el ENTREGA en vales_policias
        y actualiza el Calendario de Tickets (vales_entregados).
        """
        valid_items = [
            it for it in items
            if int(it.cantidad or 0) > 0 and (bool(it.sin_nombre) or (it.policia_id is not None and int(it.policia_id) > 0))
        ]
        if not valid_items:
            return False, "Agrega al menos un bloque con cantidad >= 1 (con policía o en modo Sin Nombre).", []

        atiende_clean = (atiende or "CAJA 1").strip().upper() or "CAJA 1"
        fecha_emi = (fecha_emision or datetime.now().strftime("%Y-%m-%d")).strip()[:10]
        hora_emi = (hora_emision or datetime.now().strftime("%H:%M")).strip()
        fecha_val = (
            (fecha_valido_hasta or "").strip()[:10]
            or (datetime.strptime(fecha_emi, "%Y-%m-%d") + timedelta(days=30)).strftime("%Y-%m-%d")
        )
        lote_id = datetime.now().strftime("LOTE-%Y%m%d-%H%M%S")

        next_corr = self.repo.get_next_correlativo()
        generados: List[ValeImpreso] = []
        enlaces_creados: List[int] = []

        for item in valid_items:
            cant = int(item.cantidad)
            tk_por_vale = max(1, int(item.tickets_por_vale or 1))
            total_tk = cant * tk_por_vale
            es_sin_nombre = bool(item.sin_nombre) or not (item.policia_id and int(item.policia_id) > 0)
            pid_target = None if es_sin_nombre else int(item.policia_id)

            corr_inicio_pol = next_corr
            corr_fin_pol = next_corr + cant - 1
            cod_ini = formatear_codigo_blp(corr_inicio_pol)
            cod_fin = formatear_codigo_blp(corr_fin_pol)
            rango_txt = cod_ini if cant == 1 else f"{cod_ini} al {cod_fin}"

            vale_policia_id: Optional[int] = None
            if enlazar_calendario:
                prefix_obs = "Impresión SIN NOMBRE" if es_sin_nombre else "Impresión bloque"
                obs_auto = f"{prefix_obs} {rango_txt}"
                if observacion_lote:
                    obs_auto = f"{obs_auto} | {observacion_lote}"
                ok_v, msg_v, vp_id = self.vale_service.registrar_vale_policia(
                    policia_id=pid_target,
                    fecha=fecha_emi,
                    cantidad_vales=cant,
                    tickets_equivalentes=total_tk,
                    local_id=local_id,
                    tipo_operacion="ENTREGA",
                    observacion=obs_auto,
                    usuario=usuario,
                )
                if not ok_v:
                    # Revertir enlaces previos si falla a mitad del bloque
                    for prev_vp in enlaces_creados:
                        self.vale_service.eliminar_vale_policia(prev_vp, usuario=usuario)
                    return False, f"Error enlazando vales con calendario para {item.nombre_en_cola}: {msg_v}", []
                vale_policia_id = vp_id
                if vp_id is not None:
                    enlaces_creados.append(vp_id)

            for _ in range(cant):
                cod = formatear_codigo_blp(next_corr)
                generados.append(
                    ValeImpreso(
                        codigo=cod,
                        correlativo=next_corr,
                        lote_id=lote_id,
                        policia_id=pid_target,
                        apellidos_impresos="" if es_sin_nombre else item.nombre_impreso,
                        sin_nombre=es_sin_nombre,
                        atiende=atiende_clean,
                        fecha_emision=fecha_emi,
                        hora_emision=hora_emi,
                        fecha_valido_hasta=fecha_val,
                        local_id=local_id,
                        vale_policia_id=vale_policia_id,
                        impresora=impresora,
                        estado="EMITIDO",
                        creado_por=usuario,
                    )
                )
                next_corr += 1

        try:
            self.repo.insert_lote(generados)
        except Exception as exc:
            for prev_vp in enlaces_creados:
                self.vale_service.eliminar_vale_policia(prev_vp, usuario=usuario)
            return False, f"No se pudo guardar el lote de vales impresos: {exc}", []

        primer = generados[0].codigo
        ultimo = generados[-1].codigo
        rango_msg = primer if len(generados) == 1 else f"{primer} al {ultimo}"
        self.auditoria_repo.registrar(
            accion="EMITIR_VALES_BLP",
            entidad="vales_impresos",
            entidad_id=lote_id,
            detalles=f"{len(generados)} vale(s) {rango_msg} (Calendario enlazado: {'SÍ' if enlazar_calendario else 'NO'})",
            usuario=usuario,
            local_id=local_id,
            datos_nuevos={"lote_id": lote_id, "cantidad": len(generados), "rango": rango_msg},
        )
        return True, f"Se generaron {len(generados)} vale(s) ({rango_msg}).", generados

    def generar_e_imprimir_bloque(
        self,
        items: List[ItemBloqueImpresion],
        fecha_emision: str,
        hora_emision: str,
        fecha_valido_hasta: str,
        atiende: str = "CAJA 1",
        local_id: str = "restaurante",
        enlazar_calendario: bool = True,
        printer_config: Optional[ThermalPrinterConfig] = None,
        usuario: str = "USUARIO",
        observacion_lote: Optional[str] = None,
    ) -> Tuple[bool, str, List[ValeImpreso]]:
        """
        Genera los códigos BLP-, registra Vales Entregados en el calendario y envía cada vale
        como un trabajo separado con autocorte a la impresora térmica configurada.
        """
        cfg = printer_config or ThermalPrinterConfig()
        p_name, _, _ = self.printer_service.resolver_impresora(cfg.printer_name)

        ok_gen, msg_gen, generados = self.generar_lote(
            items=items,
            fecha_emision=fecha_emision,
            hora_emision=hora_emision,
            fecha_valido_hasta=fecha_valido_hasta,
            atiende=atiende,
            local_id=local_id,
            enlazar_calendario=enlazar_calendario,
            impresora=p_name or cfg.printer_name or "Xprinter 80mm",
            usuario=usuario,
            observacion_lote=observacion_lote,
        )
        if not ok_gen:
            return False, msg_gen, []

        ok_imp, count_imp, msg_imp = self.printer_service.imprimir_lote(generados, config=cfg)
        if ok_imp:
            return True, f"{msg_gen} {msg_imp}", generados
        # Los registros BLP y su enlace quedan guardados para que pueda reimprimir en cuanto conecte la impresora
        return False, f"{msg_gen} Sin embargo, no se pudo imprimir: {msg_imp}", generados

    def reimprimir_vales(
        self,
        vale_ids: List[int],
        printer_config: Optional[ThermalPrinterConfig] = None,
        usuario: str = "USUARIO",
    ) -> Tuple[bool, str]:
        """Reimprime vales existentes SIN duplicar códigos BLP- ni registros en el calendario."""
        vales = self.repo.get_by_ids(vale_ids)
        activos = [v for v in vales if v.estado == "EMITIDO"]
        if not activos:
            return False, "No hay vales vigentes seleccionados para reimprimir (los anulados no se reimprimen)."

        ok, count, msg = self.printer_service.imprimir_lote(activos, config=printer_config)
        if ok:
            self.auditoria_repo.registrar(
                accion="REIMPRIMIR_VALES_BLP",
                entidad="vales_impresos",
                entidad_id=",".join(str(v.id) for v in activos),
                detalles=f"Reimpresos {len(activos)} vale(s): {', '.join(v.codigo for v in activos[:10])}",
                usuario=usuario,
            )
        return ok, msg

    def anular_vales(
        self,
        vale_ids: List[int],
        motivo: str,
        usuario: str = "USUARIO",
    ) -> Tuple[bool, str]:
        """Anula vales impresos y descuenta proporcionalmente su enlace en Vales Entregados."""
        motivo_clean = (motivo or "").strip()
        if not motivo_clean:
            return False, "Ingresa un motivo para anular."

        vales = self.repo.get_by_ids(vale_ids)
        activos = [v for v in vales if v.estado == "EMITIDO"]
        if not activos:
            return False, "Los vales seleccionados ya estaban anulados o no existen."

        ids_anular = [int(v.id) for v in activos if v.id is not None]
        self.repo.marcar_anulados(ids_anular, motivo_clean)

        # Ajustar registros vinculados en vales_policias y vales/tickets_diarios
        por_vp: Dict[int, List[ValeImpreso]] = {}
        for v in activos:
            if v.vale_policia_id:
                por_vp.setdefault(int(v.vale_policia_id), []).append(v)

        for vp_id, lista_v in por_vp.items():
            vp = self.vale_pol_repo.get_by_id(vp_id)
            if not vp:
                continue
            quedan_rows = self.db.execute_query(
                "SELECT COUNT(*) AS c FROM vales_impresos WHERE vale_policia_id = ? AND estado = 'EMITIDO'",
                (vp_id,),
            )
            quedan = int(quedan_rows[0]["c"] or 0) if quedan_rows else 0
            anul_cnt = len(lista_v)

            if quedan <= 0 or anul_cnt >= int(vp.cantidad_vales or 0):
                self.vale_service.eliminar_vale_policia(vp_id, usuario=usuario)
            else:
                # Proporción de tickets por vale
                tk_por_vale = max(1, round(int(vp.tickets_equivalentes or 1) / max(1, int(vp.cantidad_vales or 1))))
                tk_quitar = min(int(vp.tickets_equivalentes or 0), anul_cnt * tk_por_vale)
                nuevo_val = max(1, int(vp.cantidad_vales) - anul_cnt)
                nuevo_tk = max(1, int(vp.tickets_equivalentes) - tk_quitar)
                self.db.execute_non_query(
                    "UPDATE vales_policias SET cantidad_vales = ?, tickets_equivalentes = ? WHERE id = ?",
                    (nuevo_val, nuevo_tk, vp_id),
                )
                self.vale_service._aplicar_delta_vale_diario(
                    vp.fecha,
                    vp.local_id or "restaurante",
                    vp.tipo_operacion or "ENTREGA",
                    -anul_cnt,
                )

        self.auditoria_repo.registrar(
            accion="ANULAR_VALES_BLP",
            entidad="vales_impresos",
            entidad_id=",".join(str(i) for i in ids_anular),
            detalles=f"Anulados {len(activos)} vale(s): {', '.join(v.codigo for v in activos[:10])}",
            usuario=usuario,
            motivo=motivo_clean,
        )
        return True, f"Se anularon {len(activos)} vale(s) y se actualizó el calendario."

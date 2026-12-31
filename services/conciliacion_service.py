import calendar
from datetime import datetime
from typing import Dict, Any, List, Optional

from database.connection import DatabaseManager
from models.local import LOCAL_RESTAURANTE, LOCAL_NAMES
from models.ticket import DIAS_SEMANA_ES
from repositories.auditoria_repository import AuditoriaRepository
from repositories.compra_repository import CompraRepository
from repositories.cuenta_ticket_repository import CuentaTicketRepository
from repositories.gasto_repository import GastoRepository
from repositories.mes_repository import MesRepository
from repositories.pago_personal_repository import PagoPersonalRepository
from repositories.pago_repository import PagoRepository
from repositories.taper_delivery_repository import TaperDeliveryRepository
from repositories.ticket_repository import TicketRepository
from repositories.vale_repository import ValeRepository
from repositories.venta_repository import VentaRepository
from services.consistency_checker import ConsistencyChecker
from services.cuenta_ticket_service import CuentaTicketService


class ConciliacionService:
    """
    Servicio de Conciliación de Operaciones (Versión 2.0):
    - Compara tickets registrados en Calendario, Matriz y Ventas Diarias vs cobros y deudas activas.
    - Identifica deudas pendientes activas (excluyendo movimientos ANULADOS).
    - Compara ingresos y egresos por medio de pago: Efectivo vs Yape (incluyendo Tapers y Delivery).
    - Detecta diferencias e inconsistencias en los cierres diarios.
    """

    def __init__(self, db: Optional[DatabaseManager] = None):
        self.db = db or DatabaseManager.get_instance()
        self.venta_repo = VentaRepository(self.db)
        self.compra_repo = CompraRepository(self.db)
        self.gasto_repo = GastoRepository(self.db)
        self.pago_pers_repo = PagoPersonalRepository(self.db)
        self.ticket_repo = TicketRepository(self.db)
        self.vale_repo = ValeRepository(self.db)
        self.pago_repo = PagoRepository(self.db)
        self.mes_repo = MesRepository(self.db)
        self.taper_repo = TaperDeliveryRepository(self.db)
        self.cuenta_repo = CuentaTicketRepository(self.db)
        self.cuenta_service = CuentaTicketService(
            repo=self.cuenta_repo,
            audit_repo=AuditoriaRepository(self.db),
        )
        self.consistency_checker = ConsistencyChecker(
            ticket_repo=self.ticket_repo,
            vale_repo=self.vale_repo,
            pago_repo=self.pago_repo,
            venta_repo=self.venta_repo,
            mes_repo=self.mes_repo,
        )

    @staticmethod
    def _clasificar_medio(medio: Optional[str]) -> str:
        m = (medio or "EFECTIVO").strip().upper()
        if m == "EFECTIVO":
            return "efectivo"
        if "YAPE" in m:
            return "yape"
        return "otros"

    @staticmethod
    def _acumular_egreso(mapa_dia: Dict[str, Dict[str, float]], fecha: str, monto: float, medio: Optional[str]):
        bucket = ConciliacionService._clasificar_medio(medio)
        slot = mapa_dia.setdefault(fecha, {"efectivo": 0.0, "yape": 0.0, "otros": 0.0, "total": 0.0})
        slot[bucket] = round(slot[bucket] + float(monto or 0.0), 2)
        slot["total"] = round(slot["total"] + float(monto or 0.0), 2)

    def get_conciliacion_mensual(self, anio: int, mes: int, local_id: str = "restaurante") -> Dict[str, Any]:
        num_dias = calendar.monthrange(anio, mes)[1]
        f_desde = f"{anio:04d}-{mes:02d}-01"
        f_hasta = f"{anio:04d}-{mes:02d}-{num_dias:02d}"
        incluir_cobranzas = True

        # 1. Cargar datos base del período
        ventas_map = {v.fecha: v for v in self.venta_repo.get_by_mes(anio, mes, local_id)}
        tickets_map = {t.fecha: t for t in self.ticket_repo.get_tickets_diarios_mes(anio, mes, local_id)}
        vales_map = {v.fecha: v for v in self.vale_repo.get_by_mes(anio, mes, local_id)}
        tapers_list = self.taper_repo.get_by_mes(anio, mes, local_id, incluir_anulados=False)

        mes_obj = self.mes_repo.get_by_anio_mes(anio, mes)
        matriz_raw = self.ticket_repo.get_tickets_matriz_mes(mes_obj.id, local_id=local_id) if mes_obj else {}
        matriz_por_dia: Dict[int, int] = {}
        for _pid, dias_dict in matriz_raw.items():
            for d_num, val in dias_dict.items():
                if val == 1:
                    matriz_por_dia[d_num] = matriz_por_dia.get(d_num, 0) + 1

        # Egresos operativos agrupados por fecha y medio
        egresos_por_dia: Dict[str, Dict[str, float]] = {}
        for c in self.compra_repo.get_by_mes(anio, mes, local_id):
            self._acumular_egreso(egresos_por_dia, c.fecha, c.total or 0.0, c.medio_pago)
        for g in self.gasto_repo.get_by_mes(anio, mes, local_id):
            self._acumular_egreso(egresos_por_dia, g.fecha, g.monto or 0.0, g.medio_pago)
        for p in self.pago_pers_repo.get_by_mes(anio, mes, local_id):
            self._acumular_egreso(egresos_por_dia, p.fecha, p.monto or 0.0, p.medio_pago)

        # Tapers & Delivery por día
        tapers_por_dia: Dict[str, Dict[str, float]] = {}
        for t in tapers_list:
            slot = tapers_por_dia.setdefault(
                t.fecha,
                {
                    "cantidad_tapers": 0,
                    "pago_efectivo": 0.0,
                    "pago_yape": 0.0,
                    "total_cobrado": 0.0,
                    "gasto_efectivo": 0.0,
                    "gasto_yape": 0.0,
                    "gasto_otros": 0.0,
                    "gasto_total": 0.0,
                },
            )
            slot["cantidad_tapers"] += int(t.cantidad_tapers or 0)
            slot["pago_efectivo"] = round(slot["pago_efectivo"] + (t.pago_efectivo or 0.0), 2)
            slot["pago_yape"] = round(slot["pago_yape"] + (t.pago_yape or 0.0), 2)
            slot["total_cobrado"] = round(slot["total_cobrado"] + (t.total_cobrado or 0.0), 2)
            slot["gasto_total"] = round(slot["gasto_total"] + (t.gasto_delivery or 0.0), 2)
            bucket_g = self._clasificar_medio(t.medio_pago_gasto)
            if bucket_g == "efectivo":
                slot["gasto_efectivo"] = round(slot["gasto_efectivo"] + (t.gasto_delivery or 0.0), 2)
            elif bucket_g == "yape":
                slot["gasto_yape"] = round(slot["gasto_yape"] + (t.gasto_delivery or 0.0), 2)
            else:
                slot["gasto_otros"] = round(slot["gasto_otros"] + (t.gasto_delivery or 0.0), 2)

        # Movimientos de Cobranzas / Cuentas de Tickets (activos del mes)
        movs_pagos = self.cuenta_repo.get_movimientos_todos(
            tipo="PAGO", fecha_desde=f_desde, fecha_hasta=f_hasta, solo_activos=True
        ) if incluir_cobranzas else []
        movs_debes = self.cuenta_repo.get_movimientos_todos(
            tipo="DEBE", fecha_desde=f_desde, fecha_hasta=f_hasta, solo_activos=True
        ) if incluir_cobranzas else []

        cobros_por_dia: Dict[str, Dict[str, float]] = {}
        for m in movs_pagos:
            # La deuda y pago de tickets/tapers es exclusiva entre tickets/tapers y NO afecta el dinero entregado en caja.
            slot = cobros_por_dia.setdefault(
                m.fecha, {"tickets": 0, "tapers": 0, "efectivo": 0.0, "yape": 0.0, "otros": 0.0, "monto": 0.0}
            )
            slot["tickets"] += int(m.cantidad_tickets or 0)
            slot["tapers"] += int(getattr(m, "cantidad_tapers", 0) or 0)
            slot["monto"] = round(slot["monto"] + float(m.monto_total or 0.0), 2)
            slot["otros"] = round(slot["otros"] + float(m.monto_total or 0.0), 2)

        deudas_mes_por_dia: Dict[str, Dict[str, float]] = {}
        for m in movs_debes:
            slot = deudas_mes_por_dia.setdefault(m.fecha, {"tickets": 0, "monto": 0.0})
            slot["tickets"] += int(m.cantidad_tickets or 0)
            slot["monto"] = round(slot["monto"] + float(m.monto_total or 0.0), 2)

        # Inconsistencias técnicas existentes
        incons_checker = self.consistency_checker.verificar_mes(anio, mes, local_id=local_id)
        incons_por_fecha: Dict[str, List[Dict[str, Any]]] = {}
        for inc in incons_checker:
            incons_por_fecha.setdefault(inc["fecha"], []).append(inc)

        # 2. Construcción día a día y detección de diferencias
        dias_detalle: List[Dict[str, Any]] = []
        diferencias: List[Dict[str, Any]] = []

        tot_ventas_ef = 0.0
        tot_ventas_yp = 0.0
        tot_cobros_tk_ef = 0.0
        tot_cobros_tk_yp = 0.0
        tot_cobros_tk_otros = 0.0
        tot_tapers_ef = 0.0
        tot_tapers_yp = 0.0
        tot_tapers_cant = 0

        tot_egresos_ef = 0.0
        tot_egresos_yp = 0.0
        tot_egresos_otros = 0.0
        tot_delivery_ef = 0.0
        tot_delivery_yp = 0.0
        tot_delivery_otros = 0.0

        tot_tickets_cal = 0
        tot_tickets_ventas = 0
        tot_tickets_matriz = sum(matriz_por_dia.values())
        tot_tickets_cobrados_mes = 0
        tot_tickets_debe_mes = 0
        tot_vales_entregados = 0
        tot_vales_consumidos = 0

        for dia in range(1, num_dias + 1):
            fecha_str = f"{anio:04d}-{mes:02d}-{dia:02d}"
            dt = datetime(anio, mes, dia)
            dia_sem = DIAS_SEMANA_ES[dt.weekday()]

            v = ventas_map.get(fecha_str)
            td = tickets_map.get(fecha_str)
            vl = vales_map.get(fecha_str)
            eg = egresos_por_dia.get(fecha_str, {"efectivo": 0.0, "yape": 0.0, "otros": 0.0, "total": 0.0})
            tp = tapers_por_dia.get(fecha_str, {
                "cantidad_tapers": 0, "pago_efectivo": 0.0, "pago_yape": 0.0, "total_cobrado": 0.0,
                "gasto_efectivo": 0.0, "gasto_yape": 0.0, "gasto_otros": 0.0, "gasto_total": 0.0,
            })
            cb = cobros_por_dia.get(fecha_str, {"tickets": 0, "efectivo": 0.0, "yape": 0.0, "otros": 0.0, "monto": 0.0})
            db_dia = deudas_mes_por_dia.get(fecha_str, {"tickets": 0, "monto": 0.0})

            v_ef = round(v.efectivo or 0.0, 2) if v else 0.0
            v_yp = round(v.yape or 0.0, 2) if v else 0.0
            tk_venta = int(v.cantidad_tickets or 0) if v else 0
            tk_cal = int(td.total_policias or 0) if td else 0
            tk_matriz = int(matriz_por_dia.get(dia, 0)) if incluir_cobranzas else 0
            v_ent = int(vl.vales_entregados or 0) if vl else 0
            v_con = int(vl.vales_consumidos or 0) if vl else 0

            ing_ef_dia = round(v_ef + tp["pago_efectivo"], 2)
            ing_yp_dia = round(v_yp + tp["pago_yape"], 2)
            egr_ef_dia = round(eg["efectivo"] + tp["gasto_efectivo"], 2)
            egr_yp_dia = round(eg["yape"] + tp["gasto_yape"], 2)

            saldo_ef_dia = round(ing_ef_dia - egr_ef_dia, 2)
            saldo_yp_dia = round(ing_yp_dia - egr_yp_dia, 2)

            diff_tk = tk_cal - tk_venta
            alertas_dia: List[str] = []

            if diff_tk != 0 and (tk_cal > 0 or tk_venta > 0):
                msg = f"Tickets Calendario ({tk_cal}) ≠ Ventas ({tk_venta}) [dif {diff_tk:+d}]"
                alertas_dia.append(msg)
                diferencias.append({
                    "fecha": fecha_str,
                    "severidad": "ADVERTENCIA",
                    "tipo": "TICKETS_CAL_VS_VENTAS",
                    "detalle": msg,
                })

            if incluir_cobranzas and tk_matriz > 0 and tk_matriz != tk_cal:
                msg = f"Matriz nominal ({tk_matriz}) ≠ Calendario ({tk_cal})"
                alertas_dia.append(msg)
                diferencias.append({
                    "fecha": fecha_str,
                    "severidad": "INFO",
                    "tipo": "TICKETS_MATRIZ_VS_CAL",
                    "detalle": msg,
                })

            if v is None and (tk_cal > 0 or tp["cantidad_tapers"] > 0 or eg["total"] > 0):
                msg = "Actividad operativa sin cierre de Venta Diaria (EF/YP)"
                alertas_dia.append(msg)
                diferencias.append({
                    "fecha": fecha_str,
                    "severidad": "ADVERTENCIA",
                    "tipo": "SIN_CIERRE_VENTA",
                    "detalle": msg,
                })

            for inc in incons_por_fecha.get(fecha_str, []):
                alertas_dia.append(inc["mensaje"])
                diferencias.append({
                    "fecha": fecha_str,
                    "severidad": "ERROR" if str(inc["tipo"]).startswith("ERROR") else "ADVERTENCIA",
                    "tipo": inc["tipo"],
                    "detalle": inc["mensaje"],
                })

            estado_dia = "CUADRADO" if not alertas_dia else "CON DIFERENCIAS"

            dias_detalle.append({
                "fecha": fecha_str,
                "dia": dia,
                "dia_semana": dia_sem,
                "tickets_calendario": tk_cal,
                "tickets_ventas": tk_venta,
                "tickets_matriz": tk_matriz,
                "diff_tickets": diff_tk,
                "tickets_cobrados": int(cb["tickets"]),
                "tickets_deuda_dia": int(db_dia["tickets"]),
                "ingresos_efectivo": ing_ef_dia,
                "ingresos_yape": ing_yp_dia,
                "egresos_efectivo": egr_ef_dia,
                "egresos_yape": egr_yp_dia,
                "saldo_efectivo": saldo_ef_dia,
                "saldo_yape": saldo_yp_dia,
                "tapers_cant": tp["cantidad_tapers"],
                "vales_entregados": v_ent,
                "vales_consumidos": v_con,
                "estado": estado_dia,
                "alertas": alertas_dia,
            })

            # Acumuladores mensuales
            tot_ventas_ef = round(tot_ventas_ef + v_ef, 2)
            tot_ventas_yp = round(tot_ventas_yp + v_yp, 2)
            tot_cobros_tk_ef = round(tot_cobros_tk_ef + cb["efectivo"], 2)
            tot_cobros_tk_yp = round(tot_cobros_tk_yp + cb["yape"], 2)
            tot_cobros_tk_otros = round(tot_cobros_tk_otros + cb["otros"], 2)
            tot_tapers_ef = round(tot_tapers_ef + tp["pago_efectivo"], 2)
            tot_tapers_yp = round(tot_tapers_yp + tp["pago_yape"], 2)
            tot_tapers_cant += tp["cantidad_tapers"]

            tot_egresos_ef = round(tot_egresos_ef + eg["efectivo"], 2)
            tot_egresos_yp = round(tot_egresos_yp + eg["yape"], 2)
            tot_egresos_otros = round(tot_egresos_otros + eg["otros"], 2)
            tot_delivery_ef = round(tot_delivery_ef + tp["gasto_efectivo"], 2)
            tot_delivery_yp = round(tot_delivery_yp + tp["gasto_yape"], 2)
            tot_delivery_otros = round(tot_delivery_otros + tp["gasto_otros"], 2)

            tot_tickets_cal += tk_cal
            tot_tickets_ventas += tk_venta
            tot_tickets_cobrados_mes += int(cb["tickets"])
            tot_tickets_debe_mes += int(db_dia["tickets"])
            tot_vales_entregados += v_ent
            tot_vales_consumidos += v_con

        # 3. Deudas pendientes activas globales (FIFO)
        deudores_activos = self.cuenta_service.get_deudores_activos() if incluir_cobranzas else []
        total_tickets_pendientes = sum(max(0, d.saldo_tickets_debe) for d in deudores_activos)
        total_tapers_pendientes = sum(max(0, getattr(d, "saldo_tapers_debe", 0)) for d in deudores_activos)
        total_monto_pendiente = round(sum(d.saldo_monto_debe for d in deudores_activos), 2)

        # Dinero entregado en caja/Yape excluye cobranzas de tickets/tapers (compensación exclusiva en tickets/tapers)
        tot_cobros_tk_ef = 0.0
        tot_cobros_tk_yp = 0.0
        ing_efectivo_total = round(tot_ventas_ef + tot_tapers_ef, 2)
        ing_yape_total = round(tot_ventas_yp + tot_tapers_yp, 2)
        egr_efectivo_total = round(tot_egresos_ef + tot_delivery_ef, 2)
        egr_yape_total = round(tot_egresos_yp + tot_delivery_yp, 2)

        caja_efectivo_esperada = round(ing_efectivo_total - egr_efectivo_total, 2)
        caja_yape_esperada = round(ing_yape_total - egr_yape_total, 2)

        return {
            "anio": anio,
            "mes": mes,
            "local_id": local_id,
            "local_nombre": LOCAL_NAMES.get(local_id, local_id.upper()),
            "incluir_cobranzas": incluir_cobranzas,
            "resumen_medios": {
                "ventas_efectivo": tot_ventas_ef,
                "ventas_yape": tot_ventas_yp,
                "cobros_tickets_efectivo": tot_cobros_tk_ef,
                "cobros_tickets_yape": tot_cobros_tk_yp,
                "cobros_tickets_otros": tot_cobros_tk_otros,
                "tapers_efectivo": tot_tapers_ef,
                "tapers_yape": tot_tapers_yp,
                "egresos_operativos_efectivo": tot_egresos_ef,
                "egresos_operativos_yape": tot_egresos_yp,
                "egresos_operativos_otros": tot_egresos_otros,
                "gasto_delivery_efectivo": tot_delivery_ef,
                "gasto_delivery_yape": tot_delivery_yp,
                "gasto_delivery_otros": tot_delivery_otros,
                "ingresos_efectivo_total": ing_efectivo_total,
                "ingresos_yape_total": ing_yape_total,
                "egresos_efectivo_total": egr_efectivo_total,
                "egresos_yape_total": egr_yape_total,
                "caja_efectivo_esperada": caja_efectivo_esperada,
                "caja_yape_esperada": caja_yape_esperada,
                "caja_total_esperada": round(caja_efectivo_esperada + caja_yape_esperada, 2),
            },
            "resumen_tickets": {
                "tickets_calendario": tot_tickets_cal,
                "tickets_ventas": tot_tickets_ventas,
                "tickets_matriz": tot_tickets_matriz,
                "diferencia_cal_vs_ventas": tot_tickets_cal - tot_tickets_ventas,
                "tickets_debe_mes": tot_tickets_debe_mes,
                "tickets_cobrados_mes": tot_tickets_cobrados_mes,
                "deudores_activos_count": len(deudores_activos),
                "deudores_pendientes_tickets": total_tickets_pendientes,
                "deudores_pendientes_tapers": total_tapers_pendientes,
                "deudores_pendientes_monto": total_monto_pendiente,
                "vales_entregados": tot_vales_entregados,
                "vales_consumidos": tot_vales_consumidos,
                "vales_saldo": tot_vales_entregados - tot_vales_consumidos,
                "tapers_enviados": tot_tapers_cant,
            },
            "deudores_activos": deudores_activos,
            "diferencias": diferencias,
            "dias_detalle": dias_detalle,
        }

from typing import List, Optional, Dict, Any
from database.connection import DatabaseManager
from models.taper_delivery import TaperDelivery
from models.local import LOCAL_CONSOLIDADO


class TaperDeliveryRepository:
    def __init__(self, db: Optional[DatabaseManager] = None):
        self.db = db or DatabaseManager.get_instance()

    @staticmethod
    def _row_to_entity(r) -> TaperDelivery:
        keys = set(r.keys())
        return TaperDelivery(
            id=r["id"],
            fecha=r["fecha"],
            local_id=r["local_id"],
            cantidad_tapers=int(r["cantidad_tapers"] or 0),
            precio_taper=float(r["precio_taper"] or 0.0),
            tickets_local=int(r["tickets_local"] or 0) if "tickets_local" in keys else 0,
            tickets_delivery=int(r["tickets_delivery"] or 0) if "tickets_delivery" in keys else 0,
            tapers_efectivo_cant=int(r["tapers_efectivo_cant"] or 0) if "tapers_efectivo_cant" in keys else 0,
            tapers_yape_cant=int(r["tapers_yape_cant"] or 0) if "tapers_yape_cant" in keys else 0,
            vales_canjeados_local=int(r["vales_canjeados_local"] or 0) if "vales_canjeados_local" in keys else 0,
            vales_canjeados_delivery=int(r["vales_canjeados_delivery"] or 0) if "vales_canjeados_delivery" in keys else 0,
            pago_efectivo=float(r["pago_efectivo"] or 0.0),
            pago_yape=float(r["pago_yape"] or 0.0),
            total_cobrado=float(r["total_cobrado"] or 0.0),
            gasto_delivery=float(r["gasto_delivery"] or 0.0),
            medio_pago_gasto=r["medio_pago_gasto"] or "EFECTIVO",
            descripcion=r["descripcion"],
            estado=r["estado"] or "ACTIVO",
            creado_por=r["creado_por"],
            modificado_por=r["modificado_por"],
            motivo_modificacion=r["motivo_modificacion"],
            fecha_registro=r["fecha_registro"],
            fecha_modificacion=r["fecha_modificacion"],
        )

    def create(self, item: TaperDelivery) -> int:
        item.recalcular()
        query = """
            INSERT INTO tapers_delivery (
                fecha, local_id, cantidad_tapers, precio_taper,
                tickets_local, tickets_delivery, tapers_efectivo_cant, tapers_yape_cant,
                vales_canjeados_local, vales_canjeados_delivery,
                pago_efectivo, pago_yape, total_cobrado, gasto_delivery,
                medio_pago_gasto, descripcion, estado, creado_por, fecha_registro
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ACTIVO', ?, CURRENT_TIMESTAMP)
        """
        return self.db.execute_non_query(
            query,
            (
                item.fecha,
                item.local_id or "restaurante",
                int(item.cantidad_tapers or 0),
                float(item.precio_taper or 0.0),
                int(item.tickets_local or 0),
                int(item.tickets_delivery or 0),
                int(item.tapers_efectivo_cant or 0),
                int(item.tapers_yape_cant or 0),
                int(item.vales_canjeados_local or 0),
                int(item.vales_canjeados_delivery or 0),
                item.pago_efectivo,
                item.pago_yape,
                item.total_cobrado,
                item.gasto_delivery,
                (item.medio_pago_gasto or "EFECTIVO").upper(),
                item.descripcion,
                item.creado_por or "USUARIO",
            )
        )

    def update(self, item: TaperDelivery) -> bool:
        if not item.id:
            return False
        item.recalcular()
        query = """
            UPDATE tapers_delivery
            SET fecha = ?, local_id = ?, cantidad_tapers = ?, precio_taper = ?,
                tickets_local = ?, tickets_delivery = ?, tapers_efectivo_cant = ?, tapers_yape_cant = ?,
                vales_canjeados_local = ?, vales_canjeados_delivery = ?,
                pago_efectivo = ?, pago_yape = ?, total_cobrado = ?, gasto_delivery = ?,
                medio_pago_gasto = ?, descripcion = ?, modificado_por = ?,
                motivo_modificacion = ?, fecha_modificacion = CURRENT_TIMESTAMP
            WHERE id = ?
        """
        self.db.execute_non_query(
            query,
            (
                item.fecha,
                item.local_id or "restaurante",
                int(item.cantidad_tapers or 0),
                float(item.precio_taper or 0.0),
                int(item.tickets_local or 0),
                int(item.tickets_delivery or 0),
                int(item.tapers_efectivo_cant or 0),
                int(item.tapers_yape_cant or 0),
                int(item.vales_canjeados_local or 0),
                int(item.vales_canjeados_delivery or 0),
                item.pago_efectivo,
                item.pago_yape,
                item.total_cobrado,
                item.gasto_delivery,
                (item.medio_pago_gasto or "EFECTIVO").upper(),
                item.descripcion,
                item.modificado_por or "USUARIO",
                item.motivo_modificacion,
                item.id,
            )
        )
        return True

    def anular(self, item_id: int, motivo: str, usuario: str = "USUARIO") -> bool:
        query = """
            UPDATE tapers_delivery
            SET estado = 'ANULADO',
                modificado_por = ?,
                motivo_modificacion = ?,
                fecha_modificacion = CURRENT_TIMESTAMP
            WHERE id = ?
        """
        self.db.execute_non_query(query, (usuario or "USUARIO", motivo, item_id))
        return True

    def get_by_id(self, item_id: int) -> Optional[TaperDelivery]:
        rows = self.db.execute_query("SELECT * FROM tapers_delivery WHERE id = ?", (item_id,))
        return self._row_to_entity(rows[0]) if rows else None

    def get_by_mes(
        self,
        anio: int,
        mes: int,
        local_id: Optional[str] = None,
        incluir_anulados: bool = True
    ) -> List[TaperDelivery]:
        prefix = f"{anio:04d}-{mes:02d}-%"
        query = "SELECT * FROM tapers_delivery WHERE fecha LIKE ?"
        params: List[Any] = [prefix]
        if local_id and local_id != LOCAL_CONSOLIDADO:
            query += " AND local_id = ?"
            params.append(local_id)
        if not incluir_anulados:
            query += " AND COALESCE(estado, 'ACTIVO') = 'ACTIVO'"
        query += " ORDER BY fecha DESC, id DESC"
        rows = self.db.execute_query(query, tuple(params))
        return [self._row_to_entity(r) for r in rows]

    def get_resumen_mes(self, anio: int, mes: int, local_id: Optional[str] = None) -> Dict[str, Any]:
        prefix = f"{anio:04d}-{mes:02d}-%"
        query = """
            SELECT
                COALESCE(SUM(cantidad_tapers), 0) as tot_tapers,
                COALESCE(SUM(tickets_local), 0) as tot_tk_local,
                COALESCE(SUM(tickets_delivery), 0) as tot_tk_delivery,
                COALESCE(SUM(tapers_efectivo_cant), 0) as tot_tap_ef_cant,
                COALESCE(SUM(tapers_yape_cant), 0) as tot_tap_yp_cant,
                COALESCE(SUM(vales_canjeados_local), 0) as tot_canj_local,
                COALESCE(SUM(vales_canjeados_delivery), 0) as tot_canj_delivery,
                COALESCE(SUM(pago_efectivo), 0.0) as tot_efectivo,
                COALESCE(SUM(pago_yape), 0.0) as tot_yape,
                COALESCE(SUM(total_cobrado), 0.0) as tot_cobrado,
                COALESCE(SUM(gasto_delivery), 0.0) as tot_gasto,
                COALESCE(SUM(CASE WHEN medio_pago_gasto = 'EFECTIVO' THEN gasto_delivery ELSE 0.0 END), 0.0) as tot_gasto_ef,
                COALESCE(SUM(CASE WHEN medio_pago_gasto = 'YAPE' THEN gasto_delivery ELSE 0.0 END), 0.0) as tot_gasto_yp
            FROM tapers_delivery
            WHERE fecha LIKE ? AND COALESCE(estado, 'ACTIVO') = 'ACTIVO'
        """
        params: List[Any] = [prefix]
        if local_id and local_id != LOCAL_CONSOLIDADO:
            query += " AND local_id = ?"
            params.append(local_id)
        rows = self.db.execute_query(query, tuple(params))
        r = rows[0] if rows else None
        tot_cob = float(r["tot_cobrado"] or 0.0) if r else 0.0
        tot_gasto = float(r["tot_gasto"] or 0.0) if r else 0.0
        tk_loc = int(r["tot_tk_local"] or 0) if r else 0
        tk_del = int(r["tot_tk_delivery"] or 0) if r else 0
        tap_ef = int(r["tot_tap_ef_cant"] or 0) if r else 0
        tap_yp = int(r["tot_tap_yp_cant"] or 0) if r else 0
        canj_loc = int(r["tot_canj_local"] or 0) if r else 0
        canj_del = int(r["tot_canj_delivery"] or 0) if r else 0
        return {
            "total_tapers": int(r["tot_tapers"] or 0) if r else 0,
            "tickets_local": tk_loc,
            "tickets_delivery": tk_del,
            "total_tickets": tk_loc + tk_del,
            "tapers_efectivo_cant": tap_ef,
            "tapers_yape_cant": tap_yp,
            "vales_canjeados_local": canj_loc,
            "vales_canjeados_delivery": canj_del,
            "total_vales_canjeados": canj_loc + canj_del,
            "pago_efectivo": float(r["tot_efectivo"] or 0.0) if r else 0.0,
            "pago_yape": float(r["tot_yape"] or 0.0) if r else 0.0,
            "total_cobrado": tot_cob,
            "gasto_delivery": tot_gasto,
            "gasto_delivery_efectivo": float(r["tot_gasto_ef"] or 0.0) if r else 0.0,
            "gasto_delivery_yape": float(r["tot_gasto_yp"] or 0.0) if r else 0.0,
            "balance_neto": round(tot_cob - tot_gasto, 2),
        }

    def get_activos_by_fecha(self, fecha: str, local_id: Optional[str] = None) -> List[TaperDelivery]:
        query = "SELECT * FROM tapers_delivery WHERE fecha = ? AND COALESCE(estado, 'ACTIVO') = 'ACTIVO'"
        params: List[Any] = [fecha]
        if local_id and local_id != LOCAL_CONSOLIDADO:
            query += " AND local_id = ?"
            params.append(local_id)
        query += " ORDER BY id ASC"
        return [self._row_to_entity(r) for r in self.db.execute_query(query, tuple(params))]

    def get_mapa_mes(self, anio: int, mes: int, local_id: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
        prefix = f"{anio:04d}-{mes:02d}-%"
        query = """
            SELECT fecha,
                   COALESCE(SUM(cantidad_tapers), 0) as cant_tapers,
                   COALESCE(AVG(NULLIF(precio_taper, 0)), 0.0) as precio_taper,
                   COALESCE(SUM(tickets_local), 0) as tk_local,
                   COALESCE(SUM(tickets_delivery), 0) as tk_deliv,
                   COALESCE(SUM(tapers_efectivo_cant), 0) as tap_ef_cant,
                   COALESCE(SUM(tapers_yape_cant), 0) as tap_yp_cant,
                   COALESCE(SUM(vales_canjeados_local), 0) as canj_local,
                   COALESCE(SUM(vales_canjeados_delivery), 0) as canj_deliv,
                   COALESCE(SUM(pago_efectivo), 0.0) as pago_ef,
                   COALESCE(SUM(pago_yape), 0.0) as pago_yp,
                   COALESCE(SUM(total_cobrado), 0.0) as tot_cobrado,
                   COALESCE(SUM(gasto_delivery), 0.0) as gasto_deliv,
                   MAX(medio_pago_gasto) as medio_gasto,
                   GROUP_CONCAT(descripcion, ' | ') as descripcion,
                   MAX(id) as last_id
            FROM tapers_delivery
            WHERE fecha LIKE ? AND COALESCE(estado, 'ACTIVO') = 'ACTIVO'
        """
        params: List[Any] = [prefix]
        if local_id and local_id != LOCAL_CONSOLIDADO:
            query += " AND local_id = ?"
            params.append(local_id)
        query += " GROUP BY fecha ORDER BY fecha ASC"
        rows = self.db.execute_query(query, tuple(params))

        mapa: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            cant = int(r["cant_tapers"] or 0)
            tk_loc = int(r["tk_local"] or 0)
            tk_del = int(r["tk_deliv"] or 0)
            tap_ef_c = int(r["tap_ef_cant"] or 0)
            tap_yp_c = int(r["tap_yp_cant"] or 0)
            canj_loc = int(r["canj_local"] or 0)
            canj_del = int(r["canj_deliv"] or 0)
            ef = round(float(r["pago_ef"] or 0.0), 2)
            yp = round(float(r["pago_yp"] or 0.0), 2)
            cob = round(float(r["tot_cobrado"] or 0.0), 2)
            gasto = round(float(r["gasto_deliv"] or 0.0), 2)
            tot_tap_efectivo_yape = tap_ef_c + tap_yp_c
            eff_tapers = tot_tap_efectivo_yape if tot_tap_efectivo_yape > 0 else cant
            tot_deliv_cant = eff_tapers if eff_tapers > 0 else tk_del
            mapa[r["fecha"]] = {
                "fecha": r["fecha"],
                "cantidad_tapers": eff_tapers,
                "precio_taper": round(float(r["precio_taper"] or 0.0), 2),
                "tickets_local": tk_loc,
                "tickets_delivery": tk_del,
                "total_tickets": tk_loc + tk_del,
                "tapers_efectivo_cant": tap_ef_c,
                "tapers_yape_cant": tap_yp_c,
                "vales_canjeados_local": canj_loc,
                "vales_canjeados_delivery": canj_del,
                "total_vales_canjeados": canj_loc + canj_del,
                "total_delivery": tot_deliv_cant,
                "pago_efectivo": ef,
                "pago_yape": yp,
                "total_cobrado": cob,
                "gasto_delivery": gasto,
                "medio_pago_gasto": (r["medio_gasto"] or "EFECTIVO").upper(),
                "descripcion": r["descripcion"] or "",
                "balance_neto": round(cob - gasto, 2),
                "last_id": r["last_id"],
            }
        return mapa

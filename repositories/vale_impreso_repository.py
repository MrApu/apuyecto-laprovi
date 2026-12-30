from typing import List, Optional, Dict, Any
from database.connection import DatabaseManager
from models.vale_impreso import ValeImpreso, formatear_codigo_blp


class ValeImpresoRepository:
    """Repositorio de tickets/vales policiales impresos con correlativo BLP-000001."""

    def __init__(self, db: Optional[DatabaseManager] = None):
        self.db = db or DatabaseManager.get_instance()

    @staticmethod
    def _row_to_model(r: Any) -> ValeImpreso:
        keys = r.keys() if hasattr(r, "keys") else []
        pol_id_raw = r["policia_id"]
        pol_id = int(pol_id_raw) if pol_id_raw is not None else None
        sin_nom = bool(r["sin_nombre"]) if "sin_nombre" in keys and r["sin_nombre"] is not None else (pol_id is None)
        return ValeImpreso(
            id=r["id"],
            codigo=r["codigo"],
            correlativo=int(r["correlativo"] or 0),
            lote_id=r["lote_id"],
            policia_id=pol_id,
            apellidos_impresos=r["apellidos_impresos"] or "",
            sin_nombre=sin_nom,
            atiende=r["atiende"] or "CAJA 1",
            fecha_emision=r["fecha_emision"] or "",
            hora_emision=r["hora_emision"] or "",
            fecha_valido_hasta=r["fecha_valido_hasta"] or "",
            local_id=r["local_id"] or "restaurante",
            vale_policia_id=r["vale_policia_id"],
            impresora=r["impresora"],
            estado=r["estado"] or "EMITIDO",
            motivo_anulacion=r["motivo_anulacion"],
            creado_por=r["creado_por"] or "USUARIO",
            fecha_registro=r["fecha_registro"],
            policia_codigo=r["policia_codigo"] if "policia_codigo" in keys and r["policia_codigo"] else "",
            policia_apellidos_raw=r["policia_apellidos_raw"] if "policia_apellidos_raw" in keys and r["policia_apellidos_raw"] else "",
            policia_nombres=r["policia_nombres"] if "policia_nombres" in keys and r["policia_nombres"] else "",
            policia_area=r["policia_area"] if "policia_area" in keys and r["policia_area"] else "",
        )

    def get_next_correlativo(self) -> int:
        rows = self.db.execute_query(
            "SELECT COALESCE(MAX(correlativo), 0) AS max_corr FROM vales_impresos"
        )
        max_corr = int(rows[0]["max_corr"] or 0) if rows else 0
        return max(0, max_corr) + 1

    def get_next_codigo(self) -> str:
        return formatear_codigo_blp(self.get_next_correlativo())

    def insert_lote(self, vales: List[ValeImpreso]) -> List[ValeImpreso]:
        if not vales:
            return []
        query = """
            INSERT INTO vales_impresos (
                codigo, correlativo, lote_id, policia_id, apellidos_impresos, sin_nombre,
                atiende, fecha_emision, hora_emision, fecha_valido_hasta,
                local_id, vale_policia_id, impresora, estado, creado_por
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            for v in vales:
                pol_val = int(v.policia_id) if (v.policia_id is not None and not v.sin_nombre and int(v.policia_id) > 0) else None
                sin_nom_val = 1 if (v.sin_nombre or pol_val is None) else 0
                cursor.execute(
                    query,
                    (
                        v.codigo,
                        int(v.correlativo),
                        v.lote_id,
                        pol_val,
                        "" if sin_nom_val else (v.apellidos_impresos or ""),
                        sin_nom_val,
                        v.atiende,
                        v.fecha_emision,
                        v.hora_emision,
                        v.fecha_valido_hasta,
                        v.local_id or "restaurante",
                        v.vale_policia_id,
                        v.impresora,
                        v.estado or "EMITIDO",
                        v.creado_por or "USUARIO",
                    ),
                )
                v.id = cursor.lastrowid
        self.db.bump_version()
        return vales

    def get_all(
        self,
        busqueda: str = "",
        estado: Optional[str] = None,
        fecha_desde: Optional[str] = None,
        fecha_hasta: Optional[str] = None,
        lote_id: Optional[str] = None,
        local_id: Optional[str] = None,
        limit: int = 600,
    ) -> List[ValeImpreso]:
        conds = ["1=1"]
        params: List[Any] = []

        if local_id and local_id != "todos":
            conds.append("vi.local_id = ?")
            params.append(local_id)
        if estado and estado != "TODOS":
            conds.append("vi.estado = ?")
            params.append(estado)
        if fecha_desde:
            conds.append("vi.fecha_emision >= ?")
            params.append(fecha_desde)
        if fecha_hasta:
            conds.append("vi.fecha_emision <= ?")
            params.append(fecha_hasta)
        if lote_id:
            conds.append("vi.lote_id = ?")
            params.append(lote_id)

        q = (busqueda or "").strip().lower()
        if q:
            like = f"%{q}%"
            conds.append(
                "("
                "LOWER(vi.codigo) LIKE ? OR "
                "LOWER(vi.apellidos_impresos) LIKE ? OR "
                "LOWER(vi.lote_id) LIKE ? OR "
                "LOWER(vi.atiende) LIKE ? OR "
                "LOWER(COALESCE(p.codigo, '')) LIKE ? OR "
                "LOWER(COALESCE(p.apellidos, '')) LIKE ? OR "
                "LOWER(COALESCE(p.nombres, '')) LIKE ? OR "
                "((vi.sin_nombre = 1 OR vi.policia_id IS NULL) AND (LOWER('sin nombre en blanco') LIKE ?))"
                ")"
            )
            params.extend([like] * 8)

        params.append(max(1, int(limit)))
        sql = f"""
            SELECT vi.*,
                   p.codigo AS policia_codigo,
                   p.apellidos AS policia_apellidos_raw,
                   p.nombres AS policia_nombres,
                   p.area AS policia_area
            FROM vales_impresos vi
            LEFT JOIN policias p ON p.id = vi.policia_id
            WHERE {' AND '.join(conds)}
            ORDER BY vi.correlativo DESC, vi.id DESC
            LIMIT ?
        """
        rows = self.db.execute_query(sql, tuple(params))
        return [self._row_to_model(r) for r in rows]

    def get_by_ids(self, ids: List[int]) -> List[ValeImpreso]:
        clean_ids = [int(i) for i in ids if i is not None]
        if not clean_ids:
            return []
        placeholders = ",".join("?" for _ in clean_ids)
        sql = f"""
            SELECT vi.*,
                   p.codigo AS policia_codigo,
                   p.apellidos AS policia_apellidos_raw,
                   p.nombres AS policia_nombres,
                   p.area AS policia_area
            FROM vales_impresos vi
            LEFT JOIN policias p ON p.id = vi.policia_id
            WHERE vi.id IN ({placeholders})
            ORDER BY vi.correlativo ASC, vi.id ASC
        """
        rows = self.db.execute_query(sql, tuple(clean_ids))
        return [self._row_to_model(r) for r in rows]

    def get_resumen(self, fecha_hoy: Optional[str] = None, local_id: str = "restaurante") -> Dict[str, Any]:
        params: List[Any] = []
        where_local = ""
        if local_id and local_id != "todos":
            where_local = "WHERE local_id = ?"
            params.append(local_id)

        rows = self.db.execute_query(
            f"""
            SELECT
                COUNT(CASE WHEN estado = 'EMITIDO' THEN 1 END) AS total_emitidos,
                COUNT(CASE WHEN estado = 'ANULADO' THEN 1 END) AS total_anulados,
                COALESCE(MAX(correlativo), 0) AS max_corr
            FROM vales_impresos
            {where_local}
            """,
            tuple(params),
        )
        max_global_rows = self.db.execute_query(
            "SELECT COALESCE(MAX(correlativo), 0) AS max_global FROM vales_impresos"
        )
        max_global = int(max_global_rows[0]["max_global"] or 0) if max_global_rows else 0

        emitidos_hoy = 0
        if fecha_hoy:
            q_hoy = "SELECT COUNT(*) AS c FROM vales_impresos WHERE estado = 'EMITIDO' AND fecha_emision = ?"
            p_hoy: List[Any] = [fecha_hoy]
            if local_id and local_id != "todos":
                q_hoy += " AND local_id = ?"
                p_hoy.append(local_id)
            r_hoy = self.db.execute_query(q_hoy, tuple(p_hoy))
            emitidos_hoy = int(r_hoy[0]["c"] or 0) if r_hoy else 0

        r0 = rows[0] if rows else {"total_emitidos": 0, "total_anulados": 0, "max_corr": 0}
        return {
            "total_emitidos": int(r0["total_emitidos"] or 0),
            "total_anulados": int(r0["total_anulados"] or 0),
            "emitidos_hoy": emitidos_hoy,
            "ultimo_codigo": formatear_codigo_blp(max_global) if max_global > 0 else "—",
            "siguiente_codigo": formatear_codigo_blp(max_global + 1),
        }

    def marcar_anulados(self, ids: List[int], motivo: str) -> int:
        clean_ids = [int(i) for i in ids if i is not None]
        if not clean_ids:
            return 0
        placeholders = ",".join("?" for _ in clean_ids)
        sql = f"""
            UPDATE vales_impresos
            SET estado = 'ANULADO',
                motivo_anulacion = ?
            WHERE id IN ({placeholders})
              AND estado = 'EMITIDO'
        """
        return self.db.execute_non_query(sql, tuple([motivo] + clean_ids))

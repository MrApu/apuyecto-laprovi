import json
from typing import List, Optional, Any
from database.connection import DatabaseManager
from models.auditoria import Auditoria


class AuditoriaRepository:
    def __init__(self, db: Optional[DatabaseManager] = None):
        self.db = db or DatabaseManager.get_instance()

    @staticmethod
    def _serialize_payload(data: Any) -> Optional[str]:
        if data is None:
            return None
        if isinstance(data, str):
            return data
        try:
            return json.dumps(data, ensure_ascii=False, sort_keys=True, default=str)
        except Exception:
            return str(data)

    def registrar(
        self,
        accion: str,
        entidad: str,
        entidad_id: Optional[str] = None,
        detalles: Optional[str] = None,
        usuario: str = "USUARIO",
        local_id: Optional[str] = None,
        rol: str = "SISTEMA",
        motivo: Optional[str] = None,
        datos_anteriores: Any = None,
        datos_nuevos: Any = None
    ) -> int:
        query = """
            INSERT INTO auditoria (
                fecha, usuario, rol, accion, entidad, entidad_id, local_id,
                motivo, datos_anteriores, datos_nuevos, detalles
            )
            VALUES (CURRENT_TIMESTAMP, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        return self.db.execute_non_query(
            query,
            (
                usuario or "USUARIO",
                rol or "SISTEMA",
                accion,
                entidad,
                str(entidad_id) if entidad_id is not None else None,
                local_id,
                motivo,
                self._serialize_payload(datos_anteriores),
                self._serialize_payload(datos_nuevos),
                detalles,
            )
        )

    def get_recientes(
        self,
        limit: int = 200,
        entidad: Optional[str] = None,
        accion: Optional[str] = None,
        usuario: Optional[str] = None,
        busqueda: Optional[str] = None
    ) -> List[Auditoria]:
        query = """
            SELECT id, fecha, usuario, COALESCE(rol, 'SISTEMA') as rol, accion, entidad,
                   entidad_id, local_id, motivo, datos_anteriores, datos_nuevos, detalles
            FROM auditoria
            WHERE 1=1
        """
        params: List[Any] = []
        if entidad and entidad != "TODAS":
            query += " AND entidad = ?"
            params.append(entidad)
        if accion and accion != "TODAS":
            query += " AND accion LIKE ?"
            params.append(f"%{accion}%")
        if usuario and usuario != "TODOS":
            query += " AND usuario LIKE ?"
            params.append(f"%{usuario}%")
        if busqueda and busqueda.strip():
            term = f"%{busqueda.strip()}%"
            query += (
                " AND (detalles LIKE ? OR motivo LIKE ? OR entidad_id LIKE ? "
                "OR usuario LIKE ? OR accion LIKE ?)"
            )
            params.extend([term, term, term, term, term])

        query += " ORDER BY fecha DESC, id DESC LIMIT ?"
        params.append(limit)

        rows = self.db.execute_query(query, tuple(params))
        return [
            Auditoria(
                id=r["id"],
                fecha=r["fecha"],
                usuario=r["usuario"] or "USUARIO",
                rol=r["rol"] or "SISTEMA",
                accion=r["accion"],
                entidad=r["entidad"],
                entidad_id=r["entidad_id"],
                local_id=r["local_id"],
                motivo=r["motivo"],
                datos_anteriores=r["datos_anteriores"],
                datos_nuevos=r["datos_nuevos"],
                detalles=r["detalles"],
            )
            for r in rows
        ]

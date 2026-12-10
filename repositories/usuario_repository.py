from typing import List, Optional
from database.connection import DatabaseManager
from models.usuario import Usuario


class UsuarioRepository:
    def __init__(self, db: Optional[DatabaseManager] = None):
        self.db = db or DatabaseManager.get_instance()

    @staticmethod
    def _row_to_entity(r) -> Usuario:
        return Usuario(
            id=r["id"],
            username=r["username"],
            nombre_completo=r["nombre_completo"],
            rol=r["rol"],
            pin_hash=r["pin_hash"],
            activo=int(r["activo"]),
            fecha_creacion=r["fecha_creacion"],
            fecha_actualizacion=r["fecha_actualizacion"],
        )

    def get_all(self, solo_activos: bool = False) -> List[Usuario]:
        query = "SELECT * FROM usuarios"
        if solo_activos:
            query += " WHERE activo = 1"
        query += " ORDER BY CASE rol WHEN 'ADMINISTRADOR' THEN 1 WHEN 'ENCARGADO' THEN 2 ELSE 3 END, nombre_completo ASC"
        rows = self.db.execute_query(query)
        return [self._row_to_entity(r) for r in rows]

    def get_by_id(self, user_id: int) -> Optional[Usuario]:
        rows = self.db.execute_query("SELECT * FROM usuarios WHERE id = ?", (user_id,))
        return self._row_to_entity(rows[0]) if rows else None

    def get_by_username(self, username: str) -> Optional[Usuario]:
        rows = self.db.execute_query("SELECT * FROM usuarios WHERE username = ? COLLATE NOCASE", (username.strip(),))
        return self._row_to_entity(rows[0]) if rows else None

    def create(self, u: Usuario) -> int:
        query = """
            INSERT INTO usuarios (username, nombre_completo, rol, pin_hash, activo, fecha_creacion, fecha_actualizacion)
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
        """
        return self.db.execute_non_query(
            query, (u.username.strip(), u.nombre_completo.strip(), u.rol, u.pin_hash, int(u.activo))
        )

    def update(self, u: Usuario) -> bool:
        if not u.id:
            return False
        query = """
            UPDATE usuarios
            SET username = ?, nombre_completo = ?, rol = ?, activo = ?, fecha_actualizacion = CURRENT_TIMESTAMP
            WHERE id = ?
        """
        self.db.execute_non_query(
            query, (u.username.strip(), u.nombre_completo.strip(), u.rol, int(u.activo), u.id)
        )
        return True

    def update_pin(self, user_id: int, new_pin_hash: str) -> bool:
        self.db.execute_non_query(
            "UPDATE usuarios SET pin_hash = ?, fecha_actualizacion = CURRENT_TIMESTAMP WHERE id = ?",
            (new_pin_hash, user_id)
        )
        return True

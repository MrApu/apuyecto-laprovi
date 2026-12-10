import os
import re
import sqlite3
from datetime import datetime
from typing import List, Dict, Tuple, Optional, Any
from database.connection import DatabaseManager
from repositories.auditoria_repository import AuditoriaRepository


class BackupManager:
    def __init__(self, backup_dir: Optional[str] = None, db: Optional[DatabaseManager] = None, db_path: Optional[str] = None):
        if db:
            self.db = db
        elif db_path:
            self.db = DatabaseManager.get_instance(db_path)
        else:
            self.db = DatabaseManager.get_instance()
        self.backup_dir = backup_dir or os.path.join(os.path.dirname(os.path.abspath(self.db.db_path)), "backups_db")
        os.makedirs(self.backup_dir, exist_ok=True)
        self.audit_repo = AuditoriaRepository(self.db)

    @staticmethod
    def _sanitize_label(label: str) -> str:
        clean = re.sub(r"[^a-zA-Z0-9_\-]", "_", (label or "manual").strip())
        return clean[:40] or "manual"

    def verificar_integridad(self, backup_path: str) -> Tuple[bool, str]:
        """Checks if a SQLite database file has PRAGMA quick_check == 'ok'."""
        if not os.path.exists(backup_path):
            return False, "El archivo de respaldo no existe."
        try:
            conn = sqlite3.connect(backup_path)
            cursor = conn.cursor()
            cursor.execute("PRAGMA quick_check")
            res = cursor.fetchone()
            conn.close()
            if res and res[0] == "ok":
                return True, "Base de datos íntegra y válida."
            return False, f"Fallo de integridad: {res}"
        except Exception as e:
            return False, f"Error al verificar base de datos: {str(e)}"

    def verificar_integridad_completa(self, target_path: Optional[str] = None) -> Tuple[bool, str, Dict[str, Any]]:
        """
        Ejecuta verificacion completa de SQLite:
        - PRAGMA integrity_check
        - PRAGMA foreign_key_check
        """
        path_to_check = target_path or self.db.db_path
        if not os.path.exists(path_to_check):
            return False, "El archivo de base de datos no existe.", {"integrity": ["missing"], "fk_violations": []}

        conn = None
        should_close = False
        try:
            if target_path and os.path.abspath(target_path) != os.path.abspath(self.db.db_path):
                conn = sqlite3.connect(path_to_check)
                should_close = True
            else:
                conn = self.db.get_connection()

            int_rows = conn.execute("PRAGMA integrity_check").fetchall()
            int_msgs = [str(r[0]) for r in int_rows]
            fk_rows = conn.execute("PRAGMA foreign_key_check").fetchall()
            fk_violations = [tuple(r) for r in fk_rows]

            ok_int = (len(int_msgs) == 1 and int_msgs[0].lower() == "ok")
            ok_fk = (len(fk_violations) == 0)
            ok = ok_int and ok_fk

            if ok:
                msg = "Integridad SQLite OK (integrity_check y claves foráneas sin errores)."
            else:
                parts = []
                if not ok_int:
                    parts.append(f"integrity_check={int_msgs[:3]}")
                if not ok_fk:
                    parts.append(f"foreign_key_check={len(fk_violations)} error(es)")
                msg = "Problemas de integridad detectados: " + "; ".join(parts)

            return ok, msg, {
                "path": path_to_check,
                "integrity": int_msgs,
                "fk_violations": fk_violations,
                "fk_count": len(fk_violations),
            }
        except Exception as e:
            return False, f"Error al verificar integridad completa: {e}", {"integrity": [str(e)], "fk_violations": []}
        finally:
            if should_close and conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    def _rotar_backups_prefijo(self, suffix_filter: str, max_keep: int = 15):
        files = []
        for f in os.listdir(self.backup_dir):
            if f.endswith(".db") and suffix_filter in f:
                files.append(f)
        files.sort(reverse=True)
        for old_f in files[max_keep:]:
            try:
                os.remove(os.path.join(self.backup_dir, old_f))
            except Exception:
                pass

    def crear_backup(self, usuario: str = "USUARIO", etiqueta: str = "manual", rol: str = "SISTEMA", motivo: Optional[str] = None) -> Tuple[bool, str, str]:
        """Creates backup_YYYY-MM-DD_HH-MM-SS.db using sqlite3 backup API."""
        now_str = datetime.now().strftime("%Y-%m-%d_%H-%M-%S_%f")[:-3]
        safe_label = self._sanitize_label(etiqueta)
        backup_filename = f"backup_{now_str}.db" if safe_label == "manual" else f"backup_{now_str}_{safe_label}.db"
        backup_path = os.path.join(self.backup_dir, backup_filename)

        try:
            self.db.wal_checkpoint("PASSIVE")
            with self.db.get_connection() as src_conn:
                dest_conn = sqlite3.connect(backup_path)
                src_conn.backup(dest_conn)
                dest_conn.close()

            file_size_kb = os.path.getsize(backup_path) / 1024
            self.audit_repo.registrar(
                accion="CREAR_BACKUP",
                entidad="sistema",
                entidad_id=backup_filename,
                rol=rol,
                motivo=motivo or f"Etiqueta: {safe_label}",
                detalles=f"Copia de seguridad generada ({file_size_kb:.1f} KB) en {backup_path}",
                usuario=usuario
            )
            return True, f"Copia de seguridad creada con éxito: {backup_filename} ({file_size_kb:.1f} KB)", backup_path
        except Exception as e:
            return False, f"Error al generar copia de seguridad: {str(e)}", ""

    def crear_backup_preventivo(self, operacion: str, usuario: str = "USUARIO", rol: str = "SISTEMA") -> Tuple[bool, str, str]:
        """Crea una copia automatica de proteccion antes de operaciones delicadas."""
        ok, msg, path = self.crear_backup(
            usuario=usuario,
            rol=rol,
            etiqueta=f"pre_{self._sanitize_label(operacion)}",
            motivo=f"Respaldo preventivo automático antes de {operacion}"
        )
        if ok:
            self._rotar_backups_prefijo("_pre_", max_keep=20)
        return ok, msg, path

    def crear_backup_automatico(self, etiqueta: str = "auto_diario", usuario: str = "SISTEMA", once_per_day: bool = True) -> Tuple[bool, str, str]:
        """Genera respaldo automático diario o por cierre y rota respaldos antiguos."""
        safe_label = self._sanitize_label(etiqueta)
        if once_per_day:
            today_prefix = f"backup_{datetime.now().strftime('%Y-%m-%d')}_"
            existing = [
                f for f in os.listdir(self.backup_dir)
                if f.startswith(today_prefix) and f"_{safe_label}.db" in f
            ]
            if existing:
                return True, f"Respaldo automático de hoy ya existe ({existing[0]}).", os.path.join(self.backup_dir, existing[0])

        ok, msg, path = self.crear_backup(
            usuario=usuario,
            rol="SISTEMA",
            etiqueta=safe_label,
            motivo=f"Respaldo automático ({safe_label})"
        )
        if ok:
            self._rotar_backups_prefijo(f"_{safe_label}.db", max_keep=15)
        return ok, msg, path

    def iniciar_sesion_protegida(self) -> Dict[str, Any]:
        """
        Verifica al iniciar si la sesion anterior cerro inesperadamente,
        ejecuta recovery WAL + integrity_check y activa la bandera de sesion abierta.
        """
        rows = self.db.execute_query(
            "SELECT valor FROM configuracion WHERE clave = 'sesion_activa_estado'"
        )
        prev_state = rows[0]["valor"] if rows else "CERRADA"
        cierre_inesperado = (prev_state == "ABIERTA")

        self.db.wal_checkpoint("TRUNCATE")
        ok_int, int_msg, detalle = self.verificar_integridad_completa()

        backup_path = ""
        if cierre_inesperado:
            _, _, backup_path = self.crear_backup_automatico(
                etiqueta="auto_recuperacion",
                usuario="SISTEMA",
                once_per_day=False
            )
            self.audit_repo.registrar(
                accion="RECUPERACION_CIERRE_INESPERADO",
                entidad="sistema",
                entidad_id="startup",
                rol="SISTEMA",
                motivo="Detección automática de cierre inesperado previo",
                detalles=f"Integridad post-recuperación: {int_msg}. Backup: {os.path.basename(backup_path) if backup_path else 'N/A'}",
                usuario="SISTEMA"
            )
        else:
            auto_rows = self.db.execute_query("SELECT valor FROM configuracion WHERE clave = 'backup_automatico'")
            if not auto_rows or auto_rows[0]["valor"] == "SI":
                _, _, backup_path = self.crear_backup_automatico(etiqueta="auto_inicio", usuario="SISTEMA", once_per_day=True)

        self.db.execute_non_query(
            """
            INSERT INTO configuracion (clave, valor, tipo_dato, descripcion, fecha_actualizacion)
            VALUES ('sesion_activa_estado', 'ABIERTA', 'STRING', 'Control de cierre limpio de sesión ante apagones', CURRENT_TIMESTAMP)
            ON CONFLICT(clave) DO UPDATE SET valor = 'ABIERTA', fecha_actualizacion = CURRENT_TIMESTAMP
            """
        )

        return {
            "cierre_inesperado": cierre_inesperado,
            "integridad_ok": ok_int,
            "integridad_mensaje": int_msg,
            "detalle": detalle,
            "backup_generado": backup_path,
        }

    def cerrar_sesion_limpia(self):
        """Marca el cierre limpio de sesion, sincroniza WAL y genera backup de cierre."""
        try:
            self.db.execute_non_query(
                """
                INSERT INTO configuracion (clave, valor, tipo_dato, descripcion, fecha_actualizacion)
                VALUES ('sesion_activa_estado', 'CERRADA', 'STRING', 'Control de cierre limpio de sesión ante apagones', CURRENT_TIMESTAMP)
                ON CONFLICT(clave) DO UPDATE SET valor = 'CERRADA', fecha_actualizacion = CURRENT_TIMESTAMP
                """
            )
            auto_rows = self.db.execute_query("SELECT valor FROM configuracion WHERE clave = 'backup_automatico'")
            if not auto_rows or auto_rows[0]["valor"] == "SI":
                self.crear_backup_automatico(etiqueta="auto_cierre", usuario="SISTEMA", once_per_day=True)
            self.db.wal_checkpoint("TRUNCATE")
            self.db.close_connections()
        except Exception:
            pass

    def listar_backups(self) -> List[Dict[str, Any]]:
        backups = []
        if not os.path.exists(self.backup_dir):
            return []

        for f in os.listdir(self.backup_dir):
            if f.endswith(".db"):
                path = os.path.join(self.backup_dir, f)
                stat = os.stat(path)
                tipo = "Manual"
                if "_pre_" in f:
                    tipo = "Preventivo"
                elif "_auto_" in f:
                    tipo = "Automático"
                backups.append({
                    "nombre": f,
                    "ruta": path,
                    "tipo": tipo,
                    "tamano_kb": round(stat.st_size / 1024, 2),
                    "fecha_modificacion": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                })

        backups.sort(key=lambda x: x["nombre"], reverse=True)
        return backups

    def restaurar_backup(self, backup_filename: str, usuario: str = "USUARIO", rol: str = "ADMINISTRADOR", motivo: Optional[str] = None) -> Tuple[bool, str]:
        """Valida integridad del backup, genera backup preventivo previo, restaura y migra si hace falta."""
        backup_path = os.path.join(self.backup_dir, backup_filename)
        if not os.path.exists(backup_path):
            return False, f"El archivo de copia {backup_filename} no existe."

        ok_src, msg_src = self.verificar_integridad(backup_path)
        if not ok_src:
            return False, f"No se puede restaurar un respaldo dañado: {msg_src}"

        # 1. Automatic safety backup of current state
        ok_pre, msg_pre, _ = self.crear_backup_preventivo("restauracion", usuario=usuario, rol=rol)
        if not ok_pre:
            return False, f"No se pudo crear copia de seguridad previa de protección: {msg_pre}"

        try:
            self.db.close_connections()
            src_conn = sqlite3.connect(backup_path)
            with self.db.get_connection() as dest_conn:
                src_conn.backup(dest_conn)
            src_conn.close()

            # Garantizar esquema v2.0 y FKs incluso al restaurar backups antiguos
            self.db._init_db()
            self.db.bump_version()

            ok_post, msg_post, _ = self.verificar_integridad_completa()
            self.audit_repo.registrar(
                accion="RESTAURAR_BACKUP",
                entidad="sistema",
                entidad_id=backup_filename,
                rol=rol,
                motivo=motivo or "Restauración de copia de seguridad",
                detalles=f"Base de datos restaurada desde {backup_filename}. Integridad post-restauración: {msg_post}",
                usuario=usuario
            )
            return True, f"Base de datos restaurada exitosamente desde {backup_filename}."
        except Exception as e:
            return False, f"Error durante la restauración: {str(e)}"

    def eliminar_backup(self, backup_filename: str, usuario: str = "USUARIO", rol: str = "ADMINISTRADOR", motivo: Optional[str] = None) -> Tuple[bool, str]:
        backup_path = os.path.join(self.backup_dir, backup_filename)
        if not os.path.exists(backup_path):
            return False, f"El archivo {backup_filename} no existe."
        try:
            os.remove(backup_path)
            self.audit_repo.registrar(
                accion="ELIMINAR_BACKUP",
                entidad="sistema",
                entidad_id=backup_filename,
                rol=rol,
                motivo=motivo or "Limpieza manual de respaldos",
                detalles=f"Eliminada copia de seguridad {backup_filename}",
                usuario=usuario
            )
            return True, f"Copia {backup_filename} eliminada correctamente."
        except Exception as e:
            return False, f"Error al eliminar copia: {str(e)}"

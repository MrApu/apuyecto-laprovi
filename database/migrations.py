import hashlib
import sqlite3
from typing import Dict, List


# Definiciones canonicas de tablas que referencian locales(id) para migracion segura
_LOCAL_FK_TABLE_DDL: Dict[str, str] = {
    "policias_mes": """
        CREATE TABLE policias_mes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mes_id INTEGER NOT NULL,
            policia_id INTEGER NOT NULL,
            local_id TEXT NOT NULL DEFAULT 'restaurante',
            area_historica TEXT NOT NULL,
            estado_en_mes TEXT NOT NULL DEFAULT 'ACTIVO' CHECK (estado_en_mes IN ('ACTIVO', 'INACTIVO')),
            FOREIGN KEY(mes_id) REFERENCES meses(id) ON DELETE CASCADE,
            FOREIGN KEY(policia_id) REFERENCES policias(id) ON DELETE RESTRICT,
            FOREIGN KEY(local_id) REFERENCES locales(id) ON UPDATE CASCADE ON DELETE RESTRICT,
            UNIQUE(mes_id, policia_id, local_id)
        )
    """,
    "tickets_por_policia": """
        CREATE TABLE tickets_por_policia (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mes_id INTEGER NOT NULL,
            policia_id INTEGER NOT NULL,
            local_id TEXT NOT NULL DEFAULT 'restaurante',
            dia INTEGER NOT NULL CHECK (dia BETWEEN 1 AND 31),
            valor INTEGER NOT NULL DEFAULT 1 CHECK (valor IN (0, 1)),
            fecha_registro TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(mes_id) REFERENCES meses(id) ON DELETE CASCADE,
            FOREIGN KEY(policia_id) REFERENCES policias(id) ON DELETE RESTRICT,
            FOREIGN KEY(local_id) REFERENCES locales(id) ON UPDATE CASCADE ON DELETE RESTRICT,
            UNIQUE(mes_id, policia_id, local_id, dia)
        )
    """,
    "tickets_diarios": """
        CREATE TABLE tickets_diarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha TEXT NOT NULL,
            local_id TEXT NOT NULL DEFAULT 'restaurante',
            anio INTEGER NOT NULL,
            mes INTEGER NOT NULL,
            dia INTEGER NOT NULL,
            dia_semana TEXT NOT NULL,
            para_unidad INTEGER NOT NULL DEFAULT 0 CHECK (para_unidad >= 0),
            local INTEGER NOT NULL DEFAULT 0 CHECK (local >= 0),
            total_policias INTEGER NOT NULL DEFAULT 0 CHECK (total_policias >= 0),
            vales_policiales INTEGER NOT NULL DEFAULT 0 CHECK (vales_policiales >= 0),
            observacion TEXT,
            creado_por TEXT DEFAULT 'USUARIO',
            modificado_por TEXT,
            motivo_modificacion TEXT,
            fecha_actualizacion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(local_id) REFERENCES locales(id) ON UPDATE CASCADE ON DELETE RESTRICT,
            UNIQUE(fecha, local_id)
        )
    """,
    "vales": """
        CREATE TABLE vales (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha TEXT NOT NULL,
            local_id TEXT NOT NULL DEFAULT 'restaurante',
            vales_entregados INTEGER NOT NULL DEFAULT 0 CHECK (vales_entregados >= 0),
            vales_consumidos INTEGER NOT NULL DEFAULT 0 CHECK (vales_consumidos >= 0),
            saldo INTEGER NOT NULL DEFAULT 0,
            observacion TEXT,
            fecha_actualizacion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(local_id) REFERENCES locales(id) ON UPDATE CASCADE ON DELETE RESTRICT,
            UNIQUE(fecha, local_id)
        )
    """,
    "pagos_tickets": """
        CREATE TABLE pagos_tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha TEXT NOT NULL,
            local_id TEXT NOT NULL DEFAULT 'restaurante',
            total_tickets INTEGER NOT NULL DEFAULT 0 CHECK (total_tickets >= 0),
            tickets_pagados INTEGER NOT NULL DEFAULT 0 CHECK (tickets_pagados >= 0),
            tickets_debidos INTEGER NOT NULL DEFAULT 0 CHECK (tickets_debidos >= 0),
            estado TEXT NOT NULL DEFAULT 'PENDIENTE' CHECK (estado IN ('PAGADO', 'PENDIENTE', 'PARCIAL')),
            monto_pagado REAL NOT NULL DEFAULT 0.0 CHECK (monto_pagado >= 0),
            monto_pendiente REAL NOT NULL DEFAULT 0.0 CHECK (monto_pendiente >= 0),
            observacion TEXT,
            fecha_actualizacion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(local_id) REFERENCES locales(id) ON UPDATE CASCADE ON DELETE RESTRICT,
            UNIQUE(fecha, local_id)
        )
    """,
    "ventas_diarias": """
        CREATE TABLE ventas_diarias (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha TEXT NOT NULL,
            local_id TEXT NOT NULL DEFAULT 'restaurante',
            efectivo REAL NOT NULL DEFAULT 0.0 CHECK (efectivo >= 0),
            yape REAL NOT NULL DEFAULT 0.0 CHECK (yape >= 0),
            venta_sin_tickets REAL NOT NULL DEFAULT 0.0 CHECK (venta_sin_tickets >= 0),
            cantidad_tickets INTEGER NOT NULL DEFAULT 0 CHECK (cantidad_tickets >= 0),
            precio_ticket_aplicado REAL NOT NULL DEFAULT 12.00 CHECK (precio_ticket_aplicado > 0),
            venta_tickets REAL NOT NULL DEFAULT 0.0 CHECK (venta_tickets >= 0),
            venta_total REAL NOT NULL DEFAULT 0.0 CHECK (venta_total >= 0),
            venta_incluye_tickets INTEGER NOT NULL DEFAULT 0 CHECK (venta_incluye_tickets IN (0, 1)),
            para_unidad INTEGER NOT NULL DEFAULT 0,
            local INTEGER NOT NULL DEFAULT 0,
            vales_consumidos INTEGER NOT NULL DEFAULT 0,
            tickets_pagados INTEGER NOT NULL DEFAULT 0,
            tickets_debidos INTEGER NOT NULL DEFAULT 0,
            observaciones TEXT,
            creado_por TEXT DEFAULT 'USUARIO',
            modificado_por TEXT,
            motivo_modificacion TEXT,
            fecha_actualizacion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(local_id) REFERENCES locales(id) ON UPDATE CASCADE ON DELETE RESTRICT,
            UNIQUE(fecha, local_id)
        )
    """,
    "compras": """
        CREATE TABLE compras (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha TEXT NOT NULL,
            local_id TEXT NOT NULL DEFAULT 'restaurante',
            proveedor TEXT NOT NULL,
            categoria TEXT NOT NULL DEFAULT 'INSUMOS',
            descripcion TEXT NOT NULL,
            cantidad REAL NOT NULL DEFAULT 1.0 CHECK (cantidad > 0),
            precio_unitario REAL NOT NULL DEFAULT 0.0 CHECK (precio_unitario >= 0),
            total REAL NOT NULL DEFAULT 0.0 CHECK (total >= 0),
            medio_pago TEXT NOT NULL DEFAULT 'EFECTIVO',
            nro_documento TEXT,
            observacion TEXT,
            creado_por TEXT DEFAULT 'USUARIO',
            modificado_por TEXT,
            motivo_modificacion TEXT,
            fecha_creacion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            fecha_modificacion TEXT,
            FOREIGN KEY(local_id) REFERENCES locales(id) ON UPDATE CASCADE ON DELETE RESTRICT
        )
    """,
    "gastos": """
        CREATE TABLE gastos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha TEXT NOT NULL,
            local_id TEXT NOT NULL DEFAULT 'restaurante',
            categoria TEXT NOT NULL DEFAULT 'SERVICIOS',
            descripcion TEXT NOT NULL,
            monto REAL NOT NULL DEFAULT 0.0 CHECK (monto >= 0),
            medio_pago TEXT NOT NULL DEFAULT 'EFECTIVO',
            observacion TEXT,
            creado_por TEXT DEFAULT 'USUARIO',
            modificado_por TEXT,
            motivo_modificacion TEXT,
            fecha_creacion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            fecha_modificacion TEXT,
            FOREIGN KEY(local_id) REFERENCES locales(id) ON UPDATE CASCADE ON DELETE RESTRICT
        )
    """,
    "pagos_personal": """
        CREATE TABLE pagos_personal (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha TEXT NOT NULL,
            local_id TEXT NOT NULL DEFAULT 'restaurante',
            trabajador TEXT NOT NULL,
            cargo TEXT NOT NULL,
            concepto TEXT NOT NULL DEFAULT 'SUELDO',
            monto REAL NOT NULL DEFAULT 0.0 CHECK (monto >= 0),
            medio_pago TEXT NOT NULL DEFAULT 'EFECTIVO',
            observacion TEXT,
            creado_por TEXT DEFAULT 'USUARIO',
            modificado_por TEXT,
            motivo_modificacion TEXT,
            fecha_creacion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            fecha_modificacion TEXT,
            FOREIGN KEY(local_id) REFERENCES locales(id) ON UPDATE CASCADE ON DELETE RESTRICT
        )
    """,
    "observaciones": """
        CREATE TABLE observaciones (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha TEXT NOT NULL,
            local_id TEXT NOT NULL DEFAULT 'restaurante',
            texto TEXT NOT NULL,
            tipo TEXT DEFAULT 'GENERAL',
            fecha_creacion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(local_id) REFERENCES locales(id) ON UPDATE CASCADE ON DELETE RESTRICT
        )
    """,
    "vales_policias": """
        CREATE TABLE vales_policias (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            policia_id INTEGER,
            fecha TEXT NOT NULL,
            local_id TEXT NOT NULL DEFAULT 'restaurante',
            tipo_operacion TEXT NOT NULL DEFAULT 'ENTREGA',
            cantidad_vales INTEGER NOT NULL DEFAULT 1,
            tickets_equivalentes INTEGER NOT NULL DEFAULT 1,
            observacion TEXT,
            fecha_registro TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(policia_id) REFERENCES policias(id) ON DELETE CASCADE,
            FOREIGN KEY(local_id) REFERENCES locales(id) ON UPDATE CASCADE ON DELETE RESTRICT
        )
    """,
    "vales_impresos": """
        CREATE TABLE vales_impresos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            codigo TEXT NOT NULL UNIQUE,
            correlativo INTEGER NOT NULL UNIQUE,
            lote_id TEXT NOT NULL,
            policia_id INTEGER,
            apellidos_impresos TEXT NOT NULL DEFAULT '',
            sin_nombre INTEGER NOT NULL DEFAULT 0 CHECK (sin_nombre IN (0, 1)),
            atiende TEXT NOT NULL DEFAULT 'CAJA 1',
            fecha_emision TEXT NOT NULL,
            hora_emision TEXT NOT NULL,
            fecha_valido_hasta TEXT NOT NULL,
            local_id TEXT NOT NULL DEFAULT 'restaurante',
            vale_policia_id INTEGER,
            impresora TEXT,
            estado TEXT NOT NULL DEFAULT 'EMITIDO' CHECK (estado IN ('EMITIDO', 'ANULADO')),
            motivo_anulacion TEXT,
            creado_por TEXT DEFAULT 'USUARIO',
            fecha_registro TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(policia_id) REFERENCES policias(id) ON DELETE CASCADE,
            FOREIGN KEY(local_id) REFERENCES locales(id) ON UPDATE CASCADE ON DELETE RESTRICT,
            FOREIGN KEY(vale_policia_id) REFERENCES vales_policias(id) ON DELETE SET NULL
        )
    """,
}

_POST_MIGRATION_INDEXES: List[str] = [
    "CREATE INDEX IF NOT EXISTS idx_tickets_diarios_fecha_local ON tickets_diarios(fecha, local_id)",
    "CREATE INDEX IF NOT EXISTS idx_ventas_diarias_fecha_local ON ventas_diarias(fecha, local_id)",
    "CREATE INDEX IF NOT EXISTS idx_compras_fecha_local ON compras(fecha, local_id)",
    "CREATE INDEX IF NOT EXISTS idx_gastos_fecha_local ON gastos(fecha, local_id)",
    "CREATE INDEX IF NOT EXISTS idx_pagos_personal_fecha_local ON pagos_personal(fecha, local_id)",
    "CREATE INDEX IF NOT EXISTS idx_vales_policias_policia ON vales_policias(policia_id)",
    "CREATE INDEX IF NOT EXISTS idx_vales_policias_fecha ON vales_policias(fecha)",
    "CREATE INDEX IF NOT EXISTS idx_vales_impresos_policia ON vales_impresos(policia_id)",
    "CREATE INDEX IF NOT EXISTS idx_vales_impresos_lote ON vales_impresos(lote_id)",
    "CREATE INDEX IF NOT EXISTS idx_vales_impresos_fecha ON vales_impresos(fecha_emision)",
]


def _ensure_cuentas_tickets_tapers_support(conn: sqlite3.Connection):
    """Permite deuda/pago de tapers (incluso con 0 tickets) en policias_cuentas_tickets sin perder datos."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='policias_cuentas_tickets'"
    ).fetchone()
    if not row:
        return
    ddl = str(row[0] or "")
    cols = _existing_columns(conn, "policias_cuentas_tickets")
    needs_rebuild = ("cantidad_tapers" not in cols) or ("cantidad_tickets > 0" in ddl)
    if not needs_rebuild:
        return

    has_tapers_col = "cantidad_tapers" in cols
    sel_tapers = "COALESCE(cantidad_tapers, 0)" if has_tapers_col else "0"
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("DROP TABLE IF EXISTS __old_policias_cuentas_tickets")
        conn.execute("ALTER TABLE policias_cuentas_tickets RENAME TO __old_policias_cuentas_tickets")
        conn.execute("""
            CREATE TABLE policias_cuentas_tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                policia_id INTEGER NOT NULL,
                fecha TEXT NOT NULL,
                tipo_movimiento TEXT NOT NULL CHECK (tipo_movimiento IN ('DEBE', 'PAGO')),
                cantidad_tickets INTEGER NOT NULL DEFAULT 0 CHECK (cantidad_tickets >= 0),
                cantidad_tapers INTEGER NOT NULL DEFAULT 0 CHECK (cantidad_tapers >= 0),
                precio_unitario REAL NOT NULL DEFAULT 12.0 CHECK (precio_unitario >= 0),
                monto_total REAL NOT NULL DEFAULT 0.0 CHECK (monto_total >= 0),
                medio_pago TEXT DEFAULT 'EFECTIVO',
                observacion TEXT,
                estado TEXT NOT NULL DEFAULT 'ACTIVO' CHECK (estado IN ('ACTIVO', 'ANULADO')),
                motivo_anulacion TEXT,
                creado_por TEXT DEFAULT 'USUARIO',
                modificado_por TEXT,
                motivo_modificacion TEXT,
                fecha_registro TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                fecha_modificacion TEXT,
                FOREIGN KEY(policia_id) REFERENCES policias(id) ON DELETE CASCADE
            )
        """)
        conn.execute(f"""
            INSERT INTO policias_cuentas_tickets (
                id, policia_id, fecha, tipo_movimiento, cantidad_tickets, cantidad_tapers,
                precio_unitario, monto_total, medio_pago, observacion, estado, motivo_anulacion,
                creado_por, modificado_por, motivo_modificacion, fecha_registro, fecha_modificacion
            )
            SELECT
                id, policia_id, fecha, tipo_movimiento, COALESCE(cantidad_tickets, 0), {sel_tapers},
                COALESCE(precio_unitario, 12.0), COALESCE(monto_total, 0.0), medio_pago, observacion,
                COALESCE(estado, 'ACTIVO'), motivo_anulacion, COALESCE(creado_por, 'USUARIO'),
                modificado_por, motivo_modificacion, COALESCE(fecha_registro, CURRENT_TIMESTAMP),
                fecha_modificacion
            FROM __old_policias_cuentas_tickets
        """)
        conn.execute("DROP TABLE __old_policias_cuentas_tickets")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_cuentas_tickets_policia ON policias_cuentas_tickets(policia_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_cuentas_tickets_tipo ON policias_cuentas_tickets(tipo_movimiento)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_cuentas_tickets_fecha ON policias_cuentas_tickets(fecha)")
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def _ensure_vales_impresos_table(conn: sqlite3.Connection):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS vales_impresos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            codigo TEXT NOT NULL UNIQUE,
            correlativo INTEGER NOT NULL UNIQUE,
            lote_id TEXT NOT NULL,
            policia_id INTEGER,
            apellidos_impresos TEXT NOT NULL DEFAULT '',
            sin_nombre INTEGER NOT NULL DEFAULT 0 CHECK (sin_nombre IN (0, 1)),
            atiende TEXT NOT NULL DEFAULT 'CAJA 1',
            fecha_emision TEXT NOT NULL,
            hora_emision TEXT NOT NULL,
            fecha_valido_hasta TEXT NOT NULL,
            local_id TEXT NOT NULL DEFAULT 'restaurante',
            vale_policia_id INTEGER,
            impresora TEXT,
            estado TEXT NOT NULL DEFAULT 'EMITIDO' CHECK (estado IN ('EMITIDO', 'ANULADO')),
            motivo_anulacion TEXT,
            creado_por TEXT DEFAULT 'USUARIO',
            fecha_registro TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(policia_id) REFERENCES policias(id) ON DELETE CASCADE,
            FOREIGN KEY(local_id) REFERENCES locales(id) ON UPDATE CASCADE ON DELETE RESTRICT,
            FOREIGN KEY(vale_policia_id) REFERENCES vales_policias(id) ON DELETE SET NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_vales_impresos_policia ON vales_impresos(policia_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_vales_impresos_lote ON vales_impresos(lote_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_vales_impresos_fecha ON vales_impresos(fecha_emision)")


def _ensure_vales_sin_nombre_support(conn: sqlite3.Connection):
    """Permite registrar vales e impresiones SIN NOMBRE (policia_id NULL) conservando datos previos."""
    # 1. vales_policias: asegurar policia_id anulable
    info_vp = conn.execute("PRAGMA table_info(vales_policias)").fetchall()
    if info_vp and any(r[1] == "policia_id" and int(r[3] or 0) == 1 for r in info_vp):
        cols_vp = {r[1] for r in info_vp}
        sel_local_vp = "COALESCE(local_id, 'restaurante')" if "local_id" in cols_vp else "'restaurante'"
        sel_tipo_op = "COALESCE(tipo_operacion, 'ENTREGA')" if "tipo_operacion" in cols_vp else "'ENTREGA'"
        sel_cant_v = "COALESCE(cantidad_vales, 1)" if "cantidad_vales" in cols_vp else "1"
        sel_tk_eq = "COALESCE(tickets_equivalentes, 1)" if "tickets_equivalentes" in cols_vp else "1"
        sel_obs_vp = "observacion" if "observacion" in cols_vp else "NULL"
        sel_freg_vp = "COALESCE(fecha_registro, CURRENT_TIMESTAMP)" if "fecha_registro" in cols_vp else "CURRENT_TIMESTAMP"

        conn.execute("PRAGMA foreign_keys = OFF")
        try:
            conn.execute("DROP TABLE IF EXISTS __old_vales_policias")
            conn.execute("ALTER TABLE vales_policias RENAME TO __old_vales_policias")
            conn.execute(_LOCAL_FK_TABLE_DDL["vales_policias"])
            conn.execute(f"""
                INSERT INTO vales_policias (
                    id, policia_id, fecha, local_id, tipo_operacion, cantidad_vales,
                    tickets_equivalentes, observacion, fecha_registro
                )
                SELECT
                    id, policia_id, fecha, {sel_local_vp},
                    {sel_tipo_op}, {sel_cant_v},
                    {sel_tk_eq}, {sel_obs_vp},
                    {sel_freg_vp}
                FROM __old_vales_policias
            """)
            conn.execute("DROP TABLE __old_vales_policias")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_vales_policias_policia ON vales_policias(policia_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_vales_policias_fecha ON vales_policias(fecha)")
        finally:
            conn.execute("PRAGMA foreign_keys = ON")

    # 2. vales_impresos: asegurar policia_id anulable + columna sin_nombre
    info_vi = conn.execute("PRAGMA table_info(vales_impresos)").fetchall()
    if info_vi:
        cols_vi = {r[1] for r in info_vi}
        has_nn_pol = any(r[1] == "policia_id" and int(r[3] or 0) == 1 for r in info_vi)
        if has_nn_pol or ("sin_nombre" not in cols_vi):
            sel_ap_vi = "COALESCE(apellidos_impresos, '')" if "apellidos_impresos" in cols_vi else "''"
            sel_sn = "COALESCE(sin_nombre, 0)" if "sin_nombre" in cols_vi else "CASE WHEN policia_id IS NULL THEN 1 ELSE 0 END"
            sel_at = "COALESCE(atiende, 'CAJA 1')" if "atiende" in cols_vi else "'CAJA 1'"
            sel_loc_vi = "COALESCE(local_id, 'restaurante')" if "local_id" in cols_vi else "'restaurante'"
            sel_vp_id = "vale_policia_id" if "vale_policia_id" in cols_vi else "NULL"
            sel_imp = "impresora" if "impresora" in cols_vi else "NULL"
            sel_est = "COALESCE(estado, 'EMITIDO')" if "estado" in cols_vi else "'EMITIDO'"
            sel_mot = "motivo_anulacion" if "motivo_anulacion" in cols_vi else "NULL"
            sel_crea = "COALESCE(creado_por, 'USUARIO')" if "creado_por" in cols_vi else "'USUARIO'"
            sel_freg_vi = "COALESCE(fecha_registro, CURRENT_TIMESTAMP)" if "fecha_registro" in cols_vi else "CURRENT_TIMESTAMP"

            conn.execute("PRAGMA foreign_keys = OFF")
            try:
                conn.execute("DROP TABLE IF EXISTS __old_vales_impresos")
                conn.execute("ALTER TABLE vales_impresos RENAME TO __old_vales_impresos")
                conn.execute(_LOCAL_FK_TABLE_DDL["vales_impresos"])
                conn.execute(f"""
                    INSERT INTO vales_impresos (
                        id, codigo, correlativo, lote_id, policia_id, apellidos_impresos, sin_nombre,
                        atiende, fecha_emision, hora_emision, fecha_valido_hasta, local_id,
                        vale_policia_id, impresora, estado, motivo_anulacion, creado_por, fecha_registro
                    )
                    SELECT
                        id, codigo, correlativo, lote_id, policia_id, {sel_ap_vi}, {sel_sn},
                        {sel_at}, fecha_emision, hora_emision, fecha_valido_hasta,
                        {sel_loc_vi}, {sel_vp_id}, {sel_imp},
                        {sel_est}, {sel_mot}, {sel_crea},
                        {sel_freg_vi}
                    FROM __old_vales_impresos
                """)
                conn.execute("DROP TABLE __old_vales_impresos")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_vales_impresos_policia ON vales_impresos(policia_id)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_vales_impresos_lote ON vales_impresos(lote_id)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_vales_impresos_fecha ON vales_impresos(fecha_emision)")
            finally:
                conn.execute("PRAGMA foreign_keys = ON")


def hash_pin(pin: str) -> str:
    """Hash determinista SHA-256 con sal fija de aplicación para validar PIN offline."""
    salted = f"LaProvincial_PNP_2026::{pin.strip()}"
    return hashlib.sha256(salted.encode("utf-8")).hexdigest()


def _existing_columns(conn: sqlite3.Connection, table: str) -> set:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {r[1] for r in rows}


def _has_fk_to_locales(conn: sqlite3.Connection, table: str) -> bool:
    rows = conn.execute(f"PRAGMA foreign_key_list({table})").fetchall()
    for r in rows:
        # r[2] = referenced table ('locales'), r[3] = 'local_id'
        if str(r[2]).lower() == "locales" and str(r[3]).lower() == "local_id":
            return True
    return False


def _ensure_column(conn: sqlite3.Connection, table: str, col: str, col_def: str):
    if col not in _existing_columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}")


def run_v2_migrations(conn: sqlite3.Connection):
    """
    Aplica migraciones idempotentes hacia v2.0 sobre bases de datos existentes:
    1. Garantiza existencia de locales canonicos y usuarios por defecto.
    2. Añade columnas de auditoria completa, anulacion logica y autoria.
    3. Reconstruye tablas con local_id que aun no tienen FOREIGN KEY a locales(id).
    """
    conn.execute("""
        INSERT OR IGNORE INTO locales (id, nombre, activo) VALUES
        ('restaurante', 'LA PROVINCIAL RESTAURANTE', 1)
    """)
    _ensure_vales_impresos_table(conn)
    _ensure_vales_sin_nombre_support(conn)
    _ensure_cuentas_tickets_tapers_support(conn)

    # 1. Columnas nuevas en tablas existentes antes de chequear FKs
    alter_specs = [
        ("auditoria", "rol", "TEXT DEFAULT 'SISTEMA'"),
        ("auditoria", "motivo", "TEXT"),
        ("auditoria", "datos_anteriores", "TEXT"),
        ("auditoria", "datos_nuevos", "TEXT"),
        ("policias_cuentas_tickets", "estado", "TEXT NOT NULL DEFAULT 'ACTIVO'"),
        ("policias_cuentas_tickets", "motivo_anulacion", "TEXT"),
        ("policias_cuentas_tickets", "creado_por", "TEXT DEFAULT 'USUARIO'"),
        ("policias_cuentas_tickets", "modificado_por", "TEXT"),
        ("policias_cuentas_tickets", "motivo_modificacion", "TEXT"),
        ("policias_cuentas_tickets", "fecha_modificacion", "TEXT"),
        ("tickets_diarios", "creado_por", "TEXT DEFAULT 'USUARIO'"),
        ("tickets_diarios", "modificado_por", "TEXT"),
        ("tickets_diarios", "motivo_modificacion", "TEXT"),
        ("ventas_diarias", "creado_por", "TEXT DEFAULT 'USUARIO'"),
        ("ventas_diarias", "modificado_por", "TEXT"),
        ("ventas_diarias", "motivo_modificacion", "TEXT"),
        ("compras", "creado_por", "TEXT DEFAULT 'USUARIO'"),
        ("compras", "modificado_por", "TEXT"),
        ("compras", "motivo_modificacion", "TEXT"),
        ("compras", "fecha_modificacion", "TEXT"),
        ("gastos", "creado_por", "TEXT DEFAULT 'USUARIO'"),
        ("gastos", "modificado_por", "TEXT"),
        ("gastos", "motivo_modificacion", "TEXT"),
        ("gastos", "fecha_modificacion", "TEXT"),
        ("pagos_personal", "creado_por", "TEXT DEFAULT 'USUARIO'"),
        ("pagos_personal", "modificado_por", "TEXT"),
        ("pagos_personal", "motivo_modificacion", "TEXT"),
        ("pagos_personal", "fecha_modificacion", "TEXT"),
        ("tapers_delivery", "tickets_local", "INTEGER NOT NULL DEFAULT 0"),
        ("tapers_delivery", "tickets_delivery", "INTEGER NOT NULL DEFAULT 0"),
        ("tapers_delivery", "tapers_efectivo_cant", "INTEGER NOT NULL DEFAULT 0"),
        ("tapers_delivery", "tapers_yape_cant", "INTEGER NOT NULL DEFAULT 0"),
        ("tapers_delivery", "vales_canjeados_local", "INTEGER NOT NULL DEFAULT 0"),
        ("tapers_delivery", "vales_canjeados_delivery", "INTEGER NOT NULL DEFAULT 0"),
    ]
    for tbl, col, cdef in alter_specs:
        _ensure_column(conn, tbl, col, cdef)

    # 2. Reconstruir tablas que carecen de FOREIGN KEY(local_id) REFERENCES locales(id)
    tables_to_rebuild = [t for t in _LOCAL_FK_TABLE_DDL if not _has_fk_to_locales(conn, t)]
    if tables_to_rebuild:
        conn.execute("PRAGMA foreign_keys = OFF")
        try:
            for tbl in tables_to_rebuild:
                # Normalizar posibles local_id huerfanos (ej. antiguos registros 'consolidado')
                conn.execute(
                    f"UPDATE {tbl} SET local_id = 'restaurante' "
                    f"WHERE local_id IS NULL OR local_id NOT IN (SELECT id FROM locales)"
                )
                old_cols = _existing_columns(conn, tbl)
                tmp_name = f"__old_{tbl}"
                conn.execute(f"DROP TABLE IF EXISTS {tmp_name}")
                conn.execute(f"ALTER TABLE {tbl} RENAME TO {tmp_name}")
                conn.execute(_LOCAL_FK_TABLE_DDL[tbl])
                new_info = conn.execute(f"PRAGMA table_info({tbl})").fetchall()
                insert_cols = []
                select_exprs = []
                for row in new_info:
                    cname, ctype, notnull, dflt = row[1], str(row[2] or "").upper(), row[3], row[4]
                    if cname not in old_cols:
                        continue
                    insert_cols.append(cname)
                    if notnull:
                        if dflt is not None:
                            select_exprs.append(f"COALESCE({cname}, {dflt})")
                        elif "INT" in ctype or "REAL" in ctype or "NUM" in ctype:
                            select_exprs.append(f"COALESCE({cname}, 0)")
                        else:
                            select_exprs.append(f"COALESCE({cname}, '')")
                    else:
                        select_exprs.append(cname)
                cols_sql = ", ".join(insert_cols)
                sel_sql = ", ".join(select_exprs)
                conn.execute(f"INSERT INTO {tbl} ({cols_sql}) SELECT {sel_sql} FROM {tmp_name}")
                conn.execute(f"DROP TABLE {tmp_name}")

            for idx_sql in _POST_MIGRATION_INDEXES:
                conn.execute(idx_sql)
        finally:
            conn.execute("PRAGMA foreign_keys = ON")

    # 3. Retirar residuos Fast Food manteniendo cualquier registro útil seguro en 'restaurante'
    conn.execute("DELETE FROM configuracion WHERE clave = 'nombre_local_2'")
    conn.execute("DROP TABLE IF EXISTS fast_food_consumos")
    conn.execute(
        "DELETE FROM tickets_diarios WHERE local_id = 'fast_food' "
        "AND COALESCE(para_unidad, 0) = 0 AND COALESCE(local, 0) = 0 "
        "AND COALESCE(total_policias, 0) = 0 AND COALESCE(vales_policiales, 0) = 0"
    )
    has_ff_refs = False
    for tbl in _LOCAL_FK_TABLE_DDL:
        cnt = conn.execute(f"SELECT COUNT(*) FROM {tbl} WHERE local_id = 'fast_food'").fetchone()[0]
        if cnt > 0:
            has_ff_refs = True
            break
    if not has_ff_refs:
        conn.execute("DELETE FROM locales WHERE id = 'fast_food'")

    # 4. Sembrar usuarios por defecto o actualizar PINs de fabrica si no fueron personalizados
    cnt_users = conn.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]
    if cnt_users == 0:
        defaults = [
            ("apu", "apu", "ADMINISTRADOR", hash_pin("8336")),
            ("caja1", "Caja 1", "ENCARGADO", hash_pin("2526")),
            ("personal", "Invitado (Solo Lectura)", "PERSONAL", hash_pin("0000")),
        ]
        conn.executemany(
            "INSERT INTO usuarios (username, nombre_completo, rol, pin_hash, activo) VALUES (?, ?, ?, ?, 1)",
            defaults
        )
    else:
        conn.execute(
            "UPDATE usuarios SET pin_hash = ?, fecha_actualizacion = CURRENT_TIMESTAMP "
            "WHERE LOWER(username) IN ('admin', 'apu') AND rol = 'ADMINISTRADOR' AND pin_hash = ?",
            (hash_pin("8336"), hash_pin("1234")),
        )
        if not conn.execute("SELECT 1 FROM usuarios WHERE LOWER(username) = 'apu'").fetchone():
            conn.execute(
                "UPDATE usuarios SET username = 'apu', nombre_completo = 'apu', fecha_actualizacion = CURRENT_TIMESTAMP "
                "WHERE LOWER(username) = 'admin' AND rol = 'ADMINISTRADOR'"
            )
        conn.execute(
            "UPDATE usuarios SET pin_hash = ?, fecha_actualizacion = CURRENT_TIMESTAMP "
            "WHERE LOWER(username) IN ('encargado', 'caja1') AND rol = 'ENCARGADO' AND pin_hash = ?",
            (hash_pin("2526"), hash_pin("2026")),
        )
        if not conn.execute("SELECT 1 FROM usuarios WHERE LOWER(username) = 'caja1'").fetchone():
            conn.execute(
                "UPDATE usuarios SET username = 'caja1', nombre_completo = 'Caja 1', fecha_actualizacion = CURRENT_TIMESTAMP "
                "WHERE LOWER(username) = 'encargado' AND rol = 'ENCARGADO'"
            )
        conn.execute(
            "UPDATE usuarios SET nombre_completo = 'Invitado (Solo Lectura)', fecha_actualizacion = CURRENT_TIMESTAMP "
            "WHERE LOWER(username) = 'personal' AND rol = 'PERSONAL' AND nombre_completo = 'Personal Autorizado'"
        )

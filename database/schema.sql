CREATE TABLE IF NOT EXISTS locales (
    id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    activo INTEGER NOT NULL DEFAULT 1
);

INSERT OR IGNORE INTO locales (id, nombre, activo) VALUES 
('restaurante', 'LA PROVINCIAL RESTAURANTE', 1);

CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    nombre_completo TEXT NOT NULL,
    rol TEXT NOT NULL CHECK (rol IN ('ADMINISTRADOR', 'ENCARGADO', 'PERSONAL')),
    pin_hash TEXT NOT NULL,
    activo INTEGER NOT NULL DEFAULT 1,
    fecha_creacion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    fecha_actualizacion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS policias (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo TEXT NOT NULL UNIQUE COLLATE NOCASE,
    apellidos TEXT NOT NULL,
    nombres TEXT NOT NULL,
    sa_pnp TEXT,
    area TEXT NOT NULL,
    estado TEXT NOT NULL DEFAULT 'ACTIVO' CHECK (estado IN ('ACTIVO', 'INACTIVO')),
    observaciones TEXT,
    fecha_creacion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    fecha_actualizacion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS meses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    anio INTEGER NOT NULL,
    mes INTEGER NOT NULL CHECK (mes BETWEEN 1 AND 12),
    nombre_mes TEXT NOT NULL,
    estado TEXT NOT NULL DEFAULT 'ABIERTO' CHECK (estado IN ('ABIERTO', 'CERRADO')),
    precio_ticket_policial REAL NOT NULL DEFAULT 12.00,
    fecha_creacion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(anio, mes)
);

CREATE TABLE IF NOT EXISTS policias_mes (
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
);

CREATE TABLE IF NOT EXISTS tickets_por_policia (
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
);

CREATE TABLE IF NOT EXISTS tickets_diarios (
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
);

CREATE TABLE IF NOT EXISTS vales (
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
);

CREATE TABLE IF NOT EXISTS pagos_tickets (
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
);

CREATE TABLE IF NOT EXISTS ventas_diarias (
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
);

CREATE TABLE IF NOT EXISTS compras (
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
);

CREATE TABLE IF NOT EXISTS gastos (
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
);

CREATE TABLE IF NOT EXISTS pagos_personal (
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
);

CREATE TABLE IF NOT EXISTS tapers_delivery (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL,
    local_id TEXT NOT NULL DEFAULT 'restaurante',
    cantidad_tapers INTEGER NOT NULL DEFAULT 0 CHECK (cantidad_tapers >= 0),
    precio_taper REAL NOT NULL DEFAULT 0.0 CHECK (precio_taper >= 0),
    tickets_local INTEGER NOT NULL DEFAULT 0 CHECK (tickets_local >= 0),
    tickets_delivery INTEGER NOT NULL DEFAULT 0 CHECK (tickets_delivery >= 0),
    tapers_efectivo_cant INTEGER NOT NULL DEFAULT 0 CHECK (tapers_efectivo_cant >= 0),
    tapers_yape_cant INTEGER NOT NULL DEFAULT 0 CHECK (tapers_yape_cant >= 0),
    vales_canjeados_local INTEGER NOT NULL DEFAULT 0 CHECK (vales_canjeados_local >= 0),
    vales_canjeados_delivery INTEGER NOT NULL DEFAULT 0 CHECK (vales_canjeados_delivery >= 0),
    pago_efectivo REAL NOT NULL DEFAULT 0.0 CHECK (pago_efectivo >= 0),
    pago_yape REAL NOT NULL DEFAULT 0.0 CHECK (pago_yape >= 0),
    total_cobrado REAL NOT NULL DEFAULT 0.0 CHECK (total_cobrado >= 0),
    gasto_delivery REAL NOT NULL DEFAULT 0.0 CHECK (gasto_delivery >= 0),
    medio_pago_gasto TEXT NOT NULL DEFAULT 'EFECTIVO' CHECK (medio_pago_gasto IN ('EFECTIVO', 'YAPE', 'TRANSFERENCIA', 'OTRO')),
    descripcion TEXT,
    estado TEXT NOT NULL DEFAULT 'ACTIVO' CHECK (estado IN ('ACTIVO', 'ANULADO')),
    creado_por TEXT DEFAULT 'USUARIO',
    modificado_por TEXT,
    motivo_modificacion TEXT,
    fecha_registro TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    fecha_modificacion TEXT,
    FOREIGN KEY(local_id) REFERENCES locales(id) ON UPDATE CASCADE ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS observaciones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL,
    local_id TEXT NOT NULL DEFAULT 'restaurante',
    texto TEXT NOT NULL,
    tipo TEXT DEFAULT 'GENERAL',
    fecha_creacion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(local_id) REFERENCES locales(id) ON UPDATE CASCADE ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS configuracion (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clave TEXT NOT NULL UNIQUE,
    valor TEXT NOT NULL,
    tipo_dato TEXT NOT NULL DEFAULT 'STRING',
    descripcion TEXT,
    fecha_actualizacion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS configuracion_historial (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clave TEXT NOT NULL,
    valor_anterior TEXT,
    valor_nuevo TEXT NOT NULL,
    fecha_cambio TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    usuario TEXT DEFAULT 'SISTEMA',
    motivo TEXT
);

CREATE TABLE IF NOT EXISTS auditoria (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    usuario TEXT DEFAULT 'USUARIO',
    rol TEXT DEFAULT 'SISTEMA',
    accion TEXT NOT NULL,
    entidad TEXT NOT NULL,
    entidad_id TEXT,
    local_id TEXT,
    motivo TEXT,
    datos_anteriores TEXT,
    datos_nuevos TEXT,
    detalles TEXT
);

CREATE TABLE IF NOT EXISTS policias_pagos_tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    policia_id INTEGER NOT NULL,
    mes_id INTEGER,
    fecha TEXT NOT NULL,
    tickets_pagados INTEGER NOT NULL DEFAULT 0,
    monto_pagado REAL NOT NULL DEFAULT 0.0,
    medio_pago TEXT NOT NULL DEFAULT 'EFECTIVO',
    observacion TEXT,
    fecha_registro TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(policia_id) REFERENCES policias(id) ON DELETE CASCADE,
    FOREIGN KEY(mes_id) REFERENCES meses(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS vales_policias (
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
);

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
);

CREATE TABLE IF NOT EXISTS policias_cuentas_tickets (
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
);

CREATE INDEX IF NOT EXISTS idx_policias_codigo ON policias(codigo);
CREATE INDEX IF NOT EXISTS idx_policias_area ON policias(area);
CREATE INDEX IF NOT EXISTS idx_meses_anio_mes ON meses(anio, mes);
CREATE INDEX IF NOT EXISTS idx_tickets_diarios_fecha_local ON tickets_diarios(fecha, local_id);
CREATE INDEX IF NOT EXISTS idx_ventas_diarias_fecha_local ON ventas_diarias(fecha, local_id);
CREATE INDEX IF NOT EXISTS idx_compras_fecha_local ON compras(fecha, local_id);
CREATE INDEX IF NOT EXISTS idx_gastos_fecha_local ON gastos(fecha, local_id);
CREATE INDEX IF NOT EXISTS idx_pagos_personal_fecha_local ON pagos_personal(fecha, local_id);
CREATE INDEX IF NOT EXISTS idx_auditoria_fecha ON auditoria(fecha);
CREATE INDEX IF NOT EXISTS idx_policias_pagos_policia ON policias_pagos_tickets(policia_id);
CREATE INDEX IF NOT EXISTS idx_policias_pagos_mes ON policias_pagos_tickets(mes_id);
CREATE INDEX IF NOT EXISTS idx_vales_policias_policia ON vales_policias(policia_id);
CREATE INDEX IF NOT EXISTS idx_vales_policias_fecha ON vales_policias(fecha);
CREATE INDEX IF NOT EXISTS idx_vales_impresos_policia ON vales_impresos(policia_id);
CREATE INDEX IF NOT EXISTS idx_vales_impresos_lote ON vales_impresos(lote_id);
CREATE INDEX IF NOT EXISTS idx_vales_impresos_fecha ON vales_impresos(fecha_emision);
CREATE INDEX IF NOT EXISTS idx_cuentas_tickets_policia ON policias_cuentas_tickets(policia_id);
CREATE INDEX IF NOT EXISTS idx_cuentas_tickets_tipo ON policias_cuentas_tickets(tipo_movimiento);
CREATE INDEX IF NOT EXISTS idx_cuentas_tickets_fecha ON policias_cuentas_tickets(fecha);
CREATE INDEX IF NOT EXISTS idx_tapers_delivery_fecha_local ON tapers_delivery(fecha, local_id);

import json
import os
import sqlite3
import shutil

import pytest
from PySide6.QtWidgets import QApplication

from backups.backup_manager import BackupManager
from database.connection import DatabaseManager
from database.migrations import run_v2_migrations
from models.policia import Policia
from models.taper_delivery import TaperDelivery
from models.usuario import ROL_ADMIN, ROL_ENCARGADO, ROL_PERSONAL
from models.venta import VentaDiaria
from models.vale import Vale
from models.ticket import TicketDiario
from models.compra import Compra
from repositories.auditoria_repository import AuditoriaRepository
from repositories.policia_repository import PoliciaRepository
from services.auth_service import AuthService
from services.conciliacion_service import ConciliacionService
from services.cuenta_ticket_service import CuentaTicketService
from services.egreso_service import EgresoService
from services.taper_delivery_service import TaperDeliveryService
from services.ticket_service import TicketService
from services.venta_service import VentaService
from services.vale_service import ValeService


def _ensure_qapp():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    return QApplication.instance() or QApplication([])


def test_locales_foreign_keys_and_legacy_migration(tmp_path, monkeypatch):
    db = DatabaseManager.get_instance()

    # Verificar FKs activas en todas las tablas operativas principales
    for tbl, sql in [
        (
            "ventas_diarias",
            "INSERT INTO ventas_diarias (fecha, local_id, efectivo) VALUES ('2026-12-01', 'local_inexistente', 100.0)",
        ),
        (
            "compras",
            "INSERT INTO compras (fecha, local_id, proveedor, categoria, descripcion, total) VALUES ('2026-12-01', 'local_inexistente', 'P', 'C', 'D', 50.0)",
        ),
        (
            "gastos",
            "INSERT INTO gastos (fecha, local_id, categoria, descripcion, monto) VALUES ('2026-12-01', 'local_inexistente', 'C', 'D', 20.0)",
        ),
        (
            "pagos_personal",
            "INSERT INTO pagos_personal (fecha, local_id, trabajador, cargo, concepto, monto) VALUES ('2026-12-01', 'local_inexistente', 'Juan', 'Mozo', 'Turno', 50.0)",
        ),
        (
            "tickets_diarios",
            "INSERT INTO tickets_diarios (fecha, local_id, anio, mes, dia, dia_semana) VALUES ('2026-12-01', 'local_inexistente', 2026, 12, 1, 'Martes')",
        ),
        (
            "vales",
            "INSERT INTO vales (fecha, local_id, vales_entregados, vales_consumidos, saldo) VALUES ('2026-12-01', 'local_inexistente', 1, 1, 0)",
        ),
        (
            "tapers_delivery",
            "INSERT INTO tapers_delivery (fecha, local_id, cantidad_tapers, pago_efectivo) VALUES ('2026-12-01', 'local_inexistente', 5, 10.0)",
        ),
    ]:
        with pytest.raises(sqlite3.IntegrityError, match=r"FOREIGN KEY|constraint"):
            db.execute_non_query(sql)

    # Simular migración de una BD pre-v2 sin FK en ventas_diarias/compras y con local huérfano
    legacy_path = str(tmp_path / "legacy_pre_v2.db")
    conn = sqlite3.connect(legacy_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE locales (id TEXT PRIMARY KEY, nombre TEXT NOT NULL, activo INTEGER NOT NULL DEFAULT 1);
        INSERT INTO locales (id, nombre, activo) VALUES ('restaurante', 'LA PROVINCIAL RESTAURANTE', 1), ('fast_food', 'LA PROVINCIAL FAST FOOD', 1);
        CREATE TABLE policias (id INTEGER PRIMARY KEY AUTOINCREMENT, codigo TEXT UNIQUE, apellidos TEXT NOT NULL, nombres TEXT NOT NULL, sa_pnp TEXT, area TEXT NOT NULL, estado TEXT DEFAULT 'ACTIVO', observaciones TEXT, fecha_creacion TEXT, fecha_actualizacion TEXT);
        INSERT INTO policias (codigo, apellidos, nombres, area) VALUES ('PNP-001', 'PEREZ', 'LUIS', 'COMISARIA');
        CREATE TABLE meses (id INTEGER PRIMARY KEY AUTOINCREMENT, anio INTEGER NOT NULL, mes INTEGER NOT NULL, nombre_mes TEXT NOT NULL, estado TEXT DEFAULT 'ABIERTO', precio_ticket_policial REAL DEFAULT 12.0, fecha_creacion TEXT);
        CREATE TABLE ventas_diarias (
            id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT NOT NULL, local_id TEXT NOT NULL DEFAULT 'restaurante',
            efectivo REAL DEFAULT 0.0, yape REAL DEFAULT 0.0, venta_sin_tickets REAL DEFAULT 0.0,
            cantidad_tickets INTEGER DEFAULT 0, precio_ticket_aplicado REAL DEFAULT 12.0,
            venta_tickets REAL DEFAULT 0.0, venta_total REAL DEFAULT 0.0, venta_incluye_tickets INTEGER DEFAULT 0,
            para_unidad INTEGER DEFAULT 0, local INTEGER DEFAULT 0, vales_consumidos INTEGER DEFAULT 0,
            tickets_pagados INTEGER DEFAULT 0, tickets_debidos INTEGER DEFAULT 0, observaciones TEXT, fecha_actualizacion TEXT,
            UNIQUE(fecha, local_id)
        );
        INSERT INTO ventas_diarias (fecha, local_id, efectivo) VALUES ('2026-12-05', 'sede_fantasma', 250.0);
        CREATE TABLE auditoria (id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT, usuario TEXT, accion TEXT, entidad TEXT, entidad_id TEXT, local_id TEXT, detalles TEXT);
        CREATE TABLE configuracion (clave TEXT PRIMARY KEY, valor TEXT NOT NULL, tipo_dato TEXT DEFAULT 'STRING', descripcion TEXT, fecha_actualizacion TEXT);
        """
    )
    conn.commit()
    conn.close()

    # Abrir vía DatabaseManager en ruta aislada para disparar run_v2_migrations
    DatabaseManager._instance = None
    monkeypatch.setenv("CONTROL_POLICIAL_DB", legacy_path)
    migrated_db = DatabaseManager.get_instance(legacy_path)
    bm = BackupManager(db=migrated_db)
    ok, msg, det = bm.verificar_integridad_completa()
    assert ok, msg
    assert det["fk_count"] == 0

    # Verificar que policia sobrevivió, local huérfano pasó a 'restaurante' y 'fast_food' sin datos fue depurado
    rows_pol = migrated_db.execute_query("SELECT COUNT(*) as c FROM policias")
    assert rows_pol[0]["c"] == 1
    rows_loc = migrated_db.execute_query("SELECT id FROM locales")
    assert [r["id"] for r in rows_loc] == ["restaurante"]
    rows_vta = migrated_db.execute_query("SELECT local_id, efectivo FROM ventas_diarias WHERE fecha='2026-12-05'")
    assert rows_vta[0]["local_id"] == "restaurante"
    assert rows_vta[0]["efectivo"] == 250.0
    # Ahora rechaza FK inexistente
    with pytest.raises(sqlite3.IntegrityError):
        migrated_db.execute_non_query("INSERT INTO ventas_diarias (fecha, local_id, efectivo) VALUES ('2026-12-06', 'otra_inexistente', 10)")
    migrated_db.close_connections()


def test_backup_protection_integrity_and_crash_recovery():
    db = DatabaseManager.get_instance()
    bm = BackupManager(db=db)

    ok_int, msg_int, det = bm.verificar_integridad_completa()
    assert ok_int is True
    assert det["integrity"] == ["ok"]
    assert det["fk_count"] == 0

    # Simular sesión previa que quedó ABIERTA (corte de luz / cierre inesperado)
    db.execute_non_query(
        "INSERT INTO configuracion (clave, valor) VALUES ('sesion_activa_estado', 'ABIERTA') "
        "ON CONFLICT(clave) DO UPDATE SET valor = 'ABIERTA'"
    )
    res_inicio = bm.iniciar_sesion_protegida()
    assert res_inicio["cierre_inesperado"] is True
    assert res_inicio["integridad_ok"] is True
    assert os.path.exists(res_inicio["backup_generado"])

    # Verificar registro en auditoría
    audit_repo = AuditoriaRepository(db)
    recs = audit_repo.get_recientes(limit=10, accion="RECUPERACION_CIERRE_INESPERADO")
    assert len(recs) >= 1

    # Modificar dato y probar backup preventivo + restauración segura
    db.execute_non_query("INSERT INTO configuracion (clave, valor) VALUES ('test_key', 'ANTES')")
    ok_bk, _, bk_path = bm.crear_backup_preventivo("antes_de_cambio", usuario="admin", rol=ROL_ADMIN)
    assert ok_bk and os.path.exists(bk_path)

    db.execute_non_query("UPDATE configuracion SET valor = 'DESPUES' WHERE clave = 'test_key'")
    assert db.execute_query("SELECT valor FROM configuracion WHERE clave='test_key'")[0]["valor"] == "DESPUES"

    ok_rest, msg_rest = bm.restaurar_backup(os.path.basename(bk_path), usuario="admin", rol=ROL_ADMIN, motivo="Rollback de prueba")
    assert ok_rest, msg_rest
    assert db.execute_query("SELECT valor FROM configuracion WHERE clave='test_key'")[0]["valor"] == "ANTES"

    bm.cerrar_sesion_limpia()
    st_rows = db.execute_query("SELECT valor FROM configuracion WHERE clave = 'sesion_activa_estado'")
    assert st_rows[0]["valor"] == "CERRADA"


def test_auth_roles_pin_and_no_startup_login_gate():
    AuthService.reset_session()
    db = DatabaseManager.get_instance()
    auth = AuthService(db=db)

    # Al abrir no exige login y arranca en Invitado (Solo Lectura, sin edición ni Control & Seguridad)
    active = AuthService.get_active_user(db)
    assert active.rol == ROL_PERSONAL
    assert auth.has_permission("operar_diario") is False
    assert auth.has_permission("ver_dashboard") is True
    assert auth.has_permission("ver_control_tapers") is True
    assert auth.has_permission("ver_manual") is True
    assert auth.has_permission("ver_control_seguridad") is False
    assert auth.has_permission("ver_conciliacion") is False
    assert auth.has_permission("editar_base_datos") is False
    assert auth.has_permission("editar_registros") is False
    assert auth.has_permission("anular_registros") is False
    assert auth.has_permission("ver_auditoria") is False
    assert auth.has_permission("configurar_sistema") is False
    assert auth.has_permission("gestionar_usuarios") is False

    # PIN inválido registrado en auditoría
    ok_bad, msg_bad, usr_bad = auth.authenticate_pin("caja1", "9999", required_permiso="editar_registros")
    assert ok_bad is False and usr_bad is None
    intentos = AuditoriaRepository(db).get_recientes(limit=5, accion="INTENTO_PIN_INVALIDO")
    assert len(intentos) >= 1

    # ENCARGADO Caja 1 (PIN 2526) puede editar Base de Datos PNP y registros diarios, pero NO backups ni auditoría
    ok_enc, _, enc = auth.authenticate_pin("caja1", "2526", required_permiso="editar_base_datos")
    assert ok_enc and enc is not None
    assert enc.nombre_completo == "Caja 1"
    assert enc.tiene_permiso("editar_registros") is True
    assert enc.tiene_permiso("anular_registros") is True
    assert enc.tiene_permiso("ver_control_seguridad") is False
    assert enc.tiene_permiso("ver_conciliacion") is False
    assert enc.tiene_permiso("ver_auditoria") is False
    assert enc.tiene_permiso("ver_reportes_admin") is False
    assert enc.tiene_permiso("crear_backup") is False
    assert enc.tiene_permiso("restaurar_backup") is False
    assert enc.tiene_permiso("gestionar_usuarios") is False
    assert enc.tiene_permiso("configurar_sistema") is False

    # ADMINISTRADOR oculto 'apu' (PIN 8336) tiene control total incluyendo backups, auditoría y Control & Seguridad
    ok_adm, _, adm = auth.authenticate_pin("apu", "8336", required_permiso="gestionar_usuarios")
    assert ok_adm and adm is not None
    assert adm.nombre_completo == "apu"
    assert adm.tiene_permiso("ver_control_seguridad") is True
    assert adm.tiene_permiso("ver_reportes_admin") is True
    assert adm.tiene_permiso("ver_auditoria") is True
    assert adm.tiene_permiso("crear_backup") is True
    assert adm.tiene_permiso("restaurar_backup") is True
    assert adm.tiene_permiso("configurar_sistema") is True

    # PinAuthDialog NO debe mostrar ejemplos ni pistas de PIN, y DEBE ocultar al usuario admin 'apu'
    from views.dialogs.pin_auth_dialog import PinAuthDialog
    dlg_pin = PinAuthDialog(auth_service=auth, required_permiso="editar_base_datos", action_label="Editar Policía")
    ph = dlg_pin.txt_pin.placeholderText().lower()
    for forbidden in ("1234", "2026", "2526", "8336", "ej."):
        assert forbidden not in ph
    combo_items = [dlg_pin.cmb_user.itemText(i) for i in range(dlg_pin.cmb_user.count())]
    combo_data = [dlg_pin.cmb_user.itemData(i) for i in range(dlg_pin.cmb_user.count())]
    assert combo_data == ["caja1"]
    assert len(combo_items) == 1
    assert "Caja 1" in combo_items[0]
    assert not any("apu" in t.lower() or "admin" in t.lower() for t in combo_items)

    # Ingresar el PIN maestro oculto (8336) en ese mismo cuadro autentica silenciosamente a 'apu'
    dlg_pin.txt_pin.setText("8336")
    dlg_pin._validar()
    assert dlg_pin.authorized_user is not None
    assert dlg_pin.authorized_user.username == "apu"
    assert dlg_pin.authorized_user.rol == ROL_ADMIN
    dlg_pin.close()

    # Crear nuevo usuario operador
    ok_new, msg_new, _ = auth.crear_usuario("cajero2", "Luis Cajero", ROL_ENCARGADO, "4321", actor=adm)
    assert ok_new, msg_new
    ok_login_new, _, u_new = auth.authenticate_pin("cajero2", "4321", required_permiso="anular_registros")
    assert ok_login_new and u_new.username == "cajero2"


def test_audit_diff_mandatory_reason_and_logical_cancellation():
    _ensure_qapp()
    db = DatabaseManager.get_instance()
    pol_repo = PoliciaRepository(db)
    pid = pol_repo.create(Policia(codigo="P-888", apellidos="QUISPE", nombres="CARLOS", area="TRANSITO"))

    cuenta_srv = CuentaTicketService(
        audit_repo=AuditoriaRepository(db)
    )
    ok1, _, mid = cuenta_srv.registrar_deuda(
        policia_id=pid, fecha="2026-12-03", cantidad_tickets=3,
        precio_unitario=12.0, usuario="personal", rol=ROL_PERSONAL
    )
    assert ok1 and mid

    # Anular sin motivo válido debe fallar
    ok_fail, msg_fail = cuenta_srv.anular_movimiento(mid, motivo="ab", usuario="encargado", rol=ROL_ENCARGADO, crear_backup=False)
    assert ok_fail is False

    # Editar primero con motivo obligatorio y validar JSON antes/después en auditoría
    ok_ed, msg_ed = cuenta_srv.actualizar_movimiento(
        mov_id=mid, fecha="2026-12-03", cantidad_tickets=2,
        precio_unitario=12.0, monto_total=24.0, observacion="Corregido",
        usuario="encargado", rol=ROL_ENCARGADO, motivo="Error de conteo en boleta"
    )
    assert ok_ed, msg_ed

    # Luego anular lógicamente (nunca borrado físico)
    ok_an, msg_an = cuenta_srv.anular_movimiento(
        mov_id=mid, motivo="Ticket duplicado por sistema",
        usuario="encargado", rol=ROL_ENCARGADO, crear_backup=False
    )
    assert ok_an, msg_an

    # El deudor ya NO debe aparecer en pendientes activos
    assert len(cuenta_srv.get_deudores_activos()) == 0

    # El historial inmutable SÍ conserva la fila marcada como ANULADO
    hist = cuenta_srv.get_historial_completo()
    assert len(hist) == 1
    assert hist[0].estado == "ANULADO"
    assert "duplicado" in (hist[0].motivo_anulacion or "")

    from views.dialogs.historial_cobranzas_dialog import HistorialCobranzasDialog
    dlg = HistorialCobranzasDialog(cuenta_service=cuenta_srv)
    assert dlg.table.rowCount() == 1
    assert "ANULADO" in dlg.table.item(0, 9).text()

    # Validar Auditoria antes/después
    auds = AuditoriaRepository(db).get_recientes(limit=10, entidad="policias_cuentas_tickets")
    ed_logs = [a for a in auds if a.accion == "EDITAR_MOVIMIENTO_TICKETS"]
    assert len(ed_logs) == 1
    antes = json.loads(ed_logs[0].datos_anteriores)
    despues = json.loads(ed_logs[0].datos_nuevos)
    assert antes["cantidad_tickets"] == 3
    assert despues["cantidad_tickets"] == 2
    assert ed_logs[0].motivo == "Error de conteo en boleta"
    assert ed_logs[0].rol == ROL_ENCARGADO

    # Venta auditada
    vta_srv = VentaService()
    v1 = VentaDiaria(fecha="2026-12-03", local_id="restaurante", efectivo=400.0, yape=200.0)
    ok_v1, _ = vta_srv.guardar_venta_auditada(v1, usuario="personal", rol=ROL_PERSONAL)
    assert ok_v1
    v2 = VentaDiaria(fecha="2026-12-03", local_id="restaurante", efectivo=450.0, yape=200.0)
    ok_v2, _ = vta_srv.guardar_venta_auditada(v2, usuario="admin", rol=ROL_ADMIN, motivo="Faltaba ingreso caja tarde")
    assert ok_v2
    vta_auds = AuditoriaRepository(db).get_recientes(limit=5, entidad="ventas_diarias", accion="EDITAR_VENTA_DIARIA")
    assert len(vta_auds) == 1
    assert json.loads(vta_auds[0].datos_anteriores)["efectivo"] == 400.0
    assert json.loads(vta_auds[0].datos_nuevos)["efectivo"] == 450.0
    assert vta_auds[0].motivo == "Faltaba ingreso caja tarde"


def test_tapers_delivery_y_conciliacion_operativa():
    _ensure_qapp()
    db = DatabaseManager.get_instance()
    pol_repo = PoliciaRepository(db)
    pid = pol_repo.create(Policia(codigo="P-700", apellidos="LOPEZ", nombres="ANA", area="DIVINCRI"))

    # 1. Tapers y Delivery en Restaurante + anulación lógica
    td_srv = TaperDeliveryService()
    ok1, _, tid1 = td_srv.registrar_envio(
        TaperDelivery(
            fecha="2026-12-05", local_id="restaurante",
            cantidad_tapers=20, precio_taper=15.0,
            pago_efectivo=180.0, pago_yape=120.0,
            gasto_delivery=25.0, medio_pago_gasto="EFECTIVO",
            descripcion="Almuerzo turno día"
        ),
        usuario="personal", rol=ROL_PERSONAL
    )
    assert ok1 and tid1

    ok2, _, tid2 = td_srv.registrar_envio(
        TaperDelivery(
            fecha="2026-12-05", local_id="restaurante",
            cantidad_tapers=8, precio_taper=18.0,
            pago_efectivo=44.0, pago_yape=100.0,
            gasto_delivery=15.0, medio_pago_gasto="YAPE",
            descripcion="Pedido adicional delivery"
        ),
        usuario="personal", rol=ROL_PERSONAL
    )
    assert ok2 and tid2

    res_rest = td_srv.get_resumen_mes(2026, 12, "restaurante")
    assert res_rest["total_tapers"] == 28
    assert res_rest["total_cobrado"] == 444.0
    assert res_rest["gasto_delivery"] == 40.0
    assert res_rest["gasto_delivery_efectivo"] == 25.0
    assert res_rest["gasto_delivery_yape"] == 15.0

    # Anular segundo registro y verificar exclusión de resumen activo
    ok_an, _ = td_srv.anular_envio(tid2, motivo="Pedido cancelado antes de despacho", usuario="encargado", rol=ROL_ENCARGADO, crear_backup=False)
    assert ok_an
    res_rest_post = td_srv.get_resumen_mes(2026, 12, "restaurante")
    assert res_rest_post["total_tapers"] == 20
    assert res_rest_post["pago_efectivo"] == 180.0
    assert res_rest_post["pago_yape"] == 120.0
    assert res_rest_post["gasto_delivery"] == 25.0

    # 2. Conciliación Operativa: Ventas + Tapers + Cobranzas + Egresos + Diferencias
    tk_srv = TicketService()
    tk_srv.guardar_ticket_diario("2026-12-05", para_unidad=4, local=2, vales_policiales=1, local_id="restaurante")

    # Venta diaria guarda solo 5 tickets (vs 6 en calendario -> debe detectar diferencia!)
    vta_srv = VentaService()
    vta_srv.guardar_venta_auditada(
        VentaDiaria(fecha="2026-12-05", local_id="restaurante", efectivo=500.0, yape=300.0, cantidad_tickets=5, para_unidad=3, local=2)
    )

    egr_srv = EgresoService()
    egr_srv.registrar_compra(Compra(
        fecha="2026-12-05", local_id="restaurante", proveedor="MERCADO", categoria="INSUMOS",
        descripcion="Pollo y verduras", total=150.0, medio_pago="EFECTIVO"
    ))

    cta_srv = CuentaTicketService()
    cta_srv.registrar_deuda(pid, "2026-12-05", cantidad_tickets=4, precio_unitario=12.0)
    cta_srv.registrar_pago(pid, "2026-12-05", cantidad_tickets=1, monto_total=12.0, medio_pago="YAPE")

    conc_srv = ConciliacionService(db=db)
    rep = conc_srv.get_conciliacion_mensual(2026, 12, local_id="restaurante")
    rm = rep["resumen_medios"]
    rt = rep["resumen_tickets"]

    # Efectivo: Ventas (500) + Tapers (180) = 680 ingresados; Egresos EF: Compra (150) + Delivery EF (25) = 175 => Esperado 505
    assert rm["ingresos_efectivo_total"] == 680.0
    assert rm["egresos_efectivo_total"] == 175.0
    assert rm["caja_efectivo_esperada"] == 505.0

    # Cobros de tickets/tapers policiales NO afectan el dinero entregado (siempre 0 en efectivo/yape)
    assert rm["cobros_tickets_efectivo"] == 0.0
    assert rm["cobros_tickets_yape"] == 0.0

    # Yape: Ventas (300) + Tapers Yape (120) = 420 ingresados; Egresos YP: 0 => Esperado 420
    assert rm["ingresos_yape_total"] == 420.0
    assert rm["egresos_yape_total"] == 0.0
    assert rm["caja_yape_esperada"] == 420.0

    # Tickets y deudas pendientes activas (4 debe - 1 pago = 3 pendientes)
    assert rt["tickets_calendario"] == 6
    assert rt["tickets_ventas"] == 5
    assert rt["diferencia_cal_vs_ventas"] == 1
    assert rt["deudores_pendientes_tickets"] == 3
    assert any(df["tipo"] == "TICKETS_CAL_VS_VENTAS" for df in rep["diferencias"])

    # Verificar Cuadro de Tapers integrado en CalendarioView y Modal DiaTicketDialog + ConciliacionView
    from views.calendario_view import CalendarioView, FloatingTicketHoverPopup
    from views.dialogs.dia_ticket_dialog import DiaTicketDialog
    from views.conciliacion_view import ConciliacionView

    v_cal = CalendarioView()
    v_cal.set_local("restaurante")
    v_cal.set_periodo(2026, 12)
    assert "20 u." in v_cal.lbl_tap_total.text()
    assert "180.00" in v_cal.lbl_tap_ef.text()
    assert "120.00" in v_cal.lbl_tap_yp.text()
    assert "25.00" in v_cal.lbl_tap_deliv.text()

    popup = FloatingTicketHoverPopup()
    td_05 = v_cal.diarios_map["2026-12-05"]
    popup.set_data(td_05, None, "RESTAURANTE", [], [], [], taper_info=v_cal.tapers_map.get("2026-12-05"))
    assert "Tapers: 20 u." in popup.lbl_tapers_dia.text()

    # Guardar tapers desde el modal DiaTicketDialog hacia backend
    td_06 = v_cal.diarios_map["2026-12-06"]
    capturado = {}

    def _on_modal_save(t_mod, v_ent, v_canj, mot, tap_d):
        capturado["tap_d"] = tap_d
        td_srv.guardar_o_actualizar_dia(
            fecha=t_mod.fecha,
            cantidad_tapers=tap_d["cantidad_tapers"],
            pago_efectivo=tap_d["pago_efectivo"],
            pago_yape=tap_d["pago_yape"],
            gasto_delivery=tap_d["gasto_delivery"],
            medio_pago_gasto=tap_d["medio_pago_gasto"],
            local_id="restaurante",
            usuario="personal",
            rol=ROL_PERSONAL,
        )

    dlg_tap = DiaTicketDialog(ticket_diario=td_06, on_save_callback=_on_modal_save)
    dlg_tap.spn_tapers.setValue(7)
    dlg_tap.spn_taper_efectivo.setValue(45.0)
    dlg_tap.spn_taper_yape.setValue(60.0)
    dlg_tap.spn_gasto_delivery.setValue(12.0)
    dlg_tap.cmb_medio_delivery.setCurrentText("YAPE")
    dlg_tap._ejecutar_guardado()
    assert capturado["tap_d"]["cantidad_tapers"] == 7
    assert td_srv.get_resumen_mes(2026, 12, "restaurante")["total_tapers"] == 27

    vc = ConciliacionView()
    vc.set_periodo(2026, 12)
    vc.set_local("restaurante")
    assert vc.tbl_dias.rowCount() == 31
    assert vc.tbl_deudores.rowCount() == 1


def test_main_window_v2_boots_directly_without_login_gate():
    _ensure_qapp()
    AuthService.reset_session()
    from views.main_window import MainWindow

    win = MainWindow()
    try:
        # Sesión arranca en Personal Autorizado sin pedir login modal al abrir
        assert AuthService.get_active_user(win.db).rol == ROL_PERSONAL
        assert not hasattr(win, "view_tapers_delivery")
        assert not hasattr(win, "view_fast_food")
        assert not hasattr(win, "cmb_local")
        assert 0 in win.nav_buttons
        assert 2 in win.nav_buttons
        assert 5 not in win.nav_buttons
        assert 8 in win.nav_buttons
        # Reportes y Ajustes (9..12) ya NO deben estar en el menú lateral
        for hidden_idx in (9, 10, 11, 12):
            assert hidden_idx not in win.nav_buttons
        assert 13 in win.nav_buttons  # Conciliación Operativa (en Control & Seguridad)
        assert 14 in win.nav_buttons  # Auditoría Completa
        assert 15 in win.nav_buttons  # Usuarios y Permisos PIN
        assert 16 not in win.nav_buttons  # Control Tapers y Canjes retirado del menú lateral / dashboard
        assert 17 in win.nav_buttons  # Manual y Guías (Imagen 13)
        assert 18 in win.nav_buttons  # Impresión de Vales Térmicos (BLP-)
        assert win.stacked.count() == 19

        # Control Tapers y Canjes integrado en Calendario de Tickets (pestaña 4) con sus 2 vistas
        assert hasattr(win.view_calendario, "btn_view_tapers")
        assert hasattr(win.view_calendario, "control_tapers_panel")
        assert win.view_calendario.stack.count() == 5
        assert win.view_calendario.control_tapers_panel.view_stack.count() == 2
        assert hasattr(win.view_calendario.control_tapers_panel, "btn_vista_grid")
        assert hasattr(win.view_calendario.control_tapers_panel, "btn_vista_table")
        win.view_calendario._set_view_mode(4)
        assert win.view_calendario.stack.currentIndex() == 4
        win.view_calendario.control_tapers_panel._set_subview(1)
        assert win.view_calendario.control_tapers_panel.view_stack.currentIndex() == 1
        win.view_calendario.control_tapers_panel._set_subview(0)
        assert win.view_calendario.control_tapers_panel.view_stack.currentIndex() == 0
        win.view_calendario._set_view_mode(0)

        # MVC Accesos: PERSONAL (Invitado Solo Lectura) no ve Control & Seguridad ni botón Admin en Dashboard
        # y mantiene bloqueados todos los botones e inputs de edición hasta ingresar PIN
        assert win.sec_seguridad.isHidden() is True
        assert win.view_dashboard.btn_admin_tools.isHidden() is True
        assert win.access_controller.can_access_view(13) is False
        assert win.access_controller.can_access_view(10) is False
        assert win.access_controller.is_guest_readonly() is True
        assert win.lbl_guest_banner.isHidden() is False
        assert win.btn_nuevo_mes.isEnabled() is False
        assert win.btn_importar_excel.isEnabled() is False
        assert win.view_policias.btn_nuevo.isEnabled() is False
        assert win.view_ventas.btn_guardar_todo.isEnabled() is False
        assert win.view_egresos.btn_add_compra.isEnabled() is False
        assert win.view_vales.btn_nuevo_vale_policia.isEnabled() is False
        assert win.view_vales.btn_guardar_todo.isEnabled() is False
        assert win.view_tickets.btn_lote.isEnabled() is False
        assert win.view_calendario.btn_config.isEnabled() is False
        assert win.view_calendario.btn_tapers_hoy.isEnabled() is False
        assert win.view_calendario.btn_save_all.isEnabled() is False
        assert win.view_calendario.cobranzas_panel.btn_debe_tickets.isEnabled() is False
        assert win.view_calendario.cobranzas_panel.btn_pago_tickets.isEnabled() is False
        assert win.view_control_tapers.spn_precio_taper.isReadOnly() is True

        # Botones de solo lectura / WhatsApp / Historial siguen habilitados en Invitado
        assert win.view_calendario.btn_enviar_wa_diario.isEnabled() is True
        assert win.view_calendario.btn_historial_cobranzas.isEnabled() is True
        assert win.view_dashboard.btn_whatsapp.isEnabled() is True

        # Vista lista en CalendarioView queda en solo lectura
        win.view_calendario._set_view_mode(1)
        if 0 in win.view_calendario.spin_widgets:
            assert win.view_calendario.spin_widgets[0]["unidad"].isReadOnly() is True
            assert win.view_calendario.spin_widgets[0]["obs"].isReadOnly() is True

        # Modales abiertos en Modo Invitado bloquean guardado/acciones de escritura
        from views.dialogs.detalle_dia_dialog import DetalleDiaDialog
        from views.dialogs.dia_ticket_dialog import DiaTicketDialog
        from views.control_tapers_view import EditarDiaControlTapersDialog

        dlg_fin = DetalleDiaDialog(2026, 12, 1, "restaurante", parent=win)
        assert dlg_fin.readonly is True
        assert dlg_fin.btn_add_pol.isEnabled() is False
        assert dlg_fin.btn_add_comp.isEnabled() is False
        assert dlg_fin.btn_add_pers.isEnabled() is False
        assert dlg_fin.btn_whatsapp.isEnabled() is True

        llamado = {"ok": False}
        td_01 = win.view_calendario.diarios[0]
        dlg_tk = DiaTicketDialog(
            td_01,
            parent=win,
            on_save_callback=lambda *a, **kw: llamado.__setitem__("ok", True),
            readonly=win.view_calendario._readonly_mode,
        )
        assert dlg_tk.readonly is True
        assert dlg_tk.btn_guardar.isEnabled() is False
        assert dlg_tk.spn_unidad.isReadOnly() is True
        assert dlg_tk.btn_wa_dia.isEnabled() is True
        dlg_tk._ejecutar_guardado()
        assert llamado["ok"] is False

        dlg_tap_ro = EditarDiaControlTapersDialog("2026-12-01", "Martes", "restaurante", parent=win, readonly=True)
        assert dlg_tap_ro.btn_save.isEnabled() is False

        # Cambiar a ENCARGADO Caja 1 (PIN 2526): desbloquea operación y edición de BD PNP, pero sigue sin ver Control & Seguridad ni Backups/Auditoría
        ok_enc, _, enc = win.auth_service.authenticate_pin("caja1", "2526")
        assert ok_enc and enc is not None
        win.auth_service.set_active_user(enc, win.db)
        win._actualizar_badge_sesion()
        assert "Caja 1" in win.btn_sesion_pin.text()
        assert win.sec_seguridad.isHidden() is True
        assert win.view_dashboard.btn_admin_tools.isHidden() is True
        assert win.access_controller.can_access_view(13) is False
        assert win.access_controller.can_access_view(10) is False
        assert win.access_controller.can_access_view(16) is True
        assert win.access_controller.can_access_view(17) is True
        assert enc.tiene_permiso("editar_base_datos") is True
        assert win.access_controller.is_guest_readonly() is False
        assert win.lbl_guest_banner.isHidden() is True
        assert win.btn_nuevo_mes.isEnabled() is True
        assert win.view_policias.btn_nuevo.isEnabled() is True
        assert win.view_ventas.btn_guardar_todo.isEnabled() is True
        assert win.view_egresos.btn_add_compra.isEnabled() is True
        assert win.view_vales.btn_nuevo_vale_policia.isEnabled() is True
        assert win.view_tickets.btn_lote.isEnabled() is True
        assert win.view_calendario.btn_save_all.isEnabled() is True
        assert win.view_calendario.cobranzas_panel.btn_debe_tickets.isEnabled() is True
        assert win.view_control_tapers.spn_precio_taper.isReadOnly() is False
        if 0 in win.view_calendario.spin_widgets:
            assert win.view_calendario.spin_widgets[0]["unidad"].isReadOnly() is False

        # Cambiar a apu oculto (PIN 8336): se desbloquean Control & Seguridad y botón Reportes/Ajustes (apu)
        ok_adm, _, adm = win.auth_service.authenticate_pin("apu", "8336")
        assert ok_adm and adm is not None
        win.auth_service.set_active_user(adm, win.db)
        win._actualizar_badge_sesion()
        assert "apu" in win.btn_sesion_pin.text()
        assert win.sec_seguridad.isHidden() is False
        assert win.view_dashboard.btn_admin_tools.isHidden() is False
        assert win.access_controller.can_access_view(13) is True
        assert win.access_controller.can_access_view(10) is True
        assert win.access_controller.is_guest_readonly() is False

        # Volver a bloquear a Invitado (Solo Lectura)
        win._on_lock_sesion_pin()
        assert AuthService.get_active_user(win.db).rol == ROL_PERSONAL
        assert win.access_controller.is_guest_readonly() is True
        assert win.lbl_guest_banner.isHidden() is False
        assert win.view_policias.btn_nuevo.isEnabled() is False
        assert win.view_calendario.btn_save_all.isEnabled() is False
    finally:
        AuthService.reset_session()
        win.close()


def test_manual_view_y_control_tapers_tabla_imagen_14():
    _ensure_qapp()
    from views.manual_view import ManualView, MANUAL_TOPICS
    from views.control_tapers_view import ControlTapersView

    # 1. ManualView: sin Dashboard MVC / roles / PIN y con navegación dinámica de pasos
    vm = ManualView()
    assert len(vm.topic_cards) == len(MANUAL_TOPICS)
    assert not any("MVC" in t["titulo"].upper() or "DASHBOARD Y ROLES" in t["titulo"].upper() for t in MANUAL_TOPICS)
    vm.select_topic(2)
    assert "TAPERS" in vm.lbl_topic_title.text().upper()
    vm._copiar_campo("PRUEBA-GUIA")
    assert "PRUEBA-GUIA" in QApplication.clipboard().text()

    # 2. ControlTapersView (Imagen 14): guardar cantidades + montos S/ + totales mes
    td_srv = TaperDeliveryService()
    td_srv.guardar_o_actualizar_dia(
        fecha="2026-12-02",
        cantidad_tapers=42,
        pago_efectivo=250.0,
        pago_yape=170.0,
        gasto_delivery=20.0,
        medio_pago_gasto="EFECTIVO",
        local_id="restaurante",
        observacion="Canje local + delivery",
        usuario="personal",
        rol=ROL_PERSONAL,
        precio_taper=10.0,
        tickets_local=1,
        tickets_delivery=9,
        tapers_efectivo_cant=25,
        tapers_yape_cant=17,
        vales_canjeados_local=20,
        vales_canjeados_delivery=13,
    )

    vct = ControlTapersView(service=td_srv)
    vct.set_local("restaurante")
    vct.set_periodo(2026, 12)
    assert vct.view_stack.count() == 2
    assert vct.view_stack.currentIndex() == 0  # Cuadrícula visual por defecto con guía de llenado
    assert len(vct._grid_cells) == 31
    assert "Cómo llenar Tapers y Canjes" in vct.lbl_guia_llenado.text()
    vct._set_subview(1)  # Vista Tabla Imagen 14
    assert vct.view_stack.currentIndex() == 1
    assert vct.table.rowCount() == 32  # 31 días + fila TOTAL MES
    assert "25 u." in vct.lbl_res_ef.text() and "250.00" in vct.lbl_res_ef.text()
    assert "17 u." in vct.lbl_res_yp.text() and "170.00" in vct.lbl_res_yp.text()
    assert "42 u." in vct.lbl_res_tap.text() and "420.00" in vct.lbl_res_tap.text()
    assert "10 (Loc: 1 | Del: 9)" in vct.lbl_res_tk.text()
    assert "33 (Loc: 20 | Del: 13)" in vct.lbl_res_canj.text()
    # Fila TOTAL MES en última fila
    assert vct.table.item(31, 0).text() == "TOTAL MES"
    assert vct.table.item(31, 10).text() == "42"
    assert vct.table.item(31, 11).text() == "10"


def test_boton_enviar_reporte_diario_whatsapp_en_ambos_calendarios():
    _ensure_qapp()
    from views.calendario_view import CalendarioView
    from views.calendario_financiero_view import CalendarioFinancieroView
    from views.dialogs.whatsapp_diario_dialog import WhatsAppDiarioDialog

    v_cal = CalendarioView()
    assert hasattr(v_cal, "btn_enviar_wa_diario")
    assert "WhatsApp" in v_cal.btn_enviar_wa_diario.text()

    v_fin = CalendarioFinancieroView()
    assert hasattr(v_fin, "btn_enviar_wa_diario")
    assert "WhatsApp" in v_fin.btn_enviar_wa_diario.text()

    txt_cal = v_cal._generar_texto_reporte_diario(v_cal.diarios[0].fecha)
    assert "REPORTE DIARIO TICKETS, VALES Y TAPERS" in txt_cal
    assert "TAPERS Y DELIVERY" in txt_cal

    dlg = WhatsAppDiarioDialog(
        titulo="Prueba WA",
        fechas=[(v_cal.diarios[0].fecha, v_cal.diarios[0].fecha)],
        generador_texto=v_cal._generar_texto_reporte_diario,
        fecha_inicial=v_cal.diarios[0].fecha,
    )
    dlg.txt_telefono.setText("51987654321")
    url = dlg.get_whatsapp_url()
    assert url.startswith("https://wa.me/51987654321?text=")
    dlg.copiar_al_portapapeles()
    assert "REPORTE DIARIO TICKETS" in QApplication.clipboard().text()

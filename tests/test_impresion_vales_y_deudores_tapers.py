import os
import sqlite3
import pytest
from PySide6.QtWidgets import QApplication, QTableWidget

from database.connection import DatabaseManager
from database.migrations import run_v2_migrations
from models.policia import Policia
from models.vale_impreso import ValeImpreso, ItemBloqueImpresion, formatear_codigo_blp
from repositories.policia_repository import PoliciaRepository
from repositories.vale_repository import ValeRepository
from repositories.vale_policia_repository import ValePoliciaRepository
from services.cuenta_ticket_service import CuentaTicketService
from services.vale_impreso_service import ValeImpresoService
from services.thermal_printer_service import (
    ThermalPrinterService,
    ThermalPrinterConfig,
    ESC_INIT,
    GS_CUT_PARTIAL_FEED,
    formatear_ticket_texto,
    generar_escpos_ticket,
    resolver_impresora_objetivo,
)


@pytest.fixture
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_impresion_tapers.db"
    monkeypatch.setenv("CONTROL_POLICIAL_DB", str(db_file))
    DatabaseManager._instance = None
    db = DatabaseManager.get_instance()
    yield db
    DatabaseManager._instance = None


def _seed_policias(db: DatabaseManager):
    repo = PoliciaRepository(db)
    p1 = repo.create(Policia(codigo="PNP001", apellidos="PEREZ LOPEZ", nombres="JUAN CARLOS", area="COMISARIA"))
    p2 = repo.create(Policia(codigo="PNP002", apellidos="GOMEZ RUIZ", nombres="MARIA ELENA", area="TRANSITO"))
    return p1, p2


def test_migracion_agrega_vales_impresos_y_cantidad_tapers(tmp_path):
    """Una BD previa a vales_impresos y cantidad_tapers migra conservando deudas previas."""
    from pathlib import Path
    schema_sql = Path("database/schema.sql").read_text(encoding="utf-8")
    # Simula un esquema previo: sin tabla vales_impresos y con tabla policias_cuentas_tickets sin cantidad_tapers
    idx_cut = schema_sql.find("CREATE TABLE IF NOT EXISTS vales_impresos")
    assert idx_cut > 0
    legacy_sql = schema_sql[:idx_cut] + """
    CREATE TABLE IF NOT EXISTS policias_cuentas_tickets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        policia_id INTEGER NOT NULL,
        fecha TEXT NOT NULL,
        tipo_movimiento TEXT NOT NULL CHECK (tipo_movimiento IN ('DEBE', 'PAGO')),
        cantidad_tickets INTEGER NOT NULL CHECK (cantidad_tickets > 0),
        precio_unitario REAL NOT NULL DEFAULT 12.0 CHECK (precio_unitario >= 0),
        monto_total REAL NOT NULL DEFAULT 0.0 CHECK (monto_total >= 0),
        medio_pago TEXT DEFAULT 'EFECTIVO',
        observacion TEXT,
        estado TEXT NOT NULL DEFAULT 'ACTIVO' CHECK (estado IN ('ACTIVO', 'ANULADO')),
        motivo_anulacion TEXT,
        creado_por TEXT DEFAULT 'USUARIO',
        modificado_por TEXT,
        motivo_modificacion TEXT,
        fecha_modificacion TEXT,
        fecha_registro TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    """

    legacy_db = tmp_path / "legacy_before_tapers.db"
    conn = sqlite3.connect(legacy_db)
    conn.row_factory = sqlite3.Row
    conn.executescript(legacy_sql)
    conn.execute("INSERT INTO policias (id, codigo, apellidos, nombres, area) VALUES (1, 'PNP10', 'RUIZ', 'CARLOS', 'PATRULLA')")
    conn.execute(
        "INSERT INTO policias_cuentas_tickets (policia_id, fecha, tipo_movimiento, cantidad_tickets, precio_unitario, monto_total) "
        "VALUES (1, '2026-12-10', 'DEBE', 2, 12.0, 24.0)"
    )
    conn.commit()

    run_v2_migrations(conn)

    # Verifica tabla vales_impresos creada y columna cantidad_tapers agregada
    tbls = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert "vales_impresos" in tbls

    cols = {r[1] for r in conn.execute("PRAGMA table_info(policias_cuentas_tickets)").fetchall()}
    assert "cantidad_tapers" in cols

    # Verifica que se preservó el registro previo
    prev = conn.execute("SELECT cantidad_tickets, cantidad_tapers FROM policias_cuentas_tickets WHERE policia_id=1").fetchone()
    assert prev["cantidad_tickets"] == 2
    assert prev["cantidad_tapers"] == 0

    # Verifica que ahora permite solo taper (cantidad_tickets = 0, cantidad_tapers = 1)
    conn.execute(
        "INSERT INTO policias_cuentas_tickets (policia_id, fecha, tipo_movimiento, cantidad_tickets, cantidad_tapers, precio_unitario, monto_total) "
        "VALUES (1, '2026-12-18', 'DEBE', 0, 1, 0.0, 1.0)"
    )
    conn.commit()
    conn.close()


def test_deudores_tapers_y_pagos_fifo(isolated_db, qapp):
    """La zona de deudores controla tapers pendientes del día y los descuenta al pagar."""
    p1_id, p2_id = _seed_policias(isolated_db)
    svc = CuentaTicketService()

    # p1 debe solo 2 tapers del día (0 tickets)
    ok, msg, _ = svc.registrar_deuda(
        policia_id=p1_id,
        fecha="2026-12-18",
        cantidad_tickets=0,
        cantidad_tapers=2,
        precio_unitario=12.0,
        monto_total=2.0,
        observacion="Llevó 2 tapers al local",
        usuario="caja1",
    )
    assert ok, msg

    # p2 debe 1 ticket + 1 taper
    ok2, msg2, _ = svc.registrar_deuda(
        policia_id=p2_id,
        fecha="2026-12-18",
        cantidad_tickets=1,
        cantidad_tapers=1,
        precio_unitario=12.0,
        monto_total=13.0,
        usuario="caja1",
    )
    assert ok2, msg2

    deudores = svc.get_deudores_activos()
    assert len(deudores) == 2
    d1 = next(d for d in deudores if d.policia_id == p1_id)
    assert d1.saldo_tickets_debe == 0
    assert d1.saldo_tapers_debe == 2
    assert d1.estado == "DEBE"

    d2 = next(d for d in deudores if d.policia_id == p2_id)
    assert d2.saldo_tickets_debe == 1
    assert d2.saldo_tapers_debe == 1

    # Calendario FIFO por fecha muestra tapers pendientes del día 2026-12-18
    pend_map = svc.get_deudas_pendientes_por_fecha("2026-12")
    assert len(pend_map["2026-12-18"]) == 2
    item_p1 = next(x for x in pend_map["2026-12-18"] if x["policia_id"] == p1_id)
    assert item_p1["tickets"] == 0
    assert item_p1["tapers"] == 2

    # p1 paga sus 2 tapers otro día -> sale de deudores activos y del día en calendario
    ok_p, msg_p, _ = svc.registrar_pago(
        policia_id=p1_id,
        fecha="2026-12-19",
        cantidad_tickets=0,
        cantidad_tapers=2,
        monto_total=2.0,
        medio_pago="YAPE",
        usuario="caja1",
    )
    assert ok_p, msg_p

    deudores_despues = svc.get_deudores_activos()
    assert [d.policia_id for d in deudores_despues] == [p2_id]

    pend_despues = svc.get_deudas_pendientes_por_fecha("2026-12")
    assert [x["policia_id"] for x in pend_despues["2026-12-18"]] == [p2_id]

    # Verificar diálogo Solo Taper y Panel Cobranzas en Qt
    from views.dialogs.registrar_deuda_ticket_dialog import RegistrarDeudaTicketDialog
    from views.components.cobranzas_panel import CobranzasPanel

    cta_p2 = next(c for c in svc.get_resumen_cuentas() if c.policia_id == p2_id)
    dlg = RegistrarDeudaTicketDialog(cta_p2, tickets_inicial=0, tapers_inicial=1, precio_taper_defecto=1.5)
    data_dlg = dlg.get_data()
    assert data_dlg["cantidad_tickets"] == 0
    assert data_dlg["cantidad_tapers"] == 1
    assert data_dlg["monto_total"] == 1.5

    panel = CobranzasPanel(cuenta_service=svc)
    panel.cargar_datos()
    assert panel.lbl_kpi_tapers_debe.text() == "1 tapers (1 pol.)"
    assert panel.tbl_policias.columnCount() == 9


def test_escpos_formato_y_corte_individual(monkeypatch):
    """Genera el formato COMANDA desde BLP-000001 con apellidos, corte ESC/POS y 1 job por vale."""
    assert formatear_codigo_blp(1) == "BLP-000001"
    assert formatear_codigo_blp(42) == "BLP-000042"

    v = ValeImpreso(
        codigo="BLP-000001",
        correlativo=1,
        apellidos_impresos="PEREZ LOPEZ",
        atiende="CAJA 1",
        fecha_emision="2026-12-18",
        hora_emision="14:03",
        fecha_valido_hasta="2027-01-17",
    )
    texto = "\n".join(formatear_ticket_texto(v, width_chars=48))
    assert "COMANDA" in texto
    assert "Codigo: BLP-000001" in texto
    assert "Policia: PEREZ LOPEZ" in texto
    assert "Atiende: CAJA 1" in texto
    assert "Fecha: 18-12-26 02:03 p. m." in texto
    assert "1   VALE POLICIAL :" in texto
    assert "VALIDO HASTA EL" in texto
    assert "17/01/27" in texto

    payload = generar_escpos_ticket(v)
    assert payload.startswith(ESC_INIT)
    assert b"BLP-000001" in payload
    assert b"PEREZ LOPEZ" in payload
    assert payload.endswith(GS_CUT_PARTIAL_FEED)

    # Auto-detección de impresora Xprinter simulada
    monkeypatch.setattr(
        "services.thermal_printer_service.listar_impresoras",
        lambda: [
            {"name": "Microsoft Print to PDF", "is_default": True, "is_thermal": False},
            {"name": "Xprinter XP-Q801K 80mm", "is_default": False, "is_thermal": True},
        ],
    )
    nombre_det, es_term, _ = resolver_impresora_objetivo("AUTO")
    assert nombre_det == "Xprinter XP-Q801K 80mm"
    assert es_term is True

    # Envío por bloque debe emitir 1 documento RAW independiente por cada vale (corte individual)
    enviados = []

    def fake_raw(printer_name, raw_bytes, doc_name):
        enviados.append((printer_name, raw_bytes, doc_name))
        return True, "OK"

    svc_imp = ThermalPrinterService(raw_sender=fake_raw)
    lote = [
        ValeImpreso(codigo=formatear_codigo_blp(i), correlativo=i, apellidos_impresos="PEREZ", fecha_emision="2026-12-18", hora_emision="10:00", fecha_valido_hasta="2027-01-17")
        for i in range(1, 6)
    ]
    ok, cnt, _ = svc_imp.imprimir_lote(lote, config=ThermalPrinterConfig(printer_name="AUTO"))
    assert ok is True
    assert cnt == 5
    assert len(enviados) == 5
    assert enviados[0][0] == "Xprinter XP-Q801K 80mm"
    assert "BLP-000001" in enviados[0][2]
    assert "BLP-000005" in enviados[4][2]
    assert all(p[1].endswith(GS_CUT_PARTIAL_FEED) for p in enviados)


def test_bloque_enlaza_calendario_reimprime_y_anula(isolated_db, monkeypatch):
    """Imprimir por bloque genera BLP-000001+, enlaza Vales Entregados, reimprime sin duplicar y revierte al anular."""
    p1_id, p2_id = _seed_policias(isolated_db)
    monkeypatch.setattr(
        "services.thermal_printer_service.listar_impresoras",
        lambda: [{"name": "POS-80 Thermal", "is_default": True, "is_thermal": True}],
    )
    trabajos = []
    printer_svc = ThermalPrinterService(
        raw_sender=lambda p, b, doc: (trabajos.append((p, b, doc)), (True, "OK"))[1]
    )
    svc = ValeImpresoService(db=isolated_db, printer_service=printer_svc)

    items = [
        ItemBloqueImpresion(policia_id=p1_id, policia_codigo="PNP001", apellidos="PEREZ LOPEZ", nombres="JUAN CARLOS", cantidad=3, tickets_por_vale=1),
        ItemBloqueImpresion(policia_id=p2_id, policia_codigo="PNP002", apellidos="GOMEZ RUIZ", nombres="MARIA ELENA", cantidad=2, tickets_por_vale=1),
    ]
    ok, msg, generados = svc.generar_e_imprimir_bloque(
        items=items,
        fecha_emision="2026-12-18",
        hora_emision="14:15",
        fecha_valido_hasta="2027-01-17",
        atiende="CAJA 1",
        local_id="restaurante",
        enlazar_calendario=True,
        usuario="caja1",
    )
    assert ok, msg
    assert [v.codigo for v in generados] == ["BLP-000001", "BLP-000002", "BLP-000003", "BLP-000004", "BLP-000005"]
    assert generados[0].apellidos_impresos == "PEREZ LOPEZ"
    assert generados[3].apellidos_impresos == "GOMEZ RUIZ"
    assert len(trabajos) == 5

    # Enlazado automáticamente a Vales Entregados (Calendario de Tickets)
    vale_repo = ValeRepository(isolated_db)
    vp_repo = ValePoliciaRepository(isolated_db)
    v_dia = vale_repo.get_by_fecha("2026-12-18", "restaurante")
    assert v_dia is not None
    assert v_dia.vales_entregados == 5
    movs_vp = vp_repo.get_all(mes_prefijo="2026-12")
    assert sum(m.cantidad_vales for m in movs_vp) == 5

    # Siguiente correlativo avanza a BLP-000006
    assert svc.get_next_codigo() == "BLP-000006"

    # Reimprimir 2 vales NO duplica correlativos ni suma al calendario
    ok_re, _ = svc.reimprimir_vales([generados[0].id, generados[3].id], usuario="caja1")
    assert ok_re
    assert len(trabajos) == 7
    assert svc.get_next_codigo() == "BLP-000006"
    assert vale_repo.get_by_fecha("2026-12-18", "restaurante").vales_entregados == 5

    # Anular 2 vales del primer efectivo descuenta exactamente 2 de Vales Entregados (queda en 3)
    ok_an, msg_an = svc.anular_vales([generados[0].id, generados[1].id], "Error de digitación", usuario="apu")
    assert ok_an, msg_an
    assert vale_repo.get_by_fecha("2026-12-18", "restaurante").vales_entregados == 3
    historial = svc.get_all()
    anulados = [v for v in historial if v.estado == "ANULADO"]
    assert len(anulados) == 2


def test_impresion_vales_view_y_main_window(isolated_db, qapp):
    """ImpresionValesView simplificada: oculta lista <3 chars, sugiere apellido >=3 chars, botón refrescar, 1 intangible y sin modo/tk/obs."""
    _seed_policias(isolated_db)
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QPushButton
    from services.auth_service import AuthService
    from views.components.smart_input_helper import SmartInputHelper
    from views.impresion_vales_view import ImpresionValesView
    from views.main_window import MainWindow

    SmartInputHelper.install(qapp)
    ok_auth, _, user_caja = AuthService(db=isolated_db).authenticate_pin("caja1", "2526")
    assert ok_auth and user_caja is not None
    AuthService.set_active_user(user_caja, isolated_db)

    view = ImpresionValesView()
    view.show()
    qapp.processEvents()

    try:
        assert view.tbl_policias.editTriggers() == QTableWidget.NoEditTriggers
        assert view.tbl_cola.editTriggers() == QTableWidget.NoEditTriggers
        assert view.tbl_historial.editTriggers() == QTableWidget.NoEditTriggers

        # Elementos eliminados según requerimientos
        assert not hasattr(view, "cmb_driver")
        assert not hasattr(view, "dt_emision")
        assert not hasattr(view, "tm_emision")
        assert not hasattr(view, "spn_tk_por_vale")
        assert not hasattr(view, "txt_obs_lote")
        assert not any(b.text() in ("1", "5", "10", "20") for b in view.findChildren(QPushButton))

        # 1 intangible en Cant. vales (por defecto = 1 y texto real vacío para sobrescribir directo)
        assert view.spn_cant_pol.value() == 1
        assert view.spn_cant_pol.lineEdit().placeholderText() == "1"
        assert view.spn_cant_pol.lineEdit().text() == ""
        QTest.mouseClick(view.spn_cant_pol.lineEdit(), Qt.LeftButton)
        qapp.processEvents()
        QTest.keyClicks(view.spn_cant_pol.lineEdit(), "15")
        qapp.processEvents()
        assert view.spn_cant_pol.value() == 15

        # Lista de policías oculta cuando el buscador está vacío o con < 3 caracteres
        assert view.tbl_policias.isVisible() is False
        view.txt_buscar_pol.setText("PE")
        assert view.tbl_policias.isVisible() is False
        assert "3" in view.lbl_pol_sugerencia.text()

        # Desde 3 caracteres aparece la lista sugiriendo el apellido correspondiente
        view.txt_buscar_pol.setText("PER")
        assert view.tbl_policias.isVisible() is True
        assert view.tbl_policias.rowCount() >= 1
        assert "PEREZ" in view.tbl_policias.item(0, 1).text()
        assert "PEREZ" in view.lbl_pol_sugerencia.text()

        # Vista previa usa fecha/hora actual automática y apellido sugerido
        prev_txt = view.lbl_preview_paper.text()
        assert "BLP-000001" in prev_txt
        assert "PEREZ LOPEZ" in prev_txt
        assert "COMANDA" in prev_txt

        # Agregar a cola colapsa lista y regresa Cant. vales a 1 intangible
        view.btn_agregar_cola.click()
        qapp.processEvents()
        assert view.tbl_cola.rowCount() == 1
        assert view.txt_buscar_pol.text() == ""
        assert view.tbl_policias.isVisible() is False
        assert view.spn_cant_pol.value() == 1
        assert view.spn_cant_pol.lineEdit().text() == ""

        # Refrescar recoge un nuevo policía agregado en Base de Datos PNP
        PoliciaRepository(isolated_db).create(Policia(codigo="PNP003", apellidos="SALAZAR VEGA", nombres="LUIS", area="ESCORT"))
        view.btn_refrescar_pol.click()
        view.txt_buscar_pol.setText("SAL")
        assert view.tbl_policias.isVisible() is True
        assert view.tbl_policias.rowCount() == 1
        assert "SALAZAR VEGA" in view.tbl_policias.item(0, 1).text()

        # Bloqueo Guest
        view.set_readonly_mode(True)
        assert not view.btn_generar_imprimir.isEnabled()
        assert not view.btn_solo_guardar.isEnabled()

        view.set_readonly_mode(False)
        assert view.btn_generar_imprimir.isEnabled()
    finally:
        view.close()
        AuthService.reset_session()

    win = MainWindow()
    assert 18 in win.nav_buttons
    win.close()


def test_todos_calendarios_registro_inician_en_fecha_actual(isolated_db, qapp, monkeypatch):
    """Compras, gastos, pagos al personal, deudas, pagos y vales inician por defecto en la fecha actual."""
    from PySide6.QtCore import QDate
    from PySide6.QtWidgets import QDateEdit, QDialog
    from models.cuenta_ticket import ResumenCuentaPolicia
    from services.auth_service import AuthService
    from views.dialogs.compra_dialog import CompraSimpleDialog
    from views.dialogs.vale_policia_dialog import ValePoliciaDialog
    from views.dialogs.registrar_deuda_ticket_dialog import RegistrarDeudaTicketDialog
    from views.dialogs.registrar_pago_cuenta_dialog import RegistrarPagoCuentaDialog
    from views.egresos_view import EgresosView

    ok_auth, _, user_caja = AuthService(db=isolated_db).authenticate_pin("caja1", "2526")
    assert ok_auth and user_caja is not None
    AuthService.set_active_user(user_caja, isolated_db)

    try:
        hoy = QDate.currentDate()

        # 1. Compra nueva (incluso si Egresos estuviera viendo otro período) inicia en HOY
        dlg_c = CompraSimpleDialog(anio=2025, mes=1)
        assert dlg_c.dt_fecha.date() == hoy
        dlg_c.close()

        # 2. Gasto y Pago Personal nuevos en EgresosView inician en HOY (no día 1)
        ev = EgresosView()
        ev.current_year = 2025
        ev.current_month = 1
        captured_dates = []

        def fake_exec(dlg_self):
            for dt_w in dlg_self.findChildren(QDateEdit):
                captured_dates.append(dt_w.date())
            return QDialog.Rejected

        monkeypatch.setattr(QDialog, "exec", fake_exec)
        ev._add_gasto()
        ev._add_personal()
        assert len(captured_dates) == 2
        assert all(d == hoy for d in captured_dates)
        ev.close()

        # 3. Vales, Deudas y Pagos nuevos inician en HOY
        dlg_vp = ValePoliciaDialog(policias=[])
        assert dlg_vp.dt_fecha.date() == hoy
        dlg_vp.close()

        dummy_cta = ResumenCuentaPolicia(policia_id=1, codigo="PNP1", apellidos="PEREZ", nombres="JUAN", area="COMISARIA")
        dlg_d = RegistrarDeudaTicketDialog(dummy_cta)
        assert dlg_d.dt_fecha.date() == hoy
        dlg_d.close()

        dlg_p = RegistrarPagoCuentaDialog(dummy_cta)
        assert dlg_p.dt_fecha.date() == hoy
        dlg_p.close()
    finally:
        AuthService.reset_session()


def test_virtual_printer_usa_gdi_y_driver_raw_usa_fallback_gdi():
    """Si la impresora es virtual PDF/XPS usa GDI por ticket; si driver rechaza RAW (1804) cae limpio a GDI."""
    lote = [
        ValeImpreso(codigo="BLP-000001", correlativo=1, apellidos_impresos="PEREZ", fecha_emision="2026-12-19", hora_emision="09:00", fecha_valido_hasta="2027-01-18"),
        ValeImpreso(codigo="BLP-000002", correlativo=2, apellidos_impresos="PEREZ", fecha_emision="2026-12-19", hora_emision="09:00", fecha_valido_hasta="2027-01-18"),
    ]
    raw_calls = []
    gdi_calls = []
    svc_virtual = ThermalPrinterService(
        raw_sender=lambda p, b, d: (raw_calls.append((p, d)), (True, "OK"))[1],
        gdi_sender=lambda p, v, w, mm: (gdi_calls.append((p, v.codigo)), (True, "GDI OK"))[1],
    )
    ok_v, cnt_v, _ = svc_virtual.imprimir_lote(lote, config=ThermalPrinterConfig(printer_name="Microsoft Print to PDF"))
    assert ok_v and cnt_v == 2
    assert len(raw_calls) == 0
    assert [c[1] for c in gdi_calls] == ["BLP-000001", "BLP-000002"]

    gdi_fb = []
    svc_fb = ThermalPrinterService(
        raw_sender=lambda p, b, d: (False, "Error datatype Win32: 1804"),
        gdi_sender=lambda p, v, w, mm: (gdi_fb.append((p, v.codigo)), (True, "GDI FB"))[1],
    )
    ok_f, cnt_f, _ = svc_fb.imprimir_lote(lote, config=ThermalPrinterConfig(printer_name="Xprinter XP-80T"))
    assert ok_f and cnt_f == 2
    assert [c[1] for c in gdi_fb] == ["BLP-000001", "BLP-000002"]


def test_render_impresion_negro_solido_y_sin_recorte_superior(qapp):
    """Render térmico dibuja en negro sólido #000000, respeta fuente/tamaño/negrita y evita recorte en borde superior."""
    from PySide6.QtGui import QColor, QImage, QPainter
    from services.thermal_printer_service import renderizar_ticket_en_painter, medir_altura_ticket_px

    v = ValeImpreso(
        codigo="BLP-000001",
        correlativo=1,
        apellidos_impresos="PEREZ LOPEZ",
        atiende="CAJA 1",
        fecha_emision="2026-12-20",
        hora_emision="10:15",
        fecha_valido_hasta="2027-01-19",
    )

    cfg_11 = ThermalPrinterConfig(font_family="Arial", font_size=11, font_bold=True)
    cfg_16 = ThermalPrinterConfig(font_family="Times New Roman", font_size=16, font_bold=False)
    h11 = medir_altura_ticket_px(270.0, v, config=cfg_11)
    h16 = medir_altura_ticket_px(270.0, v, config=cfg_16)
    assert h16 > h11

    img = QImage(576, 650, QImage.Format.Format_ARGB32)
    img.fill(QColor(255, 255, 255))
    img.setDotsPerMeterX(int(203 / 0.0254))
    img.setDotsPerMeterY(int(203 / 0.0254))
    p = QPainter(img)
    try:
        drawn_h = renderizar_ticket_en_painter(
            p, printable_width_px=520.0, vale=v, config=cfg_11, origin_x=28.0, origin_y=45.0, for_printer=True
        )
    finally:
        p.end()

    assert drawn_h > 100
    # Margen superior libre (y < 40 debe seguir blanco sin cortar "COMANDA")
    has_top_black = any(img.pixelColor(x, y).red() < 200 for y in range(0, 40) for x in range(0, 576, 4))
    assert has_top_black is False
    # COMANDA al costado (LEFT por defecto): mitad derecha de la primera línea (y 45..70, x 320..540) libre para el sello
    has_stamp_space_ink = any(img.pixelColor(x, y).red() < 200 for y in range(45, 72, 2) for x in range(320, 540, 4))
    assert has_stamp_space_ink is False
    has_left_comanda_ink = any(img.pixelColor(x, y).red() == 0 for y in range(45, 82, 2) for x in range(28, 220, 2))
    assert has_left_comanda_ink is True
    # En zona impresa deben existir píxeles negro puro (0, 0, 0), sin texto lavado gris claro
    black_pixels = sum(
        1 for y in range(45, min(640, int(drawn_h + 45)), 2) for x in range(28, 540, 2)
        if img.pixelColor(x, y).red() == 0 and img.pixelColor(x, y).green() == 0 and img.pixelColor(x, y).blue() == 0
    )
    assert black_pixels > 50


def test_tipografia_configurable_vista_previa_wysiwyg(isolated_db, qapp):
    """Permite editar plantilla del ticket, COMANDA al costado, margen superior reducido, fuente, tamaño y negrita."""
    _seed_policias(isolated_db)
    from services.auth_service import AuthService
    from services.thermal_printer_service import DRIVER_WINDOWS_GDI, DEFAULT_TICKET_TEMPLATE
    from views.impresion_vales_view import ImpresionValesView

    ok_auth, _, user_caja = AuthService(db=isolated_db).authenticate_pin("caja1", "2526")
    assert ok_auth and user_caja is not None
    AuthService.set_active_user(user_caja, isolated_db)

    try:
        v1 = ImpresionValesView()
        fuentes_ui = [v1.cmb_font_family.itemText(i) for i in range(v1.cmb_font_family.count())]
        assert "Arial" in fuentes_ui
        assert "Times New Roman" in fuentes_ui
        assert v1.cmb_font_family.currentData() == "Arial"
        assert v1.spn_font_size.value() == 11
        assert v1.chk_font_bold.isChecked() is True
        assert v1.cmb_title_align.currentData() == "LEFT"
        assert v1.spn_margin_top.value() == 2.0
        h_inicial = v1.lbl_preview_paper.height()

        # Cambiar a Times New Roman 16pt sin negrita, COMANDA centrado, margen 5.0 y texto editado
        idx_tnr = v1.cmb_font_family.findData("Times New Roman")
        assert idx_tnr >= 0
        v1.cmb_font_family.setCurrentIndex(idx_tnr)
        v1.spn_font_size.setValue(16)
        v1.chk_font_bold.setChecked(False)
        v1.cmb_title_align.setCurrentIndex(v1.cmb_title_align.findData("CENTER"))
        v1.spn_margin_top.setValue(5.0)
        v1.txt_plantilla.setPlainText("COMANDA SELLO\nCodigo: {CODIGO}\nPolicia: {POLICIA}\nSELLO AQUI\n{SEPARADOR}")
        qapp.processEvents()

        cfg = v1._build_printer_config()
        assert cfg.font_family == "Times New Roman"
        assert cfg.font_size == 16
        assert cfg.font_bold is False
        assert cfg.title_align == "CENTER"
        assert cfg.margin_top_mm == 5.0
        assert "SELLO AQUI" in cfg.template_text
        assert "COMANDA SELLO" in v1.lbl_preview_paper.text()
        assert "SELLO AQUI" in v1.lbl_preview_paper.text()
        assert cfg.driver_mode == DRIVER_WINDOWS_GDI
        assert v1.lbl_preview_paper.height() > 0 and h_inicial > 0
        v1.close()

        # Reabrir vista confirma persistencia completa en SQLite
        v2 = ImpresionValesView()
        assert v2.cmb_font_family.currentData() == "Times New Roman"
        assert v2.spn_font_size.value() == 16
        assert v2.chk_font_bold.isChecked() is False
        assert v2.cmb_title_align.currentData() == "CENTER"
        assert v2.spn_margin_top.value() == 5.0
        assert "SELLO AQUI" in v2.txt_plantilla.toPlainText()

        # Botón Modelo restaura Arial 11pt Negrita, COMANDA LEFT, margen 2.0 mm y plantilla base
        v2.btn_reset_estilo.click()
        assert v2.cmb_font_family.currentData() == "Arial"
        assert v2.spn_font_size.value() == 11
        assert v2.chk_font_bold.isChecked() is True
        assert v2.cmb_title_align.currentData() == "LEFT"
        assert v2.spn_margin_top.value() == 2.0
        assert v2.txt_plantilla.toPlainText().strip() == DEFAULT_TICKET_TEMPLATE.strip()
        v2.close()
    finally:
        AuthService.reset_session()


def test_migracion_sin_nombre_permite_policia_null_preservando_existentes(tmp_path):
    """Migra BD previa con policia_id NOT NULL en vales_policias/vales_impresos habilitando registros Sin Nombre."""
    from pathlib import Path
    schema_sql = Path("database/schema.sql").read_text(encoding="utf-8")
    idx_vp = schema_sql.find("CREATE TABLE IF NOT EXISTS vales_policias")
    idx_after_vi = schema_sql.find("CREATE TABLE IF NOT EXISTS policias_cuentas_tickets")
    assert idx_vp > 0 and idx_after_vi > idx_vp
    legacy_sql = schema_sql[:idx_vp] + """
    CREATE TABLE IF NOT EXISTS vales_policias (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        policia_id INTEGER NOT NULL,
        fecha TEXT NOT NULL,
        cantidad_vales INTEGER NOT NULL CHECK (cantidad_vales > 0),
        tickets_equivalentes INTEGER NOT NULL DEFAULT 1,
        observacion TEXT,
        fecha_registro TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        local_id TEXT NOT NULL DEFAULT 'restaurante',
        FOREIGN KEY (policia_id) REFERENCES policias(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS vales_impresos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        codigo TEXT NOT NULL UNIQUE,
        correlativo INTEGER NOT NULL UNIQUE,
        lote_id TEXT NOT NULL,
        policia_id INTEGER NOT NULL,
        apellidos_impresos TEXT NOT NULL,
        atiende TEXT NOT NULL DEFAULT 'CAJA 1',
        fecha_emision TEXT NOT NULL,
        hora_emision TEXT NOT NULL,
        fecha_valido_hasta TEXT NOT NULL,
        local_id TEXT NOT NULL DEFAULT 'restaurante',
        vale_policia_id INTEGER,
        estado TEXT NOT NULL DEFAULT 'EMITIDO' CHECK (estado IN ('EMITIDO', 'ANULADO')),
        impresora TEXT,
        observacion TEXT,
        creado_por TEXT DEFAULT 'USUARIO',
        motivo_anulacion TEXT,
        fecha_registro TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    """ + schema_sql[idx_after_vi:]

    db_file = tmp_path / "legacy_notnull_vales.db"
    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    conn.executescript(legacy_sql)
    conn.execute("INSERT INTO policias (id, codigo, apellidos, nombres, area) VALUES (1, 'PNP10', 'QUISPE', 'MARCO', 'COMISARIA')")
    conn.execute(
        "INSERT INTO vales_policias (id, policia_id, fecha, cantidad_vales, tickets_equivalentes, observacion, local_id) "
        "VALUES (1, 1, '2026-12-20', 2, 2, 'Entrega previa', 'restaurante')"
    )
    conn.execute(
        "INSERT INTO vales_impresos (id, codigo, correlativo, lote_id, policia_id, apellidos_impresos, fecha_emision, hora_emision, fecha_valido_hasta, local_id, vale_policia_id) "
        "VALUES (1, 'BLP-000001', 1, 'LOTE-001', 1, 'QUISPE', '2026-12-20', '12:00', '2027-01-19', 'restaurante', 1)"
    )
    conn.commit()

    run_v2_migrations(conn)

    vp_cols = {r[1]: r for r in conn.execute("PRAGMA table_info(vales_policias)").fetchall()}
    vi_cols = {r[1]: r for r in conn.execute("PRAGMA table_info(vales_impresos)").fetchall()}
    assert vp_cols["policia_id"]["notnull"] == 0
    assert vi_cols["policia_id"]["notnull"] == 0
    assert "sin_nombre" in vi_cols

    # Registros previos intactos + nuevo registro sin nombre permitido con policia_id NULL
    row_prev = conn.execute("SELECT codigo, apellidos_impresos, sin_nombre FROM vales_impresos WHERE id=1").fetchone()
    assert row_prev["codigo"] == "BLP-000001"
    assert row_prev["apellidos_impresos"] == "QUISPE"
    assert row_prev["sin_nombre"] == 0

    conn.execute(
        "INSERT INTO vales_policias (policia_id, fecha, cantidad_vales, tickets_equivalentes, observacion, local_id) "
        "VALUES (NULL, '2026-12-21', 478, 478, 'Sin nombre', 'restaurante')"
    )
    conn.execute(
        "INSERT INTO vales_impresos (codigo, correlativo, lote_id, policia_id, sin_nombre, apellidos_impresos, fecha_emision, hora_emision, fecha_valido_hasta, local_id) "
        "VALUES ('BLP-000002', 2, 'LOTE-002', NULL, 1, '', '2026-12-21', '13:00', '2027-01-20', 'restaurante')"
    )
    conn.commit()
    conn.close()


def test_impresion_vales_sin_nombre_enlace_ticket_policial_y_calendario(isolated_db, qapp, monkeypatch):
    """Imprimir SIN NOMBRE omite la línea Policia: en papel, guarda BLP- y enlaza 478 vales a Ticket Policial/Calendario."""
    from datetime import datetime
    from PySide6.QtWidgets import QMessageBox
    from services.auth_service import AuthService
    from services.vale_service import ValeService
    from views.impresion_vales_view import ImpresionValesView
    from views.vales_view import ValesView
    from views.components.toast import ToastManager

    _seed_policias(isolated_db)
    ok_auth, _, user_caja = AuthService(db=isolated_db).authenticate_pin("caja1", "2526")
    assert ok_auth and user_caja is not None
    AuthService.set_active_user(user_caja, isolated_db)

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.Ok)
    monkeypatch.setattr(ToastManager, "show_success", lambda *a, **k: None)

    view = ImpresionValesView()
    try:
        assert view.spn_cant_pol.maximum() == 2000
        view.chk_sin_nombre.setChecked(True)
        qapp.processEvents()

        assert view.txt_buscar_pol.isEnabled() is False
        assert view.btn_refrescar_pol.isEnabled() is False

        # La vista previa omite completamente la línea "Policia:" tal cual el vale original
        preview_txt = view.lbl_preview_paper.text()
        assert "COMANDA" in preview_txt
        assert "BLP-000001" in preview_txt
        assert "Policia:" not in preview_txt

        # Emitir 478 vales SIN NOMBRE en cola (como en el calendario de la foto)
        view.spn_cant_pol.setValue(478)
        view.btn_agregar_cola.click()
        qapp.processEvents()

        assert view.tbl_cola.rowCount() == 1
        assert "SIN NOMBRE" in view.tbl_cola.item(0, 1).text()
        assert view.tbl_cola.item(0, 2).text() == "478"

        view.btn_solo_guardar.click()
        qapp.processEvents()

        # Verificar 478 BLP- persistidos con policia_id=NULL y sin_nombre=True
        emitidos = view.vale_impreso_service.get_all(limit=600)
        assert len(emitidos) == 478
        assert all(v.policia_id is None and v.sin_nombre for v in emitidos)
        assert all("Policia:" not in view.printer_service.preview_texto(v) for v in (emitidos[0], emitidos[-1]))

        # Verificar historial visual muestra SIN NOMBRE y código "—"
        assert view.tbl_historial.rowCount() == 478
        assert "SIN NOMBRE" in view.tbl_historial.item(0, 2).text()
        assert view.tbl_historial.item(0, 3).text() == "—"

        # Verificar registro persistente en vales_policias y vales (Calendario de Tickets)
        hoy_str = datetime.now().strftime("%Y-%m-%d")
        vales_dia = ValeRepository(isolated_db).get_by_fecha(hoy_str, "restaurante")
        assert vales_dia is not None
        assert vales_dia.vales_entregados == 478

        vp_list = ValePoliciaRepository(isolated_db).get_all(mes_prefijo=hoy_str[:7])
        assert len(vp_list) == 1
        assert vp_list[0].policia_id is None
        assert vp_list[0].cantidad_vales == 478
        assert "SIN NOMBRE" in vp_list[0].policia_nombre_completo

        # ValesView / ValeService también muestran los 478 vales Sin Nombre
        vs = ValeService()
        busq_vp = vs.get_vales_policias(busqueda="SIN NOMBRE")
        assert len(busq_vp) == 1 and busq_vp[0].cantidad_vales == 478

        vv = ValesView()
        vv.cargar_datos()
        tablas_vv = vv.findChildren(QTableWidget)
        assert any(
            "SIN NOMBRE" in (tbl.item(r, c).text() if tbl.item(r, c) else "")
            for tbl in tablas_vv
            for r in range(tbl.rowCount())
            for c in range(tbl.columnCount())
        )
        vv.close()
        vv.deleteLater()

        # Bloqueo Guest deshabilita botones de emisión
        view.set_readonly_mode(True)
        assert not view.btn_agregar_cola.isEnabled()
        assert not view.btn_imprimir_directo.isEnabled()
        assert not view.btn_solo_guardar.isEnabled()
        assert not view.btn_generar_imprimir.isEnabled()
    finally:
        view.close()
        view.deleteLater()
        AuthService.reset_session()


def test_cobranza_solo_tickets_compensacion_fifo_sin_efectivo(isolated_db, qapp):
    """RegistrarPagoCuentaDialog solo opera con TICKETS y compensa deuda anterior FIFO sin Efectivo/Yape."""
    from views.dialogs.registrar_pago_cuenta_dialog import RegistrarPagoCuentaDialog

    p1_id, _ = _seed_policias(isolated_db)
    svc = CuentaTicketService(policia_repo=PoliciaRepository(isolated_db))

    ok_d, msg_d, _ = svc.registrar_deuda(
        policia_id=p1_id,
        fecha="2026-12-10",
        cantidad_tickets=3,
        cantidad_tapers=2,
        precio_unitario=12.0,
        monto_total=38.0,
        observacion="Debe 3 tk y 2 tapers",
        usuario="caja1",
    )
    assert ok_d, msg_d

    res = svc.get_resumen_policia_individual(p1_id)
    dlg = RegistrarPagoCuentaDialog(res)
    try:
        assert dlg.cmb_medio.isHidden() is True
        assert dlg.spn_total.isHidden() is True
        medios = [dlg.cmb_medio.itemText(i).upper() for i in range(dlg.cmb_medio.count())]
        for forbidden in ("EFECTIVO", "YAPE", "PLIN", "TRANSFERENCIA"):
            assert forbidden not in " ".join(medios)
        assert hasattr(dlg, "lbl_compensacion")

        dlg.spn_tickets.setValue(2)
        dlg.spn_tapers.setValue(1)
        data = dlg.get_data()
        assert data["medio_pago"] == "TICKETS"
        assert data["cantidad_tickets"] == 2
        assert data["cantidad_tapers"] == 1
        assert "compensa" in dlg.lbl_compensacion.text().lower() or "saldo" in dlg.lbl_compensacion.text().lower()

        ok_p, msg_p, _ = svc.registrar_pago(
            policia_id=p1_id,
            fecha="2026-12-20",
            cantidad_tickets=data["cantidad_tickets"],
            cantidad_tapers=data["cantidad_tapers"],
            monto_total=data["monto_total"],
            medio_pago=data["medio_pago"],
            usuario="caja1",
        )
        assert ok_p, msg_p

        res_after = svc.get_resumen_policia_individual(p1_id)
        assert res_after.saldo_tickets_debe == 1
        assert res_after.saldo_tapers_debe == 1
    finally:
        dlg.close()
        dlg.deleteLater()


def test_cobrar_deudores_dialog_lista_y_bloqueo_calendario(isolated_db, qapp):
    """CobrarDeudoresDialog lista deudores, señala Ticket y/o Taper por efectivo y compensa solo con TICKETS."""
    from datetime import datetime
    from models.ticket import TicketDiario
    from models.local import LOCAL_RESTAURANTE
    from services.auth_service import AuthService
    from views.dialogs.cobrar_deudores_dialog import CobrarDeudoresDialog
    from views.dialogs.dia_ticket_dialog import DiaTicketDialog
    from views.calendario_view import CalendarioView

    p1_id, p2_id = _seed_policias(isolated_db)
    svc = CuentaTicketService(policia_repo=PoliciaRepository(isolated_db))

    ok1, _, _ = svc.registrar_deuda(
        policia_id=p1_id, fecha="2026-12-15", cantidad_tickets=2, cantidad_tapers=0,
        precio_unitario=12.0, monto_total=24.0, usuario="caja1",
    )
    ok2, _, _ = svc.registrar_deuda(
        policia_id=p2_id, fecha="2026-12-16", cantidad_tickets=1, cantidad_tapers=3,
        precio_unitario=12.0, monto_total=15.0, usuario="caja1",
    )
    assert ok1 and ok2

    ok_auth, _, user_caja = AuthService(db=isolated_db).authenticate_pin("caja1", "2526")
    assert ok_auth and user_caja is not None
    AuthService.set_active_user(user_caja, isolated_db)

    dlg = CobrarDeudoresDialog(cuenta_service=svc)
    try:
        assert dlg.tbl_deudores.editTriggers() == QTableWidget.NoEditTriggers
        assert dlg.tbl_deudores.rowCount() == 2

        # Marcar ambos deudores con sus Tickets y Tapers respectivos y confirmar
        for ctx in dlg._row_widgets:
            ctx["chk_cob"].setChecked(True)
        qapp.processEvents()

        dlg.btn_confirmar.click()
        assert dlg.pagos_registrados == 2

        # Todos los pagos deben quedar registrados exclusivamente con medio_pago = 'TICKETS'
        pagos_rows = isolated_db.execute_query(
            "SELECT policia_id, cantidad_tickets, cantidad_tapers, medio_pago "
            "FROM policias_cuentas_tickets WHERE tipo_movimiento='PAGO' AND estado='ACTIVO'"
        )
        assert len(pagos_rows) == 2
        assert all(r["medio_pago"] == "TICKETS" for r in pagos_rows)
        assert svc.get_deudores_activos() == []
    finally:
        dlg.close()
        dlg.deleteLater()

    # Verificar botones "Cobrar Deudas" en CalendarioView y DiaTicketDialog respetando modo Guest/Activo
    hoy = datetime.now()
    f_str = f"{hoy.year:04d}-{hoy.month:02d}-15"
    td = TicketDiario(
        fecha=f_str, local_id=LOCAL_RESTAURANTE, anio=hoy.year, mes=hoy.month,
        dia=15, dia_semana="Martes", para_unidad=1, local=1, total_policias=2, vales_policiales=0,
    )

    cal = CalendarioView()
    cal.set_readonly_mode(True)
    assert not cal.btn_cobrar_deudas.isEnabled()
    cal.set_readonly_mode(False)
    assert cal.btn_cobrar_deudas.isEnabled()
    cal.close()
    cal.deleteLater()

    dlg_td_user = DiaTicketDialog(td, readonly=False)
    assert dlg_td_user.btn_cobrar_deudas.isEnabled() is True
    assert hasattr(dlg_td_user, "cobranza_registrada")
    dlg_td_user.close()
    dlg_td_user.deleteLater()

    AuthService.reset_session()
    dlg_td_guest = DiaTicketDialog(td, readonly=True)
    assert dlg_td_guest.btn_cobrar_deudas.isEnabled() is False
    dlg_td_guest.close()
    dlg_td_guest.deleteLater()


def test_cobranza_impresion_por_fecha_refrescar_y_solo_deudores(isolated_db, qapp):
    """
    La pestaña Cobranzas de ImpresionValesView:
    - Filtra por fecha específica o todas las fechas pendientes, mostrando nombres, tickets y tapers.
    - Permite editar fuente, tamaño, negrita, toggles y plantilla con preview 80mm persistente.
    - Con Refrescar elimina de inmediato a quien pagó e imprime únicamente a los deudores activos.
    """
    from PySide6.QtCore import QDate
    from repositories.configuracion_repository import ConfiguracionRepository
    from services.auth_service import AuthService
    from services.thermal_printer_service import CobranzaPrintData, DRIVER_RAW_ESCPOS, formatear_cobranza_texto
    from views.impresion_vales_view import ImpresionValesView, CFG_COBRANZA_FONT_FAMILY

    p1_id, p2_id = _seed_policias(isolated_db)
    svc = CuentaTicketService(policia_repo=PoliciaRepository(isolated_db))

    ok1, _, _ = svc.registrar_deuda(
        policia_id=p1_id, fecha="2026-12-10", cantidad_tickets=2, cantidad_tapers=1, usuario="caja1",
    )
    ok2, _, _ = svc.registrar_deuda(
        policia_id=p2_id, fecha="2026-12-11", cantidad_tickets=3, cantidad_tapers=0, usuario="caja1",
    )
    assert ok1 and ok2

    ok_auth, _, user_caja = AuthService(db=isolated_db).authenticate_pin("caja1", "2526")
    assert ok_auth and user_caja is not None
    AuthService.set_active_user(user_caja, isolated_db)

    view = ImpresionValesView()
    try:
        view.tabs.setCurrentWidget(view.tab_cobranzas)
        assert view.tbl_cob_deudores.editTriggers() == QTableWidget.NoEditTriggers

        # 1) Modo fecha específica -> 2026-12-10 solo PEREZ LOPEZ (2 tk, 1 tap)
        idx_f = view.cmb_cob_modo.findData("FECHA")
        assert idx_f >= 0
        view.cmb_cob_modo.setCurrentIndex(idx_f)
        view.dt_cob_fecha.setDate(QDate(2026, 12, 10))
        qapp.processEvents()

        assert view.tbl_cob_deudores.rowCount() == 1
        assert "PEREZ LOPEZ" in view.tbl_cob_deudores.item(0, 2).text()
        assert view.tbl_cob_deudores.item(0, 3).text() == "2"
        assert view.tbl_cob_deudores.item(0, 4).text() == "1"
        assert "PEREZ LOPEZ" in view.lbl_cob_preview_paper.text()
        assert "GOMEZ RUIZ" not in view.lbl_cob_preview_paper.text()

        # 2) Todas las fechas pendientes -> ambos deudores en tabla y preview
        idx_t = view.cmb_cob_modo.findData("TODAS")
        assert idx_t >= 0
        view.cmb_cob_modo.setCurrentIndex(idx_t)
        qapp.processEvents()

        assert view.tbl_cob_deudores.rowCount() == 2
        prev_txt = view.lbl_cob_preview_paper.text()
        assert "PEREZ LOPEZ" in prev_txt
        assert "GOMEZ RUIZ" in prev_txt
        assert "1 tap" in prev_txt

        # 3) Configurar fuente, tamaño, plantilla y verificar preview + persistencia
        idx_times = view.cmb_cob_font_family.findData("Times New Roman")
        assert idx_times >= 0
        view.cmb_cob_font_family.setCurrentIndex(idx_times)
        view.spn_cob_font_size.setValue(12)
        view.txt_cob_plantilla.setPlainText(
            "COBRANZA PERSONALIZADA\n{FILTRO_FECHA}\n{LISTA_DEUDORES}\nTK:{TOTAL_TICKETS} TAP:{TOTAL_TAPERS}"
        )
        qapp.processEvents()

        assert "COBRANZA PERSONALIZADA" in view.lbl_cob_preview_paper.text()
        assert ConfiguracionRepository(isolated_db).get_valor(CFG_COBRANZA_FONT_FAMILY) == "Times New Roman"

        # 4) Pagar p1 y presionar Refrescar -> solo queda p2 (GOMEZ RUIZ)
        ok_p, _, _ = svc.registrar_pago(p1_id, "2026-12-11", cantidad_tickets=2, cantidad_tapers=1, monto_total=0.0, usuario="caja1")
        assert ok_p
        view.btn_cob_refrescar.click()
        qapp.processEvents()

        assert view.tbl_cob_deudores.rowCount() == 1
        assert "GOMEZ RUIZ" in view.tbl_cob_deudores.item(0, 2).text()
        assert "PEREZ LOPEZ" not in view.lbl_cob_preview_paper.text()

        # 5) Imprimir lista -> envía solo deudores activos (GOMEZ RUIZ) y omite a quien pagó
        printed_payloads = []
        fake_sender = lambda pname, payload, doc_title: printed_payloads.append((pname, payload, doc_title)) or (True, "OK")
        test_srv = ThermalPrinterService(raw_sender=fake_sender)
        data_print = view._build_cobranza_print_data()
        cfg_raw = ThermalPrinterConfig(printer_name="Generic / Text Only", driver_mode=DRIVER_RAW_ESCPOS, template_text=view.txt_cob_plantilla.toPlainText())
        ok_imp, msg_imp = test_srv.imprimir_cobranza(data_print, config=cfg_raw)
        assert ok_imp, msg_imp
        assert len(printed_payloads) == 1
        decoded = printed_payloads[0][1].decode("cp850", errors="replace")
        assert "GOMEZ RUIZ" in decoded
        assert "PEREZ LOPEZ" not in decoded

        # 6) Si todos pagan, Refrescar deja 0 y no imprime nada
        ok_p2, _, _ = svc.registrar_pago(p2_id, "2026-12-11", cantidad_tickets=3, cantidad_tapers=0, usuario="caja1")
        assert ok_p2
        view.btn_cob_refrescar.click()
        assert view.tbl_cob_deudores.rowCount() == 0
        ok_empty, _ = test_srv.imprimir_cobranza(view._build_cobranza_print_data(), config=cfg_raw)
        assert ok_empty is False

        # 7) Verificar bloqueo en modo Invitado (readonly)
        view.set_readonly_mode(True)
        assert not view.btn_cob_imprimir.isEnabled()
        assert not view.btn_cob_cobrar.isEnabled()
    finally:
        view.close()
        view.deleteLater()

    # Verificar también generación directa de líneas cobranza
    lineas_c = formatear_cobranza_texto(
        CobranzaPrintData(
            sede="LA PROVINCIAL RESTAURANTE",
            filtro_fecha_label="Fecha: 10/12/2026",
            items=[{"fecha": "2026-12-10", "policia_id": 1, "nombre": "PEREZ LOPEZ", "tickets": 2, "tapers": 1}],
        )
    )
    txt_c = "\n".join(lineas_c)
    assert "PEREZ LOPEZ" in txt_c and "2 tk" in txt_c and "1 tap" in txt_c


def test_historial_deudores_activos_y_deuda_sin_afectar_caja(isolated_db, qapp):
    """
    - RegistrarDeudaTicketDialog oculta montos S/ y solo trabaja con Tickets y Tapers.
    - CuentaTicketService fuerza medio_pago='TICKETS' incluso si recibe otro parámetro heredado.
    - ConciliacionService mantiene cobros_tickets_efectivo == 0.0 y cobros_tickets_yape == 0.0.
    - HistorialCobranzasDialog muestra 'Quiénes Deben Ahora' y actualiza al instante tras pagar.
    """
    from services.auth_service import AuthService
    from services.conciliacion_service import ConciliacionService
    from views.dialogs.registrar_deuda_ticket_dialog import RegistrarDeudaTicketDialog
    from views.dialogs.historial_cobranzas_dialog import HistorialCobranzasDialog

    p1_id, p2_id = _seed_policias(isolated_db)
    svc = CuentaTicketService(policia_repo=PoliciaRepository(isolated_db))

    ok1, _, _ = svc.registrar_deuda(p1_id, "2026-12-14", cantidad_tickets=2, cantidad_tapers=1, usuario="caja1")
    ok2, _, _ = svc.registrar_deuda(p2_id, "2026-12-14", cantidad_tickets=1, cantidad_tapers=0, usuario="caja1")
    assert ok1 and ok2

    res_p1 = svc.get_resumen_policia_individual(p1_id)
    dlg_debe = RegistrarDeudaTicketDialog(res_p1, precio_defecto=12.0, precio_taper_defecto=1.0)
    try:
        from PySide6.QtWidgets import QLabel
        assert dlg_debe.spn_precio.isHidden()
        assert dlg_debe.spn_total.isHidden()
        vis_txts = [lb.text() for lb in dlg_debe.findChildren(QLabel) if not lb.isHidden()]
        joined_txts = "\n".join(vis_txts)
        assert "S/" not in joined_txts
        assert "afecta" in joined_txts.lower()
    finally:
        dlg_debe.close()
        dlg_debe.deleteLater()

    # Incluso intentando pasar medio_pago='EFECTIVO' o 'YAPE', el sistema fuerza 'TICKETS' y caja queda intacta
    ok_p, _, mov_id = svc.registrar_pago(
        p1_id, "2026-12-15", cantidad_tickets=2, cantidad_tapers=1, monto_total=25.0, medio_pago="YAPE", usuario="caja1"
    )
    assert ok_p and mov_id is not None
    mov = svc.repo.get_by_id(mov_id)
    assert mov.medio_pago == "TICKETS"

    conc = ConciliacionService(db=isolated_db).get_conciliacion_mensual(2026, 12, local_id="restaurante")
    assert conc["resumen_medios"]["cobros_tickets_efectivo"] == 0.0
    assert conc["resumen_medios"]["cobros_tickets_yape"] == 0.0
    assert conc["resumen_medios"]["ingresos_efectivo_total"] == 0.0
    assert conc["resumen_medios"]["ingresos_yape_total"] == 0.0

    # Historial en modo 'DEUDORES_ACTIVOS' muestra solo a p2 y se actualiza al instante al pagar
    AuthService.reset_session()
    dlg_hist = HistorialCobranzasDialog(cuenta_service=svc, filtro_inicial="DEUDORES_ACTIVOS")
    try:
        assert dlg_hist.table.rowCount() == 1
        assert "GOMEZ RUIZ" in dlg_hist.table.item(0, 3).text()
        assert "No afecta caja" in dlg_hist.table.item(0, 7).text()

        # Pagar a p2 y presionar Refrescar en el mismo diálogo
        svc.registrar_pago(p2_id, "2026-12-15", cantidad_tickets=1, cantidad_tapers=0, usuario="caja1")
        dlg_hist.btn_refrescar.click()
        qapp.processEvents()
        assert dlg_hist.table.rowCount() == 0
    finally:
        dlg_hist.close()
        dlg_hist.deleteLater()


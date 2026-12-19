import os
from datetime import datetime
from PySide6.QtCore import Qt, QPoint, QPointF
from PySide6.QtGui import QWheelEvent, QMouseEvent, QGuiApplication, QImage, QColor, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication, QScrollArea, QWidget, QVBoxLayout, QSpinBox, QDoubleSpinBox,
    QComboBox, QDateEdit, QLineEdit, QPushButton, QTableWidget, QLabel,
    QStyle, QStyleOptionSpinBox
)

from models.policia import Policia
from models.venta import VentaDiaria
from models.compra import Compra
from models.pago_personal import PagoPersonal
from models.local import LOCAL_RESTAURANTE
from repositories.policia_repository import PoliciaRepository
from repositories.venta_repository import VentaRepository
from services.mes_service import MesService
from services.egreso_service import EgresoService
from services.financiero_service import FinancieroService
from services.dashboard_service import DashboardService
from services.cuenta_ticket_service import CuentaTicketService
from views.calendario_view import CalendarioView, DiaTicketGridCell, FloatingTicketHoverPopup
from views.dashboard_view import DashboardView
from views.components.scroll_helper import GlobalScrollHelper
from views.dialogs.registrar_deuda_ticket_dialog import RegistrarDeudaTicketDialog
from views.dialogs.registrar_pago_cuenta_dialog import RegistrarPagoCuentaDialog
from views.dialogs.historial_cobranzas_dialog import HistorialCobranzasDialog
from views.dialogs.dia_ticket_dialog import DiaTicketDialog
from views.dialogs.detalle_dia_dialog import DetalleDiaDialog
from models.ticket import TicketDiario


def _get_app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication.instance() or QApplication([])
    GlobalScrollHelper.install(app)
    return app


def test_registro_2_tickets_deuda_un_policia():
    _get_app()
    pol_repo = PoliciaRepository()
    p1_id = pol_repo.create(Policia(codigo="T2-01", apellidos="ALARCON", nombres="JOSE", area="TRANSITO"))
    p2_id = pol_repo.create(Policia(codigo="T2-02", apellidos="RAMIREZ", nombres="LUIS", area="COMISARIA"))

    cuenta_svc = CuentaTicketService()
    hoy = datetime.now()
    fecha_str = f"{hoy.year:04d}-{hoy.month:02d}-10"

    # Dialogo de deuda: simular texto "2" en spinbox y confirmar commit con interpretText()
    resumen_p2 = cuenta_svc.get_resumen_policia_individual(p2_id)
    dlg = RegistrarDeudaTicketDialog(resumen_p2, precio_defecto=12.0)
    dlg.spn_tickets.lineEdit().setText("2")
    data = dlg.get_data()
    assert data["cantidad_tickets"] == 2
    assert data["monto_total"] == 24.0

    ok, _, _ = cuenta_svc.registrar_deuda(
        policia_id=p2_id,
        fecha=fecha_str,
        cantidad_tickets=data["cantidad_tickets"],
        precio_unitario=12.0,
        monto_total=data["monto_total"],
        observacion="2 tickets fiados"
    )
    assert ok is True

    v_cal = CalendarioView()
    # Verificar que la celda del calendario muestre '2 tk debe' (no '1 debe')
    found_badge = False
    for i in range(v_cal.grid_layout.count()):
        w = v_cal.grid_layout.itemAt(i).widget()
        if isinstance(w, DiaTicketGridCell) and w.ticket_diario and w.ticket_diario.fecha == fecha_str:
            texts = [lbl.text() for lbl in w.findChildren(QLabel)]
            assert any("2 tk debe" in t for t in texts), f"Esperaba '2 tk debe' en celda, obtenido: {texts}"
            found_badge = True
            break
    assert found_badge is True

    # Verificar Popup hover muestre 2 tk / 1 pol.
    popup = FloatingTicketHoverPopup()
    td = v_cal.diarios_map[fecha_str]
    popup.set_data(td, None, "RESTAURANTE", v_cal.deben_por_fecha[fecha_str], [], v_cal.deudores_activos)
    assert "2 tk / 1 pol." in popup.lbl_deben_dia.text()
    assert "2 tk / 1 pol." in v_cal.btn_view_cobranzas.text()

    # Verificar que CobranzasPanel preserva al policia seleccionado al recargar
    v_cal._set_view_mode(3)
    panel = v_cal.cobranzas_panel
    idx_p2 = next(i for i, r in enumerate(panel.visible_policias) if r.policia_id == p2_id)
    panel.tbl_policias.selectRow(idx_p2)
    panel._actualizar_ficha(panel.visible_policias[idx_p2])
    panel.cargar_datos()
    assert panel.selected_policia is not None
    assert panel.selected_policia.policia_id == p2_id


def test_saldo_neto_excluye_tickets_y_mantiene_venta_total():
    _get_app()
    hoy = datetime.now()
    mes_svc = MesService()
    mes_svc.crear_mes(hoy.year, hoy.month, 12.0)

    fecha_str = f"{hoy.year:04d}-{hoy.month:02d}-12"
    venta_repo = VentaRepository()
    venta_repo.save(VentaDiaria(
        fecha=fecha_str,
        local_id=LOCAL_RESTAURANTE,
        efectivo=300.0,
        yape=200.0,
        venta_sin_tickets=500.0,
        para_unidad=6,
        local=4,
        cantidad_tickets=10,
        precio_ticket_aplicado=12.0,
        venta_tickets=120.0,
        venta_total=620.0
    ))

    egr_svc = EgresoService()
    egr_svc.registrar_compra(Compra(
        fecha=fecha_str, local_id=LOCAL_RESTAURANTE,
        descripcion="Pollo y verduras", categoria="INSUMOS",
        cantidad=1.0, precio_unitario=150.0, total=150.0, medio_pago="EFECTIVO"
    ))
    egr_svc.registrar_pago_personal(PagoPersonal(
        fecha=fecha_str, local_id=LOCAL_RESTAURANTE,
        trabajador="Ana Perez", cargo="COCINA", concepto="Turno", monto=50.0, medio_pago="EFECTIVO"
    ))

    fin_svc = FinancieroService()
    dias = fin_svc.get_calendario_financiero_mes(hoy.year, hoy.month, LOCAL_RESTAURANTE)
    dia_12 = next(d for d in dias if d["fecha"] == fecha_str)
    assert dia_12["venta_local"] == 500.0
    assert dia_12["venta_tickets"] == 120.0
    assert dia_12["venta_total"] == 620.0
    assert dia_12["total_egresos"] == 200.0
    # Saldo neto = 500 (venta local) - 200 (egresos) = 300 (sin los 120 de tickets)
    assert dia_12["saldo"] == 300.0

    resumen = fin_svc.get_resumen_financiero_mes(hoy.year, hoy.month, LOCAL_RESTAURANTE)
    assert resumen["total_ventas"] == 620.0
    assert resumen["venta_local"] == 500.0
    assert resumen["saldo_neto"] == 300.0

    dash_svc = DashboardService()
    dash = dash_svc.get_dashboard_data(hoy.year, hoy.month, LOCAL_RESTAURANTE)
    assert dash["kpis"]["venta_total"] == 620.0
    assert dash["kpis"]["saldo_neto"] == 300.0
    assert dash["series"]["saldos_netos"][11] == 300.0

    dlg = DetalleDiaDialog(hoy.year, hoy.month, 12, LOCAL_RESTAURANTE)
    assert dlg.resumen_completo["saldo_neto"] == 300.0


def test_cobranzas_editar_debe_y_pago_pero_historial_inmutable():
    _get_app()
    pol_repo = PoliciaRepository()
    p_id = pol_repo.create(Policia(codigo="ED-01", apellidos="CASTRO", nombres="MARIO", area="SEGURIDAD"))

    cuenta_svc = CuentaTicketService()
    hoy = datetime.now()
    f1 = f"{hoy.year:04d}-{hoy.month:02d}-05"
    f2 = f"{hoy.year:04d}-{hoy.month:02d}-06"

    ok_d, _, mov_debe_id = cuenta_svc.registrar_deuda(p_id, f1, 2, 12.0, 24.0, "Error inicial")
    ok_p, _, mov_pago_id = cuenta_svc.registrar_pago(p_id, f2, 1, 12.0, "EFECTIVO", "Pago inicial")
    assert ok_d and ok_p

    # Editar deuda de 2 -> 4 tickets via dialog en modo edicion + service
    pol_res = cuenta_svc.get_resumen_policia_individual(p_id)
    mov_debe = cuenta_svc.repo.get_by_id(mov_debe_id)
    dlg_debe = RegistrarDeudaTicketDialog(pol_res, precio_defecto=12.0, movimiento=mov_debe)
    assert dlg_debe.spn_tickets.value() == 2
    dlg_debe.spn_tickets.setValue(4)
    d_edit = dlg_debe.get_data()
    ok_ed, _ = cuenta_svc.actualizar_movimiento(
        mov_id=mov_debe_id,
        fecha=d_edit["fecha"],
        cantidad_tickets=d_edit["cantidad_tickets"],
        precio_unitario=d_edit["precio_unitario"],
        monto_total=d_edit["monto_total"],
        observacion="Corregido a 4"
    )
    assert ok_ed is True

    # Editar pago de 1 -> 3 tickets via dialog en modo edicion + service
    mov_pago = cuenta_svc.repo.get_by_id(mov_pago_id)
    dlg_pago = RegistrarPagoCuentaDialog(pol_res, precio_defecto=12.0, movimiento=mov_pago)
    assert dlg_pago.spn_tickets.value() == 1
    dlg_pago.spn_tickets.setValue(3)
    p_edit = dlg_pago.get_data()
    ok_ep, _ = cuenta_svc.actualizar_movimiento(
        mov_id=mov_pago_id,
        fecha=p_edit["fecha"],
        cantidad_tickets=p_edit["cantidad_tickets"],
        precio_unitario=12.0,
        monto_total=p_edit["monto_total"],
        medio_pago=p_edit["medio_pago"],
        observacion="Corregido a 3"
    )
    assert ok_ep is True

    res_final = cuenta_svc.get_resumen_policia_individual(p_id)
    assert res_final.tickets_debe_total == 4
    assert res_final.tickets_pago_total == 3
    assert res_final.saldo_tickets_debe == 1

    # Verificar que CobranzasPanel tiene columna Editar (✏️) pero HistorialCobranzasDialog NO tiene editar ni borrar
    v_cal = CalendarioView()
    v_cal._set_view_mode(3)
    assert v_cal.cobranzas_panel.tbl_historial.columnCount() == 7
    assert any("✏️" in b.text() for b in v_cal.cobranzas_panel.tbl_historial.findChildren(QPushButton))

    dlg_hist = HistorialCobranzasDialog(cuenta_service=cuenta_svc)
    assert dlg_hist.table.editTriggers() == QTableWidget.NoEditTriggers
    for btn in dlg_hist.findChildren(QPushButton):
        assert "✏️" not in btn.text()
        assert "🗑️" not in btn.text()
        assert "editar" not in btn.text().lower()
        assert "borrar" not in btn.text().lower()
        assert "eliminar" not in btn.text().lower()


def test_scroll_helper_wheel_y_middle_drag():
    app = _get_app()
    area = QScrollArea()
    area.resize(320, 220)
    content = QWidget()
    vbox = QVBoxLayout(content)
    spn = QSpinBox()
    spn.setRange(0, 100)
    spn.setValue(5)
    vbox.addWidget(spn)
    spacer = QWidget()
    spacer.setFixedSize(280, 900)
    vbox.addWidget(spacer)
    area.setWidget(content)
    area.show()
    app.processEvents()

    assert area.verticalScrollBar().maximum() > 0
    assert area.verticalScrollBar().value() == 0

    # Simular giro de rueda del mouse sobre un QSpinBox sin foco dentro del QScrollArea
    wheel_ev = QWheelEvent(
        QPointF(10, 10),
        QPointF(10, 10),
        QPoint(0, 0),
        QPoint(0, -120),
        Qt.NoButton,
        Qt.NoModifier,
        Qt.ScrollUpdate,
        False
    )
    QApplication.sendEvent(spn, wheel_ev)
    assert area.verticalScrollBar().value() > 0
    assert spn.value() == 5, "La rueda sobre QSpinBox dentro de scroll no debe alterar el valor accidentalmente"

    # Simular arrastre con boton central (rueda del mouse)
    start_val = area.verticalScrollBar().value()
    press_ev = QMouseEvent(QMouseEvent.Type.MouseButtonPress, QPointF(50, 100), QPointF(50, 100), Qt.MiddleButton, Qt.MiddleButton, Qt.NoModifier)
    move_ev = QMouseEvent(QMouseEvent.Type.MouseMove, QPointF(50, 40), QPointF(50, 40), Qt.NoButton, Qt.MiddleButton, Qt.NoModifier)
    rel_ev = QMouseEvent(QMouseEvent.Type.MouseButtonRelease, QPointF(50, 40), QPointF(50, 40), Qt.MiddleButton, Qt.NoButton, Qt.NoModifier)
    QApplication.sendEvent(area.viewport(), press_ev)
    QApplication.sendEvent(area.viewport(), move_ev)
    QApplication.sendEvent(area.viewport(), rel_ev)
    assert area.verticalScrollBar().value() > start_val

    # Verificar scroll en DashboardView sobre FigureCanvas (Matplotlib)
    dash = DashboardView()
    dash.resize(900, 500)
    dash.cargar_datos()
    dash.show()
    app.processEvents()
    dash_scroll = dash.findChild(QScrollArea)
    assert dash_scroll is not None and dash_scroll.verticalScrollBar().maximum() > 0
    wheel_canvas = QWheelEvent(
        QPointF(100, 100),
        QPointF(100, 100),
        QPoint(0, 0),
        QPoint(0, -240),
        Qt.NoButton,
        Qt.NoModifier,
        Qt.ScrollUpdate,
        False
    )
    QApplication.sendEvent(dash.canvas_ejecutivo, wheel_canvas)
    assert dash_scroll.verticalScrollBar().value() > 0
    dash.close()
    area.close()


def test_dialogos_calendarios_responsivos_scroll_y_botones_fijos():
    _get_app()
    hoy = datetime.now()
    f_str = f"{hoy.year:04d}-{hoy.month:02d}-15"
    td = TicketDiario(
        fecha=f_str, local_id=LOCAL_RESTAURANTE,
        anio=hoy.year, mes=hoy.month, dia=15, dia_semana="Lunes",
        para_unidad=5, local=4, total_policias=9, vales_policiales=2
    )
    dlg_tk = DiaTicketDialog(td, parent=None, tiene_siguiente=True)
    screen = QGuiApplication.primaryScreen()
    if screen:
        avail = screen.availableGeometry()
        assert dlg_tk.height() <= avail.height()
    assert hasattr(dlg_tk, "scroll_area") and isinstance(dlg_tk.scroll_area, QScrollArea)
    assert dlg_tk.scroll_area.widgetResizable() is True
    assert hasattr(dlg_tk, "footer_frame")
    assert dlg_tk.btn_guardar.parentWidget() is dlg_tk.footer_frame
    assert dlg_tk.btn_cancelar.parentWidget() is dlg_tk.footer_frame
    assert not dlg_tk.scroll_area.isAncestorOf(dlg_tk.btn_guardar)

    dlg_fin = DetalleDiaDialog(hoy.year, hoy.month, 15, LOCAL_RESTAURANTE)
    if screen:
        avail = screen.availableGeometry()
        assert dlg_fin.height() <= avail.height()
    assert hasattr(dlg_fin, "scroll_area") and isinstance(dlg_fin.scroll_area, QScrollArea)
    assert dlg_fin.scroll_area.widgetResizable() is True
    assert hasattr(dlg_fin, "footer_frame")
    assert dlg_fin.btn_cerrar_footer.parentWidget() is dlg_fin.footer_frame
    assert dlg_fin.btn_whatsapp.parentWidget() is dlg_fin.footer_frame
    assert not dlg_fin.scroll_area.isAncestorOf(dlg_fin.btn_cerrar_footer)


def test_mainwindow_lazy_navigation_y_refresco_automatico():
    _get_app()
    from views.main_window import MainWindow

    win = MainWindow()
    hoy = datetime.now()
    # Cambiar vistas multiples veces sin cambios en DB debe mantener estado limpio y exacto
    win._cambiar_vista(2)
    win._cambiar_vista(8)
    win._cambiar_vista(3)
    win._cambiar_vista(0)

    assert win.view_dashboard.cached_data["kpis"]["total_egresos"] == 0.0

    # Insertar una compra fuera del Dashboard y volver a pestana 0: debe detectar nueva version y refrescar
    egr_svc = EgresoService()
    egr_svc.registrar_compra(Compra(
        fecha=f"{hoy.year:04d}-{hoy.month:02d}-01",
        local_id=LOCAL_RESTAURANTE,
        descripcion="Compra Test Lazy Refresh",
        categoria="INSUMOS",
        cantidad=1.0,
        precio_unitario=75.0,
        total=75.0,
        medio_pago="EFECTIVO"
    ))

    win._cambiar_vista(2)
    win._cambiar_vista(0)
    assert win.view_dashboard.cached_data["kpis"]["total_compras"] == 75.0
    win.close()
    win.db.close_connections()


def test_flechas_alto_contraste_en_qss_y_svg():
    from pathlib import Path
    from views.styles.theme import ARROW_QSS, QSS_STYLE

    app = _get_app()
    prev_qss = app.styleSheet()
    app.setStyleSheet(QSS_STYLE)
    try:
        icons_dir = Path(__file__).resolve().parent.parent / "resources" / "icons"
        for name in ("arrow_up.svg", "arrow_down.svg", "arrow_up_hover.svg", "arrow_down_hover.svg"):
            p = icons_dir / name
            assert p.exists(), f"Falta icono de flecha: {p}"
            pm = QPixmap(str(p))
            assert not pm.isNull()

        for token in (
            "QSpinBox::up-arrow",
            "QSpinBox::down-arrow",
            "QComboBox::drop-down",
            "QComboBox::down-arrow",
            "QDateEdit::drop-down",
            "#18181B",
            "arrow_up.svg",
            "arrow_down.svg",
        ):
            assert token in ARROW_QSS
            assert token in QSS_STYLE

        for cls in (QSpinBox, QDoubleSpinBox, QComboBox, QDateEdit):
            w = cls()
            if isinstance(w, QDateEdit):
                w.setCalendarPopup(True)
            if isinstance(w, QComboBox):
                w.addItem("LA PROVINCIAL")
            w.resize(160, 34)
            img = QImage(w.size(), QImage.Format_ARGB32)
            img.fill(QColor("#0A0A0A"))
            w.render(img)
            visible_arrow_pixels = 0
            for x in range(134, 160):
                for y in range(w.height()):
                    c = img.pixelColor(x, y)
                    if c.red() > 210 and c.green() > 210 and c.blue() > 210:
                        visible_arrow_pixels += 1
            assert visible_arrow_pixels > 0, f"Flecha no visible renderizada en {cls.__name__}"
            w.close()
    finally:
        app.setStyleSheet(prev_qss)


def test_ceros_intangibles_spinbox_y_doublespinbox():
    from views.components.smart_input_helper import SmartInputHelper
    from views.dialogs.detalle_dia_dialog import RegistrarPagoPersonalDialog

    app = _get_app()
    SmartInputHelper.install(app)

    host = QWidget()
    lay = QVBoxLayout(host)
    s_int = QSpinBox()
    s_int.setRange(0, 9999)
    s_int.setValue(0)

    s_money = QDoubleSpinBox()
    s_money.setRange(0.0, 99999.0)
    s_money.setDecimals(2)
    s_money.setPrefix("S/ ")
    s_money.setValue(0.0)

    s_nonzero = QDoubleSpinBox()
    s_nonzero.setRange(0.0, 99999.0)
    s_nonzero.setDecimals(2)
    s_nonzero.setPrefix("S/ ")
    s_nonzero.setValue(12.0)

    s_ro = QSpinBox()
    s_ro.setRange(0, 999)
    s_ro.setValue(0)
    s_ro.setReadOnly(True)

    other = QLineEdit()
    for w in (s_int, s_money, s_nonzero, s_ro, other):
        lay.addWidget(w)

    host.show()
    app.processEvents()

    try:
        # 1. Estado inicial intangible (texto real vacío, placeholder visible y value == 0)
        assert s_int.value() == 0
        assert s_int.lineEdit().text() == ""
        assert s_int.lineEdit().placeholderText() == "0"

        assert s_money.value() == 0.0
        assert s_money.lineEdit().text() == ""
        assert s_money.lineEdit().placeholderText() == "S/ 0.00"

        # 2. Campo solo lectura (Modo Invitado) mantiene '0' sin ghost ni edición
        assert s_ro.lineEdit().text() == "0"
        assert s_ro.lineEdit().placeholderText() == ""

        # 3. Escribir directamente sin borrar el cero ni el prefijo S/
        QTest.mouseClick(s_int.lineEdit(), Qt.LeftButton)
        app.processEvents()
        QTest.keyClicks(s_int.lineEdit(), "25")
        app.processEvents()
        assert s_int.value() == 25

        QTest.mouseClick(s_money.lineEdit(), Qt.LeftButton)
        app.processEvents()
        QTest.keyClicks(s_money.lineEdit(), "35.5")
        app.processEvents()
        assert s_money.value() == 35.5

        QTest.mouseClick(other, Qt.LeftButton)
        app.processEvents()
        assert s_money.lineEdit().text() == "S/ 35.50"

        # 4. Campo con valor previo selecciona la parte numérica al enfocar para reemplazar rápido
        QTest.mouseClick(s_nonzero.lineEdit(), Qt.LeftButton)
        app.processEvents()
        assert s_nonzero.lineEdit().selectedText() == "12.00"
        QTest.keyClicks(s_nonzero.lineEdit(), "45")
        app.processEvents()
        assert s_nonzero.value() == 45.0

        # 5. Al volver a 0 programáticamente sin foco, retorna al estado intangible
        QTest.mouseClick(other, Qt.LeftButton)
        app.processEvents()
        s_nonzero.setValue(0.0)
        app.processEvents()
        assert s_nonzero.lineEdit().text() == ""
        assert s_nonzero.lineEdit().placeholderText() == "S/ 0.00"

        # 6. Click en flecha arriba desde 0 incrementa limpiamente a 1
        s_step = QSpinBox()
        s_step.setRange(0, 99)
        s_step.setValue(0)
        lay.addWidget(s_step)
        app.processEvents()
        opt = QStyleOptionSpinBox()
        s_step.initStyleOption(opt)
        up_rect = s_step.style().subControlRect(QStyle.CC_SpinBox, opt, QStyle.SC_SpinBoxUp, s_step)
        QTest.mouseClick(s_step, Qt.LeftButton, pos=up_rect.center())
        app.processEvents()
        assert s_step.value() == 1

        # 7. Nuevo pago al personal inicia en 0.00 intangible en lugar de 0.01
        dlg_pago = RegistrarPagoPersonalDialog("2026-12-16", LOCAL_RESTAURANTE)
        assert dlg_pago.spn_monto.value() == 0.0
        dlg_pago.close()
    finally:
        host.close()


def test_dialogos_emergentes_ajustan_todo_contenido_horizontal_y_vertical(monkeypatch):
    from PySide6.QtCore import QRect
    from models.vale import Vale
    from views.components import dialog_helper
    from views.components.dialog_helper import DialogSizeHelper, ajustar_dialogo_a_pantalla
    from views.control_tapers_view import EditarDiaControlTapersDialog
    from views.dialogs.vale_dialog import ValeRapidoDialog
    from views.dialogs.configuracion_dialog import ConfiguracionPolicialDialog

    app = _get_app()
    assert isinstance(DialogSizeHelper.install(app), DialogSizeHelper)

    hoy = datetime.now()
    f_str = f"{hoy.year:04d}-{hoy.month:02d}-15"
    td = TicketDiario(
        fecha=f_str, local_id=LOCAL_RESTAURANTE,
        anio=hoy.year, mes=hoy.month, dia=15, dia_semana="Martes",
        para_unidad=8, local=6, total_policias=14, vales_policiales=4,
    )
    vl = Vale(fecha=f_str, local_id=LOCAL_RESTAURANTE, vales_entregados=20, vales_consumidos=4)

    # 1. En pantalla estándar Full HD (1920x1040): todo el contenido debe verse sin recortes
    full_hd = QRect(0, 0, 1920, 1040)
    monkeypatch.setattr(dialog_helper, "_active_screen_geometry", lambda _w: full_hd)

    dlg_tk = DiaTicketDialog(td, vale=vl, tiene_siguiente=True)
    dlg_fin = DetalleDiaDialog(hoy.year, hoy.month, 15, LOCAL_RESTAURANTE)
    dlg_tap = EditarDiaControlTapersDialog(f_str, "Martes", LOCAL_RESTAURANTE)
    dlg_val = ValeRapidoDialog(vl, tiene_siguiente=True)
    dlg_cfg = ConfiguracionPolicialDialog()
    dlg_hist = HistorialCobranzasDialog()

    try:
        for d in (dlg_tk, dlg_fin, dlg_tap, dlg_val, dlg_cfg, dlg_hist):
            d.show()
            app.processEvents()
            assert d.width() <= full_hd.width()
            assert d.height() <= full_hd.height()
            assert d.width() >= d.minimumSizeHint().width()
            assert d.height() >= d.minimumSizeHint().height()

            for sa in d.findChildren(QScrollArea):
                if sa.widgetResizable() and sa.widget() is not None:
                    assert sa.horizontalScrollBarPolicy() == Qt.ScrollBarAsNeeded
                    assert sa.widget().width() <= sa.viewport().width() + 2

        # En pantalla ancha DiaTicketDialog usa distribución en 2 columnas y cabe completo verticalmente
        assert dlg_tk.scroll_area.widget().height() <= dlg_tk.scroll_area.viewport().height() + 4
        assert hasattr(dlg_tap, "scroll_area") and hasattr(dlg_tap, "footer_frame")
        assert dlg_tap.btn_save.parentWidget() is dlg_tap.footer_frame
        assert hasattr(dlg_val, "scroll_area") and hasattr(dlg_val, "footer_frame")
        assert dlg_val.scroll_area.widget().height() <= dlg_val.scroll_area.viewport().height() + 4
    finally:
        for d in (dlg_tk, dlg_fin, dlg_tap, dlg_val, dlg_cfg, dlg_hist):
            d.close()

    # 2. En pantalla estrecha/pequeña (1024x620): respeta límites de pantalla y nunca usa ScrollBarAlwaysOff
    small_screen = QRect(0, 0, 1024, 620)
    monkeypatch.setattr(dialog_helper, "_active_screen_geometry", lambda _w: small_screen)

    dlg_tk_small = DiaTicketDialog(td, vale=vl, tiene_siguiente=True)
    dlg_tap_small = EditarDiaControlTapersDialog(f_str, "Martes", LOCAL_RESTAURANTE)
    try:
        for d in (dlg_tk_small, dlg_tap_small):
            ajustar_dialogo_a_pantalla(d, scroll_area=d.scroll_area)
            d.show()
            app.processEvents()
            assert d.height() <= small_screen.height()
            assert d.width() <= small_screen.width()
            assert d.scroll_area.horizontalScrollBarPolicy() == Qt.ScrollBarAsNeeded
    finally:
        dlg_tk_small.close()
        dlg_tap_small.close()




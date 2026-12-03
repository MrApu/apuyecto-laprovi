import os
from datetime import datetime, date
import pytest
from PySide6.QtWidgets import QApplication, QTableWidget, QPushButton

from models.policia import Policia
from models.vale import Vale
from repositories.policia_repository import PoliciaRepository
from services.vale_service import ValeService
from services.ticket_service import TicketService
from services.cuenta_ticket_service import CuentaTicketService
from services.financiero_service import FinancieroService


def _get_app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    return QApplication.instance() or QApplication([])


def test_calendarios_abren_en_fecha_actual():
    _get_app()
    hoy = datetime.now()

    from views.calendario_view import CalendarioView
    from views.calendario_financiero_view import CalendarioFinancieroView

    v_cal = CalendarioView()
    assert v_cal.current_anio == hoy.year
    assert v_cal.current_mes == hoy.month

    v_fin = CalendarioFinancieroView()
    assert v_fin.current_year == hoy.year
    assert v_fin.current_month == hoy.month


def test_mainwindow_reorganizacion_y_fullscreen():
    _get_app()
    hoy = datetime.now()

    from views.main_window import MainWindow
    win = MainWindow()

    # Fecha actual por defecto
    assert win.current_anio == hoy.year
    assert win.current_mes == hoy.month

    # Dashboard BI debe estar fuera de los grupos desplegables (botón top-level)
    assert hasattr(win, "btn_dashboard_top")
    assert 0 in win.nav_buttons
    assert win.nav_buttons[0] is win.btn_dashboard_top

    # Cobranzas y Deudas NO debe existir como botón separado en el sidebar
    assert 5 not in win.nav_buttons

    # Calendario Financiero (8) y Calendario Tickets (2) deben estar juntos
    assert 8 in win.nav_buttons
    assert 2 in win.nav_buttons

    # Controles de pantalla completa presentes
    assert hasattr(win, "btn_fullscreen")
    assert hasattr(win, "btn_cerrar_app")
    assert hasattr(win, "shortcut_fullscreen")

    # Verificar que AppController invoca showFullScreen
    import inspect
    from controllers.app_controller import AppController
    src = inspect.getsource(AppController.run)
    assert "showFullScreen()" in src


def test_vales_efectuar_y_cuadrar_con_calendario_tickets():
    pol_repo = PoliciaRepository()
    p_id = pol_repo.create(Policia(codigo="VP-01", apellidos="TORRES", nombres="MARIO", area="TRANSITO"))

    vale_service = ValeService(policia_repo=pol_repo)
    ticket_service = TicketService()

    hoy = datetime.now()
    f_entrega = f"{hoy.year:04d}-{hoy.month:02d}-05"
    f_canje = f"{hoy.year:04d}-{hoy.month:02d}-06"

    # 1. Entregar 8 vales al policía el día 5
    ok_e, _, id_e = vale_service.registrar_vale_policia(
        policia_id=p_id,
        fecha=f_entrega,
        cantidad_vales=8,
        tickets_equivalentes=8,
        tipo_operacion="ENTREGA",
        observacion="Entrega inicial"
    )
    assert ok_e is True and id_e is not None

    # 2. Efectuar canje de 3 vales el día 6
    ok_c, _, id_c = vale_service.registrar_vale_policia(
        policia_id=p_id,
        fecha=f_canje,
        cantidad_vales=3,
        tickets_equivalentes=3,
        tipo_operacion="CANJE",
        observacion="Canje en restaurante"
    )
    assert ok_c is True and id_c is not None

    # 3. Verificar que Calendario de Tickets cuadra exactamente con Vales Policiales
    dias_cal = ticket_service.get_calendario_con_vales(hoy.year, hoy.month)
    tot_ent_cal = sum(d["vales_entregados"] for d in dias_cal)
    tot_canj_cal = sum(d["vales_canjeados"] for d in dias_cal)

    res_vales = vale_service.get_resumen_mes(hoy.year, hoy.month)
    assert tot_ent_cal == 8
    assert tot_canj_cal == 3
    assert tot_ent_cal == res_vales["entregados"]
    assert tot_canj_cal == res_vales["canjeados"]
    assert (tot_ent_cal - tot_canj_cal) == 5

    # 4. Verificar que ValeRapidoDialog.get_data() funciona sin errores
    _get_app()
    from views.dialogs.vale_dialog import ValeRapidoDialog
    dlg = ValeRapidoDialog(Vale(fecha=f_entrega, vales_entregados=8, vales_canjeados=2))
    data = dlg.get_data()
    assert data["vales_entregados"] == 8
    assert data["vales_canjeados"] == 2
    assert data["saldo"] == 6


def test_cobranzas_en_calendario_eliminacion_deudor_y_historial_no_borrable():
    _get_app()
    pol_repo = PoliciaRepository()
    p_id = pol_repo.create(Policia(codigo="DEB-01", apellidos="MENDOZA", nombres="LUIS", area="COMISARIA"))

    cuenta_service = CuentaTicketService(policia_repo=pol_repo)
    hoy = datetime.now()
    f1 = f"{hoy.year:04d}-{hoy.month:02d}-01"
    f2 = f"{hoy.year:04d}-{hoy.month:02d}-02"
    f3 = f"{hoy.year:04d}-{hoy.month:02d}-03"

    # 1. El día 1 debe 5 tickets
    ok_d, _, _ = cuenta_service.registrar_deuda(p_id, f1, cantidad_tickets=5, precio_unitario=12.0, observacion="Fiado almuerzo")
    assert ok_d

    # Antes de pagar: debe aparecer en deudas pendientes de f1 y deudores activos
    pend_antes = cuenta_service.get_deudas_pendientes_por_fecha()
    assert f1 in pend_antes
    assert len(pend_antes[f1]) == 1
    assert pend_antes[f1][0]["tickets"] == 5
    assert len(cuenta_service.get_deudores_activos()) == 1

    # Verificar que en CalendarioView el popup muestra al deudor antes del pago
    from views.calendario_view import CalendarioView, FloatingTicketHoverPopup
    from views.dialogs.historial_cobranzas_dialog import HistorialCobranzasDialog

    v_cal = CalendarioView()
    assert v_cal.deben_por_fecha.get(f1) is not None
    assert len(v_cal.deben_por_fecha[f1]) == 1

    td_f1 = v_cal.diarios_map[f1]
    popup = FloatingTicketHoverPopup()
    popup.set_data(td_f1, None, "RESTAURANTE", v_cal.deben_por_fecha[f1], [], v_cal.deudores_activos)
    assert "MENDOZA" in popup.lbl_deben_dia.text()

    # 2. El día 2 abona 2 tickets -> quedan 3 pendientes
    ok_p1, _, _ = cuenta_service.registrar_pago(p_id, f2, cantidad_tickets=2, monto_total=24.0, medio_pago="YAPE")
    assert ok_p1
    pend_parcial = cuenta_service.get_deudas_pendientes_por_fecha()
    assert pend_parcial[f1][0]["tickets"] == 3

    # 3. El día 3 paga los 3 tickets restantes -> el deudor se ELIMINA automáticamente de f1 y de activos
    ok_p2, _, _ = cuenta_service.registrar_pago(p_id, f3, cantidad_tickets=3, monto_total=36.0, medio_pago="EFECTIVO")
    assert ok_p2

    pend_despues = cuenta_service.get_deudas_pendientes_por_fecha()
    assert f1 not in pend_despues or len(pend_despues[f1]) == 0
    assert len(cuenta_service.get_deudores_activos()) == 0

    v_cal.cargar_datos()
    assert len(v_cal.deben_por_fecha.get(f1, [])) == 0
    assert len(v_cal.deudores_activos) == 0
    popup.set_data(td_f1, None, "RESTAURANTE", v_cal.deben_por_fecha.get(f1, []), [], v_cal.deudores_activos)
    assert "Ningún deudor pendiente" in popup.lbl_deben_dia.text()

    # 4. Historial permanente en Calendario de Tickets muestra TODO (1 DEBE + 2 PAGOS = 3) y NO SE PUEDE BORRAR
    assert hasattr(v_cal, "btn_historial_cobranzas")
    dlg_hist = HistorialCobranzasDialog(cuenta_service=cuenta_service)
    assert dlg_hist.table.rowCount() == 3
    assert dlg_hist.table.editTriggers() == QTableWidget.NoEditTriggers

    # Verificar que no hay botones de eliminar (🗑️ / Eliminar / Borrar) en el diálogo de historial ni en CobranzasPanel
    for dlg_btn in dlg_hist.findChildren(QPushButton):
        assert "🗑️" not in dlg_btn.text()
        assert "borrar" not in dlg_btn.text().lower()
        assert "eliminar" not in dlg_btn.text().lower()

    for panel_btn in v_cal.cobranzas_panel.findChildren(QPushButton):
        assert "🗑️" not in panel_btn.text()
        assert "borrar" not in panel_btn.text().lower()
        assert "eliminar" not in panel_btn.text().lower()

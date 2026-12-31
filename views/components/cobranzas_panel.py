from typing import Optional, List
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QHeaderView, QLineEdit, QButtonGroup, QFrame,
    QSplitter, QMessageBox
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont

from models.cuenta_ticket import ResumenCuentaPolicia
from repositories.configuracion_repository import ConfiguracionRepository
from services.cuenta_ticket_service import CuentaTicketService
from services.mes_service import MesService
from views.components.toast import ToastManager
from views.dialogs.registrar_deuda_ticket_dialog import RegistrarDeudaTicketDialog
from views.dialogs.registrar_pago_cuenta_dialog import RegistrarPagoCuentaDialog
from views.dialogs.cobrar_deudores_dialog import CobrarDeudoresDialog
from views.dialogs.historial_cobranzas_dialog import HistorialCobranzasDialog
from controllers.access_controller import AccessController


class CobranzasPanel(QWidget):
    """
    Panel integrado de Cobranzas y Deudas dentro del Calendario de Tickets:
    - Buscador reactivo con descarte de policías en tiempo real.
    - Deuda y pago exclusivamente en Tickets y Tapers (no afecta dinero entregado).
    - Botón de refresco, historial permanente de personas que deben e impresión 80mm.
    """
    cobranza_actualizada = Signal()
    imprimir_cobranzas_solicitado = Signal()

    def __init__(self, cuenta_service: Optional[CuentaTicketService] = None, parent=None):
        super().__init__(parent)
        self.cuenta_service = cuenta_service or CuentaTicketService()
        self.mes_service = MesService()
        self.config_repo = ConfiguracionRepository(self.cuenta_service.repo.db)
        self.precio_menu = 12.0
        self.precio_taper = self.config_repo.get_float("precio_taper_unitario", 1.0)
        self.active_chip = "TODOS"
        self.resumen_cuentas: List[ResumenCuentaPolicia] = []
        self.visible_policias: List[ResumenCuentaPolicia] = []
        self.selected_policia: Optional[ResumenCuentaPolicia] = None
        self._readonly_mode = AccessController(db=self.cuenta_service.repo.db).is_guest_readonly()
        self._historial_action_btns: List[QPushButton] = []
        self._init_ui()
        self.set_readonly_mode(self._readonly_mode)

    def set_precio_menu(self, precio: float):
        if precio and precio > 0:
            self.precio_menu = precio

    def set_precio_taper(self, precio: float):
        if precio is not None and precio >= 0:
            self.precio_taper = float(precio)

    def _init_ui(self):
        l = QVBoxLayout(self)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(10)

        # Buscador y filtros
        top_bar = QHBoxLayout()
        top_bar.setSpacing(8)

        self.txt_busqueda = QLineEdit()
        self.txt_busqueda.setPlaceholderText("🔍 Buscar policía por apellidos, nombres, código o área... (descarte automático)")
        self.txt_busqueda.setStyleSheet("""
            QLineEdit {
                background-color: #18181B;
                color: #FFFFFF;
                border: 1px solid #3F3F46;
                border-radius: 8px;
                padding: 8px 14px;
                font-size: 13px;
                font-weight: 600;
            }
            QLineEdit:focus {
                border: 1px solid #DC2626;
            }
        """)
        self.txt_busqueda.textChanged.connect(self._render_tabla)
        top_bar.addWidget(self.txt_busqueda, 4)

        self.chip_group = QButtonGroup(self)
        self.chip_group.setExclusive(True)
        self.chip_buttons = {}
        for idx, (lbl, key) in enumerate([
            ("🔘 Todos los Policías", "TODOS"),
            ("🔴 Deudores Pendientes (0)", "DEUDA"),
            ("📦 Deben Tapers (0)", "TAPERS"),
            ("🟢 Al Día (Sin Deuda)", "AL_DIA")
        ]):
            btn = QPushButton(lbl)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            if key == "TODOS":
                btn.setChecked(True)
            btn.setStyleSheet("""
                QPushButton {
                    background-color: #18181B;
                    color: #A1A1AA;
                    border: 1px solid #27272A;
                    border-radius: 14px;
                    padding: 5px 12px;
                    font-size: 11px;
                    font-weight: 700;
                }
                QPushButton:hover {
                    color: #FFFFFF;
                    border-color: #DC2626;
                }
                QPushButton:checked {
                    background-color: #DC2626;
                    color: #FFFFFF;
                    border: 1px solid #EF4444;
                }
            """)
            btn.clicked.connect(lambda _, k=key: self._on_chip_clicked(k))
            self.chip_group.addButton(btn, idx)
            self.chip_buttons[key] = btn
            top_bar.addWidget(btn)

        l.addLayout(top_bar)

        # Barra de utilidades rápidas (Refrescar, Ver Personas que Deben/Historial, Imprimir Deudores)
        util_bar = QHBoxLayout()
        util_bar.setSpacing(8)

        self.btn_refrescar = QPushButton("🔄 Refrescar Lista")
        self.btn_refrescar.setToolTip("Actualizar inmediatamente la lista de deudores por si algún policía ya pagó")
        self.btn_refrescar.setCursor(Qt.PointingHandCursor)
        self.btn_refrescar.setStyleSheet(
            "background-color: #1F2937; color: #FFFFFF; border: 1px solid #374151; border-radius: 6px; padding: 6px 12px; font-weight: 700; font-size: 11px;"
        )
        self.btn_refrescar.clicked.connect(self.cargar_datos)
        util_bar.addWidget(self.btn_refrescar)

        self.btn_ver_deudores_hist = QPushButton("📜 Personas que Deben / Historial")
        self.btn_ver_deudores_hist.setToolTip("Ver quiénes deben actualmente y el historial completo de pagos (se actualiza al pagar)")
        self.btn_ver_deudores_hist.setCursor(Qt.PointingHandCursor)
        self.btn_ver_deudores_hist.setStyleSheet(
            "background-color: #7F1D1D; color: #FFFFFF; border: 1px solid #DC2626; border-radius: 6px; padding: 6px 12px; font-weight: 800; font-size: 11px;"
        )
        self.btn_ver_deudores_hist.clicked.connect(self._on_abrir_historial_deudores)
        util_bar.addWidget(self.btn_ver_deudores_hist)

        self.btn_imprimir_deudores = QPushButton("🖨️ Imprimir Deudores (80mm)")
        self.btn_imprimir_deudores.setToolTip("Ir al diseñador e impresión térmica de la lista de deudores por fecha (solo tickets y tapers)")
        self.btn_imprimir_deudores.setCursor(Qt.PointingHandCursor)
        self.btn_imprimir_deudores.setStyleSheet(
            "background-color: #2563EB; color: #FFFFFF; border-radius: 6px; padding: 6px 12px; font-weight: 800; font-size: 11px;"
        )
        self.btn_imprimir_deudores.clicked.connect(self.imprimir_cobranzas_solicitado.emit)
        util_bar.addWidget(self.btn_imprimir_deudores)

        lbl_no_cash = QLabel("ℹ️ Deuda y pago exclusivos en Tickets / Tapers (no afecta dinero entregado)")
        lbl_no_cash.setStyleSheet("color: #94A3B8; font-size: 11px; font-weight: 600; padding-left: 6px;")
        util_bar.addWidget(lbl_no_cash, 1)
        l.addLayout(util_bar)

        # KPIs
        kpi_row = QHBoxLayout()
        self.lbl_kpi_deudores = QLabel("0")
        self.lbl_kpi_tickets_debe = QLabel("0")
        self.lbl_kpi_tapers_debe = QLabel("0")
        self.lbl_kpi_monto_deuda = QLabel("0 tk + 0 tap")
        self.lbl_kpi_tickets_pago = QLabel("0")

        kpi_row.addWidget(self._create_kpi("DEUDORES ACTIVOS", self.lbl_kpi_deudores, "#EF4444"))
        kpi_row.addWidget(self._create_kpi("TICKETS PENDIENTES", self.lbl_kpi_tickets_debe, "#F87171"))
        kpi_row.addWidget(self._create_kpi("📦 TAPERS PENDIENTES", self.lbl_kpi_tapers_debe, "#F59E0B"))
        kpi_row.addWidget(self._create_kpi("SOLO TICKETS / TAPERS", self.lbl_kpi_monto_deuda, "#DC2626"))
        kpi_row.addWidget(self._create_kpi("TICKETS COMPENSADOS", self.lbl_kpi_tickets_pago, "#10B981"))
        l.addLayout(kpi_row)

        # Splitter: Lista Izquierda | Ficha Derecha
        splitter = QSplitter(Qt.Horizontal)

        self.tbl_policias = QTableWidget()
        self.tbl_policias.setColumnCount(9)
        self.tbl_policias.setHorizontalHeaderLabels([
            "Código", "Policía / Apellidos y Nombres", "Área", "Debe Hist.",
            "Pagados", "Saldo (Tk)", "Tapers (Debe)", "Modalidad", "Estado"
        ])
        self.tbl_policias.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tbl_policias.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tbl_policias.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tbl_policias.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tbl_policias.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.tbl_policias.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.tbl_policias.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeToContents)
        self.tbl_policias.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeToContents)
        self.tbl_policias.horizontalHeader().setSectionResizeMode(8, QHeaderView.ResizeToContents)
        self.tbl_policias.setAlternatingRowColors(True)
        self.tbl_policias.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl_policias.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_policias.itemSelectionChanged.connect(self._on_selection_changed)
        splitter.addWidget(self.tbl_policias)

        right_w = self._build_ficha_panel()
        splitter.addWidget(right_w)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        l.addWidget(splitter)

    def _build_ficha_panel(self) -> QWidget:
        w = QFrame()
        w.setStyleSheet("background-color: #111827; border: 1px solid #1F2937; border-radius: 8px;")
        l = QVBoxLayout(w)
        l.setContentsMargins(14, 14, 14, 14)
        l.setSpacing(10)

        lbl_hdr = QLabel("👮 CUENTA DEL EFECTIVO (HISTORIAL INMUTABLE)")
        lbl_hdr.setStyleSheet("font-size: 12px; font-weight: 800; color: #DC2626;")
        l.addWidget(lbl_hdr)

        self.lbl_ficha_nombre = QLabel("Seleccione un policía en la lista")
        self.lbl_ficha_nombre.setStyleSheet("font-size: 15px; font-weight: 800; color: #FFFFFF;")
        self.lbl_ficha_nombre.setWordWrap(True)
        l.addWidget(self.lbl_ficha_nombre)

        self.lbl_ficha_meta = QLabel("Código: - | Área: -")
        self.lbl_ficha_meta.setStyleSheet("font-size: 11px; color: #94A3B8;")
        l.addWidget(self.lbl_ficha_meta)

        row_cards = QHBoxLayout()
        row_cards.setSpacing(6)
        self.card_debe = self._create_mini_box("DEBE HIST.", "0 tk · 0 tap", "Sin efecto caja", "#EF4444")
        self.card_pago = self._create_mini_box("PAGÓ HIST.", "0 tk · 0 tap", "Solo Tickets", "#10B981")
        self.card_saldo = self._create_mini_box("SALDO ACTUAL", "0 tk · 0 tap", "Sin dinero", "#F59E0B")
        row_cards.addWidget(self.card_debe)
        row_cards.addWidget(self.card_pago)
        row_cards.addWidget(self.card_saldo)
        l.addLayout(row_cards)

        btn_box = QHBoxLayout()
        btn_box.setSpacing(8)

        self.btn_debe_tickets = QPushButton("➕ Debe Tickets")
        self.btn_debe_tickets.setCursor(Qt.PointingHandCursor)
        self.btn_debe_tickets.setStyleSheet("background-color: #DC2626; color: #FFFFFF; font-weight: 800; padding: 8px 10px; border-radius: 6px; font-size: 12px;")
        self.btn_debe_tickets.clicked.connect(lambda: self._on_registrar_debe(solo_taper=False))
        btn_box.addWidget(self.btn_debe_tickets)

        self.btn_debe_taper = QPushButton("📦 Debe Taper Día")
        self.btn_debe_taper.setCursor(Qt.PointingHandCursor)
        self.btn_debe_taper.setStyleSheet("background-color: #B45309; color: #FFFFFF; font-weight: 800; padding: 8px 10px; border-radius: 6px; font-size: 12px;")
        self.btn_debe_taper.clicked.connect(lambda: self._on_registrar_debe(solo_taper=True))
        btn_box.addWidget(self.btn_debe_taper)

        self.btn_pago_tickets = QPushButton("🎫 Pagó con Tickets")
        self.btn_pago_tickets.setCursor(Qt.PointingHandCursor)
        self.btn_pago_tickets.setStyleSheet("background-color: #10B981; color: #FFFFFF; font-weight: 800; padding: 8px 10px; border-radius: 6px; font-size: 12px;")
        self.btn_pago_tickets.clicked.connect(self._on_registrar_pago)
        btn_box.addWidget(self.btn_pago_tickets)

        self.btn_cobrar_lista = QPushButton("📋 Cobrar Lista Deudores")
        self.btn_cobrar_lista.setToolTip("Ver toda la lista de quienes deben y señalar quiénes pagan Ticket o Taper")
        self.btn_cobrar_lista.setCursor(Qt.PointingHandCursor)
        self.btn_cobrar_lista.setStyleSheet("background-color: #047857; color: #FFFFFF; border: 1px solid #34D399; font-weight: 800; padding: 8px 10px; border-radius: 6px; font-size: 12px;")
        self.btn_cobrar_lista.clicked.connect(self._on_cobrar_de_lista)
        btn_box.addWidget(self.btn_cobrar_lista)
        l.addLayout(btn_box)

        lbl_hist = QLabel("📝 Movimientos del Policía (✏️ Editar o ⛔ Anular requiere PIN + Motivo; el Historial nunca se borra):")
        lbl_hist.setWordWrap(True)
        lbl_hist.setStyleSheet("color: #E4E4E7; font-size: 11px; font-weight: 700; margin-top: 4px;")
        l.addWidget(lbl_hist)

        self.tbl_historial = QTableWidget()
        self.tbl_historial.setColumnCount(7)
        self.tbl_historial.setHorizontalHeaderLabels(["Fecha", "Tipo", "Tickets", "Tapers", "Modalidad", "Detalle", "Acciones"])
        self.tbl_historial.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tbl_historial.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tbl_historial.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tbl_historial.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tbl_historial.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.tbl_historial.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self.tbl_historial.horizontalHeader().setSectionResizeMode(6, QHeaderView.Fixed)
        self.tbl_historial.setColumnWidth(6, 92)
        self.tbl_historial.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_historial.setSelectionBehavior(QTableWidget.SelectRows)
        l.addWidget(self.tbl_historial)

        return w

    def _create_kpi(self, title: str, val_lbl: QLabel, color: str) -> QFrame:
        w = QFrame()
        w.setStyleSheet(f"background: #111827; border: 1px solid #1F2937; border-left: 4px solid {color}; border-radius: 6px; padding: 6px;")
        l = QVBoxLayout(w)
        l.setContentsMargins(10, 6, 10, 6)
        l.setSpacing(2)
        t = QLabel(title)
        t.setStyleSheet("color: #94A3B8; font-size: 10px; font-weight: 800;")
        val_lbl.setStyleSheet(f"color: {color}; font-size: 15px; font-weight: 800;")
        l.addWidget(t)
        l.addWidget(val_lbl)
        return w

    def _create_mini_box(self, title: str, main_val: str, sub_val: str, color: str) -> QFrame:
        w = QFrame()
        w.setStyleSheet(f"background: #18181B; border: 1px solid #27272A; border-top: 3px solid {color}; border-radius: 6px;")
        l = QVBoxLayout(w)
        l.setContentsMargins(6, 6, 6, 6)
        l.setSpacing(2)
        lbl_t = QLabel(title)
        lbl_t.setStyleSheet("color: #94A3B8; font-size: 9px; font-weight: 800;")
        lbl_m = QLabel(main_val)
        lbl_m.setObjectName("main_val")
        lbl_m.setStyleSheet(f"color: {color}; font-size: 14px; font-weight: 900;")
        lbl_s = QLabel(sub_val)
        lbl_s.setObjectName("sub_val")
        lbl_s.setStyleSheet("color: #A1A1AA; font-size: 10px; font-weight: 600;")
        l.addWidget(lbl_t)
        l.addWidget(lbl_m)
        l.addWidget(lbl_s)
        return w

    def _on_chip_clicked(self, key: str):
        self.active_chip = key
        self._render_tabla()

    def cargar_datos(self):
        self.precio_taper = self.config_repo.get_float("precio_taper_unitario", 1.0)
        self.resumen_cuentas = self.cuenta_service.get_resumen_cuentas()
        self._render_tabla()

    def _render_tabla(self):
        prev_policia_id = self.selected_policia.policia_id if self.selected_policia else None
        busqueda = self.txt_busqueda.text().strip().upper()
        filtrados: List[ResumenCuentaPolicia] = []

        for p in self.resumen_cuentas:
            saldo_tap = getattr(p, "saldo_tapers_debe", 0)
            has_debt = (p.saldo_tickets_debe > 0 or saldo_tap > 0)
            if busqueda:
                txt = f"{p.codigo} {p.apellidos} {p.nombres} {p.area} {p.sa_pnp or ''}".upper()
                if busqueda not in txt:
                    continue
            if self.active_chip == "DEUDA" and not has_debt:
                continue
            elif self.active_chip == "TAPERS" and saldo_tap <= 0:
                continue
            elif self.active_chip == "AL_DIA" and has_debt:
                continue
            filtrados.append(p)

        deudores = [p for p in self.resumen_cuentas if (p.saldo_tickets_debe > 0 or getattr(p, "saldo_tapers_debe", 0) > 0)]
        deudores_tapers = [p for p in self.resumen_cuentas if getattr(p, "saldo_tapers_debe", 0) > 0]
        tot_tk_debe = sum(max(0, p.saldo_tickets_debe) for p in deudores)
        tot_tap_debe = sum(max(0, getattr(p, "saldo_tapers_debe", 0)) for p in deudores_tapers)
        tot_monto_deuda = sum(p.saldo_monto_debe for p in deudores)
        tot_pago = sum(p.tickets_pago_total for p in self.resumen_cuentas)

        self.lbl_kpi_deudores.setText(f"{len(deudores)} policías")
        self.lbl_kpi_tickets_debe.setText(f"{tot_tk_debe} tickets")
        self.lbl_kpi_tapers_debe.setText(f"{tot_tap_debe} tapers ({len(deudores_tapers)} pol.)")
        self.lbl_kpi_monto_deuda.setText(f"{tot_tk_debe} tk · {tot_tap_debe} tap")
        self.lbl_kpi_tickets_pago.setText(f"{tot_pago} tickets")
        if "DEUDA" in self.chip_buttons:
            self.chip_buttons["DEUDA"].setText(f"🔴 Deudores Pendientes ({len(deudores)})")
        if "TAPERS" in self.chip_buttons:
            self.chip_buttons["TAPERS"].setText(f"📦 Deben Tapers ({len(deudores_tapers)})")

        self.tbl_policias.setUpdatesEnabled(False)
        self.tbl_policias.blockSignals(True)
        self.tbl_policias.setRowCount(len(filtrados))
        self.visible_policias = filtrados

        selected_row = 0
        for r, p in enumerate(filtrados):
            if prev_policia_id is not None and p.policia_id == prev_policia_id:
                selected_row = r
            self.tbl_policias.setItem(r, 0, QTableWidgetItem(p.codigo))
            it_nom = QTableWidgetItem(f"{p.apellidos}, {p.nombres}")
            it_nom.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.tbl_policias.setItem(r, 1, it_nom)
            self.tbl_policias.setItem(r, 2, QTableWidgetItem(p.area))

            it_d = QTableWidgetItem(str(p.tickets_debe_total))
            it_d.setTextAlignment(Qt.AlignCenter)
            self.tbl_policias.setItem(r, 3, it_d)

            it_p = QTableWidgetItem(str(p.tickets_pago_total))
            it_p.setTextAlignment(Qt.AlignCenter)
            it_p.setForeground(QColor("#10B981"))
            self.tbl_policias.setItem(r, 4, it_p)

            it_s = QTableWidgetItem(str(p.saldo_tickets_debe))
            it_s.setTextAlignment(Qt.AlignCenter)
            if p.saldo_tickets_debe > 0:
                it_s.setForeground(QColor("#EF4444"))
                it_s.setFont(QFont("Segoe UI", 9, QFont.Bold))
            else:
                it_s.setForeground(QColor("#10B981"))
            self.tbl_policias.setItem(r, 5, it_s)

            saldo_tap = getattr(p, "saldo_tapers_debe", 0)
            it_tap = QTableWidgetItem(f"{saldo_tap} tap" if saldo_tap > 0 else "0")
            it_tap.setTextAlignment(Qt.AlignCenter)
            if saldo_tap > 0:
                it_tap.setForeground(QColor("#FBBF24"))
                it_tap.setFont(QFont("Segoe UI", 9, QFont.Bold))
            else:
                it_tap.setForeground(QColor("#64748B"))
            self.tbl_policias.setItem(r, 6, it_tap)

            has_mod_debt = (p.saldo_tickets_debe > 0 or saldo_tap > 0)
            it_m = QTableWidgetItem("Solo Tk/Tap" if has_mod_debt else "Al día")
            it_m.setTextAlignment(Qt.AlignCenter)
            it_m.setForeground(QColor("#FBBF24" if has_mod_debt else "#64748B"))
            self.tbl_policias.setItem(r, 7, it_m)

            it_est = QTableWidgetItem(p.estado)
            it_est.setTextAlignment(Qt.AlignCenter)
            it_est.setForeground(QColor("#EF4444") if p.estado == "DEBE" else QColor("#10B981"))
            self.tbl_policias.setItem(r, 8, it_est)

        self.tbl_policias.blockSignals(False)
        self.tbl_policias.setUpdatesEnabled(True)

        if filtrados:
            self.tbl_policias.selectRow(selected_row)
            self._actualizar_ficha(filtrados[selected_row])
        else:
            self._limpiar_ficha()

    def _on_selection_changed(self):
        sel = self.tbl_policias.selectedItems()
        if not sel:
            return
        row = sel[0].row()
        if 0 <= row < len(self.visible_policias):
            self._actualizar_ficha(self.visible_policias[row])

    def _actualizar_ficha(self, p: ResumenCuentaPolicia):
        self.selected_policia = p
        self.lbl_ficha_nombre.setText(f"{p.apellidos}, {p.nombres}")
        self.lbl_ficha_meta.setText(f"Código: {p.codigo} | Área: {p.area} | Estado: {p.estado}")
        debe_tap = getattr(p, "tapers_debe_total", 0)
        pago_tap = getattr(p, "tapers_pago_total", 0)
        saldo_tap = getattr(p, "saldo_tapers_debe", 0)
        self._set_mini(self.card_debe, f"{p.tickets_debe_total} tk · {debe_tap} tap", "Sin efecto caja")
        self._set_mini(self.card_pago, f"{p.tickets_pago_total} tk · {pago_tap} tap", "Solo Tickets")
        self._set_mini(self.card_saldo, f"{p.saldo_tickets_debe} tk · {saldo_tap} tap", "Solo Tickets/Tapers")

        movs = self.cuenta_service.get_movimientos_by_policia(p.policia_id)
        self.tbl_historial.setUpdatesEnabled(False)
        self.tbl_historial.setRowCount(len(movs))
        self._historial_action_btns = []
        for r, m in enumerate(movs):
            es_anulado = (getattr(m, "estado", "ACTIVO") == "ANULADO")
            self.tbl_historial.setItem(r, 0, QTableWidgetItem(m.fecha))
            tipo_txt = ("⛔ ANULADO" if es_anulado else ("🔴 DEBE" if m.tipo_movimiento == "DEBE" else "🟢 PAGÓ"))
            it_t = QTableWidgetItem(tipo_txt)
            if es_anulado:
                it_t.setForeground(QColor("#94A3B8"))
            else:
                it_t.setForeground(QColor("#EF4444") if m.tipo_movimiento == "DEBE" else QColor("#10B981"))
            self.tbl_historial.setItem(r, 1, it_t)

            it_c = QTableWidgetItem(str(m.cantidad_tickets))
            it_c.setTextAlignment(Qt.AlignCenter)
            self.tbl_historial.setItem(r, 2, it_c)

            cant_tap = int(getattr(m, "cantidad_tapers", 0) or 0)
            it_tap = QTableWidgetItem(f"{cant_tap} tap" if cant_tap > 0 else "0")
            it_tap.setTextAlignment(Qt.AlignCenter)
            if cant_tap > 0:
                it_tap.setForeground(QColor("#FBBF24"))
                it_tap.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.tbl_historial.setItem(r, 3, it_tap)

            it_mo = QTableWidgetItem("Solo Tk/Tap" if m.tipo_movimiento == "DEBE" else "TICKETS")
            it_mo.setTextAlignment(Qt.AlignCenter)
            it_mo.setForeground(QColor("#A1A1AA"))
            self.tbl_historial.setItem(r, 4, it_mo)

            det = m.observacion or ("Compensación con Tickets" if m.tipo_movimiento == "PAGO" else "-")
            if es_anulado and m.motivo_anulacion:
                det = f"[ANULADO: {m.motivo_anulacion}] {det}"
            elif m.motivo_modificacion:
                det = f"{det} [Edit: {m.motivo_modificacion}]"
            self.tbl_historial.setItem(r, 5, QTableWidgetItem(det))

            if es_anulado:
                it_st = QTableWidgetItem("⛔ Anulado")
                it_st.setTextAlignment(Qt.AlignCenter)
                it_st.setForeground(QColor("#94A3B8"))
                self.tbl_historial.setItem(r, 6, it_st)
            else:
                act_w = QWidget()
                act_l = QHBoxLayout(act_w)
                act_l.setContentsMargins(2, 2, 2, 2)
                act_l.setSpacing(4)

                btn_edit = QPushButton("✏️")
                btn_edit.setToolTip("Editar este movimiento (requiere PIN de Caja 1 / Encargado y motivo)")
                btn_edit.setCursor(Qt.PointingHandCursor)
                btn_edit.setStyleSheet("""
                    QPushButton {
                        background-color: #18181B; color: #E4E4E7;
                        border: 1px solid #3F3F46; border-radius: 4px;
                        font-size: 11px; padding: 2px 6px;
                    }
                    QPushButton:hover { background-color: #27272A; border: 1px solid #EF4444; color: #FFFFFF; }
                """)
                btn_edit.clicked.connect(lambda _, mov=m: self._on_editar_movimiento(mov))
                btn_edit.setEnabled(not self._readonly_mode)
                self._historial_action_btns.append(btn_edit)
                act_l.addWidget(btn_edit)

                btn_anular = QPushButton("⛔")
                btn_anular.setToolTip("Anular movimiento dejando constancia en historial y auditoría")
                btn_anular.setCursor(Qt.PointingHandCursor)
                btn_anular.setStyleSheet("""
                    QPushButton {
                        background-color: #271214; color: #FCA5A5;
                        border: 1px solid #7F1D1D; border-radius: 4px;
                        font-size: 11px; padding: 2px 6px;
                    }
                    QPushButton:hover { background-color: #DC2626; color: #FFFFFF; }
                """)
                btn_anular.clicked.connect(lambda _, mov=m: self._on_anular_movimiento(mov))
                btn_anular.setEnabled(not self._readonly_mode)
                self._historial_action_btns.append(btn_anular)
                act_l.addWidget(btn_anular)
                self.tbl_historial.setCellWidget(r, 6, act_w)
        self.tbl_historial.setUpdatesEnabled(True)

    def _set_mini(self, card: QFrame, m_txt: str, s_txt: str):
        lm = card.findChild(QLabel, "main_val")
        ls = card.findChild(QLabel, "sub_val")
        if lm:
            lm.setText(m_txt)
        if ls:
            ls.setText(s_txt)

    def _limpiar_ficha(self):
        self.selected_policia = None
        self.lbl_ficha_nombre.setText("Sin policía seleccionado (o sin deudas pendientes 🎉)")
        self.lbl_ficha_meta.setText("Código: - | Área: -")
        self._set_mini(self.card_debe, "0 tk · 0 tap", "Sin efecto caja")
        self._set_mini(self.card_pago, "0 tk · 0 tap", "Solo Tickets")
        self._set_mini(self.card_saldo, "0 tk · 0 tap", "Sin dinero")
        self.tbl_historial.setRowCount(0)
        self._historial_action_btns = []

    def _on_abrir_historial_deudores(self):
        dlg = HistorialCobranzasDialog(
            cuenta_service=self.cuenta_service,
            parent=self,
            filtro_inicial="DEUDORES_ACTIVOS",
        )
        dlg.cobranza_actualizada.connect(self._on_historial_actualizado)
        dlg.exec()
        self.cargar_datos()

    def _on_historial_actualizado(self):
        self.cargar_datos()
        self.cobranza_actualizada.emit()

    def set_readonly_mode(self, readonly: bool):
        self._readonly_mode = bool(readonly)
        AccessController.apply_readonly_widgets(
            self._readonly_mode,
            buttons=[
                getattr(self, "btn_debe_tickets", None),
                getattr(self, "btn_debe_taper", None),
                getattr(self, "btn_pago_tickets", None),
                getattr(self, "btn_cobrar_lista", None),
                *getattr(self, "_historial_action_btns", []),
            ],
        )

    def _on_registrar_debe(self, solo_taper: bool = False):
        if not AccessController(db=self.cuenta_service.repo.db).ensure_write_access(
            self, "Registrar deuda de tickets/tapers en cobranzas", permiso="operar_diario"
        ):
            return
        if not self.selected_policia:
            if self.active_chip in ("DEUDA", "TAPERS"):
                QMessageBox.information(self, "Seleccionar Policía", "Cambia al filtro 'Todos los Policías' o busca por nombre para seleccionar a un policía y registrar una deuda.")
            else:
                QMessageBox.information(self, "Aviso", "Seleccione un policía en la lista primero.")
            return

        dlg = RegistrarDeudaTicketDialog(
            self.selected_policia,
            precio_defecto=self.precio_menu,
            parent=self,
            precio_taper_defecto=self.precio_taper,
            tickets_inicial=0 if solo_taper else 1,
            tapers_inicial=1 if solo_taper else 0,
        )
        if dlg.exec():
            data = dlg.get_data()
            from services.auth_service import AuthService
            actor = AuthService.get_active_user(self.cuenta_service.repo.db)
            ok, msg, _ = self.cuenta_service.registrar_deuda(
                policia_id=self.selected_policia.policia_id,
                fecha=data["fecha"],
                cantidad_tickets=data["cantidad_tickets"],
                precio_unitario=data["precio_unitario"],
                monto_total=data["monto_total"],
                observacion=data["observacion"],
                usuario=actor.username,
                rol=actor.rol,
                cantidad_tapers=data.get("cantidad_tapers", 0),
                precio_taper=data.get("precio_taper", self.precio_taper),
            )
            if ok:
                ToastManager.show_success(msg, self)
                self.cargar_datos()
                self.cobranza_actualizada.emit()
            else:
                ToastManager.show_warning(msg, self)

    def _on_registrar_pago(self):
        if not AccessController(db=self.cuenta_service.repo.db).ensure_write_access(
            self, "Registrar pago de tickets/tapers en cobranzas", permiso="operar_diario"
        ):
            return
        if not self.selected_policia:
            QMessageBox.information(self, "Aviso", "Seleccione un policía en la lista primero.")
            return

        dlg = RegistrarPagoCuentaDialog(
            self.selected_policia,
            precio_defecto=self.precio_menu,
            parent=self,
            precio_taper_defecto=self.precio_taper,
        )
        if dlg.exec():
            data = dlg.get_data()
            from services.auth_service import AuthService
            actor = AuthService.get_active_user(self.cuenta_service.repo.db)
            ok, msg, _ = self.cuenta_service.registrar_pago(
                policia_id=self.selected_policia.policia_id,
                fecha=data["fecha"],
                cantidad_tickets=data["cantidad_tickets"],
                monto_total=data["monto_total"],
                medio_pago=data["medio_pago"],
                observacion=data["observacion"],
                usuario=actor.username,
                rol=actor.rol,
                cantidad_tapers=data.get("cantidad_tapers", 0),
            )
            if ok:
                ToastManager.show_success(msg, self)
                self.cargar_datos()
                self.cobranza_actualizada.emit()
            else:
                ToastManager.show_warning(msg, self)

    def _on_cobrar_de_lista(self):
        if not AccessController(db=self.cuenta_service.repo.db).ensure_write_access(
            self, "Cobrar deuda desde lista de deudores", permiso="operar_diario"
        ):
            return
        dlg = CobrarDeudoresDialog(
            cuenta_service=self.cuenta_service,
            precio_menu=self.precio_menu,
            precio_taper=self.precio_taper,
            parent=self,
        )
        if dlg.exec() and dlg.pagos_registrados > 0:
            ToastManager.show_success(
                f"Se compensaron {dlg.pagos_registrados} deuda(s) con tickets/tapers.",
                self,
            )
            self.cargar_datos()
            self.cobranza_actualizada.emit()

    def _on_editar_movimiento(self, mov):
        if not self.selected_policia or not mov or not mov.id:
            return
        from services.auth_service import AuthService
        from backups.backup_manager import BackupManager
        auth = AuthService(db=self.cuenta_service.repo.db)
        actor = auth.require_permission(self, "editar_registros", f"Editar {mov.tipo_movimiento} #{mov.id} de {self.selected_policia.apellidos}")
        if not actor:
            return

        if mov.tipo_movimiento == "DEBE":
            dlg = RegistrarDeudaTicketDialog(
                self.selected_policia,
                precio_defecto=self.precio_menu,
                parent=self,
                movimiento=mov,
                precio_taper_defecto=self.precio_taper,
            )
            if dlg.exec():
                data = dlg.get_data()
                BackupManager(db=self.cuenta_service.repo.db).crear_backup_preventivo("editar_cobranza", usuario=actor.username, rol=actor.rol)
                ok, msg = self.cuenta_service.actualizar_movimiento(
                    mov_id=mov.id,
                    fecha=data["fecha"],
                    cantidad_tickets=data["cantidad_tickets"],
                    precio_unitario=data["precio_unitario"],
                    monto_total=data["monto_total"],
                    observacion=data["observacion"],
                    usuario=actor.username,
                    rol=actor.rol,
                    motivo=data.get("motivo"),
                    cantidad_tapers=data.get("cantidad_tapers", 0),
                    precio_taper=data.get("precio_taper", self.precio_taper),
                )
                if ok:
                    ToastManager.show_success(msg, self)
                    self.cargar_datos()
                    self.cobranza_actualizada.emit()
                else:
                    ToastManager.show_warning(msg, self)
        else:
            dlg = RegistrarPagoCuentaDialog(
                self.selected_policia,
                precio_defecto=self.precio_menu,
                parent=self,
                movimiento=mov,
                precio_taper_defecto=self.precio_taper,
            )
            if dlg.exec():
                data = dlg.get_data()
                BackupManager(db=self.cuenta_service.repo.db).crear_backup_preventivo("editar_cobranza", usuario=actor.username, rol=actor.rol)
                ok, msg = self.cuenta_service.actualizar_movimiento(
                    mov_id=mov.id,
                    fecha=data["fecha"],
                    cantidad_tickets=data["cantidad_tickets"],
                    precio_unitario=self.precio_menu,
                    monto_total=data["monto_total"],
                    medio_pago=data["medio_pago"],
                    observacion=data["observacion"],
                    usuario=actor.username,
                    rol=actor.rol,
                    motivo=data.get("motivo"),
                    cantidad_tapers=data.get("cantidad_tapers", 0),
                    precio_taper=self.precio_taper,
                )
                if ok:
                    ToastManager.show_success(msg, self)
                    self.cargar_datos()
                    self.cobranza_actualizada.emit()
                else:
                    ToastManager.show_warning(msg, self)

    def _on_anular_movimiento(self, mov):
        if not self.selected_policia or not mov or not mov.id:
            return
        from services.auth_service import AuthService
        from views.dialogs.motivo_dialog import MotivoDialog
        auth = AuthService(db=self.cuenta_service.repo.db)
        actor = auth.require_permission(self, "anular_registros", f"Anular {mov.tipo_movimiento} #{mov.id} de {self.selected_policia.apellidos}")
        if not actor:
            return

        dlg = MotivoDialog(
            titulo=f"⛔ Anular {mov.tipo_movimiento} #{mov.id}",
            descripcion=(
                f"¿Anular {mov.tipo_movimiento} de {mov.cantidad_tickets} ticket(s) / {getattr(mov, 'cantidad_tapers', 0)} taper(s) "
                f"para {self.selected_policia.apellidos}, {self.selected_policia.nombres}?\n\n"
                "El movimiento dejará de sumar al saldo, pero permanecerá visible en el Historial y en Auditoría."
            ),
            color="#DC2626",
            parent=self
        )
        if dlg.exec():
            ok, msg = self.cuenta_service.anular_movimiento(
                mov_id=mov.id,
                motivo=dlg.get_motivo(),
                usuario=actor.username,
                rol=actor.rol,
                crear_backup=True
            )
            if ok:
                ToastManager.show_success(msg, self)
                self.cargar_datos()
                self.cobranza_actualizada.emit()
            else:
                ToastManager.show_warning(msg, self)

    def _on_cobrar_de_lista(self):
        if not AccessController(db=self.cuenta_service.repo.db).ensure_write_access(
            self, "Cobrar deuda desde lista de deudores", permiso="operar_diario"
        ):
            return
        dlg = CobrarDeudoresDialog(
            cuenta_service=self.cuenta_service,
            precio_menu=self.precio_menu,
            precio_taper=self.precio_taper,
            parent=self,
        )
        if dlg.exec() and dlg.pagos_registrados > 0:
            ToastManager.show_success(
                f"Se compensaron {dlg.pagos_registrados} deuda(s) con tickets/tapers.",
                self,
            )
            self.cargar_datos()
            self.cobranza_actualizada.emit()

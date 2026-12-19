from typing import Optional, List
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QLineEdit,
    QButtonGroup, QFrame, QApplication
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication

from models.cuenta_ticket import MovimientoTicket
from services.cuenta_ticket_service import CuentaTicketService
from views.components.toast import ToastManager
from views.components.dialog_helper import ajustar_dialogo_a_pantalla


class HistorialCobranzasDialog(QDialog):
    """
    Modal de Historial Permanente e Inmutable de Quién Debe y Quién Pagó Tickets.
    Regla estricta: Los registros de este historial NO SE PUEDEN BORRAR.
    """
    def __init__(self, cuenta_service: Optional[CuentaTicketService] = None, parent=None):
        super().__init__(parent)
        self.cuenta_service = cuenta_service or CuentaTicketService()
        self.active_tipo = "TODOS"
        self.movimientos: List[MovimientoTicket] = []
        self.setWindowTitle("📜 Historial Permanente: Quién Debe y Quién Pagó Tickets (No Borrable)")
        self.setModal(True)
        self._init_ui()
        self._cargar_historial()
        ajustar_dialogo_a_pantalla(self, min_w=860, min_h=560)

    def _init_ui(self):
        self.setStyleSheet("""
            QDialog {
                background-color: #0A0A0A;
                color: #FFFFFF;
            }
            QTableWidget {
                background-color: #121212;
                gridline-color: #27272A;
                border: 1px solid #262626;
                border-radius: 8px;
                color: #F4F4F5;
            }
            QHeaderView::section {
                background-color: #18181B;
                color: #FFFFFF;
                font-weight: 800;
                font-size: 12px;
                padding: 8px;
                border: none;
                border-bottom: 2px solid #DC2626;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        # Header
        hdr = QHBoxLayout()
        lbl_t = QLabel("📜 HISTORIAL DE QUIÉN DEBE Y QUIÉN PAGÓ TICKETS")
        lbl_t.setWordWrap(True)
        lbl_t.setStyleSheet("font-size: 17px; font-weight: 900; color: #FFFFFF;")
        hdr.addWidget(lbl_t, 1)

        badge_lock = QLabel("🔒 INMUTABLE — NO SE PUEDE BORRAR")
        badge_lock.setStyleSheet("""
            background-color: #271214;
            color: #F87171;
            border: 1px solid #DC2626;
            border-radius: 6px;
            padding: 5px 12px;
            font-size: 11px;
            font-weight: 800;
        """)
        hdr.addWidget(badge_lock)
        layout.addLayout(hdr)

        # Info lock notice
        notice = QLabel("ℹ️ <b>Auditoría Permanente:</b> Aquí queda registrado para siempre cada ticket fiado (<b>DEBE</b>) y cada cobranza recibida (<b>PAGÓ</b>), incluso después de que el deudor pague y salga de la lista de deudores activos.")
        notice.setWordWrap(True)
        notice.setStyleSheet("background-color: #141414; color: #D4D4D8; padding: 8px 12px; border-radius: 6px; border: 1px solid #27272A; font-size: 12px;")
        layout.addWidget(notice)

        # Search + Filter row
        bar = QHBoxLayout()
        bar.setSpacing(8)

        self.txt_buscar = QLineEdit()
        self.txt_buscar.setPlaceholderText("🔍 Buscar por nombre, apellidos, código o detalle...")
        self.txt_buscar.setStyleSheet("""
            QLineEdit {
                background-color: #18181B;
                color: #FFFFFF;
                border: 1px solid #3F3F46;
                border-radius: 6px;
                padding: 7px 12px;
                font-size: 13px;
            }
            QLineEdit:focus {
                border: 1px solid #DC2626;
            }
        """)
        self.txt_buscar.textChanged.connect(self._cargar_historial)
        bar.addWidget(self.txt_buscar, 3)

        self.tipo_group = QButtonGroup(self)
        self.tipo_group.setExclusive(True)
        for idx, (label, key) in enumerate([
            ("📋 Todos", "TODOS"),
            ("🔴 Quién Debe / Debió", "DEBE"),
            ("🟢 Quién Pagó", "PAGO")
        ]):
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            if key == "TODOS":
                btn.setChecked(True)
            btn.setStyleSheet("""
                QPushButton {
                    background-color: #18181B;
                    color: #A1A1AA;
                    border: 1px solid #27272A;
                    border-radius: 6px;
                    padding: 6px 9px;
                    font-size: 12px;
                    font-weight: 700;
                }
                QPushButton:hover {
                    color: #FFFFFF;
                    border-color: #DC2626;
                }
                QPushButton:checked {
                    background-color: #DC2626;
                    color: #FFFFFF;
                    border-color: #EF4444;
                }
            """)
            btn.clicked.connect(lambda _, k=key: self._on_tipo_changed(k))
            self.tipo_group.addButton(btn, idx)
            bar.addWidget(btn)

        layout.addLayout(bar)

        # KPI summary row
        kpi_row = QHBoxLayout()
        self.lbl_tot_reg = QLabel("0 registros")
        self.lbl_tot_debe = QLabel("0 tk (S/ 0.00)")
        self.lbl_tot_pago = QLabel("0 tk (S/ 0.00)")

        kpi_row.addWidget(self._create_kpi("TOTAL MOVIMIENTOS", self.lbl_tot_reg, "#F87171"))
        kpi_row.addWidget(self._create_kpi("HISTÓRICO REGISTRADO COMO DEBE", self.lbl_tot_debe, "#EF4444"))
        kpi_row.addWidget(self._create_kpi("HISTÓRICO REGISTRADO COMO PAGÓ", self.lbl_tot_pago, "#10B981"))
        layout.addLayout(kpi_row)

        # Read-only immutable table (NO delete buttons, NO edit triggers)
        self.table = QTableWidget()
        headers = [
            "Fecha Mov.", "Tipo", "Código", "Policía / Efectivo", "Área",
            "Tickets", "Tapers", "Monto (S/)", "Medio Pago", "Estado", "Observación / Motivo", "Registrado el"
        ]
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(8, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(9, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(10, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(11, QHeaderView.ResizeToContents)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        layout.addWidget(self.table)

        # Footer buttons
        footer = QHBoxLayout()
        btn_wa = QPushButton("📲 Copiar Resumen a WhatsApp")
        btn_wa.setCursor(Qt.PointingHandCursor)
        btn_wa.setStyleSheet("background-color: #047857; color: #FFFFFF; font-weight: 800; padding: 8px 16px; border-radius: 6px;")
        btn_wa.clicked.connect(self._copiar_whatsapp)
        footer.addWidget(btn_wa)

        footer.addStretch()

        btn_cerrar = QPushButton("Cerrar")
        btn_cerrar.setCursor(Qt.PointingHandCursor)
        btn_cerrar.setStyleSheet("background-color: #18181B; color: #FFFFFF; border: 1px solid #3F3F46; font-weight: 700; padding: 8px 18px; border-radius: 6px;")
        btn_cerrar.clicked.connect(self.accept)
        footer.addWidget(btn_cerrar)
        layout.addLayout(footer)

    def _create_kpi(self, title: str, lbl_val: QLabel, color: str) -> QFrame:
        f = QFrame()
        f.setStyleSheet(f"background: #111827; border: 1px solid #1F2937; border-left: 4px solid {color}; border-radius: 6px; padding: 6px;")
        l = QVBoxLayout(f)
        l.setContentsMargins(10, 6, 10, 6)
        l.setSpacing(2)
        t = QLabel(title)
        t.setWordWrap(True)
        t.setStyleSheet("color: #94A3B8; font-size: 10px; font-weight: 800;")
        lbl_val.setStyleSheet(f"color: {color}; font-size: 15px; font-weight: 900;")
        l.addWidget(t)
        l.addWidget(lbl_val)
        return f

    def _on_tipo_changed(self, key: str):
        self.active_tipo = key
        self._cargar_historial()

    def _cargar_historial(self):
        busqueda = self.txt_buscar.text().strip() or None
        tipo = None if self.active_tipo == "TODOS" else self.active_tipo
        self.movimientos = self.cuenta_service.get_historial_completo(tipo=tipo, busqueda=busqueda)

        self.table.setRowCount(len(self.movimientos))
        debe_tk = 0
        debe_m = 0.0
        pago_tk = 0
        pago_m = 0.0

        for r, m in enumerate(self.movimientos):
            self.table.setItem(r, 0, QTableWidgetItem(m.fecha))

            es_debe = (m.tipo_movimiento == "DEBE")
            es_anulado = (getattr(m, "estado", "ACTIVO") == "ANULADO")
            if not es_anulado:
                if es_debe:
                    debe_tk += m.cantidad_tickets
                    debe_m += m.monto_total
                else:
                    pago_tk += m.cantidad_tickets
                    pago_m += m.monto_total

            it_tipo = QTableWidgetItem("🔴 DEBE" if es_debe else "🟢 PAGÓ")
            it_tipo.setFont(QFont("Segoe UI", 9, QFont.Bold))
            it_tipo.setForeground(QColor("#EF4444") if es_debe else QColor("#10B981"))
            it_tipo.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(r, 1, it_tipo)

            self.table.setItem(r, 2, QTableWidgetItem(m.policia_codigo or "-"))
            self.table.setItem(r, 3, QTableWidgetItem(m.policia_nombre_completo))
            self.table.setItem(r, 4, QTableWidgetItem(m.policia_area or "-"))

            it_tk = QTableWidgetItem(str(m.cantidad_tickets))
            it_tk.setTextAlignment(Qt.AlignCenter)
            it_tk.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table.setItem(r, 5, it_tk)

            cant_tap = int(getattr(m, "cantidad_tapers", 0) or 0)
            it_tap = QTableWidgetItem(f"{cant_tap} tap" if cant_tap > 0 else "0")
            it_tap.setTextAlignment(Qt.AlignCenter)
            if cant_tap > 0:
                it_tap.setForeground(QColor("#FBBF24"))
                it_tap.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table.setItem(r, 6, it_tap)

            it_mo = QTableWidgetItem(f"S/ {m.monto_total:,.2f}")
            it_mo.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(r, 7, it_mo)

            medio = "-" if es_debe else (m.medio_pago or "EFECTIVO")
            self.table.setItem(r, 8, QTableWidgetItem(medio))

            it_est = QTableWidgetItem("⛔ ANULADO" if es_anulado else "✅ ACTIVO")
            it_est.setTextAlignment(Qt.AlignCenter)
            it_est.setForeground(QColor("#F87171") if es_anulado else QColor("#10B981"))
            self.table.setItem(r, 9, it_est)

            obs_parts = [m.observacion] if m.observacion else []
            if es_anulado and m.motivo_anulacion:
                obs_parts.append(f"Motivo anulación: {m.motivo_anulacion}")
            elif m.motivo_modificacion:
                obs_parts.append(f"Editado: {m.motivo_modificacion}")
            self.table.setItem(r, 10, QTableWidgetItem(" | ".join(obs_parts) or "-"))
            self.table.setItem(r, 11, QTableWidgetItem(m.fecha_registro or "-"))

        self.lbl_tot_reg.setText(f"{len(self.movimientos)} movimientos")
        self.lbl_tot_debe.setText(f"{debe_tk} tk (S/ {debe_m:,.2f})")
        self.lbl_tot_pago.setText(f"{pago_tk} tk (S/ {pago_m:,.2f})")

    def _copiar_whatsapp(self):
        lines = ["📜 *HISTORIAL PERMANENTE DE DEUDAS Y PAGOS PNP — LA PROVINCIAL*"]
        for m in self.movimientos[:40]:
            tag = "🔴 DEBE" if m.tipo_movimiento == "DEBE" else f"🟢 PAGÓ ({m.medio_pago or 'EFECTIVO'})"
            cant_tap = int(getattr(m, "cantidad_tapers", 0) or 0)
            tap_txt = f" + {cant_tap} tap" if cant_tap > 0 else ""
            lines.append(f"• {m.fecha} | {tag} | {m.policia_nombre_completo}: {m.cantidad_tickets} tk{tap_txt} (S/ {m.monto_total:.2f})")
        if len(self.movimientos) > 40:
            lines.append(f"... y {len(self.movimientos) - 40} registros más.")
        QApplication.clipboard().setText("\n".join(lines))
        ToastManager.show_success("¡Historial copiado al portapapeles para WhatsApp!", self)

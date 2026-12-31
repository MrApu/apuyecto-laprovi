from typing import Optional, List
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QLineEdit,
    QButtonGroup, QFrame, QApplication
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication

from models.cuenta_ticket import MovimientoTicket
from services.cuenta_ticket_service import CuentaTicketService
from controllers.access_controller import AccessController
from views.components.toast import ToastManager
from views.components.dialog_helper import ajustar_dialogo_a_pantalla


class HistorialCobranzasDialog(QDialog):
    """
    Modal de Historial Permanente e Inmutable de Quién Debe y Quién Pagó (Solo Tickets y Tapers).
    - Permite consultar inmediatamente las personas que DEBEN ahora (se actualiza al momento que pagan)
      y revisar el historial completo no borrable.
    """
    cobranza_actualizada = Signal()

    def __init__(self, cuenta_service: Optional[CuentaTicketService] = None, parent=None, filtro_inicial: str = "TODOS"):
        super().__init__(parent)
        self.cuenta_service = cuenta_service or CuentaTicketService()
        val_ini = str(filtro_inicial or "TODOS").upper()
        self.active_tipo = val_ini if val_ini in ("TODOS", "DEUDORES_ACTIVOS", "DEBE", "PAGO") else "TODOS"
        self.movimientos: List[MovimientoTicket] = []
        self.deudores_activos = []
        self.setWindowTitle("📜 Historial Permanente: Quién Debe y Quién Pagó (Solo Tickets y Tapers)")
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
            ("🚨 Quiénes Deben Ahora", "DEUDORES_ACTIVOS"),
            ("🔴 Quién Debe / Debió", "DEBE"),
            ("🟢 Quién Pagó", "PAGO")
        ]):
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            if key == self.active_tipo:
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
        self.lbl_tot_debe = QLabel("0 tk · 0 tap")
        self.lbl_tot_pago = QLabel("0 tk · 0 tap")

        kpi_row.addWidget(self._create_kpi("REGISTROS MOSTRADOS", self.lbl_tot_reg, "#F87171"))
        kpi_row.addWidget(self._create_kpi("HISTÓRICO REGISTRADO COMO DEBE", self.lbl_tot_debe, "#EF4444"))
        kpi_row.addWidget(self._create_kpi("HISTÓRICO COMPENSADO (PAGÓ)", self.lbl_tot_pago, "#10B981"))
        layout.addLayout(kpi_row)

        # Read-only immutable table (NO delete buttons, NO edit triggers)
        self.table = QTableWidget()
        headers = [
            "Fecha Mov.", "Tipo", "Código", "Policía / Efectivo", "Área",
            "Tickets", "Tapers", "Efecto Caja", "Modalidad", "Estado", "Observación / Motivo", "Registrado el"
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

        self.btn_refrescar = QPushButton("🔄 Refrescar")
        self.btn_refrescar.setToolTip("Actualizar inmediatamente la lista de deudores e historial")
        self.btn_refrescar.setCursor(Qt.PointingHandCursor)
        self.btn_refrescar.setStyleSheet("background-color: #1F2937; color: #FFFFFF; border: 1px solid #374151; font-weight: 700; padding: 8px 14px; border-radius: 6px;")
        self.btn_refrescar.clicked.connect(self._cargar_historial)
        footer.addWidget(self.btn_refrescar)

        self.btn_cobrar_pendientes = QPushButton("🎫 Registrar Pago (Tickets/Tapers)")
        self.btn_cobrar_pendientes.setToolTip("Señalar quiénes pagan Tickets o Tapers para actualizar la deuda en el acto")
        self.btn_cobrar_pendientes.setCursor(Qt.PointingHandCursor)
        self.btn_cobrar_pendientes.setStyleSheet("background-color: #065F46; color: #FFFFFF; border: 1px solid #10B981; font-weight: 800; padding: 8px 14px; border-radius: 6px;")
        self.btn_cobrar_pendientes.clicked.connect(self._abrir_cobrar_deudores)
        is_guest = AccessController(db=self.cuenta_service.repo.db).is_guest_readonly()
        self.btn_cobrar_pendientes.setEnabled(not is_guest)
        footer.addWidget(self.btn_cobrar_pendientes)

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

    def _abrir_cobrar_deudores(self):
        if not AccessController(db=self.cuenta_service.repo.db).ensure_write_access(
            self, "Registrar pago de tickets/tapers", permiso="operar_diario"
        ):
            return
        from views.dialogs.cobrar_deudores_dialog import CobrarDeudoresDialog
        dlg = CobrarDeudoresDialog(cuenta_service=self.cuenta_service, parent=self)
        if dlg.exec() and dlg.pagos_registrados > 0:
            self._cargar_historial()
            self.cobranza_actualizada.emit()
            ToastManager.show_success(
                f"Se actualizaron {dlg.pagos_registrados} pago(s) en tickets/tapers.", self
            )

    def _cargar_historial(self):
        busqueda = self.txt_buscar.text().strip() or None
        if self.active_tipo == "DEUDORES_ACTIVOS":
            self.deudores_activos = self.cuenta_service.get_deudores_activos(busqueda=busqueda)
            pend_map = self.cuenta_service.get_deudas_pendientes_por_fecha()
            fechas_por_pol = {}
            for f, items in sorted(pend_map.items()):
                for it in items:
                    fechas_por_pol.setdefault(it["policia_id"], []).append(f)

            self.table.setRowCount(len(self.deudores_activos))
            tot_tk_act = 0
            tot_tap_act = 0
            for r, d in enumerate(self.deudores_activos):
                fechas_list = fechas_por_pol.get(d.policia_id, [])
                fecha_lbl = fechas_list[0] if len(fechas_list) == 1 else (f"{fechas_list[0]}..{fechas_list[-1]}" if fechas_list else "-")
                self.table.setItem(r, 0, QTableWidgetItem(fecha_lbl))

                it_tipo = QTableWidgetItem("🚨 DEBE")
                it_tipo.setFont(QFont("Segoe UI", 9, QFont.Bold))
                it_tipo.setForeground(QColor("#EF4444"))
                it_tipo.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(r, 1, it_tipo)

                self.table.setItem(r, 2, QTableWidgetItem(d.codigo or "-"))
                self.table.setItem(r, 3, QTableWidgetItem(f"{d.apellidos}, {d.nombres}"))
                self.table.setItem(r, 4, QTableWidgetItem(d.area or "-"))

                tk_pend = max(0, int(d.saldo_tickets_debe or 0))
                tap_pend = max(0, int(getattr(d, "saldo_tapers_debe", 0) or 0))
                tot_tk_act += tk_pend
                tot_tap_act += tap_pend

                it_tk = QTableWidgetItem(str(tk_pend))
                it_tk.setTextAlignment(Qt.AlignCenter)
                it_tk.setFont(QFont("Segoe UI", 9, QFont.Bold))
                self.table.setItem(r, 5, it_tk)

                it_tap = QTableWidgetItem(f"{tap_pend} tap" if tap_pend > 0 else "0")
                it_tap.setTextAlignment(Qt.AlignCenter)
                if tap_pend > 0:
                    it_tap.setForeground(QColor("#FBBF24"))
                    it_tap.setFont(QFont("Segoe UI", 9, QFont.Bold))
                self.table.setItem(r, 6, it_tap)

                self.table.setItem(r, 7, QTableWidgetItem("No afecta caja"))
                self.table.setItem(r, 8, QTableWidgetItem("Solo Tk / Tap"))
                it_est = QTableWidgetItem("⏳ PENDIENTE")
                it_est.setTextAlignment(Qt.AlignCenter)
                it_est.setForeground(QColor("#F59E0B"))
                self.table.setItem(r, 9, it_est)
                self.table.setItem(r, 10, QTableWidgetItem(f"{len(fechas_list)} fecha(s) con deuda"))
                self.table.setItem(r, 11, QTableWidgetItem("-"))

            self.lbl_tot_reg.setText(f"{len(self.deudores_activos)} deudores activos")
            self.lbl_tot_debe.setText(f"{tot_tk_act} tk · {tot_tap_act} tap pendientes")
            all_pagos = self.cuenta_service.get_historial_completo(tipo="PAGO", busqueda=busqueda)
            pago_tk_all = sum(m.cantidad_tickets for m in all_pagos if getattr(m, "estado", "ACTIVO") != "ANULADO")
            pago_tap_all = sum(int(getattr(m, "cantidad_tapers", 0) or 0) for m in all_pagos if getattr(m, "estado", "ACTIVO") != "ANULADO")
            self.lbl_tot_pago.setText(f"{pago_tk_all} tk · {pago_tap_all} tap")
            return

        tipo = None if self.active_tipo == "TODOS" else self.active_tipo
        self.movimientos = self.cuenta_service.get_historial_completo(tipo=tipo, busqueda=busqueda)
        self.deudores_activos = self.cuenta_service.get_deudores_activos(busqueda=busqueda)

        self.table.setRowCount(len(self.movimientos))
        debe_tk = 0
        debe_tap = 0
        pago_tk = 0
        pago_tap = 0

        for r, m in enumerate(self.movimientos):
            self.table.setItem(r, 0, QTableWidgetItem(m.fecha))

            es_debe = (m.tipo_movimiento == "DEBE")
            es_anulado = (getattr(m, "estado", "ACTIVO") == "ANULADO")
            cant_tap = int(getattr(m, "cantidad_tapers", 0) or 0)
            if not es_anulado:
                if es_debe:
                    debe_tk += m.cantidad_tickets
                    debe_tap += cant_tap
                else:
                    pago_tk += m.cantidad_tickets
                    pago_tap += cant_tap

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

            it_tap = QTableWidgetItem(f"{cant_tap} tap" if cant_tap > 0 else "0")
            it_tap.setTextAlignment(Qt.AlignCenter)
            if cant_tap > 0:
                it_tap.setForeground(QColor("#FBBF24"))
                it_tap.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table.setItem(r, 6, it_tap)

            it_mo = QTableWidgetItem("No afecta caja")
            it_mo.setTextAlignment(Qt.AlignCenter)
            it_mo.setForeground(QColor("#94A3B8"))
            self.table.setItem(r, 7, it_mo)

            medio = "Solo Tk/Tap" if es_debe else "TICKETS"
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

        self.lbl_tot_reg.setText(f"{len(self.movimientos)} movimientos ({len(self.deudores_activos)} deudores activos)")
        self.lbl_tot_debe.setText(f"{debe_tk} tk · {debe_tap} tap")
        self.lbl_tot_pago.setText(f"{pago_tk} tk · {pago_tap} tap")

    def _copiar_whatsapp(self):
        if self.active_tipo == "DEUDORES_ACTIVOS":
            lines = ["🚨 *PERSONAS QUE DEBEN ACTUALMENTE (TICKETS Y TAPERS) — LA PROVINCIAL*"]
            for d in self.deudores_activos[:60]:
                tap_p = int(getattr(d, "saldo_tapers_debe", 0) or 0)
                partes = []
                if d.saldo_tickets_debe > 0:
                    partes.append(f"{d.saldo_tickets_debe} tk")
                if tap_p > 0:
                    partes.append(f"{tap_p} tap")
                lines.append(f"• {d.apellidos}, {d.nombres}: {' + '.join(partes)}")
            if not self.deudores_activos:
                lines.append("• Sin deudores pendientes.")
        else:
            lines = ["📜 *HISTORIAL PERMANENTE DE DEUDAS Y PAGOS PNP (SOLO TICKETS/TAPERS) — LA PROVINCIAL*"]
            for m in self.movimientos[:40]:
                tag = "🔴 DEBE" if m.tipo_movimiento == "DEBE" else "🟢 PAGÓ (TICKETS)"
                cant_tap = int(getattr(m, "cantidad_tapers", 0) or 0)
                tap_txt = f" + {cant_tap} tap" if cant_tap > 0 else ""
                lines.append(f"• {m.fecha} | {tag} | {m.policia_nombre_completo}: {m.cantidad_tickets} tk{tap_txt}")
            if len(self.movimientos) > 40:
                lines.append(f"... y {len(self.movimientos) - 40} registros más.")
        QApplication.clipboard().setText("\n".join(lines))
        ToastManager.show_success("¡Historial copiado al portapapeles para WhatsApp!", self)

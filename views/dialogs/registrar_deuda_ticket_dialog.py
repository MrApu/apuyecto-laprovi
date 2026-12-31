from typing import Optional
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QSpinBox, QDoubleSpinBox, QLineEdit, QDateEdit, QFrame, QMessageBox
)
from PySide6.QtCore import Qt, QDate
from models.cuenta_ticket import ResumenCuentaPolicia, MovimientoTicket
from views.styles.theme import ARROW_QSS

class RegistrarDeudaTicketDialog(QDialog):
    def __init__(
        self,
        policia: ResumenCuentaPolicia,
        precio_defecto: float = 12.0,
        parent=None,
        movimiento: Optional[MovimientoTicket] = None,
        precio_taper_defecto: float = 1.0,
        tickets_inicial: Optional[int] = None,
        tapers_inicial: int = 0,
    ):
        super().__init__(parent)
        self.policia = policia
        self.precio_defecto = precio_defecto
        self.precio_taper_defecto = max(0.0, float(precio_taper_defecto or 0.0))
        self.tickets_inicial = 1 if tickets_inicial is None else max(0, int(tickets_inicial))
        self.tapers_inicial = max(0, int(tapers_inicial or 0))
        self.movimiento = movimiento
        is_edit = self.movimiento is not None
        titulo_prefix = "✏️ Editar Deuda (Tickets / Tapers)" if is_edit else "🔴 Registrar Deuda (Tickets / Tapers del Día)"
        self.setWindowTitle(f"{titulo_prefix} — {policia.apellidos}, {policia.nombres}")
        self.setMinimumWidth(430)
        self.setStyleSheet("""
            QDialog {
                background-color: #0A0A0A;
                color: #FFFFFF;
            }
            QLabel {
                color: #E4E4E7;
                font-size: 13px;
            }
            QLineEdit, QSpinBox, QDoubleSpinBox, QDateEdit {
                background-color: #18181B;
                color: #FFFFFF;
                border: 1px solid #27272A;
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 13px;
            }
            QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus {
                border: 1px solid #DC2626;
            }
        """ + ARROW_QSS)
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        # Card de información del policía
        card = QFrame()
        card.setStyleSheet("background-color: #18181B; border-left: 4px solid #DC2626; border-radius: 6px; padding: 10px;")
        l_info = QVBoxLayout(card)
        l_info.setSpacing(4)
        
        lbl_nom = QLabel(f"<b>{self.policia.apellidos}, {self.policia.nombres}</b>")
        lbl_nom.setStyleSheet("font-size: 15px; color: #FFFFFF; font-weight: bold;")
        lbl_det = QLabel(f"Código: {self.policia.codigo} | Área: {self.policia.area}")
        lbl_det.setStyleSheet("font-size: 12px; color: #A1A1AA;")
        saldo_tap = getattr(self.policia, "saldo_tapers_debe", 0)
        lbl_saldo = QLabel(
            f"Deuda actual acumulada: <b style='color:#EF4444;'>{self.policia.saldo_tickets_debe} tickets"
            f" · <span style='color:#FBBF24;'>{saldo_tap} tapers</span></b> "
            "<span style='color:#A1A1AA; font-size:11px;'>(Solo Tickets/Tapers — sin dinero)</span>"
        )
        lbl_saldo.setWordWrap(True)
        
        l_info.addWidget(lbl_nom)
        l_info.addWidget(lbl_det)
        l_info.addWidget(lbl_saldo)
        layout.addWidget(card)

        # Fecha
        lbl_f = QLabel("Fecha de Registro / Entrega:")
        layout.addWidget(lbl_f)
        self.dt_fecha = QDateEdit()
        self.dt_fecha.setCalendarPopup(True)
        self.dt_fecha.setDisplayFormat("yyyy-MM-dd")
        self.dt_fecha.setDate(QDate.currentDate())
        layout.addWidget(self.dt_fecha)

        # Cantidad de tickets y tapers del día que debe
        row_cant = QHBoxLayout()
        col_tk = QVBoxLayout()
        col_tk.addWidget(QLabel("Cantidad de Tickets que DEBE:"))
        self.spn_tickets = QSpinBox()
        self.spn_tickets.setRange(0, 9999)
        self.spn_tickets.setValue(self.tickets_inicial)
        self.spn_tickets.valueChanged.connect(self._recalc_monto)
        col_tk.addWidget(self.spn_tickets)
        row_cant.addLayout(col_tk, 1)

        col_tap = QVBoxLayout()
        col_tap.addWidget(QLabel("📦 Tapers que DEBE (del Día):"))
        self.spn_tapers = QSpinBox()
        self.spn_tapers.setRange(0, 9999)
        self.spn_tapers.setSuffix(" tap")
        self.spn_tapers.setValue(self.tapers_inicial)
        self.spn_tapers.valueChanged.connect(self._recalc_monto)
        col_tap.addWidget(self.spn_tapers)
        row_cant.addLayout(col_tap, 1)
        layout.addLayout(row_cant)

        quick_row = QHBoxLayout()
        btn_only_taper = QPushButton("📦 Solo 1 Taper del Día (0 tk)")
        btn_only_taper.setCursor(Qt.PointingHandCursor)
        btn_only_taper.setStyleSheet("background-color: #451A03; color: #FDE68A; border: 1px solid #B45309; border-radius: 5px; padding: 5px 10px; font-size: 11px; font-weight: bold;")
        btn_only_taper.clicked.connect(self._preset_solo_taper)
        quick_row.addWidget(btn_only_taper)

        btn_plus_taper = QPushButton("+1 Taper")
        btn_plus_taper.setCursor(Qt.PointingHandCursor)
        btn_plus_taper.setStyleSheet("background-color: #18181B; color: #FBBF24; border: 1px solid #3F3F46; border-radius: 5px; padding: 5px 10px; font-size: 11px; font-weight: bold;")
        btn_plus_taper.clicked.connect(lambda: self.spn_tapers.setValue(self.spn_tapers.value() + 1))
        quick_row.addWidget(btn_plus_taper)
        quick_row.addStretch()
        layout.addLayout(quick_row)

        # Campos internos ocultos (la deuda es exclusivamente en Tickets y Tapers, sin dinero en caja)
        lbl_precio = QLabel("Precio Unitario (S/):")
        lbl_precio.hide()
        self.spn_precio = QDoubleSpinBox()
        self.spn_precio.setRange(0.0, 999.0)
        self.spn_precio.setValue(self.precio_defecto)
        self.spn_precio.setPrefix("S/ ")
        self.spn_precio.valueChanged.connect(self._recalc_monto)
        self.spn_precio.hide()

        lbl_tot_p = QLabel("Total Deuda (S/):")
        lbl_tot_p.hide()
        self.spn_total = QDoubleSpinBox()
        self.spn_total.setRange(0.0, 999999.0)
        self.spn_total.setValue(round(self.tickets_inicial * self.precio_defecto + self.tapers_inicial * self.precio_taper_defecto, 2))
        self.spn_total.setPrefix("S/ ")
        self.spn_total.hide()

        lbl_info_solo = QLabel("ℹ️ La deuda y su cancelación son exclusivamente en Tickets y/o Tapers (no afecta dinero entregado).")
        lbl_info_solo.setWordWrap(True)
        lbl_info_solo.setStyleSheet("color: #A1A1AA; font-size: 11px; background-color: #18181B; padding: 6px 10px; border-radius: 5px;")
        layout.addWidget(lbl_info_solo)

        # Observación
        lbl_obs = QLabel("Concepto / Observación (opcional):")
        layout.addWidget(lbl_obs)
        self.txt_obs = QLineEdit()
        self.txt_obs.setPlaceholderText("Ej: 1 taper del día / 5 tickets fiados para almuerzo")
        layout.addWidget(self.txt_obs)

        # Motivo obligatorio cuando se edita un registro existente
        self.txt_motivo = QLineEdit()
        self.txt_motivo.setPlaceholderText("Motivo obligatorio de la corrección (para auditoría)")
        if self.movimiento:
            layout.addWidget(QLabel("Motivo de Corrección (* obligatorio):"))
            layout.addWidget(self.txt_motivo)

        # Botones
        btn_box = QHBoxLayout()
        btn_box.setSpacing(10)

        btn_cancelar = QPushButton("Cancelar")
        btn_cancelar.setCursor(Qt.PointingHandCursor)
        btn_cancelar.setStyleSheet("background-color: #27272A; color: #FFFFFF; border-radius: 6px; padding: 8px 16px;")
        btn_cancelar.clicked.connect(self.reject)
        btn_box.addWidget(btn_cancelar)

        btn_guardar_txt = "💾 Guardar Cambios" if self.movimiento else "🔴 Registrar Deuda"
        btn_guardar = QPushButton(btn_guardar_txt)
        btn_guardar.setCursor(Qt.PointingHandCursor)
        btn_guardar.setStyleSheet("background-color: #DC2626; color: #FFFFFF; font-weight: bold; border-radius: 6px; padding: 8px 16px;")
        btn_guardar.clicked.connect(self._guardar)
        btn_box.addWidget(btn_guardar)

        layout.addLayout(btn_box)

        if self.movimiento:
            d = QDate.fromString(self.movimiento.fecha or "", "yyyy-MM-dd")
            if d.isValid():
                self.dt_fecha.setDate(d)
            self.spn_tickets.blockSignals(True)
            self.spn_tapers.blockSignals(True)
            self.spn_precio.blockSignals(True)
            self.spn_tickets.setValue(max(0, int(self.movimiento.cantidad_tickets or 0)))
            self.spn_tapers.setValue(max(0, int(getattr(self.movimiento, "cantidad_tapers", 0) or 0)))
            precio_init = self.movimiento.precio_unitario if (self.movimiento.precio_unitario or 0) > 0 else self.precio_defecto
            self.spn_precio.setValue(precio_init)
            self.spn_tickets.blockSignals(False)
            self.spn_tapers.blockSignals(False)
            self.spn_precio.blockSignals(False)
            self.spn_total.setValue(float(self.movimiento.monto_total if self.movimiento.monto_total is not None else round(self.spn_tickets.value() * precio_init, 2)))
            self.txt_obs.setText(self.movimiento.observacion or "")

        if self.tapers_inicial > 0 and self.tickets_inicial == 0:
            self.spn_tapers.setFocus()
            self.spn_tapers.selectAll()
        else:
            self.spn_tickets.setFocus()
            self.spn_tickets.selectAll()

    def _preset_solo_taper(self):
        self.spn_tickets.setValue(0)
        self.spn_tapers.setValue(max(1, self.spn_tapers.value() or 1))
        if not self.txt_obs.text().strip():
            self.txt_obs.setText("Taper del día pendiente")

    def _commit_inputs(self):
        self.spn_tickets.interpretText()
        self.spn_tapers.interpretText()
        self.spn_precio.interpretText()
        self.spn_total.interpretText()

    def _recalc_monto(self):
        self.spn_tickets.interpretText()
        self.spn_tapers.interpretText()
        self.spn_precio.interpretText()
        tot = round(
            self.spn_tickets.value() * self.spn_precio.value()
            + self.spn_tapers.value() * self.precio_taper_defecto,
            2,
        )
        self.spn_total.setValue(tot)

    def _guardar(self):
        self._commit_inputs()
        if self.spn_tickets.value() <= 0 and self.spn_tapers.value() <= 0:
            QMessageBox.warning(self, "Validación", "La cantidad de tickets o tapers debe ser al menos 1.")
            return
        if self.movimiento and len(self.txt_motivo.text().strip()) < 3:
            QMessageBox.warning(self, "Motivo Obligatorio", "Ingrese un motivo descriptivo (mínimo 3 caracteres) para modificar este movimiento.")
            self.txt_motivo.setFocus()
            return
        self.accept()

    def get_data(self) -> dict:
        self._commit_inputs()
        return {
            "fecha": self.dt_fecha.date().toString("yyyy-MM-dd"),
            "cantidad_tickets": self.spn_tickets.value(),
            "cantidad_tapers": self.spn_tapers.value(),
            "precio_unitario": self.spn_precio.value(),
            "precio_taper": self.precio_taper_defecto,
            "monto_total": self.spn_total.value(),
            "observacion": self.txt_obs.text().strip() or None,
            "motivo": self.txt_motivo.text().strip() or None
        }

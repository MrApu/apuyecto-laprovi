from typing import Optional
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QSpinBox, QDoubleSpinBox, QLineEdit, QComboBox, QDateEdit, QFrame, QMessageBox
)
from PySide6.QtCore import Qt, QDate
from models.cuenta_ticket import ResumenCuentaPolicia, MovimientoTicket
from views.styles.theme import ARROW_QSS

class RegistrarPagoCuentaDialog(QDialog):
    def __init__(
        self,
        policia: ResumenCuentaPolicia,
        precio_defecto: float = 12.0,
        parent=None,
        movimiento: Optional[MovimientoTicket] = None,
        precio_taper_defecto: float = 1.0,
    ):
        super().__init__(parent)
        self.policia = policia
        self.precio_defecto = precio_defecto
        self.precio_taper_defecto = max(0.0, float(precio_taper_defecto or 0.0))
        self.movimiento = movimiento
        is_edit = self.movimiento is not None
        titulo_prefix = "✏️ Editar Compensación (Tickets / Tapers)" if is_edit else "🎫 Compensar Deuda con Tickets / Tapers"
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
            QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QDateEdit {
                background-color: #18181B;
                color: #FFFFFF;
                border: 1px solid #27272A;
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 13px;
            }
            QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QDateEdit:focus, QDoubleSpinBox:focus {
                border: 1px solid #10B981;
            }
        """ + ARROW_QSS)
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        # Card de información del policía
        card = QFrame()
        card.setStyleSheet("background-color: #18181B; border-left: 4px solid #10B981; border-radius: 6px; padding: 10px;")
        l_info = QVBoxLayout(card)
        l_info.setSpacing(4)
        
        lbl_nom = QLabel(f"<b>{self.policia.apellidos}, {self.policia.nombres}</b>")
        lbl_nom.setStyleSheet("font-size: 15px; color: #FFFFFF; font-weight: bold;")
        lbl_det = QLabel(f"Código: {self.policia.codigo} | Área: {self.policia.area}")
        lbl_det.setStyleSheet("font-size: 12px; color: #A1A1AA;")
        saldo_tap = getattr(self.policia, "saldo_tapers_debe", 0)
        lbl_saldo = QLabel(
            f"Debe actualmente: <b style='color:#EF4444;'>{self.policia.saldo_tickets_debe} tickets"
            f" · <span style='color:#FBBF24;'>{saldo_tap} tapers</span> (S/ {self.policia.saldo_monto_debe:.2f})</b>"
        )
        lbl_saldo.setWordWrap(True)
        
        l_info.addWidget(lbl_nom)
        l_info.addWidget(lbl_det)
        l_info.addWidget(lbl_saldo)
        layout.addWidget(card)

        # Fecha
        lbl_f = QLabel("Fecha de Cobro / Pago:")
        layout.addWidget(lbl_f)
        self.dt_fecha = QDateEdit()
        self.dt_fecha.setCalendarPopup(True)
        self.dt_fecha.setDisplayFormat("yyyy-MM-dd")
        self.dt_fecha.setDate(QDate.currentDate())
        layout.addWidget(self.dt_fecha)

        # Cantidad de tickets y tapers pagados
        lbl_cant = QLabel("Tickets y/o Tapers que Cancela / Paga:")
        layout.addWidget(lbl_cant)

        row_tk = QHBoxLayout()
        self.spn_tickets = QSpinBox()
        self.spn_tickets.setRange(0, 9999)
        saldo_tap_deb = getattr(self.policia, "saldo_tapers_debe", 0)
        if self.policia.saldo_tickets_debe > 0:
            val_ini = self.policia.saldo_tickets_debe
        elif saldo_tap_deb > 0:
            val_ini = 0
        else:
            val_ini = 1
        self.spn_tickets.setValue(val_ini)
        self.spn_tickets.setSuffix(" tk")
        self.spn_tickets.valueChanged.connect(self._recalc_monto)
        row_tk.addWidget(self.spn_tickets, 2)

        self.spn_tapers = QSpinBox()
        self.spn_tapers.setRange(0, 9999)
        self.spn_tapers.setSuffix(" tap")
        self.spn_tapers.setValue(max(0, int(saldo_tap_deb or 0)))
        self.spn_tapers.valueChanged.connect(self._recalc_monto)
        row_tk.addWidget(self.spn_tapers, 2)

        btn_todo = QPushButton("Pagar Deuda Total")
        btn_todo.setCursor(Qt.PointingHandCursor)
        btn_todo.setStyleSheet("background-color: #27272A; color: #E4E4E7; border-radius: 6px; padding: 6px 12px; font-weight: bold;")
        btn_todo.clicked.connect(self._pagar_todo)
        row_tk.addWidget(btn_todo, 2)
        layout.addLayout(row_tk)

        # Preview de compensación automática de deuda anterior (sin otros medios de pago)
        self.lbl_compensacion = QLabel()
        self.lbl_compensacion.setWordWrap(True)
        self.lbl_compensacion.setStyleSheet(
            "background-color: #064E3B; color: #D1FAE5; border: 1px solid #10B981; "
            "border-radius: 6px; padding: 6px 10px; font-size: 12px; font-weight: 700;"
        )
        layout.addWidget(self.lbl_compensacion)

        # Valor referencial interno oculto (el usuario paga únicamente con tickets / devolución de tapers)
        self.spn_total = QDoubleSpinBox()
        self.spn_total.setRange(0.0, 999999.0)
        self.spn_total.setValue(round(
            self.spn_tickets.value() * self.precio_defecto
            + self.spn_tapers.value() * self.precio_taper_defecto,
            2,
        ))
        self.spn_total.setVisible(False)

        # Modalidad única fija: TICKETS (sin efectivo/yape/plin/transferencia)
        lbl_medio_unico = QLabel("🎫 Modalidad única: Pago con Tickets / Compensación de deuda anterior")
        lbl_medio_unico.setWordWrap(True)
        lbl_medio_unico.setStyleSheet(
            "background-color: #18181B; color: #34D399; border: 1px solid #27272A; "
            "border-radius: 6px; padding: 6px 10px; font-size: 12px; font-weight: 800;"
        )
        layout.addWidget(lbl_medio_unico)

        self.cmb_medio = QComboBox()
        self.cmb_medio.addItems(["TICKETS"])
        self.cmb_medio.setVisible(False)

        # Observación
        lbl_obs = QLabel("Observación (opcional):")
        layout.addWidget(lbl_obs)
        self.txt_obs = QLineEdit()
        self.txt_obs.setPlaceholderText("Ej: Compensó deuda anterior con tickets")
        layout.addWidget(self.txt_obs)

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

        btn_guardar_txt = "💾 Guardar Cambios" if self.movimiento else "🟢 Registrar Pago"
        btn_guardar = QPushButton(btn_guardar_txt)
        btn_guardar.setCursor(Qt.PointingHandCursor)
        btn_guardar.setStyleSheet("background-color: #10B981; color: #FFFFFF; font-weight: bold; border-radius: 6px; padding: 8px 16px;")
        btn_guardar.clicked.connect(self._guardar)
        btn_box.addWidget(btn_guardar)

        layout.addLayout(btn_box)

        if self.movimiento:
            d = QDate.fromString(self.movimiento.fecha or "", "yyyy-MM-dd")
            if d.isValid():
                self.dt_fecha.setDate(d)
            self.spn_tickets.blockSignals(True)
            self.spn_tapers.blockSignals(True)
            self.spn_tickets.setValue(max(0, int(self.movimiento.cantidad_tickets or 0)))
            self.spn_tapers.setValue(max(0, int(getattr(self.movimiento, "cantidad_tapers", 0) or 0)))
            self.spn_tickets.blockSignals(False)
            self.spn_tapers.blockSignals(False)
            self.spn_total.setValue(float(self.movimiento.monto_total or 0.0))
            if self.movimiento.medio_pago:
                idx = self.cmb_medio.findText(self.movimiento.medio_pago)
                if idx >= 0:
                    self.cmb_medio.setCurrentIndex(idx)
            self.txt_obs.setText(self.movimiento.observacion or "")

        if self.spn_tickets.value() == 0 and self.spn_tapers.value() > 0:
            self.spn_tapers.setFocus()
            self.spn_tapers.selectAll()
        else:
            self.spn_tickets.setFocus()
            self.spn_tickets.selectAll()
        self._actualizar_preview_compensacion()

    def _commit_inputs(self):
        self.spn_tickets.interpretText()
        self.spn_tapers.interpretText()
        self.spn_total.interpretText()

    def _actualizar_preview_compensacion(self):
        deb_tk = max(0, int(self.policia.saldo_tickets_debe or 0))
        deb_tap = max(0, int(getattr(self.policia, "saldo_tapers_debe", 0) or 0))
        pag_tk = self.spn_tickets.value()
        pag_tap = self.spn_tapers.value()
        rem_tk = deb_tk - pag_tk
        rem_tap = deb_tap - pag_tap
        if rem_tk <= 0 and rem_tap <= 0:
            if rem_tk < 0:
                estado_res = f"✅ Deuda anterior compensada (+{abs(rem_tk)} tk a favor)"
            else:
                estado_res = "✅ Deuda anterior totalmente compensada"
        else:
            estado_res = f"Quedará pendiente: {max(0, rem_tk)} tk · {max(0, rem_tap)} tap"
        self.lbl_compensacion.setText(
            f"Compensación: {deb_tk} tk · {deb_tap} tap  −  ({pag_tk} tk · {pag_tap} tap)  →  {estado_res}"
        )

    def _recalc_monto(self, _val: int = 0):
        self.spn_tickets.interpretText()
        self.spn_tapers.interpretText()
        self.spn_total.setValue(round(
            self.spn_tickets.value() * self.precio_defecto
            + self.spn_tapers.value() * self.precio_taper_defecto,
            2,
        ))
        self._actualizar_preview_compensacion()

    def _pagar_todo(self):
        deb = self.policia.saldo_tickets_debe
        deb_tap = max(0, int(getattr(self.policia, "saldo_tapers_debe", 0) or 0))
        if deb > 0 or deb_tap > 0:
            self.spn_tickets.blockSignals(True)
            self.spn_tapers.blockSignals(True)
            self.spn_tickets.setValue(max(0, deb))
            self.spn_tapers.setValue(deb_tap)
            self.spn_tickets.blockSignals(False)
            self.spn_tapers.blockSignals(False)
            self.spn_total.setValue(self.policia.saldo_monto_debe)
        else:
            self.spn_tickets.setValue(1)
            self.spn_tapers.setValue(0)
        self._actualizar_preview_compensacion()

    def _guardar(self):
        self._commit_inputs()
        if self.spn_tickets.value() <= 0 and self.spn_tapers.value() <= 0:
            QMessageBox.warning(self, "Validación", "Debe ingresar al menos tickets o tapers para compensar la deuda.")
            return
        if self.movimiento and len(self.txt_motivo.text().strip()) < 3:
            QMessageBox.warning(self, "Motivo Obligatorio", "Ingrese un motivo descriptivo (mínimo 3 caracteres) para modificar este pago.")
            self.txt_motivo.setFocus()
            return
        self.accept()

    def get_data(self) -> dict:
        self._commit_inputs()
        return {
            "fecha": self.dt_fecha.date().toString("yyyy-MM-dd"),
            "cantidad_tickets": self.spn_tickets.value(),
            "cantidad_tapers": self.spn_tapers.value(),
            "monto_total": self.spn_total.value(),
            "medio_pago": "TICKETS",
            "observacion": self.txt_obs.text().strip() or None,
            "motivo": self.txt_motivo.text().strip() or None
        }

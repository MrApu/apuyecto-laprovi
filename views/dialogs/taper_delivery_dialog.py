from typing import Optional
from datetime import datetime
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QPushButton,
    QSpinBox, QDoubleSpinBox, QComboBox, QLineEdit, QDateEdit, QFrame,
    QMessageBox, QScrollArea, QWidget
)
from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QGuiApplication

from models.taper_delivery import TaperDelivery
from models.local import LOCAL_RESTAURANTE, LOCAL_FAST_FOOD


class TaperDeliveryDialog(QDialog):
    def __init__(
        self,
        parent=None,
        anio: int = 2026,
        mes: int = 12,
        local_id: str = LOCAL_RESTAURANTE,
        registro: Optional[TaperDelivery] = None
    ):
        super().__init__(parent)
        self.anio = anio
        self.mes = mes
        self.default_local = local_id if local_id in (LOCAL_RESTAURANTE, LOCAL_FAST_FOOD) else LOCAL_RESTAURANTE
        self.registro = registro

        self.setWindowTitle("✏️ Editar Tapers y Delivery" if registro else "📦 Registrar Tapers y Delivery")
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen:
            avail = screen.availableGeometry()
            self.setMaximumSize(max(440, avail.width() - 32), max(400, avail.height() - 40))
            self.resize(min(520, int(avail.width() * 0.85)), min(600, int(avail.height() * 0.86)))
        else:
            self.resize(500, 560)

        self.setStyleSheet("""
            QDialog { background-color: #0A0A0A; color: #FFFFFF; }
            QLabel { color: #E4E4E7; font-size: 12px; font-weight: 700; }
            QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QDateEdit {
                background-color: #141414; color: #FFFFFF;
                border: 1px solid #27272A; border-radius: 6px;
                padding: 6px 10px; font-size: 13px;
            }
            QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QDateEdit:focus {
                border: 1px solid #DC2626; background-color: #18181B;
            }
        """)
        self._init_ui()
        if self.registro:
            self._cargar_edicion()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 14, 16, 14)
        main_layout.setSpacing(10)

        lbl_head = QLabel("✏️ EDITAR ENVÍO TAPERS / DELIVERY" if self.registro else "📦 NUEVO REGISTRO DE TAPERS Y DELIVERY")
        lbl_head.setStyleSheet("font-size: 15px; font-weight: 900; color: #FFFFFF;")
        main_layout.addWidget(lbl_head)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        body = QWidget()
        body_l = QVBoxLayout(body)
        body_l.setContentsMargins(0, 0, 4, 4)

        form_frame = QFrame()
        form_frame.setStyleSheet("background-color: #141414; border: 1px solid #262626; border-radius: 8px; padding: 10px;")
        form = QFormLayout(form_frame)
        form.setSpacing(10)

        now = datetime.now()
        init_day = now.day if (now.year == self.anio and now.month == self.mes) else 1
        self.dt_fecha = QDateEdit(QDate(self.anio, self.mes, init_day))
        self.dt_fecha.setCalendarPopup(True)
        self.dt_fecha.setDisplayFormat("yyyy-MM-dd")
        form.addRow("📅 Fecha:", self.dt_fecha)

        self.cmb_local = QComboBox()
        self.cmb_local.addItem("🏢 RESTAURANTE", LOCAL_RESTAURANTE)
        self.cmb_local.addItem("🍔 FAST FOOD", LOCAL_FAST_FOOD)
        self.cmb_local.setCurrentIndex(1 if self.default_local == LOCAL_FAST_FOOD else 0)
        form.addRow("🏠 Sede / Local:", self.cmb_local)

        self.spn_tapers = QSpinBox()
        self.spn_tapers.setRange(0, 99999)
        self.spn_tapers.setValue(0)
        form.addRow("📦 Tapers Enviados (Cant.):", self.spn_tapers)

        self.spn_pago_efectivo = QDoubleSpinBox()
        self.spn_pago_efectivo.setRange(0.0, 999999.0)
        self.spn_pago_efectivo.setDecimals(2)
        self.spn_pago_efectivo.setPrefix("S/ ")
        self.spn_pago_efectivo.valueChanged.connect(self._recalc_total)
        form.addRow("💵 Pago en Efectivo:", self.spn_pago_efectivo)

        self.spn_pago_yape = QDoubleSpinBox()
        self.spn_pago_yape.setRange(0.0, 999999.0)
        self.spn_pago_yape.setDecimals(2)
        self.spn_pago_yape.setPrefix("S/ ")
        self.spn_pago_yape.valueChanged.connect(self._recalc_total)
        form.addRow("📱 Pago en Yape:", self.spn_pago_yape)

        self.lbl_total_cobro = QLabel("S/ 0.00")
        self.lbl_total_cobro.setStyleSheet("color: #10B981; font-size: 14px; font-weight: 900;")
        form.addRow("💰 Total Pagos Tapers:", self.lbl_total_cobro)

        self.spn_gasto_delivery = QDoubleSpinBox()
        self.spn_gasto_delivery.setRange(0.0, 999999.0)
        self.spn_gasto_delivery.setDecimals(2)
        self.spn_gasto_delivery.setPrefix("S/ ")
        form.addRow("🛵 Gasto en Delivery:", self.spn_gasto_delivery)

        self.cmb_medio_gasto = QComboBox()
        self.cmb_medio_gasto.addItems(["EFECTIVO", "YAPE", "TRANSFERENCIA", "OTRO"])
        form.addRow("💳 Cómo se Pagó Delivery:", self.cmb_medio_gasto)

        self.txt_desc = QLineEdit()
        self.txt_desc.setPlaceholderText("Ej: Pedidos almuerzo delivery tarde / Compra + envíos")
        form.addRow("📝 Detalle / Observación:", self.txt_desc)

        self.txt_motivo = QLineEdit()
        self.txt_motivo.setPlaceholderText("Motivo obligatorio de modificación (para auditoría)")
        if self.registro:
            form.addRow("🔒 Motivo (* obligatorio):", self.txt_motivo)

        body_l.addWidget(form_frame)
        body_l.addStretch()
        self.scroll_area.setWidget(body)
        main_layout.addWidget(self.scroll_area, 1)

        footer = QFrame()
        footer.setStyleSheet("background-color: #0A0A0A; border-top: 1px solid #262626; padding-top: 6px;")
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(0, 4, 0, 0)
        btn_c = QPushButton("✕ Cancelar")
        btn_c.setStyleSheet("background-color: #18181B; color: #FFFFFF; border: 1px solid #27272A; border-radius: 6px; padding: 8px 14px; font-weight: 700;")
        btn_c.clicked.connect(self.reject)
        fl.addWidget(btn_c)
        fl.addStretch()

        btn_g = QPushButton("💾 Guardar Cambios" if self.registro else "💾 Guardar Registro")
        btn_g.setStyleSheet("background-color: #DC2626; color: #FFFFFF; border-radius: 6px; padding: 8px 18px; font-weight: 900;")
        btn_g.clicked.connect(self._guardar)
        fl.addWidget(btn_g)
        main_layout.addWidget(footer)

    def _cargar_edicion(self):
        r = self.registro
        d = QDate.fromString(r.fecha or "", "yyyy-MM-dd")
        if d.isValid():
            self.dt_fecha.setDate(d)
        self.cmb_local.setCurrentIndex(1 if r.local_id == LOCAL_FAST_FOOD else 0)
        self.spn_tapers.setValue(int(r.cantidad_tapers or 0))
        self.spn_pago_efectivo.setValue(float(r.pago_efectivo or 0.0))
        self.spn_pago_yape.setValue(float(r.pago_yape or 0.0))
        self.spn_gasto_delivery.setValue(float(r.gasto_delivery or 0.0))
        idx_m = self.cmb_medio_gasto.findText((r.medio_pago_gasto or "EFECTIVO").upper())
        if idx_m >= 0:
            self.cmb_medio_gasto.setCurrentIndex(idx_m)
        self.txt_desc.setText(r.descripcion or "")
        self._recalc_total()

    def _recalc_total(self):
        self.spn_pago_efectivo.interpretText()
        self.spn_pago_yape.interpretText()
        tot = round(self.spn_pago_efectivo.value() + self.spn_pago_yape.value(), 2)
        self.lbl_total_cobro.setText(f"S/ {tot:,.2f}")

    def _commit_all(self):
        self.spn_tapers.interpretText()
        self.spn_pago_efectivo.interpretText()
        self.spn_pago_yape.interpretText()
        self.spn_gasto_delivery.interpretText()

    def _guardar(self):
        self._commit_all()
        if (
            self.spn_tapers.value() == 0
            and self.spn_pago_efectivo.value() == 0
            and self.spn_pago_yape.value() == 0
            and self.spn_gasto_delivery.value() == 0
        ):
            QMessageBox.warning(self, "Validación", "Ingrese al menos tapers enviados, un pago recibido o un gasto de delivery.")
            return
        if self.registro and len(self.txt_motivo.text().strip()) < 3:
            QMessageBox.warning(self, "Motivo Obligatorio", "Ingrese un motivo descriptivo (mínimo 3 caracteres) para modificar el registro.")
            self.txt_motivo.setFocus()
            return
        self.accept()

    def get_registro(self) -> TaperDelivery:
        self._commit_all()
        item = TaperDelivery(
            id=self.registro.id if self.registro else None,
            fecha=self.dt_fecha.date().toString("yyyy-MM-dd"),
            local_id=self.cmb_local.currentData(),
            cantidad_tapers=self.spn_tapers.value(),
            pago_efectivo=self.spn_pago_efectivo.value(),
            pago_yape=self.spn_pago_yape.value(),
            gasto_delivery=self.spn_gasto_delivery.value(),
            medio_pago_gasto=self.cmb_medio_gasto.currentText(),
            descripcion=self.txt_desc.text().strip() or None,
        )
        item.recalcular()
        return item

    def get_motivo(self) -> str:
        return self.txt_motivo.text().strip()

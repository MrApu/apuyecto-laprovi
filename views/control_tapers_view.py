import calendar
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QDoubleSpinBox,
    QFileDialog, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea,
    QSizePolicy, QSpinBox, QStackedWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from backups.backup_manager import BackupManager
from models.local import LOCAL_NAMES, LOCAL_RESTAURANTE
from models.ticket import DIAS_SEMANA_ES
from repositories.configuracion_repository import ConfiguracionRepository
from services.auth_service import AuthService
from controllers.access_controller import AccessController
from views.components.dialog_helper import ajustar_dialogo_a_pantalla
from views.styles.theme import ARROW_QSS
from services.taper_delivery_service import TaperDeliveryService
from views.components.toast import ToastManager
from views.dialogs.motivo_dialog import MotivoDialog


class EditarDiaControlTapersDialog(QDialog):
    """Modal para editar un día específico del Control de Tapers, Tickets y Canjes (Imagen 14)."""

    def __init__(
        self,
        fecha_str: str,
        dia_sem: str,
        local_id: str,
        precio_taper_ref: float = 1.0,
        row_data: Optional[Dict[str, Any]] = None,
        parent=None,
        readonly: bool = False,
    ):
        super().__init__(parent)
        self.fecha_str = fecha_str
        self.dia_sem = dia_sem
        self.local_id = local_id
        self.precio_taper_ref = max(0.0, float(precio_taper_ref or 0.0))
        self.row_data = row_data or {}
        self.motivo_edicion: Optional[str] = None
        self._syncing_calc = False
        self.readonly = bool(readonly)

        self.setWindowTitle(
            f"👁️ Solo Lectura — Control Tapers y Canjes — {fecha_str} ({dia_sem})"
            if self.readonly else
            f"🍱 Editar Control Tapers y Canjes — {fecha_str} ({dia_sem})"
        )
        self.setStyleSheet("""
            QDialog { background-color: #0B0F19; color: #F8FAFC; }
            QLabel { color: #E2E8F0; font-size: 12px; font-weight: 700; }
            QSpinBox, QDoubleSpinBox, QLineEdit, QComboBox {
                background-color: #18181B; color: #FFFFFF;
                border: 1px solid #3F3F46; border-radius: 6px;
                padding: 6px 8px; font-size: 13px; font-weight: 700;
            }
            QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus { border: 1px solid #F59E0B; }
            QCheckBox { color: #FCD34D; font-size: 11px; font-weight: 700; }
        """ + ARROW_QSS)
        self._init_ui()
        self._cargar_valores()
        ajustar_dialogo_a_pantalla(self, scroll_area=self.scroll_area, min_w=640)

    def _init_ui(self):
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(16, 14, 16, 14)
        outer_layout.setSpacing(10)

        hdr = QFrame()
        hdr.setStyleSheet(
            "QFrame { background-color: #111827; border-left: 4px solid #F59E0B; "
            "border-radius: 8px; padding: 8px; }"
        )
        hl = QHBoxLayout(hdr)
        lbl_f = QLabel(f"📅 {self.dia_sem.upper()} {self.fecha_str}")
        lbl_f.setStyleSheet("color: #FFFFFF; font-size: 15px; font-weight: 900; border: none;")
        lbl_s = QLabel(f"Sede: {LOCAL_NAMES.get(self.local_id, self.local_id.upper())}")
        lbl_s.setStyleSheet("color: #FBBF24; font-size: 11px; font-weight: 800; border: none;")
        hl.addWidget(lbl_f)
        hl.addStretch()
        hl.addWidget(lbl_s)
        outer_layout.addWidget(hdr)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll_area.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        scroll_content = QWidget()
        scroll_content.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(scroll_content)
        layout.setContentsMargins(0, 0, 4, 4)
        layout.setSpacing(10)

        grid = QGridLayout()
        grid.setSpacing(8)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)

        def _wlbl(txt: str) -> QLabel:
            lbl = QLabel(txt)
            lbl.setWordWrap(True)
            return lbl

        # Tickets Local & Ticket Delivery
        grid.addWidget(_wlbl("🍽️ Local (Personas/Local):"), 0, 0)
        self.spn_tk_local = QSpinBox()
        self.spn_tk_local.setRange(0, 9999)
        self.spn_tk_local.valueChanged.connect(self._recalcular_resumen)
        grid.addWidget(self.spn_tk_local, 0, 1)

        grid.addWidget(_wlbl("🛵 Ticket Delivery:"), 0, 2)
        self.spn_tk_delivery = QSpinBox()
        self.spn_tk_delivery.setRange(0, 9999)
        self.spn_tk_delivery.valueChanged.connect(self._recalcular_resumen)
        grid.addWidget(self.spn_tk_delivery, 0, 3)

        # Vales/Tickets Canjeados en Local y Delivery
        grid.addWidget(_wlbl("🎟️ Canjeados en Local:"), 1, 0)
        self.spn_canj_local = QSpinBox()
        self.spn_canj_local.setRange(0, 9999)
        self.spn_canj_local.valueChanged.connect(self._recalcular_resumen)
        grid.addWidget(self.spn_canj_local, 1, 1)

        grid.addWidget(_wlbl("🎟️ Canjeados en Delivery:"), 1, 2)
        self.spn_canj_delivery = QSpinBox()
        self.spn_canj_delivery.setRange(0, 9999)
        self.spn_canj_delivery.valueChanged.connect(self._recalcular_resumen)
        grid.addWidget(self.spn_canj_delivery, 1, 3)

        # Auto calcular monto S/ desde precio referencia
        self.chk_auto_soles = QCheckBox(
            f"Auto-calcular S/ según precio ref. (S/ {self.precio_taper_ref:,.2f} × cant.)"
        )
        self.chk_auto_soles.setChecked(self.precio_taper_ref > 0)
        grid.addWidget(self.chk_auto_soles, 2, 0, 1, 4)

        # Tapers Efectivo (Cant y Monto S/)
        grid.addWidget(_wlbl("📦 Tapers Efectivo (Cant.):"), 3, 0)
        self.spn_tap_ef_cant = QSpinBox()
        self.spn_tap_ef_cant.setRange(0, 9999)
        self.spn_tap_ef_cant.valueChanged.connect(self._on_cant_ef_changed)
        grid.addWidget(self.spn_tap_ef_cant, 3, 1)

        grid.addWidget(_wlbl("💵 Efectivo (Cuánto es S/):"), 3, 2)
        self.spn_pago_ef = QDoubleSpinBox()
        self.spn_pago_ef.setRange(0.0, 999999.0)
        self.spn_pago_ef.setDecimals(2)
        self.spn_pago_ef.setPrefix("S/ ")
        self.spn_pago_ef.valueChanged.connect(self._recalcular_resumen)
        grid.addWidget(self.spn_pago_ef, 3, 3)

        # Tapers Yape (Cant y Monto S/)
        grid.addWidget(_wlbl("📦 Tapers Yape (Cant.):"), 4, 0)
        self.spn_tap_yp_cant = QSpinBox()
        self.spn_tap_yp_cant.setRange(0, 9999)
        self.spn_tap_yp_cant.valueChanged.connect(self._on_cant_yp_changed)
        grid.addWidget(self.spn_tap_yp_cant, 4, 1)

        grid.addWidget(_wlbl("📱 Yape (Cuánto es S/):"), 4, 2)
        self.spn_pago_yp = QDoubleSpinBox()
        self.spn_pago_yp.setRange(0.0, 999999.0)
        self.spn_pago_yp.setDecimals(2)
        self.spn_pago_yp.setPrefix("S/ ")
        self.spn_pago_yp.valueChanged.connect(self._recalcular_resumen)
        grid.addWidget(self.spn_pago_yp, 4, 3)

        # Gasto delivery y medio
        grid.addWidget(_wlbl("💸 Gasto Delivery (S/):"), 5, 0)
        self.spn_gasto_deliv = QDoubleSpinBox()
        self.spn_gasto_deliv.setRange(0.0, 999999.0)
        self.spn_gasto_deliv.setDecimals(2)
        self.spn_gasto_deliv.setPrefix("S/ ")
        self.spn_gasto_deliv.valueChanged.connect(self._recalcular_resumen)
        grid.addWidget(self.spn_gasto_deliv, 5, 1)

        grid.addWidget(_wlbl("💳 Medio Pago Gasto:"), 5, 2)
        self.cmb_medio = QComboBox()
        self.cmb_medio.addItems(["EFECTIVO", "YAPE", "TRANSFERENCIA"])
        grid.addWidget(self.cmb_medio, 5, 3)

        layout.addLayout(grid)

        layout.addWidget(QLabel("📝 Observación:"))
        self.txt_obs = QLineEdit()
        self.txt_obs.setPlaceholderText("Ej: 33 tickets canjeados anterior mes, pedido pendiente...")
        layout.addWidget(self.txt_obs)

        self.lbl_resumen = QLabel("")
        self.lbl_resumen.setWordWrap(True)
        self.lbl_resumen.setStyleSheet(
            "background-color: #141414; border: 1px solid #27272A; color: #FDE68A; "
            "border-radius: 6px; padding: 8px; font-size: 12px; font-weight: 800;"
        )
        layout.addWidget(self.lbl_resumen)

        self.scroll_area.setWidget(scroll_content)
        outer_layout.addWidget(self.scroll_area, 1)

        self.footer_frame = QFrame()
        self.footer_frame.setStyleSheet("background-color: #0B0F19; border-top: 1px solid #1F2937; padding-top: 8px;")
        btns = QHBoxLayout(self.footer_frame)
        btns.setContentsMargins(0, 4, 0, 0)
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.setCursor(Qt.PointingHandCursor)
        btn_cancel.setStyleSheet(
            "background: #1F2937; color: #D1D5DB; border: 1px solid #374151; "
            "padding: 8px 14px; border-radius: 6px; font-weight: 700;"
        )
        btn_cancel.clicked.connect(self.reject)
        btns.addWidget(btn_cancel)
        btns.addStretch()

        if self.readonly:
            lbl_ro = QLabel(
                "🔒 MODO INVITADO (SOLO LECTURA) — Ingresa PIN de Caja 1 (Encargado) para editar."
            )
            lbl_ro.setWordWrap(True)
            lbl_ro.setStyleSheet(
                "background-color: #18181B; color: #FDE68A; border: 1px solid #B45309; "
                "border-radius: 6px; padding: 6px 10px; font-size: 11px; font-weight: 800;"
            )
            layout.insertWidget(0, lbl_ro)

        self.btn_save = QPushButton("💾 Guardar Cambios")
        btn_save = self.btn_save
        btn_save.setCursor(Qt.PointingHandCursor)
        btn_save.setStyleSheet(
            "background: #DC2626; color: #FFFFFF; border: 1px solid #EF4444; "
            "padding: 8px 18px; border-radius: 6px; font-weight: 900;"
        )
        btn_save.clicked.connect(self._on_guardar)
        btns.addWidget(btn_save)
        outer_layout.addWidget(self.footer_frame)

        if self.readonly:
            inputs = [
                self.spn_tk_local,
                self.spn_tk_delivery,
                self.spn_canj_local,
                self.spn_canj_delivery,
                self.chk_auto_soles,
                self.spn_tap_ef_cant,
                self.spn_pago_ef,
                self.spn_tap_yp_cant,
                self.spn_pago_yp,
                self.spn_gasto_deliv,
                self.cmb_medio,
                self.txt_obs,
            ]
            AccessController.apply_readonly_widgets(True, buttons=[self.btn_save], inputs=inputs)

    def _cargar_valores(self):
        d = self.row_data
        self._syncing_calc = True
        self.spn_tk_local.setValue(int(d.get("tickets_local", 0) or 0))
        self.spn_tk_delivery.setValue(int(d.get("tickets_delivery", 0) or 0))
        self.spn_canj_local.setValue(int(d.get("vales_canjeados_local", 0) or 0))
        self.spn_canj_delivery.setValue(int(d.get("vales_canjeados_delivery", 0) or 0))
        self.spn_tap_ef_cant.setValue(int(d.get("tapers_efectivo_cant", 0) or 0))
        self.spn_tap_yp_cant.setValue(int(d.get("tapers_yape_cant", 0) or 0))
        self.spn_pago_ef.setValue(float(d.get("pago_efectivo", 0.0) or 0.0))
        self.spn_pago_yp.setValue(float(d.get("pago_yape", 0.0) or 0.0))
        self.spn_gasto_deliv.setValue(float(d.get("gasto_delivery", 0.0) or 0.0))
        idx_m = self.cmb_medio.findText(str(d.get("medio_pago_gasto", "EFECTIVO")).upper())
        if idx_m >= 0:
            self.cmb_medio.setCurrentIndex(idx_m)
        self.txt_obs.setText(str(d.get("descripcion", "") or ""))
        self._syncing_calc = False

        self._orig_sig = (
            self.spn_tk_local.value(),
            self.spn_tk_delivery.value(),
            self.spn_canj_local.value(),
            self.spn_canj_delivery.value(),
            self.spn_tap_ef_cant.value(),
            self.spn_tap_yp_cant.value(),
            round(self.spn_pago_ef.value(), 2),
            round(self.spn_pago_yp.value(), 2),
            round(self.spn_gasto_deliv.value(), 2),
        )
        self._tenia_datos = any(v > 0 for v in self._orig_sig)
        self._recalcular_resumen()

    def _on_cant_ef_changed(self, val: int):
        if not self._syncing_calc and self.chk_auto_soles.isChecked() and self.precio_taper_ref > 0:
            self.spn_pago_ef.setValue(round(val * self.precio_taper_ref, 2))
        self._recalcular_resumen()

    def _on_cant_yp_changed(self, val: int):
        if not self._syncing_calc and self.chk_auto_soles.isChecked() and self.precio_taper_ref > 0:
            self.spn_pago_yp.setValue(round(val * self.precio_taper_ref, 2))
        self._recalcular_resumen()

    def _recalcular_resumen(self):
        tot_tk = self.spn_tk_local.value() + self.spn_tk_delivery.value()
        tot_canj = self.spn_canj_local.value() + self.spn_canj_delivery.value()
        tot_tap = self.spn_tap_ef_cant.value() + self.spn_tap_yp_cant.value()
        tot_deliv = tot_tap if tot_tap > 0 else self.spn_tk_delivery.value()
        tot_soles = round(self.spn_pago_ef.value() + self.spn_pago_yp.value(), 2)
        self.lbl_resumen.setText(
            f"📦 Tapers: {tot_tap} u. | 🚚 Total Delivery: {tot_deliv} | "
            f"🎫 Tickets: {tot_tk} | 🎟️ Canjeados (Loc+Del): {tot_canj}\n"
            f"💵 Efectivo: S/ {self.spn_pago_ef.value():,.2f} + 📱 Yape: S/ {self.spn_pago_yp.value():,.2f} = "
            f"💰 TOTAL COBRADO: S/ {tot_soles:,.2f}"
        )

    def _on_guardar(self):
        if getattr(self, "readonly", False):
            return
        nuevos = (
            self.spn_tk_local.value(),
            self.spn_tk_delivery.value(),
            self.spn_canj_local.value(),
            self.spn_canj_delivery.value(),
            self.spn_tap_ef_cant.value(),
            self.spn_tap_yp_cant.value(),
            round(self.spn_pago_ef.value(), 2),
            round(self.spn_pago_yp.value(), 2),
            round(self.spn_gasto_deliv.value(), 2),
        )
        if self._tenia_datos and nuevos != self._orig_sig:
            actor = AuthService().require_permission(
                self, "editar_registros", f"Editar control de tapers del {self.fecha_str}"
            )
            if not actor:
                return
            dlg_m = MotivoDialog(
                titulo="Motivo de Modificación",
                descripcion=f"Editando registro previo del {self.fecha_str}. Indique el motivo obligatorio:",
                parent=self,
            )
            if dlg_m.exec() != QDialog.Accepted:
                return
            self.motivo_edicion = dlg_m.get_motivo()
            BackupManager().crear_backup_preventivo("editar_control_tapers")
        self.accept()

    def get_data(self) -> Dict[str, Any]:
        return {
            "fecha": self.fecha_str,
            "tickets_local": self.spn_tk_local.value(),
            "tickets_delivery": self.spn_tk_delivery.value(),
            "vales_canjeados_local": self.spn_canj_local.value(),
            "vales_canjeados_delivery": self.spn_canj_delivery.value(),
            "tapers_efectivo_cant": self.spn_tap_ef_cant.value(),
            "tapers_yape_cant": self.spn_tap_yp_cant.value(),
            "pago_efectivo": round(self.spn_pago_ef.value(), 2),
            "pago_yape": round(self.spn_pago_yp.value(), 2),
            "gasto_delivery": round(self.spn_gasto_deliv.value(), 2),
            "medio_pago_gasto": self.cmb_medio.currentText(),
            "observacion": self.txt_obs.text().strip() or None,
            "motivo": self.motivo_edicion,
        }


class ControlTaperGridCell(QFrame):
    """Celda visual de calendario para llenar y revisar Control de Tapers y Canjes día por día."""

    clicked = Signal(int)
    doubleClicked = Signal(int)

    def __init__(
        self,
        row_data: Optional[Dict[str, Any]] = None,
        row_idx: int = -1,
        dia_num: int = 0,
        es_otro_mes: bool = False,
        es_hoy: bool = False,
        is_selected: bool = False,
        readonly_mode: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.row_data = row_data or {}
        self.row_idx = row_idx
        self.dia_num = dia_num
        self.es_otro_mes = es_otro_mes
        self.es_hoy = es_hoy
        self.is_selected = is_selected
        self.readonly_mode = readonly_mode
        self.setCursor(QCursor(Qt.PointingHandCursor) if not es_otro_mes else QCursor(Qt.ArrowCursor))
        self._init_ui()

    def _init_ui(self):
        self.setMinimumHeight(112)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        ly = QVBoxLayout(self)
        ly.setContentsMargins(8, 7, 8, 7)
        ly.setSpacing(4)

        if self.es_otro_mes:
            self.setStyleSheet(
                "QFrame { background-color: #080C14; border: 1px dashed #1E293B; border-radius: 8px; }"
            )
            ly.addStretch()
            return

        d = self.row_data
        tk_loc = int(d.get("tickets_local", 0) or 0)
        tk_del = int(d.get("tickets_delivery", 0) or 0)
        ef_cant = int(d.get("tapers_efectivo_cant", 0) or 0)
        yp_cant = int(d.get("tapers_yape_cant", 0) or 0)
        canj_tot = int(d.get("vales_canjeados_total", 0) or 0)
        canj_loc = int(d.get("vales_canjeados_local", 0) or 0)
        canj_del = int(d.get("vales_canjeados_delivery", 0) or 0)
        tot_tap = int(d.get("total_tapers", 0) or 0)
        tot_cob = float(d.get("total_cobrado", 0.0) or 0.0)
        gasto_del = float(d.get("gasto_delivery", 0.0) or 0.0)
        obs = (d.get("descripcion") or "").strip()

        has_data = any([tk_loc, tk_del, tot_tap, canj_tot, tot_cob > 0, gasto_del > 0, bool(obs)])

        if self.es_hoy:
            border_color, bg_color, bw = "#DC2626", "#1F1215", "2px"
        elif has_data:
            border_color, bg_color, bw = "#B45309", "#171411", "1px"
        else:
            border_color, bg_color, bw = "#27272A", "#0C0C0E", "1px"

        self._base_bg = bg_color
        self._base_border = border_color
        self._base_bw = bw
        self._apply_selection_style()

        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.setSpacing(4)

        lbl_d = QLabel(str(self.dia_num))
        lbl_d.setStyleSheet("font-size: 14px; font-weight: 900; color: #F8FAFC; border: none;")
        hdr.addWidget(lbl_d)

        dia_sem = (d.get("dia_semana") or "")[:3].upper()
        if dia_sem:
            is_wend = (d.get("dia_semana") or "").lower() in ("sábado", "sabado", "domingo")
            lbl_s = QLabel(dia_sem)
            lbl_s.setStyleSheet(
                f"font-size: 10px; font-weight: 700; color: {'#F59E0B' if is_wend else '#64748B'}; border: none;"
            )
            hdr.addWidget(lbl_s)

        if self.es_hoy:
            lbl_h = QLabel("HOY")
            lbl_h.setStyleSheet(
                "background-color: #DC2626; color: #FFFFFF; font-size: 9px; "
                "font-weight: 900; padding: 1px 5px; border-radius: 4px; border: none;"
            )
            hdr.addWidget(lbl_h)

        hdr.addStretch()

        if obs:
            lbl_o = QLabel("💬")
            lbl_o.setStyleSheet("border: none;")
            hdr.addWidget(lbl_o)

        ly.addLayout(hdr)

        if has_data:
            row1 = QHBoxLayout()
            row1.setContentsMargins(0, 0, 0, 0)
            row1.setSpacing(4)
            l_tk = QLabel(f"🍽️{tk_loc} · 🛵{tk_del}")
            l_tk.setStyleSheet(
                "background-color: #271214; color: #FCA5A5; padding: 2px 5px; "
                "border-radius: 4px; font-size: 10px; font-weight: 800; border: none;"
            )
            row1.addWidget(l_tk)
            if canj_tot > 0:
                l_cj = QLabel(f"🎟️{canj_tot}")
                l_cj.setStyleSheet(
                    "background-color: #581C87; color: #E9D5FF; padding: 2px 5px; "
                    "border-radius: 4px; font-size: 10px; font-weight: 800; border: none;"
                )
                row1.addWidget(l_cj)
            row1.addStretch()
            ly.addLayout(row1)

            l_tap = QLabel(f"📦 {tot_tap} tap ({ef_cant} EF · {yp_cant} YP)")
            l_tap.setStyleSheet(
                "background-color: #451A03; color: #FDE68A; padding: 2px 5px; "
                "border-radius: 4px; font-size: 10px; font-weight: 800; border: none;"
            )
            ly.addWidget(l_tap)

            cob_txt = f"💰 S/ {tot_cob:,.2f}"
            if gasto_del > 0:
                cob_txt += f" · 💸S/{gasto_del:,.0f}"
            l_cob = QLabel(cob_txt)
            l_cob.setStyleSheet("color: #34D399; font-size: 10px; font-weight: 900; border: none;")
            ly.addWidget(l_cob)
        else:
            lbl_empty = QLabel("Sin registros")
            lbl_empty.setStyleSheet("color: #52525B; font-size: 10px; font-style: italic; border: none;")
            ly.addWidget(lbl_empty)
            hint_txt = "👁️ Clic/Doble clic p/ ver" if self.readonly_mode else "➕ Doble clic para llenar"
            lbl_cta = QLabel(hint_txt)
            lbl_cta.setStyleSheet("color: #F59E0B; font-size: 9px; font-weight: 700; border: none;")
            ly.addWidget(lbl_cta)

        ly.addStretch()

        self.setToolTip(
            f"📅 {d.get('fecha_disp', '')} ({d.get('dia_semana', '')})\n"
            f"• Local (pers./loc): {tk_loc} | Ticket Delivery: {tk_del}\n"
            f"• Vales Canjeados: {canj_tot} (Loc: {canj_loc} + Del: {canj_del})\n"
            f"• Tapers EF: {ef_cant} u. (S/ {d.get('pago_efectivo', 0.0):,.2f})\n"
            f"• Tapers Yape: {yp_cant} u. (S/ {d.get('pago_yape', 0.0):,.2f})\n"
            f"• Total Cobrado: S/ {tot_cob:,.2f} | Gasto Delivery: S/ {gasto_del:,.2f}\n"
            + (f"• Obs: {obs}" if obs else "• Doble clic para ver o llenar el detalle del día")
        )

    def _apply_selection_style(self):
        if self.es_otro_mes:
            return
        bcol = "#F59E0B" if self.is_selected else self._base_border
        bw = "2px" if self.is_selected else self._base_bw
        self.default_style = (
            f"ControlTaperGridCell {{ background-color: {self._base_bg}; "
            f"border: {bw} solid {bcol}; border-radius: 8px; }}"
        )
        self.hover_style = (
            "ControlTaperGridCell { background-color: #271214; "
            "border: 2px solid #DC2626; border-radius: 8px; }"
        )
        self.setStyleSheet(self.default_style)

    def set_selected(self, selected: bool):
        self.is_selected = bool(selected)
        self._apply_selection_style()

    def enterEvent(self, event):
        if not self.es_otro_mes:
            self.setStyleSheet(self.hover_style)
        super().enterEvent(event)

    def leaveEvent(self, event):
        if not self.es_otro_mes:
            self.setStyleSheet(self.default_style)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if not self.es_otro_mes and self.row_idx >= 0:
            self.clicked.emit(self.row_idx)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if not self.es_otro_mes and self.row_idx >= 0:
            self.doubleClicked.emit(self.row_idx)
        super().mouseDoubleClickEvent(event)


class ControlTapersView(QWidget):
    """
    Control de Tapers, Tickets y Canjes con doble vista sincronizada:
    1. Vista Cuadrícula (calendario visual mensual con guía rápida para llenar día a día).
    2. Vista Tabla (tabla mensual editable tipo Excel estilo Imagen 14 con fila TOTAL MES).
    """

    datos_actualizados = Signal()

    def __init__(self, service: Optional[TaperDeliveryService] = None, parent=None, embedded: bool = False):
        super().__init__(parent)
        self.service = service or TaperDeliveryService()
        self.config_repo = ConfiguracionRepository(self.service.repo.db)
        hoy = datetime.now()
        self.current_local = LOCAL_RESTAURANTE
        self.current_anio = hoy.year
        self.current_mes = hoy.month
        self.embedded = bool(embedded)
        self.rows_mes: List[Dict[str, Any]] = []
        self._readonly_mode = AccessController(db=self.service.repo.db).is_guest_readonly()
        self._row_edit_btns: List[QPushButton] = []
        self._grid_cells: List[ControlTaperGridCell] = []
        self._selected_row: int = -1
        self._init_ui()
        self.cargar_datos()

    def set_local(self, local_id: str):
        self.current_local = local_id
        self.lbl_local.setText(f"📍 Sede: {LOCAL_NAMES.get(local_id, local_id.upper())}")
        self.cargar_datos()

    def set_periodo(self, anio: int, mes: int):
        self.current_anio = anio
        self.current_mes = mes
        self._selected_row = -1
        self.lbl_title.setText(f"🍱 CONTROL DE TAPERS, TICKETS Y CANJES — {mes:02d}/{anio}")
        self.cargar_datos()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4 if self.embedded else 16, 4 if self.embedded else 14, 4 if self.embedded else 16, 4 if self.embedded else 14)
        layout.setSpacing(8 if self.embedded else 10)

        # Header
        header = QHBoxLayout()
        header.setSpacing(8)
        self.lbl_title = QLabel(
            f"🍱 CONTROL DE TAPERS, TICKETS Y CANJES — {self.current_mes:02d}/{self.current_anio}"
        )
        self.lbl_title.setStyleSheet("font-size: 16px; font-weight: 900; color: #FFFFFF;")
        self.lbl_local = QLabel(f"📍 Sede: {LOCAL_NAMES.get(self.current_local, 'RESTAURANTE')}")
        self.lbl_local.setStyleSheet(
            "background: #18181B; color: #FBBF24; border: 1px solid #F59E0B; "
            "padding: 5px 10px; border-radius: 6px; font-weight: 800; font-size: 11px;"
        )
        if not self.embedded:
            header.addWidget(self.lbl_title)
            header.addWidget(self.lbl_local)

        # Botones de doble vista: Cuadrícula y Tabla
        subview_grp = QButtonGroup(self)
        subview_grp.setExclusive(True)

        self.btn_vista_grid = QPushButton("📅 Vista Cuadrícula")
        self.btn_vista_grid.setCheckable(True)
        self.btn_vista_grid.setChecked(True)
        self.btn_vista_grid.setCursor(Qt.PointingHandCursor)
        self.btn_vista_grid.setStyleSheet(
            "QPushButton { background: #18181B; color: #94A3B8; padding: 6px 12px; border-radius: 6px; font-weight: 800; border: 1px solid #27272A; } "
            "QPushButton:checked { background: #DC2626; color: #FFFFFF; border: 1px solid #EF4444; }"
        )
        self.btn_vista_grid.clicked.connect(lambda: self._set_subview(0))

        self.btn_vista_table = QPushButton("📋 Vista Tabla")
        self.btn_vista_table.setCheckable(True)
        self.btn_vista_table.setCursor(Qt.PointingHandCursor)
        self.btn_vista_table.setStyleSheet(
            "QPushButton { background: #18181B; color: #94A3B8; padding: 6px 12px; border-radius: 6px; font-weight: 800; border: 1px solid #27272A; } "
            "QPushButton:checked { background: #DC2626; color: #FFFFFF; border: 1px solid #EF4444; }"
        )
        self.btn_vista_table.clicked.connect(lambda: self._set_subview(1))

        subview_grp.addButton(self.btn_vista_grid, 0)
        subview_grp.addButton(self.btn_vista_table, 1)
        header.addWidget(self.btn_vista_grid)
        header.addWidget(self.btn_vista_table)

        header.addStretch()

        header.addWidget(QLabel("💵 Precio Taper Ref.:"))
        self.spn_precio_taper = QDoubleSpinBox()
        self.spn_precio_taper.setRange(0.0, 999.0)
        self.spn_precio_taper.setDecimals(2)
        self.spn_precio_taper.setPrefix("S/ ")
        self.spn_precio_taper.setValue(self.config_repo.get_float("precio_taper_unitario", 1.0))
        self.spn_precio_taper.setStyleSheet(
            "background: #18181B; color: #FDE68A; border: 1px solid #3F3F46; "
            "border-radius: 6px; padding: 4px 8px; font-weight: 800;"
        )
        self.spn_precio_taper.valueChanged.connect(self._on_precio_changed)
        AccessController.apply_readonly_widgets(self._readonly_mode, inputs=[self.spn_precio_taper])
        header.addWidget(self.spn_precio_taper)

        btn_wa = QPushButton("📲 WhatsApp Cuadro")
        btn_wa.setCursor(Qt.PointingHandCursor)
        btn_wa.setStyleSheet(
            "background: #047857; color: #FFFFFF; font-weight: 800; padding: 6px 12px; border-radius: 6px;"
        )
        btn_wa.clicked.connect(self._copiar_whatsapp)
        header.addWidget(btn_wa)

        btn_excel = QPushButton("📥 Exportar Excel")
        btn_excel.setCursor(Qt.PointingHandCursor)
        btn_excel.setStyleSheet(
            "background: #991B1B; color: #FFFFFF; font-weight: 800; padding: 6px 12px; border-radius: 6px;"
        )
        btn_excel.clicked.connect(self._exportar_excel)
        header.addWidget(btn_excel)

        self.btn_edit_sel = QPushButton("👁️ Ver Día" if self._readonly_mode else "✏️ Editar Día")
        btn_edit_sel = self.btn_edit_sel
        btn_edit_sel.setCursor(Qt.PointingHandCursor)
        btn_edit_sel.setStyleSheet(
            "background: #DC2626; color: #FFFFFF; font-weight: 900; padding: 6px 14px; border-radius: 6px;"
        )
        btn_edit_sel.clicked.connect(self._on_editar_seleccionado)
        header.addWidget(btn_edit_sel)

        layout.addLayout(header)

        # Cuadro Superior estilo Imagen 14 (Tapers EFECTIVO, Tapers YAPE + Totales S/)
        top_box = QFrame()
        top_box.setStyleSheet(
            "QFrame { background-color: #141414; border: 1px solid #27272A; "
            "border-left: 4px solid #DC2626; border-radius: 8px; }"
        )
        tb_ly = QHBoxLayout(top_box)
        tb_ly.setContentsMargins(14, 8, 14, 8)
        tb_ly.setSpacing(18)

        self.lbl_res_ef = QLabel("Tapers EFECTIVO: 0 u. (S/ 0.00)")
        self.lbl_res_ef.setStyleSheet("color: #34D399; font-size: 13px; font-weight: 900; border: none;")
        self.lbl_res_yp = QLabel("Tapers YAPE: 0 u. (S/ 0.00)")
        self.lbl_res_yp.setStyleSheet("color: #A78BFA; font-size: 13px; font-weight: 900; border: none;")
        self.lbl_res_tap = QLabel("Total TAPERS: 0 u. (S/ 0.00)")
        self.lbl_res_tap.setStyleSheet("color: #FDE68A; font-size: 13px; font-weight: 900; border: none;")
        self.lbl_res_tk = QLabel("Total TICKETS: 0 (Loc: 0 | Del: 0)")
        self.lbl_res_tk.setStyleSheet("color: #F87171; font-size: 12px; font-weight: 800; border: none;")
        self.lbl_res_canj = QLabel("VALES Canjeados: 0 (Loc: 0 | Del: 0)")
        self.lbl_res_canj.setStyleSheet("color: #F472B6; font-size: 12px; font-weight: 800; border: none;")

        for lbl in (self.lbl_res_ef, self.lbl_res_yp, self.lbl_res_tap, self.lbl_res_tk, self.lbl_res_canj):
            tb_ly.addWidget(lbl)
        tb_ly.addStretch()
        layout.addWidget(top_box)

        # Guía rápida visual para facilitar el llenado
        self.lbl_guia_llenado = QLabel(
            "💡 <b>Cómo llenar Tapers y Canjes:</b> "
            "<b>①</b> Haz doble clic en cualquier día (en Cuadrícula o Tabla) → "
            "<b>②</b> Registra <i>Local (pers./loc)</i> y <i>Ticket Delivery</i> → "
            "<b>③</b> Anota <i>Vales Canjeados (Local / Delivery)</i> → "
            "<b>④</b> Ingresa <i>Tapers EF / Yape</i> (el monto en S/ se calcula automático con el Precio Ref.)."
        )
        self.lbl_guia_llenado.setWordWrap(True)
        self.lbl_guia_llenado.setStyleSheet(
            "background-color: #18181B; color: #E4E4E7; border: 1px solid #27272A; "
            "border-left: 3px solid #F59E0B; border-radius: 6px; padding: 6px 10px; font-size: 11px;"
        )
        layout.addWidget(self.lbl_guia_llenado)

        # Contenedor de 2 Vistas (0: Cuadrícula, 1: Tabla)
        self.view_stack = QStackedWidget()

        # Subvista 0: Cuadrícula visual mensual
        self.widget_grid = self._build_grid_subview()
        self.view_stack.addWidget(self.widget_grid)

        # Subvista 1: Tabla Mensual estilo Excel Imagen 14
        self.table = QTableWidget()
        headers = [
            "Fecha", "Día", "Local\n(pers./loc)", "TICKET\ndelivery",
            "Tapers\nEF (u.)", "Efectivo\n(S/)",
            "Tapers\nYP (u.)", "Yape\n(S/)",
            "VALES\ncanjeados\n(Loc+Del)", "Total\nDELIVERY", "Total\nTAPERS",
            "Total\nTICKETS", "Total\nCobrado S/", "Observación", "Acción"
        ]
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        hdr = self.table.horizontalHeader()
        for c in range(len(headers)):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(13, QHeaderView.Stretch)
        self.table.setStyleSheet("""
            QTableWidget {
                background-color: #111113;
                alternate-background-color: #18181B;
                gridline-color: #27272A;
                color: #F8FAFC;
                border: 1px solid #3F3F46;
                border-radius: 6px;
            }
            QHeaderView::section {
                background-color: #7F1D1D;
                color: #FFFFFF;
                font-weight: 900;
                font-size: 11px;
                padding: 6px;
                border: 1px solid #991B1B;
            }
        """)
        self.table.cellClicked.connect(lambda r, _c: self._on_row_selected(r))
        self.table.cellDoubleClicked.connect(lambda r, _c: self._editar_fila(r))
        self.view_stack.addWidget(self.table)
        layout.addWidget(self.view_stack, 1)

    def _build_grid_subview(self) -> QWidget:
        cont = QWidget()
        ly = QVBoxLayout(cont)
        ly.setContentsMargins(0, 0, 0, 0)
        ly.setSpacing(6)

        days_hdr = QHBoxLayout()
        days_hdr.setSpacing(8)
        for idx, d_name in enumerate(["LUNES", "MARTES", "MIÉRCOLES", "JUEVES", "VIERNES", "SÁBADO", "DOMINGO"]):
            is_wend = idx in (5, 6)
            lbl = QLabel(d_name)
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setStyleSheet(
                f"background-color: {'#271214' if is_wend else '#18181B'}; "
                f"color: {'#FCA5A5' if is_wend else '#94A3B8'}; "
                "font-size: 11px; font-weight: 900; padding: 6px; border-radius: 6px;"
            )
            days_hdr.addWidget(lbl)
        ly.addLayout(days_hdr)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        self.grid_container = QWidget()
        self.grid_layout = QGridLayout(self.grid_container)
        self.grid_layout.setContentsMargins(0, 0, 0, 0)
        self.grid_layout.setSpacing(8)
        scroll.setWidget(self.grid_container)
        ly.addWidget(scroll, 1)
        return cont

    def _set_subview(self, mode: int):
        mode = 1 if int(mode) == 1 else 0
        self.view_stack.setCurrentIndex(mode)
        self.btn_vista_grid.setChecked(mode == 0)
        self.btn_vista_table.setChecked(mode == 1)

    def _on_row_selected(self, row: int):
        if row < 0 or row >= len(self.rows_mes):
            return
        self._selected_row = row
        if self.table.currentRow() != row:
            self.table.blockSignals(True)
            self.table.selectRow(row)
            self.table.blockSignals(False)
        for cell in self._grid_cells:
            if not cell.es_otro_mes:
                cell.set_selected(cell.row_idx == row)

    def set_readonly_mode(self, readonly: bool):
        self._readonly_mode = bool(readonly)
        AccessController.apply_readonly_widgets(
            self._readonly_mode,
            inputs=[getattr(self, "spn_precio_taper", None)],
        )
        if hasattr(self, "btn_edit_sel"):
            self.btn_edit_sel.setText("👁️ Ver Día" if self._readonly_mode else "✏️ Editar Día")
        for btn in getattr(self, "_row_edit_btns", []):
            btn.setText("👁️ Ver" if self._readonly_mode else "✏️ Editar")
        if self.rows_mes:
            self._render_grid()

    def _on_precio_changed(self, val: float):
        if getattr(self, "_readonly_mode", False):
            return
        try:
            self.config_repo.set_valor(
                "precio_taper_unitario",
                f"{val:.2f}",
                usuario="USUARIO",
                motivo="Precio de referencia taper actualizado",
            )
        except Exception:
            pass

    @staticmethod
    def _cell(txt: str, color: str = "#E2E8F0", align=Qt.AlignCenter, bold: bool = False, bg: Optional[str] = None) -> QTableWidgetItem:
        it = QTableWidgetItem(txt)
        it.setTextAlignment(align)
        it.setForeground(QColor(color))
        if bg:
            it.setBackground(QColor(bg))
        if bold:
            f = it.font()
            f.setBold(True)
            it.setFont(f)
        return it

    def cargar_datos(self):
        anio, mes, local = self.current_anio, self.current_mes, self.current_local
        num_dias = calendar.monthrange(anio, mes)[1]
        mapa = self.service.get_mapa_mes(anio, mes, local_id=local)

        self.rows_mes = []
        tot_tk_loc = tot_tk_del = 0
        tot_ef_cant = tot_yp_cant = 0
        tot_canj_loc = tot_canj_del = 0
        tot_deliv_col = tot_tap_col = tot_tk_col = 0
        tot_pago_ef = tot_pago_yp = tot_cobrado = 0.0

        hoy_str = date.today().strftime("%Y-%m-%d")
        row_hoy = -1

        for d_num in range(1, num_dias + 1):
            f_iso = f"{anio:04d}-{mes:02d}-{d_num:02d}"
            dt = datetime(anio, mes, d_num)
            dia_sem = DIAS_SEMANA_ES[dt.weekday()].lower()
            info = mapa.get(f_iso, {})

            tk_loc = int(info.get("tickets_local", 0) or 0)
            tk_del = int(info.get("tickets_delivery", 0) or 0)
            ef_cant = int(info.get("tapers_efectivo_cant", 0) or 0)
            yp_cant = int(info.get("tapers_yape_cant", 0) or 0)
            pago_ef = round(float(info.get("pago_efectivo", 0.0) or 0.0), 2)
            pago_yp = round(float(info.get("pago_yape", 0.0) or 0.0), 2)
            canj_loc = int(info.get("vales_canjeados_local", 0) or 0)
            canj_del = int(info.get("vales_canjeados_delivery", 0) or 0)
            canj_tot = canj_loc + canj_del
            tot_tap = (ef_cant + yp_cant) if (ef_cant + yp_cant) > 0 else int(info.get("cantidad_tapers", 0) or 0)
            tot_deliv = tot_tap if tot_tap > 0 else tk_del
            tot_tk = tk_loc + tk_del
            cob_tot = round(pago_ef + pago_yp, 2)

            if f_iso == hoy_str:
                row_hoy = d_num - 1

            self.rows_mes.append({
                "fecha": f_iso,
                "fecha_disp": dt.strftime("%d/%m/%Y"),
                "dia_semana": dia_sem,
                "tickets_local": tk_loc,
                "tickets_delivery": tk_del,
                "tapers_efectivo_cant": ef_cant,
                "pago_efectivo": pago_ef,
                "tapers_yape_cant": yp_cant,
                "pago_yape": pago_yp,
                "vales_canjeados_local": canj_loc,
                "vales_canjeados_delivery": canj_del,
                "vales_canjeados_total": canj_tot,
                "total_delivery": tot_deliv,
                "total_tapers": tot_tap,
                "total_tickets": tot_tk,
                "total_cobrado": cob_tot,
                "gasto_delivery": float(info.get("gasto_delivery", 0.0) or 0.0),
                "medio_pago_gasto": info.get("medio_pago_gasto", "EFECTIVO"),
                "descripcion": info.get("descripcion", ""),
            })

            tot_tk_loc += tk_loc
            tot_tk_del += tk_del
            tot_ef_cant += ef_cant
            tot_yp_cant += yp_cant
            tot_canj_loc += canj_loc
            tot_canj_del += canj_del
            tot_deliv_col += tot_deliv
            tot_tap_col += tot_tap
            tot_tk_col += tot_tk
            tot_pago_ef = round(tot_pago_ef + pago_ef, 2)
            tot_pago_yp = round(tot_pago_yp + pago_yp, 2)
            tot_cobrado = round(tot_cobrado + cob_tot, 2)

        # Render resumen superior
        tot_canj_mes = tot_canj_loc + tot_canj_del
        self.lbl_res_ef.setText(f"Tapers EFECTIVO: {tot_ef_cant} u. (S/ {tot_pago_ef:,.2f})")
        self.lbl_res_yp.setText(f"Tapers YAPE: {tot_yp_cant} u. (S/ {tot_pago_yp:,.2f})")
        self.lbl_res_tap.setText(f"Total TAPERS: {tot_tap_col} u. (S/ {tot_cobrado:,.2f})")
        self.lbl_res_tk.setText(f"Total TICKETS: {tot_tk_col} (Loc: {tot_tk_loc} | Del: {tot_tk_del})")
        self.lbl_res_canj.setText(f"VALES Canjeados: {tot_canj_mes} (Loc: {tot_canj_loc} | Del: {tot_canj_del})")

        # Render filas + fila TOTAL MES
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(self.rows_mes) + 1)
        self._row_edit_btns = []

        for r, d in enumerate(self.rows_mes):
            es_hoy = (d["fecha"] == hoy_str)
            f_txt = f"📍 {d['fecha_disp']}" if es_hoy else d["fecha_disp"]
            self.table.setItem(r, 0, self._cell(f_txt, "#F87171" if es_hoy else "#FFFFFF", bold=es_hoy))
            self.table.setItem(r, 1, self._cell(d["dia_semana"], "#94A3B8"))
            self.table.setItem(r, 2, self._cell(str(d["tickets_local"])))
            self.table.setItem(r, 3, self._cell(str(d["tickets_delivery"]), "#F87171"))
            self.table.setItem(r, 4, self._cell(str(d["tapers_efectivo_cant"]), "#6EE7B7"))
            self.table.setItem(r, 5, self._cell(f"S/ {d['pago_efectivo']:,.2f}", "#34D399", Qt.AlignRight | Qt.AlignVCenter))
            self.table.setItem(r, 6, self._cell(str(d["tapers_yape_cant"]), "#C4B5FD"))
            self.table.setItem(r, 7, self._cell(f"S/ {d['pago_yape']:,.2f}", "#A78BFA", Qt.AlignRight | Qt.AlignVCenter))
            canj_str = (
                f"{d['vales_canjeados_total']} ({d['vales_canjeados_local']}+{d['vales_canjeados_delivery']})"
                if (d["vales_canjeados_local"] > 0 and d["vales_canjeados_delivery"] > 0)
                else str(d["vales_canjeados_total"])
            )
            self.table.setItem(r, 8, self._cell(canj_str, "#F472B6"))
            self.table.setItem(r, 9, self._cell(str(d["total_delivery"]), "#FBBF24", bold=True))
            self.table.setItem(r, 10, self._cell(str(d["total_tapers"]), "#FDE68A", bold=True))
            self.table.setItem(r, 11, self._cell(str(d["total_tickets"]), "#FCA5A5", bold=True))
            self.table.setItem(r, 12, self._cell(f"S/ {d['total_cobrado']:,.2f}", "#FFFFFF", Qt.AlignRight | Qt.AlignVCenter, bold=True))
            self.table.setItem(r, 13, self._cell(d["descripcion"] or "", "#CBD5E1", Qt.AlignLeft | Qt.AlignVCenter))

            btn_ed = QPushButton("👁️ Ver" if self._readonly_mode else "✏️ Editar")
            btn_ed.setCursor(Qt.PointingHandCursor)
            btn_ed.setStyleSheet(
                "QPushButton { background: #18181B; color: #FFFFFF; border: 1px solid #3F3F46; "
                "border-radius: 4px; font-size: 11px; font-weight: 700; padding: 3px 8px; } "
                "QPushButton:hover { border-color: #F59E0B; color: #FBBF24; }"
            )
            btn_ed.clicked.connect(lambda _=False, row_idx=r: self._editar_fila(row_idx))
            self._row_edit_btns.append(btn_ed)
            self.table.setCellWidget(r, 14, btn_ed)

        # Fila TOTAL MES (última fila fija estilo Imagen 14)
        tr = len(self.rows_mes)
        bg_tot = "#271214"
        self.table.setItem(tr, 0, self._cell("TOTAL MES", "#FFFFFF", bold=True, bg=bg_tot))
        self.table.setItem(tr, 1, self._cell("—", "#94A3B8", bold=True, bg=bg_tot))
        self.table.setItem(tr, 2, self._cell(str(tot_tk_loc), "#FFFFFF", bold=True, bg=bg_tot))
        self.table.setItem(tr, 3, self._cell(str(tot_tk_del), "#F87171", bold=True, bg=bg_tot))
        self.table.setItem(tr, 4, self._cell(str(tot_ef_cant), "#6EE7B7", bold=True, bg=bg_tot))
        self.table.setItem(tr, 5, self._cell(f"S/ {tot_pago_ef:,.2f}", "#34D399", Qt.AlignRight | Qt.AlignVCenter, bold=True, bg=bg_tot))
        self.table.setItem(tr, 6, self._cell(str(tot_yp_cant), "#C4B5FD", bold=True, bg=bg_tot))
        self.table.setItem(tr, 7, self._cell(f"S/ {tot_pago_yp:,.2f}", "#A78BFA", Qt.AlignRight | Qt.AlignVCenter, bold=True, bg=bg_tot))
        self.table.setItem(tr, 8, self._cell(f"{tot_canj_mes}", "#F472B6", bold=True, bg=bg_tot))
        self.table.setItem(tr, 9, self._cell(str(tot_deliv_col), "#FBBF24", bold=True, bg=bg_tot))
        self.table.setItem(tr, 10, self._cell(str(tot_tap_col), "#FDE68A", bold=True, bg=bg_tot))
        self.table.setItem(tr, 11, self._cell(str(tot_tk_col), "#FCA5A5", bold=True, bg=bg_tot))
        self.table.setItem(tr, 12, self._cell(f"S/ {tot_cobrado:,.2f}", "#10B981", Qt.AlignRight | Qt.AlignVCenter, bold=True, bg=bg_tot))
        self.table.setItem(tr, 13, self._cell("Totales del mes", "#E2E8F0", Qt.AlignLeft | Qt.AlignVCenter, bold=True, bg=bg_tot))
        self.table.setItem(tr, 14, self._cell("", "#94A3B8", bg=bg_tot))

        self.table.setUpdatesEnabled(True)
        if row_hoy >= 0:
            it_h = self.table.item(row_hoy, 0)
            if it_h:
                self.table.scrollToItem(it_h)
            if self._selected_row < 0:
                self._selected_row = row_hoy

        self._render_grid()

    def _render_grid(self):
        if not hasattr(self, "grid_layout"):
            return
        self.grid_container.setUpdatesEnabled(False)
        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._grid_cells = []

        hoy_str = date.today().strftime("%Y-%m-%d")
        cal = calendar.monthcalendar(self.current_anio, self.current_mes)
        for r, week in enumerate(cal):
            for c, dia_num in enumerate(week):
                if dia_num == 0:
                    cell = ControlTaperGridCell(es_otro_mes=True)
                else:
                    row_idx = dia_num - 1
                    d = self.rows_mes[row_idx] if 0 <= row_idx < len(self.rows_mes) else {}
                    cell = ControlTaperGridCell(
                        row_data=d,
                        row_idx=row_idx,
                        dia_num=dia_num,
                        es_otro_mes=False,
                        es_hoy=(d.get("fecha") == hoy_str),
                        is_selected=(row_idx == self._selected_row),
                        readonly_mode=self._readonly_mode,
                    )
                    cell.clicked.connect(self._on_row_selected)
                    cell.doubleClicked.connect(self._editar_fila)
                    self._grid_cells.append(cell)
                self.grid_layout.addWidget(cell, r, c)
        self.grid_container.setUpdatesEnabled(True)

    def _on_editar_seleccionado(self):
        row = self._selected_row if 0 <= self._selected_row < len(self.rows_mes) else self.table.currentRow()
        if row < 0 or row >= len(self.rows_mes):
            QMessageBox.information(self, "Aviso", "Seleccione una fila o día en la cuadrícula para editar.")
            return
        self._editar_fila(row)

    def _editar_fila(self, row: int):
        if row < 0 or row >= len(self.rows_mes):
            return
        d = self.rows_mes[row]
        eff_local = LOCAL_RESTAURANTE
        dlg = EditarDiaControlTapersDialog(
            fecha_str=d["fecha"],
            dia_sem=d["dia_semana"],
            local_id=eff_local,
            precio_taper_ref=self.spn_precio_taper.value(),
            row_data=d,
            parent=self,
            readonly=self._readonly_mode,
        )
        if dlg.exec() == QDialog.Accepted:
            data = dlg.get_data()
            actor = AuthService.get_active_user(self.service.repo.db)
            cant_total = data["tapers_efectivo_cant"] + data["tapers_yape_cant"]
            ok, msg, _ = self.service.guardar_o_actualizar_dia(
                fecha=data["fecha"],
                cantidad_tapers=cant_total,
                pago_efectivo=data["pago_efectivo"],
                pago_yape=data["pago_yape"],
                gasto_delivery=data["gasto_delivery"],
                medio_pago_gasto=data["medio_pago_gasto"],
                local_id=eff_local,
                observacion=data["observacion"],
                usuario=actor.username,
                rol=actor.rol,
                motivo=data["motivo"],
                precio_taper=self.spn_precio_taper.value(),
                tickets_local=data["tickets_local"],
                tickets_delivery=data["tickets_delivery"],
                tapers_efectivo_cant=data["tapers_efectivo_cant"],
                tapers_yape_cant=data["tapers_yape_cant"],
                vales_canjeados_local=data["vales_canjeados_local"],
                vales_canjeados_delivery=data["vales_canjeados_delivery"],
            )
            if ok:
                ToastManager.show_success(f"Control de Tapers ({data['fecha']}) guardado", self)
                self.cargar_datos()
                self.datos_actualizados.emit()
            else:
                QMessageBox.warning(self, "Error", msg)

    def _copiar_whatsapp(self):
        sede = LOCAL_NAMES.get(self.current_local, self.current_local.upper())
        txt = (
            f"🍱 *CONTROL MENSUAL DE TAPERS, TICKETS Y CANJES — {sede}*\n"
            f"📅 *Período:* {self.current_mes:02d}/{self.current_anio}\n"
            f"───────────────────────────\n"
            f"💵 *{self.lbl_res_ef.text()}*\n"
            f"📱 *{self.lbl_res_yp.text()}*\n"
            f"📦 *{self.lbl_res_tap.text()}*\n"
            f"🎫 *{self.lbl_res_tk.text()}*\n"
            f"🎟️ *{self.lbl_res_canj.text()}*\n"
            f"🌟 *LA PROVINCIAL*"
        )
        QApplication.clipboard().setText(txt)
        ToastManager.show_success("📋 Resumen de Control Tapers copiado para WhatsApp", self)

    def _exportar_excel(self):
        default_name = f"Control_Tapers_{self.current_local}_{self.current_anio}_{self.current_mes:02d}.xlsx"
        path, _ = QFileDialog.getSaveFileName(self, "Guardar Control Tapers Excel", default_name, "Excel (*.xlsx)")
        if not path:
            return
        try:
            import openpyxl
            from openpyxl.styles import Font, PatternFill

            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Control_Tapers"

            headers = [
                "Fecha", "Día", "Local (pers/loc)", "TICKET delivery",
                "Efectivo (tapers)", "Efectivo (S/)", "Yape (tapers)", "Yape (S/)",
                "VALES canjeados", "Total DELIVERY", "Total TAPERS", "Total TICKETS",
                "Total S/", "Observación",
            ]
            ws.append(headers)
            hdr_fill = PatternFill(start_color="991B1B", end_color="991B1B", fill_type="solid")
            hdr_font = Font(color="FFFFFF", bold=True)
            for cell in ws[1]:
                cell.fill = hdr_fill
                cell.font = hdr_font

            for d in self.rows_mes:
                ws.append([
                    d["fecha_disp"], d["dia_semana"], d["tickets_local"], d["tickets_delivery"],
                    d["tapers_efectivo_cant"], d["pago_efectivo"], d["tapers_yape_cant"], d["pago_yape"],
                    d["vales_canjeados_total"], d["total_delivery"], d["total_tapers"],
                    d["total_tickets"], d["total_cobrado"], d["descripcion"],
                ])

            ws.append([
                "TOTAL MES", "",
                sum(d["tickets_local"] for d in self.rows_mes),
                sum(d["tickets_delivery"] for d in self.rows_mes),
                sum(d["tapers_efectivo_cant"] for d in self.rows_mes),
                sum(d["pago_efectivo"] for d in self.rows_mes),
                sum(d["tapers_yape_cant"] for d in self.rows_mes),
                sum(d["pago_yape"] for d in self.rows_mes),
                sum(d["vales_canjeados_total"] for d in self.rows_mes),
                sum(d["total_delivery"] for d in self.rows_mes),
                sum(d["total_tapers"] for d in self.rows_mes),
                sum(d["total_tickets"] for d in self.rows_mes),
                sum(d["total_cobrado"] for d in self.rows_mes),
                "",
            ])
            wb.save(path)
            ToastManager.show_success("📥 Excel de Control de Tapers exportado", self)
        except Exception as e:
            QMessageBox.warning(self, "Error al exportar", str(e))

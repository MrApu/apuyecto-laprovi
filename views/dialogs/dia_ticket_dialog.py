from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QSpinBox, QDoubleSpinBox, QComboBox, QLineEdit, QFrame, QMessageBox,
    QWidget, QGridLayout, QScrollArea
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QColor, QGuiApplication
from typing import Optional, Callable, Tuple, Dict, Any
from models.ticket import TicketDiario, DIAS_SEMANA_ES
from models.vale import Vale
from datetime import datetime
from controllers.access_controller import AccessController
from views.components.dialog_helper import ajustar_dialogo_a_pantalla
from views.styles.theme import ARROW_QSS
import inspect

class DiaTicketDialog(QDialog):
    """
    Diálogo emergente moderno e interactivo para registrar y editar
    los tickets diarios de la policía (Para Unidad, Local) y el control
    integral de Vales Policiales (Vales entregados, Vales canjeados y Saldo restante).
    """
    guardado = Signal(TicketDiario)
    siguiente_dia_solicitado = Signal(str)  # Emite la fecha siguiente
    cobranza_registrada = Signal()

    def __init__(
        self,
        ticket_diario: TicketDiario,
        vale: Optional[Vale] = None,
        parent=None,
        on_save_callback: Optional[Callable] = None,
        tiene_siguiente: bool = False,
        taper_info: Optional[Dict[str, Any]] = None,
        readonly: bool = False,
    ):
        super().__init__(parent)
        self.ticket_diario = ticket_diario
        self.vale = vale
        self.taper_info = taper_info or {}
        self.on_save_callback = on_save_callback
        self.tiene_siguiente = tiene_siguiente
        self.readonly = bool(readonly)
        self._quick_buttons = []
        self.setWindowTitle(
            f"👁️ Solo Lectura — Tickets, Vales y Tapers — {ticket_diario.fecha}"
            if self.readonly else
            f"Control Diario de Tickets, Vales y Tapers — {ticket_diario.fecha}"
        )
        from views.components.dialog_helper import _active_screen_geometry
        self.setModal(True)
        self._avail_w_init = _active_screen_geometry(self).width()
        self._init_ui()
        self._cargar_datos()
        use_two_cols = getattr(self, "_avail_w_init", 1280) >= 1100
        ajustar_dialogo_a_pantalla(
            self,
            scroll_area=self.scroll_area,
            min_w=920 if use_two_cols else 560,
        )

    def _init_ui(self):
        self.setStyleSheet("""
            QDialog {
                background-color: #0B0F19;
                color: #F8FAFC;
            }
            QFrame.CardSection {
                background-color: #111827;
                border: 1px solid #1F2937;
                border-radius: 10px;
                padding: 10px;
            }
            QLabel.SectionTitle {
                color: #94A3B8;
                font-size: 11px;
                font-weight: 800;
                text-transform: uppercase;
                letter-spacing: 0.5px;
            }
            QSpinBox {
                background-color: #1F2937;
                border: 1px solid #374151;
                border-radius: 6px;
                color: #F8FAFC;
                font-size: 18px;
                font-weight: bold;
                padding: 6px 32px 6px 10px;
                min-height: 38px;
            }
            QSpinBox:focus {
                border: 1px solid #EF4444;
                background-color: #141414;
            }
            QDoubleSpinBox, QComboBox {
                background-color: #1F2937;
                border: 1px solid #374151;
                border-radius: 6px;
                color: #F8FAFC;
                font-size: 13px;
                font-weight: 700;
                padding: 5px 8px;
                min-height: 30px;
            }
            QDoubleSpinBox:focus, QComboBox:focus {
                border: 1px solid #FBBF24;
                background-color: #141414;
            }
            QLineEdit {
                background-color: #1F2937;
                border: 1px solid #374151;
                border-radius: 6px;
                color: #F8FAFC;
                font-size: 13px;
                padding: 8px 12px;
            }
            QLineEdit:focus {
                border: 1px solid #EF4444;
                background-color: #141414;
            }
            QPushButton.QuickBtn {
                background-color: #18181B;
                border: 1px solid #3F3F46;
                border-radius: 4px;
                color: #E2E8F0;
                font-size: 11px;
                font-weight: bold;
                padding: 4px 8px;
                min-width: 32px;
            }
            QPushButton.QuickBtn:hover {
                background-color: #DC2626;
                color: #FFFFFF;
                border-color: #EF4444;
            }
            QPushButton.PrimaryBtn {
                background-color: #DC2626;
                color: white;
                font-weight: 800;
                font-size: 12px;
                border-radius: 6px;
                padding: 8px 12px;
                border: none;
            }
            QPushButton.PrimaryBtn:hover {
                background-color: #B91C1C;
            }
            QPushButton.NextBtn {
                background-color: #991B1B;
                color: white;
                font-weight: 800;
                font-size: 12px;
                border-radius: 6px;
                padding: 8px 11px;
                border: none;
            }
            QPushButton.NextBtn:hover {
                background-color: #7F1D1D;
            }
            QPushButton.CancelBtn {
                background-color: #1F2937;
                color: #94A3B8;
                font-weight: bold;
                font-size: 12px;
                border-radius: 6px;
                padding: 8px 11px;
                border: 1px solid #374151;
            }
            QPushButton.CancelBtn:hover {
                background-color: #374151;
                color: #F8FAFC;
            }
        """ + ARROW_QSS)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 14, 16, 14)
        main_layout.setSpacing(10)

        # Header with Date and Badge (Fixed Top)
        header_layout = QHBoxLayout()
        icon_lbl = QLabel("📅")
        icon_lbl.setFont(QFont("Segoe UI Emoji", 22))
        header_layout.addWidget(icon_lbl)

        title_vbox = QVBoxLayout()
        self.lbl_header_date = QLabel()
        self.lbl_header_date.setWordWrap(True)
        self.lbl_header_date.setStyleSheet("font-size: 16px; font-weight: 900; color: #F87171;")
        self.lbl_header_sub = QLabel()
        self.lbl_header_sub.setWordWrap(True)
        self.lbl_header_sub.setStyleSheet("font-size: 12px; color: #94A3B8;")
        title_vbox.addWidget(self.lbl_header_date)
        title_vbox.addWidget(self.lbl_header_sub)
        header_layout.addLayout(title_vbox, 1)

        self.lbl_sede_badge = QLabel("LA PROVINCIAL RESTAURANTE")
        self.lbl_sede_badge.setStyleSheet("background-color: #271214; color: #FCA5A5; border: 1px solid #991B1B; padding: 6px 12px; border-radius: 6px; font-weight: bold; font-size: 11px;")
        header_layout.addWidget(self.lbl_sede_badge)
        main_layout.addLayout(header_layout)

        # Scrollable Body Container (so small laptop screens never cut off content)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll_area.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        scroll_content = QWidget()
        scroll_content.setStyleSheet("background: transparent;")
        body_layout = QVBoxLayout(scroll_content)
        body_layout.setContentsMargins(0, 0, 6, 4)
        body_layout.setSpacing(10)

        # Live Total Banner
        self.total_card = QFrame()
        self.total_card.setStyleSheet("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #450A0A, stop:1 #18181B); border: 1px solid #DC2626; border-radius: 8px; padding: 8px 10px;")
        tot_layout = QHBoxLayout(self.total_card)
        tot_layout.setContentsMargins(12, 4, 12, 4)

        lbl_tot_text = QLabel("TOTAL TICKETS POLICIALES:")
        lbl_tot_text.setStyleSheet("color: #FCA5A5; font-size: 13px; font-weight: 800; letter-spacing: 0.5px;")
        self.lbl_total_value = QLabel("0")
        self.lbl_total_value.setStyleSheet("color: #F87171; font-size: 24px; font-weight: 900;")

        tot_layout.addWidget(lbl_tot_text)
        tot_layout.addStretch()
        tot_layout.addWidget(self.lbl_total_value)
        body_layout.addWidget(self.total_card)

        # Disposición responsiva: 2 columnas cuando hay ancho suficiente en pantalla (>= 960px)
        # para mostrar todo sin recortes ni scroll; 1 columna apilada en pantallas muy estrechas.
        use_two_cols = getattr(self, "_avail_w_init", 1280) >= 1100
        cols_box = QHBoxLayout() if use_two_cols else QVBoxLayout()
        cols_box.setSpacing(12)

        # Columna / Tarjeta Izquierda: Tickets y Vales
        card = QFrame()
        card.setProperty("class", "CardSection")
        card_layout = QVBoxLayout(card)
        card_layout.setSpacing(10)

        # Columna / Tarjeta Derecha: Tapers, Delivery y Observaciones
        card_right = QFrame()
        card_right.setProperty("class", "CardSection")
        right_layout = QVBoxLayout(card_right)
        right_layout.setSpacing(10)

        # Row 1: Para Unidad
        sec1_layout = QVBoxLayout()
        h_u = QHBoxLayout()
        lbl_u = QLabel("👮 Tickets Para Unidad (*):")
        lbl_u.setWordWrap(True)
        lbl_u.setStyleSheet("color: #E2E8F0; font-size: 13px; font-weight: bold;")
        h_u.addWidget(lbl_u, 1)
        
        for inc in [1, 5, 10]:
            btn = QPushButton(f"+{inc}")
            btn.setProperty("class", "QuickBtn")
            btn.clicked.connect(lambda _, delta=inc: self._add_unidad(delta))
            self._quick_buttons.append(btn)
            h_u.addWidget(btn)
        btn_dec_u = QPushButton("-1")
        btn_dec_u.setProperty("class", "QuickBtn")
        btn_dec_u.clicked.connect(lambda: self._add_unidad(-1))
        self._quick_buttons.append(btn_dec_u)
        h_u.addWidget(btn_dec_u)

        sec1_layout.addLayout(h_u)
        self.spn_unidad = QSpinBox()
        self.spn_unidad.setRange(0, 9999)
        self.spn_unidad.valueChanged.connect(self._on_values_changed)
        sec1_layout.addWidget(self.spn_unidad)
        card_layout.addLayout(sec1_layout)

        # Row 2: En Local
        sec2_layout = QVBoxLayout()
        h_l = QHBoxLayout()
        lbl_l = QLabel("🍽️ Tickets en Local (*):")
        lbl_l.setWordWrap(True)
        lbl_l.setStyleSheet("color: #E2E8F0; font-size: 13px; font-weight: bold;")
        h_l.addWidget(lbl_l, 1)

        for inc in [1, 5, 10]:
            btn = QPushButton(f"+{inc}")
            btn.setProperty("class", "QuickBtn")
            btn.clicked.connect(lambda _, delta=inc: self._add_local(delta))
            self._quick_buttons.append(btn)
            h_l.addWidget(btn)
        btn_dec_l = QPushButton("-1")
        btn_dec_l.setProperty("class", "QuickBtn")
        btn_dec_l.clicked.connect(lambda: self._add_local(-1))
        self._quick_buttons.append(btn_dec_l)
        h_l.addWidget(btn_dec_l)

        sec2_layout.addLayout(h_l)
        self.spn_local = QSpinBox()
        self.spn_local.setRange(0, 9999)
        self.spn_local.valueChanged.connect(self._on_values_changed)
        sec2_layout.addWidget(self.spn_local)
        card_layout.addLayout(sec2_layout)

        # Row 3: Vales Policiales: Entregados vs Canjeados
        sec3_layout = QVBoxLayout()
        sec3_layout.setSpacing(6)

        lbl_v_header = QLabel("🎟️ Control de Vales: Entregados vs Canjeados:")
        lbl_v_header.setWordWrap(True)
        lbl_v_header.setStyleSheet("color: #F8FAFC; font-size: 13px; font-weight: 800; border-top: 1px dashed #334155; padding-top: 8px;")
        sec3_layout.addWidget(lbl_v_header)

        # 3A: Vales Entregados
        h_vent = QHBoxLayout()
        lbl_vent = QLabel("📤 Vales Entregados a la Unidad:")
        lbl_vent.setWordWrap(True)
        lbl_vent.setStyleSheet("color: #F59E0B; font-size: 12px; font-weight: bold;")
        h_vent.addWidget(lbl_vent, 1)
        for inc in [1, 5, 10]:
            btn = QPushButton(f"+{inc}")
            btn.setProperty("class", "QuickBtn")
            btn.clicked.connect(lambda _, delta=inc: self._add_vales_entregados(delta))
            self._quick_buttons.append(btn)
            h_vent.addWidget(btn)
        btn_dec_vent = QPushButton("-1")
        btn_dec_vent.setProperty("class", "QuickBtn")
        btn_dec_vent.clicked.connect(lambda: self._add_vales_entregados(-1))
        self._quick_buttons.append(btn_dec_vent)
        h_vent.addWidget(btn_dec_vent)
        sec3_layout.addLayout(h_vent)

        self.spn_vales_entregados = QSpinBox()
        self.spn_vales_entregados.setRange(0, 9999)
        self.spn_vales_entregados.valueChanged.connect(self._on_values_changed)
        sec3_layout.addWidget(self.spn_vales_entregados)

        # 3B: Vales Canjeados / Consumidos
        h_vcanj = QHBoxLayout()
        lbl_vcanj = QLabel("📥 Vales Canjeados / Consumidos:")
        lbl_vcanj.setWordWrap(True)
        lbl_vcanj.setStyleSheet("color: #10B981; font-size: 12px; font-weight: bold;")
        h_vcanj.addWidget(lbl_vcanj, 1)
        for inc in [1, 5, 10]:
            btn = QPushButton(f"+{inc}")
            btn.setProperty("class", "QuickBtn")
            btn.clicked.connect(lambda _, delta=inc: self._add_vales_canjeados(delta))
            self._quick_buttons.append(btn)
            h_vcanj.addWidget(btn)
        btn_dec_vcanj = QPushButton("-1")
        btn_dec_vcanj.setProperty("class", "QuickBtn")
        btn_dec_vcanj.clicked.connect(lambda: self._add_vales_canjeados(-1))
        self._quick_buttons.append(btn_dec_vcanj)
        h_vcanj.addWidget(btn_dec_vcanj)
        sec3_layout.addLayout(h_vcanj)

        self.spn_vales_canjeados = QSpinBox()
        self.spn_vales_canjeados.setRange(0, 9999)
        self.spn_vales_canjeados.valueChanged.connect(self._on_values_changed)
        sec3_layout.addWidget(self.spn_vales_canjeados)

        # Alias for backward compatibility
        self.spn_vales = self.spn_vales_canjeados

        # 3C: Live Banner Saldo de Vales
        self.vales_saldo_card = QFrame()
        self.vales_saldo_card.setStyleSheet("background: #0F172A; border: 1px solid #1E293B; border-radius: 6px; padding: 6px;")
        h_val_saldo = QHBoxLayout(self.vales_saldo_card)
        h_val_saldo.setContentsMargins(8, 4, 8, 4)
        lbl_val_saldo_title = QLabel("⚖️ VALES RESTANTES:")
        lbl_val_saldo_title.setStyleSheet("color: #94A3B8; font-size: 11px; font-weight: 800;")
        self.lbl_saldo_vales_value = QLabel("0 al día")
        self.lbl_saldo_vales_value.setStyleSheet("color: #10B981; font-size: 13px; font-weight: 900;")
        h_val_saldo.addWidget(lbl_val_saldo_title)
        h_val_saldo.addStretch()
        h_val_saldo.addWidget(self.lbl_saldo_vales_value)
        sec3_layout.addWidget(self.vales_saldo_card)

        card_layout.addLayout(sec3_layout)

        # Row 3.5: Cuadro de Tapers del Día (Conteo, Pagos Efectivo/Yape y Gasto Delivery)
        tapers_card = QFrame()
        tapers_card.setStyleSheet(
            "QFrame { background-color: #0F172A; border: 1px solid #F59E0B; "
            "border-radius: 8px; padding: 8px; }"
        )
        tapers_ly = QVBoxLayout(tapers_card)
        tapers_ly.setContentsMargins(10, 8, 10, 8)
        tapers_ly.setSpacing(6)

        h_tap_hdr = QHBoxLayout()
        lbl_tap_hdr = QLabel("📦 Tapers del Día (Conteo, Pagos y Delivery):")
        lbl_tap_hdr.setWordWrap(True)
        lbl_tap_hdr.setStyleSheet("color: #FBBF24; font-size: 12px; font-weight: 900; border: none;")
        h_tap_hdr.addWidget(lbl_tap_hdr, 1)

        for inc in [1, 5, 10]:
            btn_t = QPushButton(f"+{inc}")
            btn_t.setProperty("class", "QuickBtn")
            btn_t.clicked.connect(lambda _, delta=inc: self._add_tapers(delta))
            self._quick_buttons.append(btn_t)
            h_tap_hdr.addWidget(btn_t)
        btn_dec_t = QPushButton("-1")
        btn_dec_t.setProperty("class", "QuickBtn")
        btn_dec_t.clicked.connect(lambda: self._add_tapers(-1))
        self._quick_buttons.append(btn_dec_t)
        h_tap_hdr.addWidget(btn_dec_t)
        tapers_ly.addLayout(h_tap_hdr)

        self.spn_tapers = QSpinBox()
        self.spn_tapers.setRange(0, 9999)
        self.spn_tapers.setSuffix(" tapers")
        self.spn_tapers.valueChanged.connect(self._on_values_changed)
        tapers_ly.addWidget(self.spn_tapers)

        grid_tap = QGridLayout()
        grid_tap.setSpacing(6)

        lbl_tef = QLabel("💵 Cobro Efectivo:")
        lbl_tef.setStyleSheet("color: #34D399; font-size: 11px; font-weight: 700; border: none;")
        self.spn_taper_efectivo = QDoubleSpinBox()
        self.spn_taper_efectivo.setRange(0.0, 999999.0)
        self.spn_taper_efectivo.setDecimals(2)
        self.spn_taper_efectivo.setPrefix("S/ ")
        self.spn_taper_efectivo.valueChanged.connect(self._on_values_changed)

        lbl_typ = QLabel("📱 Cobro Yape:")
        lbl_typ.setStyleSheet("color: #A78BFA; font-size: 11px; font-weight: 700; border: none;")
        self.spn_taper_yape = QDoubleSpinBox()
        self.spn_taper_yape.setRange(0.0, 999999.0)
        self.spn_taper_yape.setDecimals(2)
        self.spn_taper_yape.setPrefix("S/ ")
        self.spn_taper_yape.valueChanged.connect(self._on_values_changed)

        lbl_deliv = QLabel("🛵 Gasto Delivery:")
        lbl_deliv.setStyleSheet("color: #FCA5A5; font-size: 11px; font-weight: 700; border: none;")
        self.spn_gasto_delivery = QDoubleSpinBox()
        self.spn_gasto_delivery.setRange(0.0, 999999.0)
        self.spn_gasto_delivery.setDecimals(2)
        self.spn_gasto_delivery.setPrefix("S/ ")
        self.spn_gasto_delivery.valueChanged.connect(self._on_values_changed)

        lbl_med = QLabel("💳 Medio Delivery:")
        lbl_med.setStyleSheet("color: #94A3B8; font-size: 11px; font-weight: 700; border: none;")
        self.cmb_medio_delivery = QComboBox()
        self.cmb_medio_delivery.addItems(["EFECTIVO", "YAPE", "TRANSFERENCIA"])
        self.cmb_medio_delivery.currentIndexChanged.connect(self._on_values_changed)

        grid_tap.addWidget(lbl_tef, 0, 0)
        grid_tap.addWidget(self.spn_taper_efectivo, 1, 0)
        grid_tap.addWidget(lbl_typ, 0, 1)
        grid_tap.addWidget(self.spn_taper_yape, 1, 1)
        grid_tap.addWidget(lbl_deliv, 2, 0)
        grid_tap.addWidget(self.spn_gasto_delivery, 3, 0)
        grid_tap.addWidget(lbl_med, 2, 1)
        grid_tap.addWidget(self.cmb_medio_delivery, 3, 1)
        tapers_ly.addLayout(grid_tap)

        self.lbl_tapers_resumen = QLabel("📦 0 tapers | Cobrado: S/ 0.00 | Delivery: S/ 0.00")
        self.lbl_tapers_resumen.setWordWrap(True)
        self.lbl_tapers_resumen.setStyleSheet("color: #FDE68A; font-size: 11px; font-weight: 800; border: none;")
        tapers_ly.addWidget(self.lbl_tapers_resumen)

        right_layout.addWidget(tapers_card)

        # Row 4: Observación
        sec4_layout = QVBoxLayout()
        lbl_obs = QLabel("📝 Observación / Novedad del día:")
        lbl_obs.setStyleSheet("color: #94A3B8; font-size: 12px; font-weight: bold;")
        sec4_layout.addWidget(lbl_obs)
        self.txt_obs = QLineEdit()
        self.txt_obs.setPlaceholderText("Ej. Guardia nocturna, comisión especial, etc.")
        sec4_layout.addWidget(self.txt_obs)
        right_layout.addLayout(sec4_layout)

        # Row 5: Motivo de ajuste (si aplica)
        sec5_layout = QVBoxLayout()
        lbl_motivo = QLabel("💡 Motivo de ajuste (Opcional para auditoría):")
        lbl_motivo.setStyleSheet("color: #64748B; font-size: 11px;")
        sec5_layout.addWidget(lbl_motivo)
        self.txt_motivo = QLineEdit()
        self.txt_motivo.setPlaceholderText("Dejar vacío si es registro regular.")
        sec5_layout.addWidget(self.txt_motivo)
        right_layout.addLayout(sec5_layout)
        right_layout.addStretch()

        if use_two_cols:
            card_layout.addStretch()
            cols_box.addWidget(card, 1)
            cols_box.addWidget(card_right, 1)
        else:
            cols_box.addWidget(card)
            cols_box.addWidget(card_right)

        body_layout.addLayout(cols_box)
        self.scroll_area.setWidget(scroll_content)
        main_layout.addWidget(self.scroll_area, 1)

        # Fixed Footer Buttons (Always visible at bottom regardless of screen height)
        self.footer_frame = QFrame()
        self.footer_frame.setStyleSheet("background-color: #0B0F19; border-top: 1px solid #1F2937; padding-top: 8px;")
        btn_layout = QHBoxLayout(self.footer_frame)
        btn_layout.setContentsMargins(0, 6, 0, 0)
        self.btn_cancelar = QPushButton("Cancelar")
        self.btn_cancelar.setProperty("class", "CancelBtn")
        self.btn_cancelar.clicked.connect(self.reject)
        btn_layout.addWidget(self.btn_cancelar)

        self.btn_wa_dia = QPushButton("📲 WhatsApp Día")
        self.btn_wa_dia.setCursor(Qt.PointingHandCursor)
        self.btn_wa_dia.setToolTip("Enviar reporte de este día por WhatsApp")
        self.btn_wa_dia.setStyleSheet(
            "background-color: #065F46; color: #FFFFFF; border: 1px solid #10B981; "
            "font-weight: 800; font-size: 12px; border-radius: 6px; padding: 8px 10px;"
        )
        self.btn_wa_dia.clicked.connect(self._enviar_whatsapp_dia)
        btn_layout.addWidget(self.btn_wa_dia)

        self.btn_cobrar_deudas = QPushButton("🎫 Cobrar Deudores")
        self.btn_cobrar_deudas.setCursor(Qt.PointingHandCursor)
        self.btn_cobrar_deudas.setToolTip("Abrir lista de deudores activos y señalar quiénes compensan con Ticket o Taper")
        self.btn_cobrar_deudas.setStyleSheet(
            "background-color: #047857; color: #FFFFFF; border: 1px solid #34D399; "
            "font-weight: 800; font-size: 12px; border-radius: 6px; padding: 8px 10px;"
        )
        self.btn_cobrar_deudas.clicked.connect(self._abrir_cobrar_deudas)
        btn_layout.addWidget(self.btn_cobrar_deudas)

        btn_layout.addStretch()

        if self.tiene_siguiente:
            self.btn_siguiente = QPushButton("💾 Guardar y Siguiente ▶")
            self.btn_siguiente.setProperty("class", "NextBtn")
            self.btn_siguiente.clicked.connect(self._on_guardar_y_siguiente)
            btn_layout.addWidget(self.btn_siguiente)

        self.btn_guardar = QPushButton("💾 Guardar Cambios")
        self.btn_guardar.setProperty("class", "PrimaryBtn")
        self.btn_guardar.clicked.connect(self._on_guardar_y_cerrar)
        btn_layout.addWidget(self.btn_guardar)

        if self.readonly:
            lbl_ro = QLabel(
                "🔒 MODO INVITADO (SOLO LECTURA) — Ingresa PIN de Caja 1 (Encargado) para editar este día."
            )
            lbl_ro.setWordWrap(True)
            lbl_ro.setStyleSheet(
                "background-color: #18181B; color: #FDE68A; border: 1px solid #B45309; "
                "border-radius: 6px; padding: 6px 10px; font-size: 11px; font-weight: 800;"
            )
            body_layout.insertWidget(0, lbl_ro)

        main_layout.addWidget(self.footer_frame)

        if self.readonly:
            AccessController.apply_readonly_widgets(
                True,
                buttons=[
                    *self._quick_buttons,
                    self.btn_guardar,
                    self.btn_cobrar_deudas,
                    getattr(self, "btn_siguiente", None),
                ],
                inputs=[
                    self.spn_unidad,
                    self.spn_local,
                    self.spn_vales_entregados,
                    self.spn_vales_canjeados,
                    self.spn_tapers,
                    self.spn_taper_efectivo,
                    self.spn_taper_yape,
                    self.spn_gasto_delivery,
                    self.cmb_medio_delivery,
                    self.txt_obs,
                    self.txt_motivo,
                ],
            )

    def _cargar_datos(self):
        td = self.ticket_diario
        vl = self.vale
        try:
            dt = datetime.strptime(td.fecha, "%Y-%m-%d")
            dia_str = DIAS_SEMANA_ES[dt.weekday()]
            meses_es = ["", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]
            fecha_bonita = f"{dia_str.upper()} {dt.day:02d} DE {meses_es[dt.month].upper()} {dt.year}"
            self.lbl_header_date.setText(fecha_bonita)
            self.lbl_header_sub.setText(f"Fecha ISO: {td.fecha} | Día {dt.day} de {calendar_month_name(dt.month, dt.year)}")
        except Exception:
            self.lbl_header_date.setText(f"{td.dia_semana.upper()} {td.fecha}")
            self.lbl_header_sub.setText(f"Fecha: {td.fecha}")

        self.lbl_sede_badge.setText((td.local_id or "RESTAURANTE").upper())
        self.spn_unidad.setValue(td.para_unidad or 0)
        self.spn_local.setValue(td.local or 0)

        # Cargar vales entregados y canjeados
        val_ent = vl.vales_entregados if vl else 0
        val_canj = vl.vales_consumidos if vl else (td.vales_policiales or 0)
        self.spn_vales_entregados.setValue(val_ent)
        self.spn_vales_canjeados.setValue(val_canj)

        # Cargar tapers del día
        cant_tap = int(self.taper_info.get("cantidad_tapers", 0) or 0)
        tap_ef = float(self.taper_info.get("pago_efectivo", 0.0) or 0.0)
        tap_yp = float(self.taper_info.get("pago_yape", 0.0) or 0.0)
        tap_del = float(self.taper_info.get("gasto_delivery", 0.0) or 0.0)
        tap_med = str(self.taper_info.get("medio_pago_gasto", "EFECTIVO") or "EFECTIVO").upper()

        self.spn_tapers.setValue(cant_tap)
        self.spn_taper_efectivo.setValue(tap_ef)
        self.spn_taper_yape.setValue(tap_yp)
        self.spn_gasto_delivery.setValue(tap_del)
        idx_med = self.cmb_medio_delivery.findText(tap_med)
        if idx_med >= 0:
            self.cmb_medio_delivery.setCurrentIndex(idx_med)

        self.txt_obs.setText(td.observacion or (vl.observacion if vl else "") or "")
        self._orig_values = (
            td.para_unidad or 0,
            td.local or 0,
            val_ent,
            val_canj,
            cant_tap,
            round(tap_ef, 2),
            round(tap_yp, 2),
            round(tap_del, 2),
            tap_med,
        )
        self._tenia_datos_previos = any(
            (v > 0 if isinstance(v, (int, float)) else False) for v in self._orig_values
        )
        self._on_values_changed()

    def _add_unidad(self, delta: int):
        val = max(0, self.spn_unidad.value() + delta)
        self.spn_unidad.setValue(val)

    def _add_local(self, delta: int):
        val = max(0, self.spn_local.value() + delta)
        self.spn_local.setValue(val)

    def _add_vales_entregados(self, delta: int):
        val = max(0, self.spn_vales_entregados.value() + delta)
        self.spn_vales_entregados.setValue(val)

    def _add_vales_canjeados(self, delta: int):
        val = max(0, self.spn_vales_canjeados.value() + delta)
        self.spn_vales_canjeados.setValue(val)

    def _add_vales(self, delta: int):
        self._add_vales_canjeados(delta)

    def _add_tapers(self, delta: int):
        val = max(0, self.spn_tapers.value() + delta)
        self.spn_tapers.setValue(val)

    def _on_values_changed(self):
        u = self.spn_unidad.value()
        l = self.spn_local.value()
        tot = u + l
        self.lbl_total_value.setText(str(tot))

        # Balance de vales
        v_ent = self.spn_vales_entregados.value()
        v_canj = self.spn_vales_canjeados.value()
        saldo_vales = v_ent - v_canj

        if saldo_vales > 0:
            self.lbl_saldo_vales_value.setText(f"{saldo_vales} vales pendientes de canje")
            self.lbl_saldo_vales_value.setStyleSheet("color: #F87171; font-size: 13px; font-weight: 900;")
        elif saldo_vales == 0:
            self.lbl_saldo_vales_value.setText("0 (Vales al día)")
            self.lbl_saldo_vales_value.setStyleSheet("color: #10B981; font-size: 13px; font-weight: 900;")
        else:
            self.lbl_saldo_vales_value.setText(f"⚠️ Sobrecange: {abs(saldo_vales)} canjeados de más")
            self.lbl_saldo_vales_value.setStyleSheet("color: #F43F5E; font-size: 13px; font-weight: 900;")

        # Resumen tapers y delivery
        c_tap = self.spn_tapers.value()
        ef_tap = self.spn_taper_efectivo.value()
        yp_tap = self.spn_taper_yape.value()
        tot_tap_cob = round(ef_tap + yp_tap, 2)
        deliv_tap = self.spn_gasto_delivery.value()
        neto_tap = round(tot_tap_cob - deliv_tap, 2)
        med_tap = self.cmb_medio_delivery.currentText()
        self.lbl_tapers_resumen.setText(
            f"📦 {c_tap} tapers | Cobrado: S/ {tot_tap_cob:,.2f} (EF {ef_tap:,.2f} / YP {yp_tap:,.2f}) | "
            f"Delivery: S/ {deliv_tap:,.2f} ({med_tap}) | Neto: S/ {neto_tap:,.2f}"
        )

    def _commit_spinboxes(self):
        self.spn_unidad.interpretText()
        self.spn_local.interpretText()
        self.spn_vales_entregados.interpretText()
        self.spn_vales_canjeados.interpretText()
        self.spn_tapers.interpretText()
        self.spn_taper_efectivo.interpretText()
        self.spn_taper_yape.interpretText()
        self.spn_gasto_delivery.interpretText()

    def _obtener_ticket_modificado(self) -> TicketDiario:
        self._commit_spinboxes()
        td = self.ticket_diario
        u = self.spn_unidad.value()
        l = self.spn_local.value()
        v_canj = self.spn_vales_canjeados.value()
        obs = self.txt_obs.text().strip() or None
        
        td.para_unidad = u
        td.local = l
        td.total_policias = u + l
        td.vales_policiales = v_canj
        td.observacion = obs
        return td

    def get_motivo_ajuste(self) -> Optional[str]:
        return self.txt_motivo.text().strip() or None

    def get_ticket_diario(self) -> TicketDiario:
        return self._obtener_ticket_modificado()

    def get_vales_data(self) -> Tuple[int, int, int]:
        self._commit_spinboxes()
        ent = self.spn_vales_entregados.value()
        canj = self.spn_vales_canjeados.value()
        return ent, canj, ent - canj

    def get_tapers_data(self) -> Dict[str, Any]:
        self._commit_spinboxes()
        ef = round(self.spn_taper_efectivo.value(), 2)
        yp = round(self.spn_taper_yape.value(), 2)
        deliv = round(self.spn_gasto_delivery.value(), 2)
        return {
            "cantidad_tapers": self.spn_tapers.value(),
            "pago_efectivo": ef,
            "pago_yape": yp,
            "total_cobrado": round(ef + yp, 2),
            "gasto_delivery": deliv,
            "medio_pago_gasto": self.cmb_medio_delivery.currentText(),
        }

    def _ejecutar_guardado(self):
        if getattr(self, "readonly", False):
            return
        td = self._obtener_ticket_modificado()
        tapers_data = self.get_tapers_data()
        if self.on_save_callback:
            sig = inspect.signature(self.on_save_callback)
            n_params = len(sig.parameters)
            if n_params >= 5:
                self.on_save_callback(
                    td,
                    self.spn_vales_entregados.value(),
                    self.spn_vales_canjeados.value(),
                    self.get_motivo_ajuste(),
                    tapers_data,
                )
            elif n_params >= 4:
                self.on_save_callback(
                    td,
                    self.spn_vales_entregados.value(),
                    self.spn_vales_canjeados.value(),
                    self.get_motivo_ajuste()
                )
            else:
                self.on_save_callback(td, self.get_motivo_ajuste())
        self.guardado.emit(td)

    def _autorizar_modificacion_si_corresponde(self) -> bool:
        if getattr(self, "readonly", False):
            return False
        self._commit_spinboxes()
        nuevos = (
            self.spn_unidad.value(),
            self.spn_local.value(),
            self.spn_vales_entregados.value(),
            self.spn_vales_canjeados.value(),
            self.spn_tapers.value(),
            round(self.spn_taper_efectivo.value(), 2),
            round(self.spn_taper_yape.value(), 2),
            round(self.spn_gasto_delivery.value(), 2),
            self.cmb_medio_delivery.currentText(),
        )
        orig = getattr(self, "_orig_values", nuevos)
        if not getattr(self, "_tenia_datos_previos", False) or nuevos == orig:
            return True

        from services.auth_service import AuthService
        from views.dialogs.motivo_dialog import MotivoDialog
        from backups.backup_manager import BackupManager

        actor = AuthService().require_permission(
            self, "editar_registros", f"Corregir tickets/vales del {self.ticket_diario.fecha}"
        )
        if not actor:
            return False

        motivo = self.txt_motivo.text().strip()
        if len(motivo) < 3:
            dlg_m = MotivoDialog(
                titulo="Motivo de Corrección",
                descripcion=(
                    f"Está modificando un registro previo del día {self.ticket_diario.fecha}.\n"
                    f"Ingrese el motivo obligatorio para auditoría:"
                ),
                parent=self,
            )
            if dlg_m.exec() != QDialog.Accepted:
                return False
            motivo = dlg_m.get_motivo()
            self.txt_motivo.setText(motivo)

        BackupManager().crear_backup_preventivo("editar_tickets_dia")
        return True

    def _generar_resumen_wa_actual(self, _fecha: str) -> str:
        td = self._obtener_ticket_modificado()
        tap = self.get_tapers_data()
        v_ent, v_canj, v_saldo = self.get_vales_data()
        sede = (td.local_id or "RESTAURANTE").upper()
        lines = [
            f"🎫 *REPORTE DIARIO TICKETS, VALES Y TAPERS — {sede}*",
            f"📅 *Fecha:* {td.dia_semana.upper()} {td.fecha}".strip(),
            "───────────────────────────",
            f"👮 *Tickets Unidad:* {td.para_unidad} | 🍽️ *Local:* {td.local} | *TOTAL:* {td.total_policias}",
            f"🎟️ *Vales:* Ent={v_ent} | Canj={v_canj} | Rest={v_saldo:+d}",
            f"📦 *Tapers:* {tap['cantidad_tapers']} u. | Cobro EF S/ {tap['pago_efectivo']:,.2f} · Yape S/ {tap['pago_yape']:,.2f} | Delivery S/ {tap['gasto_delivery']:,.2f} ({tap['medio_pago_gasto']})",
        ]
        if td.observacion:
            lines.append(f"📝 *Obs:* {td.observacion}")
        lines.append("🌟 *LA PROVINCIAL*")
        return "\n".join(lines)

    def _enviar_whatsapp_dia(self):
        from views.dialogs.whatsapp_diario_dialog import WhatsAppDiarioDialog
        td = self.ticket_diario
        dlg = WhatsAppDiarioDialog(
            titulo=f"Enviar Reporte Diario WhatsApp — {td.fecha}",
            fechas=[(td.fecha, f"{td.fecha} — {td.dia_semana}")],
            generador_texto=self._generar_resumen_wa_actual,
            fecha_inicial=td.fecha,
            parent=self,
        )
        dlg.exec()

    def _abrir_cobrar_deudas(self):
        if getattr(self, "readonly", False):
            return
        from views.dialogs.cobrar_deudores_dialog import CobrarDeudoresDialog
        from repositories.configuracion_repository import ConfiguracionRepository
        cfg_repo = ConfiguracionRepository()
        precio_menu = cfg_repo.get_float("precio_ticket_policial", 12.0)
        precio_taper = cfg_repo.get_float("precio_taper_unitario", 1.0)
        dlg = CobrarDeudoresDialog(
            precio_menu=precio_menu,
            precio_taper=precio_taper,
            fecha_inicial=self.ticket_diario.fecha,
            parent=self,
        )
        if dlg.exec() and dlg.pagos_registrados > 0:
            self.cobranza_registrada.emit()

    def _on_guardar_y_cerrar(self):
        if not self._autorizar_modificacion_si_corresponde():
            return
        self._ejecutar_guardado()
        self.accept()

    def _on_guardar_y_siguiente(self):
        if not self._autorizar_modificacion_si_corresponde():
            return
        td = self._obtener_ticket_modificado()
        self._ejecutar_guardado()
        self.siguiente_dia_solicitado.emit(td.fecha)
        self.accept()

def calendar_month_name(mes: int, anio: int) -> str:
    meses_es = ["", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]
    return f"{meses_es[mes]} {anio}"

from typing import Optional, Dict, Any, List
from datetime import datetime
from PySide6.QtWidgets import (
    QWidget, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTabWidget,
    QTableWidget, QTableWidgetItem, QHeaderView, QFrame, QApplication, QMessageBox,
    QLineEdit, QComboBox, QDoubleSpinBox, QFormLayout, QScrollArea
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QColor, QGuiApplication

from database.connection import DatabaseManager
from services.mes_service import MesService
from services.ticket_service import TicketService
from services.egreso_service import EgresoService
from services.policia_service import PoliciaService
from models.local import LOCAL_NAMES, LOCAL_RESTAURANTE
from models.pago_personal import PagoPersonal
from models.compra import Compra
from models.policia import Policia
from views.components.toast import ToastManager
from views.components.dialog_helper import ajustar_dialogo_a_pantalla
from views.styles.theme import ARROW_QSS
from views.dialogs.compra_dialog import CompraSimpleDialog
from views.dialogs.policia_dialog import PoliciaDialog


class MarcarPoliciaDiaDialog(QDialog):
    """
    Diálogo modal para buscar y marcar a un efectivo policial en el día:
    - Búsqueda / filtro dinámico sin posibilidad de alterar datos accidentalmente.
    - Campos del efectivo 100% de solo lectura (no se puede cambiar nada).
    - Botón dedicado '✏️ Editar Datos' para abrir la ventana formal de edición sólo si se desea modificarlo.
    """
    def __init__(self, mes_id: int, dia: int, local_id: str, parent=None):
        super().__init__(parent)
        self.mes_id = mes_id
        self.dia = dia
        self.local_id = LOCAL_RESTAURANTE
        self.policia_service = PoliciaService()
        self.ticket_service = TicketService()
        self.policias_list: List[Policia] = []
        self.policias_dict: Dict[int, Policia] = {}

        self.setWindowTitle(f"👮 Marcar Efectivo PNP — Día {self.dia:02d}")
        self.resize(500, 390)
        self.setStyleSheet("""
            QDialog {
                background-color: #0A0A0A;
                color: #FFFFFF;
            }
            QLabel {
                color: #FFFFFF;
                font-size: 12px;
                font-weight: 700;
            }
            QLineEdit {
                background-color: #141414;
                color: #FFFFFF;
                border: 1px solid #27272A;
                border-radius: 6px;
                padding: 7px 10px;
                font-size: 13px;
            }
            QLineEdit:focus {
                border: 1px solid #DC2626;
                background-color: #18181B;
            }
            QComboBox {
                background-color: #141414;
                color: #FFFFFF;
                border: 1px solid #27272A;
                border-radius: 6px;
                padding: 7px 10px;
                font-size: 13px;
            }
            QComboBox:focus {
                border: 1px solid #DC2626;
            }
        """ + ARROW_QSS)
        self._init_ui()
        self._cargar_policias()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        # Header
        lbl_head = QLabel(f"👮 ASIGNAR TICKET PNP — DÍA {self.dia:02d}")
        lbl_head.setStyleSheet("font-size: 15px; font-weight: 900; color: #FFFFFF;")
        layout.addWidget(lbl_head)

        lbl_desc = QLabel("Busque y seleccione el efectivo policial. Los datos son protegidos (solo lectura):")
        lbl_desc.setStyleSheet("color: #A1A1AA; font-size: 11px;")
        layout.addWidget(lbl_desc)

        # Search filter input
        self.txt_buscar = QLineEdit()
        self.txt_buscar.setPlaceholderText("🔍 Filtrar por código, apellidos o nombres...")
        self.txt_buscar.textChanged.connect(self._filtrar_policias)
        layout.addWidget(self.txt_buscar)

        # Combo selector (Strictly non-editable dropdown)
        self.cmb_policia = QComboBox()
        self.cmb_policia.setEditable(False)
        self.cmb_policia.currentIndexChanged.connect(self._on_policia_selection_changed)
        layout.addWidget(self.cmb_policia)

        # Read-Only Details Card
        self.card_info = QFrame()
        self.card_info.setStyleSheet("background-color: #141414; border: 1px solid #262626; border-left: 4px solid #DC2626; border-radius: 8px; padding: 10px;")
        card_layout = QVBoxLayout(self.card_info)
        card_layout.setSpacing(5)

        self.lbl_det_codigo = QLabel("Código: -")
        self.lbl_det_codigo.setStyleSheet("color: #FFFFFF; font-weight: 900; font-size: 13px;")
        card_layout.addWidget(self.lbl_det_codigo)

        self.lbl_det_nombre = QLabel("Efectivo: -")
        self.lbl_det_nombre.setStyleSheet("color: #E4E4E7; font-weight: 700; font-size: 12px;")
        card_layout.addWidget(self.lbl_det_nombre)

        h_tags = QHBoxLayout()
        self.lbl_det_area = QLabel("Área: -")
        self.lbl_det_area.setStyleSheet("background: #18181B; color: #EF4444; border: 1px solid #7F1D1D; padding: 2px 8px; border-radius: 4px; font-size: 11px; font-weight: 800;")
        h_tags.addWidget(self.lbl_det_area)

        self.lbl_det_sa = QLabel("SA-PNP: -")
        self.lbl_det_sa.setStyleSheet("color: #A1A1AA; font-size: 11px;")
        h_tags.addWidget(self.lbl_det_sa)
        h_tags.addStretch()
        card_layout.addLayout(h_tags)

        # Botón para editar formalmente al policía si se requiere modificarlo
        btn_editar_pol = QPushButton("✏️ Editar Datos de este Efectivo")
        btn_editar_pol.setCursor(Qt.PointingHandCursor)
        btn_editar_pol.setStyleSheet("""
            QPushButton {
                background-color: #18181B;
                color: #A1A1AA;
                border: 1px solid #27272A;
                border-radius: 4px;
                font-size: 11px;
                font-weight: 700;
                padding: 4px 8px;
                text-align: center;
            }
            QPushButton:hover {
                background-color: #27272A;
                color: #FFFFFF;
                border: 1px solid #DC2626;
            }
        """)
        btn_editar_pol.clicked.connect(self._editar_policia_actual)
        card_layout.addWidget(btn_editar_pol)

        layout.addWidget(self.card_info)

        # Botón para registrar nuevo policía en el padrón
        btn_nuevo = QPushButton("➕ ¿No está en la lista? Registrar Nuevo Policía en el Padrón")
        btn_nuevo.setCursor(Qt.PointingHandCursor)
        btn_nuevo.setStyleSheet("""
            QPushButton {
                background-color: transparent;
                color: #EF4444;
                border: none;
                text-align: left;
                font-size: 11px;
                font-weight: 800;
                text-decoration: underline;
                padding: 2px 0;
            }
            QPushButton:hover {
                color: #F87171;
            }
        """)
        btn_nuevo.clicked.connect(self._crear_nuevo_policia)
        layout.addWidget(btn_nuevo)

        layout.addStretch()

        # Botones de acción
        btn_box = QHBoxLayout()
        btn_box.setSpacing(10)

        btn_cancel = QPushButton("✕ Cancelar")
        btn_cancel.setStyleSheet("""
            QPushButton {
                background-color: #18181B;
                color: #A1A1AA;
                border: 1px solid #27272A;
                border-radius: 6px;
                padding: 7px 16px;
                font-weight: 700;
            }
            QPushButton:hover {
                background-color: #27272A;
                color: #FFFFFF;
            }
        """)
        btn_cancel.clicked.connect(self.reject)
        btn_box.addWidget(btn_cancel)

        self.btn_marcar = QPushButton("✅ Asignar Ticket en este Día")
        self.btn_marcar.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #991B1B, stop:1 #DC2626);
                color: #FFFFFF;
                border: 1px solid #EF4444;
                border-radius: 6px;
                padding: 8px 18px;
                font-weight: 900;
                font-size: 12px;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7F1D1D, stop:1 #B91C1C);
                border: 1px solid #F87171;
            }
        """)
        self.btn_marcar.clicked.connect(self._marcar_ticket)
        btn_box.addWidget(self.btn_marcar)

        layout.addLayout(btn_box)

    def _cargar_policias(self, select_id: Optional[int] = None):
        self.policias_list = self.policia_service.get_all(solo_activos=False)
        self.policias_dict = {p.id: p for p in self.policias_list}
        self._filtrar_policias(select_id=select_id)

    def _filtrar_policias(self, select_id: Optional[int] = None):
        query = self.txt_buscar.text().strip().upper() if hasattr(self, "txt_buscar") else ""
        self.cmb_policia.blockSignals(True)
        self.cmb_policia.clear()

        for p in self.policias_list:
            display_text = f"[{p.codigo}] {p.apellidos} {p.nombres} — {p.area}"
            if not query or query in display_text.upper():
                self.cmb_policia.addItem(display_text, p.id)

        self.cmb_policia.blockSignals(False)

        if select_id:
            idx = self.cmb_policia.findData(select_id)
            if idx >= 0:
                self.cmb_policia.setCurrentIndex(idx)
        elif self.cmb_policia.count() > 0:
            self.cmb_policia.setCurrentIndex(0)

        self._on_policia_selection_changed()

    def _on_policia_selection_changed(self):
        p_id = self.cmb_policia.currentData()
        p = self.policias_dict.get(p_id) if p_id else None
        if p:
            self.lbl_det_codigo.setText(f"Código PNP: {p.codigo}")
            self.lbl_det_nombre.setText(f"Efectivo: {p.apellidos} {p.nombres}")
            self.lbl_det_area.setText(f"Área: {p.area}")
            self.lbl_det_sa.setText(f"SA-PNP: {p.sa_pnp or 'N/A'}")
            self.card_info.setVisible(True)
            self.btn_marcar.setEnabled(True)
        else:
            self.lbl_det_codigo.setText("Sin efectivo seleccionado")
            self.lbl_det_nombre.setText("")
            self.lbl_det_area.setText("")
            self.lbl_det_sa.setText("")
            self.card_info.setVisible(False)
            self.btn_marcar.setEnabled(False)

    def _editar_policia_actual(self):
        p_id = self.cmb_policia.currentData()
        p = self.policias_dict.get(p_id) if p_id else None
        if not p:
            return
        from services.auth_service import AuthService
        actor = AuthService(db=self.db).require_permission(
            self, "editar_base_datos", f"Editar policía {p.codigo} en Base de Datos PNP"
        )
        if not actor:
            return
        dlg = PoliciaDialog(self, policia=p)
        if dlg.exec() == QDialog.Accepted:
            mod_p = dlg.get_policia()
            ok, msg = self.policia_service.actualizar_policia(mod_p)
            if ok:
                ToastManager.show_success(f"Efectivo {mod_p.codigo} actualizado", self)
                self._cargar_policias(select_id=mod_p.id)
            else:
                QMessageBox.warning(self, "Error", msg)

    def _crear_nuevo_policia(self):
        dlg = PoliciaDialog(self)
        if dlg.exec() == QDialog.Accepted:
            p = dlg.get_policia()
            ok, msg, nuevo_id = self.policia_service.crear_policia(p)
            if ok:
                ToastManager.show_success("Policía agregado al padrón", self)
                self._cargar_policias(select_id=nuevo_id)
            else:
                QMessageBox.warning(self, "Error", msg)

    def _marcar_ticket(self):
        policia_id = self.cmb_policia.currentData()
        if not policia_id:
            QMessageBox.warning(self, "Atención", "Por favor seleccione un efectivo policial.")
            return

        ok = self.ticket_service.toggle_ticket(self.mes_id, policia_id, self.dia, 1, local_id=self.local_id)
        if ok:
            self.accept()
        else:
            QMessageBox.warning(self, "Error", "No se pudo marcar el ticket para el efectivo.")


class RegistrarPagoPersonalDialog(QDialog):
    """Diálogo modal para registrar pagos al personal en la fecha seleccionada."""
    def __init__(self, fecha_str: str, local_id: str, parent=None):
        super().__init__(parent)
        self.fecha_str = fecha_str
        self.local_id = LOCAL_RESTAURANTE
        self.setWindowTitle("👥 Registrar Pago al Personal")
        self.resize(460, 360)
        self.setStyleSheet("""
            QDialog {
                background-color: #0A0A0A;
                color: #FFFFFF;
            }
            QLabel {
                color: #FFFFFF;
                font-size: 12px;
                font-weight: 700;
            }
            QLineEdit, QComboBox, QDoubleSpinBox {
                background-color: #141414;
                color: #FFFFFF;
                border: 1px solid #27272A;
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 13px;
            }
            QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus {
                border: 1px solid #DC2626;
                background-color: #18181B;
            }
        """ + ARROW_QSS)
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        lbl_head = QLabel("👥 NUEVO PAGO AL PERSONAL")
        lbl_head.setStyleSheet("font-size: 15px; font-weight: 900; color: #FFFFFF;")
        layout.addWidget(lbl_head)

        form_frame = QFrame()
        form_frame.setStyleSheet("background-color: #141414; border: 1px solid #262626; border-radius: 8px; padding: 10px;")
        form = QFormLayout(form_frame)
        form.setSpacing(10)

        # 1. Trabajador
        self.txt_trabajador = QLineEdit()
        self.txt_trabajador.setPlaceholderText("Nombre del personal o empleado...")
        form.addRow("👤 Trabajador:", self.txt_trabajador)

        # 2. Cargo
        self.cmb_cargo = QComboBox()
        self.cmb_cargo.addItems(["COCINA", "ATENCIÓN / MOZO", "CAJA", "LIMPIEZA", "SEGURIDAD", "ADMINISTRACIÓN", "OTROS"])
        form.addRow("🏷️ Cargo:", self.cmb_cargo)

        # 3. Concepto / Turno
        self.cmb_concepto = QComboBox()
        self.cmb_concepto.setEditable(True)
        self.cmb_concepto.addItems(["Pago diario", "Turno noche", "Turno día", "Adelanto", "Sueldo", "Horas extras", "Otros"])
        form.addRow("📝 Concepto:", self.cmb_concepto)

        # 4. Monto (S/)
        self.spn_monto = QDoubleSpinBox()
        self.spn_monto.setRange(0.0, 999999.0)
        self.spn_monto.setDecimals(2)
        self.spn_monto.setPrefix("S/ ")
        self.spn_monto.setValue(0.0)
        self.spn_monto.setStyleSheet("""
            QDoubleSpinBox {
                background-color: #18181B;
                color: #FFFFFF;
                font-size: 15px;
                font-weight: 900;
                border: 2px solid #DC2626;
                padding: 6px 28px 6px 10px;
                border-radius: 6px;
            }
        """ + ARROW_QSS)
        form.addRow("💰 Monto Pagado:", self.spn_monto)

        # 5. Medio de Pago
        self.cmb_pago = QComboBox()
        self.cmb_pago.addItems(["EFECTIVO", "YAPE", "TRANSFERENCIA", "TARJETA"])
        form.addRow("💳 Medio de Pago:", self.cmb_pago)

        layout.addWidget(form_frame)
        layout.addStretch()

        # Botones
        btn_box = QHBoxLayout()
        btn_box.setSpacing(10)

        btn_cancel = QPushButton("✕ Cancelar")
        btn_cancel.setStyleSheet("""
            QPushButton {
                background-color: #18181B;
                color: #A1A1AA;
                border: 1px solid #27272A;
                border-radius: 6px;
                padding: 7px 16px;
                font-weight: 700;
            }
            QPushButton:hover {
                background-color: #27272A;
                color: #FFFFFF;
            }
        """)
        btn_cancel.clicked.connect(self.reject)
        btn_box.addWidget(btn_cancel)

        self.btn_guardar = QPushButton("💾 Guardar Pago")
        self.btn_guardar.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #991B1B, stop:1 #DC2626);
                color: #FFFFFF;
                border: 1px solid #EF4444;
                border-radius: 6px;
                padding: 8px 18px;
                font-weight: 900;
                font-size: 12px;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7F1D1D, stop:1 #B91C1C);
                border: 1px solid #F87171;
            }
        """)
        self.btn_guardar.clicked.connect(self._guardar)
        btn_box.addWidget(self.btn_guardar)

        layout.addLayout(btn_box)

    def _guardar(self):
        trab = self.txt_trabajador.text().strip()
        if not trab:
            QMessageBox.warning(self, "Atención", "Por favor ingrese el nombre del trabajador.")
            self.txt_trabajador.setFocus()
            return
        monto = self.spn_monto.value()
        if monto <= 0:
            QMessageBox.warning(self, "Atención", "El monto a pagar debe ser mayor a 0.")
            self.spn_monto.setFocus()
            return
        self.accept()

    def get_pago(self) -> PagoPersonal:
        return PagoPersonal(
            fecha=self.fecha_str,
            local_id=self.local_id,
            trabajador=self.txt_trabajador.text().strip().upper(),
            cargo=self.cmb_cargo.currentText(),
            concepto=self.cmb_concepto.currentText(),
            monto=round(self.spn_monto.value(), 2),
            medio_pago=self.cmb_pago.currentText()
        )


class DetalleDiaDialog(QDialog):
    """
    Diálogo de Bitácora del Día (Rojo, Blanco y Negro — La Provincial):
    - Resumen financiero e indicadores clave en vivo.
    - Tab 1: Efectivos PNP con botón para marcar/desmarcar policías directamente.
    - Tab 2: Compras e Insumos con botón para registrar compras directamente.
    - Tab 3: Pagos al Personal con botón para registrar y eliminar pagos directamente.
    - Sin gastos operativos redundantes.
    - Botón de 1-Clic para copiar reporte formateado a WhatsApp.
    """
    def __init__(self, anio: int, mes: int, dia: int, local_id: str = "restaurante", parent=None, readonly: Optional[bool] = None):
        super().__init__(parent)
        self.anio = anio
        self.mes = mes
        self.dia = dia
        self.local_id = local_id
        self.fecha_str = f"{anio:04d}-{mes:02d}-{dia:02d}"
        self.db = DatabaseManager.get_instance()
        self.mes_service = MesService()
        self.ticket_service = TicketService()
        self.egreso_service = EgresoService()
        self.policia_service = PoliciaService()
        self.sede_name = LOCAL_NAMES.get(local_id, local_id.upper())
        from controllers.access_controller import AccessController
        self.readonly = AccessController(db=self.db).is_guest_readonly() if readonly is None else bool(readonly)

        self.setWindowTitle(f"🔍 Bitácora del Día — {self.fecha_str} ({self.sede_name})")
        self.setStyleSheet("background-color: #0A0A0A; color: #FFFFFF;")
        self._init_ui()
        self._cargar_datos()
        ajustar_dialogo_a_pantalla(self, scroll_area=self.scroll_area, min_w=760, min_h=540)

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        # Header (Fixed Top)
        header = QHBoxLayout()
        try:
            dt = datetime.strptime(self.fecha_str, "%Y-%m-%d")
            dias_semana = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
            nombre_dia = dias_semana[dt.weekday()]
            title_text = f"📅 {nombre_dia.upper()}, {dt.day:02d} DE {dt.strftime('%B').upper()} {dt.year}"
        except Exception:
            title_text = f"📅 BITÁCORA DEL DÍA {self.fecha_str}"

        lbl_title = QLabel(title_text)
        lbl_title.setWordWrap(True)
        lbl_title.setStyleSheet("font-size: 16px; font-weight: 900; color: #FFFFFF;")
        header.addWidget(lbl_title, 1)

        lbl_sede = QLabel(f"📍 {self.sede_name}")
        lbl_sede.setStyleSheet("background: #18181B; color: #FFFFFF; border: 1px solid #DC2626; padding: 4px 10px; border-radius: 6px; font-weight: 800; font-size: 11px;")
        header.addWidget(lbl_sede)

        btn_close = QPushButton("✕")
        btn_close.setStyleSheet("""
            QPushButton {
                background: transparent;
                color: #A1A1AA;
                font-size: 16px;
                border: none;
                padding: 4px 8px;
            }
            QPushButton:hover {
                color: #DC2626;
            }
        """)
        btn_close.clicked.connect(self.accept)
        header.addWidget(btn_close)

        layout.addLayout(header)

        if self.readonly:
            lbl_ro = QLabel(
                "🔒 MODO INVITADO (SOLO LECTURA) — Visualización de bitácora sin permisos para agregar, editar o eliminar."
            )
            lbl_ro.setWordWrap(True)
            lbl_ro.setStyleSheet(
                "background-color: #18181B; color: #FDE68A; border: 1px solid #B45309; "
                "border-radius: 6px; padding: 6px 10px; font-size: 11px; font-weight: 800;"
            )
            layout.addWidget(lbl_ro)

        # Scrollable Body Container (so small screens never hide tables or buttons)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll_area.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        scroll_content = QWidget()
        scroll_content.setStyleSheet("background: transparent;")
        body_layout = QVBoxLayout(scroll_content)
        body_layout.setContentsMargins(0, 0, 4, 4)
        body_layout.setSpacing(12)

        # KPI Summary Cards (Hero Row)
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.lbl_val_venta = QLabel("S/ 0.00")
        self.lbl_val_egreso = QLabel("S/ 0.00")
        self.lbl_val_saldo = QLabel("S/ 0.00")
        self.lbl_val_tickets = QLabel("0 tk")

        kpi_row.addWidget(self._create_card("Venta Total", self.lbl_val_venta, "#10B981"))
        kpi_row.addWidget(self._create_card("Total Egresos", self.lbl_val_egreso, "#DC2626"))
        kpi_row.addWidget(self._create_card("Saldo Neto (Sin Tickets)", self.lbl_val_saldo, "#FFFFFF"))
        kpi_row.addWidget(self._create_card("Tickets PNP", self.lbl_val_tickets, "#DC2626"))
        body_layout.addLayout(kpi_row)

        # Tabs for details
        self.tabs = QTabWidget()
        self.tabs.setMinimumHeight(260)
        self.tabs.setStyleSheet("""
            QTabWidget::pane {
                border: 1px solid #262626;
                background: #0D0D0D;
                border-radius: 8px;
                padding: 8px;
            }
            QTabBar::tab {
                background: #141414;
                color: #A1A1AA;
                font-weight: 700;
                font-size: 12px;
                padding: 8px 16px;
                margin-right: 4px;
                border-radius: 6px;
                border: 1px solid #262626;
            }
            QTabBar::tab:selected {
                background: #DC2626;
                color: #FFFFFF;
                border: 1px solid #EF4444;
            }
        """)

        # ---------------------------------------------
        # Tab 1: Efectivos PNP
        # ---------------------------------------------
        tab1_widget = QWidget()
        t1_layout = QVBoxLayout(tab1_widget)
        t1_layout.setContentsMargins(6, 6, 6, 6)
        t1_layout.setSpacing(8)

        t1_bar = QHBoxLayout()
        self.lbl_cnt_pol = QLabel("Total Efectivos: 0")
        self.lbl_cnt_pol.setStyleSheet("color: #FFFFFF; font-weight: 800; font-size: 12px;")
        t1_bar.addWidget(self.lbl_cnt_pol)
        t1_bar.addStretch()

        self.btn_add_pol = QPushButton("➕ Marcar Efectivo PNP")
        self.btn_add_pol.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #991B1B, stop:1 #DC2626);
                color: #FFFFFF;
                border: 1px solid #EF4444;
                border-radius: 6px;
                padding: 6px 14px;
                font-weight: 800;
                font-size: 12px;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7F1D1D, stop:1 #B91C1C);
            }
        """)
        self.btn_add_pol.clicked.connect(self._on_agregar_policia)
        self.btn_add_pol.setEnabled(not self.readonly)
        t1_bar.addWidget(self.btn_add_pol)
        t1_layout.addLayout(t1_bar)

        self.table_policias = QTableWidget()
        self.table_policias.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table_policias.setColumnCount(5)
        self.table_policias.setHorizontalHeaderLabels(["Código", "Apellidos y Nombres", "Área / Unidad", "SA-PNP", "Acción"])
        self.table_policias.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table_policias.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table_policias.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table_policias.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table_policias.horizontalHeader().setSectionResizeMode(4, QHeaderView.Fixed)
        self.table_policias.setColumnWidth(4, 95)
        t1_layout.addWidget(self.table_policias)

        self.tabs.addTab(tab1_widget, "👮 Efectivos PNP")

        # ---------------------------------------------
        # Tab 2: Compras e Insumos
        # ---------------------------------------------
        tab2_widget = QWidget()
        t2_layout = QVBoxLayout(tab2_widget)
        t2_layout.setContentsMargins(6, 6, 6, 6)
        t2_layout.setSpacing(8)

        t2_bar = QHBoxLayout()
        self.lbl_cnt_comp = QLabel("Total Compras: S/ 0.00")
        self.lbl_cnt_comp.setStyleSheet("color: #FFFFFF; font-weight: 800; font-size: 12px;")
        t2_bar.addWidget(self.lbl_cnt_comp)
        t2_bar.addStretch()

        self.btn_add_comp = QPushButton("➕ Registrar Compra / Insumo")
        self.btn_add_comp.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #991B1B, stop:1 #DC2626);
                color: #FFFFFF;
                border: 1px solid #EF4444;
                border-radius: 6px;
                padding: 6px 14px;
                font-weight: 800;
                font-size: 12px;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7F1D1D, stop:1 #B91C1C);
            }
        """)
        self.btn_add_comp.clicked.connect(self._on_agregar_compra)
        self.btn_add_comp.setEnabled(not self.readonly)
        t2_bar.addWidget(self.btn_add_comp)
        t2_layout.addLayout(t2_bar)

        self.table_compras = QTableWidget()
        self.table_compras.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table_compras.setColumnCount(5)
        self.table_compras.setHorizontalHeaderLabels(["Insumo / Descripción", "Categoría", "Medio Pago", "Total (S/)", "Acción"])
        self.table_compras.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table_compras.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table_compras.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table_compras.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table_compras.horizontalHeader().setSectionResizeMode(4, QHeaderView.Fixed)
        self.table_compras.setColumnWidth(4, 95)
        t2_layout.addWidget(self.table_compras)

        self.tabs.addTab(tab2_widget, "🛒 Compras e Insumos")

        # ---------------------------------------------
        # Tab 3: Pagos al Personal
        # ---------------------------------------------
        tab3_widget = QWidget()
        t3_layout = QVBoxLayout(tab3_widget)
        t3_layout.setContentsMargins(6, 6, 6, 6)
        t3_layout.setSpacing(8)

        t3_bar = QHBoxLayout()
        self.lbl_cnt_pers = QLabel("Total Pagos Personal: S/ 0.00")
        self.lbl_cnt_pers.setStyleSheet("color: #FFFFFF; font-weight: 800; font-size: 12px;")
        t3_bar.addWidget(self.lbl_cnt_pers)
        t3_bar.addStretch()

        self.btn_add_pers = QPushButton("➕ Registrar Pago Personal")
        self.btn_add_pers.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #991B1B, stop:1 #DC2626);
                color: #FFFFFF;
                border: 1px solid #EF4444;
                border-radius: 6px;
                padding: 6px 14px;
                font-weight: 800;
                font-size: 12px;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7F1D1D, stop:1 #B91C1C);
            }
        """)
        self.btn_add_pers.clicked.connect(self._on_agregar_personal)
        self.btn_add_pers.setEnabled(not self.readonly)
        t3_bar.addWidget(self.btn_add_pers)
        t3_layout.addLayout(t3_bar)

        self.table_personal = QTableWidget()
        self.table_personal.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table_personal.setColumnCount(6)
        self.table_personal.setHorizontalHeaderLabels(["Personal / Trabajador", "Cargo", "Concepto / Turno", "Medio Pago", "Monto (S/)", "Acción"])
        self.table_personal.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table_personal.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table_personal.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table_personal.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table_personal.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table_personal.horizontalHeader().setSectionResizeMode(5, QHeaderView.Fixed)
        self.table_personal.setColumnWidth(5, 85)
        t3_layout.addWidget(self.table_personal)

        self.tabs.addTab(tab3_widget, "👥 Pagos Personal")

        body_layout.addWidget(self.tabs, 1)
        self.scroll_area.setWidget(scroll_content)
        layout.addWidget(self.scroll_area, 1)

        # Pinned Bottom Action Bar (always visible regardless of screen height)
        self.footer_frame = QFrame()
        self.footer_frame.setStyleSheet("background-color: #0A0A0A; border-top: 1px solid #262626; padding-top: 8px;")
        footer_layout = QHBoxLayout(self.footer_frame)
        footer_layout.setContentsMargins(0, 4, 0, 0)
        footer_layout.setSpacing(10)

        self.btn_whatsapp = QPushButton("📲 Copiar para WhatsApp")
        self.btn_whatsapp.setCursor(Qt.PointingHandCursor)
        self.btn_whatsapp.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #047857, stop:1 #10B981);
                color: #FFFFFF;
                border: 1px solid #34D399;
                border-radius: 6px;
                padding: 8px 16px;
                font-weight: 800;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #065F46, stop:1 #059669);
                border: 1px solid #6EE7B7;
            }
        """)
        self.btn_whatsapp.clicked.connect(self._copiar_whatsapp)
        footer_layout.addWidget(self.btn_whatsapp)

        self.btn_enviar_wa = QPushButton("📲 Enviar por WhatsApp")
        self.btn_enviar_wa.setCursor(Qt.PointingHandCursor)
        self.btn_enviar_wa.setStyleSheet("""
            QPushButton {
                background-color: #065F46;
                color: #FFFFFF;
                border: 1px solid #10B981;
                border-radius: 6px;
                padding: 8px 14px;
                font-weight: 800;
            }
            QPushButton:hover {
                background-color: #059669;
            }
        """)
        self.btn_enviar_wa.clicked.connect(self._enviar_whatsapp)
        footer_layout.addWidget(self.btn_enviar_wa)

        footer_layout.addStretch()

        self.btn_cerrar_footer = QPushButton("✕ Cerrar")
        self.btn_cerrar_footer.setCursor(Qt.PointingHandCursor)
        self.btn_cerrar_footer.setStyleSheet("""
            QPushButton {
                background-color: #18181B;
                color: #FFFFFF;
                border: 1px solid #27272A;
                border-radius: 6px;
                padding: 8px 18px;
                font-weight: 800;
            }
            QPushButton:hover {
                background-color: #DC2626;
                border-color: #EF4444;
            }
        """)
        self.btn_cerrar_footer.clicked.connect(self.accept)
        footer_layout.addWidget(self.btn_cerrar_footer)

        layout.addWidget(self.footer_frame)

    def _create_card(self, title: str, val_label: QLabel, color: str) -> QWidget:
        w = QFrame()
        w.setStyleSheet(f"background: #141414; border: 1px solid #262626; border-left: 4px solid {color}; border-radius: 8px; padding: 8px;")
        l = QVBoxLayout(w)
        l.setContentsMargins(10, 6, 10, 6)
        l.setSpacing(2)
        lbl_t = QLabel(title.upper())
        lbl_t.setWordWrap(True)
        lbl_t.setStyleSheet("color: #A1A1AA; font-size: 10px; font-weight: 800; letter-spacing: 0.5px;")
        val_label.setStyleSheet(f"color: {color}; font-size: 16px; font-weight: 900;")
        l.addWidget(lbl_t)
        l.addWidget(val_label)
        return w

    def _cargar_datos(self):
        mes_obj = self.mes_service.get_by_anio_mes(self.anio, self.mes)
        self.mes_id = mes_obj.id if mes_obj else None

        # 1. Ventas & Finanzas
        v_row = self.db.execute_query(
            "SELECT * FROM ventas_diarias WHERE fecha = ? AND local_id = ?",
            (self.fecha_str, self.local_id)
        )
        if v_row:
            v = v_row[0]
            self.venta_data = {
                "efectivo": v["efectivo"] or 0.0,
                "yape": v["yape"] or 0.0,
                "tickets": v["cantidad_tickets"] or 0,
                "venta_tickets": v["venta_tickets"] or 0.0,
                "venta_total": v["venta_total"] or 0.0
            }
        else:
            self.venta_data = {"efectivo": 0.0, "yape": 0.0, "tickets": 0, "venta_tickets": 0.0, "venta_total": 0.0}

        # 2. Efectivos PNP
        pol_rows = []
        if self.mes_id:
            if True:
                pol_rows = self.db.execute_query("""
                    SELECT p.id, p.codigo, p.apellidos, p.nombres, p.area, p.sa_pnp
                    FROM tickets_por_policia t
                    JOIN policias p ON t.policia_id = p.id
                    WHERE t.mes_id = ? AND t.dia = ? AND t.valor = 1 AND t.local_id = ?
                    ORDER BY p.apellidos, p.nombres
                """, (self.mes_id, self.dia, self.local_id))

        self.table_policias.setRowCount(len(pol_rows))
        for r, p in enumerate(pol_rows):
            self.table_policias.setItem(r, 0, QTableWidgetItem(p["codigo"] or ""))
            self.table_policias.setItem(r, 1, QTableWidgetItem(f"{p['apellidos']} {p['nombres']}"))
            self.table_policias.setItem(r, 2, QTableWidgetItem(p["area"] or "-"))
            self.table_policias.setItem(r, 3, QTableWidgetItem(p["sa_pnp"] or "-"))

            # Botones de acción: Editar policía formalmente o desmarcar del día
            action_pol = QWidget()
            layout_pol = QHBoxLayout(action_pol)
            layout_pol.setContentsMargins(2, 2, 2, 2)
            layout_pol.setSpacing(4)

            btn_edit_pol = QPushButton("✏️")
            btn_edit_pol.setToolTip("Editar datos de este efectivo policial")
            btn_edit_pol.setCursor(Qt.PointingHandCursor)
            btn_edit_pol.setStyleSheet("""
                QPushButton {
                    background-color: #18181B;
                    color: #A1A1AA;
                    border: 1px solid #27272A;
                    border-radius: 4px;
                    font-size: 11px;
                    padding: 2px 5px;
                }
                QPushButton:hover {
                    background-color: #27272A;
                    color: #FFFFFF;
                    border: 1px solid #DC2626;
                }
            """)
            p_id = p["id"]
            btn_edit_pol.clicked.connect(lambda ch, pid=p_id: self._on_editar_policia(pid))
            btn_edit_pol.setEnabled(not self.readonly)
            layout_pol.addWidget(btn_edit_pol)

            btn_del_pol = QPushButton("🗑️")
            btn_del_pol.setToolTip("Desmarcar efectivo en este día")
            btn_del_pol.setCursor(Qt.PointingHandCursor)
            btn_del_pol.setStyleSheet("""
                QPushButton {
                    background-color: #271214;
                    color: #EF4444;
                    border: 1px solid #7F1D1D;
                    border-radius: 4px;
                    font-size: 11px;
                    padding: 2px 5px;
                }
                QPushButton:hover {
                    background-color: #DC2626;
                    color: #FFFFFF;
                }
            """)
            btn_del_pol.clicked.connect(lambda ch, pid=p_id: self._on_desmarcar_policia(pid))
            btn_del_pol.setEnabled(not self.readonly)
            layout_pol.addWidget(btn_del_pol)
            self.table_policias.setCellWidget(r, 4, action_pol)

        self.lbl_cnt_pol.setText(f"Total Efectivos Marcados: {len(pol_rows)}")

        # 3. Compras
        comp_rows = self.db.execute_query(
            "SELECT * FROM compras WHERE fecha = ? AND local_id = ? ORDER BY id DESC",
            (self.fecha_str, self.local_id)
        )
        self.table_compras.setRowCount(len(comp_rows))
        total_compras = 0.0
        for r, c in enumerate(comp_rows):
            monto = c["total"] or 0.0
            total_compras += monto
            self.table_compras.setItem(r, 0, QTableWidgetItem(c["descripcion"] or c["observacion"] or c["proveedor"] or "-"))
            self.table_compras.setItem(r, 1, QTableWidgetItem(c["categoria"] or "-"))
            self.table_compras.setItem(r, 2, QTableWidgetItem(c["medio_pago"] or "EFECTIVO"))
            self.table_compras.setItem(r, 3, QTableWidgetItem(f"S/ {monto:,.2f}"))

            # Botones de acción: Editar compra o eliminar
            action_comp = QWidget()
            layout_comp = QHBoxLayout(action_comp)
            layout_comp.setContentsMargins(2, 2, 2, 2)
            layout_comp.setSpacing(4)

            btn_edit_c = QPushButton("✏️")
            btn_edit_c.setToolTip("Editar datos de esta compra")
            btn_edit_c.setCursor(Qt.PointingHandCursor)
            btn_edit_c.setStyleSheet("""
                QPushButton {
                    background-color: #18181B;
                    color: #A1A1AA;
                    border: 1px solid #27272A;
                    border-radius: 4px;
                    font-size: 11px;
                    padding: 2px 5px;
                }
                QPushButton:hover {
                    background-color: #27272A;
                    color: #FFFFFF;
                    border: 1px solid #DC2626;
                }
            """)
            c_id = c["id"]
            btn_edit_c.clicked.connect(lambda ch, cid=c_id: self._on_editar_compra(cid))
            btn_edit_c.setEnabled(not self.readonly)
            layout_comp.addWidget(btn_edit_c)

            btn_del_c = QPushButton("🗑️")
            btn_del_c.setToolTip("Eliminar esta compra")
            btn_del_c.setCursor(Qt.PointingHandCursor)
            btn_del_c.setStyleSheet("""
                QPushButton {
                    background-color: #271214;
                    color: #EF4444;
                    border: 1px solid #7F1D1D;
                    border-radius: 4px;
                    font-size: 11px;
                    padding: 2px 5px;
                }
                QPushButton:hover {
                    background-color: #DC2626;
                    color: #FFFFFF;
                }
            """)
            btn_del_c.clicked.connect(lambda ch, cid=c_id: self._on_eliminar_compra(cid))
            btn_del_c.setEnabled(not self.readonly)
            layout_comp.addWidget(btn_del_c)
            self.table_compras.setCellWidget(r, 4, action_comp)

        self.lbl_cnt_comp.setText(f"Total Compras: S/ {total_compras:,.2f}")

        # 4. Pagos al Personal
        pers_rows = self.db.execute_query(
            "SELECT * FROM pagos_personal WHERE fecha = ? AND local_id = ? ORDER BY id DESC",
            (self.fecha_str, self.local_id)
        )
        self.table_personal.setRowCount(len(pers_rows))
        total_personal = 0.0
        for r, pr in enumerate(pers_rows):
            monto = pr["monto"] or 0.0
            total_personal += monto
            self.table_personal.setItem(r, 0, QTableWidgetItem(pr["trabajador"] or "-"))
            self.table_personal.setItem(r, 1, QTableWidgetItem(pr["cargo"] or "PERSONAL"))
            self.table_personal.setItem(r, 2, QTableWidgetItem(pr["concepto"] or "TURNO"))
            self.table_personal.setItem(r, 3, QTableWidgetItem(pr["medio_pago"] or "EFECTIVO"))
            self.table_personal.setItem(r, 4, QTableWidgetItem(f"S/ {monto:,.2f}"))

            btn_del = QPushButton("🗑️")
            btn_del.setToolTip("Eliminar este pago de personal")
            btn_del.setStyleSheet("""
                QPushButton {
                    background-color: #271214;
                    color: #EF4444;
                    border: 1px solid #7F1D1D;
                    border-radius: 4px;
                    font-size: 11px;
                    padding: 2px;
                }
                QPushButton:hover {
                    background-color: #DC2626;
                    color: #FFFFFF;
                }
            """)
            pr_id = pr["id"]
            btn_del.clicked.connect(lambda ch, prid=pr_id: self._on_eliminar_personal(prid))
            btn_del.setEnabled(not self.readonly)
            self.table_personal.setCellWidget(r, 5, btn_del)

        self.lbl_cnt_pers.setText(f"Total Pagos Personal: S/ {total_personal:,.2f}")

        # Totals (Sin Gastos Operativos; Saldo Neto excluye tickets porque se pagan mensualmente)
        total_ventas = self.venta_data["venta_total"]
        venta_local = round(self.venta_data["efectivo"] + self.venta_data["yape"], 2)
        total_egresos = round(total_compras + total_personal, 2)
        saldo_neto = round(venta_local - total_egresos, 2)
        cant_tickets = len(pol_rows) if pol_rows else self.venta_data["tickets"]

        self.lbl_val_venta.setText(f"S/ {total_ventas:,.2f}")
        self.lbl_val_egreso.setText(f"S/ {total_egresos:,.2f}")
        signo = "+" if saldo_neto > 0 else ""
        self.lbl_val_saldo.setText(f"{signo}S/ {saldo_neto:,.2f}")
        self.lbl_val_saldo.setStyleSheet(f"color: {'#10B981' if saldo_neto >= 0 else '#DC2626'}; font-size: 16px; font-weight: 900;")
        self.lbl_val_tickets.setText(f"{cant_tickets} efectivos")

        self.resumen_completo = {
            "fecha": self.fecha_str,
            "sede": self.sede_name,
            "efectivo": self.venta_data["efectivo"],
            "yape": self.venta_data["yape"],
            "venta_local": venta_local,
            "tickets_cant": cant_tickets,
            "venta_tickets": self.venta_data["venta_tickets"],
            "venta_total": total_ventas,
            "compras": total_compras,
            "personal": total_personal,
            "total_egresos": total_egresos,
            "saldo_neto": saldo_neto
        }

    # ---------------------------------------------
    # Acciones de Efectivos PNP
    # ---------------------------------------------
    def _on_agregar_policia(self):
        from controllers.access_controller import AccessController
        if not AccessController(db=self.db).ensure_write_access(
            self, "Marcar efectivo PNP en este día", permiso="operar_diario"
        ):
            return
        if not self.mes_id:
            QMessageBox.warning(self, "Atención", "No se encontró el registro del mes activo.")
            return

        dlg = MarcarPoliciaDiaDialog(self.mes_id, self.dia, self.local_id, parent=self)
        if dlg.exec() == QDialog.Accepted:
            ToastManager.show_success("Efectivo PNP marcado correctamente", self)
            self._cargar_datos()

    def _on_desmarcar_policia(self, policia_id: int):
        from controllers.access_controller import AccessController
        if not AccessController(db=self.db).ensure_write_access(
            self, "Desmarcar efectivo PNP de este día", permiso="eliminar_registros"
        ):
            return
        resp = QMessageBox.question(
            self,
            "Confirmar",
            "¿Desea desmarcar el ticket de este efectivo para el día de hoy?",
            QMessageBox.Yes | QMessageBox.No
        )
        if resp == QMessageBox.Yes and self.mes_id:
            target_local = self.local_id or LOCAL_RESTAURANTE
            self.ticket_service.toggle_ticket(self.mes_id, policia_id, self.dia, 0, local_id=target_local)
            ToastManager.show_info("Efectivo desmarcado", self)
            self._cargar_datos()

    def _on_editar_policia(self, policia_id: int):
        p = self.policia_service.get_by_id(policia_id)
        if not p:
            return
        from services.auth_service import AuthService
        actor = AuthService(db=self.db).require_permission(
            self, "editar_base_datos", f"Editar policía {p.codigo} en Base de Datos PNP"
        )
        if not actor:
            return
        dlg = PoliciaDialog(self, policia=p)
        if dlg.exec() == QDialog.Accepted:
            mod_p = dlg.get_policia()
            ok, msg = self.policia_service.actualizar_policia(mod_p)
            if ok:
                ToastManager.show_success(f"Efectivo {mod_p.codigo} actualizado", self)
                self._cargar_datos()
            else:
                QMessageBox.warning(self, "Error", msg)

    # ---------------------------------------------
    # Acciones de Compras e Insumos
    # ---------------------------------------------
    def _on_agregar_compra(self):
        from controllers.access_controller import AccessController
        if not AccessController(db=self.db).ensure_write_access(
            self, "Registrar compra / insumo del día", permiso="operar_diario"
        ):
            return
        target_local = self.local_id or LOCAL_RESTAURANTE
        dlg = CompraSimpleDialog(parent=self, anio=self.anio, mes=self.mes, local_id=target_local, dia=self.dia)
        if dlg.exec() == QDialog.Accepted:
            compra = dlg.get_compra()
            ok, msg, _ = self.egreso_service.registrar_compra(compra)
            if ok:
                ToastManager.show_success("Compra registrada correctamente", self)
                self._cargar_datos()
            else:
                QMessageBox.warning(self, "Error", msg)

    def _on_editar_compra(self, compra_id: int):
        compra = self.egreso_service.get_compra_by_id(compra_id)
        if not compra:
            return
        from services.auth_service import AuthService
        actor = AuthService(db=self.db).require_permission(
            self, "editar_registros", f"Editar compra #{compra.id}"
        )
        if not actor:
            return
        dlg = CompraSimpleDialog(parent=self, compra=compra, mostrar_fecha=False)
        if dlg.exec() == QDialog.Accepted:
            mod_compra = dlg.get_compra()
            ok, msg = self.egreso_service.actualizar_compra(mod_compra)
            if ok:
                ToastManager.show_success("Compra actualizada", self)
                self._cargar_datos()
            else:
                QMessageBox.warning(self, "Error", msg)

    def _on_eliminar_compra(self, compra_id: int):
        from services.auth_service import AuthService
        actor = AuthService(db=self.db).require_permission(
            self, "eliminar_registros", f"Eliminar compra #{compra_id}"
        )
        if not actor:
            return
        resp = QMessageBox.question(
            self,
            "Confirmar Eliminación",
            "¿Está seguro de eliminar esta compra del registro?",
            QMessageBox.Yes | QMessageBox.No
        )
        if resp == QMessageBox.Yes:
            ok, msg = self.egreso_service.eliminar_compra(compra_id)
            if ok:
                ToastManager.show_info("Compra eliminada", self)
                self._cargar_datos()
            else:
                QMessageBox.warning(self, "Error", msg)

    # ---------------------------------------------
    # Acciones de Pagos al Personal
    # ---------------------------------------------
    def _on_agregar_personal(self):
        from controllers.access_controller import AccessController
        if not AccessController(db=self.db).ensure_write_access(
            self, "Registrar pago a personal del día", permiso="operar_diario"
        ):
            return
        dlg = RegistrarPagoPersonalDialog(self.fecha_str, self.local_id, parent=self)
        if dlg.exec() == QDialog.Accepted:
            pago = dlg.get_pago()
            ok, msg, _ = self.egreso_service.registrar_pago_personal(pago)
            if ok:
                ToastManager.show_success("Pago al personal registrado correctamente", self)
                self._cargar_datos()
            else:
                QMessageBox.warning(self, "Error", msg)

    def _on_eliminar_personal(self, pago_id: int):
        from controllers.access_controller import AccessController
        if not AccessController(db=self.db).ensure_write_access(
            self, f"Eliminar pago a personal #{pago_id}", permiso="eliminar_registros"
        ):
            return
        resp = QMessageBox.question(
            self,
            "Confirmar Eliminación",
            "¿Está seguro de eliminar este pago al personal?",
            QMessageBox.Yes | QMessageBox.No
        )
        if resp == QMessageBox.Yes:
            ok, msg = self.egreso_service.eliminar_pago_personal(pago_id)
            if ok:
                ToastManager.show_info("Pago eliminado", self)
                self._cargar_datos()
            else:
                QMessageBox.warning(self, "Error", msg)

    # ---------------------------------------------
    # Copiar Reporte WhatsApp
    # ---------------------------------------------
    def _generar_texto_whatsapp(self) -> str:
        d = self.resumen_completo
        signo = "+" if d['saldo_neto'] > 0 else ""
        venta_local = d.get('venta_local', round(d['efectivo'] + d['yape'], 2))
        rent = round((d['saldo_neto'] / venta_local * 100.0), 1) if venta_local > 0 else 0.0

        return (
            f"📊 *REPORTE DIARIO — {d['sede'].upper()}*\n"
            f"📅 *Fecha:* {d['fecha']}\n"
            f"───────────────────────────\n"
            f"💵 *INGRESOS / VENTAS:*\n"
            f"  • Efectivo: S/ {d['efectivo']:,.2f}\n"
            f"  • Yape / Digital: S/ {d['yape']:,.2f}\n"
            f"  • Tickets PNP ({d['tickets_cant']}): S/ {d['venta_tickets']:,.2f}\n"
            f"  ➜ *TOTAL VENTA:* S/ {d['venta_total']:,.2f}\n"
            f"───────────────────────────\n"
            f"💸 *EGRESOS OPERATIVOS:*\n"
            f"  • Compras / Insumos: S/ {d['compras']:,.2f}\n"
            f"  • Pago Personal: S/ {d['personal']:,.2f}\n"
            f"  ➜ *TOTAL EGRESOS:* S/ {d['total_egresos']:,.2f}\n"
            f"───────────────────────────\n"
            f"⚖️ *SALDO NETO (Sin Tickets):* {signo}S/ {d['saldo_neto']:,.2f}  (Margen: {rent:.1f}%)\n"
            f"🌟 *LA PROVINCIAL* — Sistema de Control"
        )

    def _copiar_whatsapp(self):
        texto = self._generar_texto_whatsapp()
        QApplication.clipboard().setText(texto)
        ToastManager.show_success("¡Reporte copiado al portapapeles listo para WhatsApp!", self)

    def _enviar_whatsapp(self):
        from views.dialogs.whatsapp_diario_dialog import WhatsAppDiarioDialog
        f_str = self.resumen_completo.get("fecha", "")
        dlg = WhatsAppDiarioDialog(
            titulo=f"Enviar Reporte Diario WhatsApp — {f_str}",
            fechas=[(f_str, f_str)],
            generador_texto=lambda _: self._generar_texto_whatsapp(),
            fecha_inicial=f_str,
            parent=self,
        )
        dlg.exec()

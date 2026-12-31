import os
from datetime import datetime
from typing import Optional, List, Dict, Any
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QStackedWidget,
    QPushButton, QLabel, QComboBox, QSpinBox, QFileDialog, QMessageBox,
    QButtonGroup, QFrame, QScrollArea, QSizePolicy, QApplication
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QFont, QShortcut, QKeySequence, QGuiApplication

from views.styles.theme import QSS_STYLE
from views.dashboard_view import DashboardView
from views.policias_view import PoliciasView
from views.calendario_view import CalendarioView
from views.tickets_policia_view import TicketsPoliciaView
from views.vales_view import ValesView
from views.pagos_view import PagosView
from views.ventas_view import VentasView
from views.egresos_view import EgresosView
from views.calendario_financiero_view import CalendarioFinancieroView
from views.observaciones_view import ObservacionesView
from views.reportes_view import ReportesView
from views.configuracion_view import ConfiguracionView
from views.backup_view import BackupView
from views.conciliacion_view import ConciliacionView
from views.auditoria_view import AuditoriaView
from views.usuarios_view import UsuariosView
from views.manual_view import ManualView
from views.impresion_vales_view import ImpresionValesView

from controllers.access_controller import AccessController
from views.dialogs.nuevo_mes_dialog import NuevoMesDialog
from views.dialogs.import_summary_dialog import ImportSummaryDialog
from views.dialogs.spotlight_search_dialog import SpotlightSearchDialog
from views.dialogs.historial_policia_dialog import HistorialPoliciaDialog
from views.components.toast import ToastManager
from views.components.scroll_helper import GlobalScrollHelper
from database.connection import DatabaseManager
from backups.backup_manager import BackupManager
from services.auth_service import AuthService
from services.mes_service import MesService
from imports.excel_importer import ExcelImporter
from models.mes import NOMBRES_MESES
from models.local import LOCAL_RESTAURANTE, LOCAL_NAMES
from models.usuario import ROL_LABELS, ROL_ADMIN, ROL_ENCARGADO

class CollapsibleCategory(QWidget):
    """Grupo de navegación deslizable / colapsable para el Sidebar."""
    def __init__(self, title: str, icon: str, count_text: str = "", is_expanded: bool = True, parent=None):
        super().__init__(parent)
        self.is_expanded = is_expanded

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 4)
        layout.setSpacing(2)

        # Header button
        self.btn_header = QPushButton()
        self.btn_header.setCheckable(False)
        self.btn_header.setCursor(Qt.PointingHandCursor)
        self.btn_header.setStyleSheet("""
            QPushButton {
                background-color: #141414;
                color: #FFFFFF;
                text-align: left;
                padding: 10px 14px;
                font-size: 11px;
                font-weight: 800;
                border: 1px solid #27272A;
                border-radius: 8px;
                letter-spacing: 0.6px;
            }
            QPushButton:hover {
                background-color: #1C1C1F;
                border: 1px solid #DC2626;
                color: #FFFFFF;
            }
        """)

        header_layout = QHBoxLayout(self.btn_header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        
        self.lbl_title = QLabel(f"{icon}  {title.upper()}")
        self.lbl_title.setStyleSheet("font-weight: 800; font-size: 11px; color: #FFFFFF; background: transparent;")
        header_layout.addWidget(self.lbl_title)
        header_layout.addStretch()

        if count_text:
            lbl_cnt = QLabel(count_text)
            lbl_cnt.setStyleSheet("background: #271214; color: #EF4444; font-size: 10px; font-weight: 800; padding: 2px 7px; border-radius: 8px; border: 1px solid #7F1D1D;")
            header_layout.addWidget(lbl_cnt)

        self.lbl_arrow = QLabel("▾" if self.is_expanded else "▸")
        self.lbl_arrow.setStyleSheet("color: #A1A1AA; font-size: 12px; font-weight: bold; background: transparent; padding-left: 4px;")
        header_layout.addWidget(self.lbl_arrow)

        self.btn_header.clicked.connect(self.toggle)
        layout.addWidget(self.btn_header)

        # Container for sub-items
        self.content_widget = QWidget()
        self.content_layout = QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(6, 2, 2, 4)
        self.content_layout.setSpacing(2)
        layout.addWidget(self.content_widget)

        self.content_widget.setVisible(self.is_expanded)

    def add_subitem(self, btn: QPushButton):
        btn.setCursor(Qt.PointingHandCursor)
        btn.setStyleSheet("""
            QPushButton {
                background-color: transparent;
                color: #A1A1AA;
                border: 1px solid transparent;
                text-align: left;
                padding: 8px 12px;
                font-size: 12px;
                font-weight: 600;
                border-radius: 6px;
                border-left: 3px solid transparent;
            }
            QPushButton:hover {
                background-color: #1C1C1F;
                border: 1px solid #27272A;
                border-left: 3px solid #DC2626;
                color: #FFFFFF;
            }
            QPushButton:checked {
                background-color: #271214;
                color: #FFFFFF;
                border: 1px solid #7F1D1D;
                border-left: 4px solid #DC2626;
                font-weight: 700;
            }
        """)
        self.content_layout.addWidget(btn)

    def toggle(self):
        self.is_expanded = not self.is_expanded
        self.content_widget.setVisible(self.is_expanded)
        self.lbl_arrow.setText("▾" if self.is_expanded else "▸")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("LA PROVINCIAL — Sistema de Gestión Comercial y Control Policial PNP")
        self.setMinimumSize(1024, 640)
        screen = QGuiApplication.primaryScreen()
        if screen:
            geom = screen.availableGeometry()
            self.setGeometry(geom)
        else:
            self.resize(1366, 768)

        self.mes_service = MesService()
        self.db = DatabaseManager.get_instance()
        self.auth_service = AuthService(db=self.db)
        self.access_controller = AccessController(db=self.db, auth_service=self.auth_service)
        self.backup_manager = BackupManager(db=self.db)
        self._estado_sesion_protegida = self.backup_manager.iniciar_sesion_protegida()
        self.excel_importer = ExcelImporter()

        hoy = datetime.now()
        self.current_local = LOCAL_RESTAURANTE
        self.current_anio = hoy.year
        self.current_mes = hoy.month
        self._view_loaded_state: Dict[int, tuple] = {}

        if QApplication.instance():
            GlobalScrollHelper.install(QApplication.instance())

        self._cargar_meses()
        self._init_ui()
        # Views built inside _init_ui() already default to current month/year/local;
        # mark period views (except Dashboard, which defers initial load) as synced to initial DB version.
        init_ver = self.db.get_state_version()
        for idx in range(self.stacked.count()):
            if idx != 0:
                self._view_loaded_state[idx] = (self.current_anio, self.current_mes, self.current_local, init_ver)
        self._sincronizar_periodo()
        self._actualizar_badge_sesion()
        if self._estado_sesion_protegida.get("cierre_inesperado"):
            ToastManager.show_warning(
                "⚠️ Recuperación de cierre inesperado: integridad SQLite verificada y respaldo creado.",
                self
            )

    def _init_ui(self):
        self.setStyleSheet(QSS_STYLE)

        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # 1. Sidebar (Accordion Navigation)
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.setSpacing(0)

        # Brand Header
        brand_frame = QFrame()
        brand_frame.setStyleSheet("background-color: #09090B; padding: 14px 14px; border-bottom: 1px solid #27272A;")
        brand_l = QVBoxLayout(brand_frame)
        brand_l.setSpacing(3)
        lbl_app = QLabel("LA PROVINCIAL")
        lbl_app.setStyleSheet("color: #FFFFFF; font-size: 16px; font-weight: 900; letter-spacing: 1.2px;")
        lbl_sub = QLabel("Restaurante — Control Policial y Finanzas")
        lbl_sub.setStyleSheet("color: #F87171; font-size: 11px; font-weight: 700;")
        brand_l.addWidget(lbl_app)
        brand_l.addWidget(lbl_sub)
        sidebar_layout.addWidget(brand_frame)

        # Scrollable Navigation Container
        nav_scroll = QScrollArea()
        nav_scroll.setWidgetResizable(True)
        nav_scroll.setFrameShape(QFrame.NoFrame)
        nav_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        
        nav_content = QWidget()
        nav_layout = QVBoxLayout(nav_content)
        nav_layout.setContentsMargins(10, 10, 10, 10)
        nav_layout.setSpacing(8)

        self.btn_group = QButtonGroup(self)
        self.btn_group.setExclusive(True)
        self.nav_buttons: Dict[int, QPushButton] = {}
        self.breadcrumbs: Dict[int, str] = {}

        # ==========================================
        # DASHBOARD MODULAR BI (APARTE / FUERA DE GRUPOS DEL PANEL)
        # ==========================================
        self.btn_dashboard_top = QPushButton("⚡ Dashboard Modular BI")
        self.btn_dashboard_top.setCheckable(True)
        self.btn_dashboard_top.setCursor(Qt.PointingHandCursor)
        self.btn_dashboard_top.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1F1215, stop:1 #18181B);
                color: #FFFFFF;
                text-align: left;
                padding: 11px 14px;
                font-size: 12px;
                font-weight: 900;
                border: 1px solid #7F1D1D;
                border-left: 4px solid #DC2626;
                border-radius: 8px;
                letter-spacing: 0.4px;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #451216, stop:1 #27272A);
                border: 1px solid #DC2626;
            }
            QPushButton:checked {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #991B1B, stop:1 #DC2626);
                color: #FFFFFF;
                border: 1px solid #EF4444;
                border-left: 4px solid #FFFFFF;
            }
        """)
        self.btn_dashboard_top.clicked.connect(lambda: self._cambiar_vista(0))
        self.btn_group.addButton(self.btn_dashboard_top, 0)
        self.nav_buttons[0] = self.btn_dashboard_top
        self.breadcrumbs[0] = "Dashboard Modular BI"
        nav_layout.addWidget(self.btn_dashboard_top)

        # ==========================================
        # MANUAL Y TUTORIALES (ACCESO GENERAL)
        # ==========================================
        self.btn_manual_top = QPushButton("📘 Manual y Guías de Uso")
        self.btn_manual_top.setCheckable(True)
        self.btn_manual_top.setCursor(Qt.PointingHandCursor)
        self.btn_manual_top.setStyleSheet("""
            QPushButton {
                background-color: #181112;
                color: #FCA5A5;
                text-align: left;
                padding: 9px 14px;
                font-size: 12px;
                font-weight: 800;
                border: 1px solid #7F1D1D;
                border-left: 4px solid #DC2626;
                border-radius: 8px;
            }
            QPushButton:hover {
                background-color: #271214;
                color: #FFFFFF;
                border: 1px solid #EF4444;
            }
            QPushButton:checked {
                background-color: #DC2626;
                color: #FFFFFF;
                border: 1px solid #F87171;
            }
        """)
        self.btn_manual_top.clicked.connect(lambda: self._cambiar_vista(17))
        self.btn_group.addButton(self.btn_manual_top, 17)
        self.nav_buttons[17] = self.btn_manual_top
        self.breadcrumbs[17] = "Tutoriales y Guías > Manual del Sistema"
        nav_layout.addWidget(self.btn_manual_top)

        dash_sep = QFrame()
        dash_sep.setFrameShape(QFrame.HLine)
        dash_sep.setStyleSheet("background-color: #27272A; max-height: 1px; border: none; margin: 4px 0px;")
        nav_layout.addWidget(dash_sep)

        # ==========================================
        # GRUPO 1: CALENDARIOS JUNTOS (FINANCIERO Y TICKETS)
        # ==========================================
        sec_cal = CollapsibleCategory("Calendarios", "📅", "2", is_expanded=True)
        self._add_nav_item(sec_cal, "📆 Calendario Financiero", 8, "Calendarios > Calendario Financiero Diario")
        self._add_nav_item(sec_cal, "📅 Calendario de Tickets", 2, "Calendarios > Calendario de Tickets, Vales, Tapers y Cobranzas")
        nav_layout.addWidget(sec_cal)

        # ==========================================
        # GRUPO 2: CONTROL POLICIAL PNP (SIN COBRANZAS NI TAPERS; INTEGRADOS EN CALENDARIO TICKETS)
        # ==========================================
        sec_pol = CollapsibleCategory("Control Policial", "👮", "4", is_expanded=True)
        self._add_nav_item(sec_pol, "📋 Base de Datos PNP", 1, "Control Policial > Base de Datos de Efectivos")
        self._add_nav_item(sec_pol, "🎫 Matriz Mensual Tickets", 3, "Control Policial > Control Mensual por Efectivo")
        self._add_nav_item(sec_pol, "🎟️ Vales Policiales", 4, "Control Policial > Vales y Canjes")
        self._add_nav_item(sec_pol, "🖨️ Impresión de Vales (BLP-)", 18, "Control Policial > Impresión Térmica BLP-")
        nav_layout.addWidget(sec_pol)

        # ==========================================
        # GRUPO 3: VENTAS Y EGRESOS
        # ==========================================
        sec_ventas = CollapsibleCategory("Ventas & Gastos", "💰", "2", is_expanded=True)
        self._add_nav_item(sec_ventas, "📈 Ventas Diarias (EF/YP)", 6, "Ventas & Gastos > Registro Diario de Ventas")
        self._add_nav_item(sec_ventas, "💸 Egresos (Compras/Gastos)", 7, "Ventas & Gastos > Compras, Gastos y Personal")
        nav_layout.addWidget(sec_ventas)

        # Nota MVC: 'Reportes & Ajustes' (Observaciones #9, Reportes #10, Config #11, Backups #12)
        # fue retirado del menú lateral y movido al botón compacto de Administrador en Dashboard Modular BI.

        # ==========================================
        # GRUPO 4: CONTROL & SEGURIDAD (EXCLUSIVO ADMINISTRADOR — OCULTO PARA ENCARGADO Y PERSONAL)
        # ==========================================
        self.sec_seguridad = CollapsibleCategory("Control & Seguridad", "🛡️", "3", is_expanded=True)
        self._add_nav_item(self.sec_seguridad, "⚖️ Conciliación Operativa", 13, "Control & Seguridad > Conciliación de Operaciones")
        self._add_nav_item(self.sec_seguridad, "📜 Auditoría de Cambios", 14, "Control & Seguridad > Auditoría Completa")
        self._add_nav_item(self.sec_seguridad, "👥 Usuarios y Permisos PIN", 15, "Control & Seguridad > Usuarios y Roles PIN")
        nav_layout.addWidget(self.sec_seguridad)

        nav_layout.addStretch()
        nav_scroll.setWidget(nav_content)
        sidebar_layout.addWidget(nav_scroll)

        # Footer badge
        footer_frame = QFrame()
        footer_frame.setStyleSheet("background-color: #09090B; padding: 10px; border-top: 1px solid #27272A;")
        footer_l = QVBoxLayout(footer_frame)
        lbl_ver = QLabel("⚡ v3.0 La Provincial Restaurante\nBase de datos SQLite activa")
        lbl_ver.setStyleSheet("color: #64748B; font-size: 10px; text-align: center;")
        lbl_ver.setAlignment(Qt.AlignCenter)
        footer_l.addWidget(lbl_ver)
        sidebar_layout.addWidget(footer_frame)

        main_layout.addWidget(sidebar)

        # 2. Right Content Area
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        # Top Bar
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(16, 8, 16, 8)
        top_layout.setSpacing(12)

        # Breadcrumb / Location
        self.lbl_breadcrumb = QLabel("📌 Dashboard Modular BI")
        self.lbl_breadcrumb.setStyleSheet("color: #94A3B8; font-weight: 700; font-size: 13px;")
        top_layout.addWidget(self.lbl_breadcrumb)

        top_layout.addStretch()

        # Spotlight Search Button (Item 1)
        self.btn_search = QPushButton("🔍 Buscar (Ctrl+K)")
        self.btn_search.setCursor(Qt.PointingHandCursor)
        self.btn_search.setStyleSheet("""
            QPushButton {
                background-color: #18181B;
                color: #A1A1AA;
                border: 1px solid #3F3F46;
                padding: 6px 12px;
                border-radius: 6px;
                font-weight: 700;
                font-size: 12px;
            }
            QPushButton:hover {
                background-color: #271214;
                border-color: #DC2626;
                color: #FFFFFF;
            }
        """)
        self.btn_search.clicked.connect(self._abrir_spotlight)
        top_layout.addWidget(self.btn_search)

        # Global Shortcut Ctrl+K & F11 Fullscreen toggle
        self.shortcut_spotlight = QShortcut(QKeySequence("Ctrl+K"), self)
        self.shortcut_spotlight.activated.connect(self._abrir_spotlight)
        self.shortcut_fullscreen = QShortcut(QKeySequence("F11"), self)
        self.shortcut_fullscreen.activated.connect(self.toggle_fullscreen)

        # Sede fija única: LA PROVINCIAL RESTAURANTE
        self.lbl_sede_unica = QLabel("🏢 LA PROVINCIAL")
        self.lbl_sede_unica.setStyleSheet("""
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #991B1B, stop:1 #DC2626);
            color: #FFFFFF;
            font-weight: 900;
            padding: 5px 12px;
            border-radius: 6px;
            border: 1px solid #EF4444;
            font-size: 11px;
        """)
        top_layout.addWidget(self.lbl_sede_unica)

        top_layout.addWidget(QLabel("<b>| Mes:</b>"))

        self.cmb_anio = QComboBox()
        min_y = min(2024, self.current_anio - 1)
        max_y = max(2031, self.current_anio + 3)
        for y in range(min_y, max_y):
            self.cmb_anio.addItem(str(y), y)
        self.cmb_anio.setCurrentText(str(self.current_anio))
        self.cmb_anio.currentIndexChanged.connect(self._on_periodo_changed)
        top_layout.addWidget(self.cmb_anio)

        self.cmb_mes = QComboBox()
        for idx, m_name in enumerate(NOMBRES_MESES[1:], start=1):
            self.cmb_mes.addItem(f"{idx:02d} - {m_name}", idx)
        self.cmb_mes.setCurrentIndex(self.current_mes - 1)
        self.cmb_mes.currentIndexChanged.connect(self._on_periodo_changed)
        top_layout.addWidget(self.cmb_mes)

        self.btn_nuevo_mes = QPushButton("➕ Abrir Mes")
        self.btn_nuevo_mes.setProperty("class", "PrimaryBtn")
        self.btn_nuevo_mes.clicked.connect(self._on_crear_nuevo_mes)
        top_layout.addWidget(self.btn_nuevo_mes)

        self.lbl_estado_mes = QLabel("● ABIERTO")
        self.lbl_estado_mes.setStyleSheet("color: #10B981; font-weight: bold; padding-left: 4px; font-size: 11px;")
        top_layout.addWidget(self.lbl_estado_mes)

        self.btn_importar_excel = QPushButton("📥 Importar Excel")
        self.btn_importar_excel.setProperty("class", "SuccessBtn")
        self.btn_importar_excel.clicked.connect(self._on_importar_excel)
        top_layout.addWidget(self.btn_importar_excel)

        # Sesión Invitado / Desbloqueo PIN (sin pantalla bloqueante al arranque)
        self.btn_sesion_pin = QPushButton("🔒 Invitado (Solo Lectura)")
        self.btn_sesion_pin.setToolTip("Modo Invitado (Solo Lectura) — Ingresa PIN de Caja 1 para editar")
        self.btn_sesion_pin.setCursor(Qt.PointingHandCursor)
        self.btn_sesion_pin.clicked.connect(self._on_toggle_sesion_pin)
        top_layout.addWidget(self.btn_sesion_pin)

        self.btn_lock_pin = QPushButton("🔒")
        self.btn_lock_pin.setToolTip("Volver a modo Invitado (Solo Lectura)")
        self.btn_lock_pin.setCursor(Qt.PointingHandCursor)
        self.btn_lock_pin.setStyleSheet(
            "QPushButton { background: #18181B; color: #F59E0B; border: 1px solid #3F3F46; "
            "padding: 6px 8px; border-radius: 6px; font-weight: 800; font-size: 11px; } "
            "QPushButton:hover { border-color: #F59E0B; }"
        )
        self.btn_lock_pin.clicked.connect(self._on_lock_sesion_pin)
        self.btn_lock_pin.setVisible(False)
        top_layout.addWidget(self.btn_lock_pin)

        self.btn_fullscreen = QPushButton("🗗 Salir Fullscreen (F11)")
        self.btn_fullscreen.setToolTip("Alternar Pantalla Completa sin bordes / Ventana (F11)")
        self.btn_fullscreen.setCursor(Qt.PointingHandCursor)
        self.btn_fullscreen.setStyleSheet("""
            QPushButton {
                background-color: #18181B;
                color: #E4E4E7;
                border: 1px solid #3F3F46;
                padding: 6px 10px;
                border-radius: 6px;
                font-weight: 700;
                font-size: 11px;
            }
            QPushButton:hover {
                border-color: #DC2626;
                color: #FFFFFF;
            }
        """)
        self.btn_fullscreen.clicked.connect(self.toggle_fullscreen)
        top_layout.addWidget(self.btn_fullscreen)

        self.btn_cerrar_app = QPushButton("✕ Salir")
        self.btn_cerrar_app.setToolTip("Cerrar el sistema")
        self.btn_cerrar_app.setCursor(Qt.PointingHandCursor)
        self.btn_cerrar_app.setStyleSheet("""
            QPushButton {
                background-color: #7F1D1D;
                color: #FFFFFF;
                border: 1px solid #DC2626;
                padding: 6px 10px;
                border-radius: 6px;
                font-weight: 800;
                font-size: 11px;
            }
            QPushButton:hover {
                background-color: #DC2626;
            }
        """)
        self.btn_cerrar_app.clicked.connect(self.close)
        top_layout.addWidget(self.btn_cerrar_app)

        right_layout.addWidget(top_bar)

        # Stacked Views
        self.stacked = QStackedWidget()

        self.view_dashboard = DashboardView()
        self.view_policias = PoliciasView()
        self.view_calendario = CalendarioView()
        self.view_tickets = TicketsPoliciaView()
        self.view_vales = ValesView()
        self.view_pagos = PagosView()
        self.view_ventas = VentasView()
        self.view_egresos = EgresosView()
        self.view_cal_financiero = CalendarioFinancieroView()
        self.view_observaciones = ObservacionesView()
        self.view_reportes = ReportesView()
        self.view_configuracion = ConfiguracionView()
        self.view_backup = BackupView()
        self.view_conciliacion = ConciliacionView()
        self.view_auditoria = AuditoriaView()
        self.view_usuarios = UsuariosView()
        # Control Tapers y Canjes vive integrado dentro de Calendario de Tickets (pestaña 4)
        self.view_control_tapers = self.view_calendario.control_tapers_panel
        self._view_tapers_slot_redirect = QWidget()
        self.view_manual = ManualView()
        self.view_impresion_vales = ImpresionValesView()

        self.stacked.addWidget(self.view_dashboard)        # 0
        self.stacked.addWidget(self.view_policias)         # 1
        self.stacked.addWidget(self.view_calendario)       # 2
        self.stacked.addWidget(self.view_tickets)          # 3
        self.stacked.addWidget(self.view_vales)            # 4
        self.stacked.addWidget(self.view_pagos)            # 5
        self.stacked.addWidget(self.view_ventas)           # 6
        self.stacked.addWidget(self.view_egresos)          # 7
        self.stacked.addWidget(self.view_cal_financiero)   # 8
        self.stacked.addWidget(self.view_observaciones)    # 9
        self.stacked.addWidget(self.view_reportes)         # 10
        self.stacked.addWidget(self.view_configuracion)    # 11
        self.stacked.addWidget(self.view_backup)           # 12
        self.stacked.addWidget(self.view_conciliacion)     # 13
        self.stacked.addWidget(self.view_auditoria)        # 14
        self.stacked.addWidget(self.view_usuarios)         # 15
        self.stacked.addWidget(self._view_tapers_slot_redirect)  # 16 (redirige a Calendario Tickets > Tapers y Canjes)
        self.stacked.addWidget(self.view_manual)           # 17
        self.stacked.addWidget(self.view_impresion_vales)  # 18

        self.breadcrumbs[9] = "Admin Dashboard > Bitácora Observaciones"
        self.breadcrumbs[10] = "Admin Dashboard > Reportes y Exportación"
        self.breadcrumbs[11] = "Admin Dashboard > Configuración Precios"
        self.breadcrumbs[12] = "Admin Dashboard > Copias de Seguridad"
        self.breadcrumbs[18] = "Control Policial > Impresión Térmica BLP-"

        # Sincronización cruzada en tiempo real entre Vales, Impresión BLP-, Calendario Tickets, Calendario Financiero y Dashboard
        self.view_vales.vales_actualizados.connect(self._sync_desde_vales)
        self.view_vales.abrir_impresion_solicitada.connect(lambda: self._cambiar_vista(18))
        self.view_impresion_vales.vales_impresos_actualizados.connect(self._sync_desde_impresion_vales)
        self.view_impresion_vales.cobranzas_actualizadas.connect(self._sync_desde_calendario)
        self.view_calendario.datos_actualizados.connect(self._sync_desde_calendario)
        self.view_calendario.imprimir_cobranzas_solicitado.connect(self._ir_a_impresion_cobranzas)
        self.view_dashboard.admin_modulo_solicitado.connect(self._cambiar_vista)

        self.lbl_guest_banner = QLabel(
            "🔒 MODO INVITADO (SOLO LECTURA) — Visualizando datos sin permisos de edición. "
            "Haz clic en '🔒 Invitado (Solo Lectura)' arriba para ingresar PIN de Caja 1."
        )
        self.lbl_guest_banner.setStyleSheet(
            "background-color: #18181B; color: #FDE68A; border-bottom: 1px solid #B45309; "
            "padding: 5px 14px; font-size: 11px; font-weight: 700;"
        )
        self.lbl_guest_banner.setVisible(False)
        right_layout.addWidget(self.lbl_guest_banner)

        right_layout.addWidget(self.stacked)
        main_layout.addWidget(right_panel)

        # Set default active item
        if 0 in self.nav_buttons:
            self.nav_buttons[0].setChecked(True)

    def _sync_desde_vales(self):
        for idx in (0, 2, 8, 13, 18):
            self._view_loaded_state.pop(idx, None)
        cur_idx = self.stacked.currentIndex()
        if cur_idx in (0, 2, 8, 13, 18):
            self._refresh_single_view(cur_idx)

    def _sync_desde_impresion_vales(self):
        for idx in (0, 2, 4, 8, 13, 18):
            self._view_loaded_state.pop(idx, None)
        cur_idx = self.stacked.currentIndex()
        if cur_idx in (0, 2, 4, 8, 13, 18):
            self._refresh_single_view(cur_idx)

    def _sync_desde_calendario(self):
        for idx in (0, 2, 4, 8, 13, 18):
            self._view_loaded_state.pop(idx, None)
        cur_idx = self.stacked.currentIndex()
        if cur_idx in (0, 2, 4, 8, 13, 18):
            self._refresh_single_view(cur_idx)

    def _ir_a_impresion_cobranzas(self):
        self._cambiar_vista(18)
        if hasattr(self.view_impresion_vales, "abrir_tab_cobranzas"):
            self.view_impresion_vales.abrir_tab_cobranzas()

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showMaximized()
            if hasattr(self, "btn_fullscreen"):
                self.btn_fullscreen.setText("⛶ Pantalla Completa (F11)")
        else:
            self.showFullScreen()
            if hasattr(self, "btn_fullscreen"):
                self.btn_fullscreen.setText("🗗 Salir Fullscreen (F11)")

    def changeEvent(self, event):
        super().changeEvent(event)
        if hasattr(self, "btn_fullscreen"):
            if self.isFullScreen():
                self.btn_fullscreen.setText("🗗 Salir Fullscreen (F11)")
            else:
                self.btn_fullscreen.setText("⛶ Pantalla Completa (F11)")

    def _add_nav_item(self, category: CollapsibleCategory, title: str, index: int, breadcrumb: str):
        btn = QPushButton(title)
        btn.setCheckable(True)
        btn.clicked.connect(lambda _, idx=index: self._cambiar_vista(idx))
        self.btn_group.addButton(btn, index)
        category.add_subitem(btn)
        self.nav_buttons[index] = btn
        self.breadcrumbs[index] = breadcrumb

    def _cargar_meses(self):
        hoy = datetime.now()
        if not self.mes_service.get_by_anio_mes(hoy.year, hoy.month):
            self.mes_service.crear_mes(hoy.year, hoy.month, 12.0)
        meses = self.mes_service.get_all()
        if not meses:
            self.mes_service.crear_mes(hoy.year, hoy.month, 12.0)

    def _on_local_changed(self, index: Optional[int] = None):
        self.current_local = LOCAL_RESTAURANTE
        self._broadcast_local()

    def _broadcast_local(self):
        self._view_loaded_state.clear()
        cur_idx = self.stacked.currentIndex()
        self._sync_view_to_current_context(cur_idx, force=True)

    def _on_periodo_changed(self):
        self.current_anio = int(self.cmb_anio.currentText())
        self.current_mes = self.cmb_mes.currentIndex() + 1
        self._sincronizar_periodo()

    def _sincronizar_periodo(self):
        mes = self.mes_service.get_by_anio_mes(self.current_anio, self.current_mes)
        if mes:
            st = "● CERRADO" if mes.estado == "CERRADO" else "● ABIERTO"
            color = "#EF4444" if mes.estado == "CERRADO" else "#10B981"
            self.lbl_estado_mes.setText(st)
            self.lbl_estado_mes.setStyleSheet(f"color: {color}; font-weight: bold; padding-left: 4px; font-size: 11px;")
        else:
            self.lbl_estado_mes.setText("● NO CREADO")
            self.lbl_estado_mes.setStyleSheet("color: #F59E0B; font-weight: bold; padding-left: 4px; font-size: 11px;")

        cur_idx = self.stacked.currentIndex()
        self._sync_view_to_current_context(cur_idx, force=False)

    def _sync_view_to_current_context(self, index: int, force: bool = False):
        cur_ver = self.db.get_state_version()
        cur_state = (self.current_anio, self.current_mes, self.current_local, cur_ver)
        prev_state = self._view_loaded_state.get(index)
        if not force and prev_state == cur_state:
            return

        w = self.stacked.widget(index)
        local_changed = (prev_state is None or prev_state[2] != self.current_local or force)
        period_changed = (prev_state is None or prev_state[:2] != (self.current_anio, self.current_mes) or force)

        did_load = False
        if local_changed and hasattr(w, "set_local"):
            w.set_local(self.current_local)
            did_load = True
        if period_changed and hasattr(w, "set_periodo"):
            w.set_periodo(self.current_anio, self.current_mes)
            did_load = True

        if not did_load:
            self._refresh_single_view(index)
            return

        post_ver = self.db.get_state_version()
        self._view_loaded_state[index] = (self.current_anio, self.current_mes, self.current_local, post_ver)

    def _refresh_single_view(self, index: int):
        w = self.stacked.widget(index)
        if hasattr(w, "refresh_data"):
            w.refresh_data()
        elif hasattr(w, "cargar_datos"):
            w.cargar_datos()
        post_ver = self.db.get_state_version()
        self._view_loaded_state[index] = (self.current_anio, self.current_mes, self.current_local, post_ver)

    def set_readonly_mode(self, readonly: bool):
        self._readonly_mode = bool(readonly)
        ro_tip = "Modo Invitado (Solo Lectura): ingresa PIN para habilitar"
        if hasattr(self, "btn_nuevo_mes"):
            self.btn_nuevo_mes.setEnabled(not self._readonly_mode)
            self.btn_nuevo_mes.setToolTip(ro_tip if self._readonly_mode else "Abrir nuevo período mensual")
        if hasattr(self, "btn_importar_excel"):
            self.btn_importar_excel.setEnabled(not self._readonly_mode)
            self.btn_importar_excel.setToolTip(ro_tip if self._readonly_mode else "Importar registros desde archivo Excel")
        if hasattr(self, "lbl_guest_banner"):
            self.lbl_guest_banner.setVisible(self._readonly_mode)

    def _actualizar_badge_sesion(self):
        user = AuthService.get_active_user(self.db)
        rol_lbl = ROL_LABELS.get(user.rol, user.rol)
        if user.rol == ROL_ADMIN:
            bg, bd, txt_col = "#7F1D1D", "#DC2626", "#FFFFFF"
            prefix = "👑"
            badge_txt = f"{prefix} {user.nombre_completo or 'apu'}"
            tip = "Sesión apu activa con control total"
        elif user.rol == ROL_ENCARGADO:
            bg, bd, txt_col = "#451A03", "#F59E0B", "#FDE68A"
            prefix = "🔑"
            badge_txt = f"{prefix} {user.nombre_completo or 'Caja 1'}"
            tip = "Caja 1 (Encargado) autorizado para operación diaria y edición de registros"
        else:
            bg, bd, txt_col = "#18181B", "#B45309", "#FDE68A"
            prefix = "🔒"
            badge_txt = f"{prefix} {rol_lbl}"
            tip = "Modo Invitado (Solo Lectura) — Haz clic para ingresar PIN de Caja 1"

        if hasattr(self, "btn_sesion_pin"):
            self.btn_sesion_pin.setText(badge_txt)
            self.btn_sesion_pin.setToolTip(tip)
            self.btn_sesion_pin.setStyleSheet(
                f"QPushButton {{ background-color: {bg}; color: {txt_col}; border: 1px solid {bd}; "
                f"padding: 6px 10px; border-radius: 6px; font-weight: 800; font-size: 11px; }} "
                f"QPushButton:hover {{ border-color: #FFFFFF; }}"
            )
        if hasattr(self, "btn_lock_pin"):
            self.btn_lock_pin.setVisible(user.rol in (ROL_ADMIN, ROL_ENCARGADO))
        if hasattr(self, "access_controller"):
            self.access_controller.apply_role_visibility(self, getattr(self, "view_dashboard", None))
            cur_idx = self.stacked.currentIndex() if hasattr(self, "stacked") else 0
            if cur_idx > 0 and not self.access_controller.can_access_view(cur_idx, user):
                self.stacked.setCurrentIndex(0)
                if 0 in self.nav_buttons:
                    self.nav_buttons[0].setChecked(True)
                self.lbl_breadcrumb.setText("📌 Dashboard Modular BI")

    def _on_toggle_sesion_pin(self):
        from views.dialogs.pin_auth_dialog import PinAuthDialog
        # Mantener visible únicamente a Caja 1 (Encargado); el PIN de 'apu' funciona de forma invisible
        dlg = PinAuthDialog(
            auth_service=self.auth_service,
            required_permiso="editar_registros",
            action_label="Desbloquear sesión operativa (Caja 1)",
            parent=self,
        )
        if dlg.exec() and dlg.authorized_user:
            self.auth_service.set_active_user(dlg.authorized_user, self.db)
            self._actualizar_badge_sesion()
            ToastManager.show_success(
                f"Sesión activa: {dlg.authorized_user.nombre_completo}",
                self,
            )

    def _on_lock_sesion_pin(self):
        AuthService.lock_to_personal(self.db)
        self._actualizar_badge_sesion()
        ToastManager.show_info("🔒 Sesión bloqueada a Invitado (Solo Lectura)", self)

    def _cambiar_vista(self, index: int):
        if index == 16:
            # Redirigir Control Tapers y Canjes hacia su apartado dentro de Calendario de Tickets
            self._cambiar_vista(2)
            if hasattr(self.view_calendario, "_set_view_mode"):
                self.view_calendario._set_view_mode(4)
            return

        prev_idx = self.stacked.currentIndex()
        ok_nav, _actor = self.access_controller.authorize_view_navigation(self, index)
        if not ok_nav:
            if prev_idx in self.nav_buttons:
                self.nav_buttons[prev_idx].setChecked(True)
            self._actualizar_badge_sesion()
            return

        self.stacked.setCurrentIndex(index)
        b_text = self.breadcrumbs.get(index, "Panel Principal")
        self.lbl_breadcrumb.setText(f"📌 {b_text}")
        if index in self.nav_buttons:
            self.nav_buttons[index].setChecked(True)
        self._sync_view_to_current_context(index, force=False)
        self._actualizar_badge_sesion()

    def closeEvent(self, event):
        try:
            self.backup_manager.cerrar_sesion_limpia()
        except Exception:
            pass
        super().closeEvent(event)

    def _abrir_spotlight(self):
        dlg = SpotlightSearchDialog(self)
        dlg.action_triggered.connect(self._on_spotlight_action)
        dlg.exec()

    def _on_spotlight_action(self, tipo: str, payload: Any):
        if tipo == "module":
            self._cambiar_vista(payload)
        elif tipo == "policia":
            self._cambiar_vista(1)  # Jump to PoliciasView
            # Open police history
            dlg = HistorialPoliciaDialog(payload, parent=self)
            dlg.exec()

    def _on_crear_nuevo_mes(self):
        if not self.access_controller.ensure_write_access(self, "Abrir nuevo mes contable", db=self.db):
            return
        dlg = NuevoMesDialog(self)
        if dlg.exec():
            anio, mes, precio = dlg.get_datos()
            ok, msg, mes_id = self.mes_service.crear_mes(anio, mes, precio)
            if ok:
                ToastManager.show_success(f"Período {mes:02d}/{anio} abierto con éxito", self)
                self.cmb_anio.setCurrentText(str(anio))
                self.cmb_mes.setCurrentIndex(mes - 1)
                self._sincronizar_periodo()
            else:
                ToastManager.show_error(msg, self)

    def _on_importar_excel(self):
        if not self.access_controller.ensure_write_access(self, "Importar registros desde Excel", db=self.db):
            return
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Seleccionar Archivo Excel de Control",
            "",
            "Archivos Excel (*.xlsx *.xlsm *.csv)"
        )
        if not file_path:
            return

        resumen = self.excel_importer.importar_archivo(file_path, estrategia_policias="ACTUALIZAR", local_id=self.current_local)
        dlg = ImportSummaryDialog(resumen, self)
        dlg.exec()

        self._sincronizar_periodo()
        self.view_policias.cargar_datos()
        self.view_dashboard.cargar_datos()
        ToastManager.show_success("Datos de Excel integrados correctamente en SQLite", self)


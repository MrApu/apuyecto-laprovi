from datetime import datetime
from typing import Dict, List, Optional

from PySide6.QtCore import Qt, QDate, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QHeaderView, QSpinBox, QDoubleSpinBox, QLineEdit, QComboBox, QDateEdit,
    QCheckBox, QTabWidget, QFrame, QSplitter, QMessageBox,
    QInputDialog, QAbstractItemView, QScrollArea, QPlainTextEdit
)

from models.local import LOCAL_RESTAURANTE, LOCAL_NAMES
from models.policia import Policia
from models.vale_impreso import ValeImpreso, ItemBloqueImpresion, formatear_codigo_blp
from repositories.auditoria_repository import AuditoriaRepository
from repositories.configuracion_repository import ConfiguracionRepository
from repositories.cuenta_ticket_repository import CuentaTicketRepository
from repositories.policia_repository import PoliciaRepository
from services.cuenta_ticket_service import CuentaTicketService
from services.policia_service import PoliciaService
from services.vale_impreso_service import ValeImpresoService
from services.thermal_printer_service import (
    ThermalPrinterConfig,
    CobranzaPrintData,
    DRIVER_RAW_ESCPOS,
    DRIVER_WINDOWS_GDI,
    DEFAULT_PRINTER_WIDTH_CHARS,
    FUENTES_TICKET_DISPONIBLES,
    DEFAULT_FONT_FAMILY,
    DEFAULT_FONT_SIZE,
    DEFAULT_FONT_BOLD,
    DEFAULT_TITLE_ALIGN,
    DEFAULT_MARGIN_TOP_MM,
    DEFAULT_TICKET_TEMPLATE,
    DEFAULT_COBRANZA_FONT_FAMILY,
    DEFAULT_COBRANZA_FONT_SIZE,
    DEFAULT_COBRANZA_FONT_BOLD,
    DEFAULT_COBRANZA_TITLE_ALIGN,
    DEFAULT_COBRANZA_MARGIN_TOP_MM,
    DEFAULT_COBRANZA_TEMPLATE,
    _es_impresora_solo_texto,
    renderizar_ticket_en_painter,
    medir_altura_ticket_px,
    renderizar_cobranza_en_painter,
    medir_altura_cobranza_px,
)
from services.auth_service import AuthService
from controllers.access_controller import AccessController
from views.components.toast import ToastManager
from views.dialogs.cobrar_deudores_dialog import CobrarDeudoresDialog
from views.dialogs.historial_cobranzas_dialog import HistorialCobranzasDialog


CFG_PRINTER_NAME = "impresora_vales_nombre"
CFG_VALE_ATIENDE = "impresora_vales_atiende"
CFG_VALE_SOLO_APELLIDOS = "impresora_vales_solo_apellidos"
CFG_TICKET_FONT_FAMILY = "impresora_vales_fuente"
CFG_TICKET_FONT_SIZE = "impresora_vales_tamano"
CFG_TICKET_FONT_BOLD = "impresora_vales_negrita"
CFG_TICKET_TITLE_ALIGN = "impresora_vales_titulo_alineacion"
CFG_TICKET_MARGIN_TOP_MM = "impresora_vales_margen_superior_mm"
CFG_TICKET_TEMPLATE = "impresora_vales_plantilla"
CFG_COBRANZA_FONT_FAMILY = "impresora_cobranza_fuente"
CFG_COBRANZA_FONT_SIZE = "impresora_cobranza_tamano"
CFG_COBRANZA_FONT_BOLD = "impresora_cobranza_negrita"
CFG_COBRANZA_TITLE_ALIGN = "impresora_cobranza_titulo_alineacion"
CFG_COBRANZA_MARGIN_TOP_MM = "impresora_cobranza_margen_superior_mm"
CFG_COBRANZA_TEMPLATE = "impresora_cobranza_plantilla"
CFG_COBRANZA_MOSTRAR_TAPERS = "impresora_cobranza_mostrar_tapers"
CFG_COBRANZA_MOSTRAR_FECHA = "impresora_cobranza_mostrar_fecha_fila"
CFG_COBRANZA_MOSTRAR_CODIGO = "impresora_cobranza_mostrar_codigo"
MIN_CHARS_SUGERENCIA_PNP = 3


class TicketPreviewWidget(QWidget):
    """Lienzo WYSIWYG de papel térmico 80mm que usa exactamente el mismo motor de dibujo que la impresora."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._vale: Optional[ValeImpreso] = None
        self._cobranza: Optional[CobranzaPrintData] = None
        self._cfg = ThermalPrinterConfig()
        self._texto_cache: str = ""
        # 80mm físicos a 96 DPI ≈ 302 px
        self.setFixedWidth(304)
        self.setMinimumHeight(180)

    def text(self) -> str:
        return self._texto_cache

    def _top_margin_px(self) -> float:
        mm = float(self._cfg.margin_top_mm if self._cfg.margin_top_mm is not None else DEFAULT_MARGIN_TOP_MM)
        return max(2.0, (mm / 25.4) * 96.0)

    def set_ticket(self, vale: ValeImpreso, config: ThermalPrinterConfig, texto_respaldo: str = ""):
        self._vale = vale
        self._cobranza = None
        self._cfg = config
        self._texto_cache = texto_respaldo
        printable_w = max(120.0, float(self.width() - 28))
        content_h = medir_altura_ticket_px(printable_w, vale, config=config, dpi_ref=96)
        top_px = self._top_margin_px()
        self.setFixedHeight(max(170, int(content_h + top_px + 16)))
        self.update()

    def set_cobranza(self, data: CobranzaPrintData, config: ThermalPrinterConfig, texto_respaldo: str = ""):
        self._vale = None
        self._cobranza = data
        self._cfg = config
        self._texto_cache = texto_respaldo
        printable_w = max(120.0, float(self.width() - 28))
        content_h = medir_altura_cobranza_px(printable_w, data, config=config, dpi_ref=96)
        top_px = self._top_margin_px()
        self.setFixedHeight(max(170, int(content_h + top_px + 16)))
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            rect = self.rect()
            # Papel térmico blanco puro con bordes de corte
            painter.fillRect(rect, QColor(255, 255, 255))
            pen_border = QPen(QColor("#CBD5E1"), 1, Qt.PenStyle.DashLine)
            painter.setPen(pen_border)
            painter.drawRect(0, 0, rect.width() - 1, rect.height() - 1)

            if self._cobranza is not None:
                renderizar_cobranza_en_painter(
                    painter,
                    printable_width_px=float(rect.width() - 28),
                    data=self._cobranza,
                    config=self._cfg,
                    origin_x=14.0,
                    origin_y=self._top_margin_px(),
                    for_printer=False,
                )
            elif self._vale is not None:
                renderizar_ticket_en_painter(
                    painter,
                    printable_width_px=float(rect.width() - 28),
                    vale=self._vale,
                    config=self._cfg,
                    origin_x=14.0,
                    origin_y=self._top_margin_px(),
                    for_printer=False,
                )
        finally:
            painter.end()


class ImpresionValesView(QWidget):
    """
    Módulo de Impresión Térmica de Vales Policiales (BLP-000001+):
    - Conecta impresoras instaladas en Windows con autocorte automático ticket por ticket.
    - Búsqueda inteligente de policías: oculta la lista en reposo y sugiere desde 3 caracteres del apellido.
    - Fecha y hora de emisión automáticas (momento actual); válido hasta configurable (por defecto +30 días).
    - Cola por bloque con '1' intangible en cantidad y enlace directo con Vales Entregados (Calendario).
    """

    vales_impresos_actualizados = Signal()
    cobranzas_actualizadas = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.policia_service = PoliciaService()
        self.vale_impreso_service = ValeImpresoService()
        self.printer_service = self.vale_impreso_service.printer_service
        self.db = self.vale_impreso_service.db
        self.config_repo = ConfiguracionRepository(self.db)
        self.cuenta_service = CuentaTicketService(
            repo=CuentaTicketRepository(self.db),
            policia_repo=PoliciaRepository(self.db),
            audit_repo=AuditoriaRepository(self.db),
        )

        self.current_local = LOCAL_RESTAURANTE
        hoy = datetime.now()
        self.current_anio = hoy.year
        self.current_mes = hoy.month
        self._readonly_mode = AccessController(db=self.db).is_guest_readonly()

        self._policias_activos: List[Policia] = []
        self._policias_filtrados: List[Policia] = []
        self._cola: List[ItemBloqueImpresion] = []
        self._historial_cache: List[ValeImpreso] = []
        self._cob_items_actuales: List[Dict] = []
        self._cob_filtro_label: str = "Todas las fechas pendientes"
        self._next_correlativo_cache: int = 1
        self._resolved_printer_cache: str = ""
        self._bloqueando_cfg_signals = False

        self._write_controls: List[QWidget] = []

        self.setup_ui()
        self._cargar_configuracion_impresora()
        self.cargar_datos()

        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._actualizar_reloj_preview)
        self._clock_timer.start(30000)

    def _current_user_login(self) -> str:
        user = AuthService.get_active_user(self.db)
        return user.username if user else "USUARIO"

    def _check_write(self, accion_label: str) -> bool:
        return AccessController(db=self.db).ensure_write_access(
            self, accion_label, permiso="operar_diario"
        )

    def setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 16, 20, 16)
        main_layout.setSpacing(12)

        # Header superior
        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)

        lbl_title = QLabel("🖨️ Impresión de Vales Policiales (BLP-)")
        lbl_title.setStyleSheet("font-size: 20px; font-weight: 900; color: #FFFFFF;")
        title_col.addWidget(lbl_title)

        lbl_sub = QLabel(
            "Emisión correlativa desde BLP-000001 con apellidos del efectivo, corte automático ticket por ticket "
            "en la impresora instalada y enlace directo con Vales Entregados (Calendario)."
        )
        lbl_sub.setWordWrap(True)
        lbl_sub.setStyleSheet("font-size: 12px; color: #A1A1AA;")
        title_col.addWidget(lbl_sub)
        header.addLayout(title_col, 1)

        # Badges de resumen rápido
        badges_row = QHBoxLayout()
        badges_row.setSpacing(8)
        self.lbl_badge_next = self._make_badge("Siguiente: BLP-000001", "#DC2626", "#450A0A")
        self.lbl_badge_hoy = self._make_badge("Hoy: 0 vales", "#10B981", "#064E3B")
        self.lbl_badge_total = self._make_badge("Total emitidos: 0", "#F59E0B", "#451A03")
        badges_row.addWidget(self.lbl_badge_next)
        badges_row.addWidget(self.lbl_badge_hoy)
        badges_row.addWidget(self.lbl_badge_total)
        header.addLayout(badges_row)
        main_layout.addLayout(header)

        # Barra de conexión automática a impresoras instaladas (autocorte 80mm por defecto)
        printer_bar = QFrame()
        printer_bar.setStyleSheet(
            "QFrame { background-color: #141414; border: 1px solid #27272A; border-radius: 10px; }"
        )
        pb_layout = QHBoxLayout(printer_bar)
        pb_layout.setContentsMargins(12, 8, 12, 8)
        pb_layout.setSpacing(10)

        lbl_imp = QLabel("🖨️ Impresora instalada:")
        lbl_imp.setStyleSheet("color: #E4E4E7; font-weight: 700; font-size: 12px; border: none;")
        pb_layout.addWidget(lbl_imp)

        self.cmb_printer = QComboBox()
        self.cmb_printer.setMinimumWidth(290)
        self.cmb_printer.currentIndexChanged.connect(self._on_printer_config_changed)
        pb_layout.addWidget(self.cmb_printer)

        self.btn_detectar = QPushButton("🔄 Detectar Impresoras")
        self.btn_detectar.setCursor(Qt.PointingHandCursor)
        self.btn_detectar.setStyleSheet(
            "background-color: #27272A; color: #FFFFFF; border: 1px solid #3F3F46; border-radius: 6px; padding: 5px 10px; font-weight: 700;"
        )
        self.btn_detectar.clicked.connect(lambda: self._refrescar_impresoras(guardar=True))
        pb_layout.addWidget(self.btn_detectar)

        self.lbl_printer_status = QLabel("Listo para conectar impresora térmica 80mm")
        self.lbl_printer_status.setWordWrap(True)
        self.lbl_printer_status.setStyleSheet("color: #F59E0B; font-size: 11px; font-weight: 700; border: none;")
        pb_layout.addWidget(self.lbl_printer_status, 1)

        self.btn_test_print = QPushButton("🧪 Prueba")
        self.btn_test_print.setToolTip("Envía un ticket de prueba BLP-000000 sin alterar el correlativo ni el calendario")
        self.btn_test_print.setCursor(Qt.PointingHandCursor)
        self.btn_test_print.setStyleSheet(
            "background-color: #1F2937; color: #F9FAFB; border: 1px solid #4B5563; border-radius: 6px; padding: 5px 12px; font-weight: 700;"
        )
        self.btn_test_print.clicked.connect(self._imprimir_prueba)
        pb_layout.addWidget(self.btn_test_print)
        main_layout.addWidget(printer_bar)

        # Tabs principales
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet("""
            QTabWidget::pane { border: 1px solid #27272A; background: #0E0E10; border-radius: 8px; }
            QTabBar::tab {
                background: #18181B; color: #A1A1AA; padding: 8px 18px;
                border-top-left-radius: 8px; border-top-right-radius: 8px;
                margin-right: 4px; font-weight: 700; font-size: 12px;
            }
            QTabBar::tab:selected { background: #DC2626; color: #FFFFFF; }
        """)

        self.tab_emitir = QWidget()
        self._build_tab_emitir()
        self.tabs.addTab(self.tab_emitir, "🖨️ Generar e Imprimir por Bloque")

        self.tab_historial = QWidget()
        self._build_tab_historial()
        self.tabs.addTab(self.tab_historial, "📜 Historial BLP- y Reimpresión")

        self.tab_cobranzas = QWidget()
        self._build_tab_cobranzas()
        self.tabs.addTab(self.tab_cobranzas, "💳 Imprimir Cobranzas (Deudores)")
        self.tabs.currentChanged.connect(
            lambda _: self._cargar_cobranzas_deudores()
            if self.tabs.currentWidget() is self.tab_cobranzas else None
        )

        main_layout.addWidget(self.tabs, 1)

        self._write_controls.extend([
            self.btn_test_print,
            self.btn_agregar_cola,
            self.btn_imprimir_directo,
            self.btn_limpiar_cola,
            self.btn_solo_guardar,
            self.btn_generar_imprimir,
            self.btn_reimprimir,
            self.btn_anular,
            self.btn_cob_cobrar,
            self.btn_cob_imprimir,
        ])
        self.set_readonly_mode(self._readonly_mode)

    @staticmethod
    def _make_badge(text: str, fg: str, bg: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(
            f"background-color: {bg}; color: #FFFFFF; border: 1px solid {fg}; "
            "border-radius: 8px; padding: 6px 12px; font-weight: 800; font-size: 12px;"
        )
        return lbl

    def _build_tab_emitir(self):
        lay = QHBoxLayout(self.tab_emitir)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(12)

        splitter = QSplitter(Qt.Horizontal)

        # Panel izquierdo: Parámetros + Búsqueda inteligente + Cola
        left_widget = QWidget()
        left_lay = QVBoxLayout(left_widget)
        left_lay.setContentsMargins(0, 0, 4, 0)
        left_lay.setSpacing(10)

        # Card 1: Datos de impresión (Emisión fecha/hora siempre actuales y automáticas)
        cfg_card = QFrame()
        cfg_card.setStyleSheet(
            "QFrame { background-color: #141414; border: 1px solid #27272A; border-radius: 8px; }"
        )
        cfg_grid = QVBoxLayout(cfg_card)
        cfg_grid.setContentsMargins(10, 8, 10, 8)
        cfg_grid.setSpacing(8)

        row1 = QHBoxLayout()
        row1.setSpacing(10)

        row1.addWidget(self._muted_lbl("Atiende:"))
        self.txt_atiende = QLineEdit("CAJA 1")
        self.txt_atiende.setMaximumWidth(150)
        self.txt_atiende.textChanged.connect(self._on_datos_ticket_changed)
        row1.addWidget(self.txt_atiende)

        row1.addWidget(self._muted_lbl("Válido hasta:"))
        self.dt_valido = QDateEdit(QDate.currentDate().addDays(30))
        self.dt_valido.setCalendarPopup(True)
        self.dt_valido.setDisplayFormat("dd/MM/yy")
        self.dt_valido.dateChanged.connect(self._actualizar_preview)
        row1.addWidget(self.dt_valido)

        self.lbl_auto_fecha = QLabel()
        self.lbl_auto_fecha.setStyleSheet(
            "color: #34D399; font-size: 11px; font-weight: 700; "
            "background-color: #064E3B; border: 1px solid #047857; border-radius: 6px; padding: 4px 10px;"
        )
        row1.addWidget(self.lbl_auto_fecha)
        row1.addStretch()
        cfg_grid.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(14)
        self.chk_solo_apellidos = QCheckBox("Imprimir solo apellidos del policía")
        self.chk_solo_apellidos.setChecked(True)
        self.chk_solo_apellidos.setStyleSheet("color: #FFFFFF; font-weight: 700; font-size: 12px;")
        self.chk_solo_apellidos.toggled.connect(self._on_solo_apellidos_toggled)
        row2.addWidget(self.chk_solo_apellidos)

        self.chk_enlazar_cal = QCheckBox("Enlazar automático con Vales Entregados (Calendario)")
        self.chk_enlazar_cal.setChecked(True)
        self.chk_enlazar_cal.setStyleSheet("color: #34D399; font-weight: 700; font-size: 12px;")
        row2.addWidget(self.chk_enlazar_cal)
        row2.addStretch()
        cfg_grid.addLayout(row2)
        left_lay.addWidget(cfg_card)

        # Card 2: Búsqueda bajo demanda de apellidos PNP (oculta en reposo, sugiere desde 3 caracteres)
        pol_card = QFrame()
        pol_card.setStyleSheet(
            "QFrame { background-color: #141414; border: 1px solid #27272A; border-radius: 8px; }"
        )
        pol_lay = QVBoxLayout(pol_card)
        pol_lay.setContentsMargins(10, 8, 10, 8)
        pol_lay.setSpacing(6)

        # Opción Sin Nombre + Búsqueda bajo demanda de apellidos PNP
        sin_nom_row = QHBoxLayout()
        sin_nom_row.setSpacing(8)
        self.chk_sin_nombre = QCheckBox(
            "🪪 Imprimir SIN NOMBRE (Vales en blanco — igualmente quedan registrados en Ticket Policial y Calendario)"
        )
        self.chk_sin_nombre.setCursor(Qt.PointingHandCursor)
        self.chk_sin_nombre.setToolTip(
            "Imprime el vale sin línea 'Policia:' (tal cual la comanda original), pero registra cada vale BLP- en Ticket Policial y Calendario."
        )
        self.chk_sin_nombre.setStyleSheet("color: #FDE047; font-weight: 800; font-size: 12px;")
        self.chk_sin_nombre.toggled.connect(self._on_sin_nombre_toggled)
        sin_nom_row.addWidget(self.chk_sin_nombre)
        sin_nom_row.addStretch()
        pol_lay.addLayout(sin_nom_row)

        search_row = QHBoxLayout()
        search_row.setSpacing(8)
        self.txt_buscar_pol = QLineEdit()
        self.txt_buscar_pol.setPlaceholderText("🔎 Escribe los 3 primeros caracteres del apellido (ej: PER)...")
        self.txt_buscar_pol.textChanged.connect(self._filtrar_policias)
        self.txt_buscar_pol.returnPressed.connect(self._agregar_seleccionado_a_cola)
        search_row.addWidget(self.txt_buscar_pol, 1)

        self.btn_refrescar_pol = QPushButton("🔄 Refrescar")
        self.btn_refrescar_pol.setToolTip("Recargar lista desde Base de Datos PNP por si se agregaron o editaron efectivos")
        self.btn_refrescar_pol.setCursor(Qt.PointingHandCursor)
        self.btn_refrescar_pol.setStyleSheet(
            "background-color: #27272A; color: #FFFFFF; border: 1px solid #3F3F46; border-radius: 6px; padding: 6px 10px; font-weight: 700;"
        )
        self.btn_refrescar_pol.clicked.connect(self._on_refrescar_policias_clicked)
        search_row.addWidget(self.btn_refrescar_pol)

        search_row.addWidget(self._muted_lbl("Cant. vales:"))
        self.spn_cant_pol = QSpinBox()
        self.spn_cant_pol.setRange(1, 2000)
        self.spn_cant_pol.setValue(1)
        self.spn_cant_pol.setProperty("_smart_ghost_value", 1)
        self.spn_cant_pol.setFixedWidth(82)
        self.spn_cant_pol.setToolTip("Por defecto es 1; escribe directo cualquier cantidad")
        search_row.addWidget(self.spn_cant_pol)

        self.btn_agregar_cola = QPushButton("➕ Agregar al Bloque")
        self.btn_agregar_cola.setCursor(Qt.PointingHandCursor)
        self.btn_agregar_cola.setStyleSheet(
            "background-color: #2563EB; color: #FFFFFF; border-radius: 6px; padding: 6px 12px; font-weight: 800;"
        )
        self.btn_agregar_cola.clicked.connect(self._agregar_seleccionado_a_cola)
        search_row.addWidget(self.btn_agregar_cola)

        self.btn_imprimir_directo = QPushButton("⚡ Imprimir Solo Seleccionado")
        self.btn_imprimir_directo.setCursor(Qt.PointingHandCursor)
        self.btn_imprimir_directo.setStyleSheet(
            "background-color: #991B1B; color: #FFFFFF; border: 1px solid #EF4444; border-radius: 6px; padding: 6px 12px; font-weight: 800;"
        )
        self.btn_imprimir_directo.clicked.connect(self._imprimir_directo_seleccionado)
        search_row.addWidget(self.btn_imprimir_directo)
        pol_lay.addLayout(search_row)

        self.lbl_pol_sugerencia = QLabel(
            "💡 Escribe al menos 3 caracteres del apellido del policía para ver sugerencias."
        )
        self.lbl_pol_sugerencia.setWordWrap(True)
        self.lbl_pol_sugerencia.setStyleSheet("color: #A1A1AA; font-size: 11px; font-weight: 600; border: none;")
        pol_lay.addWidget(self.lbl_pol_sugerencia)

        self.tbl_policias = QTableWidget(0, 4)
        self.tbl_policias.setHorizontalHeaderLabels(["Código", "Apellidos (Ticket)", "Nombres", "Área"])
        self.tbl_policias.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_policias.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl_policias.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tbl_policias.verticalHeader().setVisible(False)
        self.tbl_policias.setMaximumHeight(175)
        self.tbl_policias.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tbl_policias.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tbl_policias.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.tbl_policias.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tbl_policias.itemSelectionChanged.connect(self._on_policia_selection_changed)
        self.tbl_policias.doubleClicked.connect(lambda _idx: self._agregar_seleccionado_a_cola())
        self.tbl_policias.setVisible(False)
        pol_lay.addWidget(self.tbl_policias)
        left_lay.addWidget(pol_card)

        # Card 3: Cola de impresión por bloque
        cola_card = QFrame()
        cola_card.setStyleSheet(
            "QFrame { background-color: #141414; border: 1px solid #27272A; border-radius: 8px; }"
        )
        cola_lay = QVBoxLayout(cola_card)
        cola_lay.setContentsMargins(10, 8, 10, 8)
        cola_lay.setSpacing(6)

        cola_hdr = QHBoxLayout()
        lbl_cola_t = QLabel("📦 Cola de Impresión por Bloque (Cada vale se imprime y corta por separado)")
        lbl_cola_t.setStyleSheet("color: #FFFFFF; font-weight: 800; font-size: 13px; border: none;")
        cola_hdr.addWidget(lbl_cola_t)
        cola_hdr.addStretch()
        self.lbl_resumen_cola = QLabel("0 vales en cola")
        self.lbl_resumen_cola.setStyleSheet("color: #F59E0B; font-weight: 800; font-size: 12px; border: none;")
        cola_hdr.addWidget(self.lbl_resumen_cola)
        cola_lay.addLayout(cola_hdr)

        self.tbl_cola = QTableWidget(0, 5)
        self.tbl_cola.setHorizontalHeaderLabels(["Código", "Policia en Ticket", "Cant. Vales", "Rango BLP- Estimado", "Quitar"])
        self.tbl_cola.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_cola.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl_cola.verticalHeader().setVisible(False)
        self.tbl_cola.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tbl_cola.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tbl_cola.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tbl_cola.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tbl_cola.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.tbl_cola.itemSelectionChanged.connect(self._actualizar_preview)
        cola_lay.addWidget(self.tbl_cola, 1)

        actions_row = QHBoxLayout()
        actions_row.setSpacing(8)
        self.btn_limpiar_cola = QPushButton("🧹 Limpiar Cola")
        self.btn_limpiar_cola.setCursor(Qt.PointingHandCursor)
        self.btn_limpiar_cola.clicked.connect(self._limpiar_cola)
        actions_row.addWidget(self.btn_limpiar_cola)

        actions_row.addStretch()

        self.btn_solo_guardar = QPushButton("💾 Solo Registrar BLP- (Sin Impresora)")
        self.btn_solo_guardar.setToolTip("Genera los códigos BLP- y enlaza al Calendario sin enviar trabajo a la impresora todavía")
        self.btn_solo_guardar.setCursor(Qt.PointingHandCursor)
        self.btn_solo_guardar.setStyleSheet(
            "background-color: #047857; color: #FFFFFF; border-radius: 6px; padding: 8px 14px; font-weight: 800;"
        )
        self.btn_solo_guardar.clicked.connect(lambda: self._ejecutar_emision(imprimir=False))
        actions_row.addWidget(self.btn_solo_guardar)

        self.btn_generar_imprimir = QPushButton("🖨️ Generar e Imprimir Bloque Completo")
        self.btn_generar_imprimir.setCursor(Qt.PointingHandCursor)
        self.btn_generar_imprimir.setStyleSheet(
            "background-color: #DC2626; color: #FFFFFF; border: 1px solid #F87171; border-radius: 6px; padding: 8px 18px; font-weight: 900; font-size: 13px;"
        )
        self.btn_generar_imprimir.clicked.connect(lambda: self._ejecutar_emision(imprimir=True))
        actions_row.addWidget(self.btn_generar_imprimir)

        cola_lay.addLayout(actions_row)
        left_lay.addWidget(cola_card, 1)

        # Panel derecho: Tipografía, Plantilla Editable + Vista previa fiel del papel térmico 80mm
        preview_card = QFrame()
        preview_card.setMinimumWidth(365)
        preview_card.setMaximumWidth(455)
        preview_card.setStyleSheet(
            "QFrame { background-color: #141414; border: 1px solid #27272A; border-radius: 10px; }"
        )
        prev_lay = QVBoxLayout(preview_card)
        prev_lay.setContentsMargins(12, 10, 12, 10)
        prev_lay.setSpacing(6)

        pv_hdr = QHBoxLayout()
        lbl_pv_title = QLabel("🧾 Diseño y Vista Previa del Ticket (80mm)")
        lbl_pv_title.setStyleSheet("color: #FFFFFF; font-weight: 800; font-size: 13px; border: none;")
        pv_hdr.addWidget(lbl_pv_title)
        pv_hdr.addStretch()

        self.btn_reset_estilo = QPushButton("↺ Modelo")
        self.btn_reset_estilo.setToolTip("Restaurar al estilo recomendado (Arial 11 pt Negrita, COMANDA al costado, margen 2 mm)")
        self.btn_reset_estilo.setCursor(Qt.PointingHandCursor)
        self.btn_reset_estilo.setStyleSheet(
            "background-color: #27272A; color: #E4E4E7; border: 1px solid #3F3F46; border-radius: 5px; padding: 3px 8px; font-size: 11px; font-weight: 700;"
        )
        self.btn_reset_estilo.clicked.connect(self._restaurar_estilo_modelo)
        pv_hdr.addWidget(self.btn_reset_estilo)
        prev_lay.addLayout(pv_hdr)

        # Barra de configuración de Fuente, Tamaño, Negrita, Alineación COMANDA y Espacio arriba
        font_box = QFrame()
        font_box.setStyleSheet(
            "QFrame { background-color: #18181B; border: 1px solid #27272A; border-radius: 7px; }"
        )
        font_lay = QVBoxLayout(font_box)
        font_lay.setContentsMargins(8, 6, 8, 6)
        font_lay.setSpacing(5)

        font_r1 = QHBoxLayout()
        font_r1.setSpacing(6)
        font_r1.addWidget(self._muted_lbl("Fuente:"))
        self.cmb_font_family = QComboBox()
        for f_name in FUENTES_TICKET_DISPONIBLES:
            self.cmb_font_family.addItem(f_name, f_name)
        self.cmb_font_family.currentIndexChanged.connect(self._on_font_config_changed)
        font_r1.addWidget(self.cmb_font_family, 1)

        font_r1.addWidget(self._muted_lbl("Tamaño:"))
        self.spn_font_size = QSpinBox()
        self.spn_font_size.setRange(7, 18)
        self.spn_font_size.setValue(DEFAULT_FONT_SIZE)
        self.spn_font_size.setSuffix(" pt")
        self.spn_font_size.setFixedWidth(74)
        self.spn_font_size.valueChanged.connect(self._on_font_config_changed)
        font_r1.addWidget(self.spn_font_size)

        self.chk_font_bold = QCheckBox("Negrita")
        self.chk_font_bold.setChecked(DEFAULT_FONT_BOLD)
        self.chk_font_bold.setStyleSheet("color: #FFFFFF; font-weight: 800; font-size: 12px;")
        self.chk_font_bold.toggled.connect(self._on_font_config_changed)
        font_r1.addWidget(self.chk_font_bold)
        font_lay.addLayout(font_r1)

        font_r2 = QHBoxLayout()
        font_r2.setSpacing(6)
        font_r2.addWidget(self._muted_lbl("COMANDA:"))
        self.cmb_title_align = QComboBox()
        self.cmb_title_align.addItem("Al costado (Izquierda — sello)", "LEFT")
        self.cmb_title_align.addItem("Centrado", "CENTER")
        self.cmb_title_align.addItem("Derecha", "RIGHT")
        self.cmb_title_align.currentIndexChanged.connect(self._on_font_config_changed)
        font_r2.addWidget(self.cmb_title_align, 1)

        font_r2.addWidget(self._muted_lbl("Arriba:"))
        self.spn_margin_top = QDoubleSpinBox()
        self.spn_margin_top.setRange(0.0, 15.0)
        self.spn_margin_top.setSingleStep(0.5)
        self.spn_margin_top.setDecimals(1)
        self.spn_margin_top.setValue(DEFAULT_MARGIN_TOP_MM)
        self.spn_margin_top.setSuffix(" mm")
        self.spn_margin_top.setFixedWidth(82)
        self.spn_margin_top.setToolTip("Espacio en blanco superior sobre COMANDA")
        self.spn_margin_top.valueChanged.connect(self._on_font_config_changed)
        font_r2.addWidget(self.spn_margin_top)
        font_lay.addLayout(font_r2)
        prev_lay.addWidget(font_box)

        # Sección colapsable para editar directamente las líneas y espacios del ticket
        self.btn_toggle_editor = QPushButton("✏️ Editar Texto y Espacios del Ticket (Ocultar)")
        self.btn_toggle_editor.setCheckable(True)
        self.btn_toggle_editor.setChecked(True)
        self.btn_toggle_editor.setCursor(Qt.PointingHandCursor)
        self.btn_toggle_editor.setStyleSheet(
            "QPushButton { background-color: #1F2937; color: #F9FAFB; border: 1px solid #374151; "
            "border-radius: 6px; padding: 4px 8px; font-size: 11px; font-weight: 700; text-align: left; } "
            "QPushButton:checked { border-color: #DC2626; }"
        )
        self.btn_toggle_editor.toggled.connect(self._on_toggle_editor_plantilla)
        prev_lay.addWidget(self.btn_toggle_editor)

        self.editor_frame = QFrame()
        self.editor_frame.setStyleSheet(
            "QFrame { background-color: #18181B; border: 1px solid #27272A; border-radius: 7px; }"
        )
        ed_lay = QVBoxLayout(self.editor_frame)
        ed_lay.setContentsMargins(6, 6, 6, 6)
        ed_lay.setSpacing(4)

        lbl_vars = QLabel("Variables: {CODIGO}  {POLICIA}  {ATIENDE}  {FECHA}  {VALIDO_HASTA}  {SEPARADOR}")
        lbl_vars.setWordWrap(True)
        lbl_vars.setStyleSheet("color: #9CA3AF; font-size: 10px; border: none;")
        ed_lay.addWidget(lbl_vars)

        self.txt_plantilla = QPlainTextEdit(DEFAULT_TICKET_TEMPLATE)
        self.txt_plantilla.setMaximumHeight(112)
        self.txt_plantilla.setMinimumHeight(88)
        self.txt_plantilla.setFont(QFont("Consolas", 9))
        self.txt_plantilla.setStyleSheet(
            "QPlainTextEdit { background-color: #09090B; color: #F8FAFC; border: 1px solid #3F3F46; border-radius: 5px; padding: 4px; }"
        )
        self.txt_plantilla.textChanged.connect(self._on_font_config_changed)
        ed_lay.addWidget(self.txt_plantilla)
        prev_lay.addWidget(self.editor_frame)

        paper_scroll = QScrollArea()
        paper_scroll.setWidgetResizable(True)
        paper_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        paper_scroll.setStyleSheet(
            "QScrollArea { background-color: #09090B; border: 1px solid #27272A; border-radius: 6px; }"
        )
        paper_container = QWidget()
        paper_container.setStyleSheet("background-color: #09090B;")
        paper_wrap = QHBoxLayout(paper_container)
        paper_wrap.setContentsMargins(10, 10, 10, 10)
        paper_wrap.setAlignment(Qt.AlignHCenter | Qt.AlignTop)

        self.lbl_preview_paper = TicketPreviewWidget()
        paper_wrap.addWidget(self.lbl_preview_paper)
        paper_scroll.setWidget(paper_container)
        prev_lay.addWidget(paper_scroll, 1)

        lbl_cut_hint = QLabel(
            "✂️ Vista real en negro sólido: lo que ves en este ticket blanco es el formato exacto, márgenes y letra que imprimirá cada vale individual."
        )
        lbl_cut_hint.setWordWrap(True)
        lbl_cut_hint.setStyleSheet("color: #A1A1AA; font-size: 11px; border: none;")
        prev_lay.addWidget(lbl_cut_hint)

        splitter.addWidget(left_widget)
        splitter.addWidget(preview_card)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        lay.addWidget(splitter)

    def _build_tab_historial(self):
        lay = QVBoxLayout(self.tab_historial)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        filt_row = QHBoxLayout()
        filt_row.setSpacing(8)
        self.txt_hist_buscar = QLineEdit()
        self.txt_hist_buscar.setPlaceholderText("🔎 Buscar por código BLP-000001, apellido, lote o usuario...")
        self.txt_hist_buscar.textChanged.connect(self._cargar_historial)
        filt_row.addWidget(self.txt_hist_buscar, 1)

        self.cmb_hist_estado = QComboBox()
        self.cmb_hist_estado.addItem("Todos los estados", "TODOS")
        self.cmb_hist_estado.addItem("Solo EMITIDOS", "EMITIDO")
        self.cmb_hist_estado.addItem("Solo ANULADOS", "ANULADO")
        self.cmb_hist_estado.currentIndexChanged.connect(self._cargar_historial)
        filt_row.addWidget(self.cmb_hist_estado)

        self.btn_reimprimir = QPushButton("🖨️ Reimprimir Seleccionados")
        self.btn_reimprimir.setCursor(Qt.PointingHandCursor)
        self.btn_reimprimir.setStyleSheet(
            "background-color: #2563EB; color: #FFFFFF; border-radius: 6px; padding: 6px 12px; font-weight: 800;"
        )
        self.btn_reimprimir.clicked.connect(self._reimprimir_seleccionados)
        filt_row.addWidget(self.btn_reimprimir)

        self.btn_anular = QPushButton("⛔ Anular Seleccionados")
        self.btn_anular.setCursor(Qt.PointingHandCursor)
        self.btn_anular.setStyleSheet(
            "background-color: #991B1B; color: #FFFFFF; border-radius: 6px; padding: 6px 12px; font-weight: 800;"
        )
        self.btn_anular.clicked.connect(self._anular_seleccionados)
        filt_row.addWidget(self.btn_anular)
        lay.addLayout(filt_row)

        self.tbl_historial = QTableWidget(0, 9)
        self.tbl_historial.setHorizontalHeaderLabels([
            "Código BLP-", "Lote", "Policia Impreso", "Cód. Pol",
            "Emisión", "Válido Hasta", "Atiende", "Calendario", "Estado"
        ])
        self.tbl_historial.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_historial.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl_historial.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tbl_historial.verticalHeader().setVisible(False)
        for col in (0, 3, 4, 5, 6, 7, 8):
            self.tbl_historial.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeToContents)
        self.tbl_historial.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tbl_historial.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        lay.addWidget(self.tbl_historial, 1)

    def _build_tab_cobranzas(self):
        lay = QHBoxLayout(self.tab_cobranzas)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(12)

        splitter = QSplitter(Qt.Horizontal)

        # Panel izquierdo: Filtro por fecha, acciones rápidas y tabla de deudores activos (solo Tickets/Tapers)
        left_widget = QWidget()
        left_lay = QVBoxLayout(left_widget)
        left_lay.setContentsMargins(0, 0, 4, 0)
        left_lay.setSpacing(10)

        filt_card = QFrame()
        filt_card.setStyleSheet(
            "QFrame { background-color: #141414; border: 1px solid #27272A; border-radius: 8px; }"
        )
        filt_lay = QVBoxLayout(filt_card)
        filt_lay.setContentsMargins(10, 8, 10, 8)
        filt_lay.setSpacing(8)

        row1 = QHBoxLayout()
        row1.setSpacing(8)
        row1.addWidget(self._muted_lbl("Filtro:"))
        self.cmb_cob_modo = QComboBox()
        self.cmb_cob_modo.addItem("📅 Por Fecha Específica", "FECHA")
        self.cmb_cob_modo.addItem("📆 Todas las Fechas Pendientes", "TODAS")
        self.cmb_cob_modo.currentIndexChanged.connect(self._on_cob_modo_changed)
        row1.addWidget(self.cmb_cob_modo)

        row1.addWidget(self._muted_lbl("Fecha:"))
        self.dt_cob_fecha = QDateEdit(QDate.currentDate())
        self.dt_cob_fecha.setCalendarPopup(True)
        self.dt_cob_fecha.setDisplayFormat("dd/MM/yyyy")
        self.dt_cob_fecha.dateChanged.connect(self._cargar_cobranzas_deudores)
        row1.addWidget(self.dt_cob_fecha)

        self.txt_cob_buscar = QLineEdit()
        self.txt_cob_buscar.setPlaceholderText("🔎 Filtrar por nombre, apellido o código...")
        self.txt_cob_buscar.textChanged.connect(self._cargar_cobranzas_deudores)
        row1.addWidget(self.txt_cob_buscar, 1)
        filt_lay.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.btn_cob_refrescar = QPushButton("🔄 Refrescar")
        self.btn_cob_refrescar.setToolTip("Actualiza la lista para quitar automáticamente a quienes acaban de pagar")
        self.btn_cob_refrescar.setCursor(Qt.PointingHandCursor)
        self.btn_cob_refrescar.setStyleSheet(
            "background-color: #1F2937; color: #F9FAFB; border: 1px solid #374151; "
            "border-radius: 6px; padding: 6px 12px; font-weight: 800;"
        )
        self.btn_cob_refrescar.clicked.connect(self._on_refrescar_cobranzas_clicked)
        row2.addWidget(self.btn_cob_refrescar)

        self.btn_cob_historial = QPushButton("📜 Personas que Deben / Historial")
        self.btn_cob_historial.setToolTip("Ver quiénes deben actualmente y el historial permanente (se actualiza al pagar)")
        self.btn_cob_historial.setCursor(Qt.PointingHandCursor)
        self.btn_cob_historial.setStyleSheet(
            "background-color: #27272A; color: #FDE68A; border: 1px solid #F59E0B; "
            "border-radius: 6px; padding: 6px 12px; font-weight: 800;"
        )
        self.btn_cob_historial.clicked.connect(self._abrir_cobranzas_historial)
        row2.addWidget(self.btn_cob_historial)

        self.btn_cob_cobrar = QPushButton("🎫 Registrar Pago (Tickets/Tapers)")
        self.btn_cob_cobrar.setToolTip("Cobrar deuda usando únicamente tickets y/o tapers (no afecta dinero entregado)")
        self.btn_cob_cobrar.setCursor(Qt.PointingHandCursor)
        self.btn_cob_cobrar.setStyleSheet(
            "background-color: #065F46; color: #FFFFFF; border: 1px solid #10B981; "
            "border-radius: 6px; padding: 6px 12px; font-weight: 800;"
        )
        self.btn_cob_cobrar.clicked.connect(self._cobrar_desde_impresion)
        row2.addWidget(self.btn_cob_cobrar)
        row2.addStretch()
        filt_lay.addLayout(row2)
        left_lay.addWidget(filt_card)

        lbl_info_cob = QLabel(
            "ℹ️ Imprime únicamente a los efectivos con deuda activa de Tickets y/o Tapers. "
            "Al pagar se descuentan de inmediato y NO afectan el dinero entregado en caja."
        )
        lbl_info_cob.setWordWrap(True)
        lbl_info_cob.setStyleSheet(
            "background-color: #18181B; color: #A7F3D0; border: 1px solid #065F46; "
            "border-radius: 6px; padding: 6px 10px; font-size: 11px; font-weight: 700;"
        )
        left_lay.addWidget(lbl_info_cob)

        self.tbl_cob_deudores = QTableWidget(0, 5)
        self.tbl_cob_deudores.setHorizontalHeaderLabels([
            "Fecha", "Código", "Policía (Deudor)", "Tickets Debe", "Tapers Debe"
        ])
        self.tbl_cob_deudores.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_cob_deudores.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl_cob_deudores.setAlternatingRowColors(True)
        self.tbl_cob_deudores.verticalHeader().setVisible(False)
        self.tbl_cob_deudores.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tbl_cob_deudores.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tbl_cob_deudores.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.tbl_cob_deudores.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tbl_cob_deudores.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        left_lay.addWidget(self.tbl_cob_deudores, 1)

        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(10)
        self.lbl_cob_resumen = QLabel("0 deudor(es) activo(s) — 0 tk · 0 tap pendiente(s)")
        self.lbl_cob_resumen.setStyleSheet("color: #FDE047; font-size: 12px; font-weight: 800;")
        bottom_row.addWidget(self.lbl_cob_resumen, 1)

        self.btn_cob_imprimir = QPushButton("🖨️ Imprimir Lista de Deudores (80mm)")
        self.btn_cob_imprimir.setCursor(Qt.PointingHandCursor)
        self.btn_cob_imprimir.setStyleSheet(
            "background-color: #DC2626; color: #FFFFFF; border-radius: 6px; padding: 8px 16px; font-weight: 900; font-size: 13px;"
        )
        self.btn_cob_imprimir.clicked.connect(self._imprimir_cobranzas_pendientes)
        bottom_row.addWidget(self.btn_cob_imprimir)
        left_lay.addLayout(bottom_row)

        # Panel derecho: Configuración visual de Cobranzas 80mm + Vista Previa en tiempo real
        preview_card = QFrame()
        preview_card.setStyleSheet(
            "QFrame { background-color: #141414; border: 1px solid #27272A; border-radius: 8px; }"
        )
        prev_lay = QVBoxLayout(preview_card)
        prev_lay.setContentsMargins(12, 10, 12, 10)
        prev_lay.setSpacing(8)

        prev_hdr = QHBoxLayout()
        lbl_p_title = QLabel("👁️ Vista Previa Cobranzas 80mm")
        lbl_p_title.setStyleSheet("color: #FFFFFF; font-size: 13px; font-weight: 800; border: none;")
        prev_hdr.addWidget(lbl_p_title, 1)

        self.btn_cob_reset_estilo = QPushButton("↺ Restablecer")
        self.btn_cob_reset_estilo.setToolTip("Restaurar fuente, margen y plantilla por defecto de Cobranzas")
        self.btn_cob_reset_estilo.setCursor(Qt.PointingHandCursor)
        self.btn_cob_reset_estilo.setStyleSheet(
            "background-color: #27272A; color: #E4E4E7; border: 1px solid #3F3F46; border-radius: 5px; padding: 3px 8px; font-size: 11px; font-weight: 700;"
        )
        self.btn_cob_reset_estilo.clicked.connect(self._restaurar_estilo_cobranza)
        prev_hdr.addWidget(self.btn_cob_reset_estilo)
        prev_lay.addLayout(prev_hdr)

        cfg_box = QFrame()
        cfg_box.setStyleSheet(
            "QFrame { background-color: #18181B; border: 1px solid #27272A; border-radius: 7px; }"
        )
        cfg_box_lay = QVBoxLayout(cfg_box)
        cfg_box_lay.setContentsMargins(8, 6, 8, 6)
        cfg_box_lay.setSpacing(5)

        r1 = QHBoxLayout()
        r1.setSpacing(6)
        r1.addWidget(self._muted_lbl("Fuente:"))
        self.cmb_cob_font_family = QComboBox()
        for f_name in FUENTES_TICKET_DISPONIBLES:
            self.cmb_cob_font_family.addItem(f_name, f_name)
        self.cmb_cob_font_family.currentIndexChanged.connect(self._on_cobranza_cfg_changed)
        r1.addWidget(self.cmb_cob_font_family, 1)

        r1.addWidget(self._muted_lbl("Tamaño:"))
        self.spn_cob_font_size = QSpinBox()
        self.spn_cob_font_size.setRange(7, 18)
        self.spn_cob_font_size.setValue(DEFAULT_COBRANZA_FONT_SIZE)
        self.spn_cob_font_size.setSuffix(" pt")
        self.spn_cob_font_size.setFixedWidth(74)
        self.spn_cob_font_size.valueChanged.connect(self._on_cobranza_cfg_changed)
        r1.addWidget(self.spn_cob_font_size)

        self.chk_cob_font_bold = QCheckBox("Negrita")
        self.chk_cob_font_bold.setChecked(DEFAULT_COBRANZA_FONT_BOLD)
        self.chk_cob_font_bold.setStyleSheet("color: #FFFFFF; font-weight: 800; font-size: 12px;")
        self.chk_cob_font_bold.toggled.connect(self._on_cobranza_cfg_changed)
        r1.addWidget(self.chk_cob_font_bold)
        cfg_box_lay.addLayout(r1)

        r2 = QHBoxLayout()
        r2.setSpacing(6)
        r2.addWidget(self._muted_lbl("Título:"))
        self.cmb_cob_title_align = QComboBox()
        self.cmb_cob_title_align.addItem("Izquierda", "LEFT")
        self.cmb_cob_title_align.addItem("Centrado", "CENTER")
        self.cmb_cob_title_align.addItem("Derecha", "RIGHT")
        self.cmb_cob_title_align.currentIndexChanged.connect(self._on_cobranza_cfg_changed)
        r2.addWidget(self.cmb_cob_title_align, 1)

        r2.addWidget(self._muted_lbl("Arriba:"))
        self.spn_cob_margin_top = QDoubleSpinBox()
        self.spn_cob_margin_top.setRange(0.0, 15.0)
        self.spn_cob_margin_top.setSingleStep(0.5)
        self.spn_cob_margin_top.setDecimals(1)
        self.spn_cob_margin_top.setValue(DEFAULT_COBRANZA_MARGIN_TOP_MM)
        self.spn_cob_margin_top.setSuffix(" mm")
        self.spn_cob_margin_top.setFixedWidth(82)
        self.spn_cob_margin_top.valueChanged.connect(self._on_cobranza_cfg_changed)
        r2.addWidget(self.spn_cob_margin_top)
        cfg_box_lay.addLayout(r2)

        r3 = QHBoxLayout()
        r3.setSpacing(8)
        self.chk_cob_mostrar_tapers = QCheckBox("Incluir tapers")
        self.chk_cob_mostrar_tapers.setChecked(True)
        self.chk_cob_mostrar_tapers.setStyleSheet("color: #E4E4E7; font-size: 11px; font-weight: 700;")
        self.chk_cob_mostrar_tapers.toggled.connect(self._on_cobranza_cfg_changed)
        r3.addWidget(self.chk_cob_mostrar_tapers)

        self.chk_cob_mostrar_fecha_item = QCheckBox("Fecha por fila")
        self.chk_cob_mostrar_fecha_item.setChecked(True)
        self.chk_cob_mostrar_fecha_item.setStyleSheet("color: #E4E4E7; font-size: 11px; font-weight: 700;")
        self.chk_cob_mostrar_fecha_item.toggled.connect(self._on_cobranza_cfg_changed)
        r3.addWidget(self.chk_cob_mostrar_fecha_item)

        self.chk_cob_mostrar_codigo = QCheckBox("Código PNP")
        self.chk_cob_mostrar_codigo.setChecked(False)
        self.chk_cob_mostrar_codigo.setStyleSheet("color: #E4E4E7; font-size: 11px; font-weight: 700;")
        self.chk_cob_mostrar_codigo.toggled.connect(self._on_cobranza_cfg_changed)
        r3.addWidget(self.chk_cob_mostrar_codigo)
        r3.addStretch()
        cfg_box_lay.addLayout(r3)
        prev_lay.addWidget(cfg_box)

        self.btn_cob_toggle_editor = QPushButton("✏️ Editar Plantilla de Cobranzas (Ocultar)")
        self.btn_cob_toggle_editor.setCheckable(True)
        self.btn_cob_toggle_editor.setChecked(True)
        self.btn_cob_toggle_editor.setCursor(Qt.PointingHandCursor)
        self.btn_cob_toggle_editor.setStyleSheet(
            "QPushButton { background-color: #1F2937; color: #F9FAFB; border: 1px solid #374151; "
            "border-radius: 6px; padding: 4px 8px; font-size: 11px; font-weight: 700; text-align: left; } "
            "QPushButton:checked { border-color: #DC2626; }"
        )
        self.btn_cob_toggle_editor.toggled.connect(self._on_cob_toggle_editor_plantilla)
        prev_lay.addWidget(self.btn_cob_toggle_editor)

        self.cob_editor_frame = QFrame()
        self.cob_editor_frame.setStyleSheet(
            "QFrame { background-color: #18181B; border: 1px solid #27272A; border-radius: 7px; }"
        )
        ced_lay = QVBoxLayout(self.cob_editor_frame)
        ced_lay.setContentsMargins(6, 6, 6, 6)
        ced_lay.setSpacing(4)

        lbl_cvars = QLabel(
            "Variables: {SEDE}  {FILTRO_FECHA}  {FECHA_EMISION}  {LISTA_DEUDORES}  "
            "{TOTAL_DEUDORES}  {TOTAL_TICKETS}  {TOTAL_TAPERS}  {SEPARADOR}"
        )
        lbl_cvars.setWordWrap(True)
        lbl_cvars.setStyleSheet("color: #9CA3AF; font-size: 10px; border: none;")
        ced_lay.addWidget(lbl_cvars)

        self.txt_cob_plantilla = QPlainTextEdit(DEFAULT_COBRANZA_TEMPLATE)
        self.txt_cob_plantilla.setMaximumHeight(112)
        self.txt_cob_plantilla.setMinimumHeight(88)
        self.txt_cob_plantilla.setFont(QFont("Consolas", 9))
        self.txt_cob_plantilla.setStyleSheet(
            "QPlainTextEdit { background-color: #09090B; color: #F8FAFC; border: 1px solid #3F3F46; border-radius: 5px; padding: 4px; }"
        )
        self.txt_cob_plantilla.textChanged.connect(self._on_cobranza_cfg_changed)
        ced_lay.addWidget(self.txt_cob_plantilla)
        prev_lay.addWidget(self.cob_editor_frame)

        cob_scroll = QScrollArea()
        cob_scroll.setWidgetResizable(True)
        cob_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        cob_scroll.setStyleSheet(
            "QScrollArea { background-color: #09090B; border: 1px solid #27272A; border-radius: 6px; }"
        )
        cob_container = QWidget()
        cob_container.setStyleSheet("background-color: #09090B;")
        cob_wrap = QHBoxLayout(cob_container)
        cob_wrap.setContentsMargins(10, 10, 10, 10)
        cob_wrap.setAlignment(Qt.AlignHCenter | Qt.AlignTop)

        self.lbl_cob_preview_paper = TicketPreviewWidget()
        cob_wrap.addWidget(self.lbl_cob_preview_paper)
        cob_scroll.setWidget(cob_container)
        prev_lay.addWidget(cob_scroll, 1)

        splitter.addWidget(left_widget)
        splitter.addWidget(preview_card)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        lay.addWidget(splitter)

    @staticmethod
    def _muted_lbl(txt: str) -> QLabel:
        l = QLabel(txt)
        l.setStyleSheet("color: #A1A1AA; font-weight: 700; font-size: 12px; border: none;")
        return l

    def _cargar_configuracion_impresora(self):
        self._bloqueando_cfg_signals = True
        try:
            atiende_saved = self.config_repo.get_valor(CFG_VALE_ATIENDE, "CAJA 1")
            if atiende_saved:
                self.txt_atiende.setText(atiende_saved)
            solo_ap = self.config_repo.get_valor(CFG_VALE_SOLO_APELLIDOS, "1")
            self.chk_solo_apellidos.setChecked(solo_ap != "0")

            font_saved = self.config_repo.get_valor(CFG_TICKET_FONT_FAMILY, DEFAULT_FONT_FAMILY)
            idx_f = self.cmb_font_family.findData(font_saved)
            if idx_f < 0 and font_saved:
                self.cmb_font_family.addItem(font_saved, font_saved)
                idx_f = self.cmb_font_family.findData(font_saved)
            self.cmb_font_family.setCurrentIndex(max(0, idx_f))

            try:
                sz_saved = int(float(self.config_repo.get_valor(CFG_TICKET_FONT_SIZE, str(DEFAULT_FONT_SIZE)) or DEFAULT_FONT_SIZE))
            except (ValueError, TypeError):
                sz_saved = DEFAULT_FONT_SIZE
            self.spn_font_size.setValue(max(7, min(18, sz_saved)))

            bold_saved = self.config_repo.get_valor(CFG_TICKET_FONT_BOLD, "1" if DEFAULT_FONT_BOLD else "0")
            self.chk_font_bold.setChecked(bold_saved != "0")

            align_saved = self.config_repo.get_valor(CFG_TICKET_TITLE_ALIGN, DEFAULT_TITLE_ALIGN)
            idx_a = self.cmb_title_align.findData(align_saved)
            self.cmb_title_align.setCurrentIndex(max(0, idx_a))

            try:
                mt_saved = float(self.config_repo.get_valor(CFG_TICKET_MARGIN_TOP_MM, str(DEFAULT_MARGIN_TOP_MM)) or DEFAULT_MARGIN_TOP_MM)
            except (ValueError, TypeError):
                mt_saved = DEFAULT_MARGIN_TOP_MM
            self.spn_margin_top.setValue(max(0.0, min(15.0, mt_saved)))

            tpl_saved = self.config_repo.get_valor(CFG_TICKET_TEMPLATE, "")
            self.txt_plantilla.setPlainText(tpl_saved if tpl_saved.strip() else DEFAULT_TICKET_TEMPLATE)

            cob_font = self.config_repo.get_valor(CFG_COBRANZA_FONT_FAMILY, DEFAULT_COBRANZA_FONT_FAMILY)
            idx_cf = self.cmb_cob_font_family.findData(cob_font)
            if idx_cf < 0 and cob_font:
                self.cmb_cob_font_family.addItem(cob_font, cob_font)
                idx_cf = self.cmb_cob_font_family.findData(cob_font)
            self.cmb_cob_font_family.setCurrentIndex(max(0, idx_cf))

            try:
                csz_saved = int(float(self.config_repo.get_valor(CFG_COBRANZA_FONT_SIZE, str(DEFAULT_COBRANZA_FONT_SIZE)) or DEFAULT_COBRANZA_FONT_SIZE))
            except (ValueError, TypeError):
                csz_saved = DEFAULT_COBRANZA_FONT_SIZE
            self.spn_cob_font_size.setValue(max(7, min(18, csz_saved)))

            cbold_saved = self.config_repo.get_valor(CFG_COBRANZA_FONT_BOLD, "1" if DEFAULT_COBRANZA_FONT_BOLD else "0")
            self.chk_cob_font_bold.setChecked(cbold_saved != "0")

            calign_saved = self.config_repo.get_valor(CFG_COBRANZA_TITLE_ALIGN, DEFAULT_COBRANZA_TITLE_ALIGN)
            idx_ca = self.cmb_cob_title_align.findData(calign_saved)
            self.cmb_cob_title_align.setCurrentIndex(max(0, idx_ca))

            try:
                cmt_saved = float(self.config_repo.get_valor(CFG_COBRANZA_MARGIN_TOP_MM, str(DEFAULT_COBRANZA_MARGIN_TOP_MM)) or DEFAULT_COBRANZA_MARGIN_TOP_MM)
            except (ValueError, TypeError):
                cmt_saved = DEFAULT_COBRANZA_MARGIN_TOP_MM
            self.spn_cob_margin_top.setValue(max(0.0, min(15.0, cmt_saved)))

            self.chk_cob_mostrar_tapers.setChecked(self.config_repo.get_valor(CFG_COBRANZA_MOSTRAR_TAPERS, "1") != "0")
            self.chk_cob_mostrar_fecha_item.setChecked(self.config_repo.get_valor(CFG_COBRANZA_MOSTRAR_FECHA, "1") != "0")
            self.chk_cob_mostrar_codigo.setChecked(self.config_repo.get_valor(CFG_COBRANZA_MOSTRAR_CODIGO, "0") == "1")

            ctpl_saved = self.config_repo.get_valor(CFG_COBRANZA_TEMPLATE, "")
            self.txt_cob_plantilla.setPlainText(ctpl_saved if ctpl_saved.strip() else DEFAULT_COBRANZA_TEMPLATE)
        finally:
            self._bloqueando_cfg_signals = False

        self._refrescar_impresoras(guardar=False)

    def _refrescar_impresoras(self, guardar: bool = False):
        self._bloqueando_cfg_signals = True
        try:
            preferida = self.config_repo.get_valor(CFG_PRINTER_NAME, "AUTO") or "AUTO"
            self.cmb_printer.clear()
            self.cmb_printer.addItem("⚡ [AUTO] Detectar Xprinter / Impresora instalada", "AUTO")
            encontradas = self.printer_service.listar_impresoras()
            for p in encontradas:
                etiqueta = p["name"]
                if p.get("is_thermal"):
                    etiqueta = f"🖨️ {etiqueta} (Térmica 80mm)"
                elif not p.get("is_virtual"):
                    etiqueta = f"🖨️ {etiqueta} (Instalada)"
                elif p.get("is_default"):
                    etiqueta = f"⭐ {etiqueta} (Predeterminada)"
                self.cmb_printer.addItem(etiqueta, p["name"])

            idx = self.cmb_printer.findData(preferida)
            if idx < 0 and preferida != "AUTO":
                self.cmb_printer.addItem(f"📌 {preferida} (Guardada)", preferida)
                idx = self.cmb_printer.findData(preferida)
            self.cmb_printer.setCurrentIndex(max(0, idx))
        finally:
            self._bloqueando_cfg_signals = False

        self._actualizar_estado_impresora()
        if guardar and not self._readonly_mode:
            self._guardar_config_impresora()

    def _actualizar_estado_impresora(self):
        pref = self.cmb_printer.currentData() or "AUTO"
        nombre, es_term, desc = self.printer_service.resolver_impresora(str(pref))
        self._resolved_printer_cache = nombre or ""
        self.lbl_printer_status.setText(desc)
        color = "#10B981" if es_term else ("#F59E0B" if nombre else "#EF4444")
        self.lbl_printer_status.setStyleSheet(f"color: {color}; font-size: 11px; font-weight: 700; border: none;")

    def _on_printer_config_changed(self):
        self._actualizar_estado_impresora()
        if not self._bloqueando_cfg_signals and not self._readonly_mode:
            self._guardar_config_impresora()

    def _guardar_config_impresora(self):
        user_login = self._current_user_login()
        try:
            self.config_repo.set_valor(CFG_PRINTER_NAME, str(self.cmb_printer.currentData() or "AUTO"), usuario=user_login)
        except Exception:
            pass

    def _on_toggle_editor_plantilla(self, checked: bool):
        self.editor_frame.setVisible(checked)
        self.btn_toggle_editor.setText(
            "✏️ Editar Texto y Espacios del Ticket (Ocultar)" if checked
            else "✏️ Editar Texto y Espacios del Ticket (Mostrar)"
        )

    def _on_font_config_changed(self):
        self._actualizar_preview()
        if not self._bloqueando_cfg_signals and not self._readonly_mode:
            user_login = self._current_user_login()
            try:
                self.config_repo.set_valor(CFG_TICKET_FONT_FAMILY, str(self.cmb_font_family.currentData() or DEFAULT_FONT_FAMILY), usuario=user_login)
                self.config_repo.set_valor(CFG_TICKET_FONT_SIZE, str(int(self.spn_font_size.value())), usuario=user_login)
                self.config_repo.set_valor(CFG_TICKET_FONT_BOLD, "1" if self.chk_font_bold.isChecked() else "0", usuario=user_login)
                self.config_repo.set_valor(CFG_TICKET_TITLE_ALIGN, str(self.cmb_title_align.currentData() or DEFAULT_TITLE_ALIGN), usuario=user_login)
                self.config_repo.set_valor(CFG_TICKET_MARGIN_TOP_MM, f"{float(self.spn_margin_top.value()):.1f}", usuario=user_login)
                self.config_repo.set_valor(CFG_TICKET_TEMPLATE, self.txt_plantilla.toPlainText(), usuario=user_login)
            except Exception:
                pass

    def _restaurar_estilo_modelo(self):
        self._bloqueando_cfg_signals = True
        try:
            idx = self.cmb_font_family.findData(DEFAULT_FONT_FAMILY)
            if idx >= 0:
                self.cmb_font_family.setCurrentIndex(idx)
            self.spn_font_size.setValue(DEFAULT_FONT_SIZE)
            self.chk_font_bold.setChecked(DEFAULT_FONT_BOLD)
            idx_a = self.cmb_title_align.findData(DEFAULT_TITLE_ALIGN)
            if idx_a >= 0:
                self.cmb_title_align.setCurrentIndex(idx_a)
            self.spn_margin_top.setValue(DEFAULT_MARGIN_TOP_MM)
            self.txt_plantilla.setPlainText(DEFAULT_TICKET_TEMPLATE)
        finally:
            self._bloqueando_cfg_signals = False
        self._on_font_config_changed()

    def _build_printer_config(self, resolve_spooled: bool = True) -> ThermalPrinterConfig:
        pref = str(self.cmb_printer.currentData() or "AUTO")
        if resolve_spooled:
            resolved, _, _ = self.printer_service.resolver_impresora(pref)
            self._resolved_printer_cache = resolved or ""
        else:
            resolved = self._resolved_printer_cache
        # Usar GDI en Windows (excepto colas literales Generic/Text Only) para respetar fuente, tamaño, negrita y negro sólido 1:1
        drv_mode = DRIVER_RAW_ESCPOS if _es_impresora_solo_texto(resolved or pref) else DRIVER_WINDOWS_GDI
        return ThermalPrinterConfig(
            printer_name=pref,
            driver_mode=drv_mode,
            width_chars=DEFAULT_PRINTER_WIDTH_CHARS,
            corte_individual=True,
            font_family=str(self.cmb_font_family.currentData() or DEFAULT_FONT_FAMILY),
            font_size=int(self.spn_font_size.value()),
            font_bold=self.chk_font_bold.isChecked(),
            title_align=str(self.cmb_title_align.currentData() or DEFAULT_TITLE_ALIGN),
            margin_top_mm=float(self.spn_margin_top.value()),
            template_text=self.txt_plantilla.toPlainText(),
        )

    def set_local(self, local_id: str):
        self.current_local = local_id or LOCAL_RESTAURANTE
        self.cargar_datos()

    def set_periodo(self, anio: int, mes: int):
        self.current_anio = anio
        self.current_mes = mes

    def refresh_data(self):
        self.cargar_datos()

    def cargar_datos(self):
        self._policias_activos = self.policia_service.get_all(solo_activos=True)
        self._filtrar_policias()
        self._cargar_resumen_y_correlativo()
        self._refrescar_tabla_cola()
        self._cargar_historial()
        self._cargar_cobranzas_deudores()
        self._actualizar_reloj_preview()

    def _on_refrescar_policias_clicked(self):
        self._policias_activos = self.policia_service.get_all(solo_activos=True)
        self._filtrar_policias()
        ToastManager.show_info(
            f"Lista actualizada desde Base de Datos PNP ({len(self._policias_activos)} efectivos activos).",
            self,
        )

    def _cargar_resumen_y_correlativo(self):
        hoy_iso = datetime.now().strftime("%Y-%m-%d")
        res = self.vale_impreso_service.get_resumen(fecha_hoy=hoy_iso, local_id=self.current_local)
        self._next_correlativo_cache = self.vale_impreso_service.repo.get_next_correlativo()
        self.lbl_badge_next.setText(f"Siguiente: {res['siguiente_codigo']}")
        self.lbl_badge_hoy.setText(f"Hoy: {res['emitidos_hoy']} vale(s)")
        self.lbl_badge_total.setText(f"Total emitidos: {res['total_emitidos']}")

    def _on_sin_nombre_toggled(self, checked: bool):
        self.txt_buscar_pol.setEnabled(not checked)
        self.btn_refrescar_pol.setEnabled(not checked)
        if checked:
            self.txt_buscar_pol.clear()
            self._policias_filtrados = []
            self.tbl_policias.setRowCount(0)
            self.tbl_policias.setVisible(False)
            self.lbl_pol_sugerencia.setText(
                "🪪 MODO SIN NOMBRE ACTIVO: El vale se imprimirá SIN línea 'Policia:' (en blanco), "
                "y quedará registrado en Ticket Policial y Calendario como 'SIN NOMBRE (VALES EN BLANCO)'."
            )
            self.lbl_pol_sugerencia.setStyleSheet("color: #FDE047; font-size: 11px; font-weight: 800; border: none;")
        else:
            self._filtrar_policias()
        self._actualizar_preview()

    def _filtrar_policias(self):
        if getattr(self, "chk_sin_nombre", None) is not None and self.chk_sin_nombre.isChecked():
            self._policias_filtrados = []
            self.tbl_policias.setRowCount(0)
            self.tbl_policias.setVisible(False)
            self.lbl_pol_sugerencia.setText(
                "🪪 MODO SIN NOMBRE ACTIVO: El vale se imprimirá SIN línea 'Policia:' (en blanco), "
                "y quedará registrado en Ticket Policial y Calendario como 'SIN NOMBRE (VALES EN BLANCO)'."
            )
            self.lbl_pol_sugerencia.setStyleSheet("color: #FDE047; font-size: 11px; font-weight: 800; border: none;")
            self._actualizar_preview()
            return

        q = (self.txt_buscar_pol.text() or "").strip().lower()
        if not q:
            self._policias_filtrados = []
            self.tbl_policias.setRowCount(0)
            self.tbl_policias.setVisible(False)
            self.lbl_pol_sugerencia.setText(
                "💡 Escribe al menos 3 caracteres del apellido del policía para ver sugerencias."
            )
            self.lbl_pol_sugerencia.setStyleSheet("color: #A1A1AA; font-size: 11px; font-weight: 600; border: none;")
            self._actualizar_preview()
            return

        if len(q) < MIN_CHARS_SUGERENCIA_PNP:
            self._policias_filtrados = []
            self.tbl_policias.setRowCount(0)
            self.tbl_policias.setVisible(False)
            self.lbl_pol_sugerencia.setText(
                f"✏️ Sigue escribiendo ({len(q)}/{MIN_CHARS_SUGERENCIA_PNP} caracteres mínimos para sugerir apellido)..."
            )
            self.lbl_pol_sugerencia.setStyleSheet("color: #F59E0B; font-size: 11px; font-weight: 700; border: none;")
            self._actualizar_preview()
            return

        filtrados = [
            p for p in self._policias_activos
            if q in (p.apellidos or "").lower()
            or q in (p.nombres or "").lower()
            or q in (p.codigo or "").lower()
            or q in (p.area or "").lower()
        ]
        # Priorizar coincidencia exacta al inicio del apellido, luego dentro del apellido
        filtrados.sort(
            key=lambda p: (
                not (p.apellidos or "").lower().startswith(q),
                q not in (p.apellidos or "").lower(),
                (p.apellidos or "").lower(),
                (p.nombres or "").lower(),
            )
        )
        self._policias_filtrados = filtrados
        self.tbl_policias.setVisible(True)
        self.tbl_policias.setRowCount(len(filtrados))
        for row, p in enumerate(filtrados):
            it_cod = QTableWidgetItem(p.codigo or "-")
            it_cod.setData(Qt.UserRole, p.id)
            it_ap = QTableWidgetItem((p.apellidos or "").upper())
            it_ap.setForeground(QColor("#FFFFFF"))
            it_ap.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            it_nom = QTableWidgetItem(p.nombres or "")
            it_area = QTableWidgetItem(p.area or "-")
            self.tbl_policias.setItem(row, 0, it_cod)
            self.tbl_policias.setItem(row, 1, it_ap)
            self.tbl_policias.setItem(row, 2, it_nom)
            self.tbl_policias.setItem(row, 3, it_area)

        if filtrados:
            self.tbl_policias.selectRow(0)
            top = filtrados[0]
            self.lbl_pol_sugerencia.setText(
                f"✅ Sugerencia: {(top.apellidos or '').upper()}, {top.nombres} ({top.codigo}) "
                "— presiona Enter o ➕ Agregar al Bloque"
            )
            self.lbl_pol_sugerencia.setStyleSheet("color: #34D399; font-size: 11px; font-weight: 700; border: none;")
        else:
            self.lbl_pol_sugerencia.setText(
                f"⚠️ No se encontró ningún policía activo con '{q.upper()}'. Usa 🔄 Refrescar si lo agregaste recién."
            )
            self.lbl_pol_sugerencia.setStyleSheet("color: #F87171; font-size: 11px; font-weight: 700; border: none;")
        self._actualizar_preview()

    def _on_policia_selection_changed(self):
        pol = self._policia_seleccionada()
        if pol and self.tbl_policias.isVisible():
            self.lbl_pol_sugerencia.setText(
                f"✅ Seleccionado: {(pol.apellidos or '').upper()}, {pol.nombres} ({pol.codigo}) "
                "— presiona Enter o ➕ Agregar al Bloque"
            )
            self.lbl_pol_sugerencia.setStyleSheet("color: #34D399; font-size: 11px; font-weight: 700; border: none;")
        self._actualizar_preview()

    def _policia_seleccionada(self) -> Optional[Policia]:
        if not self._policias_filtrados:
            return None
        row = self.tbl_policias.currentRow()
        if 0 <= row < len(self._policias_filtrados):
            return self._policias_filtrados[row]
        return self._policias_filtrados[0]

    def _on_datos_ticket_changed(self):
        self._actualizar_preview()
        if not self._readonly_mode:
            try:
                self.config_repo.set_valor(CFG_VALE_ATIENDE, (self.txt_atiende.text() or "CAJA 1").strip(), usuario=self._current_user_login())
            except Exception:
                pass

    def _on_solo_apellidos_toggled(self, checked: bool):
        for item in self._cola:
            if not item.sin_nombre:
                item.incluir_nombres = not checked
        self._refrescar_tabla_cola()
        self._actualizar_preview()
        if not self._readonly_mode:
            try:
                self.config_repo.set_valor(CFG_VALE_SOLO_APELLIDOS, "1" if checked else "0", usuario=self._current_user_login())
            except Exception:
                pass

    def _agregar_seleccionado_a_cola(self):
        if not self._check_write("Agregar vales a la cola"):
            return
        cant = max(1, int(self.spn_cant_pol.value()))

        if self.chk_sin_nombre.isChecked():
            existente = next((c for c in self._cola if c.sin_nombre or c.policia_id is None), None)
            if existente:
                existente.cantidad += cant
            else:
                self._cola.append(
                    ItemBloqueImpresion(
                        policia_id=None,
                        policia_codigo="—",
                        apellidos="",
                        nombres="",
                        area="",
                        cantidad=cant,
                        tickets_por_vale=1,
                        incluir_nombres=False,
                        sin_nombre=True,
                    )
                )
            self._refrescar_tabla_cola()
            self.spn_cant_pol.setValue(1)
            self._actualizar_preview()
            self.spn_cant_pol.setFocus()
            return

        pol = self._policia_seleccionada()
        if not pol or not pol.id:
            ToastManager.show_warning("Escribe al menos 3 letras del apellido y selecciona un policía, o marca 'Imprimir SIN NOMBRE'.")
            self.txt_buscar_pol.setFocus()
            return
        incluir_nom = not self.chk_solo_apellidos.isChecked()

        existente = next((c for c in self._cola if not c.sin_nombre and c.policia_id == pol.id), None)
        if existente:
            existente.cantidad += cant
            existente.incluir_nombres = incluir_nom
        else:
            self._cola.append(
                ItemBloqueImpresion(
                    policia_id=pol.id,
                    policia_codigo=pol.codigo or "-",
                    apellidos=pol.apellidos or "",
                    nombres=pol.nombres or "",
                    area=pol.area or "",
                    cantidad=cant,
                    tickets_por_vale=1,
                    incluir_nombres=incluir_nom,
                    sin_nombre=False,
                )
            )
        self._refrescar_tabla_cola()
        # Colapsar lista y restaurar '1' intangible listo para el siguiente efectivo
        self.txt_buscar_pol.clear()
        self.spn_cant_pol.setValue(1)
        self._actualizar_preview()
        self.txt_buscar_pol.setFocus()

    def _quitar_de_cola(self, idx: int):
        if 0 <= idx < len(self._cola):
            self._cola.pop(idx)
            self._refrescar_tabla_cola()
            self._actualizar_preview()

    def _limpiar_cola(self):
        self._cola.clear()
        self._refrescar_tabla_cola()
        self._actualizar_preview()

    def _refrescar_tabla_cola(self):
        self.tbl_cola.setRowCount(len(self._cola))
        corr = max(1, int(self._next_correlativo_cache or 1))
        total_vales = 0
        for row, item in enumerate(self._cola):
            ini = formatear_codigo_blp(corr)
            fin = formatear_codigo_blp(corr + item.cantidad - 1)
            rango = ini if item.cantidad == 1 else f"{ini} .. {fin}"
            corr += item.cantidad
            total_vales += item.cantidad

            self.tbl_cola.setItem(row, 0, QTableWidgetItem(item.policia_codigo or "—"))
            it_nom = QTableWidgetItem(item.nombre_en_cola)
            it_nom.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            if item.sin_nombre or item.policia_id is None:
                it_nom.setForeground(QColor("#FDE047"))
            self.tbl_cola.setItem(row, 1, it_nom)

            it_cant = QTableWidgetItem(str(item.cantidad))
            it_cant.setTextAlignment(Qt.AlignCenter)
            self.tbl_cola.setItem(row, 2, it_cant)

            it_rango = QTableWidgetItem(rango)
            it_rango.setForeground(QColor("#F87171"))
            self.tbl_cola.setItem(row, 3, it_rango)

            btn_del = QPushButton("✕")
            btn_del.setCursor(Qt.PointingHandCursor)
            btn_del.setFixedSize(28, 24)
            btn_del.setStyleSheet("background-color: #450A0A; color: #FCA5A5; border-radius: 4px; font-weight: 800;")
            btn_del.clicked.connect(lambda _c=False, r=row: self._quitar_de_cola(r))
            self.tbl_cola.setCellWidget(row, 4, btn_del)

        efectivos = len(self._cola)
        self.lbl_resumen_cola.setText(f"{total_vales} vale(s) en {efectivos} efectivo(s) — corte individual")

    def _actualizar_reloj_preview(self):
        ahora = datetime.now()
        suf = "p. m." if ahora.hour >= 12 else "a. m."
        hh_12 = ahora.hour % 12 or 12
        self.lbl_auto_fecha.setText(
            f"🕒 Emisión automática: {ahora.strftime('%d/%m/%Y')} {hh_12:02d}:{ahora.minute:02d} {suf}"
        )
        self._actualizar_preview()
        self._actualizar_cobranza_preview()

    def abrir_tab_cobranzas(self):
        if hasattr(self, "tabs") and hasattr(self, "tab_cobranzas"):
            self.tabs.setCurrentWidget(self.tab_cobranzas)
            self._cargar_cobranzas_deudores()

    def _on_cob_modo_changed(self):
        modo = str(self.cmb_cob_modo.currentData() or "FECHA")
        self.dt_cob_fecha.setEnabled(modo == "FECHA")
        self._cargar_cobranzas_deudores()

    def _on_cob_toggle_editor_plantilla(self, checked: bool):
        self.cob_editor_frame.setVisible(checked)
        self.btn_cob_toggle_editor.setText(
            "✏️ Editar Plantilla de Cobranzas (Ocultar)" if checked
            else "✏️ Editar Plantilla de Cobranzas (Mostrar)"
        )

    def _on_cobranza_cfg_changed(self):
        self._actualizar_cobranza_preview()
        if not self._bloqueando_cfg_signals and not self._readonly_mode:
            user_login = self._current_user_login()
            try:
                self.config_repo.set_valor(CFG_COBRANZA_FONT_FAMILY, str(self.cmb_cob_font_family.currentData() or DEFAULT_COBRANZA_FONT_FAMILY), usuario=user_login)
                self.config_repo.set_valor(CFG_COBRANZA_FONT_SIZE, str(int(self.spn_cob_font_size.value())), usuario=user_login)
                self.config_repo.set_valor(CFG_COBRANZA_FONT_BOLD, "1" if self.chk_cob_font_bold.isChecked() else "0", usuario=user_login)
                self.config_repo.set_valor(CFG_COBRANZA_TITLE_ALIGN, str(self.cmb_cob_title_align.currentData() or DEFAULT_COBRANZA_TITLE_ALIGN), usuario=user_login)
                self.config_repo.set_valor(CFG_COBRANZA_MARGIN_TOP_MM, f"{float(self.spn_cob_margin_top.value()):.1f}", usuario=user_login)
                self.config_repo.set_valor(CFG_COBRANZA_MOSTRAR_TAPERS, "1" if self.chk_cob_mostrar_tapers.isChecked() else "0", usuario=user_login)
                self.config_repo.set_valor(CFG_COBRANZA_MOSTRAR_FECHA, "1" if self.chk_cob_mostrar_fecha_item.isChecked() else "0", usuario=user_login)
                self.config_repo.set_valor(CFG_COBRANZA_MOSTRAR_CODIGO, "1" if self.chk_cob_mostrar_codigo.isChecked() else "0", usuario=user_login)
                self.config_repo.set_valor(CFG_COBRANZA_TEMPLATE, self.txt_cob_plantilla.toPlainText(), usuario=user_login)
            except Exception:
                pass

    def _restaurar_estilo_cobranza(self):
        self._bloqueando_cfg_signals = True
        try:
            idx = self.cmb_cob_font_family.findData(DEFAULT_COBRANZA_FONT_FAMILY)
            if idx >= 0:
                self.cmb_cob_font_family.setCurrentIndex(idx)
            self.spn_cob_font_size.setValue(DEFAULT_COBRANZA_FONT_SIZE)
            self.chk_cob_font_bold.setChecked(DEFAULT_COBRANZA_FONT_BOLD)
            idx_a = self.cmb_cob_title_align.findData(DEFAULT_COBRANZA_TITLE_ALIGN)
            if idx_a >= 0:
                self.cmb_cob_title_align.setCurrentIndex(idx_a)
            self.spn_cob_margin_top.setValue(DEFAULT_COBRANZA_MARGIN_TOP_MM)
            self.chk_cob_mostrar_tapers.setChecked(True)
            self.chk_cob_mostrar_fecha_item.setChecked(True)
            self.chk_cob_mostrar_codigo.setChecked(False)
            self.txt_cob_plantilla.setPlainText(DEFAULT_COBRANZA_TEMPLATE)
        finally:
            self._bloqueando_cfg_signals = False
        self._on_cobranza_cfg_changed()

    def _build_cobranza_printer_config(self, resolve_spooled: bool = True) -> ThermalPrinterConfig:
        pref = str(self.cmb_printer.currentData() or "AUTO")
        if resolve_spooled:
            resolved, _, _ = self.printer_service.resolver_impresora(pref)
            self._resolved_printer_cache = resolved or ""
        else:
            resolved = self._resolved_printer_cache
        drv_mode = DRIVER_RAW_ESCPOS if _es_impresora_solo_texto(resolved or pref) else DRIVER_WINDOWS_GDI
        return ThermalPrinterConfig(
            printer_name=pref,
            driver_mode=drv_mode,
            width_chars=DEFAULT_PRINTER_WIDTH_CHARS,
            corte_individual=True,
            font_family=str(self.cmb_cob_font_family.currentData() or DEFAULT_COBRANZA_FONT_FAMILY),
            font_size=int(self.spn_cob_font_size.value()),
            font_bold=self.chk_cob_font_bold.isChecked(),
            title_align=str(self.cmb_cob_title_align.currentData() or DEFAULT_COBRANZA_TITLE_ALIGN),
            margin_top_mm=float(self.spn_cob_margin_top.value()),
            template_text=self.txt_cob_plantilla.toPlainText(),
        )

    def _build_cobranza_print_data(self) -> CobranzaPrintData:
        ahora = datetime.now()
        return CobranzaPrintData(
            sede=LOCAL_NAMES.get(self.current_local, "LA PROVINCIAL RESTAURANTE"),
            filtro_fecha_label=self._cob_filtro_label,
            fecha_emision=ahora.strftime("%Y-%m-%d"),
            hora_emision=ahora.strftime("%H:%M"),
            items=list(self._cob_items_actuales),
            mostrar_fecha_fila=self.chk_cob_mostrar_fecha_item.isChecked(),
            mostrar_tapers=self.chk_cob_mostrar_tapers.isChecked(),
            mostrar_codigo=self.chk_cob_mostrar_codigo.isChecked(),
        )

    def _cargar_cobranzas_deudores(self):
        if not hasattr(self, "tbl_cob_deudores"):
            return
        modo = str(self.cmb_cob_modo.currentData() or "FECHA")
        if modo == "FECHA":
            f_iso = self.dt_cob_fecha.date().toString("yyyy-MM-dd")
            f_lbl = self.dt_cob_fecha.date().toString("dd/MM/yyyy")
            self._cob_filtro_label = f"Fecha: {f_lbl}"
            por_fecha = self.cuenta_service.get_deudas_pendientes_por_fecha(fecha_desde=f_iso, fecha_hasta=f_iso)
        else:
            self._cob_filtro_label = "Todas las fechas pendientes"
            por_fecha = self.cuenta_service.get_deudas_pendientes_por_fecha(fecha_desde=None, fecha_hasta=None)

        q = (self.txt_cob_buscar.text() or "").strip().lower()
        filas: List[Dict] = []
        for f_key in sorted(por_fecha.keys()):
            for d in por_fecha[f_key]:
                tk = max(0, int(d.get("tickets", 0) or 0))
                tap = max(0, int(d.get("tapers", 0) or 0))
                if tk <= 0 and tap <= 0:
                    continue
                nom = str(d.get("nombre") or "").strip()
                cod = str(d.get("codigo") or "").strip()
                if q and (q not in nom.lower() and q not in cod.lower() and q not in f_key.lower()):
                    continue
                filas.append({
                    "fecha": f_key,
                    "policia_id": d.get("policia_id"),
                    "codigo": cod,
                    "nombre": nom,
                    "tickets": tk,
                    "tapers": tap,
                })

        self._cob_items_actuales = filas
        self.tbl_cob_deudores.setRowCount(len(filas))
        tot_tk = 0
        tot_tap = 0
        pol_ids = set()
        for row, it in enumerate(filas):
            tot_tk += it["tickets"]
            tot_tap += it["tapers"]
            pol_ids.add(it["policia_id"] if it["policia_id"] is not None else it["nombre"])

            self.tbl_cob_deudores.setItem(row, 0, QTableWidgetItem(it["fecha"]))
            self.tbl_cob_deudores.setItem(row, 1, QTableWidgetItem(it["codigo"] or "—"))

            it_nom = QTableWidgetItem(it["nombre"])
            it_nom.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            self.tbl_cob_deudores.setItem(row, 2, it_nom)

            it_tk = QTableWidgetItem(str(it["tickets"]))
            it_tk.setTextAlignment(Qt.AlignCenter)
            it_tk.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            it_tk.setForeground(QColor("#F87171" if it["tickets"] > 0 else "#71717A"))
            self.tbl_cob_deudores.setItem(row, 3, it_tk)

            it_tap = QTableWidgetItem(str(it["tapers"]))
            it_tap.setTextAlignment(Qt.AlignCenter)
            it_tap.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            it_tap.setForeground(QColor("#60A5FA" if it["tapers"] > 0 else "#71717A"))
            self.tbl_cob_deudores.setItem(row, 4, it_tap)

        self.lbl_cob_resumen.setText(
            f"{len(pol_ids)} deudor(es) activo(s) — {tot_tk} tk · {tot_tap} tap pendiente(s)"
        )
        self._actualizar_cobranza_preview()

    def _actualizar_cobranza_preview(self):
        if not hasattr(self, "lbl_cob_preview_paper"):
            return
        data = self._build_cobranza_print_data()
        cfg = self._build_cobranza_printer_config(resolve_spooled=False)
        txt_preview = self.printer_service.preview_cobranza_texto(data, width_chars=38, config=cfg)
        self.lbl_cob_preview_paper.set_cobranza(data, cfg, txt_preview)

    def _on_refrescar_cobranzas_clicked(self):
        self._cargar_cobranzas_deudores()
        n_pol = len({it["policia_id"] if it["policia_id"] is not None else it["nombre"] for it in self._cob_items_actuales})
        ToastManager.show_info(
            f"Lista de cobranzas actualizada ({n_pol} deudor(es) activo(s)). Quienes pagaron ya fueron retirados.",
            self,
        )

    def _abrir_cobranzas_historial(self):
        dlg = HistorialCobranzasDialog(
            cuenta_service=self.cuenta_service,
            parent=self,
            filtro_inicial="DEUDORES_ACTIVOS",
        )
        dlg.cobranza_actualizada.connect(self._on_cobranza_mutada_externa)
        dlg.exec()
        self._cargar_cobranzas_deudores()

    def _on_cobranza_mutada_externa(self):
        self._cargar_cobranzas_deudores()
        self.cobranzas_actualizadas.emit()

    def _cobrar_desde_impresion(self):
        if not self._check_write("Registrar pago de cobranzas (tickets/tapers)"):
            return
        dlg = CobrarDeudoresDialog(cuenta_service=self.cuenta_service, parent=self)
        if dlg.exec():
            self._cargar_cobranzas_deudores()
            self.cobranzas_actualizadas.emit()
            ToastManager.show_success("Pago compensado en tickets/tapers y lista de impresión actualizada.", self)

    def _imprimir_cobranzas_pendientes(self):
        if not self._check_write("Imprimir lista de cobranzas pendientes"):
            return
        # Refrescar automáticamente antes de imprimir para garantizar que solo salgan deudores actuales
        self._cargar_cobranzas_deudores()
        if not self._cob_items_actuales:
            ToastManager.show_warning("No hay deudores pendientes para imprimir con el filtro actual.", self)
            return
        data = self._build_cobranza_print_data()
        cfg = self._build_cobranza_printer_config()
        ok, msg = self.printer_service.imprimir_cobranza(data, config=cfg)
        if ok:
            ToastManager.show_success(msg, self)
        else:
            QMessageBox.warning(self, "Impresión de Cobranzas", msg)

    def _actualizar_preview(self):
        sin_nom_prev = False
        nombre_prev = "APELLIDO POLICIA"
        row_cola = self.tbl_cola.currentRow()
        if 0 <= row_cola < len(self._cola):
            sel_item = self._cola[row_cola]
            sin_nom_prev = bool(sel_item.sin_nombre or sel_item.policia_id is None)
            nombre_prev = "" if sin_nom_prev else sel_item.nombre_impreso
        elif self.chk_sin_nombre.isChecked():
            sin_nom_prev = True
            nombre_prev = ""
        else:
            pol = self._policia_seleccionada()
            if pol:
                if self.chk_solo_apellidos.isChecked():
                    nombre_prev = (pol.apellidos or pol.nombres or "").strip().upper()
                else:
                    nombre_prev = pol.nombre_completo.strip().upper()
            elif self._cola:
                first_item = self._cola[0]
                sin_nom_prev = bool(first_item.sin_nombre or first_item.policia_id is None)
                nombre_prev = "" if sin_nom_prev else first_item.nombre_impreso

        ahora = datetime.now()
        sample = ValeImpreso(
            codigo=formatear_codigo_blp(self._next_correlativo_cache),
            correlativo=self._next_correlativo_cache,
            apellidos_impresos="" if sin_nom_prev else (nombre_prev or "APELLIDO POLICIA"),
            atiende=(self.txt_atiende.text() or "CAJA 1").strip().upper(),
            fecha_emision=ahora.strftime("%Y-%m-%d"),
            hora_emision=ahora.strftime("%H:%M"),
            fecha_valido_hasta=self.dt_valido.date().toString("yyyy-MM-dd"),
            sin_nombre=sin_nom_prev,
        )
        cfg = self._build_printer_config(resolve_spooled=False)
        txt_preview = self.printer_service.preview_texto(sample, width_chars=38, config=cfg)
        self.lbl_preview_paper.set_ticket(sample, cfg, txt_preview)

    def _imprimir_directo_seleccionado(self):
        if not self._check_write("Imprimir vale directo"):
            return
        cant = max(1, int(self.spn_cant_pol.value()))
        if self.chk_sin_nombre.isChecked():
            item = ItemBloqueImpresion(
                policia_id=None,
                policia_codigo="—",
                apellidos="",
                nombres="",
                area="",
                cantidad=cant,
                tickets_por_vale=1,
                incluir_nombres=False,
                sin_nombre=True,
            )
            self._ejecutar_emision(imprimir=True, items_override=[item])
            return

        pol = self._policia_seleccionada()
        if not pol or not pol.id:
            ToastManager.show_warning("Escribe al menos 3 letras del apellido y selecciona un policía, o marca 'Imprimir SIN NOMBRE'.")
            self.txt_buscar_pol.setFocus()
            return
        item = ItemBloqueImpresion(
            policia_id=pol.id,
            policia_codigo=pol.codigo or "-",
            apellidos=pol.apellidos or "",
            nombres=pol.nombres or "",
            area=pol.area or "",
            cantidad=cant,
            tickets_por_vale=1,
            incluir_nombres=not self.chk_solo_apellidos.isChecked(),
            sin_nombre=False,
        )
        self._ejecutar_emision(imprimir=True, items_override=[item])

    def _ejecutar_emision(self, imprimir: bool = True, items_override: Optional[List[ItemBloqueImpresion]] = None):
        if not self._check_write("Generar e imprimir vales policiales"):
            return

        items = items_override if items_override is not None else list(self._cola)
        if not items:
            if self.chk_sin_nombre.isChecked():
                items = [
                    ItemBloqueImpresion(
                        policia_id=None,
                        policia_codigo="—",
                        apellidos="",
                        nombres="",
                        area="",
                        cantidad=max(1, int(self.spn_cant_pol.value())),
                        tickets_por_vale=1,
                        incluir_nombres=False,
                        sin_nombre=True,
                    )
                ]
            else:
                pol = self._policia_seleccionada()
                if not pol or not pol.id:
                    ToastManager.show_warning("Agrega efectivos a la cola, busca un policía o marca 'Imprimir SIN NOMBRE'.")
                    return
                items = [
                    ItemBloqueImpresion(
                        policia_id=pol.id,
                        policia_codigo=pol.codigo or "-",
                        apellidos=pol.apellidos or "",
                        nombres=pol.nombres or "",
                        area=pol.area or "",
                        cantidad=max(1, int(self.spn_cant_pol.value())),
                        tickets_por_vale=1,
                        incluir_nombres=not self.chk_solo_apellidos.isChecked(),
                        sin_nombre=False,
                    )
                ]

        total_vales = sum(i.cantidad for i in items)
        has_sin_nombre = any(i.sin_nombre or i.policia_id is None for i in items)
        sin_nom_line = (
            "• Vales SIN NOMBRE: se imprimen sin línea 'Policia:' y quedan registrados en Ticket Policial.\n"
            if has_sin_nombre
            else ""
        )
        msg_confirm = (
            f"Se generarán {total_vales} vale(s) desde {formatear_codigo_blp(self._next_correlativo_cache)}.\n"
            f"• Fecha y hora de emisión: Actuales (automático)\n"
            f"{sin_nom_line}"
            f"• Enlace con Vales Entregados (Calendario): {'SÍ' if self.chk_enlazar_cal.isChecked() else 'NO'}\n"
            f"• Acción de impresora: {'Enviar ' + str(total_vales) + ' ticket(s) con corte individual' if imprimir else 'Solo guardar en historial (sin imprimir ahora)'}\n\n"
            "¿Deseas continuar?"
        )
        if QMessageBox.question(self, "Confirmar Bloque de Vales", msg_confirm) != QMessageBox.Yes:
            return

        ahora = datetime.now()
        fecha_emi = ahora.strftime("%Y-%m-%d")
        hora_emi = ahora.strftime("%H:%M")
        fecha_val = self.dt_valido.date().toString("yyyy-MM-dd")
        atiende = (self.txt_atiende.text() or "CAJA 1").strip().upper()
        user_login = self._current_user_login()
        enlazar = self.chk_enlazar_cal.isChecked()
        cfg = self._build_printer_config()

        if imprimir:
            ok, msg, generados = self.vale_impreso_service.generar_e_imprimir_bloque(
                items=items,
                fecha_emision=fecha_emi,
                hora_emision=hora_emi,
                fecha_valido_hasta=fecha_val,
                atiende=atiende,
                local_id=self.current_local,
                enlazar_calendario=enlazar,
                printer_config=cfg,
                usuario=user_login,
                observacion_lote=None,
            )
        else:
            p_name, _, _ = self.printer_service.resolver_impresora(cfg.printer_name)
            ok, msg, generados = self.vale_impreso_service.generar_lote(
                items=items,
                fecha_emision=fecha_emi,
                hora_emision=hora_emi,
                fecha_valido_hasta=fecha_val,
                atiende=atiende,
                local_id=self.current_local,
                enlazar_calendario=enlazar,
                impresora=p_name or "PENDIENTE_IMPRESION",
                usuario=user_login,
                observacion_lote=None,
            )

        if generados:
            if items_override is None:
                self._cola.clear()
            self.txt_buscar_pol.clear()
            self.spn_cant_pol.setValue(1)
            self.cargar_datos()
            self.vales_impresos_actualizados.emit()

        if ok:
            ToastManager.show_success(msg)
        else:
            QMessageBox.warning(self, "Impresión de Vales", msg)

    def _imprimir_prueba(self):
        if not self._check_write("Imprimir ticket de prueba"):
            return
        hoy = datetime.now()
        prueba = ValeImpreso(
            codigo="BLP-000000",
            correlativo=0,
            apellidos_impresos="PRUEBA XPRINTER 80MM",
            atiende=(self.txt_atiende.text() or "CAJA 1").strip().upper(),
            fecha_emision=hoy.strftime("%Y-%m-%d"),
            hora_emision=hoy.strftime("%H:%M"),
            fecha_valido_hasta=self.dt_valido.date().toString("yyyy-MM-dd"),
        )
        ok, _, msg = self.printer_service.imprimir_lote([prueba], config=self._build_printer_config())
        if ok:
            ToastManager.show_success(f"Prueba enviada: {msg}")
        else:
            QMessageBox.information(self, "Prueba de Impresora 80mm", msg)

    def _cargar_historial(self):
        busqueda = self.txt_hist_buscar.text()
        estado = self.cmb_hist_estado.currentData() or "TODOS"
        items = self.vale_impreso_service.get_all(
            busqueda=busqueda,
            estado=estado,
            local_id=self.current_local,
            limit=500,
        )
        self._historial_cache = items
        self.tbl_historial.setRowCount(len(items))
        for row, v in enumerate(items):
            it_cod = QTableWidgetItem(v.codigo)
            it_cod.setData(Qt.UserRole, v.id)
            it_cod.setFont(QFont("Consolas", 9, QFont.Weight.Bold))
            it_cod.setForeground(QColor("#F87171" if v.estado == "EMITIDO" else "#71717A"))

            self.tbl_historial.setItem(row, 0, it_cod)
            self.tbl_historial.setItem(row, 1, QTableWidgetItem(v.lote_id))
            it_pol = QTableWidgetItem(v.etiqueta_historial)
            it_pol.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            if v.sin_nombre or v.policia_id is None:
                it_pol.setForeground(QColor("#FDE047"))
            self.tbl_historial.setItem(row, 2, it_pol)
            self.tbl_historial.setItem(row, 3, QTableWidgetItem(v.policia_codigo or "—"))
            self.tbl_historial.setItem(row, 4, QTableWidgetItem(f"{v.fecha_emision} {v.hora_emision}"))
            self.tbl_historial.setItem(row, 5, QTableWidgetItem(v.fecha_valido_hasta))
            self.tbl_historial.setItem(row, 6, QTableWidgetItem(v.atiende))

            cal_txt = "✅ Enlazado" if v.vale_policia_id else "— Manual"
            it_cal = QTableWidgetItem(cal_txt)
            it_cal.setForeground(QColor("#34D399" if v.vale_policia_id else "#A1A1AA"))
            self.tbl_historial.setItem(row, 7, it_cal)

            it_est = QTableWidgetItem(v.estado)
            it_est.setForeground(QColor("#10B981" if v.estado == "EMITIDO" else "#EF4444"))
            self.tbl_historial.setItem(row, 8, it_est)

    def _selected_historial_ids(self) -> List[int]:
        rows = sorted({idx.row() for idx in self.tbl_historial.selectionModel().selectedRows()})
        ids: List[int] = []
        for r in rows:
            it = self.tbl_historial.item(r, 0)
            if it is not None:
                vid = it.data(Qt.UserRole)
                if vid is not None:
                    ids.append(int(vid))
        return ids

    def _reimprimir_seleccionados(self):
        if not self._check_write("Reimprimir vales seleccionados"):
            return
        ids = self._selected_historial_ids()
        if not ids:
            ToastManager.show_warning("Selecciona uno o más vales del historial.")
            return
        ok, msg = self.vale_impreso_service.reimprimir_vales(
            ids, printer_config=self._build_printer_config(), usuario=self._current_user_login()
        )
        if ok:
            ToastManager.show_success(msg)
        else:
            QMessageBox.warning(self, "Reimpresión", msg)

    def _anular_seleccionados(self):
        if not self._check_write("Anular vales impresos"):
            return
        ids = self._selected_historial_ids()
        if not ids:
            ToastManager.show_warning("Selecciona uno o más vales EMITIDOS para anular.")
            return
        motivo, ok_in = QInputDialog.getText(
            self,
            "Anular Vales Impresos",
            f"Se anularán {len(ids)} vale(s) y se descontarán del Calendario de Tickets.\nIngresa el motivo:",
        )
        if not ok_in or not (motivo or "").strip():
            return
        ok, msg = self.vale_impreso_service.anular_vales(ids, motivo.strip(), usuario=self._current_user_login())
        if ok:
            ToastManager.show_success(msg)
            self.cargar_datos()
            self.vales_impresos_actualizados.emit()
        else:
            QMessageBox.warning(self, "Anulación", msg)

    def set_readonly_mode(self, readonly: bool):
        self._readonly_mode = bool(readonly)
        for btn in self._write_controls:
            btn.setEnabled(not self._readonly_mode)

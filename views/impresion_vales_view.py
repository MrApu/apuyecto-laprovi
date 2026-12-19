from datetime import datetime, timedelta
from typing import List, Optional

from PySide6.QtCore import Qt, QDate, QTime, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QHeaderView, QSpinBox, QLineEdit, QComboBox, QDateEdit,
    QTimeEdit, QCheckBox, QTabWidget, QFrame, QSplitter, QMessageBox,
    QInputDialog, QAbstractItemView
)

from models.local import LOCAL_RESTAURANTE
from models.policia import Policia
from models.vale_impreso import ValeImpreso, ItemBloqueImpresion, formatear_codigo_blp
from repositories.configuracion_repository import ConfiguracionRepository
from services.policia_service import PoliciaService
from services.vale_impreso_service import ValeImpresoService
from services.thermal_printer_service import (
    ThermalPrinterConfig,
    ThermalPrinterService,
    DRIVER_RAW_ESCPOS,
    DRIVER_WINDOWS_GDI,
    DEFAULT_PRINTER_WIDTH_CHARS,
)
from services.auth_service import AuthService
from controllers.access_controller import AccessController
from views.components.toast import ToastManager


CFG_PRINTER_NAME = "impresora_vales_nombre"
CFG_PRINTER_DRIVER = "impresora_vales_driver"
CFG_VALE_ATIENDE = "impresora_vales_atiende"
CFG_VALE_SOLO_APELLIDOS = "impresora_vales_solo_apellidos"


class ImpresionValesView(QWidget):
    """
    Módulo de Impresión Térmica de Vales Policiales (BLP-000001+):
    - Preconfigurado para impresora térmica de 80mm tipo Xprinter / POS-80 (auto-corte individual).
    - Cola por bloque para imprimir múltiples vales con el apellido correspondiente en un solo paso.
    - Enlace automático con Vales Entregados (Calendario de Tickets).
    - Historial correlativo de códigos BLP-, reimpresión sin duplicar y anulación trazable.
    """

    vales_impresos_actualizados = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.policia_service = PoliciaService()
        self.vale_impreso_service = ValeImpresoService()
        self.printer_service = self.vale_impreso_service.printer_service
        self.db = self.vale_impreso_service.db
        self.config_repo = ConfiguracionRepository(self.db)

        self.current_local = LOCAL_RESTAURANTE
        hoy = datetime.now()
        self.current_anio = hoy.year
        self.current_mes = hoy.month
        self._readonly_mode = AccessController(db=self.db).is_guest_readonly()

        self._policias_activos: List[Policia] = []
        self._policias_filtrados: List[Policia] = []
        self._cola: List[ItemBloqueImpresion] = []
        self._historial_cache: List[ValeImpreso] = []
        self._next_correlativo_cache: int = 1
        self._bloqueando_cfg_signals = False

        self._write_controls: List[QWidget] = []

        self.setup_ui()
        self._cargar_configuracion_impresora()
        self.cargar_datos()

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
            "Emisión correlativa desde BLP-000001 con apellidos del efectivo, impresión por bloque con autocorte individual "
            "(Xprinter 80mm / POS-80) y enlace directo al Calendario de Tickets."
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

        # Barra de configuración predefinida Xprinter 80mm / POS-80
        printer_bar = QFrame()
        printer_bar.setStyleSheet(
            "QFrame { background-color: #141414; border: 1px solid #27272A; border-radius: 10px; }"
        )
        pb_layout = QHBoxLayout(printer_bar)
        pb_layout.setContentsMargins(12, 8, 12, 8)
        pb_layout.setSpacing(10)

        lbl_imp = QLabel("🖨️ Impresora 80mm:")
        lbl_imp.setStyleSheet("color: #E4E4E7; font-weight: 700; font-size: 12px; border: none;")
        pb_layout.addWidget(lbl_imp)

        self.cmb_printer = QComboBox()
        self.cmb_printer.setMinimumWidth(240)
        self.cmb_printer.currentIndexChanged.connect(self._on_printer_config_changed)
        pb_layout.addWidget(self.cmb_printer)

        self.btn_detectar = QPushButton("🔄 Detectar")
        self.btn_detectar.setCursor(Qt.PointingHandCursor)
        self.btn_detectar.setStyleSheet(
            "background-color: #27272A; color: #FFFFFF; border: 1px solid #3F3F46; border-radius: 6px; padding: 5px 10px; font-weight: 700;"
        )
        self.btn_detectar.clicked.connect(self._refrescar_impresoras)
        pb_layout.addWidget(self.btn_detectar)

        lbl_modo = QLabel("Modo:")
        lbl_modo.setStyleSheet("color: #A1A1AA; font-weight: 700; font-size: 12px; border: none;")
        pb_layout.addWidget(lbl_modo)

        self.cmb_driver = QComboBox()
        self.cmb_driver.addItem("ESC/POS RAW — Xprinter 80mm (Autocorte c/vale)", DRIVER_RAW_ESCPOS)
        self.cmb_driver.addItem("Driver Windows 80mm (1 trabajo por vale)", DRIVER_WINDOWS_GDI)
        self.cmb_driver.setMinimumWidth(235)
        self.cmb_driver.currentIndexChanged.connect(self._on_printer_config_changed)
        pb_layout.addWidget(self.cmb_driver)

        self.lbl_printer_status = QLabel("Perfil Xprinter 80mm listo")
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

        # Panel izquierdo: Parámetros + Selector + Cola
        left_widget = QWidget()
        left_lay = QVBoxLayout(left_widget)
        left_lay.setContentsMargins(0, 0, 4, 0)
        left_lay.setSpacing(10)

        # Card 1: Datos de la comanda / emisión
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

        row1.addWidget(self._muted_lbl("Emisión:"))
        self.dt_emision = QDateEdit(QDate.currentDate())
        self.dt_emision.setCalendarPopup(True)
        self.dt_emision.setDisplayFormat("dd-MM-yy")
        self.dt_emision.dateChanged.connect(self._on_fecha_emision_changed)
        row1.addWidget(self.dt_emision)

        self.tm_emision = QTimeEdit(QTime.currentTime())
        self.tm_emision.setDisplayFormat("hh:mm AP")
        self.tm_emision.timeChanged.connect(self._actualizar_preview)
        row1.addWidget(self.tm_emision)

        row1.addWidget(self._muted_lbl("Válido hasta:"))
        self.dt_valido = QDateEdit(QDate.currentDate().addDays(30))
        self.dt_valido.setCalendarPopup(True)
        self.dt_valido.setDisplayFormat("dd/MM/yy")
        self.dt_valido.dateChanged.connect(self._actualizar_preview)
        row1.addWidget(self.dt_valido)
        row1.addStretch()
        cfg_grid.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(12)
        self.chk_solo_apellidos = QCheckBox("Imprimir solo apellidos del policía")
        self.chk_solo_apellidos.setChecked(True)
        self.chk_solo_apellidos.setStyleSheet("color: #FFFFFF; font-weight: 700; font-size: 12px;")
        self.chk_solo_apellidos.toggled.connect(self._on_solo_apellidos_toggled)
        row2.addWidget(self.chk_solo_apellidos)

        self.chk_enlazar_cal = QCheckBox("Enlazar automático con Vales Entregados (Calendario)")
        self.chk_enlazar_cal.setChecked(True)
        self.chk_enlazar_cal.setStyleSheet("color: #34D399; font-weight: 700; font-size: 12px;")
        row2.addWidget(self.chk_enlazar_cal)

        row2.addWidget(self._muted_lbl("Tk/vale:"))
        self.spn_tk_por_vale = QSpinBox()
        self.spn_tk_por_vale.setRange(1, 20)
        self.spn_tk_por_vale.setValue(1)
        self.spn_tk_por_vale.setFixedWidth(72)
        row2.addWidget(self.spn_tk_por_vale)

        self.txt_obs_lote = QLineEdit()
        self.txt_obs_lote.setPlaceholderText("Observación opcional del bloque...")
        row2.addWidget(self.txt_obs_lote, 1)
        cfg_grid.addLayout(row2)
        left_lay.addWidget(cfg_card)

        # Card 2: Buscador reactivo de policías y cantidad
        pol_card = QFrame()
        pol_card.setStyleSheet(
            "QFrame { background-color: #141414; border: 1px solid #27272A; border-radius: 8px; }"
        )
        pol_lay = QVBoxLayout(pol_card)
        pol_lay.setContentsMargins(10, 8, 10, 8)
        pol_lay.setSpacing(6)

        search_row = QHBoxLayout()
        search_row.setSpacing(8)
        self.txt_buscar_pol = QLineEdit()
        self.txt_buscar_pol.setPlaceholderText("🔎 Buscar policía por apellidos, nombres o código (ej: PEREZ)...")
        self.txt_buscar_pol.textChanged.connect(self._filtrar_policias)
        search_row.addWidget(self.txt_buscar_pol, 1)

        search_row.addWidget(self._muted_lbl("Cant. vales:"))
        self.spn_cant_pol = QSpinBox()
        self.spn_cant_pol.setRange(1, 200)
        self.spn_cant_pol.setValue(1)
        self.spn_cant_pol.setFixedWidth(82)
        search_row.addWidget(self.spn_cant_pol)

        for qv in (1, 5, 10, 20):
            b_q = QPushButton(f"{qv}")
            b_q.setCursor(Qt.PointingHandCursor)
            b_q.setFixedWidth(34)
            b_q.setStyleSheet(
                "background-color: #27272A; color: #FFFFFF; border: 1px solid #3F3F46; border-radius: 5px; font-weight: 800;"
            )
            b_q.clicked.connect(lambda _checked=False, n=qv: self.spn_cant_pol.setValue(n))
            search_row.addWidget(b_q)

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

        self.tbl_policias = QTableWidget(0, 4)
        self.tbl_policias.setHorizontalHeaderLabels(["Código", "Apellidos (Ticket)", "Nombres", "Área"])
        self.tbl_policias.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_policias.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl_policias.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tbl_policias.verticalHeader().setVisible(False)
        self.tbl_policias.setMaximumHeight(195)
        self.tbl_policias.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tbl_policias.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tbl_policias.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.tbl_policias.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tbl_policias.itemSelectionChanged.connect(self._actualizar_preview)
        self.tbl_policias.doubleClicked.connect(lambda _idx: self._agregar_seleccionado_a_cola())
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
        lbl_cola_t = QLabel("📦 Cola de Impresión por Bloque (Cada vale se corta por separado)")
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

        # Panel derecho: Vista previa fiel del papel térmico 80mm
        preview_card = QFrame()
        preview_card.setMinimumWidth(335)
        preview_card.setMaximumWidth(390)
        preview_card.setStyleSheet(
            "QFrame { background-color: #141414; border: 1px solid #27272A; border-radius: 10px; }"
        )
        prev_lay = QVBoxLayout(preview_card)
        prev_lay.setContentsMargins(12, 12, 12, 12)
        prev_lay.setSpacing(8)

        lbl_pv_title = QLabel("🧾 Vista Previa Ticket Térmico 80mm")
        lbl_pv_title.setStyleSheet("color: #FFFFFF; font-weight: 800; font-size: 13px; border: none;")
        prev_lay.addWidget(lbl_pv_title)

        paper_frame = QFrame()
        paper_frame.setStyleSheet(
            "QFrame { background-color: #F8FAFC; border: 2px dashed #94A3B8; border-radius: 6px; }"
        )
        paper_lay = QVBoxLayout(paper_frame)
        paper_lay.setContentsMargins(12, 14, 12, 14)

        self.lbl_preview_paper = QLabel()
        self.lbl_preview_paper.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.lbl_preview_paper.setTextInteractionFlags(Qt.TextSelectableByMouse)
        font_mono = QFont("Consolas", 9)
        font_mono.setStyleHint(QFont.StyleHint.TypeWriter)
        self.lbl_preview_paper.setFont(font_mono)
        self.lbl_preview_paper.setStyleSheet("color: #0F172A; background: transparent; border: none;")
        paper_lay.addWidget(self.lbl_preview_paper)
        prev_lay.addWidget(paper_frame)

        lbl_cut_hint = QLabel(
            "✂️ Cada vale en el bloque se envía como un ticket individual con comando ESC/POS de autocorte (GS V 66 3), "
            "evitando imprimir todo pegado o de 1 en 1."
        )
        lbl_cut_hint.setWordWrap(True)
        lbl_cut_hint.setStyleSheet("color: #A1A1AA; font-size: 11px; border: none;")
        prev_lay.addWidget(lbl_cut_hint)
        prev_lay.addStretch()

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

            driver_saved = self.config_repo.get_valor(CFG_PRINTER_DRIVER, DRIVER_RAW_ESCPOS)
            idx_drv = self.cmb_driver.findData(driver_saved)
            if idx_drv >= 0:
                self.cmb_driver.setCurrentIndex(idx_drv)
        finally:
            self._bloqueando_cfg_signals = False

        self._refrescar_impresoras(guardar=False)

    def _refrescar_impresoras(self, guardar: bool = False):
        self._bloqueando_cfg_signals = True
        try:
            preferida = self.config_repo.get_valor(CFG_PRINTER_NAME, "AUTO") or "AUTO"
            self.cmb_printer.clear()
            self.cmb_printer.addItem("⚡ [AUTO] Detectar Xprinter 80mm / POS-80", "AUTO")
            encontradas = self.printer_service.listar_impresoras()
            for p in encontradas:
                etiqueta = p["name"]
                if p.get("is_thermal"):
                    etiqueta = f"🖨️ {etiqueta} (Térmica 80mm)"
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
            self.config_repo.set_valor(CFG_PRINTER_DRIVER, str(self.cmb_driver.currentData() or DRIVER_RAW_ESCPOS), usuario=user_login)
        except Exception:
            pass

    def _build_printer_config(self) -> ThermalPrinterConfig:
        return ThermalPrinterConfig(
            printer_name=str(self.cmb_printer.currentData() or "AUTO"),
            driver_mode=str(self.cmb_driver.currentData() or DRIVER_RAW_ESCPOS),
            width_chars=DEFAULT_PRINTER_WIDTH_CHARS,
            corte_individual=True,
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
        self._actualizar_preview()

    def _cargar_resumen_y_correlativo(self):
        hoy_iso = datetime.now().strftime("%Y-%m-%d")
        res = self.vale_impreso_service.get_resumen(fecha_hoy=hoy_iso, local_id=self.current_local)
        self._next_correlativo_cache = self.vale_impreso_service.repo.get_next_correlativo()
        self.lbl_badge_next.setText(f"Siguiente: {res['siguiente_codigo']}")
        self.lbl_badge_hoy.setText(f"Hoy: {res['emitidos_hoy']} vale(s)")
        self.lbl_badge_total.setText(f"Total emitidos: {res['total_emitidos']}")

    def _filtrar_policias(self):
        q = (self.txt_buscar_pol.text() or "").strip().lower()
        if not q:
            filtrados = list(self._policias_activos)
        else:
            filtrados = [
                p for p in self._policias_activos
                if q in (p.apellidos or "").lower()
                or q in (p.nombres or "").lower()
                or q in (p.codigo or "").lower()
                or q in (p.area or "").lower()
            ]
        self._policias_filtrados = filtrados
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
        if filtrados and self.tbl_policias.currentRow() < 0:
            self.tbl_policias.selectRow(0)

    def _policia_seleccionada(self) -> Optional[Policia]:
        row = self.tbl_policias.currentRow()
        if 0 <= row < len(self._policias_filtrados):
            return self._policias_filtrados[row]
        return None

    def _on_fecha_emision_changed(self, qd: QDate):
        if qd.isValid():
            self.dt_valido.setDate(qd.addDays(30))
        self._actualizar_preview()

    def _on_datos_ticket_changed(self):
        self._actualizar_preview()
        if not self._readonly_mode:
            try:
                self.config_repo.set_valor(CFG_VALE_ATIENDE, (self.txt_atiende.text() or "CAJA 1").strip(), usuario=self._current_user_login())
            except Exception:
                pass

    def _on_solo_apellidos_toggled(self, checked: bool):
        for item in self._cola:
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
        pol = self._policia_seleccionada()
        if not pol or not pol.id:
            ToastManager.show_warning("Selecciona un policía de la lista primero.")
            return
        cant = int(self.spn_cant_pol.value())
        tk_por_vale = int(self.spn_tk_por_vale.value())
        incluir_nom = not self.chk_solo_apellidos.isChecked()

        existente = next((c for c in self._cola if c.policia_id == pol.id), None)
        if existente:
            existente.cantidad += cant
            existente.tickets_por_vale = tk_por_vale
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
                    tickets_por_vale=tk_por_vale,
                    incluir_nombres=incluir_nom,
                )
            )
        self._refrescar_tabla_cola()
        self._actualizar_preview()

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

            self.tbl_cola.setItem(row, 0, QTableWidgetItem(item.policia_codigo))
            it_nom = QTableWidgetItem(item.nombre_impreso)
            it_nom.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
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

    def _actualizar_preview(self):
        # Mostrar en preview el seleccionado en cola, o el policía seleccionado en lista
        nombre_prev = "APELLIDO POLICIA"
        row_cola = self.tbl_cola.currentRow()
        if 0 <= row_cola < len(self._cola):
            nombre_prev = self._cola[row_cola].nombre_impreso
        else:
            pol = self._policia_seleccionada()
            if pol:
                if self.chk_solo_apellidos.isChecked():
                    nombre_prev = (pol.apellidos or pol.nombres or "").strip().upper()
                else:
                    nombre_prev = pol.nombre_completo.strip().upper()
            elif self._cola:
                nombre_prev = self._cola[0].nombre_impreso

        sample = ValeImpreso(
            codigo=formatear_codigo_blp(self._next_correlativo_cache),
            correlativo=self._next_correlativo_cache,
            apellidos_impresos=nombre_prev or "APELLIDO POLICIA",
            atiende=(self.txt_atiende.text() or "CAJA 1").strip().upper(),
            fecha_emision=self.dt_emision.date().toString("yyyy-MM-dd"),
            hora_emision=self.tm_emision.time().toString("HH:mm"),
            fecha_valido_hasta=self.dt_valido.date().toString("yyyy-MM-dd"),
        )
        # Usar 38 chars en vista previa para que quepa limpio en la tarjeta derecha (48 chars reales en papel 80mm)
        self.lbl_preview_paper.setText(self.printer_service.preview_texto(sample, width_chars=36))

    def _imprimir_directo_seleccionado(self):
        if not self._check_write("Imprimir vale directo"):
            return
        pol = self._policia_seleccionada()
        if not pol or not pol.id:
            ToastManager.show_warning("Selecciona un policía de la lista primero.")
            return
        item = ItemBloqueImpresion(
            policia_id=pol.id,
            policia_codigo=pol.codigo or "-",
            apellidos=pol.apellidos or "",
            nombres=pol.nombres or "",
            area=pol.area or "",
            cantidad=int(self.spn_cant_pol.value()),
            tickets_por_vale=int(self.spn_tk_por_vale.value()),
            incluir_nombres=not self.chk_solo_apellidos.isChecked(),
        )
        self._ejecutar_emision(imprimir=True, items_override=[item])

    def _ejecutar_emision(self, imprimir: bool = True, items_override: Optional[List[ItemBloqueImpresion]] = None):
        if not self._check_write("Generar e imprimir vales policiales"):
            return

        items = items_override if items_override is not None else list(self._cola)
        if not items:
            # Si no hay nada en cola, usar automáticamente al policía seleccionado
            pol = self._policia_seleccionada()
            if not pol or not pol.id:
                ToastManager.show_warning("Agrega efectivos a la cola o selecciona un policía.")
                return
            items = [
                ItemBloqueImpresion(
                    policia_id=pol.id,
                    policia_codigo=pol.codigo or "-",
                    apellidos=pol.apellidos or "",
                    nombres=pol.nombres or "",
                    area=pol.area or "",
                    cantidad=int(self.spn_cant_pol.value()),
                    tickets_por_vale=int(self.spn_tk_por_vale.value()),
                    incluir_nombres=not self.chk_solo_apellidos.isChecked(),
                )
            ]

        total_vales = sum(i.cantidad for i in items)
        msg_confirm = (
            f"Se generarán {total_vales} vale(s) desde {formatear_codigo_blp(self._next_correlativo_cache)}.\n"
            f"• Enlace con Vales Entregados (Calendario): {'SÍ' if self.chk_enlazar_cal.isChecked() else 'NO'}\n"
            f"• Acción de impresora: {'Enviar ' + str(total_vales) + ' corte(s) individual(es) a 80mm' if imprimir else 'Solo guardar en historial (sin imprimir ahora)'}\n\n"
            "¿Deseas continuar?"
        )
        if QMessageBox.question(self, "Confirmar Bloque de Vales", msg_confirm) != QMessageBox.Yes:
            return

        fecha_emi = self.dt_emision.date().toString("yyyy-MM-dd")
        hora_emi = self.tm_emision.time().toString("HH:mm")
        fecha_val = self.dt_valido.date().toString("yyyy-MM-dd")
        atiende = (self.txt_atiende.text() or "CAJA 1").strip().upper()
        obs = (self.txt_obs_lote.text() or "").strip() or None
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
                observacion_lote=obs,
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
                observacion_lote=obs,
            )

        if generados:
            if items_override is None:
                self._cola.clear()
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
            fecha_valido_hasta=(hoy + timedelta(days=30)).strftime("%Y-%m-%d"),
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
            it_pol = QTableWidgetItem(v.apellidos_impresos)
            it_pol.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            self.tbl_historial.setItem(row, 2, it_pol)
            self.tbl_historial.setItem(row, 3, QTableWidgetItem(v.policia_codigo or "-"))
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

from typing import Any, Dict, List

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from views.components.toast import ToastManager


MANUAL_TOPICS: List[Dict[str, Any]] = [
    {
        "id": "dashboard_roles",
        "icon": "📊",
        "titulo": "DASHBOARD Y ROLES MVC",
        "subtitulo": "Indicadores BI, sedes Restaurante/Fast Food y accesos Personal, Encargado y Administrador.",
        "badge": "INICIO Y ACCESOS",
        "clave_titulo": "Atajos y niveles de acceso en el sistema (MVC)",
        "clave_desc": "El sistema abre directo para operar el día. Usa el botón de usuario arriba a la derecha o estos atajos:",
        "campos": [
            ("Atajos rápidos de teclado", "F11 = Pantalla completa  |  Ctrl+K = Buscador rápido de policías o módulos"),
            ("Niveles de permiso", "Personal: registro diario | Encargado: editar/anular con motivo | Administrador: Control & Seguridad, Reportes y Ajustes"),
        ],
        "bloque_izq_titulo": "Cómo consultar el negocio por sede",
        "bloque_izq_sub": "Vista individual o consolidada",
        "pasos_izq": [
            "En la barra superior elige la Sede: RESTAURANTE, FAST FOOD o CONSOLIDADO para sumar ambos locales.",
            "Selecciona el Año y Mes en el selector superior o haz clic en '➕ Abrir Mes' para crear un nuevo período.",
            "En el Dashboard Modular BI revisa ingresos (Efectivo, Yape, Tickets PNP) y egresos (Compras, Personal), separados de tickets.",
            "Si eres Administrador e ingresas tu PIN arriba, aparecerá el botón '⚙️ Reportes y Ajustes (Admin)' en el Dashboard y el grupo '🛡️ Control & Seguridad' en el menú.",
        ],
        "bloque_der_titulo": "Seguridad por roles y protección BD",
        "bloque_der_sub": "Sin pantalla bloqueante al abrir",
        "pasos_der": [
            "Personal Autorizado puede registrar cobros, ventas, tickets y vales diarios apenas abre el sistema.",
            "Para corregir o anular registros ya guardados, el sistema pide PIN de Encargado o Administrador + motivo obligatorio.",
            "El rol Encargado NO ve 'Control & Seguridad' ni los ajustes de sistema (exclusivo de Administrador).",
            "Solo el Administrador gestiona usuarios, tarifas, copias de seguridad, auditoría y conciliación operativa.",
        ],
    },
    {
        "id": "calendario_financiero",
        "icon": "📆",
        "titulo": "CALENDARIO FINANCIERO",
        "subtitulo": "Control diario de venta del local (EF/Yape), tickets PNP, egresos, cobranzas y WhatsApp.",
        "badge": "FINANZAS DIARIAS",
        "clave_titulo": "Regla financiera del sistema",
        "clave_desc": "Los tickets policiales se reportan por separado de la venta de mostrador del local.",
        "campos": [
            ("Fórmula Venta Total", "Venta Local (Efectivo + Yape) + Solo Tickets PNP (Cantidad × Tarifa histórica del mes)"),
            ("Fórmula Saldo Neto del Día", "Venta Local (Efectivo + Yape) − Total Egresos (Compras + Gastos + Personal)  [sin sumar tickets]"),
        ],
        "bloque_izq_titulo": "Vista Cuadrícula y Detalle del Día",
        "bloque_izq_sub": "Monitoreo visual en pantalla",
        "pasos_izq": [
            "El calendario se abre automáticamente en el mes y día actual resaltando HOY en rojo.",
            "Pasa el mouse sobre cualquier día (sin hacer clic) para ver el cuadro flotante seguro con venta local, tickets, egresos y pagaron/deben.",
            "Haz doble clic en cualquier día para abrir la Bitácora del Día (resumen completo en pestañas).",
            "Puedes alternar entre '📅 Cuadrícula', '📋 Tabla' y '📈 Ver Gráfica' en la barra superior.",
        ],
        "bloque_der_titulo": "Enviar Reporte Diario por WhatsApp",
        "bloque_der_sub": "Cierre diario en 1 clic",
        "pasos_der": [
            "Haz clic sobre un día del calendario (o déjalo en HOY) y presiona '📲 Enviar Reporte Diario WhatsApp'.",
            "Se abrirá la vista previa editable con Venta Local, Tickets PNP, Egresos, Saldo y Cobranzas del día.",
            "Opcionalmente escribe el número destino (ej. 51999888777) o déjalo vacío para elegir el chat/grupo al abrir WhatsApp.",
            "Usa '📋 Copiar Reporte' o '📲 Enviar por WhatsApp' para enviarlo al instante.",
        ],
    },
    {
        "id": "calendario_tickets",
        "icon": "📅",
        "titulo": "CALENDARIO TICKETS Y VALES",
        "subtitulo": "Tickets Para Unidad y Local, Vales entregados/canjeados, Cobranzas FIFO e historial inmutable.",
        "badge": "TICKETS Y COBRANZAS",
        "clave_titulo": "Reglas de Tickets, Vales y Deudas",
        "clave_desc": "Control integrado de consumo policial, vales físicos y cuentas corrientes de policías.",
        "campos": [
            ("Balance de Vales del Día", "Vales Restantes = Vales Entregados − Vales Canjeados (descontado automáticamente del stock)"),
            ("Liquidación de Deudas", "Cuando un policía paga tickets en '💰 Cobranzas', desaparece de deudores pendientes pero queda para siempre en '📜 Historial'"),
        ],
        "bloque_izq_titulo": "Registrar Tickets, Vales y Tapers del día",
        "bloque_izq_sub": "Desde cuadrícula o lista",
        "pasos_izq": [
            "Haz doble clic en cualquier día para abrir el modal de registro diario (o usa '📋 Lista Tickets' y luego '💾 Guardar Todo en Lote').",
            "Ingresa Tickets Para Unidad y Tickets en Local; la suma se calcula y sincroniza automáticamente.",
            "En la sección de Vales ingresa Entregados vs Canjeados para ver los vales restantes y verificarlos en la pestaña '🎟️ Vales y Canjes'.",
            "Usa '📲 Enviar Reporte Diario WhatsApp' para compartir el resumen diario de tickets, vales, tapers y cobranzas.",
        ],
        "bloque_der_titulo": "Cobranzas, Deudas e Historial Inmutable",
        "bloque_der_sub": "Cuentas independientes de la matriz",
        "pasos_der": [
            "Entra a la subpestaña '💰 Cobranzas' dentro del Calendario de Tickets y busca al policía por nombre, apellido o código.",
            "Registra '➕ Debe Tickets' o '💵 Pagó Tickets' (indicando medio: Efectivo o Yape).",
            "Para corregir o anular un movimiento equivocado usa ✏️ o ⛔ (requiere PIN de Encargado/Administrador + motivo obligatorio).",
            "Pulsa '📜 Historial Debe / Pagó' para consultar todo el historial inmutable (nunca se borra).",
        ],
    },
    {
        "id": "control_tapers",
        "icon": "🍱",
        "titulo": "CONTROL TAPERS Y CANJES",
        "subtitulo": "Tabla mensual editable tipo Excel: Local, Ticket Delivery, Tapers EF/Yape en cantidad y S/.",
        "badge": "TABLA TAPERS Y DELIVERY",
        "clave_titulo": "Cálculo diario automático del Control de Tapers",
        "clave_desc": "Registro diario sin alterar los calendarios Financiero ni de Tickets.",
        "campos": [
            ("Cantidades principales", "Total Tickets = Local + Ticket Delivery  |  Total Tapers = Tapers Efectivo + Tapers Yape  |  Vales Canjeados = Canj. Local + Canj. Delivery"),
            ("Cálculo en Soles ('Cuánto es')", "Efectivo (S/) = Tapers EF × Precio Taper (editable)  |  Yape (S/) = Tapers YP × Precio Taper (editable)  |  Total Cobrado = EF (S/) + Yape (S/)"),
        ],
        "bloque_izq_titulo": "Ver y editar el registro mensual",
        "bloque_izq_sub": "Igual al formato de hoja mensual",
        "pasos_izq": [
            "Abre el módulo desde el botón aparte '🍱 Control Tapers y Canjes' en el menú lateral.",
            "La tabla muestra los 30/31 días del mes con columnas: Local, Ticket Delivery, Tapers Efectivo (cant. y S/), Tapers Yape (cant. y S/), Vales Canjeados (Local + Delivery), Total Delivery, Total Tapers y Total Tickets.",
            "Al final se muestra la fila fija TOTAL MES con la suma completa de cantidades y soles.",
            "Configura el precio unitario de referencia del taper arriba (por defecto editable según campaña o plato).",
        ],
        "bloque_der_titulo": "Cómo editar días y copiar reporte",
        "bloque_der_sub": "Edición protegida y segura",
        "pasos_der": [
            "No puedes editar celdas por accidente al hacer clic; para modificar un día pulsa '✏️ Editar' en su fila (o doble clic).",
            "En el modal del día ajusta Tickets Local, Ticket Delivery, Vales Canjeados en Local/Delivery, Tapers Efectivo, Tapers Yape y el monto en S/.",
            "Si ya existían montos previos y realizas un cambio, el sistema pedirá PIN y motivo para dejar huella en auditoría.",
            "Usa '📲 WhatsApp Tapers' o '📥 Exportar Excel' para compartir el cuadro del mes completo.",
        ],
    },
    {
        "id": "policias_matriz",
        "icon": "👮",
        "titulo": "BASE PNP Y MATRIZ MENSUAL",
        "subtitulo": "Altas, bajas e historial de policías; marcación rápida de tickets por efectivo.",
        "badge": "CONTROL POLICIAL",
        "clave_titulo": "Reglas de la Base de Datos PNP",
        "clave_desc": "El historial pasado permanece intacto aunque un policía cambie de estado o datos.",
        "campos": [
            ("Protección ante clics accidentales", "Ninguna celda de tabla se edita directamente; usa el botón '✏️ Editar' cuando necesites corregir datos de un policía"),
            ("Dos modos de Matriz Mensual", "Modo Matriz por Días (marcar casillas 1..31)  |  Modo Asignación Rápida (ingresar el número total de tickets sin marcar día por día)"),
        ],
        "bloque_izq_titulo": "Gestionar Base de Datos PNP",
        "bloque_izq_sub": "Altas, edición e inactivación",
        "pasos_izq": [
            "Usa '➕ Nuevo Policía' para agregar efectivos (código, apellidos, nombres, SA-PNP y área).",
            "Usa el buscador en tiempo real para filtrar rápidamente por nombre o código y descartar al resto.",
            "Si un efectivo deja de consumir temporalmente, cámbialo a INACTIVO: dejará de salir en meses nuevos sin borrar su historial.",
            "Haz clic en '📜 Ver Historial' para consultar los tickets consumidos mes a mes por ese policía.",
        ],
        "bloque_der_titulo": "Matriz Mensual y Vales Policiales",
        "bloque_der_sub": "Control nominal del mes",
        "pasos_der": [
            "En '🎫 Matriz Mensual Tickets' puedes marcar casillas día por día o cambiar a asignación rápida de cantidad total.",
            "Todos los cambios se sincronizan automáticamente con las estadísticas mensuales.",
            "En '🎟️ Vales Policiales' registra a qué efectivo se entregaron vales por tickets y qué vales fueron canjeados.",
            "El balance cuadra automáticamente con la pestaña 'Vales y Canjes' del Calendario de Tickets.",
        ],
    },
    {
        "id": "ventas_egresos_ff",
        "icon": "💰",
        "titulo": "VENTAS, EGRESOS Y FAST FOOD",
        "subtitulo": "Cierre de cajas Efectivo/Yape, compras de insumos, gastos, pagos al personal y Fast Food.",
        "badge": "OPERACIÓN Y CAJA",
        "clave_titulo": "Separación operativa y control de fechas",
        "clave_desc": "Cada local (Restaurante y Fast Food) guarda sus propios ingresos y egresos sin mezclarse.",
        "campos": [
            ("Medios de pago", "Registra siempre si las compras, gastos y pagos al personal salieron de EFECTIVO o YAPE / TRANSFERENCIA"),
            ("Fechas de registro", "Ventas y tickets registran en la fecha del día; en '💸 Egresos' puedes elegir cualquier fecha del comprobante"),
        ],
        "bloque_izq_titulo": "Registrar Ventas Diarias y Fast Food",
        "bloque_izq_sub": "Cierres de efectivo y Yape",
        "pasos_izq": [
            "En '📈 Ventas Diarias (EF/YP)' digita el efectivo y Yape de mostrador de cada fecha y presiona '💾 Guardar Todo'.",
            "Las columnas de tickets se rellenan automáticamente desde el Calendario Tickets sin mezclarlas en el saldo neto operativo.",
            "Para modificar un día ya cerrado anteriormente, el sistema pedirá autorización PIN + motivo obligatorio.",
            "En '🍔 Consumo Fast Food' lleva el conteo específico de tickets y vales consumidos en Fast Food.",
        ],
        "bloque_der_titulo": "Compras, Gastos Operativos y Personal",
        "bloque_der_sub": "Solo editable con botón Editar",
        "pasos_der": [
            "En '💸 Egresos' usa las pestañas Compras, Gastos Generales o Pagos al Personal según el egreso.",
            "Selecciona la sede correcta (Restaurante o Fast Food), el monto, fecha del comprobante y si se pagó en Efectivo o Yape.",
            "Para editar o eliminar un egreso ya guardado usa los botones '✏️ Editar' o '🗑️ Eliminar' (protegido con PIN + respaldo preventivo).",
            "Toda edición o eliminación queda registrada en la Auditoría visible por el Administrador.",
        ],
    },
]


class TopicGuideCard(QPushButton):
    """Tarjeta seleccionable estilo guía moderna (referencia Imagen 13)."""

    def __init__(self, idx: int, icon: str, titulo: str, subtitulo: str, parent=None):
        super().__init__(parent)
        self.idx = idx
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(98)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(12)

        lbl_icon = QLabel(icon)
        lbl_icon.setAlignment(Qt.AlignCenter)
        lbl_icon.setFixedSize(40, 40)
        lbl_icon.setStyleSheet(
            "background-color: #1D4ED8; color: #FFFFFF; border-radius: 8px; "
            "font-size: 18px; border: none;"
        )
        layout.addWidget(lbl_icon, 0, Qt.AlignTop)

        text_box = QVBoxLayout()
        text_box.setSpacing(4)
        lbl_t = QLabel(titulo)
        lbl_t.setWordWrap(True)
        lbl_t.setStyleSheet("color: #FFFFFF; font-size: 12px; font-weight: 900; background: transparent; border: none;")
        lbl_s = QLabel(subtitulo)
        lbl_s.setWordWrap(True)
        lbl_s.setStyleSheet("color: #94A3B8; font-size: 11px; font-weight: 600; background: transparent; border: none;")
        text_box.addWidget(lbl_t)
        text_box.addWidget(lbl_s)
        text_box.addStretch()
        layout.addLayout(text_box, 1)

        lbl_arrow = QLabel("›")
        lbl_arrow.setStyleSheet("color: #94A3B8; font-size: 20px; font-weight: 700; background: transparent; border: none;")
        layout.addWidget(lbl_arrow, 0, Qt.AlignVCenter)

        self.setStyleSheet("""
            TopicGuideCard {
                background-color: #111827;
                border: 1px solid #27272A;
                border-radius: 10px;
                text-align: left;
            }
            TopicGuideCard:hover {
                background-color: #182235;
                border: 1px solid #3B82F6;
            }
            TopicGuideCard:checked {
                background-color: #172554;
                border: 2px solid #38BDF8;
            }
        """)


class ManualView(QWidget):
    """
    Manual interactivo y guías de uso de LA PROVINCIAL (basado en la referencia visual Imagen 13):
    - Banner superior 'Tutoriales y guías'.
    - Selector '¿Qué deseas aprender?' con tarjetas por cada sección del programa.
    - Detalle inferior dinámico con fórmulas/atajos copiables y tarjetas paso a paso numeradas.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.topic_cards: List[TopicGuideCard] = []
        self.current_topic_idx = 0
        self._init_ui()
        self.select_topic(0)

    def _init_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background-color: #0A0A0A; border: none; }")

        container = QWidget()
        container.setStyleSheet("background-color: #0A0A0A;")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(18, 16, 18, 20)
        layout.setSpacing(14)

        # 1. Banner Hero estilo Imagen 13
        banner = QFrame()
        banner.setStyleSheet(
            "QFrame { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, "
            "stop:0 #1E3A8A, stop:0.55 #1D4ED8, stop:1 #0F172A); "
            "border-radius: 12px; border: 1px solid #3B82F6; }"
        )
        b_ly = QVBoxLayout(banner)
        b_ly.setContentsMargins(24, 18, 24, 18)
        b_ly.setSpacing(6)

        hdr_row = QHBoxLayout()
        lbl_badge_ico = QLabel("🎓")
        lbl_badge_ico.setAlignment(Qt.AlignCenter)
        lbl_badge_ico.setFixedSize(42, 42)
        lbl_badge_ico.setStyleSheet(
            "background-color: rgba(255, 255, 255, 0.16); color: #FFFFFF; "
            "border-radius: 8px; font-size: 20px; border: 1px solid rgba(255,255,255,0.25);"
        )
        hdr_row.addWidget(lbl_badge_ico)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        lbl_hero = QLabel("Tutoriales y guías — Manual del Sistema")
        lbl_hero.setStyleSheet("color: #FFFFFF; font-size: 21px; font-weight: 900; background: transparent; border: none;")
        lbl_sub = QLabel(
            "Selecciona una opción para ver instrucciones rápidas paso a paso y aprender a usar cada parte de LA PROVINCIAL."
        )
        lbl_sub.setWordWrap(True)
        lbl_sub.setStyleSheet("color: #DBEAFE; font-size: 12px; font-weight: 600; background: transparent; border: none;")
        title_col.addWidget(lbl_hero)
        title_col.addWidget(lbl_sub)
        hdr_row.addLayout(title_col, 1)
        b_ly.addLayout(hdr_row)
        layout.addWidget(banner)

        # 2. ¿Qué deseas aprender?
        lbl_q = QLabel("¿Qué deseas aprender?")
        lbl_q.setStyleSheet("color: #F8FAFC; font-size: 15px; font-weight: 900; padding-top: 2px;")
        layout.addWidget(lbl_q)

        grid = QGridLayout()
        grid.setSpacing(10)
        for idx, t in enumerate(MANUAL_TOPICS):
            card = TopicGuideCard(idx, t["icon"], t["titulo"], t["subtitulo"], self)
            card.clicked.connect(lambda _=False, i=idx: self.select_topic(i))
            self.topic_cards.append(card)
            grid.addWidget(card, idx // 3, idx % 3)
        layout.addLayout(grid)

        # 3. Cabecera del tema seleccionado
        sec_hdr = QHBoxLayout()
        self.lbl_topic_title = QLabel("")
        self.lbl_topic_title.setStyleSheet("color: #FFFFFF; font-size: 16px; font-weight: 900;")
        sec_hdr.addWidget(self.lbl_topic_title)
        sec_hdr.addStretch()

        self.lbl_topic_badge = QLabel("")
        self.lbl_topic_badge.setStyleSheet(
            "background-color: #172554; color: #60A5FA; border: 1px solid #1D4ED8; "
            "border-radius: 12px; padding: 4px 12px; font-size: 10px; font-weight: 900;"
        )
        sec_hdr.addWidget(self.lbl_topic_badge)
        layout.addLayout(sec_hdr)

        # 4. Cuadro de Reglas / Fórmulas rápidas con botón Copiar (similar a 'Direcciones de conexión')
        box_claves = QFrame()
        box_claves.setStyleSheet(
            "QFrame { background-color: #111827; border: 1px solid #27272A; border-radius: 10px; }"
        )
        ck_ly = QVBoxLayout(box_claves)
        ck_ly.setContentsMargins(16, 14, 16, 14)
        ck_ly.setSpacing(8)

        self.lbl_clave_titulo = QLabel("")
        self.lbl_clave_titulo.setStyleSheet("color: #F8FAFC; font-size: 13px; font-weight: 800; border: none;")
        self.lbl_clave_desc = QLabel("")
        self.lbl_clave_desc.setWordWrap(True)
        self.lbl_clave_desc.setStyleSheet("color: #94A3B8; font-size: 11px; border: none;")
        ck_ly.addWidget(self.lbl_clave_titulo)
        ck_ly.addWidget(self.lbl_clave_desc)

        self.clave_rows_layout = QVBoxLayout()
        self.clave_rows_layout.setSpacing(8)
        ck_ly.addLayout(self.clave_rows_layout)
        layout.addWidget(box_claves)

        # 5. Dos tarjetas lado a lado con pasos numerados (1, 2, 3, 4)
        cards_row = QHBoxLayout()
        cards_row.setSpacing(12)
        self.panel_izq = self._crear_panel_pasos()
        self.panel_der = self._crear_panel_pasos()
        cards_row.addWidget(self.panel_izq["frame"], 1)
        cards_row.addWidget(self.panel_der["frame"], 1)
        layout.addLayout(cards_row)

        layout.addStretch()
        scroll.setWidget(container)
        outer.addWidget(scroll)

    def _crear_panel_pasos(self) -> Dict[str, Any]:
        frame = QFrame()
        frame.setStyleSheet(
            "QFrame { background-color: #111827; border: 1px solid #27272A; border-radius: 10px; }"
        )
        ly = QVBoxLayout(frame)
        ly.setContentsMargins(16, 14, 16, 16)
        ly.setSpacing(10)

        lbl_t = QLabel("")
        lbl_t.setStyleSheet("color: #FFFFFF; font-size: 14px; font-weight: 900; border: none;")
        lbl_s = QLabel("")
        lbl_s.setStyleSheet("color: #94A3B8; font-size: 11px; font-weight: 600; border: none;")
        ly.addWidget(lbl_t)
        ly.addWidget(lbl_s)

        steps_box = QVBoxLayout()
        steps_box.setSpacing(8)
        ly.addLayout(steps_box)
        ly.addStretch()
        return {"frame": frame, "title": lbl_t, "sub": lbl_s, "steps_box": steps_box}

    @staticmethod
    def _clear_layout(ly):
        while ly.count():
            item = ly.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
            elif item.layout():
                ManualView._clear_layout(item.layout())

    def _poblar_pasos(self, panel: Dict[str, Any], titulo: str, sub: str, pasos: List[str]):
        panel["title"].setText(titulo)
        panel["sub"].setText(sub)
        box = panel["steps_box"]
        self._clear_layout(box)

        for n, txt in enumerate(pasos, start=1):
            row_w = QWidget()
            row_w.setStyleSheet("background: transparent; border: none;")
            rl = QHBoxLayout(row_w)
            rl.setContentsMargins(0, 2, 0, 2)
            rl.setSpacing(10)

            badge = QLabel(str(n))
            badge.setAlignment(Qt.AlignCenter)
            badge.setFixedSize(24, 24)
            badge.setStyleSheet(
                "background-color: #1D4ED8; color: #FFFFFF; font-weight: 900; "
                "font-size: 11px; border-radius: 12px; border: none;"
            )
            rl.addWidget(badge, 0, Qt.AlignTop)

            lbl = QLabel(txt)
            lbl.setWordWrap(True)
            lbl.setStyleSheet("color: #E2E8F0; font-size: 12px; font-weight: 500; border: none;")
            rl.addWidget(lbl, 1)
            box.addWidget(row_w)

    def select_topic(self, index: int):
        if index < 0 or index >= len(MANUAL_TOPICS):
            return
        self.current_topic_idx = index
        for i, card in enumerate(self.topic_cards):
            card.setChecked(i == index)

        t = MANUAL_TOPICS[index]
        self.lbl_topic_title.setText(f"{t['icon']}  {t['titulo'].title()}")
        self.lbl_topic_badge.setText(t["badge"])
        self.lbl_clave_titulo.setText(t["clave_titulo"])
        self.lbl_clave_desc.setText(t["clave_desc"])

        self._clear_layout(self.clave_rows_layout)
        for k_label, k_val in t["campos"]:
            lbl_k = QLabel(k_label.upper())
            lbl_k.setStyleSheet("color: #93C5FD; font-size: 10px; font-weight: 800; border: none;")
            self.clave_rows_layout.addWidget(lbl_k)

            row_f = QHBoxLayout()
            row_f.setSpacing(8)
            txt_field = QLineEdit(k_val)
            txt_field.setReadOnly(True)
            txt_field.setStyleSheet(
                "QLineEdit { background-color: #090D16; color: #F8FAFC; border: 1px solid #334155; "
                "border-radius: 6px; padding: 7px 10px; font-size: 12px; font-weight: 600; }"
            )
            btn_copy = QPushButton("📋 Copiar")
            btn_copy.setCursor(Qt.PointingHandCursor)
            btn_copy.setStyleSheet(
                "QPushButton { background-color: #2563EB; color: #FFFFFF; border-radius: 6px; "
                "padding: 7px 14px; font-weight: 800; font-size: 11px; border: none; } "
                "QPushButton:hover { background-color: #1D4ED8; }"
            )
            btn_copy.clicked.connect(lambda _=False, v=k_val: self._copiar_campo(v))
            row_f.addWidget(txt_field, 1)
            row_f.addWidget(btn_copy)
            self.clave_rows_layout.addLayout(row_f)

        self._poblar_pasos(
            self.panel_izq, t["bloque_izq_titulo"], t["bloque_izq_sub"], t["pasos_izq"]
        )
        self._poblar_pasos(
            self.panel_der, t["bloque_der_titulo"], t["bloque_der_sub"], t["pasos_der"]
        )

    def _copiar_campo(self, val: str):
        QApplication.clipboard().setText(val)
        ToastManager.show_success("📋 Guía rápida copiada al portapapeles", self)

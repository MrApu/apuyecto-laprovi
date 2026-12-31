from datetime import datetime
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QHeaderView, QLabel,
    QPushButton, QSplitter, QTabWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from models.local import LOCAL_NAMES, LOCAL_RESTAURANTE
from services.conciliacion_service import ConciliacionService
from views.components.toast import ToastManager


class ConciliacionView(QWidget):
    """
    Vista de Conciliación de Operaciones (Versión 2.0):
    - Compara tickets registrados vs ventas vs cobrados.
    - Identifica deudas pendientes activas (excluyendo anulados).
    - Compara ingresos y egresos por medio de pago: Efectivo vs Yape.
    - Detecta diferencias en los cierres diarios.
    """

    def __init__(self, service: Optional[ConciliacionService] = None, parent=None):
        super().__init__(parent)
        self.service = service or ConciliacionService()
        hoy = datetime.now()
        self.current_local = LOCAL_RESTAURANTE
        self.current_anio = hoy.year
        self.current_mes = hoy.month
        self.last_data = {}
        self._init_ui()
        self.cargar_datos()

    def set_local(self, local_id: str):
        self.current_local = local_id
        self.lbl_local.setText(f"📍 Sede: {LOCAL_NAMES.get(local_id, local_id.upper())}")
        self.cargar_datos()

    def set_periodo(self, anio: int, mes: int):
        self.current_anio = anio
        self.current_mes = mes
        self.lbl_title.setText(f"⚖️ CONCILIACIÓN DE OPERACIONES — {mes:02d}/{anio}")
        self.cargar_datos()

    @staticmethod
    def _crear_kpi_card(titulo: str, valor: str, sub: str, color: str) -> dict:
        card = QFrame()
        card.setStyleSheet(
            f"background: #141414; border: 1px solid #27272A; "
            f"border-left: 4px solid {color}; border-radius: 8px;"
        )
        ly = QVBoxLayout(card)
        ly.setContentsMargins(12, 10, 12, 10)
        ly.setSpacing(3)

        lbl_t = QLabel(titulo)
        lbl_t.setStyleSheet("color: #A1A1AA; font-size: 11px; font-weight: 700; border: none;")
        lbl_v = QLabel(valor)
        lbl_v.setStyleSheet(f"color: {color}; font-size: 18px; font-weight: 900; border: none;")
        lbl_s = QLabel(sub)
        lbl_s.setStyleSheet("color: #71717A; font-size: 10px; font-weight: 600; border: none;")

        ly.addWidget(lbl_t)
        ly.addWidget(lbl_v)
        ly.addWidget(lbl_s)
        return {"card": card, "val": lbl_v, "sub": lbl_s}

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # Header
        header = QHBoxLayout()
        self.lbl_title = QLabel(f"⚖️ CONCILIACIÓN DE OPERACIONES — {self.current_mes:02d}/{self.current_anio}")
        self.lbl_title.setStyleSheet("font-size: 18px; font-weight: 900; color: #FFFFFF;")
        header.addWidget(self.lbl_title)

        self.lbl_local = QLabel(f"📍 Sede: {LOCAL_NAMES.get(self.current_local, 'RESTAURANTE')}")
        self.lbl_local.setStyleSheet(
            "background: #18181B; color: #FFFFFF; border: 1px solid #DC2626; "
            "padding: 5px 10px; border-radius: 6px; font-weight: 800; font-size: 11px;"
        )
        header.addWidget(self.lbl_local)
        header.addStretch()

        btn_wa = QPushButton("📲 Copiar WhatsApp")
        btn_wa.setCursor(Qt.PointingHandCursor)
        btn_wa.setStyleSheet(
            "background-color: #047857; color: #FFFFFF; font-weight: 800; padding: 7px 14px; border-radius: 6px;"
        )
        btn_wa.clicked.connect(self._copiar_whatsapp)
        header.addWidget(btn_wa)

        btn_refresh = QPushButton("🔄 Recalcular Conciliación")
        btn_refresh.setCursor(Qt.PointingHandCursor)
        btn_refresh.setStyleSheet(
            "background-color: #DC2626; color: #FFFFFF; font-weight: 900; padding: 7px 14px; border-radius: 6px;"
        )
        btn_refresh.clicked.connect(self.cargar_datos)
        header.addWidget(btn_refresh)
        layout.addLayout(header)

        # 5 KPIs
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.kpi_ef = self._crear_kpi_card("💵 CAJA EFECTIVO ESPERADA", "S/ 0.00", "Ing EF - Egr EF", "#10B981")
        self.kpi_yp = self._crear_kpi_card("📱 CAJA YAPE ESPERADA", "S/ 0.00", "Ing YP - Egr YP", "#8B5CF6")
        self.kpi_tk = self._crear_kpi_card("🎫 TICKETS CAL vs VENTAS", "0 / 0", "Dif: 0 | Cobros: 0", "#EF4444")
        self.kpi_deuda = self._crear_kpi_card("🚨 DEUDAS ACTIVAS PEND.", "0 tk", "S/ 0.00 (0 policías)", "#F59E0B")
        self.kpi_diff = self._crear_kpi_card("⚖️ DIFERENCIAS DETECTADAS", "0", "Estado de cierres diarios", "#EF4444")

        for k in (self.kpi_ef, self.kpi_yp, self.kpi_tk, self.kpi_deuda, self.kpi_diff):
            kpi_row.addWidget(k["card"], 1)
        layout.addLayout(kpi_row)

        # Tabs
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(
            "QTabWidget::pane { border: 1px solid #27272A; background: #0E0E10; border-radius: 8px; } "
            "QTabBar::tab { background: #18181B; color: #A1A1AA; padding: 9px 18px; font-weight: 700; "
            "border-top-left-radius: 6px; border-top-right-radius: 6px; margin-right: 4px; } "
            "QTabBar::tab:selected { background: #DC2626; color: #FFFFFF; font-weight: 900; }"
        )

        # Tab 1: Cierres Diarios y Diferencias
        tab1 = QWidget()
        t1_ly = QVBoxLayout(tab1)
        t1_ly.setContentsMargins(10, 10, 10, 10)
        self.tbl_dias = QTableWidget()
        self.tbl_dias.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_dias.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl_dias.setAlternatingRowColors(True)
        self.tbl_dias.verticalHeader().setVisible(False)
        cols_dias = [
            "Fecha", "Día", "Tk Cal.", "Tk Vta.", "Dif. Tk",
            "Ing. EF", "Egr. EF", "Saldo EF",
            "Ing. YP", "Egr. YP", "Saldo YP",
            "Tapers", "Estado", "Observación / Diferencia"
        ]
        self.tbl_dias.setColumnCount(len(cols_dias))
        self.tbl_dias.setHorizontalHeaderLabels(cols_dias)
        hdr1 = self.tbl_dias.horizontalHeader()
        hdr1.setSectionResizeMode(QHeaderView.ResizeToContents)
        hdr1.setSectionResizeMode(13, QHeaderView.Stretch)
        t1_ly.addWidget(self.tbl_dias)
        self.tabs.addTab(tab1, "📅 Cierres Diarios y Diferencias")

        # Tab 2: Cuadre Efectivo vs Yape
        tab2 = QWidget()
        t2_ly = QVBoxLayout(tab2)
        t2_ly.setContentsMargins(10, 10, 10, 10)
        lbl_nota_medios = QLabel(
            "💡 Comparación directa de ingresos y egresos por canal de pago (Efectivo vs Yape), "
            "integrando Ventas Diarias, Cobranzas de Tickets, Tapers/Delivery y Egresos Operativos."
        )
        lbl_nota_medios.setWordWrap(True)
        lbl_nota_medios.setStyleSheet("color: #A1A1AA; font-size: 12px; padding-bottom: 6px;")
        t2_ly.addWidget(lbl_nota_medios)

        self.tbl_medios = QTableWidget()
        self.tbl_medios.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_medios.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl_medios.verticalHeader().setVisible(False)
        cols_m = ["Concepto", "Tipo", "💵 Efectivo (S/)", "📱 Yape (S/)", "🏦 Otros Medios (S/)", "Total Concepto (S/)"]
        self.tbl_medios.setColumnCount(len(cols_m))
        self.tbl_medios.setHorizontalHeaderLabels(cols_m)
        hdr2 = self.tbl_medios.horizontalHeader()
        hdr2.setSectionResizeMode(QHeaderView.ResizeToContents)
        hdr2.setSectionResizeMode(0, QHeaderView.Stretch)
        t2_ly.addWidget(self.tbl_medios)
        self.tabs.addTab(tab2, "💳 Cuadre Efectivo vs Yape")

        # Tab 3: Alertas y Deudores Pendientes
        tab3 = QWidget()
        t3_ly = QVBoxLayout(tab3)
        t3_ly.setContentsMargins(10, 10, 10, 10)
        splitter = QSplitter(Qt.Vertical)

        box_alertas = QWidget()
        ba_ly = QVBoxLayout(box_alertas)
        ba_ly.setContentsMargins(0, 0, 0, 4)
        lbl_a = QLabel("⚠️ Diferencias e Inconsistencias Detectadas en el Período")
        lbl_a.setStyleSheet("color: #FCA5A5; font-weight: 800; font-size: 13px;")
        ba_ly.addWidget(lbl_a)
        self.tbl_diferencias = QTableWidget()
        self.tbl_diferencias.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_diferencias.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl_diferencias.verticalHeader().setVisible(False)
        self.tbl_diferencias.setColumnCount(4)
        self.tbl_diferencias.setHorizontalHeaderLabels(["Fecha", "Severidad", "Tipo", "Detalle de Diferencia"])
        hdr3a = self.tbl_diferencias.horizontalHeader()
        hdr3a.setSectionResizeMode(QHeaderView.ResizeToContents)
        hdr3a.setSectionResizeMode(3, QHeaderView.Stretch)
        ba_ly.addWidget(self.tbl_diferencias)
        splitter.addWidget(box_alertas)

        box_deudores = QWidget()
        bd_ly = QVBoxLayout(box_deudores)
        bd_ly.setContentsMargins(0, 6, 0, 0)
        lbl_d = QLabel("🚨 Policías con Deudas Activas Pendientes (Saldo Real sin Anulados)")
        lbl_d.setStyleSheet("color: #FCD34D; font-weight: 800; font-size: 13px;")
        bd_ly.addWidget(lbl_d)
        self.tbl_deudores = QTableWidget()
        self.tbl_deudores.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_deudores.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl_deudores.verticalHeader().setVisible(False)
        self.tbl_deudores.setColumnCount(7)
        self.tbl_deudores.setHorizontalHeaderLabels(
            ["Código", "Apellidos y Nombres", "Área", "Tk Debe", "Tk Pagados", "Tk Pendientes", "Tapers Pend."]
        )
        hdr3b = self.tbl_deudores.horizontalHeader()
        hdr3b.setSectionResizeMode(QHeaderView.ResizeToContents)
        hdr3b.setSectionResizeMode(1, QHeaderView.Stretch)
        bd_ly.addWidget(self.tbl_deudores)
        splitter.addWidget(box_deudores)

        t3_ly.addWidget(splitter)
        self.tabs.addTab(tab3, "🔍 Diferencias y Deudores")

        layout.addWidget(self.tabs, 1)

    @staticmethod
    def _num_item(txt: str, color: str = "#E4E4E7", align=Qt.AlignRight | Qt.AlignVCenter, bold: bool = False) -> QTableWidgetItem:
        it = QTableWidgetItem(txt)
        it.setTextAlignment(align)
        it.setForeground(QColor(color))
        if bold:
            f = it.font()
            f.setBold(True)
            it.setFont(f)
        return it

    def cargar_datos(self):
        data = self.service.get_conciliacion_mensual(self.current_anio, self.current_mes, self.current_local)
        self.last_data = data
        rm = data["resumen_medios"]
        rt = data["resumen_tickets"]
        diffs = data["diferencias"]
        deudores = data["deudores_activos"]
        dias = data["dias_detalle"]

        # Update KPIs
        self.kpi_ef["val"].setText(f"S/ {rm['caja_efectivo_esperada']:,.2f}")
        self.kpi_ef["sub"].setText(
            f"Ing S/ {rm['ingresos_efectivo_total']:,.2f} - Egr S/ {rm['egresos_efectivo_total']:,.2f}"
        )

        self.kpi_yp["val"].setText(f"S/ {rm['caja_yape_esperada']:,.2f}")
        self.kpi_yp["sub"].setText(
            f"Ing S/ {rm['ingresos_yape_total']:,.2f} - Egr S/ {rm['egresos_yape_total']:,.2f}"
        )

        diff_tk = rt["diferencia_cal_vs_ventas"]
        self.kpi_tk["val"].setText(f"{rt['tickets_calendario']} / {rt['tickets_ventas']}")
        self.kpi_tk["sub"].setText(
            f"Dif Cal-Vta: {diff_tk:+d} | Cobrados mes: {rt['tickets_cobrados_mes']} tk"
        )

        self.kpi_deuda["val"].setText(f"{rt['deudores_pendientes_tickets']} tk · {rt.get('deudores_pendientes_tapers', 0)} tap")
        self.kpi_deuda["sub"].setText(
            f"Solo Tickets/Tapers ({rt['deudores_activos_count']} policías · No caja)"
        )

        n_diff = len(diffs)
        self.kpi_diff["val"].setText(str(n_diff))
        self.kpi_diff["val"].setStyleSheet(
            f"color: {'#10B981' if n_diff == 0 else '#EF4444'}; font-size: 18px; font-weight: 900; border: none;"
        )
        self.kpi_diff["sub"].setText("✅ Cierres cuadrados" if n_diff == 0 else f"⚠️ {n_diff} alertas encontradas")

        # Tab 1: Cierres Diarios
        self.tbl_dias.setRowCount(len(dias))
        for idx, d in enumerate(dias):
            has_alert = d["estado"] != "CUADRADO"
            self.tbl_dias.setItem(idx, 0, self._num_item(d["fecha"], "#FFFFFF", Qt.AlignCenter, True))
            self.tbl_dias.setItem(idx, 1, self._num_item(d["dia_semana"][:3].upper(), "#A1A1AA", Qt.AlignCenter))
            self.tbl_dias.setItem(idx, 2, self._num_item(str(d["tickets_calendario"]), "#F87171", Qt.AlignCenter))
            self.tbl_dias.setItem(idx, 3, self._num_item(str(d["tickets_ventas"]), "#FCA5A5", Qt.AlignCenter))

            dif_color = "#EF4444" if d["diff_tickets"] != 0 else "#71717A"
            self.tbl_dias.setItem(idx, 4, self._num_item(f"{d['diff_tickets']:+d}" if d["diff_tickets"] else "0", dif_color, Qt.AlignCenter, d["diff_tickets"] != 0))
            self.tbl_dias.setItem(idx, 5, self._num_item(f"{d['ingresos_efectivo']:,.2f}", "#10B981"))
            self.tbl_dias.setItem(idx, 6, self._num_item(f"{d['egresos_efectivo']:,.2f}", "#F87171"))
            self.tbl_dias.setItem(idx, 7, self._num_item(f"{d['saldo_efectivo']:,.2f}", "#34D399" if d["saldo_efectivo"] >= 0 else "#EF4444", bold=True))
            self.tbl_dias.setItem(idx, 8, self._num_item(f"{d['ingresos_yape']:,.2f}", "#A78BFA"))
            self.tbl_dias.setItem(idx, 9, self._num_item(f"{d['egresos_yape']:,.2f}", "#F87171"))
            self.tbl_dias.setItem(idx, 10, self._num_item(f"{d['saldo_yape']:,.2f}", "#C4B5FD" if d["saldo_yape"] >= 0 else "#EF4444", bold=True))
            self.tbl_dias.setItem(idx, 11, self._num_item(str(d["tapers_cant"]), "#FBBF24", Qt.AlignCenter))

            est_txt = "⚠️ DIFERENCIA" if has_alert else "✅ OK"
            est_color = "#F59E0B" if has_alert else "#10B981"
            self.tbl_dias.setItem(idx, 12, self._num_item(est_txt, est_color, Qt.AlignCenter, True))
            obs_txt = " | ".join(d["alertas"]) if d["alertas"] else "—"
            self.tbl_dias.setItem(idx, 13, self._num_item(obs_txt, "#FCD34D" if has_alert else "#71717A", Qt.AlignLeft | Qt.AlignVCenter))

        # Tab 2: Cuadre Efectivo vs Yape (cobranzas de tickets/tapers PNP no alteran caja)
        filas_medios = [
            ("Ventas Diarias del Local", "INGRESO (+)", rm["ventas_efectivo"], rm["ventas_yape"], 0.0, "#10B981"),
            ("Compensación Tickets/Tapers PNP (No caja)", "INFORMATIVO", 0.0, 0.0, 0.0, "#94A3B8"),
            ("Pagos Recibidos Tapers / Delivery", "INGRESO (+)", rm["tapers_efectivo"], rm["tapers_yape"], 0.0, "#6EE7B7"),
            ("TOTAL INGRESOS POR CANAL", "SUBTOTAL", rm["ingresos_efectivo_total"], rm["ingresos_yape_total"], 0.0, "#FFFFFF"),
            ("Egresos Operativos (Compras/Gastos/Pers.)", "EGRESO (-)", rm["egresos_operativos_efectivo"], rm["egresos_operativos_yape"], rm["egresos_operativos_otros"], "#F87171"),
            ("Gastos de Delivery", "EGRESO (-)", rm["gasto_delivery_efectivo"], rm["gasto_delivery_yape"], rm["gasto_delivery_otros"], "#FCA5A5"),
            ("TOTAL EGRESOS POR CANAL", "SUBTOTAL", rm["egresos_efectivo_total"], rm["egresos_yape_total"], round(rm["egresos_operativos_otros"] + rm["gasto_delivery_otros"], 2), "#FCA5A5"),
            ("SALDO ESPERADO EN CAJA / CUENTA", "RESULTADO", rm["caja_efectivo_esperada"], rm["caja_yape_esperada"], 0.0, "#FACC15"),
        ]
        self.tbl_medios.setRowCount(len(filas_medios))
        for idx, (concepto, tipo, ef, yp, ot, col) in enumerate(filas_medios):
            tot_row = round(ef + yp + ot, 2)
            is_tot = tipo in ("SUBTOTAL", "RESULTADO")
            self.tbl_medios.setItem(idx, 0, self._num_item(concepto, col, Qt.AlignLeft | Qt.AlignVCenter, is_tot))
            self.tbl_medios.setItem(idx, 1, self._num_item(tipo, col, Qt.AlignCenter, is_tot))
            self.tbl_medios.setItem(idx, 2, self._num_item(f"S/ {ef:,.2f}", col, bold=is_tot))
            self.tbl_medios.setItem(idx, 3, self._num_item(f"S/ {yp:,.2f}", col, bold=is_tot))
            self.tbl_medios.setItem(idx, 4, self._num_item(f"S/ {ot:,.2f}", "#A1A1AA", bold=is_tot))
            self.tbl_medios.setItem(idx, 5, self._num_item(f"S/ {tot_row:,.2f}", col, bold=True))

        # Tab 3a: Diferencias Detectadas
        self.tbl_diferencias.setRowCount(len(diffs))
        for idx, df in enumerate(diffs):
            sev = df.get("severidad", "ADVERTENCIA")
            sev_color = "#EF4444" if sev == "ERROR" else ("#F59E0B" if sev == "ADVERTENCIA" else "#F87171")
            self.tbl_diferencias.setItem(idx, 0, self._num_item(df["fecha"], "#FFFFFF", Qt.AlignCenter, True))
            self.tbl_diferencias.setItem(idx, 1, self._num_item(sev, sev_color, Qt.AlignCenter, True))
            self.tbl_diferencias.setItem(idx, 2, self._num_item(df["tipo"], "#A1A1AA", Qt.AlignCenter))
            self.tbl_diferencias.setItem(idx, 3, self._num_item(df["detalle"], "#E4E4E7", Qt.AlignLeft | Qt.AlignVCenter))

        # Tab 3b: Deudores Activos Pendientes
        self.tbl_deudores.setRowCount(len(deudores))
        for idx, d in enumerate(deudores):
            nombre = f"{d.apellidos}, {d.nombres}".strip(", ")
            self.tbl_deudores.setItem(idx, 0, self._num_item(d.codigo or "", "#A1A1AA", Qt.AlignCenter))
            self.tbl_deudores.setItem(idx, 1, self._num_item(nombre, "#FFFFFF", Qt.AlignLeft | Qt.AlignVCenter, True))
            self.tbl_deudores.setItem(idx, 2, self._num_item(d.area or "", "#A1A1AA", Qt.AlignCenter))
            self.tbl_deudores.setItem(idx, 3, self._num_item(str(d.tickets_debe_total), "#E4E4E7", Qt.AlignCenter))
            self.tbl_deudores.setItem(idx, 4, self._num_item(str(d.tickets_pago_total), "#10B981", Qt.AlignCenter))
            tap_p = int(getattr(d, "saldo_tapers_debe", 0) or 0)
            self.tbl_deudores.setItem(idx, 5, self._num_item(str(d.saldo_tickets_debe), "#F59E0B", Qt.AlignCenter, True))
            self.tbl_deudores.setItem(idx, 6, self._num_item(f"{tap_p} tap" if tap_p > 0 else "0", "#FBBF24", Qt.AlignCenter, bold=tap_p > 0))

    def _copiar_whatsapp(self):
        if not self.last_data:
            self.cargar_datos()
        d = self.last_data
        rm = d["resumen_medios"]
        rt = d["resumen_tickets"]
        txt = (
            f"⚖️ *CONCILIACIÓN OPERATIVA — {d['local_nombre']} ({d['mes']:02d}/{d['anio']})*\n"
            f"────────────────────\n"
            f"💵 *EFECTIVO ESPERADO:* S/ {rm['caja_efectivo_esperada']:,.2f}\n"
            f"   • Ingresos EF: S/ {rm['ingresos_efectivo_total']:,.2f} | Egresos EF: S/ {rm['egresos_efectivo_total']:,.2f}\n"
            f"📱 *YAPE ESPERADO:* S/ {rm['caja_yape_esperada']:,.2f}\n"
            f"   • Ingresos YP: S/ {rm['ingresos_yape_total']:,.2f} | Egresos YP: S/ {rm['egresos_yape_total']:,.2f}\n"
            f"🎫 *TICKETS:* Cal={rt['tickets_calendario']} | Vta={rt['tickets_ventas']} | Dif={rt['diferencia_cal_vs_ventas']:+d}\n"
            f"🚨 *DEUDAS PENDIENTES (SOLO TK/TAP):* {rt['deudores_pendientes_tickets']} tk · {rt.get('deudores_pendientes_tapers', 0)} tap ({rt['deudores_activos_count']} policías)\n"
            f"📦 *TAPERS ENVIADOS:* {rt['tapers_enviados']} u.\n"
            f"⚠️ *DIFERENCIAS DETECTADAS:* {len(d['diferencias'])}"
        )
        QApplication.clipboard().setText(txt)
        ToastManager.show_success("📋 Conciliación copiada al portapapeles para WhatsApp", self)

from datetime import datetime
from typing import Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QHeaderView, QFrame, QMessageBox, QApplication
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont

from models.local import LOCAL_RESTAURANTE, LOCAL_NAMES
from services.taper_delivery_service import TaperDeliveryService
from services.auth_service import AuthService
from views.dialogs.taper_delivery_dialog import TaperDeliveryDialog
from views.dialogs.motivo_dialog import MotivoDialog
from views.components.toast import ToastManager


class TapersDeliveryView(QWidget):
    """
    Módulo de Tapers y Delivery:
    - Conteo diario de tapers enviados.
    - Pagos recibidos de los tapers/delivery separados en Efectivo y Yape.
    - Gasto realizado en delivery y su medio de pago (Efectivo o Yape).
    - Edición y anulación auditada con PIN de Encargado/Administrador.
    """
    def __init__(self, service: Optional[TaperDeliveryService] = None, parent=None):
        super().__init__(parent)
        self.service = service or TaperDeliveryService()
        self.auth_service = AuthService(db=self.service.repo.db)
        hoy = datetime.now()
        self.current_local = LOCAL_RESTAURANTE
        self.current_anio = hoy.year
        self.current_mes = hoy.month
        self.registros = []
        self._init_ui()
        self.cargar_datos()

    def set_local(self, local_id: str):
        self.current_local = local_id
        self.lbl_local.setText(f"📍 Sede: {LOCAL_NAMES.get(local_id, local_id.upper())}")
        self.cargar_datos()

    def set_periodo(self, anio: int, mes: int):
        self.current_anio = anio
        self.current_mes = mes
        self.lbl_title.setText(f"📦 CONTROL DE TAPERS Y DELIVERY — {mes:02d}/{anio}")
        self.cargar_datos()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        self.lbl_title = QLabel(f"📦 CONTROL DE TAPERS Y DELIVERY — {self.current_mes:02d}/{self.current_anio}")
        self.lbl_title.setStyleSheet("font-size: 18px; font-weight: 900; color: #FFFFFF;")
        header.addWidget(self.lbl_title)

        self.lbl_local = QLabel(f"📍 Sede: {LOCAL_NAMES.get(self.current_local, 'RESTAURANTE')}")
        self.lbl_local.setStyleSheet("background: #18181B; color: #FFFFFF; border: 1px solid #DC2626; padding: 5px 10px; border-radius: 6px; font-weight: 800; font-size: 11px;")
        header.addWidget(self.lbl_local)
        header.addStretch()

        btn_wa = QPushButton("📲 Copiar WhatsApp")
        btn_wa.setCursor(Qt.PointingHandCursor)
        btn_wa.setStyleSheet("background-color: #047857; color: #FFFFFF; font-weight: 800; padding: 7px 14px; border-radius: 6px;")
        btn_wa.clicked.connect(self._copiar_whatsapp)
        header.addWidget(btn_wa)

        btn_add = QPushButton("➕ Registrar Tapers / Delivery")
        btn_add.setCursor(Qt.PointingHandCursor)
        btn_add.setStyleSheet("background-color: #DC2626; color: #FFFFFF; font-weight: 900; padding: 7px 14px; border-radius: 6px;")
        btn_add.clicked.connect(self._on_agregar)
        header.addWidget(btn_add)

        btn_edit = QPushButton("✏️ Editar")
        btn_edit.setCursor(Qt.PointingHandCursor)
        btn_edit.setStyleSheet("background-color: #18181B; color: #FFFFFF; border: 1px solid #3F3F46; font-weight: 700; padding: 7px 12px; border-radius: 6px;")
        btn_edit.clicked.connect(self._on_editar)
        header.addWidget(btn_edit)

        btn_anular = QPushButton("⛔ Anular")
        btn_anular.setCursor(Qt.PointingHandCursor)
        btn_anular.setStyleSheet("background-color: #271214; color: #FCA5A5; border: 1px solid #7F1D1D; font-weight: 700; padding: 7px 12px; border-radius: 6px;")
        btn_anular.clicked.connect(self._on_anular)
        header.addWidget(btn_anular)

        layout.addLayout(header)

        # 5 KPIs
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.card_tapers = self._create_kpi("TAPERS ENVIADOS", "0", "#38BDF8")
        self.card_efectivo = self._create_kpi("PAGOS EFECTIVO (TAPERS)", "S/ 0.00", "#10B981")
        self.card_yape = self._create_kpi("PAGOS YAPE (TAPERS)", "S/ 0.00", "#A855F7")
        self.card_gasto = self._create_kpi("GASTO DELIVERY (EF / YP)", "S/ 0.00", "#F59E0B")
        self.card_neto = self._create_kpi("BALANCE TAPERS / DELIVERY", "S/ 0.00", "#FFFFFF")

        for c in (self.card_tapers, self.card_efectivo, self.card_yape, self.card_gasto, self.card_neto):
            kpi_row.addWidget(c)
        layout.addLayout(kpi_row)

        self.table = QTableWidget()
        headers = [
            "ID", "Fecha", "Sede", "Tapers Enviados", "Cobro Efectivo",
            "Cobro Yape", "Total Cobrado", "Gasto Delivery", "Pago del Gasto",
            "Detalle / Motivo", "Estado"
        ]
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setColumnHidden(0, True)
        for c in range(1, len(headers) - 2):
            self.table.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(9, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(10, QHeaderView.ResizeToContents)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.cellDoubleClicked.connect(lambda r, c: self._on_editar())
        layout.addWidget(self.table)

    def _create_kpi(self, title: str, val: str, color: str) -> QFrame:
        w = QFrame()
        w.setStyleSheet(f"background: #141414; border: 1px solid #262626; border-left: 4px solid {color}; border-radius: 8px; padding: 6px;")
        l = QVBoxLayout(w)
        l.setContentsMargins(10, 6, 10, 6)
        l.setSpacing(2)
        lt = QLabel(title)
        lt.setStyleSheet("color: #94A3B8; font-size: 10px; font-weight: 800;")
        lv = QLabel(val)
        lv.setObjectName("val")
        lv.setStyleSheet(f"color: {color}; font-size: 16px; font-weight: 900;")
        l.addWidget(lt)
        l.addWidget(lv)
        return w

    @staticmethod
    def _set_kpi(card: QFrame, text: str):
        lbl = card.findChild(QLabel, "val")
        if lbl:
            lbl.setText(text)

    def cargar_datos(self):
        self.registros = self.service.get_mes(self.current_anio, self.current_mes, self.current_local, incluir_anulados=True)
        res = self.service.get_resumen_mes(self.current_anio, self.current_mes, self.current_local)

        self._set_kpi(self.card_tapers, f"{res['total_tapers']:,} unid.")
        self._set_kpi(self.card_efectivo, f"S/ {res['pago_efectivo']:,.2f}")
        self._set_kpi(self.card_yape, f"S/ {res['pago_yape']:,.2f}")
        self._set_kpi(
            self.card_gasto,
            f"S/ {res['gasto_delivery']:,.2f} (EF {res['gasto_delivery_efectivo']:,.0f} | YP {res['gasto_delivery_yape']:,.0f})"
        )
        signo = "+" if res["balance_neto"] > 0 else ""
        self._set_kpi(self.card_neto, f"{signo}S/ {res['balance_neto']:,.2f}")

        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(self.registros))
        for r, item in enumerate(self.registros):
            es_anulado = (item.estado == "ANULADO")
            self.table.setItem(r, 0, QTableWidgetItem(str(item.id or "")))
            self.table.setItem(r, 1, QTableWidgetItem(item.fecha))
            self.table.setItem(r, 2, QTableWidgetItem(LOCAL_NAMES.get(item.local_id, item.local_id)))

            it_tap = QTableWidgetItem(str(item.cantidad_tapers))
            it_tap.setTextAlignment(Qt.AlignCenter)
            it_tap.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table.setItem(r, 3, it_tap)

            self.table.setItem(r, 4, QTableWidgetItem(f"S/ {item.pago_efectivo:,.2f}"))
            self.table.setItem(r, 5, QTableWidgetItem(f"S/ {item.pago_yape:,.2f}"))

            it_cob = QTableWidgetItem(f"S/ {item.total_cobrado:,.2f}")
            it_cob.setForeground(QColor("#10B981") if not es_anulado else QColor("#94A3B8"))
            it_cob.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table.setItem(r, 6, it_cob)

            self.table.setItem(r, 7, QTableWidgetItem(f"S/ {item.gasto_delivery:,.2f}"))
            self.table.setItem(r, 8, QTableWidgetItem(item.medio_pago_gasto))

            det_parts = [item.descripcion] if item.descripcion else []
            if item.motivo_modificacion:
                det_parts.append(f"[Motivo: {item.motivo_modificacion}]")
            self.table.setItem(r, 9, QTableWidgetItem(" | ".join(det_parts) or "-"))

            it_est = QTableWidgetItem("⛔ ANULADO" if es_anulado else "✅ ACTIVO")
            it_est.setForeground(QColor("#F87171") if es_anulado else QColor("#10B981"))
            it_est.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(r, 10, it_est)
        self.table.setUpdatesEnabled(True)

    def _on_agregar(self):
        dlg = TaperDeliveryDialog(self, anio=self.current_anio, mes=self.current_mes, local_id=self.current_local)
        if dlg.exec():
            reg = dlg.get_registro()
            actor = AuthService.get_active_user(self.service.repo.db)
            ok, msg, _ = self.service.registrar_envio(reg, usuario=actor.username, rol=actor.rol)
            if ok:
                ToastManager.show_success(msg, self)
                self.cargar_datos()
            else:
                QMessageBox.warning(self, "Error", msg)

    def _get_selected_id(self) -> Optional[int]:
        row = self.table.currentRow()
        if row < 0:
            return None
        it = self.table.item(row, 0)
        return int(it.text()) if it and it.text() else None

    def _on_editar(self):
        reg_id = self._get_selected_id()
        if not reg_id:
            QMessageBox.information(self, "Atención", "Seleccione un registro de tapers/delivery para editar.")
            return
        actual = self.service.repo.get_by_id(reg_id)
        if not actual or actual.estado == "ANULADO":
            QMessageBox.warning(self, "No Editable", "No se puede editar un registro ANULADO.")
            return

        actor = self.auth_service.require_permission(self, "editar_registros", f"Editar registro Tapers/Delivery #{reg_id}")
        if not actor:
            return

        dlg = TaperDeliveryDialog(self, anio=self.current_anio, mes=self.current_mes, local_id=actual.local_id, registro=actual)
        if dlg.exec():
            mod = dlg.get_registro()
            ok, msg = self.service.actualizar_envio(mod, motivo=dlg.get_motivo(), usuario=actor.username, rol=actor.rol)
            if ok:
                ToastManager.show_success(msg, self)
                self.cargar_datos()
            else:
                QMessageBox.warning(self, "Error", msg)

    def _on_anular(self):
        reg_id = self._get_selected_id()
        if not reg_id:
            QMessageBox.information(self, "Atención", "Seleccione un registro de tapers/delivery para anular.")
            return
        actual = self.service.repo.get_by_id(reg_id)
        if not actual or actual.estado == "ANULADO":
            QMessageBox.warning(self, "Aviso", "Este registro ya está ANULADO.")
            return

        actor = self.auth_service.require_permission(self, "anular_registros", f"Anular registro Tapers/Delivery #{reg_id}")
        if not actor:
            return

        dlg = MotivoDialog(
            titulo=f"⛔ Anular Tapers/Delivery #{reg_id}",
            descripcion=f"¿Anular envío de {actual.cantidad_tapers} tapers ({actual.fecha}, cobrado S/ {actual.total_cobrado:.2f})?",
            color="#DC2626",
            parent=self
        )
        if dlg.exec():
            ok, msg = self.service.anular_envio(reg_id, motivo=dlg.get_motivo(), usuario=actor.username, rol=actor.rol)
            if ok:
                ToastManager.show_success(msg, self)
                self.cargar_datos()
            else:
                QMessageBox.warning(self, "Error", msg)

    def _copiar_whatsapp(self):
        res = self.service.get_resumen_mes(self.current_anio, self.current_mes, self.current_local)
        sede = LOCAL_NAMES.get(self.current_local, self.current_local.upper())
        signo = "+" if res["balance_neto"] > 0 else ""
        txt = (
            f"📦 *CONTROL DE TAPERS Y DELIVERY — {sede}*\n"
            f"📅 *Período:* {self.current_mes:02d}/{self.current_anio}\n"
            f"───────────────────────────\n"
            f"🍱 *Tapers Enviados:* {res['total_tapers']:,} unidades\n"
            f"💵 *Pagos en Efectivo:* S/ {res['pago_efectivo']:,.2f}\n"
            f"📱 *Pagos en Yape:* S/ {res['pago_yape']:,.2f}\n"
            f"💰 *Total Cobrado Tapers:* S/ {res['total_cobrado']:,.2f}\n"
            f"───────────────────────────\n"
            f"🛵 *Gasto Delivery Total:* S/ {res['gasto_delivery']:,.2f}\n"
            f"  • Pagado en Efectivo: S/ {res['gasto_delivery_efectivo']:,.2f}\n"
            f"  • Pagado en Yape: S/ {res['gasto_delivery_yape']:,.2f}\n"
            f"⚖️ *BALANCE NETO DELIVERY:* {signo}S/ {res['balance_neto']:,.2f}\n"
            f"🌟 *LA PROVINCIAL* — Control de Tapers y Delivery"
        )
        QApplication.clipboard().setText(txt)
        ToastManager.show_success("Resumen de Tapers y Delivery copiado para WhatsApp", self)

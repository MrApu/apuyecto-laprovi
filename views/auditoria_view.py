import json
from typing import Optional, List
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QHeaderView, QComboBox, QLineEdit, QSplitter, QTextEdit, QFrame
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont

from models.auditoria import Auditoria
from models.local import LOCAL_NAMES
from repositories.auditoria_repository import AuditoriaRepository


class AuditoriaView(QWidget):
    """
    Módulo de Auditoría Completa (Versión 2.0):
    Permite rastrear quién creó o modificó cada registro, qué información cambió (Antes vs Después),
    cuándo ocurrió y el motivo de la modificación.
    """
    def __init__(self, audit_repo: Optional[AuditoriaRepository] = None, parent=None):
        super().__init__(parent)
        self.audit_repo = audit_repo or AuditoriaRepository()
        self.registros: List[Auditoria] = []
        self._init_ui()
        self.cargar_datos()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        header = QHBoxLayout()
        lbl = QLabel("🛡️ AUDITORÍA COMPLETA Y TRAZABILIDAD")
        lbl.setStyleSheet("font-size: 18px; font-weight: 900; color: #FFFFFF;")
        header.addWidget(lbl)
        header.addStretch()

        btn_ref = QPushButton("🔄 Actualizar")
        btn_ref.setCursor(Qt.PointingHandCursor)
        btn_ref.setStyleSheet("background-color: #18181B; color: #FFFFFF; border: 1px solid #3F3F46; font-weight: 700; padding: 6px 14px; border-radius: 6px;")
        btn_ref.clicked.connect(self.cargar_datos)
        header.addWidget(btn_ref)
        layout.addLayout(header)

        # Filtros
        filt = QHBoxLayout()
        self.txt_buscar = QLineEdit()
        self.txt_buscar.setPlaceholderText("🔍 Buscar por usuario, motivo, acción o detalle...")
        self.txt_buscar.textChanged.connect(self.cargar_datos)
        filt.addWidget(self.txt_buscar, 2)

        self.cmb_entidad = QComboBox()
        for label, val in [
            ("Todas las Entidades", "TODAS"),
            ("Ventas Diarias", "ventas_diarias"),
            ("Tickets Diarios", "tickets_diarios"),
            ("Cobranzas / Cuentas", "policias_cuentas_tickets"),
            ("Tapers y Delivery", "tapers_delivery"),
            ("Compras", "compras"),
            ("Gastos", "gastos"),
            ("Pagos Personal", "pagos_personal"),
            ("Vales", "vales_policias"),
            ("Usuarios y Seguridad", "usuarios"),
            ("Sistema y Backups", "sistema"),
        ]:
            self.cmb_entidad.addItem(label, val)
        self.cmb_entidad.currentIndexChanged.connect(self.cargar_datos)
        filt.addWidget(self.cmb_entidad, 1)

        layout.addLayout(filt)

        splitter = QSplitter(Qt.Vertical)

        self.table = QTableWidget()
        headers = ["Fecha / Hora", "Usuario", "Rol", "Acción", "Entidad", "Sede", "Motivo", "Resumen"]
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        for c in range(len(headers) - 2):
            self.table.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(7, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._on_row_selected)
        splitter.addWidget(self.table)

        # Inspector JSON Antes vs Después
        diff_box = QFrame()
        diff_box.setStyleSheet("background-color: #111827; border: 1px solid #1F2937; border-radius: 8px; padding: 8px;")
        dl = QVBoxLayout(diff_box)
        dl.setSpacing(6)
        self.lbl_inspector = QLabel("🔍 Seleccione un evento de auditoría para ver el detalle completo (Antes vs Después):")
        self.lbl_inspector.setStyleSheet("color: #F87171; font-size: 12px; font-weight: 800;")
        dl.addWidget(self.lbl_inspector)

        cols = QHBoxLayout()
        self.txt_antes = QTextEdit()
        self.txt_antes.setReadOnly(True)
        self.txt_antes.setMaximumHeight(130)
        self.txt_antes.setStyleSheet("background-color: #09090B; color: #FCA5A5; border: 1px solid #3F3F46; font-family: Consolas; font-size: 11px;")
        cols.addWidget(self.txt_antes)

        self.txt_despues = QTextEdit()
        self.txt_despues.setReadOnly(True)
        self.txt_despues.setMaximumHeight(130)
        self.txt_despues.setStyleSheet("background-color: #09090B; color: #6EE7B7; border: 1px solid #3F3F46; font-family: Consolas; font-size: 11px;")
        cols.addWidget(self.txt_despues)
        dl.addLayout(cols)

        splitter.addWidget(diff_box)
        splitter.setSizes([440, 170])
        layout.addWidget(splitter, 1)

    def cargar_datos(self):
        ent = self.cmb_entidad.currentData() or "TODAS"
        busq = self.txt_buscar.text().strip() or None
        self.registros = self.audit_repo.get_recientes(limit=300, entidad=ent, busqueda=busq)

        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(self.registros))
        for r, a in enumerate(self.registros):
            self.table.setItem(r, 0, QTableWidgetItem(a.fecha or "-"))
            it_u = QTableWidgetItem(a.usuario or "USUARIO")
            it_u.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table.setItem(r, 1, it_u)
            self.table.setItem(r, 2, QTableWidgetItem(a.rol or "SISTEMA"))

            it_acc = QTableWidgetItem(a.accion)
            it_acc.setFont(QFont("Segoe UI", 9, QFont.Bold))
            if "ANULAR" in a.accion or "ELIMINAR" in a.accion or "INVALIDO" in a.accion:
                it_acc.setForeground(QColor("#F87171"))
            elif "EDITAR" in a.accion or "MODIFICAR" in a.accion or "ACTUALIZAR" in a.accion:
                it_acc.setForeground(QColor("#FBBF24"))
            else:
                it_acc.setForeground(QColor("#34D399"))
            self.table.setItem(r, 3, it_acc)

            self.table.setItem(r, 4, QTableWidgetItem(f"{a.entidad} #{a.entidad_id or '-'}"))
            sede = LOCAL_NAMES.get(a.local_id, a.local_id or "-") if a.local_id else "-"
            self.table.setItem(r, 5, QTableWidgetItem(sede))
            self.table.setItem(r, 6, QTableWidgetItem(a.motivo or "-"))
            self.table.setItem(r, 7, QTableWidgetItem(a.detalles or "-"))
        self.table.setUpdatesEnabled(True)

    @staticmethod
    def _pretty_json(raw: Optional[str]) -> str:
        if not raw:
            return "(Sin registro)"
        try:
            obj = json.loads(raw)
            return json.dumps(obj, indent=2, ensure_ascii=False)
        except Exception:
            return raw

    def _on_row_selected(self):
        row = self.table.currentRow()
        if 0 <= row < len(self.registros):
            a = self.registros[row]
            self.lbl_inspector.setText(
                f"🔍 {a.accion} en {a.entidad} (#{a.entidad_id or '-'}) · Usuario: {a.usuario} ({a.rol}) · Motivo: {a.motivo or 'N/A'}"
            )
            self.txt_antes.setPlainText("ANTES:\n" + self._pretty_json(a.datos_anteriores))
            self.txt_despues.setPlainText("DESPUÉS:\n" + self._pretty_json(a.datos_nuevos))

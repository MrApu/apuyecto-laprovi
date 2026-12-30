from typing import List, Optional, Dict, Any
from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QColor, QFont, QGuiApplication
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QLineEdit,
    QCheckBox, QSpinBox, QDateEdit, QButtonGroup, QFrame,
    QWidget, QMessageBox, QAbstractItemView
)

from models.cuenta_ticket import ResumenCuentaPolicia
from services.cuenta_ticket_service import CuentaTicketService
from services.auth_service import AuthService
from views.styles.theme import ARROW_QSS


class CobrarDeudoresDialog(QDialog):
    """
    Lista interactiva de deudores activos para señalar quiénes están pagando ahora
    y marcar si compensan Tickets, Tapers o ambos.
    Modalidad exclusiva con Tickets / Compensación de deuda anterior (sin otro tipo de cobro).
    """

    def __init__(
        self,
        cuenta_service: Optional[CuentaTicketService] = None,
        precio_menu: float = 12.0,
        precio_taper: float = 1.0,
        fecha_inicial: Optional[str] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.cuenta_service = cuenta_service or CuentaTicketService()
        self.precio_menu = float(precio_menu or 12.0)
        self.precio_taper = float(precio_taper if precio_taper is not None else 1.0)
        self.fecha_inicial = fecha_inicial
        self.pagos_registrados: int = 0

        self.deudores: List[ResumenCuentaPolicia] = []
        self._row_states: Dict[int, Dict[str, Any]] = {}
        self._row_widgets: List[Dict[str, Any]] = []
        self._active_chip = "TODOS"

        self.setWindowTitle("🎫 Cobrar Deudas (Lista de Deudores — Compensación con Tickets)")
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen:
            avail = screen.availableGeometry()
            self.setMinimumSize(min(820, int(avail.width() * 0.88)), min(520, int(avail.height() * 0.82)))
            self.resize(min(1020, int(avail.width() * 0.88)), min(680, int(avail.height() * 0.84)))
        else:
            self.resize(940, 620)
        self.setStyleSheet("""
            QDialog { background-color: #0A0A0A; color: #FFFFFF; }
            QLabel { color: #E4E4E7; font-size: 12px; }
            QLineEdit, QSpinBox, QDateEdit {
                background-color: #18181B; color: #FFFFFF;
                border: 1px solid #3F3F46; border-radius: 6px;
                padding: 5px 8px; font-size: 12px;
            }
            QLineEdit:focus, QSpinBox:focus, QDateEdit:focus { border: 1px solid #10B981; }
            QTableWidget {
                background-color: #111827; color: #F8FAFC;
                gridline-color: #1F2937; border: 1px solid #27272A; border-radius: 8px;
            }
        """ + ARROW_QSS)

        self._init_ui()
        self._cargar_deudores()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        # Banner superior explicativo
        banner = QFrame()
        banner.setStyleSheet(
            "QFrame { background-color: #111827; border-left: 4px solid #10B981; "
            "border-radius: 6px; padding: 8px; }"
        )
        b_lay = QVBoxLayout(banner)
        b_lay.setContentsMargins(10, 6, 10, 6)
        b_lay.setSpacing(2)

        lbl_t = QLabel("🎫 Lista de Deudores Activos — Señalar Quién Paga (Ticket y/o Taper)")
        lbl_t.setStyleSheet("color: #FFFFFF; font-size: 15px; font-weight: 900; border: none;")
        b_lay.addWidget(lbl_t)

        lbl_s = QLabel(
            "El pago es exclusivamente con tickets / devolución y se compensa automáticamente contra la deuda anterior. "
            "Marca el casillero de cada efectivo que paga y señala si liquida Ticket, Taper o ambos."
        )
        lbl_s.setWordWrap(True)
        lbl_s.setStyleSheet("color: #A7F3D0; font-size: 11px; font-weight: 600; border: none;")
        b_lay.addWidget(lbl_s)
        layout.addWidget(banner)

        # Controles de filtro y fecha
        bar = QHBoxLayout()
        bar.setSpacing(8)

        self.txt_buscar = QLineEdit()
        self.txt_buscar.setPlaceholderText("🔎 Buscar deudor por apellido, nombre o código...")
        self.txt_buscar.textChanged.connect(self._render_tabla)
        bar.addWidget(self.txt_buscar, 2)

        self.chip_group = QButtonGroup(self)
        self.chip_group.setExclusive(True)
        self.chip_btns = {}
        for idx, (lbl, key) in enumerate([
            ("Todos", "TODOS"),
            ("Deben Tickets", "TICKETS"),
            ("Deben Tapers", "TAPERS"),
        ]):
            btn = QPushButton(lbl)
            btn.setCheckable(True)
            btn.setChecked(key == "TODOS")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet("""
                QPushButton { background: #18181B; color: #A1A1AA; border: 1px solid #3F3F46; border-radius: 12px; padding: 5px 11px; font-weight: 700; font-size: 11px; }
                QPushButton:checked { background: #10B981; color: #FFFFFF; border-color: #34D399; }
            """)
            btn.clicked.connect(lambda _c=False, k=key: self._on_chip(k))
            self.chip_group.addButton(btn, idx)
            self.chip_btns[key] = btn
            bar.addWidget(btn)

        bar.addWidget(QLabel("Fecha pago:"))
        self.dt_fecha = QDateEdit()
        self.dt_fecha.setCalendarPopup(True)
        self.dt_fecha.setDisplayFormat("yyyy-MM-dd")
        if self.fecha_inicial:
            d_ini = QDate.fromString(self.fecha_inicial, "yyyy-MM-dd")
            self.dt_fecha.setDate(d_ini if d_ini.isValid() else QDate.currentDate())
        else:
            self.dt_fecha.setDate(QDate.currentDate())
        bar.addWidget(self.dt_fecha)

        self.btn_marcar_visibles = QPushButton("☑️ Marcar visibles")
        self.btn_marcar_visibles.setCursor(Qt.PointingHandCursor)
        self.btn_marcar_visibles.setStyleSheet("background: #27272A; color: #FFFFFF; border-radius: 6px; padding: 5px 10px; font-weight: 700; font-size: 11px;")
        self.btn_marcar_visibles.clicked.connect(lambda: self._toggle_visibles(True))
        bar.addWidget(self.btn_marcar_visibles)

        self.btn_desmarcar_todos = QPushButton("☐ Limpiar")
        self.btn_desmarcar_todos.setCursor(Qt.PointingHandCursor)
        self.btn_desmarcar_todos.setStyleSheet("background: #27272A; color: #E4E4E7; border-radius: 6px; padding: 5px 10px; font-weight: 700; font-size: 11px;")
        self.btn_desmarcar_todos.clicked.connect(lambda: self._toggle_visibles(False))
        bar.addWidget(self.btn_desmarcar_todos)

        layout.addLayout(bar)

        # Tabla de deudores con checkboxes por fila para Ticket / Taper
        self.tbl_deudores = QTableWidget(0, 7)
        self.tbl_deudores.setHorizontalHeaderLabels([
            "Cobrar", "Código", "Policía (Apellidos y Nombres)", "Debe Actual",
            "Pagar Tickets", "Pagar Tapers", "Saldo Luego"
        ])
        self.tbl_deudores.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_deudores.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl_deudores.verticalHeader().setVisible(False)
        self.tbl_deudores.verticalHeader().setDefaultSectionSize(38)
        self.tbl_deudores.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tbl_deudores.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tbl_deudores.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.tbl_deudores.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tbl_deudores.horizontalHeader().setSectionResizeMode(4, QHeaderView.Fixed)
        self.tbl_deudores.setColumnWidth(4, 155)
        self.tbl_deudores.horizontalHeader().setSectionResizeMode(5, QHeaderView.Fixed)
        self.tbl_deudores.setColumnWidth(5, 150)
        self.tbl_deudores.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeToContents)
        layout.addWidget(self.tbl_deudores, 1)

        # Footer con resumen vivo y botón de cobro
        footer = QHBoxLayout()
        footer.setSpacing(10)

        self.lbl_resumen = QLabel("0 efectivos marcados para compensar deuda")
        self.lbl_resumen.setStyleSheet("color: #34D399; font-weight: 800; font-size: 12px;")
        footer.addWidget(self.lbl_resumen, 1)

        btn_cancel = QPushButton("Cancelar")
        btn_cancel.setCursor(Qt.PointingHandCursor)
        btn_cancel.setStyleSheet("background-color: #27272A; color: #FFFFFF; border-radius: 6px; padding: 8px 16px; font-weight: 700;")
        btn_cancel.clicked.connect(self.reject)
        footer.addWidget(btn_cancel)

        self.btn_confirmar = QPushButton("🎫 Registrar Pagos Marcados (Compensar Deuda)")
        self.btn_confirmar.setCursor(Qt.PointingHandCursor)
        self.btn_confirmar.setStyleSheet(
            "background-color: #059669; color: #FFFFFF; border: 1px solid #34D399; "
            "border-radius: 6px; padding: 8px 18px; font-weight: 900; font-size: 13px;"
        )
        self.btn_confirmar.clicked.connect(self._registrar_cobros)
        footer.addWidget(self.btn_confirmar)
        layout.addLayout(footer)

    def _on_chip(self, key: str):
        self._active_chip = key
        self._render_tabla()

    def _cargar_deudores(self):
        self.deudores = self.cuenta_service.get_deudores_activos()
        self._row_states.clear()
        for d in self.deudores:
            tk_d = max(0, int(d.saldo_tickets_debe or 0))
            tap_d = max(0, int(getattr(d, "saldo_tapers_debe", 0) or 0))
            self._row_states[d.policia_id] = {
                "checked": False,
                "pay_tk": tk_d > 0,
                "qty_tk": tk_d if tk_d > 0 else 0,
                "pay_tap": tap_d > 0,
                "qty_tap": tap_d if tap_d > 0 else 0,
            }
        self._render_tabla()

    def _render_tabla(self):
        q = (self.txt_buscar.text() or "").strip().lower()
        filtrados: List[ResumenCuentaPolicia] = []
        cnt_tk = 0
        cnt_tap = 0

        for d in self.deudores:
            tk_d = max(0, int(d.saldo_tickets_debe or 0))
            tap_d = max(0, int(getattr(d, "saldo_tapers_debe", 0) or 0))
            if tk_d > 0:
                cnt_tk += 1
            if tap_d > 0:
                cnt_tap += 1

            if q:
                txt = f"{d.codigo} {d.apellidos} {d.nombres} {d.area}".lower()
                if q not in txt:
                    continue
            if self._active_chip == "TICKETS" and tk_d <= 0:
                continue
            if self._active_chip == "TAPERS" and tap_d <= 0:
                continue
            filtrados.append(d)

        self.chip_btns["TODOS"].setText(f"Todos ({len(self.deudores)})")
        self.chip_btns["TICKETS"].setText(f"Deben Tickets ({cnt_tk})")
        self.chip_btns["TAPERS"].setText(f"Deben Tapers ({cnt_tap})")

        self._row_widgets = []
        self.tbl_deudores.setUpdatesEnabled(False)
        self.tbl_deudores.setRowCount(len(filtrados))

        for r, d in enumerate(filtrados):
            pid = d.policia_id
            st = self._row_states[pid]
            tk_d = max(0, int(d.saldo_tickets_debe or 0))
            tap_d = max(0, int(getattr(d, "saldo_tapers_debe", 0) or 0))

            # Col 0: Cobrar checkbox
            w_chk = QWidget()
            l_chk = QHBoxLayout(w_chk)
            l_chk.setContentsMargins(0, 0, 0, 0)
            l_chk.setAlignment(Qt.AlignCenter)
            chk_cob = QCheckBox()
            chk_cob.setChecked(bool(st["checked"]))
            l_chk.addWidget(chk_cob)
            self.tbl_deudores.setCellWidget(r, 0, w_chk)

            # Col 1, 2, 3
            it_cod = QTableWidgetItem(d.codigo or "-")
            it_cod.setData(Qt.UserRole, pid)
            self.tbl_deudores.setItem(r, 1, it_cod)

            it_nom = QTableWidgetItem(f"{d.apellidos}, {d.nombres}")
            it_nom.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            self.tbl_deudores.setItem(r, 2, it_nom)

            parts_debe = []
            if tk_d > 0:
                parts_debe.append(f"{tk_d} tk")
            if tap_d > 0:
                parts_debe.append(f"{tap_d} tap")
            it_deb = QTableWidgetItem(" · ".join(parts_debe) or "0")
            it_deb.setForeground(QColor("#FCA5A5"))
            it_deb.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            self.tbl_deudores.setItem(r, 3, it_deb)

            # Col 4: Pagar Tickets ([✓] + spin)
            w_tk = QWidget()
            l_tk = QHBoxLayout(w_tk)
            l_tk.setContentsMargins(4, 2, 4, 2)
            l_tk.setSpacing(4)
            chk_tk = QCheckBox("Tk")
            chk_tk.setChecked(bool(st["pay_tk"]) and st["qty_tk"] > 0)
            spn_tk = QSpinBox()
            spn_tk.setRange(0, max(999, tk_d + 50))
            spn_tk.setValue(int(st["qty_tk"]))
            spn_tk.setSuffix(" tk")
            spn_tk.setFixedWidth(78)
            l_tk.addWidget(chk_tk)
            l_tk.addWidget(spn_tk)
            self.tbl_deudores.setCellWidget(r, 4, w_tk)

            # Col 5: Pagar Tapers ([✓] + spin)
            w_tap = QWidget()
            l_tap = QHBoxLayout(w_tap)
            l_tap.setContentsMargins(4, 2, 4, 2)
            l_tap.setSpacing(4)
            chk_tap = QCheckBox("Tap")
            chk_tap.setChecked(bool(st["pay_tap"]) and st["qty_tap"] > 0)
            spn_tap = QSpinBox()
            spn_tap.setRange(0, max(999, tap_d + 50))
            spn_tap.setValue(int(st["qty_tap"]))
            spn_tap.setSuffix(" tap")
            spn_tap.setFixedWidth(78)
            l_tap.addWidget(chk_tap)
            l_tap.addWidget(spn_tap)
            self.tbl_deudores.setCellWidget(r, 5, w_tap)

            # Col 6: Saldo Luego
            it_luego = QTableWidgetItem("")
            it_luego.setTextAlignment(Qt.AlignCenter)
            self.tbl_deudores.setItem(r, 6, it_luego)

            row_ctx = {
                "policia": d,
                "chk_cob": chk_cob,
                "chk_tk": chk_tk,
                "spn_tk": spn_tk,
                "chk_tap": chk_tap,
                "spn_tap": spn_tap,
                "item_luego": it_luego,
            }
            self._row_widgets.append(row_ctx)

            chk_cob.toggled.connect(lambda checked, ctx=row_ctx: self._on_row_cob_toggled(ctx, checked))
            chk_tk.toggled.connect(lambda checked, ctx=row_ctx: self._on_item_chk_toggled(ctx, "tk", checked))
            chk_tap.toggled.connect(lambda checked, ctx=row_ctx: self._on_item_chk_toggled(ctx, "tap", checked))
            spn_tk.valueChanged.connect(lambda val, ctx=row_ctx: self._on_item_val_changed(ctx, "tk", val))
            spn_tap.valueChanged.connect(lambda val, ctx=row_ctx: self._on_item_val_changed(ctx, "tap", val))

            self._sync_row_preview(row_ctx)

        self.tbl_deudores.setUpdatesEnabled(True)
        self._actualizar_resumen_global()

    def _on_row_cob_toggled(self, ctx: dict, checked: bool):
        d = ctx["policia"]
        st = self._row_states[d.policia_id]
        st["checked"] = bool(checked)
        if checked:
            # Al marcar Cobrar, activar automáticamente lo que adeuda si estaba en 0
            tk_d = max(0, int(d.saldo_tickets_debe or 0))
            tap_d = max(0, int(getattr(d, "saldo_tapers_debe", 0) or 0))
            if tk_d > 0 and ctx["spn_tk"].value() == 0:
                ctx["spn_tk"].blockSignals(True)
                ctx["spn_tk"].setValue(tk_d)
                ctx["spn_tk"].blockSignals(False)
                st["qty_tk"] = tk_d
            if ctx["spn_tk"].value() > 0:
                ctx["chk_tk"].blockSignals(True)
                ctx["chk_tk"].setChecked(True)
                ctx["chk_tk"].blockSignals(False)
                st["pay_tk"] = True

            if tap_d > 0 and ctx["spn_tap"].value() == 0:
                ctx["spn_tap"].blockSignals(True)
                ctx["spn_tap"].setValue(tap_d)
                ctx["spn_tap"].blockSignals(False)
                st["qty_tap"] = tap_d
            if ctx["spn_tap"].value() > 0:
                ctx["chk_tap"].blockSignals(True)
                ctx["chk_tap"].setChecked(True)
                ctx["chk_tap"].blockSignals(False)
                st["pay_tap"] = True
        self._sync_row_preview(ctx)
        self._actualizar_resumen_global()

    def _on_item_chk_toggled(self, ctx: dict, kind: str, checked: bool):
        d = ctx["policia"]
        st = self._row_states[d.policia_id]
        spn = ctx["spn_tk"] if kind == "tk" else ctx["spn_tap"]
        debe_def = max(0, int(d.saldo_tickets_debe or 0)) if kind == "tk" else max(0, int(getattr(d, "saldo_tapers_debe", 0) or 0))

        if checked and spn.value() <= 0:
            spn.blockSignals(True)
            spn.setValue(debe_def if debe_def > 0 else 1)
            spn.blockSignals(False)

        if kind == "tk":
            st["pay_tk"] = bool(checked)
            st["qty_tk"] = spn.value() if checked else 0
        else:
            st["pay_tap"] = bool(checked)
            st["qty_tap"] = spn.value() if checked else 0

        if checked and not ctx["chk_cob"].isChecked():
            ctx["chk_cob"].blockSignals(True)
            ctx["chk_cob"].setChecked(True)
            ctx["chk_cob"].blockSignals(False)
            st["checked"] = True
        elif not ctx["chk_tk"].isChecked() and not ctx["chk_tap"].isChecked() and ctx["chk_cob"].isChecked():
            ctx["chk_cob"].blockSignals(True)
            ctx["chk_cob"].setChecked(False)
            ctx["chk_cob"].blockSignals(False)
            st["checked"] = False

        self._sync_row_preview(ctx)
        self._actualizar_resumen_global()

    def _on_item_val_changed(self, ctx: dict, kind: str, val: int):
        d = ctx["policia"]
        st = self._row_states[d.policia_id]
        chk_item = ctx["chk_tk"] if kind == "tk" else ctx["chk_tap"]
        chk_item.blockSignals(True)
        chk_item.setChecked(val > 0)
        chk_item.blockSignals(False)

        if kind == "tk":
            st["pay_tk"] = val > 0
            st["qty_tk"] = val
        else:
            st["pay_tap"] = val > 0
            st["qty_tap"] = val

        if val > 0 and not ctx["chk_cob"].isChecked():
            ctx["chk_cob"].blockSignals(True)
            ctx["chk_cob"].setChecked(True)
            ctx["chk_cob"].blockSignals(False)
            st["checked"] = True

        self._sync_row_preview(ctx)
        self._actualizar_resumen_global()

    def _sync_row_preview(self, ctx: dict):
        d = ctx["policia"]
        st = self._row_states[d.policia_id]
        tk_d = max(0, int(d.saldo_tickets_debe or 0))
        tap_d = max(0, int(getattr(d, "saldo_tapers_debe", 0) or 0))

        if not st["checked"]:
            ctx["item_luego"].setText("Sin marcar")
            ctx["item_luego"].setForeground(QColor("#71717A"))
            return

        pag_tk = ctx["spn_tk"].value() if ctx["chk_tk"].isChecked() else 0
        pag_tap = ctx["spn_tap"].value() if ctx["chk_tap"].isChecked() else 0
        rem_tk = tk_d - pag_tk
        rem_tap = tap_d - pag_tap

        if rem_tk <= 0 and rem_tap <= 0:
            ctx["item_luego"].setText("✅ Al día")
            ctx["item_luego"].setForeground(QColor("#10B981"))
        else:
            parts = []
            if rem_tk > 0:
                parts.append(f"{rem_tk} tk")
            if rem_tap > 0:
                parts.append(f"{rem_tap} tap")
            ctx["item_luego"].setText(f"Queda: {' · '.join(parts)}")
            ctx["item_luego"].setForeground(QColor("#F59E0B"))

    def _toggle_visibles(self, mark: bool):
        for ctx in self._row_widgets:
            ctx["chk_cob"].setChecked(mark)

    def _actualizar_resumen_global(self):
        sel_pols = 0
        tot_tk = 0
        tot_tap = 0
        for d in self.deudores:
            st = self._row_states.get(d.policia_id)
            if not st or not st["checked"]:
                continue
            qt = int(st["qty_tk"] or 0) if st["pay_tk"] else 0
            qtp = int(st["qty_tap"] or 0) if st["pay_tap"] else 0
            if qt > 0 or qtp > 0:
                sel_pols += 1
                tot_tk += qt
                tot_tap += qtp
        self.lbl_resumen.setText(
            f"Marcados: {sel_pols} deudor(es) · {tot_tk} ticket(s) · {tot_tap} taper(s) (compensación exclusiva con Tickets)"
        )

    def _registrar_cobros(self):
        # Sincronizar valores desde spinboxes visibles por si quedaron sin blur
        for ctx in self._row_widgets:
            ctx["spn_tk"].interpretText()
            ctx["spn_tap"].interpretText()
            d = ctx["policia"]
            st = self._row_states[d.policia_id]
            st["pay_tk"] = ctx["chk_tk"].isChecked()
            st["qty_tk"] = ctx["spn_tk"].value() if st["pay_tk"] else 0
            st["pay_tap"] = ctx["chk_tap"].isChecked()
            st["qty_tap"] = ctx["spn_tap"].value() if st["pay_tap"] else 0

        a_procesar = []
        for d in self.deudores:
            st = self._row_states.get(d.policia_id)
            if not st or not st["checked"]:
                continue
            qt = int(st["qty_tk"] or 0) if st["pay_tk"] else 0
            qtp = int(st["qty_tap"] or 0) if st["pay_tap"] else 0
            if qt > 0 or qtp > 0:
                a_procesar.append((d, qt, qtp))

        if not a_procesar:
            QMessageBox.warning(
                self,
                "Sin selección",
                "Marca al menos un deudor de la lista y señala si cancela Tickets y/o Tapers.",
            )
            return

        fecha_pago = self.dt_fecha.date().toString("yyyy-MM-dd")
        actor = AuthService.get_active_user(self.cuenta_service.repo.db)
        user_name = actor.username if actor else "USUARIO"
        user_rol = actor.rol if actor else "PERSONAL"

        procesados = 0
        for d, qt, qtp in a_procesar:
            monto_eq = round(qt * self.precio_menu + qtp * self.precio_taper, 2)
            parts = []
            if qt > 0:
                parts.append(f"{qt} ticket(s)")
            if qtp > 0:
                parts.append(f"{qtp} taper(s)")
            obs = f"Compensación deuda anterior ({' + '.join(parts)})"
            ok, msg, _ = self.cuenta_service.registrar_pago(
                policia_id=d.policia_id,
                fecha=fecha_pago,
                cantidad_tickets=qt,
                monto_total=monto_eq,
                medio_pago="TICKETS",
                observacion=obs,
                usuario=user_name,
                rol=user_rol,
                cantidad_tapers=qtp,
            )
            if not ok:
                QMessageBox.warning(self, "Error al registrar pago", f"{d.apellidos}: {msg}")
                return
            procesados += 1

        self.pagos_registrados = procesados
        self.accept()

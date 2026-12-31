import calendar
from datetime import datetime, date, timedelta
from typing import Optional, List, Dict, Any

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QComboBox, QMessageBox,
    QFrame, QScrollArea, QDialog, QSizePolicy, QButtonGroup, QSpinBox,
    QLineEdit, QStackedWidget, QApplication
)
from PySide6.QtCore import Qt, Signal, QPoint
from PySide6.QtGui import QColor, QFont, QCursor

from models.ticket import TicketDiario, DIAS_SEMANA_ES
from models.vale import Vale
from models.local import LOCAL_RESTAURANTE, LOCAL_NAMES
from services.ticket_service import TicketService
from services.venta_service import VentaService
from services.mes_service import MesService
from services.cuenta_ticket_service import CuentaTicketService
from services.taper_delivery_service import TaperDeliveryService
from repositories.configuracion_repository import ConfiguracionRepository
from views.components.toast import ToastManager
from views.components.cobranzas_panel import CobranzasPanel
from views.dialogs.dia_ticket_dialog import DiaTicketDialog
from views.control_tapers_view import ControlTapersView
from controllers.access_controller import AccessController
from views.dialogs.configuracion_dialog import ConfiguracionPolicialDialog
from views.dialogs.grafica_policial_dialog import GraficaPolicialDialog
from views.dialogs.historial_cobranzas_dialog import HistorialCobranzasDialog
from views.dialogs.whatsapp_diario_dialog import WhatsAppDiarioDialog


class FloatingTicketHoverPopup(QFrame):
    """
    Modal flotante (hover) en Calendario de Tickets similar al Calendario Financiero:
    - Muestra desglose diario de tickets (Para Unidad, En Local, Total).
    - Muestra resumen de vales (Entregados, Canjeados, Restantes).
    - Muestra quiénes DEBEN tickets (pendientes vía FIFO; si pagan otro día se eliminan automáticamente)
      y quiénes PAGARON en ese día.
    - Se posiciona de forma segura dentro de los bordes disponibles de la pantalla sin cortarse.
    """
    def __init__(self, parent=None):
        super().__init__(parent, Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setObjectName("MiniTicketReport")
        self.setStyleSheet("""
            QFrame#MiniTicketReport {
                background-color: #0F172A;
                border: 2px solid #DC2626;
                border-radius: 10px;
                padding: 12px;
            }
        """)

        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(14, 12, 14, 12)
        self.layout.setSpacing(5)

        self.lbl_fecha = QLabel()
        self.lbl_fecha.setStyleSheet("color: #FFFFFF; font-size: 13px; font-weight: 900;")
        self.lbl_sede = QLabel()
        self.lbl_sede.setStyleSheet("color: #94A3B8; font-size: 11px; font-weight: 700;")
        self.layout.addWidget(self.lbl_fecha)
        self.layout.addWidget(self.lbl_sede)
        self.layout.addWidget(self._divider())

        lbl_tk_hdr = QLabel("🎫 CONSUMO DE TICKETS POLICIALES")
        lbl_tk_hdr.setStyleSheet("color: #F87171; font-size: 11px; font-weight: 800;")
        self.layout.addWidget(lbl_tk_hdr)

        self.lbl_unidad = QLabel()
        self.lbl_local = QLabel()
        self.lbl_tot_tk = QLabel()
        self.lbl_unidad.setStyleSheet("color: #CBD5E1; font-size: 11px;")
        self.lbl_local.setStyleSheet("color: #CBD5E1; font-size: 11px;")
        self.lbl_tot_tk.setStyleSheet("color: #F87171; font-size: 12px; font-weight: 900;")
        self.layout.addWidget(self.lbl_unidad)
        self.layout.addWidget(self.lbl_local)
        self.layout.addWidget(self.lbl_tot_tk)
        self.layout.addWidget(self._divider())

        lbl_val_hdr = QLabel("🎟️ CONTROL DE VALES")
        lbl_val_hdr.setStyleSheet("color: #F59E0B; font-size: 11px; font-weight: 800;")
        self.layout.addWidget(lbl_val_hdr)
        self.lbl_vales = QLabel()
        self.lbl_vales.setStyleSheet("color: #E2E8F0; font-size: 11px; font-weight: 700;")
        self.layout.addWidget(self.lbl_vales)

        self.lbl_tapers_dia = QLabel()
        self.lbl_tapers_dia.setStyleSheet("color: #FBBF24; font-size: 11px; font-weight: 700;")
        self.lbl_tapers_dia.setWordWrap(True)
        self.layout.addWidget(self.lbl_tapers_dia)
        self.layout.addWidget(self._divider())

        lbl_deb_hdr = QLabel("💰 COBRANZAS Y DEUDAS ACTIVAS")
        lbl_deb_hdr.setStyleSheet("color: #F87171; font-size: 11px; font-weight: 800;")
        self.layout.addWidget(lbl_deb_hdr)

        self.lbl_deben_dia = QLabel()
        self.lbl_deben_dia.setStyleSheet("color: #FCA5A5; font-size: 11px; font-weight: 700;")
        self.lbl_deben_dia.setWordWrap(True)
        self.layout.addWidget(self.lbl_deben_dia)

        self.lbl_pagaron_dia = QLabel()
        self.lbl_pagaron_dia.setStyleSheet("color: #34D399; font-size: 11px; font-weight: 700;")
        self.lbl_pagaron_dia.setWordWrap(True)
        self.layout.addWidget(self.lbl_pagaron_dia)

        self.lbl_deudores_globales = QLabel()
        self.lbl_deudores_globales.setStyleSheet("color: #FBBF24; font-size: 10px; font-weight: 700; padding-top: 2px;")
        self.lbl_deudores_globales.setWordWrap(True)
        self.layout.addWidget(self.lbl_deudores_globales)

        self.lbl_obs = QLabel()
        self.lbl_obs.setStyleSheet("color: #94A3B8; font-size: 10px; font-style: italic;")
        self.lbl_obs.setWordWrap(True)
        self.layout.addWidget(self.lbl_obs)

        lbl_hint = QLabel("💡 Doble clic en el día para editar tickets y vales")
        lbl_hint.setStyleSheet("color: #64748B; font-size: 9px; font-style: italic; padding-top: 3px;")
        self.layout.addWidget(lbl_hint)

    def _divider(self) -> QFrame:
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("background-color: #1E293B; max-height: 1px; border: none;")
        return line

    def set_data(
        self,
        td: TicketDiario,
        vale: Optional[Vale],
        sede_name: str,
        deben_dia: List[Dict[str, Any]],
        pagaron_dia: List[Dict[str, Any]],
        deudores_globales: List[Any],
        es_hoy: bool = False,
        taper_info: Optional[Dict[str, Any]] = None
    ):
        hoy_tag = "  [HOY]" if es_hoy else ""
        try:
            dt = datetime.strptime(td.fecha, "%Y-%m-%d")
            self.lbl_fecha.setText(f"📅 {td.dia_semana.upper()} {dt.day:02d}/{dt.month:02d}/{dt.year}{hoy_tag}")
        except Exception:
            self.lbl_fecha.setText(f"📅 {td.fecha}{hoy_tag}")
        self.lbl_sede.setText(f"📍 Sede: {sede_name.upper()}")

        self.lbl_unidad.setText(f"  👮 Para Unidad: {td.para_unidad} tickets")
        self.lbl_local.setText(f"  🍽️ En Local: {td.local} tickets")
        self.lbl_tot_tk.setText(f"  ➜ TOTAL TICKETS DÍA: {td.total_policias}")

        v_ent = vale.vales_entregados if vale else 0
        v_canj = vale.vales_consumidos if vale else (td.vales_policiales or 0)
        saldo_v = v_ent - v_canj
        signo_v = "+" if saldo_v > 0 else ""
        self.lbl_vales.setText(f"  📤 Entregados: {v_ent}  |  📥 Canjeados: {v_canj}  |  ⚖️ Restantes: {signo_v}{saldo_v}")

        ti = taper_info or {}
        c_tap = int(ti.get("cantidad_tapers", 0) or 0)
        t_ef = float(ti.get("pago_efectivo", 0.0) or 0.0)
        t_yp = float(ti.get("pago_yape", 0.0) or 0.0)
        t_del = float(ti.get("gasto_delivery", 0.0) or 0.0)
        t_med = ti.get("medio_pago_gasto", "EFECTIVO")
        if c_tap > 0 or t_ef > 0 or t_yp > 0 or t_del > 0:
            self.lbl_tapers_dia.setText(
                f"  📦 Tapers: {c_tap} u. | EF S/ {t_ef:,.2f} · Yape S/ {t_yp:,.2f} | Deliv: S/ {t_del:,.2f} ({t_med})"
            )
            self.lbl_tapers_dia.setVisible(True)
        else:
            self.lbl_tapers_dia.setVisible(False)

        if deben_dia:
            tot_tk_deb = sum(int(d.get("tickets", 0) or 0) for d in deben_dia)
            tot_tap_deb = sum(int(d.get("tapers", 0) or 0) for d in deben_dia)
            pol_deb_cnt = len({d.get("policia_id") for d in deben_dia if d.get("policia_id") is not None}) or len(deben_dia)
            items_txt = []
            for d in deben_dia[:5]:
                dtk = int(d.get("tickets", 0) or 0)
                dtap = int(d.get("tapers", 0) or 0)
                sub_parts = []
                if dtk > 0:
                    sub_parts.append(f"{dtk} tk")
                if dtap > 0:
                    sub_parts.append(f"{dtap} tap")
                items_txt.append(f"{d['nombre']} ({' + '.join(sub_parts) or '0'})")
            txt_deb = ", ".join(items_txt)
            if len(deben_dia) > 5:
                txt_deb += f" y {len(deben_dia) - 5} más..."
            tap_sum = f" + {tot_tap_deb} tap" if tot_tap_deb > 0 else ""
            self.lbl_deben_dia.setText(f"  🔴 Deben este día ({tot_tk_deb} tk{tap_sum} / {pol_deb_cnt} pol.): {txt_deb}")
        else:
            self.lbl_deben_dia.setText("  🟢 Deben este día: Ningún deudor pendiente")

        if pagaron_dia:
            tot_tk_pag = sum(int(p.get("tickets", 0) or 0) for p in pagaron_dia)
            tot_tap_pag = sum(int(p.get("tapers", 0) or 0) for p in pagaron_dia)
            pol_pag_cnt = len({p.get("policia_id") for p in pagaron_dia if p.get("policia_id") is not None}) or len(pagaron_dia)
            pag_parts = []
            for p in pagaron_dia[:5]:
                ptk = int(p.get("tickets", 0) or 0)
                ptap = int(p.get("tapers", 0) or 0)
                sub_p = []
                if ptk > 0:
                    sub_p.append(f"{ptk} tk")
                if ptap > 0:
                    sub_p.append(f"{ptap} tap")
                pag_parts.append(f"{p['nombre']} ({' + '.join(sub_p) or '0'})")
            txt_pag = ", ".join(pag_parts)
            if len(pagaron_dia) > 5:
                txt_pag += f" y {len(pagaron_dia) - 5} más..."
            tap_pag_sum = f" + {tot_tap_pag} tap" if tot_tap_pag > 0 else ""
            self.lbl_pagaron_dia.setText(f"  🎫 Compensaron con tickets este día ({tot_tk_pag} tk{tap_pag_sum} / {pol_pag_cnt} pol.): {txt_pag}")
        else:
            self.lbl_pagaron_dia.setText("  🎫 Compensaron con tickets este día: Ninguno")

        if deudores_globales:
            parts_g = []
            for p in deudores_globales[:4]:
                stap = getattr(p, "saldo_tapers_debe", 0)
                if stap > 0:
                    parts_g.append(f"{p.apellidos} ({p.saldo_tickets_debe} tk · {stap} tap)")
                else:
                    parts_g.append(f"{p.apellidos} ({p.saldo_tickets_debe} tk)")
            resumen_g = ", ".join(parts_g)
            if len(deudores_globales) > 4:
                resumen_g += f" +{len(deudores_globales) - 4} más"
            self.lbl_deudores_globales.setText(f"  ⚠️ Total deudores pendientes actuales ({len(deudores_globales)}): {resumen_g}")
            self.lbl_deudores_globales.setVisible(True)
        else:
            self.lbl_deudores_globales.setVisible(False)

        if td.observacion:
            self.lbl_obs.setText(f"📝 Obs: {td.observacion}")
            self.lbl_obs.setVisible(True)
        else:
            self.lbl_obs.setVisible(False)

        self.setMinimumWidth(340)
        self.setMaximumWidth(420)
        self.adjustSize()


class DiaTicketGridCell(QFrame):
    """
    Celda de día en la cuadrícula del calendario de tickets.
    - Señala el día actual ('HOY').
    - Muestra badge de deudores pendientes en la fecha (desaparece al pagar).
    - Muestra modal flotante seguro al pasar el mouse.
    """
    doubleClicked = Signal(str)
    clicked = Signal(str)

    def __init__(
        self,
        ticket_diario: Optional[TicketDiario] = None,
        vale: Optional[Vale] = None,
        dia_num: int = 0,
        es_otro_mes: bool = False,
        es_hoy: bool = False,
        sede_name: str = "RESTAURANTE",
        deben_dia: Optional[List[Dict[str, Any]]] = None,
        pagaron_dia: Optional[List[Dict[str, Any]]] = None,
        deudores_globales: Optional[List[Any]] = None,
        popup: Optional[FloatingTicketHoverPopup] = None,
        parent=None,
        taper_info: Optional[Dict[str, Any]] = None
    ):
        super().__init__(parent)
        self.ticket_diario = ticket_diario
        self.vale = vale
        self.taper_info = taper_info or {}
        self.dia_num = dia_num
        self.es_otro_mes = es_otro_mes
        self.es_hoy = es_hoy
        self.sede_name = sede_name
        self.deben_dia = deben_dia or []
        self.pagaron_dia = pagaron_dia or []
        self.deudores_globales = deudores_globales or []
        self.popup = popup
        self.setCursor(QCursor(Qt.PointingHandCursor) if not es_otro_mes else QCursor(Qt.ArrowCursor))
        self._init_ui()

    def _init_ui(self):
        self.setMinimumHeight(110)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(4)

        if self.es_otro_mes:
            self.setStyleSheet("""
                QFrame {
                    background-color: #080C14;
                    border: 1px dashed #1E293B;
                    border-radius: 8px;
                    opacity: 0.3;
                }
            """)
            lbl_empty = QLabel(str(self.dia_num) if self.dia_num > 0 else "")
            lbl_empty.setStyleSheet("color: #334155; font-size: 13px; font-weight: bold;")
            layout.addWidget(lbl_empty)
            layout.addStretch()
            return

        td = self.ticket_diario
        vl = self.vale
        tot = td.total_policias if td else 0
        v_ent = vl.vales_entregados if vl else 0
        v_canj = vl.vales_consumidos if vl else (td.vales_policiales if td else 0)
        has_vales = (v_ent > 0 or v_canj > 0)
        c_tap = int(self.taper_info.get("cantidad_tapers", 0) or 0)
        cob_tap = float(self.taper_info.get("total_cobrado", 0.0) or 0.0)
        has_tapers = (c_tap > 0 or cob_tap > 0 or float(self.taper_info.get("gasto_delivery", 0.0) or 0.0) > 0)
        has_obs = bool(td.observacion and td.observacion.strip()) if td else False

        if self.es_hoy:
            border_color = "#DC2626"
            bg_color = "#1F1215"
            border_width = "2px"
        elif self.deben_dia:
            border_color = "#EF4444"
            bg_color = "#170F14"
            border_width = "1px"
        elif tot > 0 or has_tapers:
            border_color = "#EF4444" if tot >= 20 else ("#F59E0B" if has_tapers and tot == 0 else "#991B1B")
            bg_color = "#141114"
            border_width = "1px"
        else:
            border_color = "#27272A"
            bg_color = "#0C0C0E"
            border_width = "1px"

        self.default_style = f"""
            DiaTicketGridCell {{
                background-color: {bg_color};
                border: {border_width} solid {border_color};
                border-radius: 8px;
            }}
        """
        self.hover_style = """
            DiaTicketGridCell {
                background-color: #271214;
                border: 2px solid #DC2626;
                border-radius: 8px;
            }
        """
        self.setStyleSheet(self.default_style)

        # Header of cell: Day number, weekday, HOY pill
        header_l = QHBoxLayout()
        header_l.setContentsMargins(0, 0, 0, 0)
        header_l.setSpacing(4)

        lbl_day = QLabel(str(self.dia_num))
        lbl_day.setStyleSheet("font-size: 15px; font-weight: 900; color: #F8FAFC;")
        header_l.addWidget(lbl_day)

        if td:
            lbl_sem = QLabel(td.dia_semana[:3].upper())
            is_weekend = td.dia_semana.lower() in ("sábado", "domingo", "sabado")
            sem_color = "#F59E0B" if is_weekend else "#64748B"
            lbl_sem.setStyleSheet(f"font-size: 10px; font-weight: bold; color: {sem_color};")
            header_l.addWidget(lbl_sem)

        if self.es_hoy:
            lbl_hoy = QLabel("HOY")
            lbl_hoy.setStyleSheet("background-color: #DC2626; color: #FFFFFF; font-size: 9px; font-weight: 900; padding: 1px 5px; border-radius: 4px;")
            header_l.addWidget(lbl_hoy)

        header_l.addStretch()

        if self.deben_dia:
            tot_tk_deb = sum(int(d.get("tickets", 0) or 0) for d in self.deben_dia)
            tot_tap_deb = sum(int(d.get("tapers", 0) or 0) for d in self.deben_dia)
            pol_deb_cnt = len({d.get("policia_id") for d in self.deben_dia if d.get("policia_id") is not None}) or len(self.deben_dia)
            if tot_tk_deb > 0 and tot_tap_deb > 0:
                deb_badge_txt = f"🔴 {tot_tk_deb} tk · {tot_tap_deb} tap"
            elif tot_tap_deb > 0:
                deb_badge_txt = f"🔴 {tot_tap_deb} tap debe"
            else:
                deb_badge_txt = f"🔴 {tot_tk_deb} tk debe"
            lbl_deb = QLabel(deb_badge_txt)
            lbl_deb.setToolTip(f"{pol_deb_cnt} policía(s) deben {tot_tk_deb} ticket(s) y {tot_tap_deb} taper(s) pendiente(s)")
            lbl_deb.setStyleSheet("background-color: #7F1D1D; color: #FCA5A5; font-size: 9px; font-weight: 800; padding: 1px 5px; border-radius: 4px;")
            header_l.addWidget(lbl_deb)

        if has_obs:
            lbl_note = QLabel("💬")
            header_l.addWidget(lbl_note)

        layout.addLayout(header_l)

        # Content Chips
        if td and (td.para_unidad > 0 or td.local > 0 or has_vales):
            h_det = QHBoxLayout()
            h_det.setContentsMargins(0, 0, 0, 0)
            h_det.setSpacing(4)

            lbl_u = QLabel(f"👮 {td.para_unidad}")
            lbl_u.setStyleSheet("background-color: #271214; color: #FCA5A5; padding: 2px 4px; border-radius: 4px; font-size: 10px; font-weight: bold;")
            h_det.addWidget(lbl_u)

            lbl_l = QLabel(f"🍽️ {td.local}")
            lbl_l.setStyleSheet("background-color: #064E3B; color: #34D399; padding: 2px 4px; border-radius: 4px; font-size: 10px; font-weight: bold;")
            h_det.addWidget(lbl_l)
            h_det.addStretch()
            layout.addLayout(h_det)

            h_tot = QHBoxLayout()
            h_tot.setContentsMargins(0, 0, 0, 0)
            h_tot.setSpacing(3)

            lbl_tot_badge = QLabel(f"🎫 {tot}")
            lbl_tot_badge.setStyleSheet("background-color: #450A0A; color: #FEE2E2; border: 1px solid #991B1B; padding: 2px 5px; border-radius: 4px; font-size: 10px; font-weight: 900;")
            h_tot.addWidget(lbl_tot_badge)

            if has_vales:
                lbl_val = QLabel(f"🎟️ {v_ent}e|{v_canj}c")
                lbl_val.setStyleSheet("background-color: #581C87; color: #E9D5FF; padding: 2px 4px; border-radius: 4px; font-size: 9px; font-weight: bold;")
                h_tot.addWidget(lbl_val)

            h_tot.addStretch()
            layout.addLayout(h_tot)
        elif self.pagaron_dia:
            tot_tk_pag = sum(int(p.get("tickets", 0) or 0) for p in self.pagaron_dia)
            lbl_pg = QLabel(f"🎫 {tot_tk_pag} tk compens.")
            lbl_pg.setStyleSheet("color: #34D399; font-size: 10px; font-weight: 700;")
            layout.addWidget(lbl_pg)
        elif not has_tapers:
            lbl_vacio = QLabel("Sin tickets")
            lbl_vacio.setStyleSheet("color: #475569; font-size: 10px; font-style: italic;")
            layout.addWidget(lbl_vacio)

        if has_tapers:
            lbl_tap = QLabel(f"📦 {c_tap} tap" + (f" · S/{cob_tap:,.0f}" if cob_tap > 0 else ""))
            lbl_tap.setStyleSheet("background-color: #451A03; color: #FDE68A; border: 1px solid #B45309; padding: 1px 5px; border-radius: 4px; font-size: 9px; font-weight: 800;")
            layout.addWidget(lbl_tap)

        layout.addStretch()

    def _position_popup_safe(self):
        popup_w = max(self.popup.width(), 340)
        popup_h = max(self.popup.height(), 320)

        screen = self.screen()
        screen_geom = screen.availableGeometry() if screen else QApplication.primaryScreen().availableGeometry()

        target_pos = self.mapToGlobal(QPoint(self.width() + 10, -20))

        if (target_pos.x() + popup_w) > screen_geom.right() - 10:
            target_pos.setX(self.mapToGlobal(QPoint(0, 0)).x() - popup_w - 10)

        if (target_pos.y() + popup_h) > screen_geom.bottom() - 10:
            overflow = (target_pos.y() + popup_h) - (screen_geom.bottom() - 10)
            target_pos.setY(target_pos.y() - overflow)

        if target_pos.y() < screen_geom.top() + 10:
            target_pos.setY(screen_geom.top() + 10)

        if target_pos.x() < screen_geom.left() + 10:
            target_pos.setX(screen_geom.left() + 10)

        self.popup.move(target_pos)

    def enterEvent(self, event):
        if not self.es_otro_mes:
            self.setStyleSheet(self.hover_style)
            if self.ticket_diario and self.popup:
                self.popup.set_data(
                    self.ticket_diario,
                    self.vale,
                    self.sede_name,
                    self.deben_dia,
                    self.pagaron_dia,
                    self.deudores_globales,
                    es_hoy=self.es_hoy,
                    taper_info=self.taper_info
                )
                self._position_popup_safe()
                self.popup.show()
        super().enterEvent(event)

    def leaveEvent(self, event):
        if not self.es_otro_mes:
            self.setStyleSheet(self.default_style)
            if self.popup:
                self.popup.hide()
        super().leaveEvent(event)

    def mouseDoubleClickEvent(self, event):
        if not self.es_otro_mes and self.ticket_diario:
            if self.popup:
                self.popup.hide()
            self.doubleClicked.emit(self.ticket_diario.fecha)
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event):
        if not self.es_otro_mes and self.ticket_diario:
            self.clicked.emit(self.ticket_diario.fecha)
        super().mousePressEvent(event)


class CalendarioView(QWidget):
    """
    Calendario Dinámico de Tickets, Vales y Cobranzas Integradas:
    - Abre siempre en la fecha actual destacando el día de HOY.
    - Segmentos integrados: Cuadrícula | Lista Tickets | Vales y Canjes | Cobranzas (Debe/Pagó).
    - Modal flotante seguro en pantalla con deudores pendientes (que se eliminan cuando pagan otro día).
    - Botón permanente '📜 Historial Debe / Pagó' (inmutable, no se puede borrar).
    """
    datos_actualizados = Signal()
    imprimir_cobranzas_solicitado = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ticket_service = TicketService()
        self.venta_service = VentaService()
        self.mes_service = MesService()
        self.cuenta_service = CuentaTicketService()
        self.taper_service = TaperDeliveryService()
        self.config_repo = ConfiguracionRepository()

        hoy = datetime.now()
        self.current_anio = hoy.year
        self.current_mes = hoy.month
        self.current_local = LOCAL_RESTAURANTE
        self.diarios: List[TicketDiario] = []
        self.diarios_map: Dict[str, TicketDiario] = {}
        self.con_vales: List[Dict[str, Any]] = []
        self.vales_map: Dict[str, Vale] = {}
        self.tapers_map: Dict[str, Dict[str, Any]] = {}
        self.deben_por_fecha: Dict[str, List[Dict[str, Any]]] = {}
        self.pagaron_por_fecha: Dict[str, List[Dict[str, Any]]] = {}
        self.deudores_activos: List[Any] = []
        self._subtab_dirty = {0: True, 1: True, 2: True, 3: True, 4: True}
        self._loaded_tarifa = 12.0
        self.selected_fecha: Optional[str] = None
        self._readonly_mode = AccessController(db=self.ticket_service.repo.db).is_guest_readonly()
        self._list_edit_buttons: List[QPushButton] = []
        self._vales_edit_buttons: List[QPushButton] = []

        self.popup_hover = FloatingTicketHoverPopup(self)

        self._init_ui()
        self._cargar_combo_periodos()
        self.cargar_datos()
        self.set_readonly_mode(self._readonly_mode)

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        # 1A. Header Navigation Toolbar
        header = QHBoxLayout()
        header.setSpacing(8)
        self.lbl_title = QLabel(f"📅 CALENDARIO TICKETS — {self.current_mes:02d}/{self.current_anio}")
        self.lbl_title.setFont(QFont("Segoe UI", 15, QFont.Bold))
        self.lbl_title.setStyleSheet("color: #F87171;")
        header.addWidget(self.lbl_title)

        self.lbl_local_badge = QLabel(f"{LOCAL_NAMES.get(self.current_local, 'LA PROVINCIAL')}")
        self.lbl_local_badge.setStyleSheet("background: #271214; color: #FCA5A5; border: 1px solid #991B1B; padding: 4px 10px; border-radius: 6px; font-weight: bold; font-size: 11px;")
        header.addWidget(self.lbl_local_badge)

        header.addStretch()

        btn_prev = QPushButton("◀")
        btn_prev.setToolTip("Mes anterior")
        btn_prev.setStyleSheet("background: #1E293B; color: #E2E8F0; padding: 6px 10px; border-radius: 6px; font-weight: bold;")
        btn_prev.clicked.connect(self._on_prev_month)
        header.addWidget(btn_prev)

        self.combo_periodo = QComboBox()
        self.combo_periodo.setStyleSheet("background: #0F172A; color: #F8FAFC; border: 1px solid #334155; padding: 6px 10px; border-radius: 6px; font-weight: bold; min-width: 150px;")
        self.combo_periodo.currentIndexChanged.connect(self._on_periodo_changed)
        header.addWidget(self.combo_periodo)

        btn_next = QPushButton("▶")
        btn_next.setToolTip("Mes siguiente")
        btn_next.setStyleSheet("background: #1E293B; color: #E2E8F0; padding: 6px 10px; border-radius: 6px; font-weight: bold;")
        btn_next.clicked.connect(self._on_next_month)
        header.addWidget(btn_next)

        btn_hoy = QPushButton("📍 Hoy")
        btn_hoy.setToolTip("Ir al mes y fecha actual")
        btn_hoy.setStyleSheet("background: #7F1D1D; color: #FFFFFF; padding: 6px 10px; border-radius: 6px; font-weight: 800; border: 1px solid #DC2626;")
        btn_hoy.clicked.connect(self._ir_a_hoy)
        header.addWidget(btn_hoy)

        self.btn_cobrar_deudas = QPushButton("🎫 Cobrar Deudas")
        self.btn_cobrar_deudas.setToolTip("Abrir lista de deudores activos y señalar quiénes compensan con Ticket o Taper")
        self.btn_cobrar_deudas.setCursor(Qt.PointingHandCursor)
        self.btn_cobrar_deudas.setStyleSheet("""
            QPushButton {
                background-color: #065F46;
                color: #FFFFFF;
                padding: 6px 12px;
                border-radius: 6px;
                font-weight: 800;
                border: 1px solid #10B981;
            }
            QPushButton:hover { background-color: #047857; border-color: #34D399; }
        """)
        self.btn_cobrar_deudas.clicked.connect(self._abrir_cobrar_deudas)
        header.addWidget(self.btn_cobrar_deudas)

        self.btn_historial_cobranzas = QPushButton("📜 Historial Debe / Pagó")
        self.btn_historial_cobranzas.setToolTip("Ver historial permanente e inmutable de quién debe y quién pagó tickets (no se puede borrar)")
        self.btn_historial_cobranzas.setCursor(Qt.PointingHandCursor)
        self.btn_historial_cobranzas.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7F1D1D, stop:1 #DC2626);
                color: #FFFFFF;
                padding: 6px 12px;
                border-radius: 6px;
                font-weight: 800;
                border: 1px solid #EF4444;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #991B1B, stop:1 #EF4444);
            }
        """)
        self.btn_historial_cobranzas.clicked.connect(self._abrir_historial_cobranzas)
        header.addWidget(self.btn_historial_cobranzas)

        self.btn_config = QPushButton("⚙️ Config.")
        btn_config = self.btn_config
        btn_config.setStyleSheet("background: #991B1B; color: #FFFFFF; padding: 6px 10px; border-radius: 6px; font-weight: bold;")
        btn_config.clicked.connect(self._abrir_configuracion)
        header.addWidget(btn_config)

        btn_grafica = QPushButton("📊 Gráfica")
        btn_grafica.setStyleSheet("background: #DC2626; color: #FFFFFF; padding: 6px 10px; border-radius: 6px; font-weight: bold;")
        btn_grafica.clicked.connect(self._abrir_grafica)
        header.addWidget(btn_grafica)

        self.btn_enviar_wa_diario = QPushButton("📲 Enviar Reporte Diario WhatsApp")
        self.btn_enviar_wa_diario.setToolTip("Generar, previsualizar y enviar por WhatsApp el reporte diario de tickets, vales, tapers y cobranzas")
        self.btn_enviar_wa_diario.setCursor(Qt.PointingHandCursor)
        self.btn_enviar_wa_diario.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #047857, stop:1 #10B981);
                color: #FFFFFF;
                border: 1px solid #34D399;
                border-radius: 6px;
                padding: 6px 12px;
                font-weight: 800;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #065F46, stop:1 #059669);
                border: 1px solid #6EE7B7;
            }
        """)
        self.btn_enviar_wa_diario.clicked.connect(lambda: self._abrir_enviar_whatsapp_diario())
        header.addWidget(self.btn_enviar_wa_diario)

        btn_refresh = QPushButton("🔄")
        btn_refresh.setToolTip("Actualizar")
        btn_refresh.setStyleSheet("background: #334155; color: #F8FAFC; padding: 6px 10px; border-radius: 6px; font-weight: bold;")
        btn_refresh.clicked.connect(self.cargar_datos)
        header.addWidget(btn_refresh)

        layout.addLayout(header)

        # 1B. Segment Tabs Toolbar
        seg_bar = QHBoxLayout()
        seg_bar.setSpacing(6)

        self.btn_view_grid = QPushButton("📅 Cuadrícula")
        self.btn_view_grid.setCheckable(True)
        self.btn_view_grid.setChecked(True)
        self.btn_view_grid.setStyleSheet("""
            QPushButton { background: #18181B; color: #94A3B8; padding: 6px 14px; border-radius: 6px; font-weight: bold; }
            QPushButton:checked { background: #DC2626; color: white; }
        """)
        self.btn_view_grid.clicked.connect(lambda: self._set_view_mode(0))

        self.btn_view_list = QPushButton("📋 Lista Tickets")
        self.btn_view_list.setCheckable(True)
        self.btn_view_list.setStyleSheet("""
            QPushButton { background: #18181B; color: #94A3B8; padding: 6px 14px; border-radius: 6px; font-weight: bold; }
            QPushButton:checked { background: #DC2626; color: white; }
        """)
        self.btn_view_list.clicked.connect(lambda: self._set_view_mode(1))

        self.btn_view_vales = QPushButton("🎟️ Vales y Canjes vs Tickets")
        self.btn_view_vales.setCheckable(True)
        self.btn_view_vales.setStyleSheet("""
            QPushButton { background: #1E293B; color: #94A3B8; padding: 6px 14px; border-radius: 6px; font-weight: bold; }
            QPushButton:checked { background: #A855F7; color: white; }
        """)
        self.btn_view_vales.clicked.connect(lambda: self._set_view_mode(2))

        self.btn_view_cobranzas = QPushButton("💰 Cobranzas y Deudas (0)")
        self.btn_view_cobranzas.setCheckable(True)
        self.btn_view_cobranzas.setStyleSheet("""
            QPushButton { background: #1E293B; color: #94A3B8; padding: 6px 14px; border-radius: 6px; font-weight: bold; }
            QPushButton:checked { background: #DC2626; color: white; }
            QPushButton:hover { border: 1px solid #DC2626; }
        """)
        self.btn_view_cobranzas.clicked.connect(lambda: self._set_view_mode(3))

        self.btn_view_tapers = QPushButton("🍱 Control Tapers y Canjes")
        self.btn_view_tapers.setCheckable(True)
        self.btn_view_tapers.setStyleSheet("""
            QPushButton { background: #1E293B; color: #FDE68A; padding: 6px 14px; border-radius: 6px; font-weight: bold; border: 1px solid #451A03; }
            QPushButton:checked { background: #B45309; color: white; border: 1px solid #F59E0B; }
            QPushButton:hover { border: 1px solid #F59E0B; }
        """)
        self.btn_view_tapers.clicked.connect(lambda: self._set_view_mode(4))

        seg_bar.addWidget(self.btn_view_grid)
        seg_bar.addWidget(self.btn_view_list)
        seg_bar.addWidget(self.btn_view_vales)
        seg_bar.addWidget(self.btn_view_cobranzas)
        seg_bar.addWidget(self.btn_view_tapers)
        seg_bar.addStretch()
        layout.addLayout(seg_bar)

        # 2. KPI Summary Bar
        kpi_layout = QHBoxLayout()
        self.card_tot_tickets = self._create_kpi_card("TOTAL TICKETS MES", "0", "#F87171", "🎫")
        self.card_unidad = self._create_kpi_card("PARA UNIDAD", "0", "#DC2626", "👮")
        self.card_local = self._create_kpi_card("EN LOCAL", "0", "#10B981", "🍽️")
        self.card_vales = self._create_kpi_card("VALES POLICIALES", "0", "#A855F7", "🎟️")
        self.card_deudores = self._create_kpi_card("DEUDORES ACTIVOS", "0", "#EF4444", "🔴")
        self.card_tarifa = self._create_kpi_card("TARIFA MENÚ", "S/ 12.00", "#F59E0B", "⚙️")

        kpi_layout.addWidget(self.card_tot_tickets)
        kpi_layout.addWidget(self.card_unidad)
        kpi_layout.addWidget(self.card_local)
        kpi_layout.addWidget(self.card_vales)
        kpi_layout.addWidget(self.card_deudores)
        kpi_layout.addWidget(self.card_tarifa)
        layout.addLayout(kpi_layout)

        # 2.5 Cuadro de Datos de Tapers y Delivery del Mes (integrado en Calendario Tickets)
        self.cuadro_tapers = QFrame()
        self.cuadro_tapers.setStyleSheet(
            "QFrame { background-color: #141414; border: 1px solid #3F3F46; "
            "border-left: 4px solid #F59E0B; border-radius: 8px; }"
        )
        tap_box = QHBoxLayout(self.cuadro_tapers)
        tap_box.setContentsMargins(12, 7, 12, 7)
        tap_box.setSpacing(14)

        lbl_tap_title = QLabel("📦 CUADRO TAPERS (MES):")
        lbl_tap_title.setStyleSheet("color: #FBBF24; font-size: 11px; font-weight: 900; border: none;")
        tap_box.addWidget(lbl_tap_title)

        self.lbl_tap_total = QLabel("🍱 0 u.")
        self.lbl_tap_total.setStyleSheet("color: #FDE68A; font-size: 12px; font-weight: 900; border: none;")
        tap_box.addWidget(self.lbl_tap_total)

        self.lbl_tap_ef = QLabel("💵 EF: S/ 0.00")
        self.lbl_tap_ef.setStyleSheet("color: #34D399; font-size: 12px; font-weight: 800; border: none;")
        tap_box.addWidget(self.lbl_tap_ef)

        self.lbl_tap_yp = QLabel("📱 Yape: S/ 0.00")
        self.lbl_tap_yp.setStyleSheet("color: #A78BFA; font-size: 12px; font-weight: 800; border: none;")
        tap_box.addWidget(self.lbl_tap_yp)

        self.lbl_tap_deliv = QLabel("🛵 Delivery: S/ 0.00")
        self.lbl_tap_deliv.setStyleSheet("color: #FCA5A5; font-size: 12px; font-weight: 800; border: none;")
        tap_box.addWidget(self.lbl_tap_deliv)

        self.lbl_tap_neto = QLabel("⚖️ Neto: S/ 0.00")
        self.lbl_tap_neto.setStyleSheet("color: #FFFFFF; font-size: 12px; font-weight: 900; border: none;")
        tap_box.addWidget(self.lbl_tap_neto)

        tap_box.addStretch()

        self.btn_tapers_hoy = QPushButton("📦 Registrar Tapers (Día)")
        self.btn_tapers_hoy.setCursor(Qt.PointingHandCursor)
        self.btn_tapers_hoy.setStyleSheet(
            "background-color: #B45309; color: #FFFFFF; font-weight: 800; "
            "font-size: 11px; padding: 5px 10px; border-radius: 5px; border: none;"
        )
        self.btn_tapers_hoy.clicked.connect(self._abrir_dialogo_tapers_hoy)
        tap_box.addWidget(self.btn_tapers_hoy)

        btn_wa_tapers = QPushButton("📲 WhatsApp Tapers")
        btn_wa_tapers.setCursor(Qt.PointingHandCursor)
        btn_wa_tapers.setStyleSheet(
            "background-color: #065F46; color: #FFFFFF; font-weight: 800; "
            "font-size: 11px; padding: 5px 10px; border-radius: 5px; border: none;"
        )
        btn_wa_tapers.clicked.connect(self._copiar_whatsapp_tapers)
        tap_box.addWidget(btn_wa_tapers)

        self.btn_abrir_tapers_modulo = QPushButton("📅/📋 Ver Cuadrícula y Tabla")
        self.btn_abrir_tapers_modulo.setCursor(Qt.PointingHandCursor)
        self.btn_abrir_tapers_modulo.setStyleSheet(
            "background-color: #78350F; color: #FDE68A; font-weight: 800; "
            "font-size: 11px; padding: 5px 10px; border-radius: 5px; border: 1px solid #F59E0B;"
        )
        self.btn_abrir_tapers_modulo.clicked.connect(lambda: self._set_view_mode(4))
        tap_box.addWidget(self.btn_abrir_tapers_modulo)

        layout.addWidget(self.cuadro_tapers)

        # 3. Stacked Area for Views (0: Grid, 1: List, 2: Vales, 3: Cobranzas, 4: Tapers y Canjes)
        self.stack = QStackedWidget()

        self.widget_grid = self._build_grid_view()
        self.stack.addWidget(self.widget_grid)

        self.widget_list = self._build_list_view()
        self.stack.addWidget(self.widget_list)

        self.widget_vales = self._build_vales_view()
        self.stack.addWidget(self.widget_vales)

        self.cobranzas_panel = CobranzasPanel(cuenta_service=self.cuenta_service, parent=self)
        self.cobranzas_panel.cobranza_actualizada.connect(self._on_cobranza_actualizada)
        self.cobranzas_panel.imprimir_cobranzas_solicitado.connect(self.imprimir_cobranzas_solicitado.emit)
        self.stack.addWidget(self.cobranzas_panel)

        self.control_tapers_panel = ControlTapersView(service=self.taper_service, parent=self, embedded=True)
        self.control_tapers_panel.datos_actualizados.connect(self._on_tapers_actualizados)
        self.stack.addWidget(self.control_tapers_panel)

        layout.addWidget(self.stack, 1)

        # 4. Footer info
        footer_box = QHBoxLayout()
        lbl_hint = QLabel("💡 <b>Tip de uso:</b> Pase el mouse sobre cualquier día para ver el reporte de tickets, vales y deudores pendientes; doble clic para editar.")
        lbl_hint.setStyleSheet("color: #64748B; font-size: 11px;")
        footer_box.addWidget(lbl_hint)
        footer_box.addStretch()
        layout.addLayout(footer_box)

    def _create_kpi_card(self, title: str, value: str, color: str, icon: str) -> QWidget:
        w = QWidget()
        w.setStyleSheet(f"""
            QWidget {{
                background-color: #0F172A;
                border-left: 4px solid {color};
                border-radius: 8px;
            }}
        """)
        l = QVBoxLayout(w)
        l.setContentsMargins(10, 6, 10, 6)
        l.setSpacing(2)

        top_h = QHBoxLayout()
        lbl_t = QLabel(f"{icon} {title}")
        lbl_t.setStyleSheet("color: #94A3B8; font-size: 10px; font-weight: 800; letter-spacing: 0.5px;")
        top_h.addWidget(lbl_t)
        top_h.addStretch()
        l.addLayout(top_h)

        lbl_v = QLabel(value)
        lbl_v.setObjectName("val")
        lbl_v.setStyleSheet(f"color: {color}; font-size: 17px; font-weight: 900;")
        l.addWidget(lbl_v)
        return w

    def _update_kpi(self, card: QWidget, value: str):
        lbl = card.findChild(QLabel, "val")
        if lbl:
            lbl.setText(value)

    def _build_grid_view(self) -> QWidget:
        container = QWidget()
        l = QVBoxLayout(container)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(6)

        days_header = QHBoxLayout()
        days_header.setSpacing(8)
        dias_labels = ["LUNES", "MARTES", "MIÉRCOLES", "JUEVES", "VIERNES", "SÁBADO", "DOMINGO"]
        for idx, d_name in enumerate(dias_labels):
            is_wend = idx in (5, 6)
            bg_h = "#271214" if is_wend else "#18181B"
            txt_h = "#FCA5A5" if is_wend else "#94A3B8"
            lbl = QLabel(d_name)
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setStyleSheet(f"background-color: {bg_h}; color: {txt_h}; font-size: 11px; font-weight: 900; padding: 6px; border-radius: 6px;")
            days_header.addWidget(lbl)
        l.addLayout(days_header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        self.grid_container = QWidget()
        self.grid_layout = QGridLayout(self.grid_container)
        self.grid_layout.setContentsMargins(0, 0, 0, 0)
        self.grid_layout.setSpacing(8)
        scroll.setWidget(self.grid_container)

        l.addWidget(scroll, 1)
        return container

    def _build_list_view(self) -> QWidget:
        container = QWidget()
        l = QVBoxLayout(container)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(8)

        tb = QHBoxLayout()
        self.btn_save_all = QPushButton("💾 Guardar Todo en Lote")
        btn_save_all = self.btn_save_all
        btn_save_all.setStyleSheet("background: #DC2626; color: white; font-weight: bold; padding: 6px 14px; border-radius: 6px;")
        btn_save_all.clicked.connect(self._on_guardar_todo_lista)
        tb.addWidget(btn_save_all)

        lbl_info_rule = QLabel("ℹ️ Regla: TOTAL = Para Unidad + Local. Los vales se registran por separado y cuadran con Vales Policiales.")
        lbl_info_rule.setStyleSheet("color: #64748B; font-size: 11px; margin-left: 10px;")
        tb.addWidget(lbl_info_rule)
        tb.addStretch()
        l.addLayout(tb)

        self.table = QTableWidget()
        self.table.setColumnCount(9)
        self.table.setHorizontalHeaderLabels([
            "Fecha", "Día", "Para Unidad (*)", "Local (*)", "Total Policías (Calc)",
            "Vales Canjeados", "📦 Tapers", "Observación", "Acción"
        ])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(7, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(8, QHeaderView.Fixed)
        self.table.setColumnWidth(8, 95)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.cellClicked.connect(self._on_table_cell_clicked)
        self.table.cellDoubleClicked.connect(self._on_table_cell_double_clicked)
        l.addWidget(self.table)

        return container

    def _build_vales_view(self) -> QWidget:
        container = QWidget()
        l = QVBoxLayout(container)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(10)

        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)

        self.kpi_val_entregados = self._create_kpi_card("VALES ENTREGADOS MES", "0", "#F59E0B", "📤")
        self.kpi_val_canjeados = self._create_kpi_card("VALES CANJEADOS (TOTAL)", "0", "#10B981", "📥")
        self.kpi_val_saldo = self._create_kpi_card("VALES RESTANTES (SALDO)", "0", "#F87171", "⚖️")
        self.kpi_tk_unidad = self._create_kpi_card("TICKETS A UNIDAD", "0", "#DC2626", "👮")
        self.kpi_tk_local = self._create_kpi_card("TICKETS EN LOCAL", "0", "#34D399", "🍽️")
        self.kpi_tk_total = self._create_kpi_card("TOTAL TICKETS CONSUMIDOS", "0", "#FCA5A5", "🎫")

        kpi_row.addWidget(self.kpi_val_entregados)
        kpi_row.addWidget(self.kpi_val_canjeados)
        kpi_row.addWidget(self.kpi_val_saldo)
        kpi_row.addWidget(self.kpi_tk_unidad)
        kpi_row.addWidget(self.kpi_tk_local)
        kpi_row.addWidget(self.kpi_tk_total)
        l.addLayout(kpi_row)

        bar = QHBoxLayout()
        info_lbl = QLabel("💡 <b>Control de Canjes vs Entregas:</b> Cuadra automáticamente con Vales Policiales. Doble clic en cualquier fila para editar.")
        info_lbl.setStyleSheet("background-color: #141414; color: #E4E4E7; padding: 8px 14px; border-radius: 6px; border: 1px solid #27272A; font-size: 11px;")
        bar.addWidget(info_lbl, 1)

        btn_wa_vales = QPushButton("📲 Copiar WhatsApp (Vales y Tickets)")
        btn_wa_vales.setCursor(Qt.PointingHandCursor)
        btn_wa_vales.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #047857, stop:1 #10B981);
                color: #FFFFFF;
                font-weight: 800;
                font-size: 12px;
                padding: 7px 14px;
                border-radius: 6px;
                border: 1px solid #34D399;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #065F46, stop:1 #059669);
            }
        """)
        btn_wa_vales.clicked.connect(self._copiar_whatsapp_vales)
        bar.addWidget(btn_wa_vales)

        l.addLayout(bar)

        self.table_vales = QTableWidget()
        headers = [
            "Fecha", "Día", "Tickets Unidad", "Tickets Local", "Total Tickets",
            "Vales Entregados", "Vales Canjeados", "Vales Restantes (Día)", "Saldo Acumulado",
            "Observaciones", "Acción"
        ]
        self.table_vales.setColumnCount(len(headers))
        self.table_vales.setHorizontalHeaderLabels(headers)
        self.table_vales.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table_vales.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table_vales.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table_vales.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table_vales.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table_vales.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.table_vales.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeToContents)
        self.table_vales.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeToContents)
        self.table_vales.horizontalHeader().setSectionResizeMode(8, QHeaderView.ResizeToContents)
        self.table_vales.horizontalHeader().setSectionResizeMode(9, QHeaderView.Stretch)
        self.table_vales.horizontalHeader().setSectionResizeMode(10, QHeaderView.Fixed)
        self.table_vales.setColumnWidth(10, 110)
        self.table_vales.setAlternatingRowColors(True)
        self.table_vales.setSelectionBehavior(QTableWidget.SelectRows)
        self.table_vales.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table_vales.cellDoubleClicked.connect(self._on_table_vales_cell_double_clicked)
        l.addWidget(self.table_vales)

        return container

    def _set_view_mode(self, mode: int):
        self.stack.setCurrentIndex(mode)
        self.btn_view_grid.setChecked(mode == 0)
        self.btn_view_list.setChecked(mode == 1)
        self.btn_view_vales.setChecked(mode == 2)
        self.btn_view_cobranzas.setChecked(mode == 3)
        self.btn_view_tapers.setChecked(mode == 4)
        if hasattr(self, "cuadro_tapers"):
            self.cuadro_tapers.setVisible(mode != 4)
        self._ensure_subtab_rendered(mode)

    def _ensure_subtab_rendered(self, mode: int):
        if not self._subtab_dirty.get(mode, False):
            return
        self._subtab_dirty[mode] = False
        if mode == 0:
            self._render_grid_view()
        elif mode == 1:
            self._render_list_view()
        elif mode == 2:
            self._render_vales_view()
        elif mode == 3:
            self.cobranzas_panel.set_precio_menu(self._loaded_tarifa)
            self.cobranzas_panel.cargar_datos()
        elif mode == 4:
            self.control_tapers_panel.current_local = self.current_local
            self.control_tapers_panel.current_anio = self.current_anio
            self.control_tapers_panel.current_mes = self.current_mes
            self.control_tapers_panel.cargar_datos()

    def _cargar_combo_periodos(self):
        self.combo_periodo.blockSignals(True)
        self.combo_periodo.clear()
        hoy = datetime.now()
        if not self.mes_service.get_by_anio_mes(hoy.year, hoy.month):
            precio = self.config_repo.get_float("precio_ticket_policial", 12.0)
            self.mes_service.crear_mes(hoy.year, hoy.month, precio)
        meses = self.mes_service.get_all()
        sel_idx = 0
        for idx, m in enumerate(meses):
            self.combo_periodo.addItem(m.display_name, (m.anio, m.mes))
            if (m.anio, m.mes) == (self.current_anio, self.current_mes):
                sel_idx = idx
        if not meses:
            self.combo_periodo.addItem(f"{hoy.month:02d}/{hoy.year}", (hoy.year, hoy.month))
        self.combo_periodo.setCurrentIndex(sel_idx)
        self.combo_periodo.blockSignals(False)

    def _ir_a_hoy(self):
        hoy = datetime.now()
        self.set_periodo(hoy.year, hoy.month)

    def set_local(self, local_id: str):
        self.current_local = local_id
        self.lbl_local_badge.setText(f"Sede: {LOCAL_NAMES.get(local_id, local_id.upper())}")
        self.cargar_datos()

    def set_periodo(self, anio: int, mes: int):
        self.current_anio = anio
        self.current_mes = mes
        self.lbl_title.setText(f"📅 CALENDARIO TICKETS — {mes:02d}/{anio}")
        self.combo_periodo.blockSignals(True)
        found = False
        for i in range(self.combo_periodo.count()):
            data = self.combo_periodo.itemData(i)
            if data == (anio, mes):
                self.combo_periodo.setCurrentIndex(i)
                found = True
                break
        if not found:
            self.combo_periodo.addItem(f"{mes:02d}/{anio}", (anio, mes))
            self.combo_periodo.setCurrentIndex(self.combo_periodo.count() - 1)
        self.combo_periodo.blockSignals(False)
        self.cargar_datos()

    def _on_periodo_changed(self, idx):
        data = self.combo_periodo.currentData()
        if data:
            self.current_anio, self.current_mes = data
            self.lbl_title.setText(f"📅 CALENDARIO TICKETS — {self.current_mes:02d}/{self.current_anio}")
            self.cargar_datos()

    def _on_prev_month(self):
        m = self.current_mes - 1
        y = self.current_anio
        if m < 1:
            m = 12
            y -= 1
        self.set_periodo(y, m)

    def _on_next_month(self):
        m = self.current_mes + 1
        y = self.current_anio
        if m > 12:
            m = 1
            y += 1
        self.set_periodo(y, m)

    def _on_cobranza_actualizada(self):
        self.cargar_datos()
        self.datos_actualizados.emit()

    def _on_tapers_actualizados(self):
        self.cargar_datos()
        self.datos_actualizados.emit()

    def cargar_datos(self):
        anio, mes = self.current_anio, self.current_mes
        local = self.current_local

        self.diarios = self.ticket_service.get_calendario_mes(anio, mes, local_id=local)
        self.diarios_map = {d.fecha: d for d in self.diarios}
        self.con_vales = self.ticket_service.get_calendario_con_vales(anio, mes, local_id=local)
        self.vales_map = {d["fecha"]: d["vale"] for d in self.con_vales if d.get("vale")}
        self.tapers_map = self.taper_service.get_mapa_mes(anio, mes, local_id=local)
        res_tap = self.taper_service.get_resumen_mes(anio, mes, local_id=local)

        if hasattr(self, "lbl_tap_total"):
            self.lbl_tap_total.setText(f"🍱 {res_tap['total_tapers']:,} u.")
            self.lbl_tap_ef.setText(f"💵 EF: S/ {res_tap['pago_efectivo']:,.2f}")
            self.lbl_tap_yp.setText(f"📱 Yape: S/ {res_tap['pago_yape']:,.2f}")
            self.lbl_tap_deliv.setText(f"🛵 Delivery: S/ {res_tap['gasto_delivery']:,.2f}")
            self.lbl_tap_neto.setText(f"⚖️ Neto: S/ {res_tap['balance_neto']:,.2f}")

        # Cargar deudas pendientes vía FIFO (si ya pagó otro día, desaparece!) y pagos del mes
        num_dias = calendar.monthrange(anio, mes)[1]
        f_desde = f"{anio:04d}-{mes:02d}-01"
        f_hasta = f"{anio:04d}-{mes:02d}-{num_dias:02d}"
        self.deben_por_fecha = self.cuenta_service.get_deudas_pendientes_por_fecha(fecha_desde=f_desde, fecha_hasta=f_hasta)
        self.deudores_activos = self.cuenta_service.get_deudores_activos()

        pagos_mes = self.cuenta_service.repo.get_movimientos_todos(
            tipo="PAGO", fecha_desde=f_desde, fecha_hasta=f_hasta, solo_activos=True
        )
        self.pagaron_por_fecha = {}
        for p in pagos_mes:
            self.pagaron_por_fecha.setdefault(p.fecha, []).append({
                "policia_id": p.policia_id,
                "nombre": p.policia_nombre_completo,
                "tickets": p.cantidad_tickets,
                "tapers": getattr(p, "cantidad_tapers", 0) or 0,
                "monto": p.monto_total,
                "medio": "TICKETS"
            })

        # 1. Update KPI Summary
        tot_u = sum(d.para_unidad for d in self.diarios)
        tot_l = sum(d.local for d in self.diarios)
        tot_p = sum(d.total_policias for d in self.diarios)
        tot_ent = sum(d["vales_entregados"] for d in self.con_vales)
        tot_canj = sum(d["vales_canjeados"] for d in self.con_vales)
        tot_saldo_vales = tot_ent - tot_canj

        mes_obj = self.mes_service.get_by_anio_mes(anio, mes)
        tarifa_actual = mes_obj.precio_ticket_policial if mes_obj else self.config_repo.get_float("precio_ticket_policial", 12.0)

        self._update_kpi(self.card_tot_tickets, f"{tot_p:,} tickets")
        self._update_kpi(self.card_unidad, f"{tot_u:,}")
        self._update_kpi(self.card_local, f"{tot_l:,}")
        signo_v = "+" if tot_saldo_vales > 0 else ""
        self._update_kpi(self.card_vales, f"{tot_canj:,} canj ({signo_v}{tot_saldo_vales} rest)" if tot_ent > 0 else f"{tot_canj:,} canj")

        tot_tk_debe = sum(max(0, d.saldo_tickets_debe) for d in self.deudores_activos)
        tot_tap_debe = sum(max(0, getattr(d, "saldo_tapers_debe", 0)) for d in self.deudores_activos)
        tap_kpi_s = f" · {tot_tap_debe} tap" if tot_tap_debe > 0 else ""
        self._update_kpi(self.card_deudores, f"{len(self.deudores_activos)} ({tot_tk_debe} tk{tap_kpi_s})")
        self.btn_view_cobranzas.setText(f"💰 Cobranzas ({tot_tk_debe} tk{tap_kpi_s} / {len(self.deudores_activos)} pol.)")
        self._update_kpi(self.card_tarifa, f"S/ {tarifa_actual:.2f}")

        self._loaded_tarifa = tarifa_actual

        # 2. Render only the active subview immediately; defer hidden subtabs until clicked
        self._subtab_dirty = {0: True, 1: True, 2: True, 3: True, 4: True}
        active_mode = self.stack.currentIndex() if hasattr(self, "stack") else 0
        self._ensure_subtab_rendered(active_mode)

    def _render_grid_view(self):
        self.grid_container.setUpdatesEnabled(False)
        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        anio, mes = self.current_anio, self.current_mes
        sede_name = LOCAL_NAMES.get(self.current_local, self.current_local.upper())
        hoy_str = date.today().strftime("%Y-%m-%d")
        cal = calendar.monthcalendar(anio, mes)

        for r, week in enumerate(cal):
            for c, dia_num in enumerate(week):
                if dia_num == 0:
                    cell = DiaTicketGridCell(es_otro_mes=True)
                else:
                    fecha_str = f"{anio:04d}-{mes:02d}-{dia_num:02d}"
                    td = self.diarios_map.get(fecha_str)
                    vl = self.vales_map.get(fecha_str)
                    if not td:
                        td = TicketDiario(
                            fecha=fecha_str,
                            local_id=self.current_local,
                            anio=anio,
                            mes=mes,
                            dia=dia_num,
                            dia_semana=DIAS_SEMANA_ES[calendar.weekday(anio, mes, dia_num)],
                            para_unidad=0,
                            local=0,
                            total_policias=0,
                            vales_policiales=0
                        )
                    cell = DiaTicketGridCell(
                        ticket_diario=td,
                        vale=vl,
                        dia_num=dia_num,
                        es_otro_mes=False,
                        es_hoy=(fecha_str == hoy_str),
                        sede_name=sede_name,
                        deben_dia=self.deben_por_fecha.get(fecha_str, []),
                        pagaron_dia=self.pagaron_por_fecha.get(fecha_str, []),
                        deudores_globales=self.deudores_activos,
                        popup=self.popup_hover,
                        taper_info=self.tapers_map.get(fecha_str)
                    )
                    cell.clicked.connect(self._on_grid_cell_clicked)
                    cell.doubleClicked.connect(self._abrir_dialogo_edicion)

                self.grid_layout.addWidget(cell, r, c)
        self.grid_container.setUpdatesEnabled(True)

    def _render_list_view(self):
        self.table.setUpdatesEnabled(False)
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.diarios))
        self.spin_widgets = {}
        self._list_edit_buttons = []
        hoy_str = date.today().strftime("%Y-%m-%d")
        row_hoy = -1

        for r, td in enumerate(self.diarios):
            is_hoy = (td.fecha == hoy_str)
            if is_hoy:
                row_hoy = r

            it_f = QTableWidgetItem(f"📍 {td.fecha} (HOY)" if is_hoy else td.fecha)
            if is_hoy:
                it_f.setForeground(QColor("#F87171"))
                it_f.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table.setItem(r, 0, it_f)
            self.table.setItem(r, 1, QTableWidgetItem(td.dia_semana))

            sb_unidad = QSpinBox()
            sb_unidad.setRange(0, 9999)
            sb_unidad.setValue(td.para_unidad)
            sb_unidad.valueChanged.connect(lambda val, row=r: self._on_list_value_changed(row))
            self.table.setCellWidget(r, 2, sb_unidad)

            sb_local = QSpinBox()
            sb_local.setRange(0, 9999)
            sb_local.setValue(td.local)
            sb_local.valueChanged.connect(lambda val, row=r: self._on_list_value_changed(row))
            self.table.setCellWidget(r, 3, sb_local)

            tot_item = QTableWidgetItem(str(td.total_policias))
            tot_item.setTextAlignment(Qt.AlignCenter)
            tot_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.table.setItem(r, 4, tot_item)

            vl = self.vales_map.get(td.fecha)
            val_canj = vl.vales_consumidos if vl else td.vales_policiales
            sb_vales = QSpinBox()
            sb_vales.setRange(0, 9999)
            sb_vales.setValue(val_canj)
            self.table.setCellWidget(r, 5, sb_vales)

            ti = self.tapers_map.get(td.fecha, {})
            cant_tap = int(ti.get("cantidad_tapers", 0) or 0)
            sb_tapers = QSpinBox()
            sb_tapers.setRange(0, 9999)
            sb_tapers.setValue(cant_tap)
            self.table.setCellWidget(r, 6, sb_tapers)

            txt_obs = QLineEdit()
            if td.observacion:
                txt_obs.setText(td.observacion)
            self.table.setCellWidget(r, 7, txt_obs)

            btn_edit_dia = QPushButton("👁️ Ver" if self._readonly_mode else "✏️ Editar")
            btn_edit_dia.setCursor(Qt.PointingHandCursor)
            btn_edit_dia.setStyleSheet("""
                QPushButton {
                    background-color: #18181B;
                    color: #FFFFFF;
                    border: 1px solid #27272A;
                    border-radius: 4px;
                    font-size: 11px;
                    font-weight: 700;
                    padding: 3px 8px;
                }
                QPushButton:hover {
                    background-color: #27272A;
                    color: #EF4444;
                    border: 1px solid #DC2626;
                }
            """)
            f_val = td.fecha
            btn_edit_dia.clicked.connect(lambda ch, f=f_val: self._abrir_dialogo_edicion(f))
            self.table.setCellWidget(r, 8, btn_edit_dia)

            AccessController.apply_readonly_widgets(
                self._readonly_mode,
                inputs=[sb_unidad, sb_local, sb_vales, sb_tapers, txt_obs],
            )
            self._list_edit_buttons.append(btn_edit_dia)
            self.spin_widgets[r] = {
                "unidad": sb_unidad,
                "local": sb_local,
                "vales": sb_vales,
                "vales_entregados": vl.vales_entregados if vl else 0,
                "tapers": sb_tapers,
                "tapers_orig": cant_tap,
                "taper_info": ti,
                "obs": txt_obs
            }

        self.table.blockSignals(False)
        self.table.setUpdatesEnabled(True)

        if row_hoy >= 0:
            item_hoy = self.table.item(row_hoy, 0)
            if item_hoy:
                self.table.scrollToItem(item_hoy)

    def _on_list_value_changed(self, row: int):
        widgets = self.spin_widgets.get(row)
        if widgets:
            unidad = widgets["unidad"].value()
            local = widgets["local"].value()
            total = unidad + local
            tot_item = self.table.item(row, 4)
            if tot_item:
                tot_item.setText(str(total))

    def _on_table_cell_double_clicked(self, row: int, col: int):
        if 0 <= row < len(self.diarios):
            self._abrir_dialogo_edicion(self.diarios[row].fecha)

    def _on_grid_cell_clicked(self, fecha_str: str):
        self.selected_fecha = fecha_str

    def _on_table_cell_clicked(self, row: int, col: int):
        if 0 <= row < len(self.diarios):
            self.selected_fecha = self.diarios[row].fecha

    def _generar_texto_reporte_diario(self, fecha_str: str) -> str:
        td = self.diarios_map.get(fecha_str)
        vl = self.vales_map.get(fecha_str)
        ti = self.tapers_map.get(fecha_str, {})
        deben = self.deben_por_fecha.get(fecha_str, [])
        pagaron = self.pagaron_por_fecha.get(fecha_str, [])
        sede = LOCAL_NAMES.get(self.current_local, self.current_local.upper())
        tarifa = float(getattr(self, "_loaded_tarifa", 12.0) or 12.0)

        dia_sem = td.dia_semana.upper() if td and td.dia_semana else ""
        u = td.para_unidad if td else 0
        loc = td.local if td else 0
        tot_tk = td.total_policias if td else 0
        monto_tk = round(tot_tk * tarifa, 2)

        v_ent = vl.vales_entregados if vl else 0
        v_canj = vl.vales_consumidos if vl else (td.vales_policiales if td else 0)
        v_rest = v_ent - v_canj

        c_tap = int(ti.get("cantidad_tapers", 0) or 0)
        t_ef = float(ti.get("pago_efectivo", 0.0) or 0.0)
        t_yp = float(ti.get("pago_yape", 0.0) or 0.0)
        t_del = float(ti.get("gasto_delivery", 0.0) or 0.0)
        t_med = ti.get("medio_pago_gasto", "EFECTIVO")

        txt_pagaron = "Ninguno registrado"
        if pagaron:
            pag_lineas = []
            for p in pagaron:
                ptk = int(p.get("tickets", 0) or 0)
                ptap = int(p.get("tapers", 0) or 0)
                q_p = " + ".join(([f"{ptk} tk"] if ptk > 0 else []) + ([f"{ptap} tap"] if ptap > 0 else [])) or "0"
                pag_lineas.append(f"    • {p.get('nombre', 'Policía')}: {q_p} [TICKETS]")
            txt_pagaron = "\n".join(pag_lineas)

        txt_deben = "Ninguno pendiente"
        if deben:
            deb_lineas = []
            for d in deben:
                dtk = int(d.get("tickets", 0) or 0)
                dtap = int(d.get("tapers", 0) or 0)
                q_d = " + ".join(([f"{dtk} tk"] if dtk > 0 else []) + ([f"{dtap} tap"] if dtap > 0 else [])) or "0"
                deb_lineas.append(f"    • {d.get('nombre', 'Policía')}: {q_d}")
            txt_deben = "\n".join(deb_lineas)

        lineas = [
            f"🎫 *REPORTE DIARIO TICKETS, VALES Y TAPERS — {sede.upper()}*",
            f"📅 *Fecha:* {dia_sem} {fecha_str}".strip(),
            "───────────────────────────",
            "👮 *CONSUMO DE TICKETS PNP:*",
            f"  • Para Unidad: {u} tickets",
            f"  • En Local: {loc} tickets",
            f"  ➜ *TOTAL TICKETS:* {tot_tk} tickets (S/ {monto_tk:,.2f})",
            "───────────────────────────",
            "🎟️ *CONTROL DE VALES:*",
            f"  • Entregados: {v_ent} | Canjeados: {v_canj} | Restantes: {v_rest:+d}",
            "───────────────────────────",
            "📦 *TAPERS Y DELIVERY:*",
            f"  • Tapers enviados: {c_tap} u.",
            f"  • Cobrado EF: S/ {t_ef:,.2f} | Yape: S/ {t_yp:,.2f}",
            f"  • Gasto Delivery: S/ {t_del:,.2f} ({t_med})",
            "───────────────────────────",
            "💰 *COBRANZAS DEL DÍA:*",
            f"  🟢 *Pagaron:*\n{txt_pagaron}",
            f"  🔴 *Deben pendiente de este día:*\n{txt_deben}",
        ]
        if td and td.observacion:
            lineas.append(f"📝 *Obs:* {td.observacion}")
        lineas.append("🌟 *LA PROVINCIAL* — Calendario Tickets")
        return "\n".join(lineas)

    def _abrir_enviar_whatsapp_diario(self, fecha_inicial: Optional[str] = None):
        hoy_str = date.today().strftime("%Y-%m-%d")
        fechas = [
            (
                td.fecha,
                f"{td.fecha} — {td.dia_semana}" + (" 📍 (HOY)" if td.fecha == hoy_str else "")
            )
            for td in self.diarios
        ]
        if not fechas:
            QMessageBox.information(self, "Aviso", "No hay días cargados en el período actual.")
            return
        objetivo = fecha_inicial or self.selected_fecha
        if not objetivo or not any(f[0] == objetivo for f in fechas):
            objetivo = hoy_str if any(f[0] == hoy_str for f in fechas) else fechas[0][0]
        dlg = WhatsAppDiarioDialog(
            titulo="Enviar Reporte Diario WhatsApp — Calendario Tickets",
            fechas=fechas,
            generador_texto=self._generar_texto_reporte_diario,
            fecha_inicial=objetivo,
            parent=self,
        )
        dlg.exec()

    def _abrir_dialogo_edicion(self, fecha_str: str):
        self.selected_fecha = fecha_str
        td = self.diarios_map.get(fecha_str)
        if not td:
            return

        vl = self.vales_map.get(fecha_str)

        dt = datetime.strptime(fecha_str, "%Y-%m-%d")
        num_dias = calendar.monthrange(dt.year, dt.month)[1]
        tiene_siguiente = dt.day < num_dias

        def _guardar_callback(
            ticket_mod: TicketDiario,
            val_ent: int = 0,
            val_canj: int = 0,
            motivo_ajuste: Optional[str] = None,
            tapers_data: Optional[Dict[str, Any]] = None,
        ):
            from services.auth_service import AuthService
            actor = AuthService(db=self.ticket_service.repo.db).get_active_user()
            ok, msg = self.ticket_service.guardar_ticket_y_vales(
                fecha=ticket_mod.fecha,
                para_unidad=ticket_mod.para_unidad,
                local=ticket_mod.local,
                vales_entregados=val_ent,
                vales_canjeados=val_canj,
                local_id=self.current_local,
                observacion=ticket_mod.observacion,
                usuario=actor.username,
                motivo_ajuste=motivo_ajuste,
                rol=actor.rol
            )
            if ok:
                tap_msg = ""
                if tapers_data is not None:
                    self.taper_service.guardar_o_actualizar_dia(
                        fecha=ticket_mod.fecha,
                        cantidad_tapers=int(tapers_data.get("cantidad_tapers", 0) or 0),
                        pago_efectivo=float(tapers_data.get("pago_efectivo", 0.0) or 0.0),
                        pago_yape=float(tapers_data.get("pago_yape", 0.0) or 0.0),
                        gasto_delivery=float(tapers_data.get("gasto_delivery", 0.0) or 0.0),
                        medio_pago_gasto=str(tapers_data.get("medio_pago_gasto", "EFECTIVO") or "EFECTIVO"),
                        local_id=self.current_local,
                        observacion=ticket_mod.observacion,
                        usuario=actor.username,
                        rol=actor.rol,
                        motivo=motivo_ajuste,
                    )
                    c_tp = int(tapers_data.get("cantidad_tapers", 0) or 0)
                    if c_tp > 0 or float(tapers_data.get("total_cobrado", 0.0) or 0.0) > 0:
                        tap_msg = f" | Tapers: {c_tp} u."

                self.venta_service.sincronizar_desde_calendario(ticket_mod.fecha)
                rest = val_ent - val_canj
                signo = "+" if rest > 0 else ""
                ToastManager.show_success(
                    f"Guardado {ticket_mod.fecha}: {ticket_mod.total_policias} tickets (U:{ticket_mod.para_unidad} + L:{ticket_mod.local}) | Vales: {val_ent} ent, {val_canj} canj ({signo}{rest} rest){tap_msg}",
                    self
                )
                self.cargar_datos()
                self.datos_actualizados.emit()
            else:
                QMessageBox.warning(self, "Error", msg)

        dlg = DiaTicketDialog(
            ticket_diario=td,
            vale=vl,
            parent=self,
            on_save_callback=_guardar_callback,
            tiene_siguiente=tiene_siguiente,
            taper_info=self.tapers_map.get(fecha_str),
            readonly=self._readonly_mode,
        )

        dlg.cobranza_registrada.connect(self._on_cobranza_actualizada)
        dlg.siguiente_dia_solicitado.connect(self._abrir_siguiente_dia)
        dlg.exec()

    def _on_table_vales_cell_double_clicked(self, row: int, col: int):
        item = self.table_vales.item(row, 0)
        if item and item.text():
            fecha = item.text().replace("📍 ", "").replace(" (HOY)", "").strip()
            self._abrir_dialogo_edicion(fecha)

    def _render_vales_view(self):
        if not hasattr(self, "table_vales") or not self.con_vales:
            return

        con_vales = self.con_vales
        self.table_vales.setUpdatesEnabled(False)
        self.table_vales.setRowCount(len(con_vales))
        self._vales_edit_buttons = []
        hoy_str = date.today().strftime("%Y-%m-%d")
        row_hoy = -1

        tot_ent = sum(d["vales_entregados"] for d in con_vales)
        tot_canj = sum(d["vales_canjeados"] for d in con_vales)
        tot_saldo = tot_ent - tot_canj
        tot_u = sum(d["para_unidad"] for d in con_vales)
        tot_l = sum(d["local"] for d in con_vales)
        tot_t = sum(d["total_policias"] for d in con_vales)

        self._update_kpi(self.kpi_val_entregados, f"{tot_ent:,} vales")
        self._update_kpi(self.kpi_val_canjeados, f"{tot_canj:,} canjeados")
        signo_s = "+" if tot_saldo > 0 else ""
        self._update_kpi(self.kpi_val_saldo, f"{signo_s}{tot_saldo:,} restantes")
        self._update_kpi(self.kpi_tk_unidad, f"{tot_u:,} tk")
        self._update_kpi(self.kpi_tk_local, f"{tot_l:,} tk")
        self._update_kpi(self.kpi_tk_total, f"{tot_t:,} tk")

        for r, d in enumerate(con_vales):
            is_hoy = (d["fecha"] == hoy_str)
            if is_hoy:
                row_hoy = r

            it_f = QTableWidgetItem(f"📍 {d['fecha']} (HOY)" if is_hoy else d["fecha"])
            it_f.setTextAlignment(Qt.AlignCenter)
            if is_hoy:
                it_f.setForeground(QColor("#F87171"))
                it_f.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table_vales.setItem(r, 0, it_f)

            it_d = QTableWidgetItem(d["dia_semana"])
            it_d.setTextAlignment(Qt.AlignCenter)
            self.table_vales.setItem(r, 1, it_d)

            it_u = QTableWidgetItem(str(d["para_unidad"]))
            it_u.setTextAlignment(Qt.AlignCenter)
            it_u.setForeground(QColor("#F87171"))
            it_u.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table_vales.setItem(r, 2, it_u)

            it_l = QTableWidgetItem(str(d["local"]))
            it_l.setTextAlignment(Qt.AlignCenter)
            it_l.setForeground(QColor("#34D399"))
            it_l.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table_vales.setItem(r, 3, it_l)

            it_tot = QTableWidgetItem(str(d["total_policias"]))
            it_tot.setTextAlignment(Qt.AlignCenter)
            it_tot.setForeground(QColor("#FCA5A5"))
            it_tot.setFont(QFont("Segoe UI", 10, QFont.Bold))
            self.table_vales.setItem(r, 4, it_tot)

            it_ve = QTableWidgetItem(str(d["vales_entregados"]))
            it_ve.setTextAlignment(Qt.AlignCenter)
            it_ve.setForeground(QColor("#F59E0B"))
            it_ve.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table_vales.setItem(r, 5, it_ve)

            it_vc = QTableWidgetItem(str(d["vales_canjeados"]))
            it_vc.setTextAlignment(Qt.AlignCenter)
            it_vc.setForeground(QColor("#10B981"))
            it_vc.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table_vales.setItem(r, 6, it_vc)

            s_dia = d["saldo_dia"]
            signo_d = "+" if s_dia > 0 else ""
            it_sd = QTableWidgetItem(f"{signo_d}{s_dia}")
            it_sd.setTextAlignment(Qt.AlignCenter)
            it_sd.setFont(QFont("Segoe UI", 9, QFont.Bold))
            if s_dia > 0:
                it_sd.setForeground(QColor("#F87171"))
            elif s_dia < 0:
                it_sd.setForeground(QColor("#F43F5E"))
            else:
                it_sd.setForeground(QColor("#94A3B8"))
            self.table_vales.setItem(r, 7, it_sd)

            s_acum = d["saldo_acumulado"]
            signo_a = "+" if s_acum > 0 else ""
            it_sa = QTableWidgetItem(f"{signo_a}{s_acum}")
            it_sa.setTextAlignment(Qt.AlignCenter)
            it_sa.setFont(QFont("Segoe UI", 9, QFont.Bold))
            if s_acum > 0:
                it_sa.setForeground(QColor("#FBBF24"))
            elif s_acum < 0:
                it_sa.setForeground(QColor("#F43F5E"))
            else:
                it_sa.setForeground(QColor("#94A3B8"))
            self.table_vales.setItem(r, 8, it_sa)

            self.table_vales.setItem(r, 9, QTableWidgetItem(d["observacion"]))

            btn_edit = QPushButton("👁️ Ver Día" if self._readonly_mode else "✏️ Editar Día")
            btn_edit.setCursor(Qt.PointingHandCursor)
            btn_edit.setStyleSheet("""
                QPushButton {
                    background-color: #18181B;
                    color: #FFFFFF;
                    border: 1px solid #3F3F46;
                    border-radius: 4px;
                    padding: 3px 6px;
                    font-size: 11px;
                    font-weight: 700;
                }
                QPushButton:hover {
                    background-color: #DC2626;
                    border-color: #EF4444;
                }
            """)
            btn_edit.clicked.connect(lambda _, fecha_target=d["fecha"]: self._abrir_dialogo_edicion(fecha_target))
            self._vales_edit_buttons.append(btn_edit)
            self.table_vales.setCellWidget(r, 10, btn_edit)

        self.table_vales.setUpdatesEnabled(True)
        if row_hoy >= 0:
            item_hoy = self.table_vales.item(row_hoy, 0)
            if item_hoy:
                self.table_vales.scrollToItem(item_hoy)

    def _copiar_whatsapp_vales(self):
        con_vales = self.con_vales
        if not con_vales:
            return
        tot_ent = sum(d["vales_entregados"] for d in con_vales)
        tot_canj = sum(d["vales_canjeados"] for d in con_vales)
        tot_saldo = tot_ent - tot_canj
        tot_u = sum(d["para_unidad"] for d in con_vales)
        tot_l = sum(d["local"] for d in con_vales)
        tot_t = sum(d["total_policias"] for d in con_vales)
        sede_name = LOCAL_NAMES.get(self.current_local, self.current_local.upper())
        mes_nombre = self.combo_periodo.currentText()
        signo_s = "+" if tot_saldo > 0 else ""

        texto = (
            f"🎟️ *CONTROL DIARIO DE VALES Y TICKETS POLICIALES — {sede_name.upper()}*\n"
            f"📅 *Período:* {mes_nombre}\n"
            f"───────────────────────────\n"
            f"🎫 *CONSUMO DE TICKETS POLICIALES:*\n"
            f"  • Para Unidad: {tot_u:,} tickets\n"
            f"  • En Local: {tot_l:,} tickets\n"
            f"  ➜ *TOTAL TICKETS ATENDIDOS:* {tot_t:,} tickets\n"
            f"───────────────────────────\n"
            f"🎟️ *BALANCE DE VALES POLICIALES:*\n"
            f"  • Total Vales Entregados a la PNP: {tot_ent:,}\n"
            f"  • Total Vales Canjeados en Local: {tot_canj:,}\n"
            f"  ➜ *VALES RESTANTES POR CANJEAR:* {signo_s}{tot_saldo:,} vales\n"
            f"───────────────────────────\n"
            f"🌟 *LA PROVINCIAL* — Control de Vales y Tickets"
        )
        QApplication.clipboard().setText(texto)
        ToastManager.show_success("¡Balance de vales y tickets copiado para WhatsApp!", self)

    def _abrir_cobrar_deudas(self):
        if not AccessController(db=self.ticket_service.repo.db).ensure_write_access(
            self, "Cobrar deuda de lista de deudores", permiso="operar_diario"
        ):
            return
        from views.dialogs.cobrar_deudores_dialog import CobrarDeudoresDialog
        precio_taper = self.config_repo.get_float("precio_taper_unitario", 1.0)
        dlg = CobrarDeudoresDialog(
            cuenta_service=self.cuenta_service,
            precio_menu=getattr(self, "_loaded_tarifa", 12.0),
            precio_taper=precio_taper,
            parent=self,
        )
        if dlg.exec() and dlg.pagos_registrados > 0:
            ToastManager.show_success(
                f"Se compensaron {dlg.pagos_registrados} deuda(s) con tickets/tapers.",
                self,
            )
            self.cargar_datos()
            self.datos_actualizados.emit()

    def _abrir_historial_cobranzas(self):
        dlg = HistorialCobranzasDialog(cuenta_service=self.cuenta_service, parent=self)
        dlg.cobranza_actualizada.connect(self._on_cobranza_actualizada)
        dlg.exec()

    def _abrir_siguiente_dia(self, fecha_actual_str: str):
        try:
            dt = datetime.strptime(fecha_actual_str, "%Y-%m-%d")
            sig_dt = dt + timedelta(days=1)
            if sig_dt.month == self.current_mes and sig_dt.year == self.current_anio:
                sig_fecha_str = sig_dt.strftime("%Y-%m-%d")
                self._abrir_dialogo_edicion(sig_fecha_str)
        except Exception:
            pass

    def set_readonly_mode(self, readonly: bool):
        self._readonly_mode = bool(readonly)
        inputs = []
        for w in getattr(self, "spin_widgets", {}).values():
            inputs.extend([w.get("unidad"), w.get("local"), w.get("vales"), w.get("tapers"), w.get("obs")])
        AccessController.apply_readonly_widgets(
            self._readonly_mode,
            buttons=[
                getattr(self, "btn_config", None),
                getattr(self, "btn_tapers_hoy", None),
                getattr(self, "btn_save_all", None),
                getattr(self, "btn_cobrar_deudas", None),
            ],
            inputs=inputs,
        )
        for btn in getattr(self, "_list_edit_buttons", []):
            btn.setText("👁️ Ver" if self._readonly_mode else "✏️ Editar")
        for btn in getattr(self, "_vales_edit_buttons", []):
            btn.setText("👁️ Ver Día" if self._readonly_mode else "✏️ Editar Día")
        if hasattr(self, "cobranzas_panel") and self.cobranzas_panel is not None:
            self.cobranzas_panel.set_readonly_mode(self._readonly_mode)
        if hasattr(self, "control_tapers_panel") and self.control_tapers_panel is not None:
            self.control_tapers_panel.set_readonly_mode(self._readonly_mode)

    def _on_guardar_todo_lista(self):
        if not AccessController(db=self.ticket_service.repo.db).ensure_write_access(
            self, "Guardar lote de tickets y vales en calendario", permiso="operar_diario"
        ):
            return
        from services.auth_service import AuthService
        actor = AuthService(db=self.ticket_service.repo.db).get_active_user()
        guardados = 0
        for r, td in enumerate(self.diarios):
            w = self.spin_widgets.get(r)
            if w:
                u = w["unidad"].value()
                l = w["local"].value()
                v = w["vales"].value()
                v_ent = w.get("vales_entregados", 0)
                obs = w["obs"].text().strip() or None

                self.ticket_service.guardar_ticket_y_vales(
                    fecha=td.fecha,
                    para_unidad=u,
                    local=l,
                    vales_entregados=v_ent,
                    vales_canjeados=v,
                    local_id=self.current_local,
                    observacion=obs,
                    usuario=actor.username,
                    rol=actor.rol,
                )
                cant_tap = w["tapers"].value() if "tapers" in w else 0
                if cant_tap != w.get("tapers_orig", 0):
                    ti = w.get("taper_info") or {}
                    self.taper_service.guardar_o_actualizar_dia(
                        fecha=td.fecha,
                        cantidad_tapers=cant_tap,
                        pago_efectivo=float(ti.get("pago_efectivo", 0.0) or 0.0),
                        pago_yape=float(ti.get("pago_yape", 0.0) or 0.0),
                        gasto_delivery=float(ti.get("gasto_delivery", 0.0) or 0.0),
                        medio_pago_gasto=str(ti.get("medio_pago_gasto", "EFECTIVO") or "EFECTIVO"),
                        local_id=self.current_local,
                        observacion=obs,
                        usuario=actor.username,
                        rol=actor.rol,
                    )
                self.venta_service.sincronizar_desde_calendario(td.fecha)
                guardados += 1

        ToastManager.show_success(f"Se guardaron y cuadraron los {guardados} días del mes.", self)
        self.cargar_datos()
        self.datos_actualizados.emit()

    def _abrir_dialogo_tapers_hoy(self):
        hoy_str = date.today().strftime("%Y-%m-%d")
        if hoy_str in self.diarios_map:
            self._abrir_dialogo_edicion(hoy_str)
        elif self.diarios:
            self._abrir_dialogo_edicion(self.diarios[0].fecha)

    def _copiar_whatsapp_tapers(self):
        res = self.taper_service.get_resumen_mes(self.current_anio, self.current_mes, self.current_local)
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
            f"🛵 *Gasto Delivery:* S/ {res['gasto_delivery']:,.2f} "
            f"(EF S/ {res['gasto_delivery_efectivo']:,.2f} | YP S/ {res['gasto_delivery_yape']:,.2f})\n"
            f"⚖️ *BALANCE NETO TAPERS:* {signo}S/ {res['balance_neto']:,.2f}\n"
            f"🌟 *LA PROVINCIAL* — Calendario Tickets & Tapers"
        )
        QApplication.clipboard().setText(txt)
        ToastManager.show_success("Resumen de Tapers y Delivery copiado para WhatsApp", self)

    def _abrir_configuracion(self):
        if not AccessController(db=self.ticket_service.repo.db).ensure_write_access(
            self, "Modificar configuración de tarifa de ticket", permiso="operar_diario"
        ):
            return
        dlg = ConfiguracionPolicialDialog(parent=self)
        if dlg.exec() == QDialog.Accepted:
            self.cargar_datos()
            self.datos_actualizados.emit()

    def _abrir_grafica(self):
        dlg = GraficaPolicialDialog(
            diarios=self.diarios,
            anio=self.current_anio,
            mes=self.current_mes,
            local_id=self.current_local,
            parent=self
        )
        dlg.exec()

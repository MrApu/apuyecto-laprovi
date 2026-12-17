import re
from typing import Callable, List, Optional, Tuple
from urllib.parse import quote

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QTextEdit, QVBoxLayout
)

from repositories.configuracion_repository import ConfiguracionRepository
from views.components.toast import ToastManager
from views.styles.theme import ARROW_QSS


class WhatsAppDiarioDialog(QDialog):
    """
    Diálogo unificado para previsualizar, copiar y enviar el reporte diario por WhatsApp
    (ya sea desde Calendario Financiero o Calendario de Tickets).
    """

    def __init__(
        self,
        titulo: str,
        fechas: List[Tuple[str, str]],
        generador_texto: Callable[[str], str],
        fecha_inicial: Optional[str] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.fechas = fechas
        self.generador_texto = generador_texto
        self.config_repo = ConfiguracionRepository()

        self.setWindowTitle(titulo)
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen:
            avail = screen.availableGeometry()
            self.setMaximumSize(max(460, avail.width() - 40), max(400, avail.height() - 50))
            self.resize(min(600, int(avail.width() * 0.85)), min(640, int(avail.height() * 0.85)))
        else:
            self.resize(580, 620)
        self.setModal(True)

        self._init_ui(titulo, fecha_inicial)

    def _init_ui(self, titulo: str, fecha_inicial: Optional[str]):
        self.setStyleSheet("""
            QDialog { background-color: #0A0A0A; color: #FFFFFF; }
            QLabel { color: #E4E4E7; font-size: 12px; font-weight: 700; }
            QComboBox, QLineEdit {
                background-color: #18181B; color: #FFFFFF;
                border: 1px solid #3F3F46; border-radius: 6px;
                padding: 7px 10px; font-size: 12px; font-weight: 700;
            }
            QComboBox:focus, QLineEdit:focus { border: 1px solid #10B981; }
            QTextEdit {
                background-color: #111827; color: #F8FAFC;
                border: 1px solid #1F2937; border-radius: 8px;
                padding: 10px; font-family: 'Segoe UI', Consolas, sans-serif; font-size: 12px;
            }
        """ + ARROW_QSS)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        hdr = QFrame()
        hdr.setStyleSheet(
            "background-color: #064E3B; border: 1px solid #10B981; "
            "border-radius: 8px; padding: 8px;"
        )
        hl = QVBoxLayout(hdr)
        lbl_t = QLabel(f"📲 {titulo}")
        lbl_t.setStyleSheet("color: #FFFFFF; font-size: 14px; font-weight: 900; border: none;")
        lbl_s = QLabel(
            "Seleccione el día, revise o edite el mensaje y envíelo directamente por WhatsApp (o cópielo)."
        )
        lbl_s.setWordWrap(True)
        lbl_s.setStyleSheet("color: #A7F3D0; font-size: 11px; font-weight: 600; border: none;")
        hl.addWidget(lbl_t)
        hl.addWidget(lbl_s)
        layout.addWidget(hdr)

        row_date = QHBoxLayout()
        row_date.addWidget(QLabel("📅 Día del Reporte:"))
        self.cmb_fecha = QComboBox()
        sel_idx = 0
        for idx, (f_iso, f_label) in enumerate(self.fechas):
            self.cmb_fecha.addItem(f_label, f_iso)
            if fecha_inicial and f_iso == fecha_inicial:
                sel_idx = idx
        if self.fechas:
            self.cmb_fecha.setCurrentIndex(sel_idx)
        self.cmb_fecha.currentIndexChanged.connect(self._on_fecha_changed)
        row_date.addWidget(self.cmb_fecha, 1)
        layout.addLayout(row_date)

        row_tel = QHBoxLayout()
        row_tel.addWidget(QLabel("📞 N° WhatsApp (opcional):"))
        self.txt_telefono = QLineEdit()
        self.txt_telefono.setPlaceholderText("Ej: 51999888777 (vacío = elegir chat/grupo al abrir WhatsApp)")
        tel_saved = self.config_repo.get_valor("whatsapp_telefono_reporte", "")
        if tel_saved:
            self.txt_telefono.setText(tel_saved)
        row_tel.addWidget(self.txt_telefono, 1)
        layout.addLayout(row_tel)

        layout.addWidget(QLabel("📝 Vista Previa del Reporte:"))
        self.txt_preview = QTextEdit()
        layout.addWidget(self.txt_preview, 1)

        btns = QHBoxLayout()
        btn_cerrar = QPushButton("Cerrar")
        btn_cerrar.setCursor(Qt.PointingHandCursor)
        btn_cerrar.setStyleSheet(
            "background-color: #18181B; color: #D4D4D8; border: 1px solid #3F3F46; "
            "padding: 8px 14px; border-radius: 6px; font-weight: 700;"
        )
        btn_cerrar.clicked.connect(self.reject)
        btns.addWidget(btn_cerrar)

        btns.addStretch()

        self.btn_copiar = QPushButton("📋 Copiar Reporte")
        self.btn_copiar.setCursor(Qt.PointingHandCursor)
        self.btn_copiar.setStyleSheet(
            "background-color: #271214; color: #FFFFFF; border: 1px solid #DC2626; "
            "padding: 8px 14px; border-radius: 6px; font-weight: 800;"
        )
        self.btn_copiar.clicked.connect(self.copiar_al_portapapeles)
        btns.addWidget(self.btn_copiar)

        self.btn_enviar = QPushButton("📲 Enviar por WhatsApp")
        self.btn_enviar.setCursor(Qt.PointingHandCursor)
        self.btn_enviar.setStyleSheet(
            "background-color: #059669; color: #FFFFFF; border: 1px solid #34D399; "
            "padding: 8px 16px; border-radius: 6px; font-weight: 900;"
        )
        self.btn_enviar.clicked.connect(self.abrir_whatsapp)
        btns.addWidget(self.btn_enviar)

        layout.addLayout(btns)
        self._on_fecha_changed()

    def _on_fecha_changed(self):
        fecha_iso = self.cmb_fecha.currentData()
        if not fecha_iso:
            return
        texto = self.generador_texto(fecha_iso)
        self.txt_preview.setPlainText(texto)

    def get_texto(self) -> str:
        return self.txt_preview.toPlainText().strip()

    def get_whatsapp_url(self) -> str:
        texto = self.get_texto()
        raw_phone = self.txt_telefono.text().strip()
        digits = re.sub(r"\D", "", raw_phone)
        encoded = quote(texto)
        if digits:
            return f"https://wa.me/{digits}?text={encoded}"
        return f"https://wa.me/?text={encoded}"

    def copiar_al_portapapeles(self):
        texto = self.get_texto()
        QApplication.clipboard().setText(texto)
        ToastManager.show_success("📋 Reporte diario copiado al portapapeles", self)

    def abrir_whatsapp(self):
        texto = self.get_texto()
        QApplication.clipboard().setText(texto)
        raw_phone = re.sub(r"\D", "", self.txt_telefono.text().strip())
        if raw_phone:
            try:
                self.config_repo.set_valor(
                    "whatsapp_telefono_reporte",
                    raw_phone,
                    usuario="USUARIO",
                    motivo="Teléfono destino por defecto para reporte diario WhatsApp",
                )
            except Exception:
                pass
        QDesktopServices.openUrl(QUrl(self.get_whatsapp_url()))
        ToastManager.show_success("📲 Reporte copiado y enviado a WhatsApp", self)
        self.accept()

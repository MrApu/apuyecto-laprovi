from typing import Optional
from PySide6.QtCore import QEvent, QObject, QTimer, Qt
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent, QPalette
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QDoubleSpinBox, QSpinBox


_ZERO_EPS = 1e-9


class SmartInputHelper(QObject):
    """
    Filtro global para hacer intangibles los ceros iniciales en campos numéricos
    (QSpinBox y QDoubleSpinBox):
    - En estado 0 editable, muestra '0' / 'S/ 0.00' / '0 tapers' como placeholder tenue;
      al hacer clic o enfocar y escribir directamente se ingresa el nuevo valor sin
      necesidad de borrar ceros ni prefijos manualmente.
    - Al enfocar un campo con valor distinto de 0, selecciona la parte numérica para
      permitir reemplazo inmediato al teclear.
    - Preserva la operación con flechas ▲/▼, teclado (Up/Down/PageUp/PageDown),
      actualizaciones programáticas (setValue) y el bloqueo de solo lectura (Modo Invitado).
    """

    _instance: Optional["SmartInputHelper"] = None

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)

    @classmethod
    def install(cls, target: Optional[QObject] = None) -> "SmartInputHelper":
        app = target or QApplication.instance()
        if app is None:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

        if cls._instance is None:
            cls._instance = cls(app)
            app.installEventFilter(cls._instance)
        elif not app.property("_smart_input_helper_installed"):
            app.installEventFilter(cls._instance)

        app.setProperty("_smart_input_helper_installed", True)
        cls._instance.apply_to_existing(app)
        return cls._instance

    def apply_to_existing(self, app: Optional[QApplication] = None):
        app = app or QApplication.instance()
        if app is None:
            return
        for widget in app.allWidgets():
            if self._is_target_spinbox(widget):
                self._setup_spinbox(widget)

    @staticmethod
    def _is_target_spinbox(obj: object) -> bool:
        return isinstance(obj, (QSpinBox, QDoubleSpinBox))

    @staticmethod
    def _ghost_target_value(spin: QAbstractSpinBox) -> Optional[float]:
        if spin.isReadOnly() or not spin.isEnabled():
            return None
        if spin.specialValueText():
            return None
        custom = spin.property("_smart_ghost_value")
        try:
            tgt = float(custom) if custom is not None else 0.0
            if float(spin.minimum()) <= tgt <= float(spin.maximum()):
                return tgt
        except Exception:
            pass
        return None

    @classmethod
    def _supports_zero_ghost(cls, spin: QAbstractSpinBox) -> bool:
        return cls._ghost_target_value(spin) is not None

    @classmethod
    def _is_zero(cls, spin: QAbstractSpinBox) -> bool:
        tgt = cls._ghost_target_value(spin)
        cmp_val = 0.0 if tgt is None else tgt
        try:
            return abs(float(spin.value()) - cmp_val) < _ZERO_EPS
        except Exception:
            return False

    @staticmethod
    def _has_focus(spin: QAbstractSpinBox) -> bool:
        le = spin.lineEdit()
        return spin.hasFocus() or (le is not None and le.hasFocus())

    def _capture_affixes(self, spin: QAbstractSpinBox):
        """Conserva prefijo/sufijo reales del widget cuando no están ocultos por el modo fantasma."""
        if not spin.property("_smart_ghost_active"):
            spin.setProperty("_smart_orig_prefix", spin.prefix())
            spin.setProperty("_smart_orig_suffix", spin.suffix())
        else:
            cur_pre = spin.prefix()
            cur_suf = spin.suffix()
            if cur_pre:
                spin.setProperty("_smart_orig_prefix", cur_pre)
                spin.blockSignals(True)
                spin.setPrefix("")
                spin.blockSignals(False)
            if cur_suf:
                spin.setProperty("_smart_orig_suffix", cur_suf)
                spin.blockSignals(True)
                spin.setSuffix("")
                spin.blockSignals(False)

    @staticmethod
    def _format_numeric(spin: QAbstractSpinBox, val) -> str:
        if isinstance(spin, QDoubleSpinBox):
            try:
                return spin.textFromValue(float(val))
            except Exception:
                return f"{float(val):.{spin.decimals()}f}"
        try:
            return spin.textFromValue(int(val))
        except Exception:
            return str(int(val))

    def _build_placeholder(self, spin: QAbstractSpinBox, prefix: str, suffix: str) -> str:
        tgt = self._ghost_target_value(spin)
        base = 0.0 if tgt is None else tgt
        val = float(base) if isinstance(spin, QDoubleSpinBox) else int(round(base))
        return f"{prefix}{self._format_numeric(spin, val)}{suffix}"

    @staticmethod
    def _apply_placeholder_palette(le):
        pal = le.palette()
        pal.setColor(QPalette.PlaceholderText, QColor("#71717A"))
        le.setPalette(pal)

    def _enter_ghost_mode(self, spin: QAbstractSpinBox):
        le = spin.lineEdit()
        if le is None or not self._supports_zero_ghost(spin) or not self._is_zero(spin):
            return
        self._capture_affixes(spin)
        orig_pre = spin.property("_smart_orig_prefix") or ""
        orig_suf = spin.property("_smart_orig_suffix") or ""
        placeholder = self._build_placeholder(spin, orig_pre, orig_suf)
        self._apply_placeholder_palette(le)

        spin.blockSignals(True)
        le.blockSignals(True)
        try:
            spin.setProperty("_smart_ghost_active", True)
            if spin.prefix():
                spin.setPrefix("")
            if spin.suffix():
                spin.setSuffix("")
            le.setPlaceholderText(placeholder)
            if le.text():
                le.clear()
        finally:
            le.blockSignals(False)
            spin.blockSignals(False)

    def _restore_affixes_and_text(self, spin: QAbstractSpinBox):
        """Restaura prefix/suffix reales y sincroniza el texto formateado según value()."""
        le = spin.lineEdit()
        if not spin.property("_smart_ghost_active"):
            return
        orig_pre = spin.property("_smart_orig_prefix") or ""
        orig_suf = spin.property("_smart_orig_suffix") or ""
        val = spin.value()
        formatted = f"{orig_pre}{self._format_numeric(spin, val)}{orig_suf}"

        spin.blockSignals(True)
        if le is not None:
            le.blockSignals(True)
        try:
            spin.setProperty("_smart_ghost_active", False)
            spin.setPrefix(orig_pre)
            spin.setSuffix(orig_suf)
            spin.setValue(val)
            if le is not None:
                le.setPlaceholderText("")
                le.setText(formatted)
        finally:
            if le is not None:
                le.blockSignals(False)
            spin.blockSignals(False)

    def _select_numeric_part(self, spin: QAbstractSpinBox):
        le = spin.lineEdit()
        if le is None or le.isReadOnly():
            return
        txt = le.text()
        if not txt:
            return
        pre = spin.prefix()
        suf = spin.suffix()
        start = len(pre) if pre and txt.startswith(pre) else 0
        end = len(txt) - len(suf) if suf and txt.endswith(suf) else len(txt)
        if end > start:
            le.setSelection(start, end - start)
        else:
            le.selectAll()

    def _setup_spinbox(self, spin: QAbstractSpinBox):
        le = spin.lineEdit()
        if le is None:
            return

        if not spin.property("_smart_hooked"):
            spin.setProperty("_smart_hooked", True)
            spin.setProperty("_smart_ghost_active", False)
            spin.setProperty("_smart_just_focused", False)
            le.setProperty("_smart_parent_spin", spin)
            le.installEventFilter(self)
            spin.valueChanged.connect(lambda _v, s=spin: self._on_value_changed(s))
            spin.editingFinished.connect(lambda s=spin: self._on_editing_finished(s))

        self._capture_affixes(spin)
        if self._supports_zero_ghost(spin) and self._is_zero(spin) and not self._has_focus(spin):
            self._enter_ghost_mode(spin)
        elif not self._supports_zero_ghost(spin) and spin.property("_smart_ghost_active"):
            self._restore_affixes_and_text(spin)

    def _on_value_changed(self, spin: QAbstractSpinBox):
        try:
            le = spin.lineEdit()
            if le is None:
                return
            focused = self._has_focus(spin)
            if self._is_zero(spin):
                if not focused and self._supports_zero_ghost(spin):
                    self._enter_ghost_mode(spin)
            else:
                if spin.property("_smart_ghost_active") and not focused:
                    self._restore_affixes_and_text(spin)
        except RuntimeError:
            pass

    def _on_editing_finished(self, spin: QAbstractSpinBox):
        try:
            if spin.property("_smart_ghost_active"):
                if not self._is_zero(spin):
                    self._restore_affixes_and_text(spin)
                elif not self._has_focus(spin):
                    self._enter_ghost_mode(spin)
        except RuntimeError:
            pass

    def _handle_focus_in(self, spin: QAbstractSpinBox):
        try:
            if spin.isReadOnly() or not spin.isEnabled():
                return
            self._setup_spinbox(spin)
            if self._supports_zero_ghost(spin) and self._is_zero(spin):
                self._enter_ghost_mode(spin)
            else:
                self._restore_affixes_and_text(spin)
                self._select_numeric_part(spin)
        except RuntimeError:
            pass

    def _deferred_post_click_focus(self, spin: QAbstractSpinBox):
        try:
            if not self._has_focus(spin):
                return
            if not self._is_zero(spin):
                self._select_numeric_part(spin)
        except RuntimeError:
            pass

    def _handle_focus_out(self, spin: QAbstractSpinBox):
        try:
            if self._has_focus(spin):
                return
            spin.setProperty("_smart_just_focused", False)
            if spin.property("_smart_ghost_active"):
                if not self._is_zero(spin):
                    self._restore_affixes_and_text(spin)
                else:
                    self._enter_ghost_mode(spin)
            elif self._supports_zero_ghost(spin) and self._is_zero(spin):
                self._enter_ghost_mode(spin)
            else:
                le = spin.lineEdit()
                tgt = self._ghost_target_value(spin)
                if le is not None and not le.text().strip() and tgt is not None:
                    spin.setValue(float(tgt) if isinstance(spin, QDoubleSpinBox) else int(round(tgt)))
                    self._enter_ghost_mode(spin)
        except RuntimeError:
            pass

    def _sync_after_show(self, spin: QAbstractSpinBox):
        """Asegura el estado fantasma tras finalizar Polish/Show de Qt (evita que updateEdit() restaure '0.00')."""
        try:
            le = spin.lineEdit()
            if le is None:
                return
            self._capture_affixes(spin)
            if self._supports_zero_ghost(spin) and self._is_zero(spin):
                if not self._has_focus(spin) or spin.property("_smart_ghost_active"):
                    self._enter_ghost_mode(spin)
        except RuntimeError:
            pass

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        etype = event.type()

        # Caso A: eventos en un QSpinBox / QDoubleSpinBox
        if self._is_target_spinbox(obj):
            if etype in (QEvent.Polish, QEvent.Show):
                self._setup_spinbox(obj)
                QTimer.singleShot(0, lambda s=obj: self._sync_after_show(s))
            elif etype in (QEvent.ReadOnlyChange, QEvent.EnabledChange):
                QTimer.singleShot(0, lambda s=obj: self._setup_spinbox(s))
            elif etype == QEvent.MouseButtonPress and isinstance(event, QMouseEvent):
                le = obj.lineEdit()
                if le is not None and not le.geometry().contains(event.position().toPoint()):
                    # Clic sobre botones ▲/▼: materializar 0 antes del step
                    if obj.property("_smart_ghost_active"):
                        self._restore_affixes_and_text(obj)
            elif etype == QEvent.KeyPress and isinstance(event, QKeyEvent):
                if event.key() in (Qt.Key_Up, Qt.Key_Down, Qt.Key_PageUp, Qt.Key_PageDown):
                    if obj.property("_smart_ghost_active"):
                        self._restore_affixes_and_text(obj)
            elif etype == QEvent.FocusIn:
                obj.setProperty("_smart_just_focused", True)
                self._handle_focus_in(obj)
            elif etype == QEvent.FocusOut:
                QTimer.singleShot(0, lambda s=obj: self._handle_focus_out(s))
            return False

        # Caso B: eventos en el QLineEdit interno del SpinBox
        parent_spin = obj.property("_smart_parent_spin") if obj is not None else None
        if parent_spin is not None and self._is_target_spinbox(parent_spin):
            try:
                if etype == QEvent.FocusIn:
                    parent_spin.setProperty("_smart_just_focused", True)
                    self._handle_focus_in(parent_spin)
                elif etype == QEvent.MouseButtonPress and isinstance(event, QMouseEvent):
                    if not parent_spin.isReadOnly() and parent_spin.isEnabled():
                        if self._supports_zero_ghost(parent_spin) and self._is_zero(parent_spin):
                            self._enter_ghost_mode(parent_spin)
                        elif parent_spin.property("_smart_just_focused"):
                            parent_spin.setProperty("_smart_just_focused", False)
                            QTimer.singleShot(0, lambda s=parent_spin: self._deferred_post_click_focus(s))
                elif etype == QEvent.KeyPress and isinstance(event, QKeyEvent):
                    if event.key() in (Qt.Key_Up, Qt.Key_Down, Qt.Key_PageUp, Qt.Key_PageDown):
                        if parent_spin.property("_smart_ghost_active"):
                            self._restore_affixes_and_text(parent_spin)
                elif etype == QEvent.FocusOut:
                    QTimer.singleShot(0, lambda s=parent_spin: self._handle_focus_out(s))
            except RuntimeError:
                pass
            return False

        return False

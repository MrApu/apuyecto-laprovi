from typing import Optional
from PySide6.QtCore import QObject, QEvent, Qt, QPoint
from PySide6.QtWidgets import (
    QApplication, QWidget, QAbstractScrollArea, QAbstractItemView,
    QComboBox, QAbstractSpinBox, QSlider, QDial
)
from PySide6.QtGui import QWheelEvent, QMouseEvent


class GlobalScrollHelper(QObject):
    """
    Filtro global de eventos de mouse para toda la aplicación:
    1. Evita que QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit o lienzos de Matplotlib
       (FigureCanvasQTAgg) capturen/bloqueen la rueda del mouse al desplazarse por áreas con scroll.
    2. Redirige el evento Wheel hacia el QScrollArea / QTableWidget contenedor real, soportando
       desplazamiento fluido y cascada desde tablas internas hacia el scroll padre.
    3. Permite arrastrar (pan) cualquier QScrollArea o QTableWidget manteniendo presionado
       el botón central (la rueda del mouse).
    """
    _instance: Optional["GlobalScrollHelper"] = None

    def __init__(self, parent=None):
        super().__init__(parent)
        self._dragging = False
        self._drag_sa: Optional[QAbstractScrollArea] = None
        self._drag_origin = QPoint()
        self._drag_h_start = 0
        self._drag_v_start = 0

    @classmethod
    def install(cls, target: Optional[QObject] = None) -> "GlobalScrollHelper":
        app = target or QApplication.instance()
        if app is None:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

        if cls._instance is None:
            cls._instance = cls(app)
            app.installEventFilter(cls._instance)
        elif not app.property("_global_scroll_helper_installed"):
            app.installEventFilter(cls._instance)

        app.setProperty("_global_scroll_helper_installed", True)
        from views.components.smart_input_helper import SmartInputHelper
        from views.components.dialog_helper import DialogSizeHelper
        SmartInputHelper.install(app)
        DialogSizeHelper.install(app)
        return cls._instance

    @staticmethod
    def _is_matplotlib_canvas(widget: Optional[QWidget]) -> bool:
        w = widget
        while w is not None:
            cls_name = type(w).__name__
            if "FigureCanvas" in cls_name:
                return True
            if isinstance(w, QAbstractScrollArea):
                return False
            w = w.parentWidget()
        return False

    @staticmethod
    def _find_blocking_input(widget: Optional[QWidget]) -> Optional[QWidget]:
        w = widget
        while w is not None:
            if isinstance(w, (QComboBox, QAbstractSpinBox, QSlider, QDial)):
                return w
            if isinstance(w, QAbstractScrollArea):
                return None
            w = w.parentWidget()
        return None

    @staticmethod
    def _find_scroll_ancestors(widget: Optional[QWidget]) -> list[QAbstractScrollArea]:
        ancestors: list[QAbstractScrollArea] = []
        w = widget
        while w is not None:
            if isinstance(w, QAbstractScrollArea):
                ancestors.append(w)
            w = w.parentWidget()
        return ancestors

    @staticmethod
    def _scrollable_bars(sa: QAbstractScrollArea) -> tuple[bool, bool]:
        try:
            vbar = sa.verticalScrollBar()
            hbar = sa.horizontalScrollBar()
            can_v = (
                vbar is not None
                and sa.verticalScrollBarPolicy() != Qt.ScrollBarAlwaysOff
                and vbar.maximum() > vbar.minimum()
            )
            can_h = (
                hbar is not None
                and sa.horizontalScrollBarPolicy() != Qt.ScrollBarAlwaysOff
                and hbar.maximum() > hbar.minimum()
            )
            return can_v, can_h
        except RuntimeError:
            return False, False

    def _scroll_area_by_wheel(self, sa: QAbstractScrollArea, event: QWheelEvent) -> bool:
        can_v, can_h = self._scrollable_bars(sa)
        if not can_v and not can_h:
            return False

        try:
            if isinstance(sa, QAbstractItemView):
                sa.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
                sa.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)

            pixel = event.pixelDelta()
            angle = event.angleDelta()
            shift = bool(event.modifiers() & Qt.ShiftModifier)

            if not pixel.isNull():
                dy = pixel.y()
                dx = pixel.x()
            else:
                dy = int(round((angle.y() / 120.0) * 48))
                dx = int(round((angle.x() / 120.0) * 48))

            if shift or (not can_v and can_h and dx == 0):
                dx = dy if dx == 0 else dx
                dy = 0

            moved = False
            vbar = sa.verticalScrollBar()
            hbar = sa.horizontalScrollBar()

            if dy != 0 and can_v and vbar is not None:
                old_v = vbar.value()
                new_v = max(vbar.minimum(), min(vbar.maximum(), old_v - dy))
                if new_v != old_v:
                    vbar.setValue(new_v)
                    moved = True

            if dx != 0 and can_h and hbar is not None:
                old_h = hbar.value()
                new_h = max(hbar.minimum(), min(hbar.maximum(), old_h - dx))
                if new_h != old_h:
                    hbar.setValue(new_h)
                    moved = True

            return moved
        except RuntimeError:
            return False

    def _finish_drag(self):
        if self._dragging:
            self._dragging = False
            self._drag_sa = None
            if QApplication.overrideCursor() is not None:
                QApplication.restoreOverrideCursor()

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        etype = event.type()

        # 1. Middle-button drag ("arrastre con la rueda del mouse")
        if etype == QEvent.MouseButtonPress and isinstance(event, QMouseEvent):
            if event.button() == Qt.MiddleButton and isinstance(obj, QWidget):
                for sa in self._find_scroll_ancestors(obj):
                    can_v, can_h = self._scrollable_bars(sa)
                    if can_v or can_h:
                        try:
                            self._dragging = True
                            self._drag_sa = sa
                            self._drag_origin = event.globalPosition().toPoint()
                            self._drag_h_start = sa.horizontalScrollBar().value()
                            self._drag_v_start = sa.verticalScrollBar().value()
                            QApplication.setOverrideCursor(Qt.ClosedHandCursor)
                            return True
                        except RuntimeError:
                            self._finish_drag()
                            break

        elif etype == QEvent.MouseMove and isinstance(event, QMouseEvent):
            if self._dragging and self._drag_sa is not None:
                try:
                    pos = event.globalPosition().toPoint()
                    delta = pos - self._drag_origin
                    hbar = self._drag_sa.horizontalScrollBar()
                    vbar = self._drag_sa.verticalScrollBar()
                    if hbar is not None and hbar.maximum() > hbar.minimum():
                        hbar.setValue(max(hbar.minimum(), min(hbar.maximum(), self._drag_h_start - delta.x())))
                    if vbar is not None and vbar.maximum() > vbar.minimum():
                        vbar.setValue(max(vbar.minimum(), min(vbar.maximum(), self._drag_v_start - delta.y())))
                    return True
                except RuntimeError:
                    self._finish_drag()

        elif etype == QEvent.MouseButtonRelease and isinstance(event, QMouseEvent):
            if self._dragging and event.button() == Qt.MiddleButton:
                self._finish_drag()
                return True

        # 2. Wheel scroll reliability across charts, tables, spinboxes, combos & QScrollAreas
        elif etype == QEvent.Wheel and isinstance(event, QWheelEvent):
            if not isinstance(obj, QWidget):
                return False

            ancestors = self._find_scroll_ancestors(obj)
            if not ancestors:
                return False

            # A. Matplotlib FigureCanvas inside QScrollArea: pass directly to ancestor scroll
            if self._is_matplotlib_canvas(obj):
                for sa in ancestors:
                    if self._scroll_area_by_wheel(sa, event):
                        event.accept()
                        return True
                return False

            # B. ComboBox / SpinBox / DoubleSpinBox / DateEdit / Slider inside scrollable area
            inp = self._find_blocking_input(obj)
            if inp is not None:
                if isinstance(inp, QComboBox):
                    try:
                        if inp.view() and inp.view().isVisible():
                            return False
                    except RuntimeError:
                        pass

                in_item_view = any(isinstance(sa, QAbstractItemView) for sa in ancestors)
                has_scrollable_ancestor = any(any(self._scrollable_bars(sa)) for sa in ancestors)
                ctrl_held = bool(event.modifiers() & Qt.ControlModifier)

                if not ctrl_held and (in_item_view or has_scrollable_ancestor):
                    for sa in ancestors:
                        if self._scroll_area_by_wheel(sa, event):
                            event.accept()
                            return True
                    if has_scrollable_ancestor:
                        event.ignore()
                        return True

            # C. Ensure QTableWidget / QAbstractItemView scrolls smoothly per pixel
            # and cascades to parent scroll area when unable to scroll further
            sa0 = ancestors[0]
            if isinstance(sa0, QAbstractItemView):
                try:
                    sa0.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
                    sa0.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
                except RuntimeError:
                    pass

            if len(ancestors) > 1 or not self._scrollable_bars(sa0)[0]:
                # Let scrollable ancestors handle if inner area cannot scroll in that direction
                can_v0, can_h0 = self._scrollable_bars(sa0)
                if not can_v0 and not can_h0:
                    for sa in ancestors[1:]:
                        if self._scroll_area_by_wheel(sa, event):
                            event.accept()
                            return True

        return False

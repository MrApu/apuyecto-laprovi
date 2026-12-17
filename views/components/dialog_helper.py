from typing import Optional
from PySide6.QtCore import QEvent, QObject, QRect, QSize, Qt
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QDialog,
    QFileDialog,
    QFontDialog,
    QInputDialog,
    QLabel,
    QMessageBox,
    QProgressDialog,
    QScrollArea,
    QTabWidget,
    QTableWidget,
    QWidget,
)


_SYSTEM_DIALOG_TYPES = (
    QMessageBox,
    QFileDialog,
    QInputDialog,
    QProgressDialog,
    QColorDialog,
    QFontDialog,
)


def _active_screen_geometry(widget: QWidget) -> QRect:
    """Obtiene availableGeometry() de la pantalla donde se mostrará el diálogo."""
    screen = widget.screen()
    if screen is None and widget.parentWidget() is not None:
        screen = widget.parentWidget().screen()
    if screen is None:
        screen = QGuiApplication.screenAt(QCursor.pos())
    if screen is None:
        screen = QGuiApplication.primaryScreen()
    if screen is None:
        return QRect(0, 0, 1280, 720)
    return screen.availableGeometry()


def _unwrapped_safe_width_needed(root: QWidget) -> int:
    """Calcula el ancho horizontal mínimo requerido por los widgets reales sin forzar exceso por tablas/charts."""
    lay = root.layout()
    if lay is not None:
        lay.activate()
    return max(root.minimumSizeHint().width(), root.sizeHint().width())


def _chrome_height_excluding_scroll(dialog: QDialog, sa: QScrollArea) -> int:
    """Calcula la altura real de cabecera + pie fuera de un QScrollArea (sin usar altura por defecto pre-show)."""
    lay = dialog.layout()
    if lay is None:
        return 0
    m = lay.contentsMargins()
    total = m.top() + m.bottom()
    visible_items = 0
    for i in range(lay.count()):
        item = lay.itemAt(i)
        w = item.widget()
        if w is sa:
            visible_items += 1
            continue
        if w is not None:
            if not w.isHidden():
                total += max(w.sizeHint().height(), item.sizeHint().height())
                visible_items += 1
        elif item.layout() is not None:
            total += item.sizeHint().height()
            visible_items += 1
    if visible_items > 1:
        total += (visible_items - 1) * max(0, lay.spacing())
    return total


def _measure_scroll_area_needs(sa: QScrollArea, max_body_w: int) -> tuple[int, int]:
    """Calcula ancho y alto ideales del contenido interno de un QScrollArea."""
    sw = sa.widget()
    if sw is None:
        return (0, 0)
    lay = sw.layout()
    if lay is not None:
        lay.activate()

    sw_msh = sw.minimumSizeHint()
    sw_sh = sw.sizeHint()

    # Ancho deseado: suficiente para mostrar todo horizontalmente sin desbordar la pantalla
    ideal_w = max(sw_msh.width(), sw_sh.width()) + 24
    cand_w = min(max_body_w, max(sw_msh.width() + 24, ideal_w))

    # Alto deseado evaluado al ancho candidato (respeta wordWrap / heightForWidth)
    body_inner_w = max(120, cand_w - 22)
    if lay is not None and lay.hasHeightForWidth():
        hfw = lay.totalHeightForWidth(body_inner_w)
    else:
        hfw = sw_sh.height()
    ideal_h = max(sw_sh.height(), hfw, sw_msh.height()) + 12

    # Si hay tablas dentro del scroll, darles un poco de altura cómoda cuando tengan filas
    for tbl in sw.findChildren(QTableWidget):
        if tbl.isVisibleTo(sw) and tbl.rowCount() > 0:
            rows_vis = min(tbl.rowCount(), 8)
            hh = tbl.horizontalHeader().height() if tbl.horizontalHeader().isVisible() else 28
            rh = max(26, tbl.verticalHeader().defaultSectionSize())
            desired_tbl_h = hh + rows_vis * rh + 14
            if desired_tbl_h > tbl.height():
                ideal_h = max(ideal_h, sw_sh.height() + min(180, desired_tbl_h - tbl.height()))

    return (ideal_w, ideal_h)


def ajustar_dialogo_a_pantalla(
    dialog: QDialog,
    *,
    scroll_area: Optional[QScrollArea] = None,
    min_w: int = 0,
    min_h: int = 0,
    center: bool = True,
) -> QSize:
    """
    Ajusta automáticamente un QDialog al tamaño requerido por su contenido y a la pantalla activa:
    - Horizontalmente: amplía el ancho lo necesario para que no se recorte ningún control ni texto
      (hasta el ancho útil de la pantalla).
    - Verticalmente: si hay espacio en la pantalla, expande hasta mostrar todo sin scroll; si no
      alcanza el alto, acota dentro de availableGeometry() manteniendo botones inferiores visibles.
    - Centra o reubica dentro de los límites visibles de la pantalla.
    """
    if dialog is None or isinstance(dialog, _SYSTEM_DIALOG_TYPES):
        return QSize()

    avail = _active_screen_geometry(dialog)
    max_w = max(360, avail.width() - 24)
    max_h = max(260, avail.height() - 32)

    if dialog.minimumWidth() > max_w:
        dialog.setMinimumWidth(max_w)
    if dialog.minimumHeight() > max_h:
        dialog.setMinimumHeight(max_h)
    dialog.setMaximumSize(max_w, max_h)

    lay = dialog.layout()
    if lay is not None:
        lay.activate()

    dlg_msh = dialog.minimumSizeHint()
    dlg_sh = dialog.sizeHint()

    cur_w = dialog.width() if dialog.testAttribute(Qt.WA_Resized) else 0
    cur_h = dialog.height() if dialog.testAttribute(Qt.WA_Resized) else 0

    needed_w = max(min_w, dlg_msh.width(), dlg_sh.width(), cur_w)
    needed_h = max(min_h, dlg_msh.height(), dlg_sh.height(), cur_h)

    scroll_areas = (
        [scroll_area]
        if scroll_area is not None
        else [sa for sa in dialog.findChildren(QScrollArea) if sa.widgetResizable() and sa.widget() is not None]
    )

    m = lay.contentsMargins() if lay is not None else None
    outer_w_margins = (m.left() + m.right()) if m is not None else 24

    for sa in scroll_areas:
        if sa is None or sa.widget() is None:
            continue
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        sa_w, sa_h = _measure_scroll_area_needs(sa, max(240, max_w - outer_w_margins))
        needed_w = max(needed_w, sa_w + outer_w_margins + 8)

        chrome_h = _chrome_height_excluding_scroll(dialog, sa)
        needed_h = max(needed_h, chrome_h + sa_h + 24)

    target_w = max(min(needed_w, max_w), min(max_w, max(min_w, dlg_msh.width())))
    target_w = min(max_w, max(320, target_w))

    # Recalcular altura de etiquetas con wordWrap usando el ancho final decidido
    if lay is not None and lay.hasHeightForWidth() and not scroll_areas:
        hfw = lay.totalHeightForWidth(target_w)
        needed_h = max(needed_h, hfw + 10)
    elif scroll_areas:
        body_max_w = max(200, target_w - outer_w_margins - 20)
        for sa in scroll_areas:
            sw = sa.widget() if sa else None
            if sw is not None and sw.layout() is not None and sw.layout().hasHeightForWidth():
                hfw_sw = sw.layout().totalHeightForWidth(body_max_w)
                chrome_h = _chrome_height_excluding_scroll(dialog, sa)
                needed_h = max(needed_h, chrome_h + max(sw.sizeHint().height(), hfw_sw) + 28)

    target_h = min(max_h, max(220, needed_h))

    dialog.setProperty("_dialog_auto_sized", True)
    dialog.resize(target_w, target_h)

    if center:
        x = avail.left() + max(0, (avail.width() - target_w) // 2)
        y = avail.top() + max(0, (avail.height() - target_h) // 2)
        dialog.move(x, y)
    else:
        fg = dialog.frameGeometry()
        nx = max(avail.left(), min(fg.left(), avail.right() - target_w + 1))
        ny = max(avail.top(), min(fg.top(), avail.bottom() - target_h + 1))
        dialog.move(nx, ny)

    return QSize(target_w, target_h)


class DialogSizeHelper(QObject):
    """
    Filtro global en QApplication para garantizar que todas las ventanas emergentes (QDialog):
    - Se muestren completas sin recorte horizontal ni vertical cuando haya espacio en pantalla.
    - Se ajusten dinámicamente a la resolución y escala DPI del equipo activo.
    """

    _instance: Optional["DialogSizeHelper"] = None

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)

    @classmethod
    def install(cls, target: Optional[QObject] = None) -> "DialogSizeHelper":
        app = target or QApplication.instance()
        if app is None:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

        if cls._instance is None:
            cls._instance = cls(app)
            app.installEventFilter(cls._instance)
        elif not app.property("_dialog_size_helper_installed"):
            app.installEventFilter(cls._instance)

        app.setProperty("_dialog_size_helper_installed", True)
        return cls._instance

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Show
            and isinstance(obj, QDialog)
            and not isinstance(obj, _SYSTEM_DIALOG_TYPES)
            and not event.spontaneous()
        ):
            if not obj.property("_dialog_auto_sized"):
                try:
                    ajustar_dialogo_a_pantalla(obj, center=True)
                except RuntimeError:
                    pass
        return False

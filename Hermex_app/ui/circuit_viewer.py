"""Hop thoai xem 4 so do mach vector PyQt6 (chuan datasheet ESP32-C3 Super Mini) & Bang BOM."""
import math
from typing import Optional

from PyQt6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .circuit_schematics import (
    CANVAS_H,
    CANVAS_W,
    DIAGRAM_SPECS,
    build_bom_html,
    paint_schematic,
    render_schematic_pixmap,
)


class _SchematicCanvas(QWidget):
    """Khung ve so do vector truc tiep (khong qua anh): luon sac net o moi muc zoom.

    Cach dung giong ban do: lan chuot de zoom quanh con tro, keo chuot de di chuyen,
    nhay dup de phong to hoac ve vua khung. Khong the thu nho nho hon muc vua khung.
    """

    scale_changed = pyqtSignal(float, bool)  # (ti le hien tai, dang o che do vua khung)

    MAX_SCALE = 3.0
    WHEEL_STEP = 1.0015  # moi do lan: 120 don vi (1 nac chuot) ~ x1.2, touchpad muot theo quang lan

    def __init__(self, key: str, parent=None):
        super().__init__(parent)
        self._key = key
        self._scale = 0.6
        self._off = QPointF(0.0, 0.0)
        self._auto_fit = True
        self._drag_from: Optional[QPointF] = None
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim_value)
        self._anim_anchor = QPointF()
        self.setMinimumSize(320, 220)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip("Lăn chuột: phóng to / thu nhỏ  ·  Kéo chuột: di chuyển  ·  Nháy đúp: phóng to hoặc vừa khung")

    # ---- tinh toan ti le ----
    def fit_scale(self) -> float:
        w, h = max(1, self.width() - 2), max(1, self.height() - 2)
        return min(w / CANVAS_W, h / CANVAS_H)

    def scale(self) -> float:
        return self._scale

    def is_fit(self) -> bool:
        return self._auto_fit

    def _clamp(self, scale: float) -> float:
        return max(self.fit_scale(), min(max(self.MAX_SCALE, self.fit_scale()), scale))

    def _clamp_offset(self) -> None:
        cw, ch = CANVAS_W * self._scale, CANVAS_H * self._scale
        vw, vh = float(self.width()), float(self.height())
        ox = (vw - cw) / 2.0 if cw <= vw else min(0.0, max(vw - cw, self._off.x()))
        oy = (vh - ch) / 2.0 if ch <= vh else min(0.0, max(vh - ch, self._off.y()))
        self._off = QPointF(ox, oy)

    def _emit(self) -> None:
        self.scale_changed.emit(self._scale, self._auto_fit)

    # ---- thao tac zoom ----
    def zoom_at(self, new_scale: float, anchor: QPointF) -> None:
        """Doi ti le, giu nguyen diem dang nam duoi `anchor` (toa do khung)."""
        new_scale = self._clamp(new_scale)
        old = self._scale
        if old <= 0:
            return
        cx = (anchor.x() - self._off.x()) / old
        cy = (anchor.y() - self._off.y()) / old
        self._scale = new_scale
        self._off = QPointF(anchor.x() - cx * new_scale, anchor.y() - cy * new_scale)
        self._auto_fit = new_scale <= self.fit_scale() + 1e-3
        self._clamp_offset()
        self._emit()
        self.update()

    def zoom_by(self, factor: float, anchor: Optional[QPointF] = None, animated: bool = False) -> None:
        if anchor is None:
            anchor = QPointF(self.width() / 2.0, self.height() / 2.0)
        target = self._clamp(self._scale * factor)
        if animated:
            self._animate_to(target, anchor)
        else:
            self._anim.stop()
            self.zoom_at(target, anchor)

    def fit(self, animated: bool = True) -> None:
        center = QPointF(self.width() / 2.0, self.height() / 2.0)
        if animated and self.isVisible():
            self._animate_to(self.fit_scale(), center)
        else:
            self._anim.stop()
            self.zoom_at(self.fit_scale(), center)

    def _animate_to(self, target: float, anchor: QPointF) -> None:
        self._anim.stop()
        if abs(target - self._scale) < 1e-4:
            return
        self._anim_anchor = QPointF(anchor)
        self._anim.setStartValue(math.log(self._scale))
        self._anim.setEndValue(math.log(target))
        self._anim.start()

    def _on_anim_value(self, value) -> None:
        self.zoom_at(math.exp(float(value)), self._anim_anchor)

    # ---- su kien chuot / ban phim ----
    def wheelEvent(self, event) -> None:
        dy = event.angleDelta().y()
        if dy == 0:
            event.ignore()
            return
        self._anim.stop()
        self.zoom_at(self._scale * (self.WHEEL_STEP ** dy), event.position())
        event.accept()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._anim.stop()
            self._drag_from = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.setFocus()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_from is not None:
            cur = event.position()
            self._off = QPointF(self._off.x() + cur.x() - self._drag_from.x(), self._off.y() + cur.y() - self._drag_from.y())
            self._drag_from = cur
            self._clamp_offset()
            self.update()
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._drag_from is not None:
            self._drag_from = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._auto_fit:
            self._animate_to(self._clamp(max(1.0, self.fit_scale() * 2.0)), event.position())
        else:
            self.fit()
        event.accept()

    def keyPressEvent(self, event) -> None:
        key = event.key()
        step = 60.0
        if key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom_by(1.25, animated=True)
        elif key == Qt.Key.Key_Minus:
            self.zoom_by(1 / 1.25, animated=True)
        elif key == Qt.Key.Key_0:
            self.fit()
        elif key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            dx = {Qt.Key.Key_Left: step, Qt.Key.Key_Right: -step}.get(key, 0.0)
            dy = {Qt.Key.Key_Up: step, Qt.Key.Key_Down: -step}.get(key, 0.0)
            self._off = QPointF(self._off.x() + dx, self._off.y() + dy)
            self._clamp_offset()
            self.update()
        else:
            super().keyPressEvent(event)

    # ---- ve ----
    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._auto_fit:
            self._scale = self.fit_scale()
        else:
            self._scale = self._clamp(self._scale)
        self._clamp_offset()
        self._emit()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._auto_fit:
            self._scale = self.fit_scale()
        self._clamp_offset()
        self._emit()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#DDE3F4"))
        p.save()
        p.translate(self._off)
        p.scale(self._scale, self._scale)
        p.setClipRect(QRectF(0, 0, CANVAS_W, CANVAS_H))
        paint_schematic(p, self._key)
        p.restore()
        p.setPen(QPen(QColor("#080B33"), 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(self._off.x(), self._off.y(), CANVAS_W * self._scale, CANVAS_H * self._scale))
        p.end()


class _ZoomableSchematicPane(QWidget):
    """Tab xem 1 so do: thanh cong cu (thu nho, vua khung, phong to, % hien tai, xuat PNG) + khung ve."""

    def __init__(self, key: str, desc: str, parent=None):
        super().__init__(parent)
        self._key = key
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        top = QHBoxLayout()
        lbl = QLabel(desc)
        lbl.setWordWrap(True)
        lbl.setStyleSheet("font-weight: 700; color: #080B33;")
        top.addWidget(lbl, stretch=1)

        self.view = _SchematicCanvas(key, self)

        out_btn = QPushButton("Thu nhỏ -")
        out_btn.clicked.connect(lambda: self.view.zoom_by(1 / 1.25, animated=True))
        fit_btn = QPushButton("Vừa khung")
        fit_btn.clicked.connect(lambda: self.view.fit())
        in_btn = QPushButton("Phóng to +")
        in_btn.clicked.connect(lambda: self.view.zoom_by(1.25, animated=True))
        for b in (out_btn, fit_btn, in_btn):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            top.addWidget(b)

        self.pct_lbl = QLabel("100%")
        self.pct_lbl.setMinimumWidth(52)
        self.pct_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pct_lbl.setStyleSheet("font-weight: 700; color: #080B33;")
        top.addWidget(self.pct_lbl)

        export_btn = QPushButton("Xuất ảnh PNG")
        export_btn.setObjectName("SoftCobaltBtn")
        export_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        export_btn.clicked.connect(self._export_png)
        top.addWidget(export_btn)
        lay.addLayout(top)

        lay.addWidget(self.view, stretch=1)
        hint = QLabel("Lăn chuột để zoom quanh con trỏ · Kéo chuột để di chuyển · Nháy đúp để phóng to hoặc về vừa khung · Phím + / - / 0")
        hint.setStyleSheet("color: #5B6390; font-size: 12px;")
        lay.addWidget(hint)

        self.view.scale_changed.connect(self._on_scale_changed)

    def _on_scale_changed(self, scale: float, fit: bool) -> None:
        self.pct_lbl.setText(f"{int(round(scale * 100))}%")

    def _export_png(self) -> None:
        default_name = f"hermex-so-do-{self._key}.png"
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Lưu sơ đồ mạch PNG độ phân giải cao",
            default_name,
            "PNG Image (*.png);;Tất cả (*.*)",
        )
        if path:
            pm = render_schematic_pixmap(self._key, scale=2.0)
            pm.save(path, "PNG")


class CircuitDiagramsDialog(QDialog):
    """Hop thoai xem 4 so do mach vector PyQt6 va bang BOM ngay trong Hermex Studio."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Sơ đồ Mạch điện tử (R1 10Ω · MXD1230 · 2N2222) & Bảng BOM")
        screen = self.screen()
        avail = screen.availableGeometry() if screen is not None else None
        w = 1320 if avail is None else min(1320, avail.width() - 40)
        h = 840 if avail is None else min(840, avail.height() - 60)
        self.resize(max(900, w), max(620, h))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        tabs = QTabWidget()
        tabs.setObjectName("WorkspaceTabs")
        for key, title, desc in DIAGRAM_SPECS:
            tabs.addTab(_ZoomableSchematicPane(key, desc, self), title.replace("&", "&&"))

        bom_view = QTextBrowser()
        bom_view.setHtml(build_bom_html())
        tabs.addTab(bom_view, "Bảng BOM && Quy tắc hàn")
        lay.addWidget(tabs, stretch=1)

        foot = QHBoxLayout()
        foot.addStretch(1)
        close_btn = QPushButton("Đóng")
        close_btn.setObjectName("PrimaryBtn")
        close_btn.clicked.connect(self.accept)
        foot.addWidget(close_btn)
        lay.addLayout(foot)

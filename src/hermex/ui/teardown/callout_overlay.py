"""Lop phu nhan 3D-to-2D (leader lines) nhe cho QOpenGLWidget."""
import math
from typing import List, Optional, Tuple

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen
from PyQt6.QtWidgets import QWidget


def project_3d_to_2d(
    pt3: Tuple[float, float, float],
    mvp: Optional[np.ndarray],
    width: float,
    height: float,
) -> Optional[Tuple[float, float]]:
    """Chieu 1 diem 3D (x, y, z) qua ma tran MVP (row-major 4x4) sang toa do 2D widget."""
    if mvp is None or width <= 1.0 or height <= 1.0:
        return None
    v = np.array([float(pt3[0]), float(pt3[1]), float(pt3[2]), 1.0], dtype=np.float32)
    clip = mvp @ v
    w = float(clip[3])
    if w <= 1e-3:
        return None
    ndc_x = float(clip[0]) / w
    ndc_y = float(clip[1]) / w
    ndc_z = float(clip[2]) / w
    if ndc_z < -1.0 or ndc_z > 1.0:
        return None
    if ndc_x < -1.15 or ndc_x > 1.15 or ndc_y < -1.15 or ndc_y > 1.15:
        return None
    sx = (ndc_x * 0.5 + 0.5) * width
    sy = (0.5 - ndc_y * 0.5) * height
    return (sx, sy)


class CalloutOverlayWidget(QWidget):
    """Ve toi da 5 nhan vuong vuc co duong dan 3D-to-2D, khong chan chuot."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._items: List[dict] = []
        self._enabled: bool = True
        self._suppressed: bool = False
        self._tour_banner: str = ""
        self._step_hint: str = ""
        self._shortcut_hint: str = "Đúp chuột: Phóng vào cụm · Space: Tách/Lắp · R: Đặt lại"

    def set_enabled(self, on: bool) -> None:
        self._enabled = bool(on)
        self.update()

    def set_suppressed(self, on: bool) -> None:
        if self._suppressed != bool(on):
            self._suppressed = bool(on)
            self.update()

    def set_tour_banner(self, text: str) -> None:
        clean = str(text or "").replace("\u2014", "-").replace("\u2013", "-")
        if self._tour_banner != clean:
            self._tour_banner = clean
            self.update()

    def set_step_hint(self, text: str) -> None:
        clean = str(text or "").replace("\u2014", "-").replace("\u2013", "-")
        if self._step_hint != clean:
            self._step_hint = clean
            self.update()

    def set_items(self, items: List[dict]) -> None:
        self._items = list(items)[:5]
        self.update()

    def paintEvent(self, _ev):
        if not self._enabled and not self._tour_banner and not self._step_hint and not self._shortcut_hint:
            return
        w, h = float(self.width()), float(self.height())
        if w < 120.0 or h < 100.0:
            return

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)

        # Banner trang thai tu dong gioi thieu o goc tren giua
        if self._tour_banner:
            f_ban = QFont("JetBrains Mono", 9, QFont.Weight.Bold)
            p.setFont(f_ban)
            fm_b = QFontMetricsF(f_ban)
            tw = fm_b.horizontalAdvance(self._tour_banner) + 22.0
            rx = max(8.0, (w - tw) * 0.5)
            rect = QRectF(rx, 8.0, min(w - 16.0, tw), 24.0)
            p.fillRect(rect, QColor(8, 11, 51, 232))
            p.setPen(QPen(QColor("#FFD43B"), 1.5))
            p.drawRect(rect)
            p.setPen(QColor("#FFD43B"))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._tour_banner)

        # Thanh buoc thao lap o canh duoi (khi dang tach) hoac goi y phim tat nhe khi dung yen
        if self._step_hint:
            f_st = QFont("JetBrains Mono", 8, QFont.Weight.Bold)
            p.setFont(f_st)
            fm_st = QFontMetricsF(f_st)
            sw = min(w - 20.0, fm_st.horizontalAdvance(self._step_hint) + 20.0)
            srect = QRectF((w - sw) * 0.5, h - 32.0, sw, 24.0)
            p.fillRect(srect, QColor(8, 11, 51, 232))
            p.setPen(QPen(QColor("#00E5A8"), 1.5))
            p.drawRect(srect)
            p.setPen(QColor("#00E5A8"))
            p.drawText(srect, Qt.AlignmentFlag.AlignCenter, self._step_hint)
        elif self._shortcut_hint and not self._tour_banner:
            f_sc = QFont("JetBrains Mono", 8, QFont.Weight.Normal)
            p.setFont(f_sc)
            p.setPen(QColor(220, 226, 250, 175))
            p.drawText(QRectF(10.0, h - 22.0, w - 20.0, 18.0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._shortcut_hint)

        if not self._enabled or self._suppressed or not self._items:
            p.end()
            return

        f_title = QFont("JetBrains Mono", 8, QFont.Weight.Bold)
        f_sub = QFont("JetBrains Mono", 7, QFont.Weight.Normal)
        fm_t = QFontMetricsF(f_title)
        fm_s = QFontMetricsF(f_sub)

        # Sap xep theo truc Y de han che chong cheo nhan
        placed_boxes: List[QRectF] = []
        items_sorted = sorted(self._items, key=lambda d: float(d["y"]))

        for idx, it in enumerate(items_sorted):
            ax, ay = float(it["x"]), float(it["y"])
            if ax < 6.0 or ax > w - 6.0 or ay < 36.0 or ay > h - 6.0:
                continue
            title = str(it.get("title", "")).replace("\u2014", "-").replace("\u2013", "-")
            sub = str(it.get("sub", "")).replace("\u2014", "-").replace("\u2013", "-")
            accent = QColor(str(it.get("accent", "#FFD43B")))

            bw = max(92.0, min(175.0, max(fm_t.horizontalAdvance(title), fm_s.horizontalAdvance(sub)) + 16.0))
            bh = 34.0 if sub else 22.0

            # Dat nhan luon lech sang phia thoang de khong che diem 3D
            to_right = ax < w * 0.52
            lx = ax + 24.0 if to_right else ax - 24.0 - bw
            ly = ay - bh * 0.5 - (14.0 if idx % 2 == 0 else -14.0)
            lx = max(8.0, min(w - bw - 8.0, lx))
            ly = max(38.0, min(h - bh - 8.0, ly))
            box = QRectF(lx, ly, bw, bh)

            # Day nhan xuong/len neu trung box da ve
            for _ in range(5):
                hit = next((pb for pb in placed_boxes if box.intersects(pb.adjusted(-4, -4, 4, 4))), None)
                if hit is None:
                    break
                ny = hit.bottom() + 6.0
                if ny + bh > h - 8.0:
                    ny = max(38.0, hit.top() - bh - 6.0)
                box.moveTop(ny)
            placed_boxes.append(box)

            # Leader line vuong goc
            anchor = QPointF(ax, ay)
            edge_x = box.left() if to_right else box.right()
            edge_y = box.center().y()
            mid_x = ax + (edge_x - ax) * 0.45
            p.setPen(QPen(accent, 1.4))
            p.drawLine(anchor, QPointF(mid_x, edge_y))
            p.drawLine(QPointF(mid_x, edge_y), QPointF(edge_x, edge_y))

            # Cham moc 3D hinh vuong 5x5
            p.fillRect(QRectF(ax - 3.0, ay - 3.0, 6.0, 6.0), accent)
            p.setPen(QPen(QColor("#080B33"), 1.0))
            p.drawRect(QRectF(ax - 3.0, ay - 3.0, 6.0, 6.0))

            # The nhan vuong 0px
            p.fillRect(box, QColor(8, 11, 51, 224))
            p.setPen(QPen(accent, 1.4))
            p.drawRect(box)

            p.setFont(f_title)
            p.setPen(QColor("#FFFFFF"))
            if sub:
                p.drawText(QRectF(box.left() + 7.0, box.top() + 2.0, bw - 12.0, 16.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, title)
                p.setFont(f_sub)
                p.setPen(accent)
                p.drawText(QRectF(box.left() + 7.0, box.top() + 17.0, bw - 12.0, 14.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, sub)
            else:
                p.drawText(QRectF(box.left() + 7.0, box.top(), bw - 12.0, bh), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, title)

        p.end()

"""Sa ban quang hoc dong (Laser 650nm -> Alice -> Khe giua/Eve -> Bob -> Pheu LDR)."""
import math
from typing import Optional

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPen,
    QRadialGradient,
)
from PyQt6.QtWidgets import QSizePolicy, QWidget


class OpticalBenchWidget(QWidget):
    """Hien thi sinh dong duong truyen tia laser, 2 kinh phan cuc, khe Eve/vat can va LDR."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(188)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._alice_angle: Optional[int] = None
        self._bob_angle: Optional[int] = None
        self._channel_state: str = "IDLE"  # IDLE | GREEN | YELLOW | RED
        self._mean_l: Optional[float] = None
        self._channel_item: str = "clean"  # clean | plastic | obstacle | eve_22.5 | ...
        self._active_role: str = "Alice"

    def set_active_role(self, role: str):
        self._active_role = role
        self.update()

    def set_angle(self, role: str, angle: Optional[int]):
        if role == "Alice":
            self._alice_angle = angle
        else:
            self._bob_angle = angle
        self.update()

    def set_channel_state(self, state: str, mean_l: Optional[float] = None):
        self._channel_state = state or "IDLE"
        self._mean_l = mean_l
        self.update()

    def set_channel_item(self, item: str):
        self._channel_item = item or "clean"
        self.update()

    def reset(self):
        self._alice_angle = None
        self._bob_angle = None
        self._channel_state = "IDLE"
        self._mean_l = None
        self.update()

    def _draw_polarizer_wheel(
        self,
        p: QPainter,
        cx: float,
        cy: float,
        radius: float,
        angle: Optional[int],
        title: str,
        accent: QColor,
        highlight: bool,
    ):
        # Vong ngoai
        p.setPen(QPen(accent if highlight else QColor("#4C5BB8"), 2.4 if highlight else 1.6))
        p.setBrush(QColor(15, 23, 72, 225))
        p.drawEllipse(QPointF(cx, cy), radius, radius)

        # Vach chia goc 0/45/90/135
        p.setPen(QPen(QColor(148, 163, 224, 95), 1.0))
        for deg in (0, 45, 90, 135):
            rad = math.radians(deg)
            dx, dy = math.cos(rad), -math.sin(rad)
            p.drawLine(
                QPointF(cx + dx * (radius - 6), cy + dy * (radius - 6)),
                QPointF(cx + dx * radius, cy + dy * radius),
            )
            p.drawLine(
                QPointF(cx - dx * (radius - 6), cy - dy * (radius - 6)),
                QPointF(cx - dx * radius, cy - dy * radius),
            )

        # Truc phan cuc
        if angle is not None:
            rad = math.radians(angle)
            dx, dy = math.cos(rad), -math.sin(rad)
            px, py = -dy, dx
            # Vach soc phim phan cuc
            p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 75), 1.1))
            for off in (-14, -7, 7, 14):
                span = math.sqrt(max(4.0, (radius - 6) ** 2 - off ** 2))
                p.drawLine(
                    QPointF(cx + px * off - dx * span, cy + py * off - dy * span),
                    QPointF(cx + px * off + dx * span, cy + py * off + dy * span),
                )
            p.setPen(QPen(QColor("#F6C927"), 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(
                QPointF(cx - dx * (radius - 5), cy - dy * (radius - 5)),
                QPointF(cx + dx * (radius - 5), cy + dy * (radius - 5)),
            )
            lbl = f"{angle}°"
        else:
            p.setPen(QPen(QColor("#64748B"), 1.5, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(cx - radius + 8, cy), QPointF(cx + radius - 8, cy))
            lbl = "chờ"

        # Tieu de & goc
        p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
        p.setPen(QColor("#CBD5E1"))
        p.drawText(QRectF(cx - 50, cy - radius - 22, 100, 18), Qt.AlignmentFlag.AlignCenter, title)

        p.setFont(QFont("JetBrains Mono", 9, QFont.Weight.Bold))
        p.setPen(QColor("#F6C927") if angle is not None else QColor("#94A3B8"))
        p.drawText(QRectF(cx - 40, cy + radius + 5, 80, 18), Qt.AlignmentFlag.AlignCenter, lbl)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())

        # Nen buong toi quang hoc
        bg = QLinearGradient(0, 0, w, h)
        bg.setColorAt(0.0, QColor("#080D2B"))
        bg.setColorAt(1.0, QColor("#11194A"))
        p.setPen(QPen(QColor("#283692"), 1.2))
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 10, 10)

        # Luoi nhe
        p.setPen(QPen(QColor(148, 163, 255, 22), 1.0))
        step = 24
        x = step
        while x < w:
            p.drawLine(QPointF(x, 1), QPointF(x, h - 1))
            x += step
        y = step
        while y < h:
            p.drawLine(QPointF(1, y), QPointF(w - 1, y))
            y += step

        cy = h * 0.50
        x_laser = 48.0
        x_alice = w * 0.28
        x_mid = w * 0.50
        x_bob = w * 0.72
        x_ldr = w - 52.0
        rad = min(38.0, h * 0.24)

        # Thanh nhom 2040 mo phong phia duoi
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(148, 163, 184, 48))
        p.drawRoundedRect(QRectF(24, h - 18, w - 48, 7), 3, 3)

        # Xac dinh do sang tia sau khe giua
        blocked = (self._channel_state == "YELLOW") or (self._channel_item == "obstacle")
        eve_on = (self._channel_state == "RED") or self._channel_item.startswith("eve_")

        # Ve tia laser doan 1 (Laser -> Khe giua)
        beam_col = QColor("#FF3B5C")
        for width, alpha in ((10.0, 35), (5.0, 95), (2.2, 235)):
            p.setPen(QPen(QColor(beam_col.red(), beam_col.green(), beam_col.blue(), alpha), width))
            p.drawLine(QPointF(x_laser + 18, cy), QPointF(x_mid, cy))

        # Ve tia laser doan 2 (Khe giua -> LDR)
        if not blocked:
            att = 0.65 if eve_on else 1.0
            if self._mean_l is not None and self._channel_state != "IDLE":
                att = max(0.25, min(1.0, self._mean_l))
            col2 = QColor("#FB7185") if eve_on else QColor("#FF3B5C")
            for width, alpha in ((10.0, int(35 * att)), (5.0, int(90 * att)), (2.2, int(230 * att))):
                pen = QPen(QColor(col2.red(), col2.green(), col2.blue(), alpha), width)
                if eve_on:
                    pen.setStyle(Qt.PenStyle.DashLine)
                p.setPen(pen)
                p.drawLine(QPointF(x_mid, cy), QPointF(x_ldr - 16, cy))

        # Module Laser trai
        p.setPen(QPen(QColor("#F6C927"), 1.5))
        p.setBrush(QColor("#1E293B"))
        p.drawRoundedRect(QRectF(x_laser - 24, cy - 13, 42, 26), 5, 5)
        p.setBrush(QColor("#FF3B5C"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(x_laser + 16, cy), 4.2, 4.2)
        p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
        p.setPen(QColor("#F6C927"))
        p.drawText(QRectF(8, cy + 18, 86, 18), Qt.AlignmentFlag.AlignCenter, "LASER 650nm")

        # 2 Kinh phan cuc Alice & Bob
        self._draw_polarizer_wheel(
            p, x_alice, cy, rad, self._alice_angle, "ALICE (Phát)",
            QColor("#FB7185"), self._active_role == "Alice",
        )
        self._draw_polarizer_wheel(
            p, x_bob, cy, rad, self._bob_angle, "BOB (Thu)",
            QColor("#60A5FA"), self._active_role == "Bob",
        )

        # Khe giua (Hien thi vat can / kinh Eve / nhua trong / sach)
        slot_rect = QRectF(x_mid - 16, cy - 32, 32, 64)
        if blocked:
            p.setPen(QPen(QColor("#F59E0B"), 2.0))
            p.setBrush(QColor(245, 158, 11, 200))
            p.drawRoundedRect(slot_rect, 5, 5)
            slot_lbl = "VẬT CẢN"
            slot_col = QColor("#FDE68A")
        elif eve_on:
            p.setPen(QPen(QColor("#FF2E55"), 2.2))
            p.setBrush(QColor(225, 29, 72, 130))
            p.drawRoundedRect(slot_rect, 5, 5)
            eve_txt = self._channel_item.replace("eve_", "") + "°" if self._channel_item.startswith("eve_") else "EVE!"
            slot_lbl = f"EVE {eve_txt}"
            slot_col = QColor("#FDA4AF")
        elif self._channel_item == "plastic":
            p.setPen(QPen(QColor("#38BDF8"), 1.6))
            p.setBrush(QColor(56, 189, 248, 55))
            p.drawRoundedRect(slot_rect, 5, 5)
            slot_lbl = "NHỰA TRONG"
            slot_col = QColor("#BAE6FD")
        else:
            p.setPen(QPen(QColor(148, 163, 224, 90), 1.2, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(slot_rect, 5, 5)
            slot_lbl = "KHE GIỮA"
            slot_col = QColor("#94A3B8")

        p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
        p.setPen(slot_col)
        p.drawText(QRectF(x_mid - 48, cy + 36, 96, 18), Qt.AlignmentFlag.AlignCenter, slot_lbl)

        # Pheu den + LDR phai
        p.setPen(QPen(QColor("#38BDF8"), 1.6))
        p.setBrush(QColor("#1E293B"))
        p.drawRoundedRect(QRectF(x_ldr - 16, cy - 15, 36, 30), 6, 6)
        glow_col = QColor("#10B981") if self._channel_state == "GREEN" else (
            QColor("#F59E0B") if self._channel_state == "YELLOW" else (
                QColor("#FB7185") if self._channel_state == "RED" else QColor("#38BDF8")
            )
        )
        rg = QRadialGradient(QPointF(x_ldr - 8, cy), 12)
        rg.setColorAt(0.0, glow_col)
        rg.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(rg)
        p.drawEllipse(QPointF(x_ldr - 8, cy), 12, 12)
        p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
        p.setPen(QColor("#93C5FD"))
        p.drawText(QRectF(x_ldr - 38, cy + 18, 76, 18), Qt.AlignmentFlag.AlignCenter, "PHỄU LDR")
        p.end()

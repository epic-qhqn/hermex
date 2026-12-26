"""San khau minh hoa truc quan qua trinh Ma hoa AES-256-GCM (3 chang + anh nhieu tuyet byte that + Pixel Eve)."""
import os
import random
import time
from typing import Optional

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from .pixel_sprites import get_sprite


def ciphertext_to_noise_pixmap(raw_bytes: bytes, w: int = 128, h: int = 72) -> QPixmap:
    """Bien chuoi byte ban ma AES-256-GCM that thanh anh nhieu tuyet pixel (TV mat song)."""
    if not raw_bytes:
        raw_bytes = os.urandom(w * h)
    arr = np.frombuffer(raw_bytes, dtype=np.uint8)
    need = w * h * 3
    if arr.size < need:
        reps = (need // max(1, arr.size)) + 1
        arr = np.tile(arr, reps)
    rgb = arr[:need].reshape(h, w, 3).copy()
    # Tang tuong phan kieu nhieu pixel cyber-navy
    img = QImage(rgb.data, w, h, w * 3, QImage.Format.Format_RGB888).copy()
    return QPixmap.fromImage(img)


class _AesStageCanvas(QWidget):
    """Ve hoat canh 3 chang bien hinh AES: Ban goc -> Khoa BB84 & Ban ma / Nhieu tuyet -> Giai ma + Pixel Eve."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(132)
        self.setMaximumHeight(148)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self._mode: str = "idle"      # idle | plain | secure | file | keygen | blocked
        self._plain_text: str = ""
        self._cipher_hex: str = ""
        self._key_fp: str = ""
        self._key_bits_preview: str = ""
        self._keygen_text: str = ""
        self._keygen_frac: float = 0.0
        self._blocked_status: str = "RED"
        self._blocked_reason: str = ""
        self._orig_pix: Optional[QPixmap] = None
        self._noise_pix: Optional[QPixmap] = None
        self._phase: float = 0.0      # 0..1 hoat anh bay qua 3 chang
        self._anim_t: float = 0.0
        self._idle_repaint_acc: float = 0.0
        self._last_t: float = time.perf_counter()
        self._eve_msg: str = "Chờ tín hiệu đi qua Wi-Fi..."

        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._step)

    def set_fps_mode(self, low_power: bool):
        self._timer.setInterval(33 if low_power else 16)

    def showEvent(self, ev):
        super().showEvent(ev)
        self._last_t = time.perf_counter()
        if not self._timer.isActive():
            self._timer.start()

    def hideEvent(self, ev):
        self._timer.stop()
        super().hideEvent(ev)

    def set_key_info(self, active: bool, fp: str, bits_preview: str = ""):
        self._key_fp = fp if active else ""
        self._key_bits_preview = bits_preview if active else ""
        self.update()

    def show_text_transfer(self, text: str, secure: bool, wire_preview: str, key_fp: str = ""):
        self._mode = "secure" if secure else "plain"
        self._plain_text = text[:42]
        clean_wire = wire_preview.split(": ", 1)[1].strip().upper() if (secure and ": " in wire_preview) else wire_preview
        self._cipher_hex = clean_wire[:48]
        self._orig_pix = None
        if secure:
            self._noise_pix = ciphertext_to_noise_pixmap(clean_wire.encode("utf-8", "replace"), 96, 48)
            self._key_fp = key_fp or self._key_fp
            self._eve_msg = "Toàn mã rối AES-256, chịu thua!"
        else:
            self._noise_pix = None
            self._eve_msg = f"Đọc trộm được ngay: \"{text[:24]}\""
        self._phase = 0.0
        self.update()

    def show_file_transfer(self, filename: str, img_path: str, cipher_preview: str, key_fp: str = ""):
        self._mode = "file"
        self._plain_text = filename[:32]
        self._cipher_hex = cipher_preview[:48]
        self._key_fp = key_fp or self._key_fp
        self._orig_pix = None
        if img_path and os.path.isfile(img_path):
            pm = QPixmap(img_path)
            if not pm.isNull():
                self._orig_pix = pm.scaled(76, 36, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation)
        self._noise_pix = ciphertext_to_noise_pixmap((cipher_preview + filename).encode("utf-8", "replace"), 76, 36)
        self._eve_msg = "Chỉ thấy ảnh nhiễu tuyết pixel!"
        self._phase = 0.0
        self.update()

    def show_keygen_progress(self, step_text: str, frac: float):
        self._mode = "keygen"
        self._keygen_text = str(step_text or "Đang bắn tia tạo khóa BB84...")
        self._keygen_frac = max(0.0, min(1.0, float(frac)))
        self._eve_msg = "Đang rình xem tia sáng tạo khóa..."
        self._phase = 0.0
        self.update()

    def show_blocked_send(self, status: str, reason: str):
        self._mode = "blocked"
        self._blocked_status = str(status or "RED").upper()
        self._blocked_reason = str(reason or "Kênh không an toàn, đã giữ tin nhắn lại.")
        self._eve_msg = (
            "Bị phát hiện! Tin nhắn đã bị giữ lại!"
            if self._blocked_status == "RED"
            else "Tia bị che, chưa gửi tin!"
        )
        self._phase = 1.0
        self.update()

    def _step(self):
        now = time.perf_counter()
        dt = min(0.05, max(0.005, now - self._last_t))
        self._last_t = now
        self._anim_t += dt
        if self._phase < 1.0:
            self._phase = min(1.0, self._phase + 0.95 * dt)
            self._idle_repaint_acc = 0.0
            self.update()
        else:
            self._idle_repaint_acc += dt
            if self._idle_repaint_acc >= 0.4:
                self._idle_repaint_acc = 0.0
                self.update()

    def _scrambled_display(self) -> str:
        if self._phase >= 0.85:
            return self._cipher_hex[:28] + ("..." if len(self._cipher_hex) > 28 else "")
        alphabet = "0123456789ABCDEF"
        return "".join(random.choice(alphabet) for _ in range(24))

    def paintEvent(self, _ev):
        if self.width() < 100 or self.height() < 80:
            return
        p = QPainter(self)
        w, h = float(self.width()), float(self.height())

        # Nen toi sac net khong bo goc
        p.fillRect(self.rect(), QColor("#070B2A"))
        p.setPen(QPen(QColor("#2E3BA8"), 2.0))
        p.drawRect(QRectF(1.0, 1.0, w - 2.0, h - 2.0))

        # Che do dac biet: dang tao khoa BB84 tuc thi hoac chan gui khi co Eve / vat can
        if self._mode in ("keygen", "blocked"):
            eve_y = int(h - 34)
            box_r = QRectF(14.0, 10.0, w - 28.0, h - 50.0)
            if self._mode == "keygen":
                p.fillRect(box_r, QColor("#0E154A"))
                p.setPen(QPen(QColor("#00E5A8"), 2.0))
                p.drawRect(box_r)
                p.setFont(QFont("JetBrains Mono", 9, QFont.Weight.ExtraBold))
                p.setPen(QColor("#FFD43B"))
                p.drawText(
                    QRectF(box_r.x() + 10, box_r.y() + 6, box_r.width() - 20, 20),
                    Qt.AlignmentFlag.AlignCenter,
                    "BẮN TIA LƯỢNG TỬ  ->  SÀNG LỌC  ->  TẠO KHÓA AES-256",
                )
                p.setFont(QFont("Be Vietnam Pro", 9, QFont.Weight.Bold))
                p.setPen(QColor("#FFFFFF"))
                p.drawText(
                    QRectF(box_r.x() + 12, box_r.y() + 28, box_r.width() - 24, 20),
                    Qt.AlignmentFlag.AlignCenter,
                    self._keygen_text,
                )
                bar_r = QRectF(box_r.x() + 24, box_r.bottom() - 24, box_r.width() - 48, 14)
                p.fillRect(bar_r, QColor("#050820"))
                p.fillRect(
                    QRectF(bar_r.x(), bar_r.y(), bar_r.width() * self._keygen_frac, bar_r.height()),
                    QColor("#00E5A8"),
                )
                p.setPen(QPen(QColor("#FFD43B"), 1.5))
                p.drawRect(bar_r)
                eve_frame = "eve_0" if int(self._anim_t * 2.5) % 2 == 0 else "eve_1"
                eve_col = QColor("#9AA6E0")
            else:
                is_red = (self._blocked_status == "RED")
                accent = "#FF2E55" if is_red else "#FFD43B"
                bg_b = "#2A0A1B" if is_red else "#2A2107"
                p.fillRect(box_r, QColor(bg_b))
                p.setPen(QPen(QColor(accent), 2.5))
                p.drawRect(box_r)
                spr_name = "alarm" if is_red else "brick"
                p.drawPixmap(int(box_r.x() + 16), int(box_r.y() + (box_r.height() - 32) * 0.5), get_sprite(spr_name, scale=2))
                p.setFont(QFont("Be Vietnam Pro", 11, QFont.Weight.ExtraBold))
                p.setPen(QColor(accent))
                title_b = (
                    "ĐÃ CHẶN GỬI TIN - PHÁT HIỆN EVE!"
                    if is_red
                    else "CHƯA GỬI TIN - TIA BỊ CHE NGANG!"
                )
                p.drawText(
                    QRectF(box_r.x() + 58, box_r.y() + 8, box_r.width() - 72, 26),
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                    title_b,
                )
                p.setFont(QFont("Be Vietnam Pro", 9, QFont.Weight.Bold))
                p.setPen(QColor("#FFFFFF"))
                p.drawText(
                    QRectF(box_r.x() + 58, box_r.y() + 34, box_r.width() - 72, box_r.height() - 40),
                    Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
                    self._blocked_reason,
                )
                eve_frame = "eve_busted" if is_red else "eve_0"
                eve_col = QColor(accent)
            p.drawPixmap(int(18), eve_y, get_sprite(eve_frame, scale=2))
            p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
            p.setPen(eve_col)
            p.drawText(
                QRectF(56.0, eve_y + 2.0, w - 68.0, 28.0),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                f"Eve trên Wi-Fi: {self._eve_msg}",
            )
            p.end()
            return

        # 3 o chang: Trai (Ban goc) -> Giua (Ma hoa AES tren Wi-Fi) -> Phai (Giai ma)
        pad = 10.0
        gap = 28.0
        box_w = (w - pad * 2 - gap * 2) / 3.0
        box_h = h - 48.0
        y0 = 10.0

        x1 = pad
        x2 = x1 + box_w + gap
        x3 = x2 + box_w + gap

        # Mui ten can giua chinh xac trong gap + hat du lieu chay doc truc mui ten
        p.setPen(QPen(QColor("#FFD43B"), 2.2))
        my = y0 + box_h * 0.5
        for idx_a, ax in enumerate((x1 + box_w + 5.0, x2 + box_w + 5.0)):
            ax_end = ax + gap - 10.0
            p.drawLine(QPointF(ax, my), QPointF(ax_end, my))
            p.drawLine(QPointF(ax_end - 5.0, my - 5.0), QPointF(ax_end, my))
            p.drawLine(QPointF(ax_end - 5.0, my + 5.0), QPointF(ax_end, my))
            if self._mode != "idle" and self._phase < 1.0:
                u = max(0.0, min(1.0, (self._phase * 2.0) - idx_a))
                if 0.0 < u < 1.0:
                    px = ax + (ax_end - ax) * u
                    p.fillRect(QRectF(px - 3.0, my - 3.0, 6.0, 6.0), QColor("#00E5A8" if self._mode != "plain" else "#FF2E55"))

        # Ve 3 the
        titles = [
            (x1, "1. DỮ LIỆU GỐC", "#FFFFFF", "#080B33", "#FFD43B"),
            (x2, "2. MÃ HÓA AES" if self._mode != "plain" else "2. LỘ NGUYÊN VĂN", "#0E154A", "#FFD43B", "#FF2E55" if self._mode == "plain" else "#00E5A8"),
            (x3, "3. BÊN NHẬN MỞ KHÓA", "#FFFFFF", "#080B33", "#3B82F6"),
        ]
        for bx, title, bg_c, fg_c, bar_c in titles:
            p.fillRect(QRectF(bx, y0, box_w, box_h), QColor(bg_c))
            p.setPen(QPen(QColor("#080B33" if bg_c == "#FFFFFF" else bar_c), 2.0))
            p.drawRect(QRectF(bx, y0, box_w, box_h))
            p.fillRect(QRectF(bx, y0, box_w, 20.0), QColor("#080B33"))
            p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
            p.setPen(QColor(bar_c))
            p.drawText(QRectF(bx + 6.0, y0, box_w - 12.0, 20.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, title)

        # Noi dung o 1 (Goc)
        c1 = QRectF(x1 + 8.0, y0 + 24.0, box_w - 16.0, box_h - 28.0)
        if self._mode == "idle":
            p.drawPixmap(int(x1 + box_w * 0.5 - 16), int(y0 + 30), get_sprite("scroll", scale=2))
            p.setPen(QColor("#475569"))
            p.setFont(QFont("Be Vietnam Pro", 8))
            p.drawText(QRectF(c1.x(), y0 + 66, c1.width(), 24), Qt.AlignmentFlag.AlignCenter, "Gửi 1 tin hoặc ảnh để xem")
        elif self._orig_pix is not None:
            px = int(x1 + (box_w - self._orig_pix.width()) * 0.5)
            p.drawPixmap(px, int(y0 + 23), self._orig_pix)
            p.setPen(QColor("#080B33"))
            p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
            p.drawText(QRectF(c1.x(), y0 + box_h - 19, c1.width(), 17), Qt.AlignmentFlag.AlignCenter, self._plain_text)
        else:
            p.setPen(QColor("#080B33"))
            p.setFont(QFont("Be Vietnam Pro", 9, QFont.Weight.Bold))
            p.drawText(c1, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, f"\"{self._plain_text}\"")

        # Noi dung o 2 (Tren Wi-Fi: Ban ro hoac Ma AES + Nhieu tuyet)
        c2 = QRectF(x2 + 8.0, y0 + 24.0, box_w - 16.0, box_h - 28.0)
        if self._mode == "idle":
            p.drawPixmap(int(x2 + box_w * 0.5 - 16), int(y0 + 30), get_sprite("padlock", scale=2))
            p.setPen(QColor("#9AA6E0"))
            p.setFont(QFont("Be Vietnam Pro", 8))
            txt = f"Khóa #{self._key_fp} sẵn sàng" if self._key_fp else "Chưa có khóa"
            p.drawText(QRectF(c2.x(), y0 + 66, c2.width(), 24), Qt.AlignmentFlag.AlignCenter, txt)
        elif self._mode == "plain":
            p.setPen(QColor("#FF6B86"))
            p.setFont(QFont("JetBrains Mono", 9, QFont.Weight.Bold))
            p.drawText(c2, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, f"LỘ NGUYÊN VĂN:\n\"{self._plain_text}\"")
        elif self._mode == "file" and self._noise_pix is not None:
            px = int(x2 + (box_w - self._noise_pix.width()) * 0.5)
            p.drawPixmap(px, int(y0 + 23), self._noise_pix)
            p.setPen(QColor("#00E5A8"))
            p.setFont(QFont("JetBrains Mono", 7, QFont.Weight.Bold))
            p.drawText(QRectF(c2.x(), y0 + box_h - 19, c2.width(), 17), Qt.AlignmentFlag.AlignCenter, f"NHIỄU AES #{self._key_fp}")
        else:
            # Ma hoa text AES: hien nhiễu tuyet nho + ma hex xao dong
            if self._noise_pix is not None:
                p.setOpacity(0.28)
                p.drawPixmap(int(x2 + 6), int(y0 + 24), int(box_w - 12), int(box_h - 30), self._noise_pix)
                p.setOpacity(1.0)
            p.setPen(QColor("#00E5A8"))
            p.setFont(QFont("JetBrains Mono", 8, QFont.Weight.Bold))
            p.drawText(c2, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, f"AES-256 #{self._key_fp}\n{self._scrambled_display()}")

        # Noi dung o 3 (Giai ma)
        c3 = QRectF(x3 + 8.0, y0 + 24.0, box_w - 16.0, box_h - 28.0)
        if self._mode == "idle":
            p.drawPixmap(int(x3 + box_w * 0.5 - 16), int(y0 + 30), get_sprite("shield", scale=2))
            p.setPen(QColor("#475569"))
            p.setFont(QFont("Be Vietnam Pro", 8))
            p.drawText(QRectF(c3.x(), y0 + 66, c3.width(), 24), Qt.AlignmentFlag.AlignCenter, "Mở khóa bằng tia sáng")
        elif self._orig_pix is not None:
            px = int(x3 + (box_w - self._orig_pix.width()) * 0.5)
            py = int(y0 + 23)
            pw, ph = self._orig_pix.width(), self._orig_pix.height()
            # Hieu ung quet lat tu anh nhieu tuyet -> anh goc (Reveal Wipe)
            reveal = max(0.0, min(1.0, (self._phase - 0.35) / 0.55))
            if self._noise_pix is not None and reveal < 1.0:
                p.drawPixmap(px, py, pw, ph, self._noise_pix)
            if reveal > 0.02:
                rw = max(1, int(pw * reveal))
                p.drawPixmap(px, py, self._orig_pix, 0, 0, rw, ph)
                if reveal < 0.99:
                    p.fillRect(QRectF(px + rw, py, 2.0, ph), QColor("#00E5A8"))
            p.setPen(QColor("#065F46"))
            p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
            p.drawText(QRectF(c3.x(), y0 + box_h - 19, c3.width(), 17), Qt.AlignmentFlag.AlignCenter, "Khớp toàn vẹn" if reveal >= 0.99 else "Đang giải mã...")
        elif self._phase < 0.72:
            p.setPen(QColor("#1F2FBF"))
            p.setFont(QFont("JetBrains Mono", 8, QFont.Weight.Bold))
            p.drawText(c3, Qt.AlignmentFlag.AlignCenter, "Đang giải mã...")
        else:
            p.setPen(QColor("#065F46" if self._mode != "plain" else "#B00E37"))
            p.setFont(QFont("Be Vietnam Pro", 9, QFont.Weight.Bold))
            p.drawText(c3, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, f"\"{self._plain_text}\"")

        # Hang day: Nhan vat Pixel Eve dung rinh duoi duong truyen Wi-Fi
        eve_y = int(h - 36)
        eve_frame = "eve_busted" if (self._mode in ("secure", "file") and self._phase > 0.5) else (
            "eve_0" if int(self._anim_t * 2.5) % 2 == 0 else "eve_1"
        )
        eve_x = int(x2 + 6)
        p.drawPixmap(eve_x, eve_y, get_sprite(eve_frame, scale=2))
        p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
        p.setPen(QColor("#FF6B86") if self._mode == "plain" else QColor("#00E5A8" if self._mode in ("secure", "file") else "#9AA6E0"))
        p.drawText(QRectF(eve_x + 38.0, eve_y + 2.0, w - eve_x - 48.0, 28.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, f"Eve trên Wi-Fi: {self._eve_msg}")
        p.end()


class AesVisualizerWidget(QFrame):
    """Khung boc San khau minh hoa AES-256-GCM dat ngay phia tren khung Nhan tin."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("HeroChamber")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(0)
        self.canvas = _AesStageCanvas()
        lay.addWidget(self.canvas)

    def set_fps_mode(self, low_power: bool):
        self.canvas.set_fps_mode(low_power)

    def show_keygen_progress(self, step_text: str, frac: float):
        self.canvas.show_keygen_progress(step_text, frac)

    def show_blocked_send(self, status: str, reason: str):
        self.canvas.show_blocked_send(status, reason)

"""Game Pixel Art 16-bit (3 che do doc lap): Nguoi gac tia · Doi vai lam Eve · Choi tren mach ESP32 that."""
from dataclasses import dataclass
import math
import random
import time
from typing import List, Optional

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.hardware import LiveLdrMonitorWorker
from ..core.protocol_session import HermexSessionController
from ..core.sound_fx import SFX
from .pixel_sprites import get_icon, get_sprite
from .quantum_cards import GAME_QUANTUM_SECRETS


@dataclass
class _PixelSpark:
    x: float
    y: float
    vx: float
    vy: float
    color: str
    life: float = 1.0


@dataclass
class _PixelPhoton:
    x_norm: float
    speed: float
    basis: str      # "+" | "x"
    angle: int
    split: bool = False
    bonus: bool = False
    y_off: float = 0.0
    vy: float = 0.0
    alpha: float = 1.0
    judged: bool = False


@dataclass
class _PopText:
    x_norm: float
    y_off: float
    text: str
    color: str
    life: float = 1.0


@dataclass(frozen=True)
class _DefenderStage:
    num: int
    name: str
    item: str           # clean | obstacle | eve_45 | eve_22.5
    verdict: str        # GREEN | YELLOW | RED
    target_bits: int
    speed: float
    qber: float
    bright: int
    tip: str
    lab_tab: int


STAGES: List[_DefenderStage] = [
    _DefenderStage(1, "Đường sạch", "clean", "GREEN", 6, 0.36, 2.5, 95,
                   GAME_QUANTUM_SECRETS["clean"], 1),
    _DefenderStage(2, "Vật cản", "obstacle", "YELLOW", 5, 0.39, 0.0, 14,
                   GAME_QUANTUM_SECRETS["obstacle"], 2),
    _DefenderStage(3, "Eve 45°", "eve_45", "RED", 8, 0.43, 27.0, 50,
                   GAME_QUANTUM_SECRETS["eve_45"], 2),
    _DefenderStage(4, "Bẫy 22,5°", "eve_22.5", "RED", 8, 0.46, 10.8, 71,
                   GAME_QUANTUM_SECRETS["eve_22.5"], 2),
]


class PixelArenaCanvas(QWidget):
    """San khau Pixel Art 16-bit toi uu may yeu: cache nen QPixmap + dt thuc + 2 man hinh tuong + Combo."""

    photon_reached_bob = pyqtSignal(str, int, bool)  # basis, angle, is_bonus

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(380, 210)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self.mode: str = "defender"     # defender | spy | hw_target
        self.paused: bool = True
        self.bob_basis: str = "+"       # "+" (0) | "x" (45)
        self.alice_angle: int = 0
        self.slot_item: str = "clean"   # clean | obstacle | eve_45 | eve_22.5
        self.eve_x: float = 0.50
        self.eve_angle: float = 22.5
        self.eve_busted: bool = False
        self.eve_active: bool = False
        self.alarm_on: bool = False
        self.speech_left: str = ""
        self.speech_right: str = ""
        self.speech_mid: str = ""

        # Trang thai man hinh tuong (Combo, tien do khoa, sang L)
        self.combo_count: int = 0
        self.bits_done: int = 0
        self.bits_target: int = 6
        self.stage_label: str = "MÀN 1"

        # Che do H2 (Xoay kinh bat vung sang)
        self.hw_bright_pct: float = 50.0
        self.hw_target_min: float = 42.0
        self.hw_target_max: float = 58.0
        self.hw_hold_ratio: float = 0.0

        self._tick_n: int = 0
        self._wave_phase: float = 0.0
        self._last_t: float = time.perf_counter()
        self._bg_cache: Optional[QPixmap] = None
        self._photons: List[_PixelPhoton] = []
        self._pops: List[_PopText] = []
        self._sparks: List[_PixelSpark] = []
        self._bob_jump_y: float = 0.0
        self._eve_jump_y: float = 0.0
        self._shake: float = 0.0
        self._flash_col: Optional[QColor] = None
        self._flash_a: float = 0.0

        self._timer = QTimer(self)
        self._timer.setInterval(33)  # 30 FPS tiet kiem CPU, muot theo dt thuc
        self._timer.timeout.connect(self._step)

    def set_fps_mode(self, low_power: bool):
        self._timer.setInterval(33 if low_power else 16)

    def resizeEvent(self, ev):
        self._bg_cache = None
        super().resizeEvent(ev)

    def showEvent(self, ev):
        super().showEvent(ev)
        self._last_t = time.perf_counter()
        if not self._timer.isActive():
            self._timer.start()

    def hideEvent(self, ev):
        self._timer.stop()
        super().hideEvent(ev)

    def burst(self, x_norm: float, color: str, count: int = 8):
        """Bung hat vuong pixel nhe (gioi han cung <= 28 hat chong lag)."""
        for _ in range(count):
            ang = random.uniform(0.0, 2.0 * math.pi)
            spd = random.uniform(35.0, 115.0)
            self._sparks.append(
                _PixelSpark(x=x_norm, y=0.0, vx=math.cos(ang) * spd, vy=math.sin(ang) * spd - 20.0, color=color, life=1.0)
            )
        if len(self._sparks) > 28:
            self._sparks = self._sparks[-28:]
        self.update()

    def jump_bob(self):
        self._bob_jump_y = -12.0

    def jump_eve(self):
        self._eve_jump_y = -14.0

    def spawn_photon(self, basis: str, angle: int, speed: float = 0.40, bonus: bool = False):
        self.alice_angle = angle
        # Xuat phat dung mep phai kinh Alice (x_norm=0.28) de khong de len kinh
        self._photons.append(_PixelPhoton(x_norm=0.28, speed=speed, basis=basis, angle=angle, bonus=bonus))
        self.update()

    def clear_fx(self):
        self._photons.clear()
        self._pops.clear()
        self._sparks.clear()
        self._bob_jump_y = 0.0
        self._eve_jump_y = 0.0
        self._shake = 0.0
        self._flash_a = 0.0
        self.update()

    def pop(self, x_norm: float, text: str, color: str, shake: float = 0.0, flash: bool = False):
        self._pops.append(_PopText(x_norm=x_norm, y_off=-34.0, text=text, color=color, life=1.0))
        if shake > 0:
            self._shake = max(self._shake, shake)
        if flash:
            self._flash_col = QColor(color)
            self._flash_a = 0.36
        self.update()

    def _step(self):
        now = time.perf_counter()
        dt = min(0.05, max(0.005, now - self._last_t))
        self._last_t = now
        self._tick_n = (self._tick_n + 1) % 600
        self._wave_phase = (self._wave_phase + 2.4 * dt) % (2.0 * math.pi)
        dirty = (self._tick_n % 3 == 0)

        if self.mode == "defender" and not self.paused and self._photons:
            alive: List[_PixelPhoton] = []
            extras: List[_PixelPhoton] = []
            for ph in self._photons:
                ph.x_norm += ph.speed * dt
                ph.y_off += ph.vy * dt
                if ph.split:
                    ph.alpha = max(0.0, ph.alpha - 1.5 * dt)
                    if ph.alpha > 0.05:
                        alive.append(ph)
                    continue
                if self.slot_item == "obstacle" and ph.x_norm >= 0.48 and not ph.judged:
                    ph.judged = True
                    self.pop(0.50, "BỊ CHE!", "#FFD43B", shake=2.5)
                    continue
                if ph.x_norm >= 0.74 and not ph.judged:
                    ph.judged = True
                    matched = (ph.basis == self.bob_basis)
                    self.photon_reached_bob.emit(ph.basis, ph.angle, ph.bonus)
                    if not matched:
                        for vy in (-62.0, 62.0):
                            extras.append(_PixelPhoton(0.74, 0.16, ph.basis, ph.angle, split=True, vy=vy, alpha=0.92))
                    continue  # Tieu bien gon tai tam kinh Bob, khong xuyen qua nguoi Bob!
                if ph.x_norm < 0.76:
                    alive.append(ph)
            self._photons = alive + extras
            dirty = True

        if self._pops:
            kept = []
            for pp in self._pops:
                pp.life -= 1.2 * dt
                pp.y_off -= 22.0 * dt
                if pp.life > 0:
                    kept.append(pp)
            self._pops = kept
            dirty = True

        if self._shake > 0.15:
            self._shake *= math.pow(0.02, dt)
            dirty = True
        else:
            self._shake = 0.0

        if self._flash_a > 0.01:
            self._flash_a = max(0.0, self._flash_a - 1.3 * dt)
            dirty = True

        if self._sparks:
            kept_s = []
            w_ref = max(200.0, float(self.width()))
            for sp in self._sparks:
                sp.x += (sp.vx * dt) / w_ref
                sp.y += sp.vy * dt
                sp.vy += 210.0 * dt
                sp.life -= 2.1 * dt
                if sp.life > 0.05:
                    kept_s.append(sp)
            self._sparks = kept_s
            dirty = True

        if abs(self._bob_jump_y) > 0.3:
            self._bob_jump_y *= math.pow(0.002, dt)
            dirty = True
        else:
            self._bob_jump_y = 0.0

        if abs(self._eve_jump_y) > 0.3:
            self._eve_jump_y *= math.pow(0.002, dt)
            dirty = True
        else:
            self._eve_jump_y = 0.0

        if dirty:
            self.update()

    def _draw_speech(self, p: QPainter, cx: float, y: float, text: str, border_hex: str = "#FFD43B"):
        if not text:
            return
        p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
        fm = p.fontMetrics()
        tw = min(210, fm.horizontalAdvance(text) + 18)
        rect = QRectF(max(8.0, min(self.width() - tw - 8.0, cx - tw * 0.5)), y, tw, 24.0)
        p.fillRect(rect, QColor("#FFFFFF"))
        p.setPen(QPen(QColor(border_hex), 2.0))
        p.drawRect(rect)
        p.setPen(QColor("#080B33"))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_pixel_dial(self, p: QPainter, cx: float, cy: float, angle: float, col: str, label: str):
        r = 22.0
        p.fillRect(QRectF(cx - r, cy - r, r * 2, r * 2), QColor("#0E154A"))
        p.setPen(QPen(QColor(col), 2.5))
        p.drawRect(QRectF(cx - r, cy - r, r * 2, r * 2))
        rad = math.radians(angle)
        dx, dy = math.sin(rad) * 15.0, -math.cos(rad) * 15.0
        p.setPen(QPen(QColor("#FFD43B"), 3.5))
        p.drawLine(QPointF(cx - dx, cy - dy), QPointF(cx + dx, cy + dy))
        p.setFont(QFont("JetBrains Mono", 8, QFont.Weight.Bold))
        p.setPen(QColor(col))
        p.drawText(QRectF(cx - 42, cy + r + 4, 84, 16), Qt.AlignmentFlag.AlignCenter, label)

    def _ensure_bg_cache(self) -> QPixmap:
        if self._bg_cache is not None and self._bg_cache.size() == self.size():
            return self._bg_cache
        pm = QPixmap(self.size())
        p = QPainter(pm)
        w, h = float(self.width()), float(self.height())
        floor_y = int(h * 0.72)

        # Tuong & san phong thi nghiem Pixel Lab
        p.fillRect(QRectF(0, 0, w, floor_y), QColor("#080D2E"))
        p.fillRect(QRectF(0, floor_y, w, h - floor_y), QColor("#121A52"))

        # Dam tran & den phong thi nghiem (dat o giua de khong cham bong thoai Alice/Bob)
        p.fillRect(QRectF(0, 0, w, 10), QColor("#141E61"))
        for lx in (0.36, 0.50, 0.64):
            p.fillRect(QRectF(w * lx - 24, 8, 48, 4), QColor("#38BDF8"))

        # Luoi gach tuong
        p.setPen(QPen(QColor("#172268"), 1.0))
        for gx in range(0, int(w), 24):
            p.drawLine(gx, 10, gx, floor_y)
        for gy in range(24, floor_y, 24):
            p.drawLine(0, gy, int(w), gy)

        # Gach san kim loai
        p.setPen(QPen(QColor("#2B3B9E"), 2.0))
        p.drawLine(0, floor_y, int(w), floor_y)
        for gx in range(0, int(w), 32):
            p.drawLine(gx, floor_y, gx, int(h))

        # Vien khung ngoai sac net
        p.setPen(QPen(QColor("#2E3BA8"), 2.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(1, 1, w - 2, h - 2))
        p.end()
        self._bg_cache = pm
        return pm

    def _draw_wall_monitors(self, p: QPainter, w: float, floor_y: int):
        """2 man hinh tuong phong thi nghiem lap khoang trong phia tren (song phan cuc + Combo/Sang L)."""
        if floor_y < 145 or w < 460:
            return
        mon_h = min(74.0, max(50.0, floor_y * 0.30))
        mon_w = min(215.0, max(145.0, w * 0.25))
        mon_y = 46.0

        # Man hinh TRAI: Song phan cuc live
        lx = w * 0.27 - mon_w * 0.5
        p.fillRect(QRectF(lx, mon_y, mon_w, mon_h), QColor("#050922"))
        p.setPen(QPen(QColor("#2E3BA8"), 2.0))
        p.drawRect(QRectF(lx, mon_y, mon_w, mon_h))
        p.fillRect(QRectF(lx, mon_y, mon_w, 16), QColor("#121B5A"))
        p.setFont(QFont("JetBrains Mono", 7, QFont.Weight.Bold))
        p.setPen(QColor("#38BDF8"))
        b_txt = "CHÉO ×" if (self.alice_angle % 180) in (45, 135) else "THẲNG +"
        p.drawText(QRectF(lx + 6, mon_y, mon_w - 12, 16), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, f"SÓNG PHÂN CỰC · {self.alice_angle}° ({b_txt})")

        wave_y = mon_y + 16 + (mon_h - 20) * 0.5
        amp = (mon_h - 28) * (0.44 if (self.alice_angle % 180) in (45, 135) else 0.32)
        wp = QPainterPath()
        for i in range(29):
            u = i / 28.0
            wx = lx + 8 + (mon_w - 16) * u
            wy = wave_y + math.sin(u * 3.5 * math.pi - self._wave_phase) * amp
            wp.moveTo(wx, wy) if i == 0 else wp.lineTo(wx, wy)
        p.setPen(QPen(QColor("#FFD43B" if (self.alice_angle % 180) in (45, 135) else "#00E5A8"), 2.0))
        p.drawPath(wp)

        # Man hinh PHAI: Combo Streak + Do sang L / Tien do Khoa
        rx = w * 0.73 - mon_w * 0.5
        p.fillRect(QRectF(rx, mon_y, mon_w, mon_h), QColor("#050922"))
        p.setPen(QPen(QColor("#FFD43B" if self.combo_count >= 3 else "#2E3BA8"), 2.0))
        p.drawRect(QRectF(rx, mon_y, mon_w, mon_h))
        p.fillRect(QRectF(rx, mon_y, mon_w, 16), QColor("#121B5A"))
        p.setFont(QFont("JetBrains Mono", 7, QFont.Weight.Bold))
        if self.mode == "spy":
            c0 = math.cos(math.radians(self.eve_angle)) ** 4
            c45 = math.cos(math.radians(abs(45.0 - self.eve_angle))) ** 4
            l_pct = 50.0 * (c0 + c45)
            p.setPen(QColor("#FF6B86" if l_pct < 78 else "#00E5A8"))
            p.drawText(QRectF(rx + 6, mon_y, mon_w - 12, 16), Qt.AlignmentFlag.AlignVCenter, f"ĐỒNG HỒ SÁNG L: {l_pct:.0f}%")
            bar_r = QRectF(rx + 8, mon_y + 24, mon_w - 16, 12)
            p.fillRect(bar_r, QColor("#151F5E"))
            p.fillRect(QRectF(bar_r.x(), bar_r.y(), bar_r.width() * (l_pct / 100.0), 12), QColor("#FF4D6D" if l_pct < 78 else "#00E5A8"))
            p.setPen(QColor("#CBD5FF"))
            p.drawText(QRectF(rx + 8, mon_y + 40, mon_w - 16, 16), Qt.AlignmentFlag.AlignLeft, f"Góc Eve: {self.eve_angle:g}° (cos⁴)")
        else:
            mult = min(4, 1 + self.combo_count // 2)
            p.setPen(QColor("#FFD43B" if self.combo_count >= 2 else "#00E5A8"))
            p.drawText(QRectF(rx + 6, mon_y, mon_w - 12, 16), Qt.AlignmentFlag.AlignVCenter, f"{self.stage_label}  ·  COMBO x{mult}")
            prog = min(1.0, self.bits_done / max(1, self.bits_target))
            bar_r = QRectF(rx + 8, mon_y + 24, mon_w - 16, 12)
            p.fillRect(bar_r, QColor("#151F5E"))
            p.fillRect(QRectF(bar_r.x(), bar_r.y(), bar_r.width() * prog, 12), QColor("#00E5A8"))
            p.setPen(QPen(QColor("#080B33"), 1.0))
            p.drawRect(bar_r)
            p.setPen(QColor("#CBD5FF"))
            p.drawText(QRectF(rx + 8, mon_y + 40, mon_w - 16, 16), Qt.AlignmentFlag.AlignLeft, f"Khóa {self.bits_done}/{self.bits_target}  |  Chuỗi: {self.combo_count}")

    def paintEvent(self, _ev):
        if self.width() < 40 or self.height() < 40:
            return
        p = QPainter(self)
        w, h = float(self.width()), float(self.height())
        if self._shake > 0.2:
            p.translate(random.uniform(-self._shake, self._shake), random.uniform(-self._shake, self._shake))

        floor_y = int(h * 0.72)
        p.drawPixmap(0, 0, self._ensure_bg_cache())

        # Che do H2: Xoay kinh bat dung vung sang (Cam bien that lam tay cam)
        if self.mode == "hw_target":
            self._paint_hw_target_mode(p, w, h, floor_y)
            p.end()
            return

        self._draw_wall_monitors(p, w, floor_y)

        # Tu dong co sprite scale=3 khi cua so hep (1024x768) de khong bao gio chong cheo
        spr_scale = 3 if (w < 680 or h < 270) else 4
        spr_px = 16 * spr_scale
        beam_y = floor_y - (32.0 if spr_scale == 3 else 36.0)
        x_alice = w * 0.13
        x_a_dial = w * 0.25
        x_mid = w * (self.eve_x if self.mode == "spy" else 0.50)
        x_b_dial = w * 0.74
        x_bob = w * 0.87

        # 2. Tia laser pixel 2 doan
        blocked = (self.slot_item == "obstacle")
        eve_here = (self.eve_active or self.slot_item.startswith("eve_"))
        p.fillRect(QRectF(x_a_dial, beam_y - 3.0, x_mid - x_a_dial, 6.0), QColor("#FF2E55"))
        p.fillRect(QRectF(x_a_dial, beam_y - 1.0, x_mid - x_a_dial, 2.0), QColor("#FFF3B0"))

        if not blocked:
            col_post = QColor("#FF4D6D" if eve_here else "#FF2E55")
            if self.mode == "spy":
                c0 = math.cos(math.radians(self.eve_angle)) ** 4
                c45 = math.cos(math.radians(abs(45.0 - self.eve_angle))) ** 4
                live_l = 0.5 * (c0 + c45)
                col_post.setAlpha(max(75, min(240, int(255 * live_l))))
            elif eve_here:
                col_post.setAlpha(155)
            p.fillRect(QRectF(x_mid, beam_y - 3.0, x_b_dial - x_mid, 6.0), col_post)
            if not eve_here:
                p.fillRect(QRectF(x_mid, beam_y - 1.0, x_b_dial - x_mid, 2.0), QColor("#FFF3B0"))

        # 3. 2 Tru kinh xoay Alice & Bob
        self._draw_pixel_dial(p, x_a_dial, beam_y, float(self.alice_angle), "#FF4D6D", f"{self.alice_angle}°")
        b_deg = 0.0 if self.bob_basis == "+" else 45.0
        b_lbl = "Thẳng +" if self.bob_basis == "+" else "Chéo ×"
        self._draw_pixel_dial(p, x_b_dial, beam_y, b_deg, "#00E5A8", b_lbl)

        # 4. Be kim loai & Nhan vat Pixel (chan dung chuan tren floor_y, khong tut chan!)
        p.fillRect(QRectF(x_alice - spr_px * 0.5, floor_y, spr_px, 6), QColor("#B00E37"))
        p.fillRect(QRectF(x_bob - spr_px * 0.5, floor_y, spr_px, 6), QColor("#1F2FBF"))
        anim_i = (self._tick_n // 12) % 2
        a_spr = "alice_act" if (self._photons and not self.paused) else f"alice_{anim_i}"
        b_spr = "bob_act" if abs(self._bob_jump_y) > 2.0 else f"bob_{anim_i}"
        p.drawPixmap(int(x_alice - spr_px * 0.5), int(floor_y - spr_px), get_sprite(a_spr, scale=spr_scale))
        p.drawPixmap(int(x_bob - spr_px * 0.5), int(floor_y - spr_px + self._bob_jump_y), get_sprite(b_spr, scale=spr_scale))
        p.drawPixmap(int(x_alice - spr_px * 0.5 - 24), int(floor_y - 32), get_sprite("chest_red", scale=2))
        p.drawPixmap(int(x_bob + spr_px * 0.5 - 8), int(floor_y - 32), get_sprite("chest_blue", scale=2))

        # 5. Khe giua: Vat can / Pixel Eve (chan Eve dung dung floor_y)
        if blocked:
            p.drawPixmap(int(x_mid - 24), int(beam_y - 24), get_sprite("brick", scale=3))
        elif eve_here or self.mode == "spy":
            e_spr = "eve_busted" if self.eve_busted else f"eve_{anim_i}"
            p.drawPixmap(int(x_mid - spr_px - 4), int(floor_y - spr_px + self._eve_jump_y), get_sprite(e_spr, scale=spr_scale))
            if self.eve_active or self.slot_item.startswith("eve_"):
                deg = self.eve_angle if self.mode == "spy" else (22.5 if "22.5" in self.slot_item else 45.0)
                p.fillRect(QRectF(x_mid - 8, beam_y - 22, 16, 44), QColor(176, 14, 55, 175))
                p.setPen(QPen(QColor("#FFD43B"), 2.5))
                p.drawRect(QRectF(x_mid - 8, beam_y - 22, 16, 44))
                p.setFont(QFont("JetBrains Mono", 8, QFont.Weight.Bold))
                p.setPen(QColor("#FFD43B"))
                p.drawText(QRectF(x_mid - 34, beam_y - 42, 68, 16), Qt.AlignmentFlag.AlignCenter, f"{deg:g}°")

        # Coi bao dong khi bat duoc Eve
        if self.alarm_on:
            al_y = 48 if (self._tick_n // 6) % 2 == 0 else 52
            p.drawPixmap(int(w * 0.5 - 24), al_y, get_sprite("alarm", scale=3))

        # 6. Hat photon pixel (can giua chinh xac; bonus photon co vien vang lap lanh)
        for ph in self._photons:
            px = w * ph.x_norm
            py = beam_y + ph.y_off
            if ph.split:
                p.setOpacity(ph.alpha)
                p.drawPixmap(int(px - 8), int(py - 8), get_sprite("gem_red", scale=1))
                p.setPen(QColor("#CBD5E1"))
                p.setFont(QFont("JetBrains Mono", 7, QFont.Weight.Bold))
                p.drawText(QRectF(px - 18, py - 20, 36, 12), Qt.AlignmentFlag.AlignCenter, "50%")
                p.setOpacity(1.0)
                continue
            if ph.bonus:
                p.setPen(QPen(QColor("#FFD43B"), 2.0))
                p.drawRect(QRectF(px - 18, py - 18, 36, 36))
            spr = "gem_green" if ph.basis == "+" else "gem_gold"
            p.drawPixmap(int(px - 16), int(py - 16), get_sprite(spr, scale=2))
            p.setPen(QColor("#FFD43B" if ph.bonus else "#FFFFFF"))
            p.setFont(QFont("JetBrains Mono", 9, QFont.Weight.ExtraBold))
            tag_p = ("+2" if ph.bonus else "") + ("+" if ph.basis == "+" else "×")
            p.drawText(QRectF(px - 20, py - 32, 40, 14), Qt.AlignmentFlag.AlignCenter, tag_p)

        # 7. Bong bong thoai kieu game RPG
        self._draw_speech(p, x_alice, 14.0, self.speech_left, "#FF2E55")
        self._draw_speech(p, x_mid, 14.0, self.speech_mid, "#FFD43B")
        self._draw_speech(p, x_bob, 14.0, self.speech_right, "#3B82F6")

        # 8. Hat no pixel & Chu noi
        for sp in self._sparks:
            sc = QColor(sp.color)
            sc.setAlphaF(max(0.0, min(1.0, sp.life)))
            p.fillRect(QRectF(w * sp.x - 2.5, beam_y + sp.y - 2.5, 5.0, 5.0), sc)

        for pp in self._pops:
            c = QColor(pp.color)
            c.setAlphaF(max(0.0, min(1.0, pp.life)))
            p.setFont(QFont("Be Vietnam Pro", 10, QFont.Weight.ExtraBold))
            p.setPen(c)
            p.drawText(QRectF(w * pp.x_norm - 80, beam_y + pp.y_off, 160, 22), Qt.AlignmentFlag.AlignCenter, pp.text)

        if self._flash_a > 0.01 and self._flash_col is not None:
            fc = QColor(self._flash_col)
            fc.setAlphaF(self._flash_a)
            p.setPen(QPen(fc, 8.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(4, 4, w - 8, h - 8))
        p.end()

    def _paint_hw_target_mode(self, p: QPainter, w: float, h: float, floor_y: int):
        """Ve tro choi H2: Xoay kinh that ngoai doi lai Bob bay vao vung sang muc tieu."""
        bar_x = w * 0.44
        bar_w = 52.0
        bar_top = 26.0
        bar_h = floor_y - 42.0

        # Thanh do sang doc
        p.fillRect(QRectF(bar_x, bar_top, bar_w, bar_h), QColor("#050820"))
        p.setPen(QPen(QColor("#3B82F6"), 2.0))
        p.drawRect(QRectF(bar_x, bar_top, bar_w, bar_h))

        # Vung muc tieu mau Vang
        y_hi = bar_top + bar_h * (1.0 - self.hw_target_max / 100.0)
        y_lo = bar_top + bar_h * (1.0 - self.hw_target_min / 100.0)
        in_zone = (self.hw_target_min <= self.hw_bright_pct <= self.hw_target_max)
        p.fillRect(QRectF(bar_x + 2, y_hi, bar_w - 4, max(8.0, y_lo - y_hi)), QColor("#00E5A8" if in_zone else "#FFD43B"))

        # Vi tri hien tai cua cam bien Bob
        cur_y = bar_top + bar_h * (1.0 - max(0.0, min(100.0, self.hw_bright_pct)) / 100.0)
        p.fillRect(QRectF(bar_x - 8, cur_y - 3, bar_w + 16, 6), QColor("#FF2E55"))

        # Nhan vat Bob bay ben phai theo do sang thuc
        bob_y = max(12, min(floor_y - 64, int(cur_y - 32)))
        p.drawPixmap(int(bar_x + bar_w + 26), bob_y, get_sprite("bob_act" if in_zone else "bob_0", scale=4))

        # Nhan vat Alice ben trai chieu tia
        p.drawPixmap(int(w * 0.14), int(floor_y - 60), get_sprite("alice_act", scale=4))

        # Thanh giu vung 3 giay
        hold_rect = QRectF(w * 0.12, floor_y + 16, w * 0.76, 18)
        p.fillRect(hold_rect, QColor("#080B33"))
        p.fillRect(QRectF(hold_rect.x(), hold_rect.y(), hold_rect.width() * self.hw_hold_ratio, hold_rect.height()), QColor("#00E5A8"))
        p.setPen(QPen(QColor("#FFD43B"), 2.0))
        p.drawRect(hold_rect)

        p.setFont(QFont("JetBrains Mono", 9, QFont.Weight.Bold))
        p.setPen(QColor("#FFFFFF"))
        p.drawText(QRectF(bar_x + bar_w + 100, bar_top + 20, 210, 60), Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
                   f"Độ sáng thật: {self.hw_bright_pct:.0f}%\nMục tiêu: {self.hw_target_min:.0f}% - {self.hw_target_max:.0f}%")


class PixelGameWidget(QWidget):
    """Tab Choi Game Pixel Art 3 che do doc lap: Nguoi gac tia · Lam Eve · Mach ESP32 that."""

    open_minilab_requested = pyqtSignal(int)
    request_real_esp_round = pyqtSignal()

    def __init__(self, ctrl: HermexSessionController, parent=None):
        super().__init__(parent)
        self.ctrl = ctrl
        self._active_mode: str = "defender"  # defender | spy | hw
        self._stage_idx: int = 0
        self._phase: str = "idle"            # idle | play | stamp | done
        self._hearts: int = 3
        self._score: int = 0
        self._best_score: int = 0
        self._combo: int = 0
        self._bits: int = 0
        self._seen: int = 0
        self._trap_shown: bool = False
        self._eve_attempts: int = 0

        # Trang thai tro choi ESP32 that (H1 + H2)
        self._hw_submode: str = "h1"         # h1 (Thach do Eve that) | h2 (Xoay kinh bat vung)
        self._hw_def_pts: int = 0
        self._hw_eve_pts: int = 0
        self._hw_live: Optional[LiveLdrMonitorWorker] = None
        self._hw_hold_ms: int = 0
        self._hw_score_h2: int = 0
        self._h2_goals = [
            ("Giữ vùng Chồng chập 50%", 42.0, 58.0),
            ("Mở sáng hết cỡ (> 82%)", 82.0, 100.0),
            ("Chặn tia tối (< 22%)", 0.0, 22.0),
        ]
        self._h2_idx: int = 0

        self._spawn_timer = QTimer(self)
        self._spawn_timer.timeout.connect(self._spawn_next)
        self._h2_timer = QTimer(self)
        self._h2_timer.setInterval(100)
        self._h2_timer.timeout.connect(self._tick_h2)

        self._build_ui()
        self.arena.photon_reached_bob.connect(self._on_photon_hit)
        self.ctrl.channel_result.connect(self._on_real_channel_result)
        self._select_game_mode("defender")

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(8)

        # Hang chon 3 che do game doc lap (ngan gon, dung icon pixel thay emoji)
        mode_row = QHBoxLayout()
        mode_row.setSpacing(6)
        self.btn_m_def = QPushButton("Người gác tia")
        self.btn_m_def.setIcon(get_icon("shield"))
        self.btn_m_def.setObjectName("SoftCobaltBtn")
        self.btn_m_def.setCheckable(True)
        self.btn_m_def.clicked.connect(lambda: self._select_game_mode("defender"))

        self.btn_m_spy = QPushButton("Đổi vai làm Eve")
        self.btn_m_spy.setIcon(get_icon("eve_0"))
        self.btn_m_spy.setObjectName("SoftCobaltBtn")
        self.btn_m_spy.setCheckable(True)
        self.btn_m_spy.clicked.connect(lambda: self._select_game_mode("spy"))

        self.btn_m_hw = QPushButton("Chơi mạch ESP32")
        self.btn_m_hw.setIcon(get_icon("bolt"))
        self.btn_m_hw.setObjectName("SoftCobaltBtn")
        self.btn_m_hw.setCheckable(True)
        self.btn_m_hw.clicked.connect(lambda: self._select_game_mode("hw"))

        mode_row.addWidget(self.btn_m_def, stretch=1)
        mode_row.addWidget(self.btn_m_spy, stretch=1)
        mode_row.addWidget(self.btn_m_hw, stretch=1)
        root.addLayout(mode_row)

        # San khau Pixel Art chinh
        frame = QFrame()
        frame.setObjectName("HeroChamber")
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(8, 8, 8, 8)
        self.arena = PixelArenaCanvas()
        fl.addWidget(self.arena, stretch=1)
        root.addWidget(frame, stretch=1)

        # Khung dieu khien phia duoi theo tung che do
        dock = QFrame()
        dock.setObjectName("GameDockCard")
        dl = QVBoxLayout(dock)
        dl.setContentsMargins(10, 8, 10, 8)
        dl.setSpacing(6)

        self.stack = QStackedWidget()
        dl.addWidget(self.stack)
        self.stack.addWidget(self._build_defender_panel())  # 0
        self.stack.addWidget(self._build_spy_panel())       # 1
        self.stack.addWidget(self._build_hw_panel())        # 2
        root.addWidget(dock)

    def _build_defender_panel(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        # HUD
        hud = QFrame()
        hud.setObjectName("GameHudBar")
        hl = QHBoxLayout(hud)
        hl.setContentsMargins(8, 5, 8, 5)
        self.def_title = QLabel("Màn 1")
        self.def_title.setStyleSheet("color: #FFD43B; font-weight: 800;")
        self._heart_lbls: List[QLabel] = []
        heart_box = QWidget()
        hbl = QHBoxLayout(heart_box)
        hbl.setContentsMargins(0, 0, 0, 0)
        hbl.setSpacing(3)
        for _ in range(3):
            hl_i = QLabel()
            hl_i.setPixmap(get_sprite("heart", scale=1))
            hbl.addWidget(hl_i)
            self._heart_lbls.append(hl_i)
        self.def_bits = QLabel("Khóa: 0/6")
        self.def_bits.setStyleSheet("color: #00E5A8; font-family: 'JetBrains Mono', monospace; font-weight: 800;")
        self.def_score = QLabel("Điểm: 0")
        self.def_score.setStyleSheet("color: #FFFFFF; font-family: 'JetBrains Mono', monospace; font-weight: 800;")
        btn_rst = QPushButton("Chơi lại")
        btn_rst.clicked.connect(self.reset_defender)
        hl.addWidget(self.def_title)
        hl.addWidget(heart_box)
        hl.addWidget(self.def_bits)
        hl.addStretch(1)
        hl.addWidget(self.def_score)
        hl.addWidget(btn_rst)
        lay.addWidget(hud)

        self.def_sub = QStackedWidget()
        lay.addWidget(self.def_sub)

        # 0: Idle
        p0 = QWidget()
        l0 = QHBoxLayout(p0)
        l0.setContentsMargins(0, 0, 0, 0)
        self.def_goal = QLabel("")
        self.def_goal.setStyleSheet("font-weight: 700; color: #080B33;")
        b_go = QPushButton("Bắt đầu chơi")
        b_go.setObjectName("PrimaryBtn")
        b_go.clicked.connect(self.start_defender_stage)
        l0.addWidget(self.def_goal, stretch=1)
        l0.addWidget(b_go)
        self.def_sub.addWidget(p0)

        # 1: Catch
        p1 = QWidget()
        l1 = QHBoxLayout(p1)
        l1.setContentsMargins(0, 0, 0, 0)
        l1.setSpacing(8)
        self.btn_plus = QPushButton("Kính Thẳng +  [A]")
        self.btn_plus.setObjectName("GamePlusBtn")
        self.btn_plus.setCheckable(True)
        self.btn_plus.setChecked(True)
        self.btn_plus.clicked.connect(lambda: self.set_bob_basis("+"))
        self.btn_cross = QPushButton("Kính Chéo ×  [D]")
        self.btn_cross.setObjectName("GameCrossBtn")
        self.btn_cross.setCheckable(True)
        self.btn_cross.clicked.connect(lambda: self.set_bob_basis("x"))
        l1.addWidget(self.btn_plus, stretch=1)
        l1.addWidget(self.btn_cross, stretch=1)
        self.def_sub.addWidget(p1)

        # 2: Stamp
        p2 = QWidget()
        l2 = QVBoxLayout(p2)
        l2.setContentsMargins(0, 0, 0, 0)
        l2.setSpacing(5)
        self.def_report = QLabel("")
        self.def_report.setStyleSheet("background: #080B33; color: #FFD43B; padding: 6px 8px; font-family: 'JetBrains Mono', monospace; font-weight: 800;")
        l2.addWidget(self.def_report)
        sr = QHBoxLayout()
        sr.setSpacing(6)
        b_g = QPushButton("Mở khóa")
        b_g.setIcon(get_icon("key"))
        b_g.setObjectName("StampGreenBtn")
        b_g.clicked.connect(lambda: self.submit_defender_stamp("GREEN"))
        b_y = QPushButton("Báo vật cản")
        b_y.setIcon(get_icon("brick"))
        b_y.setObjectName("StampYellowBtn")
        b_y.clicked.connect(lambda: self.submit_defender_stamp("YELLOW"))
        b_r = QPushButton("Bắt Eve!")
        b_r.setIcon(get_icon("alarm"))
        b_r.setObjectName("StampRedBtn")
        b_r.clicked.connect(lambda: self.submit_defender_stamp("RED"))
        sr.addWidget(b_g, stretch=1)
        sr.addWidget(b_y, stretch=1)
        sr.addWidget(b_r, stretch=1)
        l2.addLayout(sr)
        self.def_sub.addWidget(p2)

        # 3: Result
        p3 = QWidget()
        l3 = QHBoxLayout(p3)
        l3.setContentsMargins(0, 0, 0, 0)
        l3.setSpacing(8)
        self.def_res_lbl = QLabel("")
        self.def_res_lbl.setWordWrap(True)
        self.def_res_lbl.setStyleSheet("font-weight: 700; color: #080B33;")
        b_why = QPushButton("Tại sao?")
        b_why.clicked.connect(lambda: self.open_minilab_requested.emit(STAGES[self._stage_idx].lab_tab))
        self.btn_next_stage = QPushButton("Màn tiếp →")
        self.btn_next_stage.setObjectName("PrimaryBtn")
        self.btn_next_stage.clicked.connect(self.next_defender_stage)
        l3.addWidget(self.def_res_lbl, stretch=1)
        l3.addWidget(b_why)
        l3.addWidget(self.btn_next_stage)
        self.def_sub.addWidget(p3)
        return w

    def _build_spy_panel(self) -> QWidget:
        """Che do 2: Nguoi choi tu dong vai Pixel Eve thu chon goc an trom xem co thoat duoc khong!"""
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        top = QHBoxLayout()
        self.spy_status = QLabel("Đố bạn chọn được góc đặt kính nghe lén mà không bị HERMEX tóm!")
        self.spy_status.setWordWrap(True)
        self.spy_status.setStyleSheet("font-weight: 800; color: #080B33;")
        self.spy_angle_lbl = QLabel("Góc Eve: 22,5°")
        self.spy_angle_lbl.setFixedHeight(32)
        self.spy_angle_lbl.setStyleSheet("background: #080B33; color: #FFD43B; padding: 4px 10px; font-family: 'JetBrains Mono', monospace; font-weight: 800;")
        top.addWidget(self.spy_status, stretch=1)
        top.addWidget(self.spy_angle_lbl)
        lay.addLayout(top)

        sl_row = QHBoxLayout()
        self.spy_slider = QSlider(Qt.Orientation.Horizontal)
        self.spy_slider.setRange(0, 900)
        self.spy_slider.setValue(225)
        self.spy_slider.valueChanged.connect(self._on_spy_angle_changed)
        sl_row.addWidget(self.spy_slider, stretch=1)
        for txt, v in (("0°", 0), ("22,5°", 225), ("45°", 450), ("90°", 900)):
            b = QPushButton(txt)
            b.setFixedWidth(54)
            b.clicked.connect(lambda _=False, val=v: self.spy_slider.setValue(val))
            sl_row.addWidget(b)
        b_try = QPushButton("Thử nghe lén!")
        b_try.setIcon(get_icon("eve_0"))
        b_try.setObjectName("DangerBtn")
        b_try.clicked.connect(self.run_spy_attempt)
        sl_row.addWidget(b_try)
        lay.addLayout(sl_row)
        return w

    def _build_hw_panel(self) -> QWidget:
        """Che do 3: Game rieng cho Sa ban ESP32 that ngoai doi (H1 Thach do Eve + H2 Xoay kinh)."""
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        sub_row = QHBoxLayout()
        self.btn_h1 = QPushButton("Thách đố Eve thật")
        self.btn_h1.setCheckable(True)
        self.btn_h1.setChecked(True)
        self.btn_h1.clicked.connect(lambda: self._set_hw_sub("h1"))
        self.btn_h2 = QPushButton("Xoay kính bắt vùng sáng")
        self.btn_h2.setCheckable(True)
        self.btn_h2.clicked.connect(lambda: self._set_hw_sub("h2"))
        self.hw_score_lbl = QLabel("Bảo vệ 0 - 0 Eve")
        self.hw_score_lbl.setStyleSheet("background: #080B33; color: #00E5A8; padding: 4px 10px; font-family: 'JetBrains Mono', monospace; font-weight: 800;")
        sub_row.addWidget(self.btn_h1)
        sub_row.addWidget(self.btn_h2)
        sub_row.addStretch(1)
        sub_row.addWidget(self.hw_score_lbl)
        lay.addLayout(sub_row)

        self.hw_stack = QStackedWidget()
        lay.addWidget(self.hw_stack)

        # H1: Thach do Eve ngoai doi that (1 ban len kep phim vao khe giua 2 hop ESP32)
        p_h1 = QWidget()
        l1 = QHBoxLayout(p_h1)
        l1.setContentsMargins(0, 0, 0, 0)
        self.h1_lbl = QLabel("1 bạn đứng cạnh sa bàn bí mật chọn: đứng yên, che tay, hoặc kẹp kính phân cực vào tia laser thật!")
        self.h1_lbl.setWordWrap(True)
        self.h1_lbl.setStyleSheet("font-weight: 700; color: #080B33;")
        b_run_h1 = QPushButton("Chạy 1 hiệp đo thật")
        b_run_h1.setObjectName("PrimaryBtn")
        b_run_h1.clicked.connect(self.request_real_esp_round.emit)
        l1.addWidget(self.h1_lbl, stretch=1)
        l1.addWidget(b_run_h1)
        self.hw_stack.addWidget(p_h1)

        # H2: Cam bien quang tro lam tay cam game
        p_h2 = QWidget()
        l2 = QHBoxLayout(p_h2)
        l2.setContentsMargins(0, 0, 0, 0)
        self.h2_lbl = QLabel("Xoay tấm kính ngoài đời để giữ Bob trong vùng vàng 3 giây!")
        self.h2_lbl.setWordWrap(True)
        self.h2_lbl.setStyleSheet("font-weight: 700; color: #080B33;")
        self.h2_sim_slider = QSlider(Qt.Orientation.Horizontal)
        self.h2_sim_slider.setRange(0, 90)
        self.h2_sim_slider.setValue(45)
        self.h2_sim_slider.setFixedWidth(130)
        self.h2_sim_slider.setToolTip("Kéo thử khi chưa cắm cảm biến Bob thật")
        self.h2_sim_slider.valueChanged.connect(lambda v: self._update_h2_brightness((math.cos(math.radians(v)) ** 2) * 100.0))
        self.btn_h2_live = QPushButton("Đọc cảm biến thật")
        self.btn_h2_live.setCheckable(True)
        self.btn_h2_live.clicked.connect(self._toggle_h2_live)
        l2.addWidget(self.h2_lbl, stretch=1)
        l2.addWidget(self.h2_sim_slider)
        l2.addWidget(self.btn_h2_live)
        self.hw_stack.addWidget(p_h2)
        return w

    # ------------------------------------------------------------------
    # CHUYEN CHE DO & LOGIC GAME
    # ------------------------------------------------------------------
    def set_tab_active(self, active: bool):
        if not active:
            self._spawn_timer.stop()
            self._h2_timer.stop()
            self._stop_h2_live()
            self.arena.paused = True
        elif self._active_mode == "hw" and self._hw_submode == "h2":
            self._h2_timer.start()

    def _select_game_mode(self, mode: str):
        self._active_mode = mode
        self._spawn_timer.stop()
        self._h2_timer.stop()
        self._stop_h2_live()

        for m, btn in (("defender", self.btn_m_def), ("spy", self.btn_m_spy), ("hw", self.btn_m_hw)):
            btn.blockSignals(True)
            btn.setChecked(m == mode)
            btn.blockSignals(False)

        self.arena.clear_fx()
        self.arena.alarm_on = False
        self.arena.eve_busted = False
        self.arena.speech_left = ""
        self.arena.speech_mid = ""
        self.arena.speech_right = ""

        if mode == "defender":
            self.arena.mode = "defender"
            self.stack.setCurrentIndex(0)
            self._prepare_defender_idle()
        elif mode == "spy":
            self.arena.mode = "spy"
            self.arena.paused = True
            self.arena.slot_item = "clean"
            self.arena.eve_active = True
            self.arena.eve_angle = self.spy_slider.value() / 10.0
            self.arena.speech_mid = "Chọn góc rồi bấm Thử nghe lén!"
            self.stack.setCurrentIndex(1)
        else:
            self.stack.setCurrentIndex(2)
            self._set_hw_sub(self._hw_submode)
        self.arena.update()

    # --- CHE DO 1: NGUOI GAC TIA ---
    def reset_defender(self):
        self._spawn_timer.stop()
        self._stage_idx = 0
        self._hearts = 3
        self._score = 0
        self._prepare_defender_idle()

    def _prepare_defender_idle(self):
        st = STAGES[self._stage_idx]
        self._phase = "idle"
        self._bits = 0
        self._seen = 0
        self._combo = 0
        self._trap_shown = False
        self.arena.paused = True
        self.arena.slot_item = "clean"
        self.arena.eve_active = False
        self.arena.eve_busted = False
        self.arena.alarm_on = False
        self.arena.clear_fx()
        self.arena.speech_left = f"Màn {st.num}: {st.name}"
        self.arena.speech_right = "Bấm Bắt đầu!"
        self.def_goal.setText(f"Màn {st.num} · {st.name}: Hứng đủ {st.target_bits} chìa khóa rồi kiểm tra kênh.")
        self.def_sub.setCurrentIndex(0)
        self._refresh_def_hud()

    def start_defender_stage(self):
        st = STAGES[self._stage_idx]
        self._phase = "play"
        self._bits = 0
        self._seen = 0
        self._combo = 0
        self._trap_shown = False
        self.arena.slot_item = "clean"
        self.arena.eve_active = False
        self.arena.eve_busted = False
        self.arena.alarm_on = False
        self.arena.speech_left = "Đang bắn tia..."
        self.arena.speech_right = "Xoay + hoặc ×!"
        self.arena.speech_mid = ""
        self.arena.paused = False
        self.def_sub.setCurrentIndex(1)
        self._refresh_def_hud()
        self._spawn_next()
        self._spawn_timer.start(1150)

    def set_bob_basis(self, basis: str):
        b = "x" if basis in ("x", "×") else "+"
        if self.arena.bob_basis != b:
            SFX.play("dial")
        self.arena.bob_basis = b
        self.btn_plus.setChecked(b == "+")
        self.btn_cross.setChecked(b == "x")
        self.arena.update()

    def _spawn_next(self):
        if self._phase != "play":
            return
        st = STAGES[self._stage_idx]
        self._seen += 1
        if not self._trap_shown and self._seen >= 3 and st.item != "clean":
            self._trap_shown = True
            self.arena.slot_item = st.item
            if st.item == "obstacle":
                self.arena.speech_mid = "Có vật che ngang!"
                QTimer.singleShot(1100, self._enter_defender_stamp)
                return
            else:
                self.arena.eve_active = True
                self.arena.speech_mid = "Có bóng đen lướt qua..."
        ang = random.choice((0, 45, 90, 135))
        is_bonus = (self._seen % 4 == 0)
        self.arena.spawn_photon("+" if ang in (0, 90) else "x", ang, speed=st.speed * (1.12 if is_bonus else 1.0), bonus=is_bonus)

    def _on_photon_hit(self, basis: str, _ang: int, is_bonus: bool = False):
        if self._phase != "play":
            return
        if basis == self.arena.bob_basis:
            self._combo += 1
            mult = min(4, 1 + self._combo // 2)
            gain_bits = 2 if is_bonus else 1
            self._bits += gain_bits
            self._score += (25 if is_bonus else 15) * mult
            self._best_score = max(self._best_score, self._score)
            self.arena.jump_bob()
            self.arena.burst(0.74, "#FFD43B" if is_bonus else "#00E5A8", count=10 if is_bonus else 7)
            pop_txt = f"+{gain_bits} KHÓA x{mult}!" if mult > 1 else f"+{gain_bits} KHÓA"
            self.arena.pop(0.74, pop_txt, "#FFD43B" if is_bonus else "#00E5A8")
            SFX.play("catch")
        else:
            self._combo = 0
            self.arena.burst(0.74, "#9AA6E0", count=5)
            self.arena.pop(0.74, "50/50!", "#9AA6E0")
            SFX.play("split")
        self._refresh_def_hud()
        if self._bits >= STAGES[self._stage_idx].target_bits:
            self._enter_defender_stamp()

    def _enter_defender_stamp(self):
        if self._phase != "play":
            return
        self._spawn_timer.stop()
        self._phase = "stamp"
        self.arena.paused = True
        st = STAGES[self._stage_idx]
        self.def_report.setText(f"KẾT QUẢ ĐO:  Tỉ lệ lỗi {st.qber:.1f}%   ·   Độ sáng {st.bright}%   →   Chọn hành động!")
        self.arena.speech_right = "An toàn hay có Eve?"
        self.def_sub.setCurrentIndex(2)

    def submit_defender_stamp(self, chosen: str):
        if self._phase != "stamp":
            return
        self._phase = "done"
        st = STAGES[self._stage_idx]
        if chosen == st.verdict:
            self._score += 100
            self._best_score = max(self._best_score, self._score)
            if st.verdict == "RED":
                self.arena.eve_busted = True
                self.arena.alarm_on = True
                self.arena.jump_eve()
                self.arena.burst(0.50, "#FF2E55", count=12)
                self.arena.speech_mid = "Hự! Bị phát hiện rồi!"
                SFX.play("red_alarm")
            elif st.verdict == "YELLOW":
                SFX.play("yellow_warn")
            else:
                self.arena.jump_bob()
                self.arena.burst(0.74, "#00E5A8", count=10)
                SFX.play("green_ok")
            rank = "Hạng S" if self._hearts == 3 else ("Hạng A" if self._hearts == 2 else "Hạng B")
            self.arena.pop(0.50, f"CHUẨN XÁC! ({rank})", "#00E5A8", flash=True)
            self.def_res_lbl.setText(f"Chính xác ({rank})! Bí mật lượng tử: {st.tip}")
        else:
            self._hearts = max(0, self._hearts - 1)
            self._combo = 0
            self.arena.pop(0.50, "NHẦM RỒI!", "#FF2E55", shake=5.0, flash=True)
            SFX.play("red_alarm")
            self.def_res_lbl.setText(f"Chưa đúng! Bí mật lượng tử: {st.tip}")
        self.btn_next_stage.setText("Chơi lại" if self._hearts <= 0 else ("Vòng mới →" if self._stage_idx >= 3 else "Màn tiếp →"))
        self.def_sub.setCurrentIndex(3)
        self._refresh_def_hud()

    def next_defender_stage(self):
        if self._hearts <= 0:
            self.reset_defender()
            return
        self._stage_idx = (self._stage_idx + 1) % len(STAGES)
        self.start_defender_stage()

    def _refresh_def_hud(self):
        st = STAGES[self._stage_idx]
        self.def_title.setText(f"Màn {st.num}: {st.name}")
        for i, lbl in enumerate(self._heart_lbls):
            lbl.setPixmap(get_sprite("heart" if i < self._hearts else "heart_empty", scale=1))
        self.def_bits.setText(f"Khóa: {self._bits}/{st.target_bits}")
        best_txt = f" · Kỷ lục: {self._best_score}" if self._best_score > 0 else ""
        self.def_score.setText(f"Điểm: {self._score}{best_txt}")
        self.arena.combo_count = self._combo
        self.arena.bits_done = self._bits
        self.arena.bits_target = st.target_bits
        self.arena.stage_label = f"MÀN {st.num}"
        self.arena.update()

    # --- CHE DO 2: DOI VAI LAM PIXEL EVE ---
    def _on_spy_angle_changed(self, v: int):
        deg = v / 10.0
        self.arena.eve_angle = deg
        self.arena.eve_busted = False
        self.arena.alarm_on = False
        self.spy_angle_lbl.setText(f"Góc Eve: {deg:g}°")
        self.arena.update()

    def run_spy_attempt(self):
        self._eve_attempts += 1
        deg = self.arena.eve_angle
        # Vat ly Malus that cho goc dat kinh Eve:
        # Neu dat kinh tai theta_E giua 2 kinh trung goc (0-0 va 45-45), muc sang trung binh L ~ 0.5*(cos^4(t) + cos^4(45-t))
        c0 = math.cos(math.radians(deg)) ** 4
        c45 = math.cos(math.radians(abs(45.0 - deg))) ** 4
        mean_l = 0.5 * (c0 + c45)
        qber = 50.0 * (math.sin(math.radians(2.0 * deg)) ** 2) * 0.52
        l_pct = round(mean_l * 100.0)

        self.arena.eve_busted = True
        self.arena.alarm_on = True
        self.arena.jump_eve()
        self.arena.burst(0.50, "#FF2E55", count=12)
        SFX.play("red_alarm")
        tq_thr = float(self.ctrl.t_q)
        tl_thr = float(self.ctrl.t_l)
        tl_pct = round(tl_thr * 100.0)
        if qber > tq_thr:
            self.spy_status.setText(f"BỊ TÓM! Ở {deg:g}°, tỉ lệ lỗi nhảy lên {qber:.1f}% (> {tq_thr:.0f}%). Còi báo động hú ngay!")
            self.arena.speech_mid = f"Lộ lỗi {qber:.0f}% rồi!"
        elif mean_l < tl_thr:
            self.spy_status.setText(f"BỊ TÓM! Lỗi chỉ {qber:.1f}% tưởng thoát, nhưng độ sáng tụt còn {l_pct}% (< {tl_pct}%)!")
            self.arena.speech_mid = f"Tụt sáng {l_pct}% vẫn bị tóm!"
        else:
            self.spy_status.setText(f"BỊ TÓM! Độ sáng trung bình 2 cơ sở chỉ còn {l_pct}% (< {tl_pct}%) - không thể trộm không dấu vết!")
            self.arena.speech_mid = "Không giấu nổi dấu vết!"
        self.arena.pop(0.50, "BỊ BẮT QUẢ TANG!", "#FF2E55", shake=4.5, flash=True)

    # --- CHE DO 3: GAME RIENG CHO MACH ESP32 THAT (H1 + H2) ---
    def _set_hw_sub(self, sub: str):
        self._hw_submode = sub
        self.btn_h1.setChecked(sub == "h1")
        self.btn_h2.setChecked(sub == "h2")
        self.hw_stack.setCurrentIndex(0 if sub == "h1" else 1)
        if sub == "h1":
            self._h2_timer.stop()
            self._stop_h2_live()
            self.arena.mode = "defender"
            self.arena.paused = True
            self.arena.slot_item = "clean"
            self.arena.speech_left = "Cắm ESP32 thật!"
            self.arena.speech_right = "Chờ kết quả đo..."
            self.hw_score_lbl.setText(f"Bảo vệ {self._hw_def_pts} - {self._hw_eve_pts} Eve")
        else:
            self.arena.mode = "hw_target"
            self._apply_h2_goal()
            self._h2_timer.start()
        self.arena.update()

    def _on_real_channel_result(self, info: dict):
        if self._active_mode != "hw" or self._hw_submode != "h1":
            return
        st = str(info.get("status", "GREEN"))
        q = float(info.get("qber", 0.0))
        l_pct = round(float(info.get("mean_l", 0.0)) * 100.0)
        if st == "RED":
            self._hw_def_pts += 1
            self.arena.eve_active = True
            self.arena.eve_busted = True
            self.arena.alarm_on = True
            self.h1_lbl.setText(f"BẮT ĐƯỢC EVE THẬT! (Lỗi {q:.1f}% · Sáng {l_pct}%) - Đội Bảo vệ +1 điểm!")
            self.arena.pop(0.50, "BẮT ĐƯỢC EVE!", "#FF2E55", shake=4.0, flash=True)
        elif st == "YELLOW":
            self.arena.slot_item = "obstacle"
            self.h1_lbl.setText(f"PHÁT HIỆN TAY CHE TIA! (Sáng {l_pct}%) - Không bị lừa báo động giả!")
            self.arena.pop(0.50, "TAY CHE TIA!", "#FFD43B", flash=True)
        else:
            self.arena.slot_item = "clean"
            self.arena.eve_active = False
            self.h1_lbl.setText(f"KÊNH SẠCH AN TOÀN! (Lỗi {q:.1f}% · Sáng {l_pct}%) - Nếu Eve có đặt kính thì Eve thắng!")
            self.arena.pop(0.50, "KÊNH SẠCH!", "#00E5A8", flash=True)
        self.hw_score_lbl.setText(f"Bảo vệ {self._hw_def_pts} - {self._hw_eve_pts} Eve")

    def _apply_h2_goal(self):
        name, lo, hi = self._h2_goals[self._h2_idx % len(self._h2_goals)]
        self.arena.hw_target_min = lo
        self.arena.hw_target_max = hi
        self._hw_hold_ms = 0
        self.arena.hw_hold_ratio = 0.0
        self.h2_lbl.setText(f"Nhiệm vụ: {name} trong 3 giây!")
        self.hw_score_lbl.setText(f"Điểm xoay kính: {self._hw_score_h2}")

    def _update_h2_brightness(self, pct: float):
        self.arena.hw_bright_pct = max(0.0, min(100.0, pct))
        self.arena.update()

    def _toggle_h2_live(self, on: bool):
        if on:
            if not self.ctrl.com_port or self.ctrl.com_port.startswith("("):
                self.btn_h2_live.setChecked(False)
                self.h2_lbl.setText("Chưa cắm bo Bob ESP32 - bạn vẫn kéo thanh trượt thử trước được!")
                return
            self._hw_live = LiveLdrMonitorWorker(self.ctrl.com_port, virtual_cfg=None, parent=self)
            self._hw_live.adc_sample.connect(self._on_h2_adc_sample)
            self._hw_live.start()
            self.btn_h2_live.setText("Đang đọc LDR...")
        else:
            self._stop_h2_live()

    def _stop_h2_live(self):
        if self._hw_live is not None:
            w = self._hw_live
            self._hw_live = None
            w.stop()
        self.btn_h2_live.blockSignals(True)
        self.btn_h2_live.setChecked(False)
        self.btn_h2_live.setText("Đọc cảm biến thật")
        self.btn_h2_live.blockSignals(False)

    def _on_h2_adc_sample(self, adc: int):
        i_dark = max(200.0, float(self.ctrl.i_dark_session))
        # Quy doi tuong doi: ADC thap = sang manh (LM393 AO)
        pct = max(0.0, min(100.0, (i_dark - float(adc)) / max(200.0, i_dark - 350.0) * 100.0))
        self._update_h2_brightness(pct)

    def _tick_h2(self):
        if self.arena.hw_target_min <= self.arena.hw_bright_pct <= self.arena.hw_target_max:
            self._hw_hold_ms += 100
        else:
            self._hw_hold_ms = max(0, self._hw_hold_ms - 60)
        self.arena.hw_hold_ratio = min(1.0, self._hw_hold_ms / 3000.0)
        if self._hw_hold_ms >= 3000:
            self._hw_score_h2 += 100
            self._h2_idx += 1
            self.arena.burst(0.50, "#00E5A8", count=12)
            self.arena.pop(0.50, "+100 ĐIỂM!", "#00E5A8", flash=True)
            SFX.play("green_ok")
            self._apply_h2_goal()
        self.arena.update()

    def handle_key(self, key: int) -> bool:
        if self._active_mode == "defender" and self._phase == "play":
            if key in (Qt.Key.Key_A, Qt.Key.Key_Left):
                self.set_bob_basis("+")
                return True
            if key in (Qt.Key.Key_D, Qt.Key.Key_Right):
                self.set_bob_basis("x")
                return True
        elif self._active_mode == "spy":
            if key in (Qt.Key.Key_A, Qt.Key.Key_Left):
                self.spy_slider.setValue(max(0, self.spy_slider.value() - 50))
                return True
            if key in (Qt.Key.Key_D, Qt.Key.Key_Right):
                self.spy_slider.setValue(min(900, self.spy_slider.value() + 50))
                return True
            if key == Qt.Key.Key_Space:
                self.run_spy_attempt()
                return True
        return False

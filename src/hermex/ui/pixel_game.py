"""Game Pixel Art 16-bit (3 che do doc lap): Nguoi gac tia · Doi vai lam Eve · Choi tren mach ESP32 that."""
from dataclasses import dataclass, field
import math
import random
import time
from typing import List, Optional, Tuple

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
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

from ..core.app_logger import log_event
from ..core.hardware import LiveLdrMonitorWorker
from ..core.protocol_session import HermexSessionController
from ..core.qkd_engine import eve_expected
from ..core.sound_fx import SFX
from ..core.threads import retire_thread
from .click_guard import click_ok
from .pixel_sprites import get_icon, get_sprite
from .quantum_cards import GAME_QUANTUM_SECRETS
from .theme import clear_inline_style
from .ux_tour import ContextCoachBar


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
    hidden: bool = False
    eve_glitch: bool = False
    trail: List[Tuple[float, float]] = field(default_factory=list)


@dataclass
class _PopText:
    x_norm: float
    y_off: float
    text: str
    color: str
    life: float = 1.0


@dataclass
class _Ring:
    x_norm: float
    y_off: float
    r: float
    max_r: float
    color: str
    life: float = 1.0


@dataclass
class _Confetti:
    x: float      # pixel
    y: float      # pixel
    vx: float
    vy: float
    color: str
    size: float
    life: float = 1.0


@dataclass(frozen=True)
class _DefenderStage:
    num: int
    name: str
    item: str           # clean | obstacle | eve_45 | eve_22.5 | eve_10
    verdict: str        # GREEN | YELLOW | RED
    target_bits: int
    speed: float
    qber: float
    bright: int
    tip: str
    lab_tab: int
    hidden: bool = False    # an co so tren vien photon cho toi khi bay gan Bob


STAGES: List[_DefenderStage] = [
    _DefenderStage(1, "Đường sạch", "clean", "GREEN", 6, 0.32, 2.5, 95,
                   GAME_QUANTUM_SECRETS["clean"], 1),
    _DefenderStage(2, "Vật cản", "obstacle", "YELLOW", 5, 0.34, 0.0, 14,
                   GAME_QUANTUM_SECRETS["obstacle"], 2),
    _DefenderStage(3, "Eve 45°", "eve_45", "RED", 8, 0.37, 27.0, 50,
                   GAME_QUANTUM_SECRETS["eve_45"], 2, True),
    _DefenderStage(4, "Bẫy 22,5°", "eve_22.5", "RED", 8, 0.39, 10.8, 71,
                   GAME_QUANTUM_SECRETS["eve_22.5"], 2, True),
    _DefenderStage(5, "Bẫy 10°", "eve_10", "RED", 9, 0.41, 3.0, 70,
                   GAME_QUANTUM_SECRETS["eve_10"], 2, True),
]


def _eve_deg_of(item: str, default: float = 22.5) -> float:
    """Doc goc kinh Eve tu ten tinh huong: eve_45 -> 45, eve_22.5 -> 22.5, eve_10 -> 10."""
    if item.startswith("eve_"):
        try:
            return float(item.split("_", 1)[1])
        except ValueError:
            return default
    return default


class PixelArenaCanvas(QWidget):
    """San khau Pixel Art 16-bit toi uu may yeu: cache nen QPixmap + dt thuc + hieu ung nhe (<= 28 hat)."""

    photon_reached_bob = pyqtSignal(str, int, bool)  # basis, angle, is_bonus
    canvas_toggle_bob = pyqtSignal()
    canvas_click_eve = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(380, 210)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self.mode: str = "defender"     # defender | spy | hw_target | hw_h1
        self.paused: bool = True
        self.bob_basis: str = "+"       # "+" (0) | "x" (45)
        self.alice_angle: int = 0
        self.slot_item: str = "clean"   # clean | obstacle | eve_45 | eve_22.5 | eve_10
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
        self.energy: float = 0.0        # 0..100, du 100 thi bam Lam cham
        self.spy_qber: float = 0.0

        # Che do H2 (Xoay kinh bat vung sang)
        self.hw_bright_pct: float = 50.0
        self.hw_is_live: bool = False  # True khi so do den tu cam bien Bob that
        self.t_l_pct: float = 78.0     # nguong sang dang dung cua phong (dong bo tu controller)
        self.t_q_pct: float = 15.0     # nguong QBER dang dung cua phong
        self.hw_target_min: float = 42.0
        self.hw_target_max: float = 58.0
        self.hw_hold_ratio: float = 0.0

        # Che do H1 (Thach do Eve tren mach ESP32 that)
        self.hw_h1_title: str = "MẠCH ESP32 THẬT"
        self.hw_h1_detail: str = "Đặt kính hoặc che tay -> Bắn tia thật"
        self.hw_h1_color: str = "#00E5A8"

        # Hieu ung & luat choi
        self.hidden_basis: bool = False
        self.slow_left: float = 0.0
        self.storm_left: float = 0.0
        self.time_left: float = 0.0
        self.time_max: float = 0.0
        self.eve_steal_count: int = 0
        self.eve_steal_max: int = 3
        self.eve_sneak_on: bool = False
        self.spy_tried: dict = {}  # key=int(round(deg*10)) -> (qber, l_pct)
        self.countdown_text: str = ""
        self.banner_title: str = ""
        self.banner_sub: str = ""
        self.stamp_text: str = ""

        self._tick_n: int = 0
        self._wave_phase: float = 0.0
        self._clock: float = 0.0
        self._flow: float = 0.0
        self._last_t: float = time.perf_counter()
        self._bg_cache: Optional[QPixmap] = None
        self._photons: List[_PixelPhoton] = []
        self._pops: List[_PopText] = []
        self._sparks: List[_PixelSpark] = []
        self._rings: List[_Ring] = []
        self._confetti: List[_Confetti] = []
        self._bob_jump_y: float = 0.0
        self._eve_jump_y: float = 0.0
        self._shake: float = 0.0
        self._flash_col: Optional[QColor] = None
        self._flash_a: float = 0.0
        self._vig_col: Optional[QColor] = None
        self._vig_a: float = 0.0
        self._muzzle: float = 0.0
        self._cd_pulse: float = 0.0
        self._banner_t: float = 0.0
        self._stamp_t: float = 0.0
        self._stamp_col: str = "#00E5A8"
        self._eve_in: float = 0.0
        self._brick_y: float = 0.0
        self._brick_landed: bool = True
        self._motes: List[Tuple[float, float, float, float]] = [
            (random.random(), random.random(), random.random() * 6.283, 0.25 + random.random() * 0.75)
            for _ in range(22)
        ]

        self._timer = QTimer(self)
        self._timer.setInterval(16)  # mac dinh 60 FPS muot theo dt thuc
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

    def mousePressEvent(self, ev):
        if self.mode == "defender" and not self.paused and self.width() > 0:
            x_norm = ev.position().x() / float(self.width())
            if self.eve_sneak_on and 0.36 <= x_norm <= 0.64:
                self.canvas_click_eve.emit()
            else:
                self.canvas_toggle_bob.emit()
            ev.accept()
            return
        super().mousePressEvent(ev)

    # ------------------------------------------------------------------
    # API HIEU UNG (widget game goi vao)
    # ------------------------------------------------------------------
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

    def ring(self, x_norm: float, color: str, y_off: float = 0.0, max_r: float = 46.0):
        """Vong song xung kich vuong mo dan (xung quanh kinh Bob, Eve...)."""
        self._rings.append(_Ring(x_norm=x_norm, y_off=y_off, r=6.0, max_r=max_r, color=color, life=1.0))
        if len(self._rings) > 8:
            self._rings = self._rings[-8:]
        self.update()

    def confetti_burst(self, count: int = 34):
        w = float(max(200, self.width()))
        h = float(max(120, self.height()))
        cols = ("#FFD43B", "#00E5A8", "#FF4D6D", "#38BDF8", "#FFFFFF")
        for _ in range(count):
            self._confetti.append(_Confetti(
                x=random.uniform(w * 0.3, w * 0.7), y=random.uniform(h * 0.18, h * 0.32),
                vx=random.uniform(-150.0, 150.0), vy=random.uniform(-190.0, -40.0),
                color=random.choice(cols), size=random.choice((4.0, 5.0, 6.0)), life=1.0,
            ))
        if len(self._confetti) > 48:
            self._confetti = self._confetti[-48:]
        self.update()

    def vignette(self, color: str, alpha: float = 0.40):
        self._vig_col = QColor(color)
        self._vig_a = alpha
        self.update()

    def show_banner(self, title: str, sub: str = ""):
        self.banner_title = title
        self.banner_sub = sub
        self._banner_t = 2.1
        self.update()

    def show_stamp(self, text: str, color: str = "#00E5A8"):
        self.stamp_text = text
        self._stamp_col = color
        self._stamp_t = 2.0
        self.update()

    def set_countdown(self, text: str):
        self.countdown_text = text
        self._cd_pulse = 1.0
        self.update()

    def jump_bob(self):
        self._bob_jump_y = -12.0

    def jump_eve(self):
        self._eve_jump_y = -14.0

    def spawn_photon(self, basis: str, angle: int, speed: float = 0.40, bonus: bool = False, eve_glitch: bool = False):
        self.alice_angle = angle
        self._muzzle = 1.0
        # Xuat phat dung mep phai kinh Alice (x_norm=0.28) de khong de len kinh
        self._photons.append(_PixelPhoton(x_norm=0.28, speed=speed, basis=basis, angle=angle, bonus=bonus,
                                          hidden=self.hidden_basis, eve_glitch=eve_glitch))
        self.update()

    def clear_fx(self):
        self._photons.clear()
        self._pops.clear()
        self._sparks.clear()
        self._rings.clear()
        self._confetti.clear()
        self._bob_jump_y = 0.0
        self._eve_jump_y = 0.0
        self._shake = 0.0
        self._flash_a = 0.0
        self._vig_a = 0.0
        self._muzzle = 0.0
        self.slow_left = 0.0
        self.storm_left = 0.0
        self.eve_sneak_on = False
        self.eve_steal_count = 0
        self.countdown_text = ""
        self.banner_title = ""
        self.banner_sub = ""
        self._banner_t = 0.0
        self.stamp_text = ""
        self._stamp_t = 0.0
        self.update()

    def pop(self, x_norm: float, text: str, color: str, shake: float = 0.0, flash: bool = False):
        self._pops.append(_PopText(x_norm=x_norm, y_off=-34.0, text=text, color=color, life=1.0))
        if len(self._pops) > 10:
            self._pops = self._pops[-10:]
        if shake > 0:
            self._shake = max(self._shake, shake)
        if flash:
            self._flash_col = QColor(color)
            self._flash_a = 0.36
        self.update()

    # ------------------------------------------------------------------
    # VONG LAP
    # ------------------------------------------------------------------
    def _step(self):
        now = time.perf_counter()
        dt = min(0.05, max(0.005, now - self._last_t))
        self._last_t = now
        self._tick_n = (self._tick_n + 1) % 600
        self._clock += dt
        self._wave_phase = (self._wave_phase + 2.4 * dt) % (2.0 * math.pi)
        self._flow = (self._flow + 120.0 * dt) % 4000.0
        dirty = (self._tick_n % 2 == 0)   # nen dong (hat bui, dong chay tren tia) ~15 FPS

        if self.slow_left > 0.0:
            self.slow_left = max(0.0, self.slow_left - dt)
            dirty = True
        if self.storm_left > 0.0:
            self.storm_left = max(0.0, self.storm_left - dt)
            dirty = True
        edt = dt * (0.45 if self.slow_left > 0.0 else 1.0)

        if self.mode == "defender" and not self.paused and self._photons:
            alive: List[_PixelPhoton] = []
            extras: List[_PixelPhoton] = []
            for ph in self._photons:
                if not ph.split:
                    ph.trail.append((ph.x_norm, ph.y_off))
                    if len(ph.trail) > 5:
                        ph.trail.pop(0)
                ph.x_norm += ph.speed * edt
                ph.y_off += ph.vy * edt
                if ph.split:
                    ph.alpha = max(0.0, ph.alpha - 1.5 * edt)
                    if ph.alpha > 0.05:
                        alive.append(ph)
                    continue
                if self.slot_item == "obstacle" and ph.x_norm >= 0.48 and not ph.judged:
                    ph.judged = True
                    self.pop(0.50, "BỊ CHE!", "#FFD43B", shake=2.5)
                    self.ring(0.48, "#FFD43B", max_r=34.0)
                    self.burst(0.48, "#FFD43B", count=6)
                    continue
                if ph.x_norm >= 0.74 and not ph.judged:
                    ph.judged = True
                    matched = (ph.basis == self.bob_basis)
                    self.photon_reached_bob.emit("!" if ph.eve_glitch else ph.basis, ph.angle, ph.bonus)
                    if not matched and not ph.eve_glitch:
                        for vy in (-62.0, 62.0):
                            extras.append(_PixelPhoton(0.74, 0.16, ph.basis, ph.angle, split=True, vy=vy, alpha=0.92))
                    continue  # Tieu bien gon tai tam kinh Bob, khong xuyen qua nguoi Bob!
                if ph.x_norm < 0.76:
                    alive.append(ph)
            self._photons = alive + extras
            dirty = True

        for lst_name, rate in (("_pops", 1.2), ("_rings", 1.9)):
            lst = getattr(self, lst_name)
            if lst:
                kept = []
                for it in lst:
                    it.life -= rate * dt
                    if lst_name == "_pops":
                        it.y_off -= 22.0 * dt
                    else:
                        it.r += (it.max_r - it.r) * min(1.0, 7.0 * dt) + 8.0 * dt
                    if it.life > 0:
                        kept.append(it)
                setattr(self, lst_name, kept)
                dirty = True

        if self._shake > 0.15:
            self._shake *= math.pow(0.02, dt)
            dirty = True
        else:
            self._shake = 0.0

        if self._flash_a > 0.01:
            self._flash_a = max(0.0, self._flash_a - 1.3 * dt)
            dirty = True
        if self._vig_a > 0.01:
            self._vig_a = max(0.0, self._vig_a - 0.9 * dt)
            dirty = True
        if self._muzzle > 0.01:
            self._muzzle = max(0.0, self._muzzle - 5.0 * dt)
            dirty = True
        if self._cd_pulse > 0.01:
            self._cd_pulse = max(0.0, self._cd_pulse - 2.4 * dt)
            dirty = True
        if self._banner_t > 0.0:
            self._banner_t = max(0.0, self._banner_t - dt)
            dirty = True
        if self._stamp_t > 0.0:
            self._stamp_t = max(0.0, self._stamp_t - dt)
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

        if self._confetti:
            kept_c = []
            hh = float(self.height())
            for c in self._confetti:
                c.x += c.vx * dt
                c.y += c.vy * dt
                c.vy += 260.0 * dt
                c.vx *= math.pow(0.55, dt)
                c.life -= 0.55 * dt
                if c.life > 0.0 and c.y < hh + 10:
                    kept_c.append(c)
            self._confetti = kept_c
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

        # Eve truot vao, vat can roi xuong
        want_eve = 1.0 if (self.eve_active or self.slot_item.startswith("eve_") or self.mode == "spy") else 0.0
        if abs(self._eve_in - want_eve) > 0.01:
            self._eve_in += (want_eve - self._eve_in) * min(1.0, 5.0 * dt)
            dirty = True
        elif self._eve_in != want_eve:
            self._eve_in = want_eve
        if self.slot_item == "obstacle":
            if self._brick_landed and self._brick_y == 0.0:
                self._brick_y = -90.0
                self._brick_landed = False
            if not self._brick_landed:
                self._brick_y = min(0.0, self._brick_y + (260.0 + abs(self._brick_y) * 5.0) * dt)
                if self._brick_y >= 0.0:
                    self._brick_landed = True
                    self._brick_y = 0.0
                    self.burst(0.50, "#9AA6E0", count=7)
                    self.ring(0.50, "#FFD43B", max_r=38.0)
                dirty = True
        else:
            self._brick_y = 0.0
            self._brick_landed = True

        if dirty:
            self.update()

    # ------------------------------------------------------------------
    # VE
    # ------------------------------------------------------------------
    def _k(self) -> float:
        """He so phong to sprite/nhan vat theo kich thuoc san khau (man hinh lon thi nhan vat lon)."""
        return max(1.0, self._sprite_scale() / 4.0)

    def _sprite_scale(self) -> int:
        w, h = float(self.width()), float(self.height())
        if w < 680 or h < 270:
            return 3
        return max(4, min(7, int(min(w / 250.0, h / 85.0))))

    def _draw_speech(self, p: QPainter, cx: float, y: float, text: str, border_hex: str = "#FFD43B"):
        if not text:
            return
        k = self._k()
        p.setFont(QFont("Be Vietnam Pro", int(round(8 * min(k, 1.5))), QFont.Weight.Bold))
        fm = p.fontMetrics()
        tw = min(210 * k, fm.horizontalAdvance(text) + 18)
        th = 24.0 * min(k, 1.5)
        rect = QRectF(max(8.0, min(self.width() - tw - 8.0, cx - tw * 0.5)), y, tw, th)
        p.fillRect(rect, QColor("#FFFFFF"))
        p.setPen(QPen(QColor(border_hex), 2.0))
        p.drawRect(rect)
        p.setPen(QColor("#080B33"))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_pixel_dial(self, p: QPainter, cx: float, cy: float, angle: float, col: str, label: str, kick: float = 0.0):
        k = self._k()
        r = 22.0 * k
        p.fillRect(QRectF(cx - r, cy - r, r * 2, r * 2), QColor("#0E154A"))
        # Vach chia 4 huong de thay kinh xoay
        p.setPen(QPen(QColor("#1D2A82"), 1.0))
        p.drawLine(QPointF(cx - r + 3, cy), QPointF(cx + r - 3, cy))
        p.drawLine(QPointF(cx, cy - r + 3), QPointF(cx, cy + r - 3))
        pen_col = QColor(col)
        p.setPen(QPen(pen_col, 2.5 * min(k, 1.6)))
        p.drawRect(QRectF(cx - r, cy - r, r * 2, r * 2))
        rad = math.radians(angle)
        ln = 15.0 * k
        dx, dy = math.sin(rad) * ln, -math.cos(rad) * ln
        p.setPen(QPen(QColor("#FFD43B"), 3.5 * min(k, 1.6)))
        p.drawLine(QPointF(cx - dx, cy - dy), QPointF(cx + dx, cy + dy))
        if kick > 0.01:
            kc = QColor("#FFFFFF")
            kc.setAlphaF(min(1.0, kick))
            p.setPen(QPen(kc, 2.0))
            pad = (1.0 - kick) * 10.0 * k
            p.drawRect(QRectF(cx - r - pad, cy - r - pad, (r + pad) * 2, (r + pad) * 2))
        p.setFont(QFont("JetBrains Mono", int(round(8 * min(k, 1.5))), QFont.Weight.Bold))
        p.setPen(QColor(col))
        p.drawText(QRectF(cx - 42 * k, cy + r + 4, 84 * k, 16 * min(k, 1.5)), Qt.AlignmentFlag.AlignCenter, label)

    def _ensure_bg_cache(self) -> QPixmap:
        if self._bg_cache is not None and self._bg_cache.size() == self.size():
            return self._bg_cache
        pm = QPixmap(self.size())
        p = QPainter(pm)
        w, h = float(self.width()), float(self.height())
        floor_y = int(h * 0.72)
        k = self._k()

        # Tuong & san phong thi nghiem Pixel Lab
        p.fillRect(QRectF(0, 0, w, floor_y), QColor("#080D2E"))
        p.fillRect(QRectF(0, floor_y, w, h - floor_y), QColor("#121A52"))

        # Chop sang tu 3 den tran (hinh thang mo)
        for lx in (0.36, 0.50, 0.64):
            cone = QPolygonF([
                QPointF(w * lx - 24, 12), QPointF(w * lx + 24, 12),
                QPointF(w * lx + 24 + w * 0.07, floor_y), QPointF(w * lx - 24 - w * 0.07, floor_y),
            ])
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(56, 189, 248, 14))
            p.drawPolygon(cone)
        p.setBrush(Qt.BrushStyle.NoBrush)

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

        # Bien hieu lon tren tuong (chim, khong tranh voi man hinh)
        if w > 520 and floor_y > 150:
            p.setFont(QFont("JetBrains Mono", int(round(26 * min(k, 1.9))), QFont.Weight.ExtraBold))
            p.setPen(QColor("#121C5C"))
            p.drawText(QRectF(0, floor_y * 0.40, w, floor_y * 0.28), Qt.AlignmentFlag.AlignCenter, "HERMEX LAB")
            p.setFont(QFont("JetBrains Mono", int(round(10 * min(k, 1.6))), QFont.Weight.Bold))
            p.setPen(QColor("#1A2678"))
            p.drawText(QRectF(0, floor_y * 0.62, w, 22), Qt.AlignmentFlag.AlignCenter, "BB84  ·  KHÓA LƯỢNG TỬ")

        # Gach san kim loai
        p.setPen(QPen(QColor("#2B3B9E"), 2.0))
        p.drawLine(0, floor_y, int(w), floor_y)
        for gx in range(0, int(w), 32):
            p.drawLine(gx, floor_y, gx, int(h))
        # Vet phan chieu san
        p.fillRect(QRectF(0, floor_y + 2, w, 3), QColor("#1B2670"))

        # Vien khung ngoai sac net
        p.setPen(QPen(QColor("#2E3BA8"), 2.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(1, 1, w - 2, h - 2))
        p.end()
        self._bg_cache = pm
        return pm

    def _draw_ambient(self, p: QPainter, w: float, floor_y: int):
        """Hat bui sang troi len cham + den tran nhap nhay nhe."""
        t = self._clock
        for mx, my, ph, sp in self._motes:
            x = w * (mx + 0.012 * math.sin(t * 0.6 * sp + ph))
            y = floor_y * ((my - t * 0.018 * sp) % 1.0) + 12
            a = 30 + int(40 * (0.5 + 0.5 * math.sin(t * 1.7 * sp + ph)))
            p.fillRect(QRectF(x, y, 2.5, 2.5), QColor(150, 190, 255, a))
        # Den tran hoi chap chon
        if (self._tick_n // 40) % 9 == 0:
            for lx in (0.36, 0.50, 0.64):
                p.fillRect(QRectF(w * lx - 24, 8, 48, 4), QColor("#0B3A55"))

    def _draw_wall_monitors(self, p: QPainter, w: float, floor_y: int):
        """2 man hinh tuong phong thi nghiem lap khoang trong phia tren (song phan cuc + Combo/Sang L)."""
        if floor_y < 145 or w < 460:
            return
        k = self._k()
        kf = min(k, 1.6)
        mon_h = min(74.0 * kf, max(50.0, floor_y * 0.30))
        mon_w = min(215.0 * kf, max(145.0, w * 0.25))
        mon_y = 46.0 * min(k, 1.3)
        fs = int(round(7 * min(k, 1.5)))
        hdr = 16.0 * min(k, 1.5)

        # Man hinh TRAI: Song phan cuc live (hoac Dong ho loi QBER khi choi Lam Eve)
        lx = w * 0.27 - mon_w * 0.5
        p.fillRect(QRectF(lx, mon_y, mon_w, mon_h), QColor("#050922"))
        p.setPen(QPen(QColor("#2E3BA8"), 2.0))
        p.drawRect(QRectF(lx, mon_y, mon_w, mon_h))
        p.fillRect(QRectF(lx, mon_y, mon_w, hdr), QColor("#121B5A"))
        p.setFont(QFont("JetBrains Mono", fs, QFont.Weight.Bold))
        if self.mode == "spy":
            q_val = eve_expected(self.eve_angle)[0]
            tq = max(1.0, self.t_q_pct)
            q_ok = q_val <= tq
            p.setPen(QColor("#00E5A8" if q_ok else "#FF6B86"))
            p.drawText(
                QRectF(lx + 6, mon_y, mon_w - 12, hdr),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                f"MỨC LỖI QBER: {q_val:.1f}%",
            )
            r1 = mon_y + hdr + 8.0 * min(k, 1.5)
            bh = 12.0 * min(k, 1.5)
            br = QRectF(lx + 8, r1, mon_w - 16, bh)
            p.fillRect(br, QColor("#151F5E"))
            p.fillRect(
                QRectF(br.x(), br.y(), br.width() * min(1.0, q_val / 50.0), bh),
                QColor("#00E5A8" if q_ok else "#FF4D6D"),
            )
            p.fillRect(
                QRectF(br.x() + br.width() * min(1.0, tq / 50.0) - 1, br.y() - 2, 2, bh + 4),
                QColor("#FFD43B"),
            )
            p.setPen(QColor("#CBD5FF"))
            p.drawText(
                QRectF(lx + 8, r1 + bh + 4.0 * min(k, 1.5), mon_w - 16, 16 * min(k, 1.5)),
                Qt.AlignmentFlag.AlignLeft,
                f"{'Lỗi thấp - tưởng thoát!' if q_ok else 'Lỗi cao - báo động!'} (<= {tq:.0f}%)",
            )
        else:
            b_txt = "CHÉO ×" if (self.alice_angle % 180) in (45, 135) else "THẲNG +"
            p.setPen(QColor("#38BDF8"))
            p.drawText(QRectF(lx + 6, mon_y, mon_w - 12, hdr), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, f"SÓNG PHÂN CỰC · {self.alice_angle}° ({b_txt})")

            wave_y = mon_y + hdr + (mon_h - hdr - 4) * 0.5
            amp = (mon_h - hdr - 12) * (0.44 if (self.alice_angle % 180) in (45, 135) else 0.32)
            wp = QPainterPath()
            for i in range(29):
                u = i / 28.0
                wx = lx + 8 + (mon_w - 16) * u
                wy = wave_y + math.sin(u * 3.5 * math.pi - self._wave_phase) * amp
                wp.moveTo(wx, wy) if i == 0 else wp.lineTo(wx, wy)
            p.setPen(QPen(QColor("#FFD43B" if (self.alice_angle % 180) in (45, 135) else "#00E5A8"), 2.0))
            p.drawPath(wp)
        # Vet quet man hinh chay xuong
        sy = mon_y + hdr + ((self._clock * 26.0) % max(1.0, mon_h - hdr))
        p.fillRect(QRectF(lx + 2, sy, mon_w - 4, 2), QColor(120, 200, 255, 38))

        # Man hinh PHAI: Combo Streak + Do sang L / Tien do Khoa
        rx = w * 0.73 - mon_w * 0.5
        hot = self.combo_count >= 3
        p.fillRect(QRectF(rx, mon_y, mon_w, mon_h), QColor("#050922"))
        p.setPen(QPen(QColor("#FFD43B" if hot else "#2E3BA8"), 2.0))
        p.drawRect(QRectF(rx, mon_y, mon_w, mon_h))
        p.fillRect(QRectF(rx, mon_y, mon_w, hdr), QColor("#121B5A"))
        p.setFont(QFont("JetBrains Mono", fs, QFont.Weight.Bold))
        row1 = mon_y + hdr + 8.0 * min(k, 1.5)
        bar_h = 12.0 * min(k, 1.5)
        row2 = row1 + bar_h + 4.0 * min(k, 1.5)
        if self.mode == "spy":
            l_pct = eve_expected(self.eve_angle)[1]
            tl = self.t_l_pct
            p.setPen(QColor("#FF6B86" if l_pct < tl else "#00E5A8"))
            p.drawText(QRectF(rx + 6, mon_y, mon_w - 12, hdr), Qt.AlignmentFlag.AlignVCenter, f"ĐỒNG HỒ SÁNG L: {l_pct:.0f}%")
            bar_r = QRectF(rx + 8, row1, mon_w - 16, bar_h)
            p.fillRect(bar_r, QColor("#151F5E"))
            p.fillRect(QRectF(bar_r.x(), bar_r.y(), bar_r.width() * (l_pct / 100.0), bar_h), QColor("#FF4D6D" if l_pct < tl else "#00E5A8"))
            p.fillRect(QRectF(bar_r.x() + bar_r.width() * (tl / 100.0) - 1, bar_r.y() - 2, 2, bar_h + 4), QColor("#FFD43B"))
            p.setPen(QColor("#CBD5FF"))
            p.drawText(QRectF(rx + 8, row2, mon_w - 16, 16 * min(k, 1.5)), Qt.AlignmentFlag.AlignLeft,
                       f"{'Tụt sáng -> BỊ BẮT!' if l_pct < tl else 'Độ sáng ổn'} (cần >= {tl:.0f}%)")
        elif self.mode == "hw_h1":
            p.setPen(QColor(self.hw_h1_color))
            p.drawText(QRectF(rx + 6, mon_y, mon_w - 12, hdr), Qt.AlignmentFlag.AlignVCenter, self.hw_h1_title)
            p.setPen(QColor("#CBD5FF"))
            p.drawText(
                QRectF(rx + 8, row1 - 2, mon_w - 16, max(28.0, mon_h - hdr - 6)),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                self.hw_h1_detail,
            )
        else:
            mult = min(4, 1 + self.combo_count // 2)
            p.setPen(QColor("#FFD43B" if self.combo_count >= 2 else "#00E5A8"))
            p.drawText(QRectF(rx + 6, mon_y, mon_w - 12, hdr), Qt.AlignmentFlag.AlignVCenter, f"{self.stage_label}  ·  COMBO x{mult}")
            prog = min(1.0, self.bits_done / max(1, self.bits_target))
            bar_r = QRectF(rx + 8, row1, mon_w - 16, bar_h)
            p.fillRect(bar_r, QColor("#151F5E"))
            p.fillRect(QRectF(bar_r.x(), bar_r.y(), bar_r.width() * prog, bar_h), QColor("#00E5A8"))
            p.setPen(QPen(QColor("#080B33"), 1.0))
            p.drawRect(bar_r)
            p.setPen(QColor("#CBD5FF"))
            p.drawText(QRectF(rx + 8, row2, mon_w - 16, 16 * min(k, 1.5)), Qt.AlignmentFlag.AlignLeft, f"Khóa {self.bits_done}/{self.bits_target}  |  Chuỗi: {self.combo_count}")
            # Thanh nang luong Lam cham (nhap nhay khi day)
            if mon_h >= 62.0 * min(k, 1.2):
                ey = row2 + 17.0 * min(k, 1.5)
                er = QRectF(rx + 8, ey, mon_w - 16, 6.0 * min(k, 1.5))
                p.fillRect(er, QColor("#151F5E"))
                full = self.energy >= 99.9
                ecol = QColor("#38BDF8" if not full or (self._tick_n // 6) % 2 == 0 else "#FFFFFF")
                p.fillRect(QRectF(er.x(), er.y(), er.width() * min(1.0, self.energy / 100.0), er.height()), ecol)
        sy = mon_y + hdr + ((self._clock * 22.0 + 17.0) % max(1.0, mon_h - hdr))
        p.fillRect(QRectF(rx + 2, sy, mon_w - 4, 2), QColor(120, 200, 255, 30))

    def _draw_beam(self, p: QPainter, x0: float, x1: float, y: float, col: QColor, glow: float, hot: bool, k: float):
        """Tia laser pixel: 2 lop sang + hat nang luong chay doc tia."""
        if x1 - x0 < 2:
            return
        wd = x1 - x0
        g = QColor(col)
        g.setAlpha(int(34 * glow))
        p.fillRect(QRectF(x0, y - 9.0 * k, wd, 18.0 * k), g)
        g.setAlpha(int(80 * glow))
        p.fillRect(QRectF(x0, y - 5.0 * k, wd, 10.0 * k), g)
        core = QColor(col)
        core.setAlpha(int(255 * min(1.0, 0.35 + 0.65 * glow)))
        p.fillRect(QRectF(x0, y - 3.0 * k, wd, 6.0 * k), core)
        p.fillRect(QRectF(x0, y - 1.0 * k, wd, 2.0 * k), QColor("#FFF3B0"))
        # Hat nang luong chay doc tia
        step = 44.0
        off = self._flow % step
        dash = QColor("#FFD43B" if hot else "#FFFFFF")
        dash.setAlpha(int(150 * glow))
        xx = x0 - step + off
        while xx < x1:
            a = max(x0, xx)
            b = min(x1, xx + 9.0 * k)
            if b > a:
                p.fillRect(QRectF(a, y - 2.0 * k, b - a, 4.0 * k), dash)
            xx += step

    def paintEvent(self, _ev):
        if self.width() < 40 or self.height() < 40:
            return
        p = QPainter(self)
        w, h = float(self.width()), float(self.height())
        if self._shake > 0.2:
            p.translate(random.uniform(-self._shake, self._shake), random.uniform(-self._shake, self._shake))

        floor_y = int(h * 0.72)
        p.drawPixmap(0, 0, self._ensure_bg_cache())
        self._draw_ambient(p, w, floor_y)

        # Che do H2: Xoay kinh bat dung vung sang (Cam bien that lam tay cam)
        if self.mode == "hw_target":
            self._paint_hw_target_mode(p, w, h, floor_y)
            self._paint_overlays(p, w, h)
            p.end()
            return

        self._draw_wall_monitors(p, w, floor_y)

        # Tu dong co sprite theo kich thuoc san khau de man hinh to khong bi trong tru
        spr_scale = self._sprite_scale()
        k = self._k()
        spr_px = 16 * spr_scale
        beam_y = floor_y - (32.0 if spr_scale == 3 else 9.0 * spr_scale)
        x_alice = w * 0.13
        x_a_dial = w * 0.25
        x_mid = w * (self.eve_x if self.mode == "spy" else 0.50)
        x_b_dial = w * 0.74
        x_bob = w * 0.87
        kd = min(k, 1.6)

        # 2. Tia laser pixel 2 doan
        blocked = (self.slot_item == "obstacle")
        eve_here = (self.eve_active or self.slot_item.startswith("eve_"))
        hot = (self.combo_count >= 3 and self.mode == "defender")
        base_col = QColor("#FFB020" if hot else "#FF2E55")
        self._draw_beam(p, x_a_dial, x_mid, beam_y, base_col, 1.0, hot, kd)

        if not blocked:
            col_post = QColor("#FF4D6D" if eve_here else ("#FFB020" if hot else "#FF2E55"))
            glow = 1.0
            if self.mode == "spy":
                live_l = eve_expected(self.eve_angle)[1] / 100.0
                glow = max(0.30, min(1.0, live_l))
            elif eve_here:
                glow = 0.62
            self._draw_beam(p, x_mid, x_b_dial, beam_y, col_post, glow, hot, kd)

        # Chop sang mieng laser khi vua ban
        if self._muzzle > 0.01:
            m = self._muzzle
            sz = (10.0 + 26.0 * (1.0 - m)) * kd
            mc = QColor("#FFFFFF")
            mc.setAlphaF(min(1.0, m))
            p.fillRect(QRectF(x_a_dial + 24 * kd - sz * 0.5, beam_y - sz * 0.5, sz, sz), mc)
            mc2 = QColor("#FFD43B")
            mc2.setAlphaF(min(1.0, m) * 0.6)
            p.setPen(QPen(mc2, 2.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(x_a_dial + 24 * kd - sz, beam_y - sz, sz * 2, sz * 2))

        # 3. 2 Tru kinh xoay Alice & Bob (+ khung bao khop/doi kinh ro rang quanh kinh Bob)
        self._draw_pixel_dial(p, x_a_dial, beam_y, float(self.alice_angle), "#FF4D6D", f"{self.alice_angle}°", kick=self._muzzle)
        b_deg = 0.0 if self.bob_basis == "+" else 45.0
        b_lbl = "Thẳng +" if self.bob_basis == "+" else "Chéo ×"
        b_col = "#00E5A8" if self.bob_basis == "+" else "#FFD43B"
        self._draw_pixel_dial(p, x_b_dial, beam_y, b_deg, b_col, b_lbl, kick=(1.0 if abs(self._bob_jump_y) > 6.0 else 0.0))

        # Goi y truc quan ngay tren kinh Bob cho nguoi choi lan dau
        if self.mode == "defender" and not self.paused and self._photons:
            approaching = [
                ph for ph in self._photons
                if (not ph.split) and (not ph.judged) and (not ph.eve_glitch) and ph.x_norm >= 0.34
            ]
            if approaching:
                nxt_ph = max(approaching, key=lambda q: q.x_norm)
                reveal_nxt = (not nxt_ph.hidden) or nxt_ph.x_norm >= 0.32 or self.slow_left > 0.0
                if reveal_nxt:
                    is_match = (nxt_ph.basis == self.bob_basis)
                    hint_col = QColor("#00E5A8" if is_match else "#FFD43B")
                    pulse_w = 2.0 + (1.2 if (not is_match and (self._tick_n // 5) % 2 == 0) else 0.0)
                    r_box = 28.0 * k
                    p.setPen(QPen(hint_col, pulse_w))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRect(QRectF(x_b_dial - r_box, beam_y - r_box, r_box * 2, r_box * 2))
                    p.fillRect(QRectF(x_b_dial - 40, beam_y - r_box - 20, 80, 16), QColor("#080B33"))
                    p.setPen(QPen(hint_col, 1.5))
                    p.drawRect(QRectF(x_b_dial - 40, beam_y - r_box - 20, 80, 16))
                    p.setFont(QFont("JetBrains Mono", 8, QFont.Weight.ExtraBold))
                    p.setPen(hint_col)
                    p.drawText(
                        QRectF(x_b_dial - 40, beam_y - r_box - 20, 80, 16),
                        Qt.AlignmentFlag.AlignCenter,
                        "KHỚP ✓" if is_match else "ĐỔI KÍNH!",
                    )

        # 4. Be kim loai & Nhan vat Pixel (chan dung chuan tren floor_y, khong tut chan!)
        p.fillRect(QRectF(x_alice - spr_px * 0.5, floor_y, spr_px, 6), QColor("#B00E37"))
        p.fillRect(QRectF(x_bob - spr_px * 0.5, floor_y, spr_px, 6), QColor("#1F2FBF"))
        anim_i = (self._tick_n // 12) % 2
        a_spr = "alice_act" if (self._photons and not self.paused) or self._muzzle > 0.3 else f"alice_{anim_i}"
        b_spr = "bob_act" if abs(self._bob_jump_y) > 2.0 else f"bob_{anim_i}"
        recoil = -4.0 * self._muzzle
        p.drawPixmap(int(x_alice - spr_px * 0.5 + recoil), int(floor_y - spr_px), get_sprite(a_spr, scale=spr_scale))
        p.drawPixmap(int(x_bob - spr_px * 0.5), int(floor_y - spr_px + self._bob_jump_y), get_sprite(b_spr, scale=spr_scale))
        ch_scale = max(2, spr_scale // 2)
        p.drawPixmap(int(x_alice - spr_px * 0.5 - 12 * ch_scale), int(floor_y - 16 * ch_scale), get_sprite("chest_red", scale=ch_scale))
        p.drawPixmap(int(x_bob + spr_px * 0.5 - 4 * ch_scale), int(floor_y - 16 * ch_scale), get_sprite("chest_blue", scale=ch_scale))

        # 5. Khe giua: Vat can roi xuong / Pixel Eve truot vao (chan Eve dung dung floor_y)
        if blocked:
            bs = max(3, spr_scale - 1)
            p.drawPixmap(int(x_mid - 8 * bs), int(beam_y - 8 * bs + self._brick_y), get_sprite("brick", scale=bs))
        elif eve_here or self.mode == "spy":
            e_spr = "eve_busted" if self.eve_busted else f"eve_{anim_i}"
            slide = (1.0 - self._eve_in) * w * 0.24
            ex = x_mid - spr_px - 4 + slide
            ey = floor_y - spr_px + self._eve_jump_y
            if self.eve_busted and (self._tick_n // 3) % 2 == 0:
                ex += 3
            p.drawPixmap(int(ex), int(ey), get_sprite(e_spr, scale=spr_scale))
            if (self.eve_active or self.slot_item.startswith("eve_")) and self._eve_in > 0.9:
                deg = self.eve_angle if self.mode == "spy" else _eve_deg_of(self.slot_item, 45.0)
                gw, gh = 16.0 * kd, 44.0 * kd
                p.fillRect(QRectF(x_mid - gw * 0.5, beam_y - gh * 0.5, gw, gh), QColor(176, 14, 55, 175))
                p.setPen(QPen(QColor("#FFD43B"), 2.5))
                p.drawRect(QRectF(x_mid - gw * 0.5, beam_y - gh * 0.5, gw, gh))
                rad = math.radians(deg)
                p.setPen(QPen(QColor("#FFF3B0"), 2.0))
                p.drawLine(QPointF(x_mid - math.sin(rad) * gh * 0.42, beam_y + math.cos(rad) * gh * 0.42),
                           QPointF(x_mid + math.sin(rad) * gh * 0.42, beam_y - math.cos(rad) * gh * 0.42))
                p.setFont(QFont("JetBrains Mono", int(round(8 * min(k, 1.5))), QFont.Weight.Bold))
                p.setPen(QColor("#FFD43B"))
                p.drawText(QRectF(x_mid - 34 * kd, beam_y - gh * 0.5 - 22 * kd, 68 * kd, 16 * kd), Qt.AlignmentFlag.AlignCenter, f"{deg:g}°")

        # Coi bao dong khi bat duoc Eve
        if self.alarm_on:
            al_y = 48 if (self._tick_n // 6) % 2 == 0 else 52
            p.drawPixmap(int(w * 0.5 - 24), al_y, get_sprite("alarm", scale=3))
            if (self._tick_n // 8) % 2 == 0:
                p.fillRect(QRectF(0, 0, w, 4), QColor(255, 46, 85, 140))
                p.fillRect(QRectF(0, h - 4, w, 4), QColor(255, 46, 85, 140))

        # 6. Hat photon pixel (vet sang, kim phan cuc, bonus co vien vang lap lanh)
        gem_scale = max(2, spr_scale // 2)
        gem_half = 8 * gem_scale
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
            col_t = QColor("#FFD43B" if ph.basis == "x" else "#00E5A8")
            n_tr = len(ph.trail)
            for i, (tx, ty) in enumerate(ph.trail):
                tc = QColor(col_t)
                tc.setAlphaF(0.10 + 0.35 * (i + 1) / max(1, n_tr))
                sz = gem_half * (0.35 + 0.55 * (i + 1) / max(1, n_tr))
                p.fillRect(QRectF(w * tx - sz * 0.5, beam_y + ty - sz * 0.5, sz, sz), tc)
            if ph.bonus:
                pulse = 0.5 + 0.5 * math.sin(self._clock * 9.0)
                bc = QColor("#FFD43B")
                bc.setAlphaF(0.35 + 0.45 * pulse)
                p.setPen(QPen(bc, 2.0))
                p.setBrush(Qt.BrushStyle.NoBrush)
                s2 = gem_half + 3 + 3 * pulse
                p.drawRect(QRectF(px - s2, py - s2, s2 * 2, s2 * 2))
            spr = "gem_red" if ph.eve_glitch else ("gem_green" if ph.basis == "+" else "gem_gold")
            p.drawPixmap(int(px - gem_half), int(py - gem_half), get_sprite(spr, scale=gem_scale))
            reveal = (not ph.hidden) or ph.x_norm >= 0.32 or self.slow_left > 0.0
            if ph.eve_glitch and (self._tick_n // 4) % 2 == 0:
                p.setPen(QPen(QColor("#FF2E55"), 2.5))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(QRectF(px - gem_half - 3, py - gem_half - 3, (gem_half + 3) * 2, (gem_half + 3) * 2))
            if reveal and not ph.eve_glitch:
                # Huy hieu ky hieu + / x to ro ngay tren vien photon
                bsz = max(11.0, gem_half * 0.85)
                b_col_orb = QColor("#00E5A8" if ph.basis == "+" else "#FFD43B")
                p.fillRect(QRectF(px - bsz, py - bsz, bsz * 2, bsz * 2), QColor("#080B33"))
                p.setPen(QPen(b_col_orb, 2.0))
                p.drawRect(QRectF(px - bsz, py - bsz, bsz * 2, bsz * 2))
                arm = bsz * 0.58
                p.setPen(QPen(b_col_orb, 2.6))
                if ph.basis == "+":
                    p.drawLine(QPointF(px - arm, py), QPointF(px + arm, py))
                    p.drawLine(QPointF(px, py - arm), QPointF(px, py + arm))
                else:
                    d_arm = arm * 0.85
                    p.drawLine(QPointF(px - d_arm, py - d_arm), QPointF(px + d_arm, py + d_arm))
                    p.drawLine(QPointF(px - d_arm, py + d_arm), QPointF(px + d_arm, py - d_arm))
            p.setPen(QColor("#FF4D6D" if ph.eve_glitch else ("#FFD43B" if ph.bonus else "#FFFFFF")))
            p.setFont(QFont("JetBrains Mono", int(round(9 * min(k, 1.5))), QFont.Weight.ExtraBold))
            if ph.eve_glitch:
                tag_p = "EVE!"
            elif reveal:
                tag_p = ("+2 " if ph.bonus else "") + ("+" if ph.basis == "+" else "×")
            else:
                tag_p = "?"
            p.drawText(QRectF(px - 26, py - gem_half - 18 * min(k, 1.5), 52, 14 * min(k, 1.5)), Qt.AlignmentFlag.AlignCenter, tag_p)

        # 7. Bong bong thoai kieu game RPG
        sp_y = 14.0
        self._draw_speech(p, x_alice, sp_y, self.speech_left, "#FF2E55")
        self._draw_speech(p, x_mid, sp_y, self.speech_mid, "#FFD43B")
        self._draw_speech(p, x_bob, sp_y, self.speech_right, "#3B82F6")

        # Dong nhac phim tat ngan ngay duoi san trong che do Nguoi gac tia
        if self.mode == "defender" and w >= 420:
            p.setFont(QFont("JetBrains Mono", int(round(8.5 * min(k, 1.35))), QFont.Weight.Bold))
            p.setPen(QColor("#CBD5FF"))
            p.drawText(
                QRectF(0, floor_y + 10, w, max(18.0, h - floor_y - 12)),
                Qt.AlignmentFlag.AlignCenter,
                "Click chuột / [W] Đổi kính  ·  [A] +  ·  [D] ×  ·  [E] Bắt Eve  ·  [Space] Quay chậm",
            )
        elif self.mode == "hw_h1" and w >= 420:
            p.setFont(QFont("JetBrains Mono", int(round(8.5 * min(k, 1.35))), QFont.Weight.Bold))
            p.setPen(QColor("#CBD5FF"))
            p.drawText(
                QRectF(0, floor_y + 10, w, max(18.0, h - floor_y - 12)),
                Qt.AlignmentFlag.AlignCenter,
                "Đưa tay che khe hoặc kẹp phim phân cực giữa 2 hộp ESP32 -> bấm 'Bắn tia thật'!",
            )
        elif self.mode == "spy" and w >= 420:
            # Ban do nhiet goc 0..90 deg cho nguoi choi san diem mu
            hx, hy, hw, hh = w * 0.14, floor_y + 16.0, w * 0.72, 16.0
            p.fillRect(QRectF(hx, hy, hw, hh), QColor("#050820"))
            p.setPen(QPen(QColor("#3B82F6"), 1.5))
            p.drawRect(QRectF(hx, hy, hw, hh))
            for key_d, (q_v, l_v) in self.spy_tried.items():
                deg_v = key_d / 10.0
                mx = hx + (deg_v / 90.0) * hw
                col_m = QColor("#FFD43B" if (18.0 <= deg_v <= 27.0) else ("#FF2E55" if q_v > 15.0 else "#38BDF8"))
                p.fillRect(QRectF(mx - 3.0, hy + 2.0, 6.0, hh - 4.0), col_m)
            p.setFont(QFont("JetBrains Mono", 8, QFont.Weight.Bold))
            p.setPen(QColor("#CBD5FF"))
            for deg_lbl in (0, 22.5, 45, 67.5, 90):
                lx = hx + (deg_lbl / 90.0) * hw
                p.drawText(QRectF(lx - 22, hy + hh + 2, 44, 14), Qt.AlignmentFlag.AlignCenter, f"{deg_lbl:g}°")

        # Thanh canh bao Eve len vao giua man (bam chuot thang vao Eve de tom!)
        if self.mode == "defender" and self.eve_sneak_on:
            bw = 236.0
            bx = x_mid - bw * 0.5
            by = max(44.0, beam_y - 98.0)
            p.fillRect(QRectF(bx, by, bw, 22.0), QColor("#B00E37"))
            p.setPen(QPen(QColor("#FFD43B"), 1.8))
            p.drawRect(QRectF(bx, by, bw, 22.0))
            p.setFont(QFont("JetBrains Mono", 8, QFont.Weight.ExtraBold))
            p.setPen(QColor("#FFD43B"))
            p.drawText(
                QRectF(bx, by, bw, 22.0),
                Qt.AlignmentFlag.AlignCenter,
                f"BẤM VÀO EVE / [E] ({self.eve_steal_count}/{self.eve_steal_max})",
            )

        # Vien vang Overdrive khi chuoi combo >= 4
        if self.mode == "defender" and not self.paused and self.combo_count >= 4:
            p.setPen(QPen(QColor("#FFD43B"), 3.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(2, 2, w - 4, h - 4))

        # 8. Song xung kich, hat no pixel, phao giay & chu noi
        for rg in self._rings:
            rc = QColor(rg.color)
            rc.setAlphaF(max(0.0, min(1.0, rg.life)))
            p.setPen(QPen(rc, 3.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            cx = w * rg.x_norm
            cy = beam_y + rg.y_off
            p.drawRect(QRectF(cx - rg.r, cy - rg.r, rg.r * 2, rg.r * 2))

        for sp in self._sparks:
            sc = QColor(sp.color)
            sc.setAlphaF(max(0.0, min(1.0, sp.life)))
            p.fillRect(QRectF(w * sp.x - 2.5, beam_y + sp.y - 2.5, 5.0, 5.0), sc)

        for c in self._confetti:
            cc = QColor(c.color)
            cc.setAlphaF(max(0.0, min(1.0, c.life * 1.6)))
            p.fillRect(QRectF(c.x, c.y, c.size, c.size), cc)

        for pp in self._pops:
            c = QColor(pp.color)
            c.setAlphaF(max(0.0, min(1.0, pp.life)))
            fnt = QFont("Be Vietnam Pro", int(round(10 * min(k, 1.5))), QFont.Weight.ExtraBold)
            p.setFont(fnt)
            rect = QRectF(w * pp.x_norm - 90, beam_y + pp.y_off, 180, 24 * min(k, 1.5))
            # Vien chu navy de doc ro tren moi nen
            sh = QColor("#080B33")
            sh.setAlphaF(max(0.0, min(1.0, pp.life)))
            p.setPen(sh)
            for ox, oy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                p.drawText(rect.translated(ox, oy), Qt.AlignmentFlag.AlignCenter, pp.text)
            p.setPen(c)
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, pp.text)

        self._paint_overlays(p, w, h)
        p.end()

    def _paint_overlays(self, p: QPainter, w: float, h: float):
        """Lop phu cuoi cung: dong ho phien, bao anh sang, lam cham, vien do mat mau, khung chop, dem nguoc, bieu ngu man, con dau hang."""
        k = self._k()
        kf = min(k, 1.8)
        if self.mode == "defender" and self.time_max > 0.0 and self.time_left > 0.0:
            ratio = max(0.0, min(1.0, self.time_left / self.time_max))
            bar_w = w - 20.0
            p.fillRect(QRectF(10, 4, bar_w, 6), QColor("#0E154A"))
            t_col = QColor("#00E5A8" if ratio > 0.45 else ("#FFD43B" if ratio > 0.22 else ("#FF2E55" if (self._tick_n // 4) % 2 == 0 else "#FFFFFF")))
            p.fillRect(QRectF(10, 4, bar_w * ratio, 6), t_col)

        if self.storm_left > 0.0:
            pulse_a = int(38 + 26 * (0.5 + 0.5 * math.sin(self._clock * 14.0)))
            p.fillRect(QRectF(0, 0, w, h), QColor(255, 212, 59, pulse_a))
            p.fillRect(QRectF(w * 0.5 - 150, 14, 300, 22), QColor("#080B33"))
            p.setPen(QPen(QColor("#FFD43B"), 1.5))
            p.drawRect(QRectF(w * 0.5 - 150, 14, 300, 22))
            p.setFont(QFont("JetBrains Mono", 8, QFont.Weight.ExtraBold))
            p.setPen(QColor("#FFD43B"))
            p.drawText(QRectF(w * 0.5 - 150, 14, 300, 22), Qt.AlignmentFlag.AlignCenter, "BÃO ÁNH SÁNG - QUAY CHẬM [SPACE]")

        if self.slow_left > 0.0:
            a = min(1.0, self.slow_left / 0.4)
            p.fillRect(QRectF(0, 0, w, h), QColor(56, 189, 248, int(30 * a)))
            p.setPen(QPen(QColor(56, 189, 248, int(190 * a)), 4.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(2, 2, w - 4, h - 4))
            p.setFont(QFont("JetBrains Mono", int(round(9 * min(k, 1.5))), QFont.Weight.ExtraBold))
            p.setPen(QColor("#BAE6FD"))
            p.drawText(QRectF(0, 40.0, w, 20 * min(k, 1.5)), Qt.AlignmentFlag.AlignCenter, f"THỜI GIAN CHẬM LẠI  {self.slow_left:.1f}s")

        if self._vig_a > 0.01 and self._vig_col is not None:
            vc = QColor(self._vig_col)
            vc.setAlphaF(min(1.0, self._vig_a))
            band = 22.0
            p.fillRect(QRectF(0, 0, w, band), vc)
            p.fillRect(QRectF(0, h - band, w, band), vc)
            p.fillRect(QRectF(0, band, band, h - band * 2), vc)
            p.fillRect(QRectF(w - band, band, band, h - band * 2), vc)

        if self._flash_a > 0.01 and self._flash_col is not None:
            fc = QColor(self._flash_col)
            fc.setAlphaF(self._flash_a)
            p.setPen(QPen(fc, 8.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(4, 4, w - 8, h - 8))

        # Bieu ngu dau man (truot tu trai, mo dan)
        if self._banner_t > 0.0 and self.banner_title:
            life = self._banner_t
            a = min(1.0, (2.1 - life) / 0.18, life / 0.35)
            slide = (1.0 - min(1.0, (2.1 - life) / 0.22)) * w * 0.25
            bh = 74.0 * kf
            by = h * 0.26
            band = QColor("#080B33")
            band.setAlphaF(0.88 * a)
            p.fillRect(QRectF(0, by, w, bh), band)
            edge = QColor("#FFD43B")
            edge.setAlphaF(a)
            p.fillRect(QRectF(0, by, w, 3), edge)
            p.fillRect(QRectF(0, by + bh - 3, w, 3), edge)
            p.setFont(QFont("Be Vietnam Pro", int(round(20 * kf)), QFont.Weight.ExtraBold))
            tc = QColor("#FFFFFF")
            tc.setAlphaF(a)
            p.setPen(tc)
            p.drawText(QRectF(-slide, by + 4, w, bh * 0.58), Qt.AlignmentFlag.AlignCenter, self.banner_title)
            if self.banner_sub:
                p.setFont(QFont("Be Vietnam Pro", int(round(10 * min(kf, 1.5))), QFont.Weight.Bold))
                sc = QColor("#FFD43B")
                sc.setAlphaF(a)
                p.setPen(sc)
                p.drawText(QRectF(slide * 0.5, by + bh * 0.56, w, bh * 0.38), Qt.AlignmentFlag.AlignCenter, self.banner_sub)

        # Dem nguoc 3 2 1 BAN!
        if self.countdown_text:
            sc_f = 1.0 + 0.55 * self._cd_pulse
            fs = int(round(54 * kf * sc_f))
            p.setFont(QFont("JetBrains Mono", max(10, fs), QFont.Weight.ExtraBold))
            rect = QRectF(0, h * 0.30, w, h * 0.30)
            p.setPen(QColor("#080B33"))
            for ox, oy in ((-3, 0), (3, 0), (0, -3), (0, 3), (3, 3)):
                p.drawText(rect.translated(ox, oy), Qt.AlignmentFlag.AlignCenter, self.countdown_text)
            p.setPen(QColor("#FFD43B"))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.countdown_text)

        # Con dau xep hang (HANG S/A/B, NHAM ROI...)
        if self._stamp_t > 0.0 and self.stamp_text:
            life = self._stamp_t
            age = 2.0 - life
            zoom = 1.0 + 1.6 * max(0.0, 1.0 - age / 0.22)
            a = min(1.0, life / 0.4)
            p.save()
            p.translate(w * 0.5, h * 0.42)
            p.rotate(-9.0)
            p.scale(zoom, zoom)
            fs = int(round(30 * kf))
            p.setFont(QFont("Be Vietnam Pro", fs, QFont.Weight.ExtraBold))
            fm = p.fontMetrics()
            bw = fm.horizontalAdvance(self.stamp_text) + 40
            bh2 = fm.height() + 18
            box = QRectF(-bw * 0.5, -bh2 * 0.5, bw, bh2)
            sc = QColor(self._stamp_col)
            sc.setAlphaF(a)
            bg = QColor("#080B33")
            bg.setAlphaF(0.80 * a)
            p.fillRect(box, bg)
            p.setPen(QPen(sc, 5.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(box)
            p.setPen(sc)
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, self.stamp_text)
            p.restore()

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
                   f"{'Độ sáng thật' if self.hw_is_live else 'Độ sáng thử'}: {self.hw_bright_pct:.0f}%\nMục tiêu: {self.hw_target_min:.0f}% - {self.hw_target_max:.0f}%")

        # Song xung kich + phao giay khi trung muc tieu
        for rg in self._rings:
            rc = QColor(rg.color)
            rc.setAlphaF(max(0.0, min(1.0, rg.life)))
            p.setPen(QPen(rc, 3.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            cx = w * rg.x_norm
            cy = floor_y * 0.45
            p.drawRect(QRectF(cx - rg.r, cy - rg.r, rg.r * 2, rg.r * 2))
        for c in self._confetti:
            cc = QColor(c.color)
            cc.setAlphaF(max(0.0, min(1.0, c.life * 1.6)))
            p.fillRect(QRectF(c.x, c.y, c.size, c.size), cc)
        for sp in self._sparks:
            sc = QColor(sp.color)
            sc.setAlphaF(max(0.0, min(1.0, sp.life)))
            p.fillRect(QRectF(w * sp.x - 2.5, floor_y * 0.45 + sp.y - 2.5, 5.0, 5.0), sc)
        for pp in self._pops:
            c = QColor(pp.color)
            c.setAlphaF(max(0.0, min(1.0, pp.life)))
            p.setFont(QFont("Be Vietnam Pro", 10, QFont.Weight.ExtraBold))
            p.setPen(c)
            p.drawText(QRectF(w * pp.x_norm - 80, floor_y * 0.45 + pp.y_off, 160, 22), Qt.AlignmentFlag.AlignCenter, pp.text)


class _VerdictGaugeStrip(QWidget):
    """Thanh truc quan so sanh QBER va Do sang L voi nguong an toan trong pha chon ket luan."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(32)
        self._qber = 0.0
        self._tq = 15.0
        self._bright = 100.0
        self._tl = 78.0

    def set_metrics(self, qber: float, tq: float, bright: float, tl: float):
        self._qber = float(qber)
        self._tq = max(1.0, float(tq))
        self._bright = float(bright)
        self._tl = max(1.0, float(tl))
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        w, h = float(self.width()), float(self.height())
        half = (w - 12.0) * 0.5
        for idx, (x0, title, val, mx, thr, bad_if_high) in enumerate((
            (0.0, f"LỖI {self._qber:.1f}% (<= {self._tq:.0f}%)", self._qber, 50.0, self._tq, True),
            (half + 12.0, f"SÁNG {self._bright:.0f}% (>= {self._tl:.0f}%)", self._bright, 100.0, self._tl, False),
        )):
            p.fillRect(QRectF(x0, 0, half, h), QColor("#080B33"))
            p.setPen(QPen(QColor("#2E3BA8"), 1.5))
            p.drawRect(QRectF(x0, 0, half, h))
            bar_r = QRectF(x0 + 6, h - 11, half - 12, 7)
            p.fillRect(bar_r, QColor("#151F5E"))
            is_bad = (val > thr) if bad_if_high else (val < thr)
            col = QColor("#FF2E55" if (is_bad and not (not bad_if_high and val < 25.0)) else ("#FFD43B" if is_bad else "#00E5A8"))
            p.fillRect(QRectF(bar_r.x(), bar_r.y(), bar_r.width() * max(0.0, min(1.0, val / mx)), bar_r.height()), col)
            tx = bar_r.x() + bar_r.width() * max(0.0, min(1.0, thr / mx))
            p.fillRect(QRectF(tx - 1, bar_r.y() - 2, 2, bar_r.height() + 4), QColor("#FFD43B"))
            p.setFont(QFont("JetBrains Mono", 8, QFont.Weight.ExtraBold))
            p.setPen(col)
            p.drawText(QRectF(x0 + 6, 2, half - 12, 16), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, title)
        p.end()


# Nut chon kieu choi phu: nut dang chon phai noi bat ro (nen vang) thay vi giong het nut thuong
_SEG_QSS = (
    "QPushButton { background: #FFFFFF; color: #080B33; border: 2px solid #080B33; padding: 4px 10px; font-weight: 700; }"
    "QPushButton:checked { background: #FFD43B; color: #080B33; font-weight: 800; }"
)


class PixelGameWidget(QWidget):
    """Tab Choi Game Pixel Art 3 che do doc lap: Nguoi gac tia · Lam Eve · Mach ESP32 that."""

    open_minilab_requested = pyqtSignal(int)
    request_real_esp_round = pyqtSignal()
    help_requested = pyqtSignal()
    high_score_recorded = pyqtSignal(int, int, str)  # score, wave, mode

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
        self._loop: int = 0                  # vong choi thu may (moi vong nhanh hon, tat ca an co so)
        self._energy: float = 0.0            # nang luong Lam cham 0..100
        self._countdown: int = 0
        self._streak_best: int = 0
        self._spy_best: Optional[float] = None
        self._spy_best_deg: float = 0.0
        self._spy_missions: set = set()  # "edge" | "mid45" | "blind225"

        # Option B: 5 man vs Sinh ton + Timer + Eve len vao + High scores
        self._def_submode: str = "campaign"  # "campaign" | "endless"
        self._wave: int = 1
        self._time_left: float = 0.0
        self._time_max: float = 24.0
        self._eve_sneak_active: bool = False
        self._eve_steal_count: int = 0
        self._high_scores: List[dict] = []
        self._tab_paused: bool = False   # luot choi dang tam dung vi nguoi choi sang tab khac
        self._score_saved: bool = False

        # Trang thai tro choi ESP32 that (H1 + H2)
        self._hw_submode: str = "h1"         # h1 (Thach do Eve that) | h2 (Xoay kinh bat vung)
        self._hw_h1_awaiting: bool = False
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
        self._h2_moved: bool = False
        self._h2_ref_pct: Optional[float] = None

        self._spawn_timer = QTimer(self)
        self._spawn_timer.timeout.connect(self._spawn_next)
        self._h2_timer = QTimer(self)
        self._h2_timer.setInterval(100)
        self._h2_timer.timeout.connect(self._tick_h2)
        self._cd_timer = QTimer(self)
        self._cd_timer.setInterval(380)
        self._cd_timer.timeout.connect(self._countdown_step)
        self._round_timer = QTimer(self)
        self._round_timer.setInterval(100)
        self._round_timer.timeout.connect(self._tick_round_timer)

        self._build_ui()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.arena.photon_reached_bob.connect(self._on_photon_hit)
        self.arena.canvas_toggle_bob.connect(
            lambda: self.set_bob_basis("x" if self.arena.bob_basis == "+" else "+")
        )
        self.arena.canvas_click_eve.connect(self.scan_eve_now)
        self.ctrl.channel_result.connect(self._on_real_channel_result)
        self.ctrl.busy_changed.connect(self._on_ctrl_busy)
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
        self.btn_m_def.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_m_def.clicked.connect(lambda: self._select_game_mode("defender"))
        self.btn_m_def.setToolTip("Chặn Eve và giữ khóa an toàn")

        self.btn_m_spy = QPushButton("Làm Eve")
        self.btn_m_spy.setIcon(get_icon("eve_0"))
        self.btn_m_spy.setObjectName("SoftCobaltBtn")
        self.btn_m_spy.setCheckable(True)
        self.btn_m_spy.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_m_spy.clicked.connect(lambda: self._select_game_mode("spy"))
        self.btn_m_spy.setToolTip("Bạn đóng vai Eve, thử nghe lén mà không bị bắt")

        self.btn_m_hw = QPushButton("Mạch thật")
        self.btn_m_hw.setIcon(get_icon("bolt"))
        self.btn_m_hw.setObjectName("SoftCobaltBtn")
        self.btn_m_hw.setCheckable(True)
        self.btn_m_hw.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_m_hw.clicked.connect(lambda: self._select_game_mode("hw"))
        self.btn_m_hw.setToolTip("Chơi với sa bàn và mạch ESP32 thật")

        mode_row.addWidget(self.btn_m_def, stretch=1)
        mode_row.addWidget(self.btn_m_spy, stretch=1)
        mode_row.addWidget(self.btn_m_hw, stretch=1)
        self.btn_game_help = QPushButton("?")
        self.btn_game_help.setFixedWidth(34)
        self.btn_game_help.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_game_help.setToolTip("Hướng dẫn cách chơi")
        self.btn_game_help.clicked.connect(self.help_requested.emit)
        mode_row.addWidget(self.btn_game_help)
        root.addLayout(mode_row)

        # Thanh huong dan cach choi gon 1 hang (luon co nut Bo qua)
        self.coach_bar = ContextCoachBar()
        root.addWidget(self.coach_bar)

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
        btn_rst.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn_rst.clicked.connect(self.reset_defender)
        self.btn_sub_campaign = QPushButton("5 Màn")
        self.btn_sub_campaign.setCheckable(True)
        self.btn_sub_campaign.setStyleSheet(_SEG_QSS)
        self.btn_sub_campaign.setChecked(True)
        self.btn_sub_campaign.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_sub_campaign.clicked.connect(lambda: self._set_defender_submode("campaign"))
        self.btn_sub_endless = QPushButton("Sinh tồn")
        self.btn_sub_endless.setCheckable(True)
        self.btn_sub_endless.setStyleSheet(_SEG_QSS)
        self.btn_sub_endless.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_sub_endless.clicked.connect(lambda: self._set_defender_submode("endless"))
        hl.addWidget(self.btn_sub_campaign)
        hl.addWidget(self.btn_sub_endless)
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
        self.def_goal.setWordWrap(True)
        self.def_goal.setStyleSheet("font-weight: 700; color: #080B33;")
        b_go = QPushButton("Bắt đầu chơi")
        b_go.setObjectName("PrimaryBtn")
        b_go.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b_go.clicked.connect(self.start_defender_stage)
        l0.addWidget(self.def_goal, stretch=1)
        l0.addWidget(b_go)
        self.def_sub.addWidget(p0)

        # 1: Catch
        p1 = QWidget()
        l1 = QHBoxLayout(p1)
        l1.setContentsMargins(0, 0, 0, 0)
        l1.setSpacing(8)
        self.btn_plus = QPushButton("Thẳng + [A]")
        self.btn_plus.setObjectName("GamePlusBtn")
        self.btn_plus.setCheckable(True)
        self.btn_plus.setChecked(True)
        self.btn_plus.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_plus.clicked.connect(lambda: self.set_bob_basis("+"))
        self.btn_cross = QPushButton("Chéo × [D]")
        self.btn_cross.setObjectName("GameCrossBtn")
        self.btn_cross.setCheckable(True)
        self.btn_cross.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_cross.clicked.connect(lambda: self.set_bob_basis("x"))
        self.btn_slow = QPushButton("Quay chậm [Space]")
        self.btn_slow.setObjectName("SoftCobaltBtn")
        self.btn_slow.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_slow.setEnabled(False)
        self.btn_slow.setToolTip("Hứng đúng liên tục để nạp đầy, bấm để nhìn chậm hướng tia đang bay")
        self.btn_slow.clicked.connect(self.activate_slow)
        self.btn_scan_eve = QPushButton("Quét Eve! [E]")
        self.btn_scan_eve.setObjectName("DangerBtn")
        self.btn_scan_eve.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_scan_eve.setToolTip("Bấm ngay khi thấy Eve lẻn vào giữa tia để bắt quả tang")
        self.btn_scan_eve.clicked.connect(self.scan_eve_now)
        l1.addWidget(self.btn_plus, stretch=2)
        l1.addWidget(self.btn_cross, stretch=2)
        l1.addWidget(self.btn_scan_eve, stretch=1)
        l1.addWidget(self.btn_slow, stretch=1)
        self.def_sub.addWidget(p1)

        # 2: Stamp
        p2 = QWidget()
        l2 = QVBoxLayout(p2)
        l2.setContentsMargins(0, 0, 0, 0)
        l2.setSpacing(5)
        self._verdict_viz = _VerdictGaugeStrip()
        l2.addWidget(self._verdict_viz)
        self.def_report = QLabel("")
        self.def_report.setWordWrap(True)
        self.def_report.setStyleSheet("background: #080B33; color: #FFD43B; padding: 4px 8px; font-family: 'JetBrains Mono', monospace; font-size: 11px; font-weight: 800;")
        l2.addWidget(self.def_report)
        sr = QHBoxLayout()
        sr.setSpacing(6)
        b_g = QPushButton("Mở khóa")
        b_g.setIcon(get_icon("key"))
        b_g.setObjectName("StampGreenBtn")
        b_g.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b_g.clicked.connect(lambda: self.submit_defender_stamp("GREEN"))
        b_y = QPushButton("Báo vật cản")
        b_y.setIcon(get_icon("brick"))
        b_y.setObjectName("StampYellowBtn")
        b_y.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b_y.clicked.connect(lambda: self.submit_defender_stamp("YELLOW"))
        b_r = QPushButton("Bắt Eve!")
        b_r.setIcon(get_icon("alarm"))
        b_r.setObjectName("StampRedBtn")
        b_r.setFocusPolicy(Qt.FocusPolicy.NoFocus)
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
        b_why.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b_why.clicked.connect(lambda: self.open_minilab_requested.emit(STAGES[self._stage_idx].lab_tab))
        self.btn_next_stage = QPushButton("Màn tiếp →")
        self.btn_next_stage.setObjectName("PrimaryBtn")
        self.btn_next_stage.setFocusPolicy(Qt.FocusPolicy.NoFocus)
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

        self.spy_missions_lbl = QLabel("[ ] 0° hoặc 90° (Lộ rõ)  ·  [ ] 45° (Lỗi cao)  ·  [ ] 22,5° (Điểm mù)")
        self.spy_missions_lbl.setWordWrap(True)
        self.spy_missions_lbl.setStyleSheet(
            "background: #EEF1FC; color: #080B33; border: 1.5px solid #080B33; "
            "padding: 3px 8px; font-family: 'JetBrains Mono', monospace; font-size: 11px; font-weight: 800;"
        )
        lay.addWidget(self.spy_missions_lbl)

        sl_row = QHBoxLayout()
        self.spy_slider = QSlider(Qt.Orientation.Horizontal)
        self.spy_slider.setRange(0, 900)
        self.spy_slider.setValue(225)
        self.spy_slider.valueChanged.connect(self._on_spy_angle_changed)
        sl_row.addWidget(self.spy_slider, stretch=1)
        for txt, v in (("0°", 0), ("22,5°", 225), ("45°", 450), ("90°", 900)):
            b = QPushButton(txt)
            b.setMinimumWidth(62)
            b.setStyleSheet("padding: 4px 6px;")
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _=False, val=v: self.spy_slider.setValue(val))
            sl_row.addWidget(b)
        b_try = QPushButton("Thử rình tia")
        b_try.setIcon(get_icon("eve_0"))
        b_try.setObjectName("DangerBtn")
        b_try.setFocusPolicy(Qt.FocusPolicy.NoFocus)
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
        self.btn_h1 = QPushButton("Đoán ai che")
        self.btn_h1.setCheckable(True)
        self.btn_h1.setStyleSheet(_SEG_QSS)
        self.btn_h1.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_h1.setChecked(True)
        self.btn_h1.clicked.connect(lambda: self._set_hw_sub("h1"))
        self.btn_h2 = QPushButton("Giữ tia sáng")
        self.btn_h2.setCheckable(True)
        self.btn_h2.setStyleSheet(_SEG_QSS)
        self.btn_h2.setFocusPolicy(Qt.FocusPolicy.NoFocus)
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
        l1_v = QVBoxLayout(p_h1)
        l1_v.setContentsMargins(0, 0, 0, 0)
        l1_v.setSpacing(5)
        l1 = QHBoxLayout()
        l1.setContentsMargins(0, 0, 0, 0)
        self.h1_lbl = QLabel("1 bạn đứng cạnh sa bàn bí mật chọn: để yên, che tay, hoặc kẹp kính phân cực vào tia laser thật.")
        self.h1_lbl.setWordWrap(True)
        self.h1_lbl.setStyleSheet("font-weight: 700; color: #080B33;")
        self.btn_run_h1 = QPushButton("Bắn tia thật")
        self.btn_run_h1.setObjectName("PrimaryBtn")
        self.btn_run_h1.clicked.connect(self._on_h1_run_clicked)
        self.btn_run_h1.setToolTip("Chạy 1 hiệp đo trên mạch thật (36 lượt) hoặc thử 1 máy")
        l1.addWidget(self.h1_lbl, stretch=1)
        l1.addWidget(self.btn_run_h1)
        l1_v.addLayout(l1)

        # Hang xac nhan khi ra Den Xanh de cong diem cong bang cho Eve neu Eve lua duoc
        self._h1_confirm_box = QFrame()
        self._h1_confirm_box.setStyleSheet("QFrame { background: #FFF9DB; border: 1.5px solid #080B33; }")
        cl1 = QHBoxLayout(self._h1_confirm_box)
        cl1.setContentsMargins(8, 4, 8, 4)
        cl1.setSpacing(6)
        q_lbl = QLabel("Bạn đứng cạnh sa bàn có kẹp kính không?")
        q_lbl.setStyleSheet("border: none; color: #080B33; font-weight: 700;")
        cl1.addWidget(q_lbl, stretch=1)
        self.btn_h1_eve_won = QPushButton("Có kẹp kính")
        self.btn_h1_eve_won.setStyleSheet(
            "QPushButton { background: #B00E37; color: #FFFFFF; border: 2px solid #080B33; "
            "padding: 4px 10px; font-weight: 800; }"
            "QPushButton:hover { background: #D61346; }"
        )
        self.btn_h1_eve_won.clicked.connect(lambda: self._resolve_h1_claim(True))
        self.btn_h1_clean_ok = QPushButton("Không ai che")
        self.btn_h1_clean_ok.setObjectName("SoftCobaltBtn")
        self.btn_h1_clean_ok.clicked.connect(lambda: self._resolve_h1_claim(False))
        cl1.addWidget(self.btn_h1_eve_won)
        cl1.addWidget(self.btn_h1_clean_ok)
        self._h1_confirm_box.setVisible(False)
        l1_v.addWidget(self._h1_confirm_box)
        self.hw_stack.addWidget(p_h1)

        # H2: Cam bien quang tro lam tay cam game
        p_h2 = QWidget()
        l2 = QHBoxLayout(p_h2)
        l2.setContentsMargins(0, 0, 0, 0)
        self.h2_lbl = QLabel("Cắm bo Bob, bật sẵn tia laser Alice, rồi xoay kính ngoài đời giữ vùng vàng 3 giây.")
        self.h2_lbl.setWordWrap(True)
        self.h2_lbl.setStyleSheet("font-weight: 700; color: #080B33;")
        self.h2_slider_lbl = QLabel("Thử góc: 45°")
        self.h2_slider_lbl.setStyleSheet("font-family: 'JetBrains Mono', monospace; font-size: 11px; font-weight: 800; color: #080B33;")
        self.h2_sim_slider = QSlider(Qt.Orientation.Horizontal)
        self.h2_sim_slider.setRange(0, 90)
        self.h2_sim_slider.setValue(45)
        self.h2_sim_slider.setFixedWidth(130)
        self.h2_sim_slider.setToolTip("Kéo thử khi chưa cắm cảm biến Bob thật")
        self.h2_sim_slider.valueChanged.connect(self._on_h2_sim_slider_changed)
        self.btn_h2_live = QPushButton("Đọc cảm biến")
        self.btn_h2_live.setCheckable(True)
        self.btn_h2_live.clicked.connect(self._toggle_h2_live)
        l2.addWidget(self.h2_lbl, stretch=1)
        l2.addWidget(self.h2_slider_lbl)
        l2.addWidget(self.h2_sim_slider)
        l2.addWidget(self.btn_h2_live)
        self.hw_stack.addWidget(p_h2)
        return w

    # ------------------------------------------------------------------
    # CHUYEN CHE DO & LOGIC GAME
    # ------------------------------------------------------------------
    def show_note(self, text: str):
        """Hien loi ngay trong tab Choi game (truoc day loi chi nam o tab Tao khoa)."""
        self.coach_bar.set_tip(text, badge="LƯU Ý")
        if self._active_mode == "hw":
            self.h1_lbl.setText(text)

    def save_running_score(self):
        """Ghi ky luc cua luot Sinh ton dang choi do (Choi lai, doi che do, dong app) thay vi bo mat."""
        if self._def_submode == "endless" and self._phase == "play" and self._score > 0 and not self._score_saved:
            self._score_saved = True
            self.high_score_recorded.emit(self._score, self._wave, self._def_submode)

    def _resume_defender(self):
        if self._phase != "play" or self._active_mode != "defender":
            return
        self._countdown = 3
        self.arena.paused = True
        self.arena.speech_left = "Chơi tiếp nhé!"
        self.arena.set_countdown("3")
        self._cd_timer.start()

    def set_tab_active(self, active: bool):
        if active:
            self.arena.t_l_pct = float(self.ctrl.t_l) * 100.0
            self.arena.t_q_pct = float(self.ctrl.t_q)
            if self._tab_paused:
                self._tab_paused = False
                self._resume_defender()  # dem nguoc 3-2-1 roi choi tiep dung cho cu
        if not active:
            if self._active_mode == "defender" and self._phase == "play":
                self._tab_paused = True
                self.arena.set_countdown("")
            self._spawn_timer.stop()
            self._cd_timer.stop()
            self._round_timer.stop()
            self._h2_timer.stop()
            self._stop_h2_live()
            self.arena.paused = True
        elif self._active_mode == "hw" and self._hw_submode == "h2":
            self._h2_timer.start()

    def set_high_scores(self, scores: List[dict]):
        self._high_scores = [s for s in (scores or []) if isinstance(s, dict)][:3]
        self._refresh_def_hud()

    def _set_defender_submode(self, sub: str):
        self.save_running_score()
        self._def_submode = "endless" if sub == "endless" else "campaign"
        self.btn_sub_campaign.blockSignals(True)
        self.btn_sub_endless.blockSignals(True)
        self.btn_sub_campaign.setChecked(self._def_submode == "campaign")
        self.btn_sub_endless.setChecked(self._def_submode == "endless")
        self.btn_sub_campaign.blockSignals(False)
        self.btn_sub_endless.blockSignals(False)
        self.reset_defender()

    def _select_game_mode(self, mode: str):
        self.save_running_score()
        self._tab_paused = False
        self._active_mode = mode
        log_event("GAME", f"mode={mode}")
        self._spawn_timer.stop()
        self._cd_timer.stop()
        self._round_timer.stop()
        self._h2_timer.stop()
        self._stop_h2_live()

        for m, btn in (("defender", self.btn_m_def), ("spy", self.btn_m_spy), ("hw", self.btn_m_hw)):
            btn.blockSignals(True)
            btn.setChecked(m == mode)
            btn.blockSignals(False)

        self.arena.clear_fx()
        self.arena.alarm_on = False
        self.arena.eve_busted = False
        self.arena.hidden_basis = False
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
            self.arena.speech_mid = "Chọn góc rồi bấm Thử rình tia!"
            self.stack.setCurrentIndex(1)
        else:
            self.stack.setCurrentIndex(2)
            self._set_hw_sub(self._hw_submode)
        self.refresh_coach_bar()
        self.arena.update()

    def refresh_coach_bar(self):
        if self._active_mode == "defender":
            if self._phase == "play":
                self.coach_bar.set_tip(
                    "Đang bắn tia: Ngọc xanh (+) -> bấm A  |  Ngọc vàng (×) -> bấm D  |  Đầy năng lượng -> Space (Quay chậm).",
                    badge="ĐANG CHƠI",
                )
            elif self._phase == "stamp":
                self.coach_bar.set_tip(
                    f"Đọc 2 số bên dưới: Lỗi <= {self.ctrl.t_q:.0f}% & Sáng >= {self.ctrl.t_l * 100:.0f}% -> Mở khóa | Sáng < 25% -> Báo vật cản | Còn lại -> Bắt Eve!",
                    badge="CHỌN KẾT LUẬN",
                )
            else:
                self.coach_bar.set_tip(
                    "Cách chơi: Ngọc xanh (+) bấm A, Ngọc vàng (×) bấm D để khớp kính Bob. Hứng đủ khóa rồi đoán kênh sạch hay có Eve!",
                    "Bắt đầu" if self._phase == "idle" else "",
                    self.start_defender_stage if self._phase == "idle" else None,
                    badge="CÁCH CHƠI",
                )
        elif self._active_mode == "spy":
            self.coach_bar.set_tip(
                "Cách chơi: Kéo góc kính (thử 0°, 22,5°, 45°) -> Xem đồng hồ Sáng L & Lỗi -> Bấm Thử rình tia xem có thoát không!",
                "Thử rình tia",
                self.run_spy_attempt,
                badge="LÀM EVE",
            )
        else:
            if self._hw_submode == "h1":
                if self.ctrl.hw_mode == "virtual":
                    self.coach_bar.set_tip(
                        "Đang ở Mô phỏng: vẫn bấm Bắn tia thử được; muốn chơi thật hãy bật Mạch ESP32 ở cột bên.",
                        "Bắn tia thử",
                        self._on_h1_run_clicked,
                        badge="MẠCH THẬT",
                    )
                else:
                    self.coach_bar.set_tip(
                        "1 bạn bí mật che tay hoặc kẹp kính vào khe giữa 2 hộp ESP32, rồi bấm Bắn tia thật!",
                        "Bắn tia thật",
                        self._on_h1_run_clicked,
                        badge="MẠCH THẬT",
                    )
            else:
                self.coach_bar.set_tip(
                    "Xoay phim phân cực ngoài đời (hoặc kéo thanh Thử góc xoay bên dưới) để đưa vạch đỏ vào vùng vàng giữ 3 giây!",
                    badge="GIỮ VÙNG SÁNG",
                )

    # --- CHE DO 1: NGUOI GAC TIA ---
    def reset_defender(self):
        self.save_running_score()
        self._tab_paused = False
        self._spawn_timer.stop()
        self._cd_timer.stop()
        self._round_timer.stop()
        self._stage_idx = 0
        self._wave = 1
        self._loop = 0
        self._hearts = 3
        self._score = 0
        self._eve_sneak_active = False
        self._eve_steal_count = 0
        self._prepare_defender_idle()

    def _stage_hidden(self) -> bool:
        return STAGES[self._stage_idx].hidden or self._loop >= 1

    def _stage_speed(self) -> float:
        return STAGES[self._stage_idx].speed * (1.0 + 0.10 * self._loop)

    def _prepare_defender_idle(self):
        st = STAGES[self._stage_idx]
        self._phase = "idle"
        self._bits = 0
        self._seen = 0
        self._combo = 0
        self._energy = 0.0
        self._countdown = 0
        self._trap_shown = False
        self._eve_sneak_active = False
        self._eve_steal_count = 0
        self._time_max = 30.0 if self._def_submode == "endless" else 24.0
        self._time_left = 0.0
        self._cd_timer.stop()
        self._round_timer.stop()
        self.arena.time_max = self._time_max
        self.arena.time_left = 0.0
        self.arena.paused = True
        self.arena.slot_item = "clean"
        self.arena.eve_active = False
        self.arena.eve_busted = False
        self.arena.alarm_on = False
        self.arena.hidden_basis = self._stage_hidden()
        self.arena.clear_fx()
        if self._def_submode == "endless":
            self.arena.speech_left = f"Sinh tồn · Wave {self._wave}"
            self.arena.speech_right = "Bấm Bắt đầu!"
            top_txt = f"  Kỷ lục #1: {self._high_scores[0]['score']} điểm" if self._high_scores else ""
            self.def_goal.setText(f"Chế độ Sinh tồn: Hứng tia giữ thời gian, thấy Eve lẻn vào bấm Quét Eve! [E].{top_txt}")
        else:
            self.arena.speech_left = f"Màn {st.num}: {st.name}"
            self.arena.speech_right = "Bấm Bắt đầu!"
            hid = "  Cơ sở photon bị ẩn, chỉ lộ khi bay gần!" if self._stage_hidden() else ""
            self.def_goal.setText(f"Màn {st.num} · {st.name}: Hứng đủ {st.target_bits} chìa khóa rồi kiểm tra kênh.{hid}")
        self.def_sub.setCurrentIndex(0)
        self.refresh_coach_bar()
        self._refresh_def_hud()

    def start_defender_stage(self):
        self.setFocus()
        self._score_saved = False
        st = STAGES[self._stage_idx]
        log_event("GAME", f"start submode={self._def_submode} stage={st.num}({st.name}) wave={self._wave}")
        self._phase = "play"
        self._bits = 0
        self._seen = 0
        self._combo = 0
        self._energy = 0.0
        self._trap_shown = False
        self._eve_sneak_active = False
        self._eve_steal_count = 0
        self._time_max = 30.0 if self._def_submode == "endless" else 24.0
        self._time_left = self._time_max
        self.arena.time_max = self._time_max
        self.arena.time_left = self._time_left
        self._spawn_timer.stop()
        self._round_timer.stop()
        self.arena.clear_fx()
        self.arena.slot_item = "clean"
        self.arena.eve_active = False
        self.arena.eve_busted = False
        self.arena.alarm_on = False
        self.arena.hidden_basis = self._stage_hidden()
        self.arena.speech_left = "Chuẩn bị..."
        self.arena.speech_right = "Xoay + hoặc ×!"
        self.arena.speech_mid = ""
        self.arena.paused = True
        self.def_sub.setCurrentIndex(1)
        self.refresh_coach_bar()
        self._refresh_def_hud()
        sub = "Cơ sở photon bị ẩn, chỉ lộ khi bay gần" if self._stage_hidden() else "Xoay kính Bob trùng cơ sở để hứng chìa khóa"
        loop_txt = f"  ·  VÒNG {self._loop + 1}" if self._loop > 0 else ""
        self.arena.show_banner(f"MÀN {st.num}: {st.name.upper()}{loop_txt}", sub)
        self._countdown = 3
        self.arena.set_countdown("3")
        SFX.play("click")
        self._cd_timer.start()

    def _countdown_step(self):
        if self._phase != "play":
            self._cd_timer.stop()
            self.arena.set_countdown("")
            return
        self._countdown -= 1
        if self._countdown > 0:
            self.arena.set_countdown(str(self._countdown))
            SFX.play("click")
            return
        self._cd_timer.stop()
        self.arena.set_countdown("BẮN!")
        QTimer.singleShot(520, lambda: self.arena.set_countdown("") if self._phase in ("play", "stamp", "done") else None)
        SFX.play("dial")
        self.arena.speech_left = "Đang bắn tia..."
        self.arena.paused = False
        self._spawn_next()
        gap = max(720, int(1120 - 45 * (self._wave if self._def_submode == "endless" else STAGES[self._stage_idx].num) - 70 * self._loop))
        self._spawn_timer.start(gap)
        self._round_timer.start()

    def _tick_round_timer(self):
        if self._phase != "play" or self.arena.paused:
            return
        self._time_left = max(0.0, self._time_left - 0.1)
        self.arena.time_left = self._time_left
        if self._time_left <= 0.0:
            self._round_timer.stop()
            self._spawn_timer.stop()
            self._hearts = max(0, self._hearts - 1)
            self._combo = 0
            self.arena.paused = True
            self.arena.pop(0.50, "HẾT GIỜ!", "#FF2E55", shake=5.0, flash=True)
            SFX.play("red_alarm")
            if self._def_submode == "endless" or self._hearts <= 0:
                self._end_endless_run("Hết giờ! Kết thúc lượt Sinh tồn.")
            else:
                self._phase = "done"
                self.def_res_lbl.setText("Hết giờ rồi! Bấm Màn tiếp để chơi lại nhanh hơn nhé.")
                self.btn_next_stage.setText("Thử lại")
                self.def_sub.setCurrentIndex(3)
                self._refresh_def_hud()

    def trigger_eve_sneak(self):
        if self._phase != "play" or self._eve_sneak_active:
            return
        self._eve_sneak_active = True
        self._eve_steal_count = 0
        self.arena.eve_active = True
        self.arena.eve_busted = False
        self.arena.eve_sneak_on = True
        self.arena.eve_steal_count = 0
        self.arena.speech_mid = "Hehe, lẻn vào trộm tia..."
        self.arena.ring(0.50, "#FF2E55", max_r=44.0)
        SFX.play("yellow_warn")
        self._refresh_def_hud()

    def scan_eve_now(self) -> bool:
        if self._active_mode != "defender" or self._phase != "play":
            return False
        if self._eve_sneak_active:
            self._eve_sneak_active = False
            self._eve_steal_count = 0
            self.arena.eve_sneak_on = False
            self.arena.eve_busted = True
            self.arena.alarm_on = True
            self.arena.jump_eve()
            self._score += 120
            self._best_score = max(self._best_score, self._score)
            self._time_left = min(self._time_max, self._time_left + 3.0)
            self.arena.time_left = self._time_left
            self.arena.burst(0.50, "#FF2E55", count=14)
            self.arena.ring(0.50, "#FFD43B", max_r=75.0)
            self.arena.pop(0.50, "BẮT QUẢ TANG EVE! +120", "#FFD43B", flash=True)
            self.arena.speech_mid = "Hự! Sao phát hiện nhanh thế!"
            SFX.play("green_ok")
            QTimer.singleShot(900, lambda: setattr(self.arena, "alarm_on", False))
            self._refresh_def_hud()
            return True
        self._combo = 0
        self.arena.pop(0.50, "Không có Eve!", "#9AA6E0")
        self._refresh_def_hud()
        return False

    def _end_endless_run(self, msg: str):
        self._phase = "done"
        self._spawn_timer.stop()
        self._round_timer.stop()
        self._eve_sneak_active = False
        self.arena.eve_sneak_on = False
        self.arena.paused = True
        if not self._score_saved:
            self._score_saved = True
            self.high_score_recorded.emit(self._score, self._wave, self._def_submode)
        top_str = " | ".join(f"#{i + 1}: {s['score']}" for i, s in enumerate(self._high_scores[:3]))
        extra = f" (Top 3: {top_str})" if top_str else ""
        self.def_res_lbl.setText(f"{msg} Điểm: {self._score} · Wave {self._wave}{extra}")
        self.btn_next_stage.setText("Chơi lại")
        self.def_sub.setCurrentIndex(3)
        self._refresh_def_hud()

    def activate_slow(self):
        """Lam cham thoi gian 3,5 giay va lo co so cua moi photon (can day thanh nang luong)."""
        if self._active_mode != "defender" or self._phase != "play" or self.arena.paused:
            return
        if self._energy < 99.9 or self.arena.slow_left > 0.0:
            return
        self._energy = 0.0
        self.arena.slow_left = 3.5
        self.arena.speech_right = "Thời gian chậm lại!"
        self.arena.ring(0.74, "#38BDF8", max_r=60.0)
        SFX.play("dial")
        self._refresh_def_hud()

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
        if self._def_submode == "endless":
            # Su kien bat ngo giua Wave
            if self._seen >= 4 and not self._eve_sneak_active and random.random() < 0.25:
                self.trigger_eve_sneak()
            if self._wave >= 2 and self.arena.storm_left <= 0.0 and random.random() < 0.14:
                self.arena.storm_left = 2.8
            ang = random.choice((0, 45, 90, 135))
            is_bonus = (self._seen % 5 == 0)
            is_glitch = self._eve_sneak_active and (self._seen % 2 == 0)
            spd = min(0.58, 0.34 + 0.03 * (self._wave - 1)) * (1.10 if is_bonus else 1.0)
            self.arena.spawn_photon("+" if ang in (0, 90) else "x", ang, speed=spd, bonus=is_bonus, eve_glitch=is_glitch)
            return

        if not self._trap_shown and self._seen >= 4 and st.item != "clean":
            self._trap_shown = True
            self.arena.slot_item = st.item
            if st.item == "obstacle":
                self.arena.speech_mid = "Vật cản che mất tia rồi!"
                QTimer.singleShot(2200, self._enter_defender_stamp)
                return
            else:
                self.trigger_eve_sneak()
                if st.num >= 4:
                    self.arena.storm_left = 2.6
        ang = random.choice((0, 45, 90, 135))
        is_bonus = (self._seen % 4 == 0)
        is_glitch = self._eve_sneak_active and (self._seen % 3 == 0)
        self.arena.spawn_photon("+" if ang in (0, 90) else "x", ang, speed=self._stage_speed() * (1.12 if is_bonus else 1.0), bonus=is_bonus, eve_glitch=is_glitch)

    def _on_photon_hit(self, basis: str, _ang: int, is_bonus: bool = False):
        if self._phase != "play":
            return
        if basis == "!":
            # Hat nhieu Eve bay qua ma chua bam Quet Eve!
            if self._eve_sneak_active:
                self._eve_steal_count += 1
                self.arena.eve_steal_count = self._eve_steal_count
                self.arena.pop(0.50, f"EVE TRỘM {self._eve_steal_count}/3!", "#FF2E55", shake=3.5)
                SFX.play("red_alarm")
                if self._eve_steal_count >= 3:
                    self._hearts = max(0, self._hearts - 1)
                    self._eve_sneak_active = False
                    self.arena.eve_sneak_on = False
                    self.arena.vignette("#FF2E55", 0.45)
                    if self._hearts <= 0:
                        self._end_endless_run("Eve đã lấy mất khóa!")
                        return
                self._refresh_def_hud()
            return
        if basis == self.arena.bob_basis:
            self._combo += 1
            self._streak_best = max(self._streak_best, self._combo)
            mult = min(4, 1 + self._combo // 2)
            gain_bits = 2 if is_bonus else 1
            self._bits += gain_bits
            gain_pts = (25 if is_bonus else 15) * mult
            self._score += gain_pts
            self._best_score = max(self._best_score, self._score)
            self._energy = min(100.0, self._energy + (34.0 if is_bonus else 22.0))
            if self._time_max > 0.0:
                self._time_left = min(self._time_max, self._time_left + 1.2)
                self.arena.time_left = self._time_left
            self.arena.jump_bob()
            self.arena.burst(0.74, "#FFD43B" if is_bonus else "#00E5A8", count=10 if is_bonus else 7)
            self.arena.ring(0.74, "#FFD43B" if is_bonus else "#00E5A8", max_r=44.0)
            pop_txt = f"+{gain_bits} KHÓA x{mult}!" if mult > 1 else f"+{gain_bits} KHÓA"
            self.arena.pop(0.74, pop_txt, "#FFD43B" if is_bonus else "#00E5A8")
            self.arena.pop(0.80, f"+{gain_pts}", "#FFFFFF")
            if self._combo in (3, 5, 8):
                self.arena.pop(0.50, f"CHUỖI {self._combo}!", "#FFD43B", flash=True)
                self.arena.ring(0.50, "#FFD43B", y_off=0.0, max_r=70.0)
            SFX.play("catch")
        else:
            self._combo = 0
            if self._time_max > 0.0:
                self._time_left = max(0.5, self._time_left - 1.5)
                self.arena.time_left = self._time_left
            self.arena.burst(0.74, "#9AA6E0", count=5)
            self.arena.ring(0.74, "#9AA6E0", max_r=34.0)
            self.arena.pop(0.74, "LỆCH KÍNH (50/50)", "#9AA6E0")
            self.arena.speech_right = "Lệch kính - bỏ qua!"
            SFX.play("split")
        self._refresh_def_hud()
        if self._def_submode == "endless":
            if self._bits >= 8:
                self._wave += 1
                self._bits = 0
                self._time_left = min(self._time_max, self._time_left + 8.0)
                self.arena.time_left = self._time_left
                self.arena.show_banner(f"WAVE {self._wave}!", "Tia nhanh hơn · Cẩn thận Eve lẻn vào!")
                SFX.play("green_ok")
                self._refresh_def_hud()
        elif self._bits >= STAGES[self._stage_idx].target_bits:
            self._enter_defender_stamp()

    def _enter_defender_stamp(self):
        if self._phase != "play":
            return
        self._spawn_timer.stop()
        self._cd_timer.stop()
        self._round_timer.stop()
        self._eve_sneak_active = False
        self.arena.eve_sneak_on = False
        self.arena.set_countdown("")
        self.arena.slow_left = 0.0
        self._phase = "stamp"
        self.arena.paused = True
        st = STAGES[self._stage_idx]
        self._verdict_viz.set_metrics(st.qber, self.ctrl.t_q, float(st.bright), self.ctrl.t_l * 100.0)
        self.def_report.setText(
            f"Lỗi {st.qber:.1f}% (<= {self.ctrl.t_q:.0f}%) · Sáng {st.bright}% (>= {self.ctrl.t_l * 100:.0f}%)  ·  [1] Mở khóa  [2] Vật cản  [3] Bắt Eve!"
        )
        self.arena.speech_right = "An toàn hay có Eve?"
        self.def_sub.setCurrentIndex(2)
        self.refresh_coach_bar()

    def submit_defender_stamp(self, chosen: str):
        if self._phase != "stamp":
            return
        self._phase = "done"
        st = STAGES[self._stage_idx]
        if chosen == st.verdict:
            self._score += 100
            log_event("GAME", f"verdict OK stage={st.num} chosen={chosen} score={self._score}")
            self._best_score = max(self._best_score, self._score)
            if st.verdict == "RED":
                self.arena.eve_busted = True
                self.arena.alarm_on = True
                self.arena.jump_eve()
                self.arena.burst(0.50, "#FF2E55", count=12)
                self.arena.ring(0.50, "#FF2E55", max_r=80.0)
                self.arena.speech_mid = "Hự! Bị phát hiện rồi!"
                SFX.play("red_alarm")
            elif st.verdict == "YELLOW":
                self.arena.ring(0.50, "#FFD43B", max_r=60.0)
                SFX.play("yellow_warn")
            else:
                self.arena.jump_bob()
                self.arena.burst(0.74, "#00E5A8", count=10)
                self.arena.ring(0.74, "#00E5A8", max_r=70.0)
                SFX.play("green_ok")
            rank = "Hạng S" if self._hearts == 3 else ("Hạng A" if self._hearts == 2 else "Hạng B")
            self.arena.pop(0.50, f"CHUẨN XÁC! ({rank})", "#00E5A8", flash=True)
            self.arena.show_stamp(rank.upper(), "#FFD43B" if self._hearts == 3 else "#00E5A8")
            self.arena.confetti_burst(34 if self._hearts == 3 else 20)
            self.def_res_lbl.setText(f"Chuẩn rồi ({rank})! {st.tip}")
        else:
            self._hearts = max(0, self._hearts - 1)
            log_event("GAME", f"verdict MISS stage={st.num} chosen={chosen} expected={st.verdict} hearts={self._hearts}")
            self._combo = 0
            self.arena.pop(0.50, "NHẦM RỒI!", "#FF2E55", shake=5.0, flash=True)
            self.arena.vignette("#FF2E55", 0.55)
            self.arena.show_stamp("NHẦM RỒI", "#FF2E55")
            SFX.play("red_alarm")
            self.def_res_lbl.setText(f"Gần đúng rồi! {st.tip}")
        last = len(STAGES) - 1
        self.btn_next_stage.setText("Chơi lại" if self._hearts <= 0 else ("Vòng mới →" if self._stage_idx >= last else "Màn tiếp →"))
        self.def_sub.setCurrentIndex(3)
        self.refresh_coach_bar()
        self._refresh_def_hud()

    def next_defender_stage(self):
        if self._hearts <= 0:
            self.reset_defender()
            return
        nxt = self._stage_idx + 1
        if nxt >= len(STAGES):
            self._loop += 1
            nxt = 0
        self._stage_idx = nxt
        self.start_defender_stage()

    def _refresh_def_hud(self):
        st = STAGES[self._stage_idx]
        if self._def_submode == "endless":
            self.def_title.setText(f"Wave {self._wave}")
            target_n = 8
        else:
            loop_txt = f" · Vòng {self._loop + 1}" if self._loop > 0 else ""
            self.def_title.setText(f"Màn {st.num}: {st.name}{loop_txt}")
            target_n = st.target_bits
        for i, lbl in enumerate(self._heart_lbls):
            lbl.setPixmap(get_sprite("heart" if i < self._hearts else "heart_empty", scale=1))
        self.def_bits.setText(f"Khóa: {self._bits}/{target_n}")
        top_sc = self._high_scores[0]["score"] if self._high_scores else self._best_score
        best_txt = f" · Kỷ lục: {top_sc}" if top_sc > 0 else ""
        self.def_score.setText(f"Điểm: {self._score}{best_txt}")
        self.arena.combo_count = self._combo
        self.arena.bits_done = self._bits
        self.arena.bits_target = target_n
        self.arena.stage_label = f"WAVE {self._wave}" if self._def_submode == "endless" else f"MÀN {st.num}"
        self.arena.energy = self._energy
        ready = self._energy >= 99.9 and self._phase == "play" and not self.arena.paused and self.arena.slow_left <= 0.0
        self.btn_slow.setEnabled(ready)
        self.btn_slow.setText("Làm chậm  [Space]" if ready else f"Nạp {int(self._energy)}%")
        if hasattr(self, "btn_scan_eve"):
            if self._eve_sneak_active:
                self.btn_scan_eve.setStyleSheet("background: #FF2E55; color: #FFFFFF; border: 2px solid #FFD43B; font-weight: 800;")
            else:
                clear_inline_style(self.btn_scan_eve)
        self.arena.update()

    # --- CHE DO 2: DOI VAI LAM PIXEL EVE ---
    @staticmethod
    def _spy_qber_of(deg: float) -> float:
        return eve_expected(deg)[0]  # cung cong thuc voi sa ban ao va Mini-Lab

    def _on_spy_angle_changed(self, v: int):
        deg = v / 10.0
        self.arena.eve_angle = deg
        self.arena.spy_qber = self._spy_qber_of(deg)
        self.arena.eve_busted = False
        self.arena.alarm_on = False
        self.spy_angle_lbl.setText(f"Góc Eve: {deg:g}°")
        if deg >= 87.0:
            self.arena.speech_mid = "Góc 90°: tia gần như tắt hẳn!"
        elif deg <= 3.0:
            self.arena.speech_mid = "Góc này dễ lệch tia chéo × lắm!"
        elif 18.0 <= deg <= 27.0:
            self.arena.speech_mid = "Góc 22,5°: lỗi thấp, nhưng sáng L tụt!"
        elif 40.0 <= deg <= 50.0:
            self.arena.speech_mid = "Góc 45°: QBER nhảy vọt, rất dễ lộ!"
        else:
            self.arena.speech_mid = f"Thử rình tia ở góc {deg:g}° xem!"
        self.arena.update()

    def run_spy_attempt(self):
        if not click_ok("spy_try", 450):
            return
        self._eve_attempts += 1
        deg = self.arena.eve_angle
        # Malus 2 lan loc + hao hut qua kinh, tinh chung 1 cho voi sa ban ao
        qber, l_exp = eve_expected(deg)
        mean_l = l_exp / 100.0
        l_pct = round(mean_l * 100.0)

        self.arena.eve_busted = True
        self.arena.alarm_on = True
        self.arena.spy_qber = qber
        self.arena.jump_eve()
        self.arena.burst(0.50, "#FF2E55", count=12)
        self.arena.ring(0.50, "#FF2E55", max_r=80.0)
        self.arena.vignette("#FF2E55", 0.45)
        SFX.play("red_alarm")
        tq_thr = float(self.ctrl.t_q)
        tl_thr = float(self.ctrl.t_l)
        tl_pct = round(tl_thr * 100.0)
        # Do lo = muc vuot nguong cao nhat (100% la vua cham nguong bi bat). Thap hon la gian hon.
        expose = max(qber / max(0.1, tq_thr), tl_thr / max(0.05, mean_l)) * 100.0
        # Goc lam tia toi hon 40% bi coi la vat che (Den Vang), khong tinh la rinh thanh cong
        if mean_l >= 0.40 and (self._spy_best is None or expose < self._spy_best):
            self._spy_best = expose
            self._spy_best_deg = deg
            self.arena.pop(0.30, "KỶ LỤC ÍT LỘ NHẤT!", "#FFD43B")
        if mean_l < 0.40:
            self.spy_status.setText(f"HỎNG KẾ HOẠCH! Ở {deg:g}°, tia chỉ còn {l_pct}% nên máy tưởng có vật che (Đèn Vàng) và dừng luôn!")
            self.arena.speech_mid = "Tối quá, chẳng rình được gì!"
        elif qber > tq_thr:
            self.spy_status.setText(f"BỊ TÓM! Ở {deg:g}°, tỉ lệ lỗi nhảy lên {qber:.1f}% (> {tq_thr:.0f}%). Còi báo động hú ngay!")
            self.arena.speech_mid = f"Lộ lỗi {qber:.0f}% rồi!"
        elif mean_l < tl_thr:
            self.spy_status.setText(f"BỊ TÓM! Lỗi chỉ {qber:.1f}% tưởng thoát, nhưng độ sáng tụt còn {l_pct}% (< {tl_pct}%)!")
            self.arena.speech_mid = f"Tụt sáng {l_pct}% vẫn bị tóm!"
        else:
            self.spy_status.setText(f"BỊ TÓM! Độ sáng trung bình 2 cơ sở chỉ còn {l_pct}% (< {tl_pct}%) - không thể trộm không dấu vết!")
            self.arena.speech_mid = "Không giấu nổi dấu vết!"
        self.arena.pop(0.50, "TIA BỊ TẮT!" if mean_l < 0.40 else "BỊ BẮT QUẢ TANG!", "#FF2E55", shake=4.5, flash=True)
        # Ghi ban do nhiet & cap nhat 3 nhiem vu trinh sat
        self.arena.spy_tried[int(round(deg * 10))] = (qber, float(l_pct))
        prev_n = len(self._spy_missions)
        if deg <= 3.0 or deg >= 87.0:
            self._spy_missions.add("edge")
        if 40.0 <= deg <= 50.0:
            self._spy_missions.add("mid45")
        if 18.0 <= deg <= 27.0:
            self._spy_missions.add("blind225")
        if hasattr(self, "spy_missions_lbl"):
            m_e = "✓" if "edge" in self._spy_missions else " "
            m_45 = "✓" if "mid45" in self._spy_missions else " "
            m_22 = "✓" if "blind225" in self._spy_missions else " "
            self.spy_missions_lbl.setText(
                f"[{m_e}] 0° hoặc 90° (Lộ rõ)  ·  [{m_45}] 45° (Lỗi cao)  ·  [{m_22}] 22,5° (Điểm mù)"
            )
        if prev_n < 3 and len(self._spy_missions) == 3:
            self.arena.confetti_burst(32)
            self.arena.show_stamp("HIỂU RÕ BẪY 22,5°", "#00E5A8")

        extra = f"  |  Lần thử: {self._eve_attempts}"
        if self._spy_best is not None:
            extra += f"  |  Góc ít lộ nhất: {self._spy_best_deg:g}°"
        self.spy_status.setText(self.spy_status.text() + extra)

    # --- CHE DO 3: GAME RIENG CHO MACH ESP32 THAT (H1 + H2) ---
    def stop_hardware_monitors(self):
        """Giai phong cong COM ngay lap tuc khi app can do, nap firmware hay tao khoa."""
        self._stop_h2_live()

    def _has_local_bob_hw(self) -> bool:
        if self.ctrl.hw_mode != "real":
            return True
        if self.ctrl.role == "Bob":
            return bool(self.ctrl.com_port and not self.ctrl.com_port.startswith("("))
        win = self.window()
        return bool(str(getattr(win, "_detected_bob_port", "") or "").strip())

    def _on_ctrl_busy(self, busy: bool, _task: str):
        if hasattr(self, "btn_run_h1"):
            self.btn_run_h1.setEnabled(not busy)
            self.btn_run_h1.setText("Đang đo..." if busy else "Bắn tia thật")
        if hasattr(self, "btn_h2_live"):
            self.btn_h2_live.setEnabled(not busy)
            self.btn_h2_live.setVisible(self._has_local_bob_hw() or self.ctrl.hw_mode != "real")
        if busy:
            self._stop_h2_live()
        elif self._hw_h1_awaiting and self.ctrl.last_channel_status == "IDLE":
            self._hw_h1_awaiting = False

    def _on_h1_run_clicked(self):
        if self.ctrl.is_busy() or not click_ok("hw_h1_run", 1500):
            return
        self._stop_h2_live()
        self._h1_confirm_box.setVisible(False)
        self._hw_h1_awaiting = True
        self.arena.slot_item = "clean"
        self.arena.eve_active = False
        self.arena.eve_busted = False
        self.arena.alarm_on = False
        self.arena.speech_left = "Đang bắn tia thật..."
        self.arena.speech_right = "Đang đọc cảm biến..."
        self.arena.hw_h1_title = "ĐANG ĐO THẬT"
        self.arena.hw_h1_detail = "Đang chạy 36 lượt BB84..."
        self.arena.hw_h1_color = "#FFD43B"
        self.arena.update()
        self.request_real_esp_round.emit()

    def _resolve_h1_claim(self, eve_put_lens: bool):
        self._h1_confirm_box.setVisible(False)
        if eve_put_lens:
            self._hw_eve_pts += 1
            self.h1_lbl.setText("Eve lừa được hệ thống! Đội Eve +1 điểm.")
            SFX.play("yellow_warn")
        else:
            self.h1_lbl.setText("Đúng là kênh sạch! Tiếp tục hiệp mới.")
            SFX.play("green_ok")
        self.hw_score_lbl.setText(f"Bảo vệ {self._hw_def_pts} - {self._hw_eve_pts} Eve")

    def _set_hw_sub(self, sub: str):
        self._hw_submode = sub
        self.btn_h1.setChecked(sub == "h1")
        self.btn_h2.setChecked(sub == "h2")
        self.hw_stack.setCurrentIndex(0 if sub == "h1" else 1)
        if sub == "h1":
            self._h2_timer.stop()
            self._stop_h2_live()
            self._h1_confirm_box.setVisible(False)
            self._hw_h1_awaiting = False
            self.arena.mode = "hw_h1"
            self.arena.paused = True
            self.arena.slot_item = "clean"
            self.arena.eve_active = False
            self.arena.eve_busted = False
            self.arena.alarm_on = False
            self.arena.speech_left = "Sẵn sàng bắn tia!"
            self.arena.speech_right = "Bob đang chờ đo..."
            self.arena.hw_h1_title = "MẠCH ESP32 THẬT"
            self.arena.hw_h1_detail = "Bấm 'Bắn tia thật' ở dưới"
            self.arena.hw_h1_color = "#00E5A8"
            self.hw_score_lbl.setText(f"Bảo vệ {self._hw_def_pts} - {self._hw_eve_pts} Eve")
        else:
            self.arena.mode = "hw_target"
            self._apply_h2_goal()
            has_bob = self._has_local_bob_hw()
            self.btn_h2_live.setVisible(has_bob)
            if not has_bob:
                self.h2_lbl.setText("Bo Bob không cắm trên máy này - kéo thanh Thử góc bên phải để chơi thử.")
            self._h2_timer.start()
        self.refresh_coach_bar()
        self.arena.update()

    def _on_real_channel_result(self, info: dict):
        if self._active_mode != "hw" or self._hw_submode != "h1" or not self._hw_h1_awaiting:
            return
        self._hw_h1_awaiting = False
        st = str(info.get("status", "GREEN"))
        q = float(info.get("qber", 0.0))
        l_pct = min(100, round(float(info.get("mean_l", 0.0)) * 100.0))
        if st == "RED":
            self._h1_confirm_box.setVisible(False)
            self._hw_def_pts += 1
            self.arena.eve_active = True
            self.arena.eve_busted = True
            self.arena.alarm_on = True
            self.arena.speech_left = "Bắt được kẻ nghe lén!"
            self.arena.speech_right = f"Lỗi {q:.1f}% · Sáng {l_pct}%"
            self.arena.hw_h1_title = "ĐÈN ĐỎ · CÓ EVE"
            self.arena.hw_h1_detail = f"Lỗi {q:.1f}% · Sáng {l_pct}%"
            self.arena.hw_h1_color = "#FF2E55"
            self.h1_lbl.setText(f"Bắt được Eve thật (Lỗi {q:.1f}% · Sáng {l_pct}%) - Đội Bảo vệ +1 điểm.")
            self.arena.pop(0.50, "BẮT ĐƯỢC EVE!", "#FF2E55", shake=4.0, flash=True)
        elif st == "YELLOW":
            self._h1_confirm_box.setVisible(False)
            self.arena.slot_item = "obstacle"
            self.arena.eve_active = False
            self.arena.alarm_on = False
            self.arena.speech_left = "Tia bị che rồi!"
            self.arena.speech_right = f"Còn {l_pct}% sáng"
            self.arena.hw_h1_title = "ĐÈN VÀNG · VẬT CẢN"
            self.arena.hw_h1_detail = f"Sáng {l_pct}% - không báo nhầm"
            self.arena.hw_h1_color = "#FFD43B"
            self.h1_lbl.setText(f"Phát hiện tay che tia (Sáng {l_pct}%) - Không báo nhầm sang Eve.")
            self.arena.pop(0.50, "TAY CHE TIA!", "#FFD43B", flash=True)
        else:
            self.arena.slot_item = "clean"
            self.arena.eve_active = False
            self.arena.alarm_on = False
            self.arena.speech_left = "Tia sạch rõ nét!"
            self.arena.speech_right = f"Lỗi {q:.1f}% · Sáng {l_pct}%"
            self.arena.hw_h1_title = "ĐÈN XANH · SẠCH"
            self.arena.hw_h1_detail = f"Lỗi {q:.1f}% · Sáng {l_pct}%"
            self.arena.hw_h1_color = "#00E5A8"
            self.h1_lbl.setText(f"Kênh sạch (Lỗi {q:.1f}% · Sáng {l_pct}%). Hỏi bạn đứng cạnh sa bàn xem có kẹp kính không.")
            self._h1_confirm_box.setVisible(True)
            self.arena.pop(0.50, "KÊNH SẠCH!", "#00E5A8", flash=True)
        self.hw_score_lbl.setText(f"Bảo vệ {self._hw_def_pts} - {self._hw_eve_pts} Eve")
        self.arena.update()
        log_event("GAME", f"H1 result status={st} qber={q:.2f} l_pct={l_pct} score={self._hw_def_pts}-{self._hw_eve_pts}")

    def _apply_h2_goal(self):
        # Phai xoay kinh that su roi moi tinh gio: dung san trong vung vang khong duoc cong diem
        self._h2_moved = False
        name, lo, hi = self._h2_goals[self._h2_idx % len(self._h2_goals)]
        self.arena.hw_target_min = lo
        self.arena.hw_target_max = hi
        self._hw_hold_ms = 0
        self.arena.hw_hold_ratio = 0.0
        self.h2_lbl.setText(f"Nhiệm vụ: {name} trong 3 giây! Xoay kính để bắt đầu tính giờ.")
        self.hw_score_lbl.setText(f"Điểm xoay kính: {self._hw_score_h2}")

    def _on_h2_sim_slider_changed(self, v: int):
        if hasattr(self, "h2_slider_lbl"):
            self.h2_slider_lbl.setText(f"Thử góc: {v}°")
        self._update_h2_brightness((math.cos(math.radians(v)) ** 2) * 100.0)

    def _update_h2_brightness(self, pct: float):
        if self._h2_ref_pct is None or abs(pct - self._h2_ref_pct) >= 3.0:
            self._h2_moved = self._h2_moved or self._h2_ref_pct is not None
            self._h2_ref_pct = pct
        self.arena.hw_bright_pct = max(0.0, min(100.0, pct))
        self.arena.update()

    def _toggle_h2_live(self, _on: bool):
        if not click_ok("hw_h2_toggle", 500):
            self.btn_h2_live.blockSignals(True)
            self.btn_h2_live.setChecked(self._hw_live is not None)
            self.btn_h2_live.blockSignals(False)
            return
        if self._hw_live is not None:
            self._stop_h2_live()
            return
        if self.ctrl.is_busy():
            self.btn_h2_live.blockSignals(True)
            self.btn_h2_live.setChecked(False)
            self.btn_h2_live.blockSignals(False)
            self.h2_lbl.setText("Đang có phiên đo chạy trên mạch, chờ xong rồi bật lại.")
            return
        if not self.ctrl.com_port or self.ctrl.com_port.startswith("("):
            self.btn_h2_live.blockSignals(True)
            self.btn_h2_live.setChecked(False)
            self.btn_h2_live.blockSignals(False)
            self.h2_lbl.setText("Chưa cắm bo Bob ESP32 - bạn vẫn kéo thanh trượt thử trước được.")
            return
        self._hw_live = LiveLdrMonitorWorker(self.ctrl.com_port, virtual_cfg=None, parent=self)
        self._hw_live.adc_sample.connect(self._on_h2_adc_sample)
        self._hw_live.error_occurred.connect(self._on_h2_error)
        self._hw_live.start()
        self.arena.hw_is_live = True
        self.btn_h2_live.blockSignals(True)
        self.btn_h2_live.setChecked(True)
        self.btn_h2_live.setText("Dừng đọc LDR")
        self.btn_h2_live.blockSignals(False)

    def _on_h2_error(self, err: str):
        self._stop_h2_live()
        self.h2_lbl.setText(f"Chưa đọc được cảm biến ({err}). Kiểm tra cáp USB hoặc cổng COM đang bận.")

    def _stop_h2_live(self):
        if self._hw_live is not None:
            w = self._hw_live
            self._hw_live = None
            for sig in (w.adc_sample, w.error_occurred):
                try:
                    sig.disconnect()
                except TypeError:
                    pass
            w.stop()
            retire_thread(w)
        self.arena.hw_is_live = False
        self.btn_h2_live.blockSignals(True)
        self.btn_h2_live.setChecked(False)
        self.btn_h2_live.setText("Đọc cảm biến")
        self.btn_h2_live.blockSignals(False)

    def _on_h2_adc_sample(self, adc: int):
        i_dark = float(self.ctrl.i_dark_session or 2960.0)
        adc_bright = 350.0
        cal = self.ctrl.calib_2d or {}
        per_bob = cal.get("per_bob_angle") or {}
        brights = [float(v["i_bright_raw"]) for v in per_bob.values() if v.get("i_bright_raw")]
        if not brights:  # bang hieu chuan doi cu
            old = cal.get("by_basis") or {}
            brights = [float(old[k]["bright"]) for k in ("+", "x") if k in old and "bright" in old[k]]
        if brights:
            adc_bright = sum(brights) / len(brights)
        span = i_dark - adc_bright
        if abs(span) < 50.0:
            span = 1500.0 if i_dark >= 1000.0 else -1500.0
        pct = max(0.0, min(100.0, (i_dark - float(adc)) / span * 100.0))
        self._update_h2_brightness(pct)

    def _tick_h2(self):
        if self._h2_moved and self.arena.hw_target_min <= self.arena.hw_bright_pct <= self.arena.hw_target_max:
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
            if key in (Qt.Key.Key_W, Qt.Key.Key_Up):
                self.set_bob_basis("x" if self.arena.bob_basis == "+" else "+")
                return True
            if key == Qt.Key.Key_Space:
                self.activate_slow()
                return True
            if key == Qt.Key.Key_E:
                self.scan_eve_now()
                return True
        elif self._active_mode == "defender" and self._phase == "idle":
            if key == Qt.Key.Key_Space:
                self.start_defender_stage()
                return True
        elif self._active_mode == "defender" and self._phase == "done":
            if key == Qt.Key.Key_Space:
                self.next_defender_stage()
                return True
        elif self._active_mode == "defender" and self._phase == "stamp":
            if key == Qt.Key.Key_1:
                self.submit_defender_stamp("GREEN")
                return True
            if key == Qt.Key.Key_2:
                self.submit_defender_stamp("YELLOW")
                return True
            if key == Qt.Key.Key_3:
                self.submit_defender_stamp("RED")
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

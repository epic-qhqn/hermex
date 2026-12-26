"""Sa ban quang hoc 2D 60 FPS (2 vong kinh xoay Alice/Bob + hat photon bay + hieu ung Game BB84)."""
import math
import random
import time
from dataclasses import dataclass
from typing import List, Optional

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PyQt6.QtWidgets import QSizePolicy, QWidget

from ..core.qkd_engine import DEFAULT_LASER_PWM, pwm_to_visual_brightness


def _shortest_angle_step(cur: float, target: float, factor: float = 0.28) -> float:
    """Noi suy muot goc quay ve dich."""
    diff = target - cur
    if abs(diff) < 0.25:
        return target
    return cur + diff * factor


@dataclass
class _BenchPhoton:
    """Hat photon bay trong Che do Game hoac Che do Thuc hanh."""
    t: float              # vi tri chuan hoa [0..1] tu Alice -> LDR (game: x tuong doi)
    speed: float          # toc do /s
    angle_deg: int
    basis: str            # "+" | "x"
    bit: int
    is_split: bool = False
    offset_y: float = 0.0
    vy: float = 0.0
    alpha: float = 1.0
    judged: bool = False
    matched: Optional[bool] = None
    eve_tinted: bool = False


@dataclass
class _FloatingPop:
    """Chu / hieu ung vuong no bat ra tren Sa ban 2D."""
    x_norm: float
    y_off: float
    text: str
    color: QColor
    life: float = 1.0
    box_only: bool = False


class OpticalBench2DWidget(QWidget):
    """Sa ban 2D sac net khong bo goc: Laser -> Alice -> Khe giua -> Bob -> Cam bien LDR."""

    photon_hit_bob = pyqtSignal(int, str, int, bool)  # angle_deg, basis, bit, eve_tinted
    slot_clicked = pyqtSignal(str)  # khi user click truc tiep vao khe giua
    component_clicked = pyqtSignal(str)  # laser | alice | slot | bob | ldr

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(380, 180)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)

        # Trang thai Sa ban thuc hanh
        self._active_role: str = "Alice"
        self._target_alice_deg: Optional[float] = None
        self._cur_alice_deg: float = 0.0
        self._target_bob_deg: Optional[float] = None
        self._cur_bob_deg: float = 0.0
        self._laser_pwm: int = DEFAULT_LASER_PWM
        self._channel_state: str = "IDLE"   # IDLE | GREEN | YELLOW | RED
        self._channel_item: str = "clean"   # clean | plastic | obstacle | eve_22.5 | eve_45 | ...
        self._mean_l: Optional[float] = None
        self._phase: float = 0.0

        # Trang thai Che do Game
        self._game_mode: bool = False
        self._game_paused: bool = True
        self._game_photons: List[_BenchPhoton] = []
        self._pops: List[_FloatingPop] = []
        self._shake_amp: float = 0.0
        self._flash_col: Optional[QColor] = None
        self._flash_alpha: float = 0.0
        self._bob_game_basis: str = "+"     # "+" (0 deg) | "x" (45 deg)
        self._hover_slot: bool = False
        self._slot_rect = QRectF()

        # Animation tuong tac nhe + cache nen tinh chong lag may yeu
        self._slot_drop_y: float = 0.0
        self._dial_pulse_a: float = 0.0
        self._dial_pulse_b: float = 0.0
        self._sifting_bits: List[str] = []  # "keep" | "drop" | "err" (toi da 36 o)
        self._bg_cache: Optional[QPixmap] = None
        self._last_tick_t: float = time.perf_counter()

        # Lop truc quan hoa D4 + B3 (khong dung them QTimer rieng)
        self._adc_pairs: List[tuple] = []  # (adc_light, adc_dark), toi da 28 mau
        self._lan_packets: List[dict] = []  # {t: 0..1, dir: 1|-1, tag: str, col: str}
        self._calib_banner_text: str = ""
        self._calib_banner_prog: float = -1.0  # -1 = an
        self._part_rects: dict = {}
        self._hover_part: str = ""
        self._pinned_part: str = ""

        self._timer = QTimer(self)
        self._timer.setInterval(16)  # mac dinh 60 FPS muot theo dt thuc
        self._timer.timeout.connect(self._tick)

    def set_fps_mode(self, low_power: bool):
        self._timer.setInterval(33 if low_power else 16)

    def resizeEvent(self, ev):
        self._bg_cache = None
        super().resizeEvent(ev)

    def showEvent(self, ev):
        super().showEvent(ev)
        self._last_tick_t = time.perf_counter()
        if not self._timer.isActive():
            self._timer.start()

    def hideEvent(self, ev):
        self._timer.stop()
        super().hideEvent(ev)

    # ------------------------------------------------------------------
    # API DIEU KHIEN SA BAN
    # ------------------------------------------------------------------
    def set_active_role(self, role: str):
        self._active_role = role
        self.update()

    def set_angle(self, role: str, angle: Optional[int]):
        if role == "Alice":
            if angle is not None and self._target_alice_deg != float(angle):
                self._dial_pulse_a = 1.0
            self._target_alice_deg = float(angle) if angle is not None else None
        else:
            if angle is not None and self._target_bob_deg != float(angle):
                self._dial_pulse_b = 1.0
            self._target_bob_deg = float(angle) if angle is not None else None
        self.update()

    def push_sifting_bit(self, state: str):
        """Them 1 o bit vao dai Sifting mini o day sa ban ('keep'|'drop'|'err')."""
        self._sifting_bits.append(state)
        if len(self._sifting_bits) > 36:
            self._sifting_bits = self._sifting_bits[-36:]
        self.update()

    def clear_sifting_bits(self):
        self._sifting_bits.clear()
        self.update()

    def push_adc_pair(self, adc_light: int, adc_dark: int):
        """Them 1 cap mau ADC_light / ADC_dark cho bieu do dao dong mini ben trong 2D."""
        self._adc_pairs.append((max(0, min(4095, int(adc_light))), max(0, min(4095, int(adc_dark)))))
        if len(self._adc_pairs) > 28:
            self._adc_pairs = self._adc_pairs[-28:]
        self.update()

    def clear_adc_samples(self):
        self._adc_pairs.clear()
        self.update()

    def push_lan_packet(self, kind: str):
        """Ban 1 goi tin nho tren duong truyen Wi-Fi/LAN phia tren de tach bach voi tia quang."""
        meta = {
            "CALIB": ("Hiệu chuẩn", 1, "#38BDF8"),
            "BASE": ("Cơ sở +/×", -1, "#FFD43B"),
            "SIFT": ("Sifting", 1, "#00E5A8"),
            "PARITY": ("Parity", 1, "#8F9BFF"),
            "AES": ("AES-256", 1, "#00E5A8"),
        }.get(str(kind).upper(), (str(kind), 1, "#FFD43B"))
        self._lan_packets.append({"t": 0.0, "label": meta[0], "dir": meta[1], "col": meta[2]})
        if len(self._lan_packets) > 2:
            self._lan_packets = self._lan_packets[-2:]
        self.update()

    def set_calib_banner(self, text: str, progress: float = -1.0):
        self._calib_banner_text = text or ""
        self._calib_banner_prog = float(progress)
        self.update()

    def set_laser_pwm(self, pwm: int):
        self._laser_pwm = max(0, min(255, int(pwm)))
        self.update()

    def set_channel_state(self, state: str, mean_l: Optional[float] = None):
        self._channel_state = (state or "IDLE").upper()
        self._mean_l = mean_l
        self.update()

    def set_channel_item(self, item: str):
        new_item = item or "clean"
        if new_item != self._channel_item:
            self._slot_drop_y = -34.0
        self._channel_item = new_item
        self.update()

    def reset_bench(self):
        self._target_alice_deg = None
        self._target_bob_deg = None
        self._channel_state = "IDLE"
        self._mean_l = None
        self.update()

    # ------------------------------------------------------------------
    # API CHE DO GAME
    # ------------------------------------------------------------------
    def set_game_mode(self, enabled: bool):
        self._game_mode = bool(enabled)
        if not enabled:
            self._game_photons.clear()
            self._pops.clear()
            self._game_paused = True
        else:
            self._target_alice_deg = 0.0
            self._target_bob_deg = 0.0 if self._bob_game_basis == "+" else 45.0
        self.update()

    def set_game_paused(self, paused: bool):
        self._game_paused = bool(paused)

    def set_bob_game_basis(self, basis: str):
        self._bob_game_basis = "x" if basis in ("x", "×") else "+"
        self._target_bob_deg = 45.0 if self._bob_game_basis == "x" else 0.0
        self.update()

    def spawn_game_photon(
        self,
        angle_deg: int,
        basis: str,
        bit: int,
        speed: float = 0.42,
        eve_tinted: bool = False,
    ):
        norm_basis = "x" if basis in ("x", "×") else "+"
        self._target_alice_deg = float(angle_deg)
        self._game_photons.append(
            _BenchPhoton(
                t=0.0,
                speed=speed,
                angle_deg=int(angle_deg),
                basis=norm_basis,
                bit=int(bit),
                eve_tinted=eve_tinted,
            )
        )
        self.update()

    def clear_game_entities(self):
        self._game_photons.clear()
        self._pops.clear()
        self._shake_amp = 0.0
        self._flash_alpha = 0.0
        self.update()

    def trigger_effect(self, text: str, color_hex: str, shake: float = 0.0, flash: bool = False, x_norm: float = 0.72):
        col = QColor(color_hex)
        self._pops.append(_FloatingPop(x_norm=x_norm, y_off=-32.0, text=text, color=col, life=1.0))
        if shake > 0.0:
            self._shake_amp = max(self._shake_amp, shake)
        if flash:
            self._flash_col = QColor(col)
            self._flash_alpha = 0.38
        self.update()

    # ------------------------------------------------------------------
    # ANIMATION 60 FPS
    # ------------------------------------------------------------------
    def _tick(self):
        now = time.perf_counter()
        dt = min(0.05, max(0.004, now - self._last_tick_t))
        self._last_tick_t = now
        dirty = False
        lerp_f = min(1.0, dt * 15.0)

        if self._target_alice_deg is not None and abs(self._cur_alice_deg - self._target_alice_deg) > 0.1:
            self._cur_alice_deg = _shortest_angle_step(self._cur_alice_deg, self._target_alice_deg, lerp_f)
            dirty = True
        if self._target_bob_deg is not None and abs(self._cur_bob_deg - self._target_bob_deg) > 0.1:
            self._cur_bob_deg = _shortest_angle_step(self._cur_bob_deg, self._target_bob_deg, lerp_f)
            dirty = True

        # Hat sang chay muot theo dt thuc (khong phu thuoc FPS may yeu/manh)
        if not self._game_mode:
            if self._target_alice_deg is not None or self._channel_state != "IDLE" or self._laser_pwm > 0:
                self._phase = (self._phase + 0.45 * dt) % 1.0
                dirty = True
        else:
            if not self._game_paused:
                alive: List[_BenchPhoton] = []
                new_splits: List[_BenchPhoton] = []
                blocked = (self._channel_state == "YELLOW") or (self._channel_item == "obstacle")

                for ph in self._game_photons:
                    ph.t += ph.speed * dt
                    ph.offset_y += ph.vy * dt
                    if ph.is_split:
                        ph.alpha = max(0.0, ph.alpha - 1.35 * dt)
                        if ph.alpha > 0.02 and ph.t < 1.12:
                            alive.append(ph)
                        continue

                    # Cham vat can giua khe (t ~ 0.35)
                    if blocked and ph.t >= 0.34 and not ph.judged:
                        ph.judged = True
                        self._pops.append(
                            _FloatingPop(x_norm=0.50, y_off=-24.0, text="BỊ CHE!", color=QColor("#FFD43B"))
                        )
                        continue

                    # Cham kinh Bob (vi tri chuan hoa t = 0.72 so voi Alice=0.0 -> LDR=1.0)
                    if not ph.judged and ph.t >= 0.72:
                        ph.judged = True
                        matched = (ph.basis == self._bob_game_basis)
                        ph.matched = matched
                        self.photon_hit_bob.emit(ph.angle_deg, ph.basis, ph.bit, ph.eve_tinted)
                        if matched:
                            self._pops.append(
                                _FloatingPop(x_norm=0.73, y_off=-28.0, text="", color=QColor("#00E5A8"), box_only=True)
                            )
                        else:
                            # Hieu ung vo doi 50/50 (Chong chap luong tu)
                            for dir_y in (-68.0, 68.0):
                                new_splits.append(
                                    _BenchPhoton(
                                        t=0.73,
                                        speed=0.28,
                                        angle_deg=ph.angle_deg,
                                        basis=ph.basis,
                                        bit=ph.bit,
                                        is_split=True,
                                        vy=dir_y,
                                        alpha=0.92,
                                        eve_tinted=ph.eve_tinted,
                                    )
                                )
                            continue

                    if ph.t < 1.0:
                        alive.append(ph)
                self._game_photons = alive + new_splits
                dirty = True

        if self._pops:
            kept: List[_FloatingPop] = []
            for pop in self._pops:
                pop.life -= 1.35 * dt
                pop.y_off -= 22.0 * dt
                if pop.life > 0.0:
                    kept.append(pop)
            self._pops = kept
            dirty = True

        if self._shake_amp > 0.1:
            self._shake_amp *= math.pow(0.02, dt)
            dirty = True
        else:
            self._shake_amp = 0.0

        if self._flash_alpha > 0.01:
            self._flash_alpha = max(0.0, self._flash_alpha - 1.4 * dt)
            dirty = True

        if abs(self._slot_drop_y) > 0.4:
            self._slot_drop_y *= math.pow(0.002, dt)
            dirty = True
        else:
            self._slot_drop_y = 0.0

        if self._dial_pulse_a > 0.02:
            self._dial_pulse_a = max(0.0, self._dial_pulse_a - 2.8 * dt)
            dirty = True
        if self._dial_pulse_b > 0.02:
            self._dial_pulse_b = max(0.0, self._dial_pulse_b - 2.8 * dt)
            dirty = True

        if self._lan_packets:
            alive_pk = []
            for pk in self._lan_packets:
                pk["t"] += 0.85 * dt
                if pk["t"] < 1.0:
                    alive_pk.append(pk)
            self._lan_packets = alive_pk
            dirty = True

        if dirty:
            self.update()

    # ------------------------------------------------------------------
    # TUONG TAC CHUOT LEN TUNG BO PHAN SA BAN (D3)
    # ------------------------------------------------------------------
    def _hit_part(self, pos) -> str:
        for name in ("slot", "alice", "bob", "laser", "ldr"):
            r = self._part_rects.get(name)
            if r is not None and r.contains(pos):
                return name
        return ""

    def leaveEvent(self, ev):
        if self._hover_part or self._hover_slot:
            self._hover_part = ""
            self._hover_slot = False
            self.update()
        super().leaveEvent(ev)

    def mouseMoveEvent(self, ev):
        part = "" if self._game_mode else self._hit_part(ev.position())
        over_slot = self._slot_rect.contains(ev.position())
        if part != self._hover_part or over_slot != self._hover_slot:
            self._hover_part = part
            self._hover_slot = over_slot
            self.setCursor(Qt.CursorShape.PointingHandCursor if part else Qt.CursorShape.ArrowCursor)
            self.update()
        super().mouseMoveEvent(ev)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton:
            if self._slot_rect.contains(ev.position()):
                self._pinned_part = ""
                self.slot_clicked.emit(self._channel_item)
                self.component_clicked.emit("slot")
            elif not self._game_mode:
                part = self._hit_part(ev.position())
                self._pinned_part = "" if (part == self._pinned_part) else part
                if part:
                    self.component_clicked.emit(part)
                self.update()
        super().mousePressEvent(ev)

    # ------------------------------------------------------------------
    # VE DO HOA 2D SAC NET (ZERO BORDER-RADIUS)
    # ------------------------------------------------------------------
    def _draw_beam(self, p: QPainter, x1: float, x2: float, y: float, intensity: float, eve_mode: bool = False):
        if x2 <= x1 or intensity <= 0.02:
            return
        base = QColor("#FF4D6D" if eve_mode else "#FF2E55")
        for width, a_mul in ((11.0, 40), (5.0, 120), (2.0, 240)):
            pen = QPen(QColor(base.red(), base.green(), base.blue(), min(255, int(a_mul * intensity))), width)
            if eve_mode and width < 3.0:
                pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawLine(QPointF(x1, y), QPointF(x2, y))

    def _draw_polarizer_wheel(
        self,
        p: QPainter,
        cx: float,
        cy: float,
        radius: float,
        angle: Optional[float],
        target_angle: Optional[float],
        title: str,
        accent: QColor,
        highlight: bool,
        show_catch_brackets: bool = False,
    ):
        # Quầng sang ngoai nhẹ (giu nguyen net cua ca1da18)
        if highlight:
            halo = QRadialGradient(cx, cy, radius + 12.0)
            halo.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 65))
            halo.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(halo)
            p.drawEllipse(QPointF(cx, cy), radius + 12.0, radius + 12.0)

        # Khung goc vuong vuc cho vung don tia trong Game Mode
        if show_catch_brackets:
            b = radius + 8.0
            p.setPen(QPen(QColor("#FFD43B"), 2.4))
            for sx in (-1, 1):
                for sy in (-1, 1):
                    px, py = cx + sx * b, cy + sy * b
                    p.drawLine(QPointF(px, py), QPointF(px - sx * 10.0, py))
                    p.drawLine(QPointF(px, py), QPointF(px, py - sy * 10.0))

        # Vong tron kinh phan cuc
        p.setBrush(QColor("#0E154A"))
        p.setPen(QPen(accent if (highlight or target_angle is not None) else QColor("#4A59B5"), 2.6 if highlight else 1.8))
        p.drawEllipse(QPointF(cx, cy), radius, radius)

        # Vach chia do (moi 15 deg, vach chinh 0/45/90/135 dai hon)
        for deg in range(0, 360, 15):
            rad = math.radians(deg)
            major = (deg % 45 == 0)
            p.setPen(QPen(QColor("#B6C2FF" if major else "#39469E"), 1.6 if major else 1.0))
            r_in = radius - (8.0 if major else 4.5)
            p.drawLine(
                QPointF(cx + r_in * math.sin(rad), cy - r_in * math.cos(rad)),
                QPointF(cx + (radius - 1.5) * math.sin(rad), cy - (radius - 1.5) * math.cos(rad)),
            )

        # Luoi + mo ben trong
        p.setPen(QPen(QColor(150, 168, 255, 40), 1.0, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(cx - radius * 0.72, cy), QPointF(cx + radius * 0.72, cy))
        p.drawLine(QPointF(cx, cy - radius * 0.72), QPointF(cx, cy + radius * 0.72))

        active = target_angle is not None
        draw_deg = angle if angle is not None else 0.0
        rad = math.radians(draw_deg)
        dx = math.sin(rad)
        dy = -math.cos(rad)
        px, py = -dy, dx

        # Cac duong soc phim phan cuc song song ben trong vong tron
        if active:
            p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 80), 1.2))
            for off in (-18, -9, 9, 18):
                if abs(off) >= radius - 6:
                    continue
                span = math.sqrt(max(4.0, (radius - 6.0) ** 2 - off ** 2))
                p.drawLine(
                    QPointF(cx + px * off - dx * span, cy + py * off - dy * span),
                    QPointF(cx + px * off + dx * span, cy + py * off + dy * span),
                )

        # Thanh truc phan cuc vang ruc xoay theo goc thuc
        slit_r = radius * 0.80
        p.setPen(QPen(QColor("#FFD43B") if active else QColor("#5F6BBF"), 4.6 if active else 2.4))
        p.drawLine(QPointF(cx - dx * slit_r, cy - dy * slit_r), QPointF(cx + dx * slit_r, cy + dy * slit_r))

        # Tam tia laser do
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#FF2E55") if active else QColor("#596399"))
        p.drawEllipse(QPointF(cx, cy), 4.5, 4.5)

        # Nhan tieu de phia tren
        p.setFont(QFont("Be Vietnam Pro", 9, QFont.Weight.Bold))
        p.setPen(QColor("#FFFFFF") if highlight else QColor("#BCC6FA"))
        p.drawText(QRectF(cx - 70, cy - radius - 26, 140, 20), Qt.AlignmentFlag.AlignCenter, title)

        # O vuong doc goc & co so o phia duoi (KHONG bo goc!)
        if active and target_angle is not None:
            t_deg = int(round(target_angle))
            mod_a = t_deg % 180
            basis = "Thẳng +" if mod_a in (0, 90) else ("Chéo ×" if mod_a in (45, 135) else f"{mod_a}°")
            readout = f"{t_deg}° · {basis}"
            box_bg = QColor("#152080")
            box_bd = QColor("#FFD43B") if highlight else QColor("#5261CC")
            txt_col = QColor("#FFD43B") if mod_a in (45, 135) else QColor("#00E5A8")
        else:
            readout = "Đang chờ"
            box_bg = QColor("#0C1242")
            box_bd = QColor("#364299")
            txt_col = QColor("#8F9AD9")

        pill = QRectF(cx - 64.0, cy + radius + 10.0, 128.0, 23.0)
        p.setBrush(box_bg)
        p.setPen(QPen(box_bd, 1.5))
        p.drawRect(pill)
        p.setPen(txt_col)
        p.setFont(QFont("JetBrains Mono", 8, QFont.Weight.Bold))
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, readout)

    def _ensure_bg_cache(self) -> QPixmap:
        if self._bg_cache is not None and self._bg_cache.size() == self.size():
            return self._bg_cache
        pm = QPixmap(self.size())
        p = QPainter(pm)
        w, h = float(self.width()), float(self.height())
        bg = QLinearGradient(0, 0, w, h)
        bg.setColorAt(0.0, QColor("#060A28"))
        bg.setColorAt(1.0, QColor("#0E154A"))
        p.setBrush(bg)
        p.setPen(QPen(QColor("#2E3BA8"), 2.0))
        p.drawRect(QRectF(1.0, 1.0, w - 2.0, h - 2.0))

        p.setPen(QPen(QColor(110, 130, 240, 24), 1.0))
        gx = 28.0
        while gx < w - 12:
            p.drawLine(QPointF(gx, 2.0), QPointF(gx, h - 2.0))
            gx += 28.0
        gy = 28.0
        while gy < h - 12:
            p.drawLine(QPointF(2.0, gy), QPointF(w - 2.0, gy))
            gy += 28.0

        # Thanh ray nhom 2040 ngang day (ve san vao cache)
        p.setPen(QPen(QColor("#475569"), 1.0))
        p.setBrush(QColor("#1E293B"))
        p.drawRect(QRectF(20.0, h - 14.0, w - 40.0, 7.0))

        # Khung 2 tram doc lap DT-7009C + duong kenh LAN/Wi-Fi phia tren (D1 - 0% CPU moi frame!)
        if not self._game_mode and h >= 210 and w >= 500:
            box_top = 42.0
            box_bot = h - 38.0
            box_h = max(90.0, box_bot - box_top)
            alice_box = QRectF(12.0, box_top, w * 0.40 - 12.0, box_h)
            bob_box = QRectF(w * 0.60, box_top, w * 0.40 - 12.0, box_h)

            p.setBrush(QColor(176, 14, 55, 16))
            p.setPen(QPen(QColor(255, 77, 109, 105), 1.2, Qt.PenStyle.DashLine))
            p.drawRect(alice_box)

            p.setBrush(QColor(31, 47, 191, 18))
            p.setPen(QPen(QColor(96, 165, 250, 115), 1.2, Qt.PenStyle.DashLine))
            p.drawRect(bob_box)

            p.setFont(QFont("JetBrains Mono", 7, QFont.Weight.Bold))
            p.setPen(QColor(255, 143, 163, 190))
            lbl_a = "ALICE · Phát tia"
            p.drawText(QRectF(alice_box.x() + 6, box_top + 4, alice_box.width() - 12, 14), Qt.AlignmentFlag.AlignLeft, lbl_a)

            p.setPen(QColor(147, 197, 253, 200))
            lbl_b = "BOB · Nhận tia"
            p.drawText(QRectF(bob_box.x() + 6, box_top + 4, bob_box.width() - 12, 14), Qt.AlignmentFlag.AlignRight, lbl_b)

            # Kenh mang co dien Wi-Fi / LAN noi ngang phia tren 2 hop (tach biet voi tia quang!)
            lan_y = box_top + 9.0
            lan_x1 = alice_box.right() + 6.0
            lan_x2 = bob_box.left() - 6.0
            if lan_x2 > lan_x1 + 24.0:
                p.setPen(QPen(QColor(255, 212, 59, 130), 1.4, Qt.PenStyle.DotLine))
                p.drawLine(QPointF(lan_x1, lan_y), QPointF(lan_x2, lan_y))
                p.setFont(QFont("Be Vietnam Pro", 7, QFont.Weight.Bold))
                p.setPen(QColor(255, 212, 59, 210))
                p.drawText(QRectF(lan_x1 - 24, lan_y + 3, (lan_x2 - lan_x1) + 48, 14), Qt.AlignmentFlag.AlignCenter, "Wi-Fi (chỉ báo kiểu kính)")

        p.end()
        self._bg_cache = pm
        return pm

    def _draw_top_hud(self, p: QPainter, w: float, h: float):
        """2 the HUD quang hoc gon nhe o 2 goc tren (lap khoang trong co gia tri vat ly)."""
        if h < 195 or w < 420 or self._game_mode:
            return
        # Goc tren trai: Trang thai co so Alice <-> Bob
        a_deg = self._target_alice_deg
        b_deg = self._target_bob_deg
        if a_deg is not None and b_deg is not None:
            a_b = "+" if (int(round(a_deg)) % 180) in (0, 90) else "×"
            b_b = "+" if (int(round(b_deg)) % 180) in (0, 90) else "×"
            match = (a_b == b_b)
            hud_l = f"ALICE {a_b} ({int(round(a_deg))}°)  |  BOB {b_b} ({int(round(b_deg))}°)  ->  {'TRÙNG' if match else 'LỆCH'}"
            col_l = "#00E5A8" if match else "#FFD43B"
        else:
            hud_l = "2 kiểu kính: Thẳng (+) · Chéo (×)"
            col_l = "#9AA6E0"

        lw = min(w * 0.48, 290.0)
        p.fillRect(QRectF(10, 8, lw, 22), QColor(8, 11, 51, 220))
        p.setPen(QPen(QColor("#2E3BA8"), 1.2))
        p.drawRect(QRectF(10, 8, lw, 22))
        p.setFont(QFont("JetBrains Mono", 8, QFont.Weight.Bold))
        p.setPen(QColor(col_l))
        p.drawText(QRectF(16, 8, lw - 12, 22), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, hud_l)

        # Goc tren phai: Quang ke Malus truc tiep cos^2(dtheta)
        rw = min(w * 0.42, 240.0)
        rx = w - rw - 10.0
        p.fillRect(QRectF(rx, 8, rw, 22), QColor(8, 11, 51, 220))
        p.setPen(QPen(QColor("#2E3BA8"), 1.2))
        p.drawRect(QRectF(rx, 8, rw, 22))

        if self._channel_item == "obstacle" or self._channel_state == "YELLOW":
            malus_pct = 0.0
            m_lbl = "Tia bị che (0%)"
            m_col = "#FFD43B"
        elif self._channel_item.startswith("eve_"):
            try:
                ed = float(self._channel_item.split("_", 1)[1])
            except Exception:
                ed = 22.5
            malus_pct = (math.cos(math.radians(ed)) ** 4 + math.cos(math.radians(abs(45.0 - ed))) ** 4) * 50.0
            m_lbl = f"Qua 2 lớp kính: ~{malus_pct:.0f}%"
            m_col = "#FF6B86"
        else:
            da = abs(self._cur_alice_deg - self._cur_bob_deg)
            malus_pct = (math.cos(math.radians(da)) ** 2) * 100.0
            m_lbl = f"Sáng qua kính: {malus_pct:.0f}%"
            m_col = "#00E5A8" if malus_pct >= 75 else "#FFD43B"

        p.setPen(QColor(m_col))
        p.drawText(QRectF(rx + 6, 8, rw - 64, 22), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, m_lbl)
        # 8 vach pixel quang ke nho
        bar_x = rx + rw - 54.0
        filled = int(round((malus_pct / 100.0) * 8))
        for i in range(8):
            p.fillRect(QRectF(bar_x + i * 6.0, 14, 4.0, 10), QColor(m_col if i < filled else "#1E295E"))

    def paintEvent(self, _ev):
        if self.width() < 24 or self.height() < 24:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())

        if self._shake_amp > 0.2:
            p.translate(random.uniform(-self._shake_amp, self._shake_amp), random.uniform(-self._shake_amp, self._shake_amp))

        # Ve nen tinh tu QPixmap cache (tiet kiem ~70% CPU tren may yeu!)
        p.drawPixmap(0, 0, self._ensure_bg_cache())
        self._draw_top_hud(p, w, h)

        cy = h * 0.50 if h >= 210 else h * 0.48
        x_laser = max(36.0, min(52.0, w * 0.065))
        x_alice = w * 0.26
        x_mid = w * 0.50
        x_bob = w * 0.74
        x_ldr = w - max(38.0, min(54.0, w * 0.068))
        rad = max(28.0, min(50.0, h * 0.22, w * 0.078))

        # Ve tia laser
        blocked = (self._channel_state == "YELLOW") or (self._channel_item == "obstacle")
        eve_on = (self._channel_state == "RED") or self._channel_item.startswith("eve_")
        pwm_fac = pwm_to_visual_brightness(self._laser_pwm)
        pre_i = (0.95 if (self._target_alice_deg is not None or self._game_mode) else 0.55) * pwm_fac

        # Doan 1: Laser -> Khe giua
        if pwm_fac > 0.0:
            self._draw_beam(p, x_laser + 18.0, x_mid - 18.0 if blocked else x_mid, cy, pre_i, eve_mode=False)

        # Song phan cuc doan 1 (Alice -> Khe giua, dung chuan tai mep vat can)
        if self._laser_pwm > 0:
            ang_wave = self._cur_alice_deg if self._target_alice_deg is not None else 0.0
            is_diag = (int(round(ang_wave)) % 180) in (45, 135)
            w_amp1 = (9.5 if is_diag else 7.0) * pwm_fac
            w_col = QColor("#FFD43B" if is_diag else "#00E5A8")
            w_col.setAlpha(int(135 * pwm_fac))
            x_s1 = x_alice + rad + 4.0
            x_e1 = x_mid - 19.0
            if x_e1 > x_s1 + 12.0:
                wp1 = QPainterPath()
                steps = 20
                for i in range(steps + 1):
                    u = i / steps
                    wx = x_s1 + (x_e1 - x_s1) * u
                    wy = cy + math.sin(u * 2.5 * math.pi - self._phase * 2.0 * math.pi) * w_amp1
                    wp1.moveTo(wx, wy) if i == 0 else wp1.lineTo(wx, wy)
                p.setPen(QPen(w_col, 1.5))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(wp1)

        # Doan 2: Khe giua -> Cam bien LDR
        if not blocked:
            att = 0.62 if eve_on else 1.0
            if self._mean_l is not None and self._channel_state != "IDLE":
                att = max(0.28, min(1.0, self._mean_l))
            if pwm_fac > 0.0:
                self._draw_beam(p, x_mid, x_ldr - 16.0, cy, pre_i * att, eve_mode=eve_on)
            # Song phan cuc doan 2 (Khe giua -> Bob, bien do giam dung theo Malus sau Eve!)
            if self._laser_pwm > 0:
                ang_wave = self._cur_alice_deg if self._target_alice_deg is not None else 0.0
                is_diag = (int(round(ang_wave)) % 180) in (45, 135)
                w_amp2 = (9.5 if is_diag else 7.0) * pwm_fac * att
                w_col2 = QColor("#FF6B86" if eve_on else ("#FFD43B" if is_diag else "#00E5A8"))
                w_col2.setAlpha(int(125 * att * pwm_fac))
                x_s2 = x_mid + 19.0
                x_e2 = x_bob - rad - 4.0
                if x_e2 > x_s2 + 12.0:
                    wp2 = QPainterPath()
                    steps = 20
                    for i in range(steps + 1):
                        u = i / steps
                        wx = x_s2 + (x_e2 - x_s2) * u
                        wy = cy + math.sin((u + 1.0) * 2.5 * math.pi - self._phase * 2.0 * math.pi) * w_amp2
                        wp2.moveTo(wx, wy) if i == 0 else wp2.lineTo(wx, wy)
                    p.setPen(QPen(w_col2, 1.4))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawPath(wp2)
        else:
            p.setPen(QPen(QColor(255, 212, 59, 65), 1.4, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(x_mid + 19.0, cy), QPointF(x_ldr - 16.0, cy))

        # Hat photon bay trong che do Thuc hanh (khong phai Game)
        if not self._game_mode and self._laser_pwm > 0:
            stop_x = x_mid - 10.0 if blocked else x_ldr - 12.0
            span = max(10.0, stop_x - (x_laser + 22.0))
            for k in range(5):
                t = (self._phase + k / 5.0) % 1.0
                px = x_laser + 22.0 + span * t
                edge = min(t, 1.0 - t) * 5.0
                a = int(235 * min(1.0, edge) * pwm_fac)
                if a <= 8:
                    continue
                g = QRadialGradient(px, cy, 8.0)
                g.setColorAt(0.0, QColor(255, 255, 255, a))
                g.setColorAt(0.4, QColor(255, 70, 105, int(a * 0.8)))
                g.setColorAt(1.0, QColor(255, 46, 85, 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(g)
                p.drawEllipse(QPointF(px, cy), 8.0, 8.0)

        # Cum Laser trai (vuong vuc)
        p.setBrush(QColor("#141C73"))
        p.setPen(QPen(QColor("#FFD43B"), 1.8))
        p.drawRect(QRectF(x_laser - 26.0, cy - 15.0, 44.0, 30.0))
        p.setBrush(QColor("#FF2E55") if self._laser_pwm > 0 else QColor("#475569"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRect(QRectF(x_laser + 14.0, cy - 5.0, 6.0, 10.0))
        p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
        p.setPen(QColor("#FFD43B"))
        p.drawText(QRectF(8.0, cy + 20.0, 84.0, 18.0), Qt.AlignmentFlag.AlignCenter, "LASER 650nm")

        # 2 Kinh phan cuc Alice & Bob
        self._draw_polarizer_wheel(
            p, x_alice, cy, rad, self._cur_alice_deg, self._target_alice_deg,
            "ALICE (Gửi)", QColor("#FF4D6D"),
            highlight=(self._active_role == "Alice" and not self._game_mode),
        )
        self._draw_polarizer_wheel(
            p, x_bob, cy, rad, self._cur_bob_deg, self._target_bob_deg,
            "BOB (Nhận)" if not self._game_mode else "KÍNH CỦA BẠN",
            QColor("#00E5A8") if self._game_mode else QColor("#60A5FA"),
            highlight=(self._active_role == "Bob" or self._game_mode),
            show_catch_brackets=self._game_mode,
        )

        # Vong sang vuong mo rong 1 nhip khi xoay kinh
        for cx_p, pulse, col_p in ((x_alice, self._dial_pulse_a, "#FF4D6D"), (x_bob, self._dial_pulse_b, "#00E5A8")):
            if pulse > 0.02:
                sz = rad * 2.0 + (1.0 - pulse) * 26.0
                pc = QColor(col_p)
                pc.setAlphaF(pulse * 0.85)
                p.setPen(QPen(pc, 2.0))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(QRectF(cx_p - sz * 0.5, cy - sz * 0.5, sz, sz))

        # Khe giua (Sạch / Nhựa / Tay che / Kinh Eve) co hoat anh truot tu tren xuong
        self._slot_rect = QRectF(x_mid - 18.0, cy - 38.0 + self._slot_drop_y, 36.0, 76.0)
        if blocked:
            p.setPen(QPen(QColor("#080B33"), 2.0))
            p.setBrush(QColor("#FFD43B"))
            p.drawRect(self._slot_rect)
            slot_lbl = "VẬT CẢN CHE"
            slot_col = QColor("#FFD43B")
        elif eve_on:
            eve_deg = 22.5
            if self._channel_item.startswith("eve_"):
                try:
                    eve_deg = float(self._channel_item.split("_", 1)[1])
                except ValueError:
                    eve_deg = 22.5
            is_sneaky = eve_deg < 35.0
            rim_col = QColor("#FF9F1C") if is_sneaky else QColor("#FF2E55")
            tint_col = QColor(180, 75, 16, 155) if is_sneaky else QColor(176, 14, 55, 175)
            p.setPen(QPen(rim_col, 2.2))
            p.setBrush(tint_col)
            p.drawRect(self._slot_rect)

            # Vong kinh phan cuc + goc nghieng thuc + 3 khe song song
            cy_s = cy + self._slot_drop_y
            rad_len = 15.0
            lens_center = QPointF(x_mid, cy_s)
            p.setBrush(QColor(8, 11, 51, 215))
            p.setPen(QPen(rim_col, 1.8))
            p.drawEllipse(lens_center, rad_len, rad_len)

            # Vach tham chieu 0 deg (thang dung)
            p.setPen(QPen(QColor(226, 232, 240, 120), 1.0, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(x_mid, cy_s - rad_len + 2.0), QPointF(x_mid, cy_s + rad_len - 2.0))

            # Hinh quat the hien goc lech so voi phuong dung 0 deg (22.5 deg hep, 45 deg rong ro)
            p.setBrush(QColor(rim_col.red(), rim_col.green(), rim_col.blue(), 110))
            p.setPen(Qt.PenStyle.NoPen)
            wedge_r = rad_len - 1.5
            p.drawPie(
                QRectF(x_mid - wedge_r, cy_s - wedge_r, wedge_r * 2.0, wedge_r * 2.0),
                90 * 16,
                int(round(-eve_deg * 16)),
            )

            # 3 duong khe phan cuc song song xoay dung goc eve_deg
            rad = math.radians(eve_deg)
            dx, dy = math.sin(rad) * (rad_len - 2.0), -math.cos(rad) * (rad_len - 2.0)
            px_n, py_n = math.cos(rad), math.sin(rad)
            for off, pen_col, pen_w in (
                (-5.5, QColor(255, 212, 59, 130), 1.1),
                (5.5, QColor(255, 212, 59, 130), 1.1),
                (0.0, QColor("#FFD43B"), 2.4),
            ):
                scale = math.sqrt(max(0.2, 1.0 - (off / rad_len) ** 2))
                cx_o = x_mid + px_n * off
                cy_o = cy_s + py_n * off
                p.setPen(QPen(pen_col, pen_w))
                p.drawLine(
                    QPointF(cx_o - dx * scale, cy_o - dy * scale),
                    QPointF(cx_o + dx * scale, cy_o + dy * scale),
                )

            if self._channel_item.startswith("eve_"):
                deg_s = self._channel_item.replace("eve_", "").replace(".", ",")
                slot_lbl = f"EVE {deg_s}°"
            else:
                slot_lbl = "NGHE LÉN EVE!"
            slot_col = QColor("#FFD43B") if is_sneaky else QColor("#FF6B86")
        elif self._channel_item == "plastic":
            p.setPen(QPen(QColor("#38BDF8"), 1.8))
            p.setBrush(QColor(56, 189, 248, 60))
            p.drawRect(self._slot_rect)
            slot_lbl = "NHỰA TRONG"
            slot_col = QColor("#BAE6FD")
        else:
            p.setPen(QPen(QColor("#FFD43B") if self._hover_slot else QColor(148, 163, 224, 95), 1.5, Qt.PenStyle.DashLine))
            p.setBrush(QColor(255, 255, 255, 12) if self._hover_slot else Qt.BrushStyle.NoBrush)
            p.drawRect(self._slot_rect)
            slot_lbl = "KHE SẠCH"
            slot_col = QColor("#9AA6E0")

        p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
        p.setPen(slot_col)
        p.drawText(QRectF(x_mid - 58.0, cy + 44.0, 116.0, 18.0), Qt.AlignmentFlag.AlignCenter, slot_lbl)

        # Cum Cam bien sang (LDR) ben phai
        ldr_col = {
            "GREEN": QColor("#00E5A8"),
            "YELLOW": QColor("#FFD43B"),
            "RED": QColor("#FF2E55"),
        }.get(self._channel_state, QColor("#38BDF8"))
        lg = QRadialGradient(x_ldr - 8.0, cy, 24.0)
        lg.setColorAt(0.0, QColor(ldr_col.red(), ldr_col.green(), ldr_col.blue(), 170))
        lg.setColorAt(1.0, QColor(ldr_col.red(), ldr_col.green(), ldr_col.blue(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(lg)
        p.drawEllipse(QPointF(x_ldr - 8.0, cy), 24.0, 24.0)

        p.setBrush(QColor("#141C73"))
        p.setPen(QPen(ldr_col, 2.0))
        p.drawRect(QRectF(x_ldr - 12.0, cy - 17.0, 38.0, 34.0))
        p.setBrush(ldr_col)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRect(QRectF(x_ldr - 12.0, cy - 7.0, 7.0, 14.0))

        p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
        p.setPen(QColor("#93C5FD"))
        p.drawText(QRectF(x_ldr - 38.0, cy + 20.0, 88.0, 16.0), Qt.AlignmentFlag.AlignCenter, "CẢM BIẾN")
        if self._mean_l is not None:
            p.setFont(QFont("JetBrains Mono", 8, QFont.Weight.Bold))
            p.setPen(ldr_col)
            p.drawText(QRectF(x_ldr - 38.0, cy + 36.0, 88.0, 16.0), Qt.AlignmentFlag.AlignCenter, f"Sáng {self._mean_l * 100:.0f}%")

        # Luu vung hit-test cho hover/click xem thong so (D3)
        self._part_rects = {
            "laser": QRectF(x_laser - 28.0, cy - 22.0, 50.0, 46.0),
            "alice": QRectF(x_alice - rad, cy - rad, rad * 2.0, rad * 2.0),
            "slot": QRectF(x_mid - 20.0, cy - 40.0, 40.0, 80.0),
            "bob": QRectF(x_bob - rad, cy - rad, rad * 2.0, rad * 2.0),
            "ldr": QRectF(x_ldr - 16.0, cy - 22.0, 46.0, 46.0),
        }

        # Tia tach 2 nhanh 50/50 ngay tai kinh Bob khi lech co so (D2 - chong chap luong tu)
        if (
            not self._game_mode
            and not blocked
            and self._target_alice_deg is not None
            and self._target_bob_deg is not None
        ):
            a_b = "+" if (int(round(self._target_alice_deg)) % 180) in (0, 90) else "×"
            b_b = "+" if (int(round(self._target_bob_deg)) % 180) in (0, 90) else "×"
            if a_b != b_b:
                sp_pen = QPen(QColor(255, 212, 59, 170), 1.6, Qt.PenStyle.DashLine)
                p.setPen(sp_pen)
                p.drawLine(QPointF(x_bob + rad * 0.55, cy), QPointF(x_bob + rad + 26.0, cy - 30.0))
                p.drawLine(QPointF(x_bob + rad * 0.55, cy), QPointF(x_bob + rad + 26.0, cy + 30.0))
                p.setFont(QFont("JetBrains Mono", 7, QFont.Weight.Bold))
                p.setPen(QColor("#FFD43B"))
                p.drawText(QRectF(x_bob + rad + 10.0, cy - 46.0, 42.0, 14.0), Qt.AlignmentFlag.AlignCenter, "50%")
                p.drawText(QRectF(x_bob + rad + 10.0, cy + 32.0, 42.0, 14.0), Qt.AlignmentFlag.AlignCenter, "50%")

        # Ve cac hat photon trong Che do Game (t=0 -> x_alice, t=0.72 -> x_bob, t=1.0 -> x_ldr)
        if self._game_mode and self._game_photons:
            for ph in self._game_photons:
                if ph.t <= 0.72:
                    u = ph.t / 0.72
                    px = x_alice + (x_bob - x_alice) * u
                else:
                    u = (ph.t - 0.72) / 0.28
                    px = x_bob + (x_ldr - x_bob) * u
                py = cy + ph.offset_y

                if ph.is_split:
                    c = QColor("#9AA6E0")
                    c.setAlphaF(ph.alpha)
                    p.setPen(QPen(c, 1.5))
                    p.setBrush(QColor(154, 166, 224, int(110 * ph.alpha)))
                    p.drawRect(QRectF(px - 6.0, py - 6.0, 12.0, 12.0))
                    p.setFont(QFont("JetBrains Mono", 7, QFont.Weight.Bold))
                    p.setPen(c)
                    p.drawText(QRectF(px - 20, py - 20, 40, 14), Qt.AlignmentFlag.AlignCenter, "50%")
                    continue

                p_col = QColor("#FF4D6D" if ph.eve_tinted else ("#00E5A8" if ph.basis == "+" else "#FFD43B"))
                # Duoi sao bang ngang
                tail = QLinearGradient(px - 34.0, py, px, py)
                tail.setColorAt(0.0, QColor(p_col.red(), p_col.green(), p_col.blue(), 0))
                tail.setColorAt(1.0, QColor(p_col.red(), p_col.green(), p_col.blue(), 190))
                p.setPen(QPen(QBrush(tail), 4.0))
                p.drawLine(QPointF(px - 34.0, py), QPointF(px, py))

                # Vien tinh the hinh thoi sac net mang bieu tuong + / x
                poly = QPolygonF([
                    QPointF(px, py - 12.0),
                    QPointF(px + 12.0, py),
                    QPointF(px, py + 12.0),
                    QPointF(px - 12.0, py),
                ])
                p.setBrush(QColor("#080B33"))
                p.setPen(QPen(p_col, 2.5))
                p.drawPolygon(poly)

                p.setPen(p_col)
                p.setFont(QFont("JetBrains Mono", 10, QFont.Weight.ExtraBold))
                sym = "+" if ph.basis == "+" else "×"
                p.drawText(QRectF(px - 12.0, py - 12.0, 24.0, 24.0), Qt.AlignmentFlag.AlignCenter, sym)

        # Hieu ung chu noi / khung no vuong
        for pop in self._pops:
            px = w * pop.x_norm
            py = cy + pop.y_off
            c = QColor(pop.color)
            c.setAlphaF(max(0.0, min(1.0, pop.life)))
            if pop.box_only:
                sz = 36.0 + (1.0 - pop.life) * 32.0
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(c, 2.5))
                p.drawRect(QRectF(px - sz * 0.5, cy - sz * 0.5, sz, sz))
            elif pop.text:
                p.setFont(QFont("Be Vietnam Pro", 10, QFont.Weight.ExtraBold))
                p.setPen(c)
                p.drawText(QRectF(px - 75.0, py - 12.0, 150.0, 24.0), Qt.AlignmentFlag.AlignCenter, pop.text)

        # Dai Bit Sifting mini o day sa ban + chu thich 1 dong gon
        if self._sifting_bits and not self._game_mode:
            bw, gap = 8.0, 3.0
            n_b = len(self._sifting_bits)
            tot_w = n_b * (bw + gap) - gap
            bx0 = (w - tot_w) * 0.5
            by = h - 27.0
            for idx, st in enumerate(self._sifting_bits):
                col_b = QColor("#00E5A8" if st == "keep" else ("#FF2E55" if st == "err" else "#475569"))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(col_b)
                p.drawRect(QRectF(bx0 + idx * (bw + gap), by, bw, 8.0))
            if w >= 560:
                p.setFont(QFont("Be Vietnam Pro", 7, QFont.Weight.Bold))
                p.setPen(QColor("#9AA6E0"))
                p.drawText(QRectF(22, by - 2, 175, 12), Qt.AlignmentFlag.AlignLeft, "Lọc khóa: Xanh giữ · Xám bỏ")

        # Bieu do song ADC mini (ADC_dark vs ADC_light) o goc duoi phai (D2)
        if not self._game_mode and self._adc_pairs and h >= 225 and w >= 660:
            aw, ah = 148.0, 26.0
            ax, ay = w - aw - 18.0, h - 43.0
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.fillRect(QRectF(ax, ay, aw, ah), QColor(5, 9, 34, 232))
            p.setPen(QPen(QColor("#2E3BA8"), 1.2))
            p.drawRect(QRectF(ax, ay, aw, ah))
            n_p = len(self._adc_pairs)
            step_x = (aw - 6.0) / max(1, 28)
            for idx_a, (al, adk) in enumerate(self._adc_pairs):
                px = ax + 3.0 + (28 - n_p + idx_a) * step_x
                hy_d = max(2.0, (adk / 4095.0) * (ah - 6.0))
                hy_l = max(2.0, (al / 4095.0) * (ah - 6.0))
                p.fillRect(QRectF(px, ay + ah - 3.0 - hy_d, max(2.0, step_x - 1.2), 2.0), QColor("#FFD43B"))
                bar_col = QColor("#00E5A8") if abs(adk - al) > 350 else QColor("#FF4D6D")
                p.fillRect(QRectF(px, ay + ah - 3.0 - hy_l, max(2.0, step_x - 1.2), max(2.0, hy_l * 0.65)), bar_col)
            p.setFont(QFont("JetBrains Mono", 6, QFont.Weight.Bold))
            p.setPen(QColor("#CBD5FF"))
            p.drawText(QRectF(ax + 4, ay + 1, aw - 8, 10), Qt.AlignmentFlag.AlignLeft, "ADC (Sáng/Tối)")

        # Goi tin Wi-Fi/LAN bay qua kenh mang phia tren (D1 - chi hien nhan goi moi nhat tranh de chu)
        if not self._game_mode and self._lan_packets and self._calib_banner_prog < 0.0 and h >= 210 and w >= 500:
            lan_y = 51.0
            lan_x1 = w * 0.40 + 6.0
            lan_x2 = w * 0.60 - 6.0
            if lan_x2 > lan_x1 + 24.0:
                latest_idx = len(self._lan_packets) - 1
                for idx_pk, pk in enumerate(self._lan_packets):
                    u = pk["t"] if pk["dir"] > 0 else (1.0 - pk["t"])
                    px = lan_x1 + (lan_x2 - lan_x1) * u
                    col_pk = QColor(pk["col"])
                    p.fillRect(QRectF(px - 4.0, lan_y - 4.0, 8.0, 8.0), col_pk)
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setPen(QPen(QColor("#080B33"), 1.0))
                    p.drawRect(QRectF(px - 4.0, lan_y - 4.0, 8.0, 8.0))
                    if idx_pk == latest_idx:
                        p.setFont(QFont("JetBrains Mono", 7, QFont.Weight.Bold))
                        p.setPen(col_pk)
                        p.drawText(QRectF(px - 46.0, lan_y - 18.0, 92.0, 12.0), Qt.AlignmentFlag.AlignCenter, pk["label"])

        # Banner tien trinh Hieu chuan truc tiep tren 2D (B3 - reset brush de giu nen navy sac net!)
        if not self._game_mode and self._calib_banner_prog >= 0.0 and self._calib_banner_text:
            banner_font = QFont("JetBrains Mono", 8, QFont.Weight.Bold)
            fm = QFontMetrics(banner_font)
            tw = fm.horizontalAdvance(self._calib_banner_text)
            bw = max(240.0, min(w - 24.0, tw + 28.0))
            bx = (w - bw) * 0.5
            by = 36.0
            shown_txt = fm.elidedText(self._calib_banner_text, Qt.TextElideMode.ElideRight, int(bw - 16.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.fillRect(QRectF(bx, by, bw, 30.0), QColor("#080B33"))
            p.fillRect(QRectF(bx + 2.0, by + 24.0, max(0.0, (bw - 4.0) * min(1.0, self._calib_banner_prog)), 4.0), QColor("#00E5A8"))
            p.setPen(QPen(QColor("#FFD43B"), 1.8))
            p.drawRect(QRectF(bx, by, bw, 30.0))
            p.setFont(banner_font)
            p.setPen(QColor("#FFD43B"))
            p.drawText(QRectF(bx + 8.0, by + 2.0, bw - 16.0, 21.0), Qt.AlignmentFlag.AlignCenter, shown_txt)

        # The thong so khi hover/click vao tung linh kien (D3)
        active_part = self._hover_part or self._pinned_part
        if not self._game_mode and active_part and active_part in self._part_rects:
            self._draw_part_tooltip(p, w, h, active_part, self._part_rects[active_part])

        # Chop vien canh bao khi bat duoc Eve / sap bay
        if self._flash_alpha > 0.01 and self._flash_col is not None:
            fc = QColor(self._flash_col)
            fc.setAlphaF(self._flash_alpha)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(fc, 8.0))
            p.drawRect(QRectF(4.0, 4.0, w - 8.0, h - 8.0))

        p.end()

    def _draw_part_tooltip(self, p: QPainter, w: float, h: float, part: str, rect: QRectF):
        if part == "laser":
            title = "Laser đỏ MXD1230 (650 nm)"
            desc = f"Điều khiển NPN S8050 (E-B-C) · GPIO3\nPWM hiện tại: {self._laser_pwm}/255"
        elif part == "alice":
            deg_s = f"{int(round(self._target_alice_deg))}°" if self._target_alice_deg is not None else "Chờ"
            title = "Kính phân cực Alice"
            desc = f"Servo MG996R · GPIO4 · Góc: {deg_s}\n+ (0°/90°) · × (45°/135°)"
        elif part == "slot":
            title = "Khe giữa (kênh truyền)"
            desc = "Bấm vào đây để đổi nhanh:\nKênh sạch / Tay che / Eve 22,5° / 45°"
        elif part == "bob":
            deg_s = f"{int(round(self._target_bob_deg))}°" if self._target_bob_deg is not None else "Chờ"
            title = "Kính đo phân cực Bob"
            desc = f"Servo MG996R · GPIO4 · Góc: {deg_s}\nBước xoay mềm 5° / 18ms"
        else:
            l_s = f"{self._mean_l * 100:.0f}%" if self._mean_l is not None else "Chờ đo"
            title = "Cảm biến quang LM393"
            desc = f"AO -> GPIO1 (ADC 12-bit)\nMức sáng chuẩn hóa L: {l_s}"

        tw, th = 218.0, 50.0
        tx = max(8.0, min(w - tw - 8.0, rect.center().x() - tw * 0.5))
        ty = rect.top() - th - 10.0
        if ty < 34.0:
            ty = min(h - th - 16.0, rect.bottom() + 12.0)

        box = QRectF(tx, ty, tw, th)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.fillRect(box, QColor("#080B33"))
        p.setPen(QPen(QColor("#FFD43B"), 1.8))
        p.drawRect(box)
        p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
        p.setPen(QColor("#FFD43B"))
        p.drawText(QRectF(tx + 7, ty + 4, tw - 14, 16), Qt.AlignmentFlag.AlignLeft, title)
        p.setFont(QFont("JetBrains Mono", 7))
        p.setPen(QColor("#E2E8F0"))
        p.drawText(QRectF(tx + 7, ty + 20, tw - 14, 28), Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap, desc)

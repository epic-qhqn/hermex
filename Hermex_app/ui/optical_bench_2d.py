"""Sa ban quang hoc 2D 60 FPS (2 vong kinh xoay Alice/Bob + hat photon bay + hieu ung Game BB84)."""
import math
import random
from dataclasses import dataclass
from typing import List, Optional

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PyQt6.QtWidgets import QSizePolicy, QWidget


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

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(460, 236)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)

        # Trang thai Sa ban thuc hanh
        self._active_role: str = "Alice"
        self._target_alice_deg: Optional[float] = None
        self._cur_alice_deg: float = 0.0
        self._target_bob_deg: Optional[float] = None
        self._cur_bob_deg: float = 0.0
        self._laser_pwm: int = 255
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

        # Animation tuong tac nhe: vat truot vao khe + vong no goc quay + dai bit Sifting
        self._slot_drop_y: float = 0.0
        self._dial_pulse_a: float = 0.0
        self._dial_pulse_b: float = 0.0
        self._sifting_bits: List[str] = []  # "keep" | "drop" | "err" (toi da 32 o)

        self._timer = QTimer(self)
        self._timer.setInterval(16)  # ~60 FPS, tu dung khi an tab
        self._timer.timeout.connect(self._tick)

    def showEvent(self, ev):
        super().showEvent(ev)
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
        dt = 0.016
        dirty = False

        if self._target_alice_deg is not None and abs(self._cur_alice_deg - self._target_alice_deg) > 0.1:
            self._cur_alice_deg = _shortest_angle_step(self._cur_alice_deg, self._target_alice_deg)
            dirty = True
        if self._target_bob_deg is not None and abs(self._cur_bob_deg - self._target_bob_deg) > 0.1:
            self._cur_bob_deg = _shortest_angle_step(self._cur_bob_deg, self._target_bob_deg)
            dirty = True

        # Hat sang chay nhe trong che do Thuong
        if not self._game_mode:
            if self._target_alice_deg is not None or self._channel_state != "IDLE" or self._laser_pwm > 0:
                self._phase = (self._phase + 0.0085) % 1.0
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
            self._shake_amp *= 0.84
            dirty = True
        else:
            self._shake_amp = 0.0

        if self._flash_alpha > 0.01:
            self._flash_alpha = max(0.0, self._flash_alpha - 1.4 * dt)
            dirty = True

        if abs(self._slot_drop_y) > 0.4:
            self._slot_drop_y *= 0.76
            dirty = True
        else:
            self._slot_drop_y = 0.0

        if self._dial_pulse_a > 0.02:
            self._dial_pulse_a = max(0.0, self._dial_pulse_a - 2.8 * dt)
            dirty = True
        if self._dial_pulse_b > 0.02:
            self._dial_pulse_b = max(0.0, self._dial_pulse_b - 2.8 * dt)
            dirty = True

        if dirty:
            self.update()

    # ------------------------------------------------------------------
    # TUONG TAC CHUOT LEN KHE GIUA
    # ------------------------------------------------------------------
    def mouseMoveEvent(self, ev):
        over = self._slot_rect.contains(ev.position())
        if over != self._hover_slot:
            self._hover_slot = over
            self.setCursor(Qt.CursorShape.PointingHandCursor if over else Qt.CursorShape.ArrowCursor)
            self.update()
        super().mouseMoveEvent(ev)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton and self._slot_rect.contains(ev.position()):
            self.slot_clicked.emit(self._channel_item)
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

    def paintEvent(self, _ev):
        if self.width() < 24 or self.height() < 24:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())

        if self._shake_amp > 0.2:
            p.translate(random.uniform(-self._shake_amp, self._shake_amp), random.uniform(-self._shake_amp, self._shake_amp))

        # Nen buong toi quang hoc vuong vuc sac net
        bg = QLinearGradient(0, 0, w, h)
        bg.setColorAt(0.0, QColor("#060A28"))
        bg.setColorAt(1.0, QColor("#0E154A"))
        p.setBrush(bg)
        p.setPen(QPen(QColor("#2E3BA8"), 2.0))
        p.drawRect(QRectF(1.0, 1.0, w - 2.0, h - 2.0))

        # Luoi toa do nhe
        p.setPen(QPen(QColor(110, 130, 240, 24), 1.0))
        gx = 28.0
        while gx < w - 12:
            p.drawLine(QPointF(gx, 2.0), QPointF(gx, h - 2.0))
            gx += 28.0
        gy = 28.0
        while gy < h - 12:
            p.drawLine(QPointF(2.0, gy), QPointF(w - 2.0, gy))
            gy += 28.0

        cy = h * 0.47
        x_laser = 48.0
        x_alice = w * 0.26
        x_mid = w * 0.50
        x_bob = w * 0.74
        x_ldr = w - 52.0
        rad = max(32.0, min(54.0, h * 0.24))

        # Thanh ray nhom 2040 ngang day (mo phong sa ban that)
        p.setPen(QPen(QColor("#475569"), 1.0))
        p.setBrush(QColor("#1E293B"))
        p.drawRect(QRectF(20.0, h - 16.0, w - 40.0, 8.0))

        # Ve tia laser
        blocked = (self._channel_state == "YELLOW") or (self._channel_item == "obstacle")
        eve_on = (self._channel_state == "RED") or self._channel_item.startswith("eve_")
        pwm_fac = max(0.15, self._laser_pwm / 255.0)
        pre_i = (0.95 if (self._target_alice_deg is not None or self._game_mode) else 0.55) * pwm_fac

        # Doan 1: Laser -> Khe giua
        self._draw_beam(p, x_laser + 18.0, x_mid, cy, pre_i, eve_mode=False)

        # Doan 2: Khe giua -> Cam bien LDR
        if not blocked:
            att = 0.62 if eve_on else 1.0
            if self._mean_l is not None and self._channel_state != "IDLE":
                att = max(0.28, min(1.0, self._mean_l))
            self._draw_beam(p, x_mid, x_ldr - 16.0, cy, pre_i * att, eve_mode=eve_on)
            # Song phan cuc manh chay doc tia giua Alice va Bob de thay truc quan goc phan cuc
            if self._laser_pwm > 0:
                ang_wave = self._cur_alice_deg if self._target_alice_deg is not None else 0.0
                w_amp = (10.0 if (int(round(ang_wave)) % 180) in (45, 135) else 7.5) * att
                w_col = QColor("#FFD43B" if (int(round(ang_wave)) % 180) in (45, 135) else "#00E5A8")
                w_col.setAlpha(int(120 * att))
                wave_path = QPainterPath()
                x_s = x_alice + rad + 4.0
                x_e = x_bob - rad - 4.0
                if x_e > x_s + 20:
                    steps = 36
                    for i in range(steps + 1):
                        u = i / steps
                        wx = x_s + (x_e - x_s) * u
                        wy = cy + math.sin(u * 4.5 * math.pi - self._phase * 2.0 * math.pi) * w_amp
                        if i == 0:
                            wave_path.moveTo(wx, wy)
                        else:
                            wave_path.lineTo(wx, wy)
                    p.setPen(QPen(w_col, 1.4))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawPath(wave_path)
        else:
            p.setPen(QPen(QColor(255, 212, 59, 65), 1.4, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(x_mid + 12.0, cy), QPointF(x_ldr - 16.0, cy))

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
            p.setPen(QPen(QColor("#FF2E55"), 2.2))
            p.setBrush(QColor(176, 14, 55, 165))
            p.drawRect(self._slot_rect)
            p.setPen(QPen(QColor("#FFD43B"), 2.4))
            p.drawLine(QPointF(x_mid - 9.0, cy - 22.0), QPointF(x_mid + 9.0, cy + 22.0))
            if self._channel_item.startswith("eve_"):
                deg_s = self._channel_item.replace("eve_", "").replace(".", ",")
                slot_lbl = f"EVE {deg_s}°"
            else:
                slot_lbl = "NGHE LÉN EVE!"
            slot_col = QColor("#FF6B86")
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

        # Dai Bit Sifting mini o day sa ban (hien thi truc quan tung bit khoa duoc giu/bo)
        if self._sifting_bits and not self._game_mode:
            bw, gap = 9.0, 3.0
            n_b = len(self._sifting_bits)
            tot_w = n_b * (bw + gap) - gap
            bx0 = (w - tot_w) * 0.5
            by = h - 30.0
            for idx, st in enumerate(self._sifting_bits):
                col_b = QColor("#00E5A8" if st == "keep" else ("#FF2E55" if st == "err" else "#475569"))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(col_b)
                p.drawRect(QRectF(bx0 + idx * (bw + gap), by, bw, 9.0))

        # Chop vien canh bao khi bat duoc Eve / sap bay
        if self._flash_alpha > 0.01 and self._flash_col is not None:
            fc = QColor(self._flash_col)
            fc.setAlphaF(self._flash_alpha)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(fc, 8.0))
            p.drawRect(QRectF(4.0, 4.0, w - 8.0, h - 8.0))

        p.end()

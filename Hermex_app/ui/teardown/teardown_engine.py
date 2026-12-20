"""Loi toan hoc thuan cho Teardown 3D (khong phu thuoc PyQt6 hay OpenGL)."""
import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    if x < lo:
        return lo
    if x > hi:
        return hi
    return x


def smootherstep(x: float) -> float:
    """Duong cong easing muot (bac 5) tham khao tu teardown."""
    u = _clamp(x, 0.0, 1.0)
    return u * u * u * (u * (u * 6.0 - 15.0) + 10.0)


def staged_factor(progress: float, layer: int, num_layers: int = 4, overlap: float = 0.35) -> float:
    """Tinh he so dich chuyen [0..1] cho tung tang (tang 1 tach truoc, tang sau tach sau)."""
    p = _clamp(progress, 0.0, 1.0)
    if p <= 0.0:
        return 0.0
    if p >= 1.0:
        return 1.0
    n = max(1, int(num_layers))
    if n == 1:
        return smootherstep(p)
    idx = max(0, min(n - 1, int(layer) - 1))
    span = 1.0 / (n - (n - 1) * _clamp(overlap, 0.0, 0.7))
    step = span * (1.0 - _clamp(overlap, 0.0, 0.7))
    start = idx * step
    return smootherstep((p - start) / max(1e-4, span))


def _wrap_angle_rad(delta: float) -> float:
    return (delta + math.pi) % (2.0 * math.pi) - math.pi


class StagedExplodeSolver:
    """Tinh do dich chuyen 3D cua tung chi tiet theo tang va che do co lap cum."""

    def __init__(self, num_layers: int = 4, overlap: float = 0.35):
        self.num_layers = max(1, int(num_layers))
        self.overlap = float(overlap)

    def factor_for(
        self,
        progress: float,
        layer: int,
        part_group: str = "",
        isolate_group: Optional[str] = None,
        staged: bool = True,
    ) -> float:
        if isolate_group and part_group != isolate_group:
            # Giu yen cac cum ngoai vung co lap de tap trung vao cum dang thao
            return 0.0
        if not staged:
            return _clamp(progress, 0.0, 1.0)
        return staged_factor(progress, layer, self.num_layers, self.overlap)

    def offset_for(
        self,
        progress: float,
        layer: int,
        explode_vec: np.ndarray,
        axis_vec: np.ndarray,
        custom_offset: float = 0.0,
        part_group: str = "",
        isolate_group: Optional[str] = None,
        staged: bool = True,
    ) -> np.ndarray:
        fac = self.factor_for(
            progress=progress,
            layer=layer,
            part_group=part_group,
            isolate_group=isolate_group,
            staged=staged,
        )
        return explode_vec * fac + axis_vec * float(custom_offset)


class SmoothCameraRig:
    """Bo noi suy camera muot theo dt thuc, co lui nhe khi xoay goc rong."""

    def __init__(self, yaw: float = -0.52, pitch: float = 0.42, zoom: float = 1.02, pan: Optional[List[float]] = None):
        self.yaw = float(yaw)
        self.pitch = float(pitch)
        self.zoom = float(zoom)
        self.pan = list(pan) if pan is not None else [170.0, -10.0, 38.0]

        self.target_yaw = self.yaw
        self.target_pitch = self.pitch
        self.target_zoom = self.zoom
        self.target_pan = list(self.pan)
        self.gliding = False

    def snap(self, yaw: float, pitch: float, zoom: float, pan: List[float]) -> None:
        self.yaw = self.target_yaw = float(yaw)
        self.pitch = self.target_pitch = float(pitch)
        self.zoom = self.target_zoom = float(zoom)
        self.pan = [float(pan[0]), float(pan[1]), float(pan[2])]
        self.target_pan = list(self.pan)
        self.gliding = False

    def set_target(self, yaw: float, pitch: float, zoom: float, pan: List[float]) -> None:
        self.target_yaw = float(yaw)
        self.target_pitch = max(-0.25, min(1.54, float(pitch)))
        self.target_zoom = max(0.55, min(4.2, float(zoom)))
        self.target_pan = [float(pan[0]), float(pan[1]), float(pan[2])]
        self.gliding = True

    def set_zoom_target(self, zoom: float) -> None:
        self.target_zoom = max(0.55, min(4.2, float(zoom)))

    def user_override(self, yaw: float, pitch: float, zoom: float, pan: List[float]) -> None:
        """Khi nguoi dung keo chuot/pan: dung glide ngay de tra quyen dieu khien."""
        self.yaw = self.target_yaw = float(yaw)
        self.pitch = self.target_pitch = float(pitch)
        self.pan = [float(pan[0]), float(pan[1]), float(pan[2])]
        self.target_pan = list(self.pan)
        self.zoom = float(zoom)
        self.gliding = False

    def step(self, dt: float, rate: float = 8.0, zoom_rate: float = 14.0) -> bool:
        """Cap nhat trang thai camera theo dt. Tra ve True neu co thay doi."""
        changed = False
        dt_c = max(0.001, min(0.1, float(dt)))
        k = 1.0 - math.exp(-rate * dt_c)
        kz = 1.0 - math.exp(-zoom_rate * dt_c)

        if self.gliding:
            dyaw = _wrap_angle_rad(self.target_yaw - self.yaw)
            dpitch = self.target_pitch - self.pitch
            dpan = [self.target_pan[i] - self.pan[i] for i in range(3)]
            dist_pan = max(abs(x) for x in dpan)
            if abs(dyaw) > 1e-4 or abs(dpitch) > 1e-4 or dist_pan > 0.05:
                self.yaw += dyaw * k
                self.pitch += dpitch * k
                for i in range(3):
                    self.pan[i] += dpan[i] * k
                changed = True
            else:
                self.yaw = self.target_yaw
                self.pitch = self.target_pitch
                self.pan = list(self.target_pan)
                self.gliding = False
                changed = True

        dz = self.target_zoom - self.zoom
        if abs(dz) > 1e-4:
            self.zoom += dz * kz
            changed = True
        elif dz != 0.0:
            self.zoom = self.target_zoom
            changed = True

        return changed


@dataclass
class TourFrame:
    step_index: int
    step_id: str
    label: str
    preset: Optional[str]
    cut_mode: str
    isolate_group: Optional[str]
    explode: float
    alice_deg: float
    bob_deg: float
    step_entered: bool


DEFAULT_TOUR_STEPS: List[dict] = [
    {"id": "overview", "label": "Tổng thể", "duration": 2.8, "preset": "iso", "cut_mode": "solid", "isolate_group": None, "explode": 0.0},
    {"id": "xray", "label": "X-ray xuyên vỏ", "duration": 2.8, "preset": "live", "cut_mode": "xray", "isolate_group": None, "explode": 0.0},
    {"id": "explode", "label": "Tháo tung theo tầng", "duration": 3.4, "preset": "iso", "cut_mode": "solid", "isolate_group": None, "explode": 1.0},
    {"id": "reassemble", "label": "Lắp lại hoàn chỉnh", "duration": 2.4, "preset": "iso", "cut_mode": "solid", "isolate_group": None, "explode": 0.0},
]


class AutoTourDirector:
    """Bo dao dien tham quan tu dong, nha quyen tuc thi khi nguoi dung cham chuot/phim."""

    def __init__(self, steps: Optional[List[dict]] = None, loop: bool = True):
        self.steps: List[dict] = list(steps) if steps else list(DEFAULT_TOUR_STEPS)
        self.loop = bool(loop)
        self.active = False
        self.elapsed = 0.0
        self._last_step_idx = -1
        self._total_duration = sum(max(0.5, float(s.get("duration", 3.0))) for s in self.steps)

    @property
    def total_duration(self) -> float:
        return self._total_duration

    def start(self) -> None:
        self.active = True
        self.elapsed = 0.0
        self._last_step_idx = -1

    def stop(self) -> None:
        self.active = False
        self._last_step_idx = -1

    def take_over(self) -> bool:
        """Nguoi dung can thiep -> dung tour ngay. Tra ve True neu tour dang chay."""
        if not self.active:
            return False
        self.stop()
        return True

    def advance(self, dt: float) -> Optional[TourFrame]:
        if not self.active or not self.steps:
            return None
        self.elapsed += max(0.0, float(dt))
        return self.sample(self.elapsed)

    def sample(self, t: float) -> Optional[TourFrame]:
        if not self.steps:
            return None
        total = max(0.5, self._total_duration)
        if self.loop:
            cur_t = t % total
        else:
            if t >= total:
                self.stop()
                cur_t = total - 1e-4
            else:
                cur_t = max(0.0, t)

        acc = 0.0
        chosen_idx = len(self.steps) - 1
        local_t = 0.0
        for i, step in enumerate(self.steps):
            dur = max(0.5, float(step.get("duration", 3.0)))
            if cur_t < acc + dur or i == len(self.steps) - 1:
                chosen_idx = i
                local_t = max(0.0, min(dur, cur_t - acc))
                break
            acc += dur

        s = self.steps[chosen_idx]
        dur = max(0.5, float(s.get("duration", 3.0)))
        entered = chosen_idx != self._last_step_idx
        self._last_step_idx = chosen_idx

        prev_s = self.steps[(chosen_idx - 1) % len(self.steps)] if chosen_idx > 0 else s
        ex0 = float(prev_s.get("explode", 0.0))
        ex1 = float(s.get("explode", 0.0))
        # Noi suy explode trong 55% dau cua moi buoc, sau do giu yen de de quan sat
        ex_k = smootherstep(local_t / max(0.2, dur * 0.55))
        explode = ex0 + (ex1 - ex0) * ex_k

        return TourFrame(
            step_index=chosen_idx,
            step_id=str(s.get("id", f"step_{chosen_idx}")),
            label=str(s.get("label", "")),
            preset=s.get("preset"),
            cut_mode=str(s.get("cut_mode", "solid")),
            isolate_group=s.get("isolate_group") or None,
            explode=explode,
            alice_deg=float(s.get("alice_deg", 0.0)),
            bob_deg=float(s.get("bob_deg", 0.0)),
            step_entered=entered,
        )


class PerfTierGuard:
    """Theo doi thoi gian khung hinh va tu ha bac tai de chong giat/crash tren may yeu.

    Tier 0 (HIGH): 60 FPS (16 ms), day du hieu ung & nhan chi dan.
    Tier 1 (BALANCED): 30 FPS (33 ms), cap nhat nhan cach nhip.
    Tier 2 (LITE): 30 FPS (33 ms), giam hieu ung & tam tat nhan khi dang keo chuot.
    """

    TIER_LABELS: Dict[int, str] = {0: "60 FPS", 1: "30 FPS", 2: "Nhẹ"}
    TIER_INTERVAL_MS: Dict[int, int] = {0: 16, 1: 33, 2: 33}

    def __init__(self, initial_tier: int = 0, slow_threshold_s: float = 0.042, window_frames: int = 12):
        self.tier = max(0, min(2, int(initial_tier)))
        self.manual_lock = False
        self.slow_threshold_s = float(slow_threshold_s)
        self.window_frames = max(4, int(window_frames))
        self._samples: List[float] = []
        self._slow_windows = 0

    @property
    def interval_ms(self) -> int:
        return self.TIER_INTERVAL_MS[self.tier]

    @property
    def label(self) -> str:
        return self.TIER_LABELS[self.tier]

    @property
    def callout_stride(self) -> int:
        return 1 if self.tier == 0 else (2 if self.tier == 1 else 3)

    @property
    def simplify_effects(self) -> bool:
        return self.tier >= 2

    def force_tier(self, tier: int, lock: bool = True) -> int:
        self.tier = max(0, min(2, int(tier)))
        self.manual_lock = bool(lock)
        self._samples.clear()
        self._slow_windows = 0
        return self.tier

    def cycle_tier(self) -> int:
        nxt = (self.tier + 1) % 3
        return self.force_tier(nxt, lock=True)

    def record_dt(self, dt: float) -> Optional[int]:
        """Ghi nhan dt frame. Tra ve tier moi neu vua tu ha bac, nguoc lai None."""
        if self.manual_lock or self.tier >= 2:
            return None
        if dt <= 0.0:
            return None
        self._samples.append(min(0.25, float(dt)))
        if len(self._samples) < self.window_frames:
            return None
        avg = sum(self._samples) / len(self._samples)
        self._samples.clear()
        if avg > self.slow_threshold_s:
            self._slow_windows += 1
            if self._slow_windows >= 1:
                self._slow_windows = 0
                self.tier += 1
                return self.tier
        else:
            self._slow_windows = 0
        return None

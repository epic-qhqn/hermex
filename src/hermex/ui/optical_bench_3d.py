"""Buong Quang hoc 3D OpenGL GPU (60 FPS Z-buffer) + Lat cat 3D xoay dong bo theo hoat dong thuc."""
import base64
import ctypes
import json
import math
import os
import random
import sys
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPen
from PyQt6.QtOpenGL import (
    QOpenGLBuffer,
    QOpenGLShader,
    QOpenGLShaderProgram,
    QOpenGLVersionFunctionsFactory,
    QOpenGLVersionProfile,
)
from PyQt6.QtOpenGLWidgets import QOpenGLWidget
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.calibration import APP_DIR, ROOT_DIR
from ..core.qkd_engine import DEFAULT_LASER_PWM, pwm_to_visual_brightness
from .teardown import (
    AutoTourDirector,
    ModelPackage,
    PerfTierGuard,
    SmoothCameraRig,
    StagedExplodeSolver,
    load_model_package,
)
from .teardown.callout_overlay import CalloutOverlayWidget, project_3d_to_2d
from .teardown.teardown_controls import TeardownControlsBar

MODEL_JSON_PATH = os.path.join(APP_DIR, "assets", "hermex_model_3d.json")
WEB_3D_HTML_PATH = os.path.join(ROOT_DIR, "web", "mo-hinh-3d.html")

Z_TIA = 74.0
Z_SERVO = 33.75  # z_tia - 40.25

# Toa do doc theo truc X (mm) cua quang trinh, dung de chay xung anh sang
BEAM_X0 = 24.0        # mieng Laser
BEAM_X1 = 327.0       # mat cam bien LDR
X_FILM_ALICE = 81.5
X_SLOT = 165.0        # tram giua (khe Eve / vat can)
X_FILM_BOB = 256.5
SERVO_MAX_DPS = 320.0  # MG996R quay nhanh nhat khoang 0,17 s / 60 do
PHOTON_MAX = 12

# Cac chi tiet se duoc an hoac mo trong che do Lat cat 3D de nhin thang vao tia laser + LDR
CUTAWAY_HIDE_PARTS = {
    "pheu_cam_bien",
    "de_cam_bien",
    "khay_ldr",
    "ref_hop_alice_dt7009c",
    "ref_hop_bob_dt7009c",
    "khay_hop_alice",
    "khay_hop_bob",
    "ref_oc_hop_alice",
    "ref_oc_hop_bob",
}

CAMERA_PRESETS = {
    "live":  ("Mở vỏ hoạt động", -0.34, 0.30, 1.32, [175.0, -5.0, 56.0]),
    "iso":   ("Tổng thể",         -0.52, 0.42, 1.02, [170.0, -10.0, 38.0]),
    "front": ("Mặt trước",         0.00, 0.08, 1.18, [170.0,   0.0, 46.0]),
    "top":   ("Từ trên",           0.00, 1.44, 1.04, [170.0, -12.0, 36.0]),
    "laser": ("Đầu Laser",        -0.68, 0.34, 2.25, [ 14.0,   0.0, 62.0]),
    "ldr":   ("Cảm biến LDR",      0.62, 0.34, 2.25, [315.0,   0.0, 58.0]),
}


def _decode_interleaved_vbo(b64_str: str) -> Tuple[np.ndarray, int]:
    """Giai ma base64 Int16 -> mang float32 xen ke [x,y,z, nx,ny,nz] cho VBO GPU."""
    raw = base64.b64decode(b64_str)
    if not raw:
        return np.zeros((0,), dtype=np.float32), 0
    q = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 50.0
    tris = q.reshape(-1, 3, 3)
    e1 = tris[:, 1, :] - tris[:, 0, :]
    e2 = tris[:, 2, :] - tris[:, 0, :]
    norms = np.cross(e1, e2)
    lens = np.linalg.norm(norms, axis=1, keepdims=True)
    lens[lens < 1e-6] = 1.0
    norms /= lens
    norms3 = np.repeat(norms[:, None, :], 3, axis=1)  # (N, 3, 3)
    interleaved = np.concatenate([tris, norms3], axis=2).astype(np.float32)  # (N, 3, 6)
    return interleaved.reshape(-1), len(tris) * 3


def _build_disc_vbo(cx: float, radius: float, thickness: float) -> Tuple[np.ndarray, int]:
    """Tao hinh tru mong lam tam phim phan cuc ben trong vong xoay (tam Y=0, Z=Z_TIA)."""
    segs = 28
    x0, x1 = cx - thickness * 0.5, cx + thickness * 0.5
    verts: List[float] = []
    for i in range(segs):
        a0 = 2.0 * math.pi * i / segs
        a1 = 2.0 * math.pi * (i + 1) / segs
        y0, z0 = radius * math.cos(a0), Z_TIA + radius * math.sin(a0)
        y1, z1 = radius * math.cos(a1), Z_TIA + radius * math.sin(a1)
        # Mat truoc (-X) va sau (+X)
        for p0, p1, p2, nx in (
            ((x0, 0.0, Z_TIA), (x0, y1, z1), (x0, y0, z0), -1.0),
            ((x1, 0.0, Z_TIA), (x1, y0, z0), (x1, y1, z1),  1.0),
        ):
            verts.extend([*p0, nx, 0.0, 0.0, *p1, nx, 0.0, 0.0, *p2, nx, 0.0, 0.0])
    arr = np.array(verts, dtype=np.float32)
    return arr, len(arr) // 6


def _build_box_vbo(
    x0: float, x1: float, y0: float, y1: float, z0: float, z1: float
) -> Tuple[np.ndarray, int]:
    """Tao khoi hop don gian (dung cho vach chi goc phan cuc hoac the khe giua Eve/Vat can)."""
    faces = [
        # (p0, p1, p2, p3, normal)
        ((x0, y0, z0), (x0, y1, z0), (x0, y1, z1), (x0, y0, z1), (-1, 0, 0)),
        ((x1, y0, z0), (x1, y0, z1), (x1, y1, z1), (x1, y1, z0), ( 1, 0, 0)),
        ((x0, y0, z0), (x0, y0, z1), (x1, y0, z1), (x1, y0, z0), (0, -1, 0)),
        ((x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1), (0,  1, 0)),
        ((x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (0, 0, -1)),
        ((x0, y0, z1), (x0, y1, z1), (x1, y1, z1), (x1, y0, z1), (0, 0,  1)),
    ]
    verts: List[float] = []
    for p0, p1, p2, p3, n in faces:
        for tri in ((p0, p1, p2), (p0, p2, p3)):
            for pt in tri:
                verts.extend([pt[0], pt[1], pt[2], float(n[0]), float(n[1]), float(n[2])])
    arr = np.array(verts, dtype=np.float32)
    return arr, len(arr) // 6


def _mat4_perspective(fov_y_rad: float, aspect: float, near: float, far: float) -> np.ndarray:
    f = 1.0 / math.tan(fov_y_rad * 0.5)
    m = np.zeros((4, 4), dtype=np.float32)
    m[0, 0] = f / max(0.01, aspect)
    m[1, 1] = f
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = (2.0 * far * near) / (near - far)
    m[3, 2] = -1.0
    return m


def _mat4_translate(tx: float, ty: float, tz: float) -> np.ndarray:
    m = np.eye(4, dtype=np.float32)
    m[0, 3], m[1, 3], m[2, 3] = tx, ty, tz
    return m


def _mat4_rot_x(deg: float) -> np.ndarray:
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    m = np.eye(4, dtype=np.float32)
    m[1, 1], m[1, 2] = c, -s
    m[2, 1], m[2, 2] = s, c
    return m


def _mat4_rot_z(rad: float) -> np.ndarray:
    c, s = math.cos(rad), math.sin(rad)
    m = np.eye(4, dtype=np.float32)
    m[0, 0], m[0, 1] = c, -s
    m[1, 0], m[1, 1] = s, c
    return m


def _mat4_rot_x_rad(rad: float) -> np.ndarray:
    c, s = math.cos(rad), math.sin(rad)
    m = np.eye(4, dtype=np.float32)
    m[1, 1], m[1, 2] = c, -s
    m[2, 1], m[2, 2] = s, c
    return m


def _rot_around_yz_pivot(deg: float, py: float, pz: float) -> np.ndarray:
    """Ma tran xoay quanh truc X tai tam (py, pz) trong khong gian 3D."""
    return _mat4_translate(0.0, py, pz) @ _mat4_rot_x(deg) @ _mat4_translate(0.0, -py, -pz)


def _basis_of(deg: float) -> str:
    """'+' cho 0/90 do, 'x' cho 45/135 do, '?' cho goc le (hieu chuan)."""
    m = float(deg) % 90.0
    if m < 12.0 or m > 78.0:
        return "+"
    if abs(m - 45.0) < 12.0:
        return "x"
    return "?"


def _malus(a_deg: float, b_deg: float) -> float:
    """Dinh luat Malus: ti le anh sang qua kinh phan cuc."""
    return math.cos(math.radians(a_deg - b_deg)) ** 2


@dataclass
class _Photon3D:
    """1 xung anh sang bay doc tia Laser (hien thi bang thanh phan cuc xoay theo goc that)."""
    x: float = BEAM_X0
    speed: float = 340.0       # mm/s
    stage: int = 0             # 0 truoc Alice, 1 sau Alice, 2 sau tram giua, 3 sau Bob
    pol: float = 0.0           # goc phan cuc hien tai (do)
    alice_deg: float = 0.0
    basis_a: str = "?"
    bright: float = 1.0        # 0..1 sau cac lan qua kinh
    eve: bool = False
    blocked: bool = False
    alpha: float = 1.0
    matched: Optional[bool] = None
    p0: float = 1.0
    bob_deg: float = 0.0
    bob_basis: str = "?"
    a_cmd: Optional[float] = None   # goc Alice theo lenh luc ban (servo ve co the tre hon)
    b_cmd: Optional[float] = None   # goc Bob theo lenh cua luot nay


def _read_gl_pixel_rgba(rx: int, ry: int) -> Optional[Tuple[int, int, int, int]]:
    """Doc 1 pixel RGBA tu framebuffer OpenGL, tranh loi chu ky PyQt6 glReadPixels."""
    try:
        if sys.platform == "win32":
            buf = (ctypes.c_ubyte * 4)()
            ctypes.windll.opengl32.glReadPixels(
                int(rx), int(ry), 1, 1, 0x1908, 0x1401, buf
            )
            return (int(buf[0]), int(buf[1]), int(buf[2]), int(buf[3]))
    except Exception:
        return None
    return None


class _PartEntry:
    def __init__(self, idx: int, meta: dict, layer: int = 2, explode_override: Optional[List[float]] = None):
        self.idx = idx
        self.ten: str = meta["ten"]
        self.group: str = str(meta.get("group", ""))
        self.meta: dict = meta
        self.layer: int = int(layer)
        self.vbo_data, self.vert_count = _decode_interleaved_vbo(meta["v"])
        ex = explode_override if explode_override is not None else meta.get("explode", [0.0, 0.0, 35.0])
        ex_arr = np.array(ex, dtype=np.float32)
        ex_len = float(np.linalg.norm(ex_arr)) or 1.0
        self.explode_vec = ex_arr
        self.axis_vec = ex_arr / ex_len
        c = meta.get("center", [0.0, 0.0, 0.0])
        self.center = np.array(
            [float(c[0]), float(c[1]), float(c[2])] if isinstance(c, (list, tuple)) and len(c) == 3 else [0.0, 0.0, 0.0],
            dtype=np.float32,
        )
        self.color = np.array(meta.get("mau", [0.5, 0.55, 0.7]), dtype=np.float32)
        self.alpha = float(meta.get("alpha", 1.0))
        self.visible: bool = True
        self.custom_offset: float = 0.0
        self.gl_vbo: Optional[QOpenGLBuffer] = None


def load_hermex_3d_parts(model_path: Optional[str] = None, config_path: Optional[str] = None) -> Tuple[List[dict], List[_PartEntry]]:
    pkg = load_model_package(model_path=model_path or MODEL_JSON_PATH, config_path=config_path)
    parts = [
        _PartEntry(
            i,
            pm,
            layer=pkg.config.layer_of(str(pm.get("ten", "")), str(pm.get("group", ""))),
            explode_override=pkg.config.explode_of(str(pm.get("ten", "")), pm.get("explode", [0.0, 0.0, 35.0])),
        )
        for i, pm in enumerate(pkg.parts_meta)
    ]
    return list(pkg.groups), parts


class OpenGLBenchWidget(QOpenGLWidget):
    """Widget 3D GPU Z-buffer muot 60 FPS: lat cat 3D xoay theo goc Alice/Bob & PWM Laser."""

    part_clicked = pyqtSignal(object)  # _PartEntry | None
    photon_measured = pyqtSignal(dict)  # ket qua 1 xung khi toi cam bien LDR
    user_interacted = pyqtSignal()      # nguoi dung cham chuot/cuon -> nha quyen Auto-Tour
    perf_tier_changed = pyqtSignal(int, str)  # (tier, label)
    callouts_updated = pyqtSignal(list) # danh sach nhan da chieu 2D
    group_focus_requested = pyqtSignal(object)  # str | None khi dup chuot vao cum

    def __init__(
        self,
        groups: Optional[List[dict]] = None,
        parts: Optional[List[_PartEntry]] = None,
        cutaway_default: bool = True,
        parent=None,
        model_pkg: Optional[ModelPackage] = None,
    ):
        super().__init__(parent)
        self.model_pkg = model_pkg or load_model_package(model_path=MODEL_JSON_PATH)
        if groups is None or parts is None:
            groups = list(self.model_pkg.groups)
            parts = [
                _PartEntry(
                    i,
                    pm,
                    layer=self.model_pkg.config.layer_of(str(pm.get("ten", "")), str(pm.get("group", ""))),
                    explode_override=self.model_pkg.config.explode_of(str(pm.get("ten", "")), pm.get("explode", [0.0, 0.0, 35.0])),
                )
                for i, pm in enumerate(self.model_pkg.parts_meta)
            ]
        self.groups = groups
        self.parts = parts
        self.part_by_name: Dict[str, _PartEntry] = {p.ten: p for p in self.parts}

        self.setMinimumHeight(200)
        self.cut_mode: str = "cutaway" if cutaway_default else "solid"
        self.cutaway_mode: bool = cutaway_default
        self.isolate_group: Optional[str] = None
        self.staged_explode: bool = True
        self.explode: float = 0.0
        self._target_explode: float = 0.0
        self.show_laser: bool = True
        self.show_refs: bool = True
        self.selected_part: Optional[_PartEntry] = None

        self._cutaway_hide_parts = set(self.model_pkg.config.cutaway_hide_parts) or set(CUTAWAY_HIDE_PARTS)
        self._xray_parts = set(self.model_pkg.config.xray_parts) or set(CUTAWAY_HIDE_PARTS)
        self.explode_solver = StagedExplodeSolver(num_layers=self.model_pkg.config.num_layers, overlap=0.45)
        self.perf_guard = PerfTierGuard(initial_tier=0)
        self._frame_counter: int = 0
        self._last_mvp: Optional[np.ndarray] = None
        self._callouts_enabled: bool = False

        # Trang thai hoat dong thuc (xoay muot 60 FPS)
        self._target_alice_deg: float = 0.0
        self._cur_alice_deg: float = 0.0
        self._target_bob_deg: float = 0.0
        self._cur_bob_deg: float = 0.0
        self._laser_pwm: int = DEFAULT_LASER_PWM
        self._channel_state: str = "IDLE"  # IDLE | GREEN | YELLOW | RED
        self._channel_item: str = "clean"
        self._mean_l: Optional[float] = None
        self._active_role: str = "Alice"

        # Trang thai chay xung anh sang (minh hoa qua trinh truyen khoa)
        self._photons: List[_Photon3D] = []
        self._pulse_mode: bool = False      # True: tia nen mo di, chi xung sang
        self._bob_known: bool = False       # da nhan goc Bob (may Alice co the khong biet)
        self._laser_flash: float = 0.0
        self._ldr_flash: float = 0.0
        self._ldr_col: Tuple[float, float, float] = (0.0, 0.90, 0.66)
        self._slot_flash: float = 0.0
        self._slot_col: Tuple[float, float, float] = (1.0, 0.83, 0.23)
        self._last_t: float = time.perf_counter()

        preset_key = "live" if cutaway_default else "iso"
        _, y, p, z, pan = CAMERA_PRESETS[preset_key]
        self.cam_rig = SmoothCameraRig(yaw=y, pitch=p, zoom=z, pan=list(pan))
        self.yaw, self.pitch, self.zoom, self.pan = y, p, z, list(pan)
        self._zoom_target = self.zoom  # dich zoom: banh xe chuot doi dich, khung hinh tien dan toi do (muot, khong nhay coc)

        self._gl_ready = False
        self._gl = None
        self._prog: Optional[QOpenGLShaderProgram] = None
        self._aux_vbos: Dict[str, Tuple[QOpenGLBuffer, int]] = {}
        self._dragging = False
        self._drag_mode = "rot"
        self._last_pos = QPointF()
        self._down_pos = QPointF()
        self._pending_pick: Optional[Tuple[float, float]] = None
        self._pending_double_pick: Optional[Tuple[float, float]] = None
        self.turntable: bool = False

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(self.perf_guard.interval_ms)
        self._anim_timer.timeout.connect(self._step_animation)
        self._anim_timer.start()

    def showEvent(self, ev):
        super().showEvent(ev)
        self._last_t = time.perf_counter()
        if not self._anim_timer.isActive():
            self._anim_timer.start()

    def hideEvent(self, ev):
        self._anim_timer.stop()
        super().hideEvent(ev)

    # --- API DIEU KHIEN DONG BO PHAN CUNG ---
    def set_active_role(self, role: str):
        self._active_role = role
        self.update()

    def set_angle(self, role: str, angle: Optional[int]):
        if angle is None:
            return
        if role == "Alice":
            self._target_alice_deg = float(angle)
        else:
            self._target_bob_deg = float(angle)
            self._bob_known = True
        self.update()

    def set_laser_pwm(self, pwm: int):
        self._laser_pwm = max(0, min(255, int(pwm)))
        self.update()

    def set_channel_state(self, state: str, mean_l: Optional[float] = None):
        self._channel_state = state or "IDLE"
        self._mean_l = mean_l
        self.update()

    def set_channel_item(self, item: str):
        self._channel_item = item or "clean"
        self.update()

    def set_cutaway(self, on: bool):
        self.set_cut_mode("cutaway" if on else "solid")

    def set_cut_mode(self, mode: str):
        m = str(mode or "solid").lower()
        if m not in ("solid", "cutaway", "xray"):
            m = "solid"
        self.cut_mode = m
        self.cutaway_mode = (m == "cutaway")
        self._emit_callouts()
        self.update()

    def set_isolate_group(self, group_id: Optional[str], focus_camera: bool = True):
        self.isolate_group = group_id if group_id else None
        if focus_camera:
            if self.isolate_group:
                cam = self.model_pkg.get_group_camera(self.isolate_group)
                if cam is not None:
                    self.cam_rig.set_target(cam.yaw, cam.pitch, cam.zoom, list(cam.pan))
            else:
                _, y, p, z, pan = CAMERA_PRESETS["iso"]
                self.cam_rig.set_target(y, p, z, list(pan))
        self._emit_callouts()
        self.update()

    def set_staged_explode(self, on: bool):
        self.staged_explode = bool(on)
        self.update()

    def set_turntable(self, on: bool):
        self.turntable = bool(on)
        self.update()

    def set_callouts_enabled(self, on: bool):
        self._callouts_enabled = bool(on)
        if on:
            self._emit_callouts()

    def set_perf_tier(self, tier: int, lock: bool = True) -> int:
        t = self.perf_guard.force_tier(tier, lock=lock)
        self._anim_timer.setInterval(self.perf_guard.interval_ms)
        self.perf_tier_changed.emit(t, self.perf_guard.label)
        return t

    def cycle_perf_tier(self) -> int:
        t = self.perf_guard.cycle_tier()
        self._anim_timer.setInterval(self.perf_guard.interval_ms)
        self.perf_tier_changed.emit(t, self.perf_guard.label)
        return t

    def apply_preset(self, key: str, smooth: bool = False):
        _, y, p, z, pan = CAMERA_PRESETS.get(key, CAMERA_PRESETS["live"])
        if smooth:
            self.cam_rig.set_target(y, p, z, list(pan))
        else:
            self.cam_rig.snap(y, p, z, list(pan))
            self.yaw, self.pitch, self.zoom, self.pan = y, p, z, list(pan)
            self._zoom_target = self.zoom
        self.update()

    def set_explode_target(self, val: float, instant: bool = False):
        v = max(0.0, min(1.0, float(val)))
        self._target_explode = v
        if instant:
            self.explode = v
        self.update()

    def reset_view(self):
        self.explode = 0.0
        self._target_explode = 0.0
        self.isolate_group = None
        self.turntable = False
        for pt in self.parts:
            pt.visible = True
            pt.custom_offset = 0.0
        self.show_laser = True
        self.show_refs = True
        self.selected_part = None
        self.apply_preset("live" if self.cutaway_mode else "iso")

    # --- API CHAY XUNG ANH SANG ---
    def set_pulse_mode(self, on: bool):
        """Bat khi dang truyen khoa: tia nen mo di de thay ro tung xung chay qua."""
        self._pulse_mode = bool(on)
        self.update()

    def servo_settled(self) -> bool:
        return (abs(self._cur_alice_deg - self._target_alice_deg) < 0.4
                and abs(self._cur_bob_deg - self._target_bob_deg) < 0.4)

    def fire_photon(self, speed: float = 340.0, alice_deg: Optional[float] = None, bob_deg: Optional[float] = None) -> bool:
        """Ban 1 xung tu Laser: bay qua kinh Alice, tram giua, kinh Bob roi toi LDR.

        alice_deg/bob_deg: goc theo lenh cua luot nay. Khi phien chay nhanh hon toc do quay cua servo ve,
        xung van mang dung goc cua luot do (None = lay goc vong xoay luc xung bay qua)."""
        if len(self._photons) >= PHOTON_MAX or self._laser_pwm <= 0:
            return False
        self._photons.append(_Photon3D(speed=max(80.0, float(speed)), a_cmd=alice_deg, b_cmd=bob_deg))
        self._laser_flash = 1.0
        self.update()
        return True

    def assign_bob_angle(self, deg: float) -> bool:
        """Gan goc Bob cho xung moi nhat con thieu goc (goc Bob co the toi sau lenh bat Laser)."""
        for ph in reversed(self._photons):
            if ph.b_cmd is None and ph.stage < 3 and not ph.blocked:
                ph.b_cmd = float(deg)
                return True
        return False

    def clear_photons(self):
        self._photons.clear()
        self._ldr_flash = 0.0
        self._slot_flash = 0.0
        self._laser_flash = 0.0
        self.update()

    def reset_live_state(self):
        self.clear_photons()
        self._bob_known = False

    def _eve_angle(self) -> Optional[float]:
        if self._channel_item.startswith("eve_"):
            try:
                return float(self._channel_item.split("_", 1)[1])
            except ValueError:
                return 22.5
        if self._channel_state == "RED":
            return 22.5
        return None

    def _is_blocked_slot(self) -> bool:
        return self._channel_item == "obstacle" or self._channel_state == "YELLOW"

    def _photon_at_slot(self, ph: _Photon3D):
        ph.stage = 2
        if self._is_blocked_slot():
            ph.blocked = True
            ph.speed = 0.0
            ph.x = X_SLOT - 7.0
            self._slot_flash = 1.0
            self._slot_col = (1.0, 0.83, 0.23)
            return
        eve = self._eve_angle()
        if eve is not None:
            ph.bright *= _malus(ph.pol, eve)
            ph.pol = eve
            ph.eve = True
            self._slot_flash = 1.0
            self._slot_col = (1.0, 0.18, 0.32)
        elif self._channel_item == "plastic":
            ph.bright *= 0.8

    def _photon_at_bob(self, ph: _Photon3D):
        ph.stage = 3
        beta = ph.b_cmd if ph.b_cmd is not None else self._cur_bob_deg
        ph.bob_deg = beta
        ph.bob_basis = _basis_of(beta)
        ph.p0 = _malus(ph.pol, beta)
        if self._bob_known:
            ph.bright *= ph.p0
            ph.matched = bool(ph.basis_a != "?" and ph.basis_a == ph.bob_basis)
        else:
            # May nay chua biet goc Bob (Bob o may kia): ve xung do mo 50%
            ph.bright *= 0.5
            ph.matched = None
        ph.pol = beta

    def _photon_done(self, ph: _Photon3D):
        info = {
            "alice_deg": ph.alice_deg,
            "bob_deg": ph.bob_deg,
            "basis_a": ph.basis_a,
            "basis_b": ph.bob_basis,
            "matched": ph.matched,
            "lum": ph.bright,
            "p0": ph.p0,
            "eve": ph.eve,
            "blocked": ph.blocked,
        }
        if not ph.blocked:
            self._ldr_flash = 1.0
            if ph.eve:
                self._ldr_col = (1.0, 0.32, 0.40)
            elif ph.matched is False:
                self._ldr_col = (0.45, 0.55, 1.0)
            else:
                self._ldr_col = (0.0, 0.90, 0.66)
        self.photon_measured.emit(info)

    def _advance_photons(self, dt: float):
        done: List[_Photon3D] = []
        for ph in self._photons:
            if ph.blocked:
                ph.alpha -= 2.6 * dt
                if ph.alpha <= 0.0:
                    done.append(ph)
                continue
            ph.x += ph.speed * dt
            if ph.stage == 0 and ph.x >= X_FILM_ALICE:
                ph.stage = 1
                ph.pol = ph.a_cmd if ph.a_cmd is not None else self._cur_alice_deg
                ph.alice_deg = ph.pol
                ph.basis_a = _basis_of(ph.pol)
            if ph.stage == 1 and ph.x >= X_SLOT:
                self._photon_at_slot(ph)
                if ph.blocked:
                    self._photon_done(ph)
                    continue
            if ph.stage == 2 and ph.x >= X_FILM_BOB:
                self._photon_at_bob(ph)
            if ph.x >= BEAM_X1:
                self._photon_done(ph)
                done.append(ph)
        for ph in done:
            if ph in self._photons:
                self._photons.remove(ph)

    def _step_animation(self):
        now = time.perf_counter()
        raw_dt = max(0.001, now - self._last_t)
        dt = min(0.05, raw_dt)
        self._last_t = now
        changed = False

        # Theo doi frame time de tu ha bac tai tren may yeu (khong bao gio treo)
        new_tier = self.perf_guard.record_dt(raw_dt)
        if new_tier is not None:
            self._anim_timer.setInterval(self.perf_guard.interval_ms)
            self.perf_tier_changed.emit(new_tier, self.perf_guard.label)

        # Servo quay deu toc do thuc (cham dan khi gan dich), khong nhay coc
        for attr_cur, attr_tgt in (("_cur_alice_deg", "_target_alice_deg"), ("_cur_bob_deg", "_target_bob_deg")):
            cur = getattr(self, attr_cur)
            tgt = getattr(self, attr_tgt)
            d = tgt - cur
            if abs(d) > 0.05:
                v = min(SERVO_MAX_DPS, 70.0 + abs(d) * 9.0)
                step = min(abs(d), v * dt)
                setattr(self, attr_cur, cur + math.copysign(step, d))
                changed = True
            elif cur != tgt:
                setattr(self, attr_cur, tgt)
                changed = True

        if self._photons:
            self._advance_photons(dt)
            changed = True
        for name, rate in (("_laser_flash", 4.0), ("_ldr_flash", 2.2), ("_slot_flash", 2.6)):
            v = getattr(self, name)
            if v > 0.0:
                setattr(self, name, max(0.0, v - rate * dt))
                changed = True

        # Noi suy tach tang muot khi keo slider hoac bam Bung/Lap
        dex = self._target_explode - self.explode
        if abs(dex) > 5e-4:
            self.explode += dex * (1.0 - math.exp(-10.0 * dt))
            changed = True
        elif dex != 0.0:
            self.explode = self._target_explode
            changed = True

        # Ban quay tu dong 360 do khi khong keo chuot / khong dang chuyen goc
        if self.turntable and not self._dragging and not self.cam_rig.gliding:
            self.yaw += 0.38 * dt
            self.cam_rig.yaw = self.yaw
            self.cam_rig.target_yaw = self.yaw
            changed = True

        # Noi suy camera muot + zoom target
        self.cam_rig.set_zoom_target(self._zoom_target)
        if self.cam_rig.step(dt):
            self.yaw = self.cam_rig.yaw
            self.pitch = self.cam_rig.pitch
            self.zoom = self.cam_rig.zoom
            self.pan = list(self.cam_rig.pan)
            changed = True
        if changed:
            self.update()

    # --- OPENGL PIPELINE ---
    def initializeGL(self):
        ctx = self.context()
        if not ctx or not ctx.isValid():
            return
        prof = QOpenGLVersionProfile()
        prof.setVersion(2, 1)
        funcs = QOpenGLVersionFunctionsFactory.get(prof, ctx)
        if funcs is None:
            return
        funcs.initializeOpenGLFunctions()
        self._gl = funcs

        prog = QOpenGLShaderProgram(self)
        vs = """
        attribute vec3 aPos;
        attribute vec3 aNorm;
        uniform mat4 uMvp;
        uniform mat4 uModel;
        varying vec3 vNorm;
        void main() {
            vNorm = (uModel * vec4(aNorm, 0.0)).xyz;
            gl_Position = uMvp * uModel * vec4(aPos, 1.0);
        }
        """
        fs = """
        uniform vec3 uColor;
        uniform float uAlpha;
        uniform float uGlow;
        uniform float uSelected;
        varying vec3 vNorm;
        void main() {
            vec3 n = normalize(vNorm);
            vec3 l1 = normalize(vec3(0.45, -0.55, 0.70));
            vec3 l2 = normalize(vec3(-0.60, 0.45, 0.35));
            float d1 = max(dot(n, l1), 0.0);
            float d1b = max(dot(-n, l1), 0.0) * 0.40;
            float d2 = max(dot(n, l2), 0.0) * 0.38;
            float hemi = 0.28 + 0.16 * max(n.z, 0.0);
            vec3 lit = uColor * (hemi + 0.64 * max(d1, d1b) + d2);
            vec3 base = mix(lit, uColor * 1.18, uGlow);
            vec3 fin = mix(base, mix(base, vec3(1.0, 0.84, 0.23), 0.46) + vec3(0.10, 0.08, 0.0), uSelected);
            gl_FragColor = vec4(fin, uAlpha);
        }
        """
        prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Vertex, vs)
        prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Fragment, fs)
        if not prog.link():
            return
        self._prog = prog

        # Upload VBO cac chi tiet len VRAM 1 lan duy nhat
        for pt in self.parts:
            if pt.vert_count == 0:
                continue
            buf = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
            buf.create()
            buf.bind()
            buf.allocate(pt.vbo_data.tobytes(), pt.vbo_data.nbytes)
            buf.release()
            pt.gl_vbo = buf

        # Upload cac chi tiet phu dong (tam phim Alice/Bob, vach phan cuc, the khe giua)
        aux_specs = {
            "film_alice": _build_disc_vbo(81.5, 9.6, 0.8),
            "film_bob":   _build_disc_vbo(256.5, 9.6, 0.8),
            "bar_alice":  _build_box_vbo(80.6, 82.4, -9.2, 9.2, Z_TIA - 1.1, Z_TIA + 1.1),
            "bar_bob":    _build_box_vbo(255.6, 257.4, -9.2, 9.2, Z_TIA - 1.1, Z_TIA + 1.1),
            "slot_card":  _build_box_vbo(163.2, 166.8, -17.0, 17.0, Z_TIA - 18.0, Z_TIA + 18.0),
            "eve_bar":    _build_box_vbo(162.8, 167.2, -13.0, 13.0, Z_TIA - 1.3, Z_TIA + 1.3),
            # Xung anh sang: cham tron (chua phan cuc), thanh phan cuc, quang, vet sang
            "pho_dot":    _build_box_vbo(-3.2, 3.2, -3.2, 3.2, Z_TIA - 3.2, Z_TIA + 3.2),
            "pho_blade":  _build_box_vbo(-2.4, 2.4, -14.0, 14.0, Z_TIA - 1.7, Z_TIA + 1.7),
            "pho_halo":   _build_box_vbo(-5.0, 5.0, -7.5, 7.5, Z_TIA - 6.5, Z_TIA + 6.5),
            "pho_trail":  _build_box_vbo(-42.0, -2.0, -2.8, 2.8, Z_TIA - 2.8, Z_TIA + 2.8),
            "ldr_glow":   _build_box_vbo(-1.6, 0.0, -8.0, 8.0, Z_TIA - 8.0, Z_TIA + 8.0),
        }
        for name, (arr, cnt) in aux_specs.items():
            b = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
            b.create()
            b.bind()
            b.allocate(arr.tobytes(), arr.nbytes)
            b.release()
            self._aux_vbos[name] = (b, cnt)

        self._gl_ready = True

    def _compute_vp(self, w: int, h: int) -> np.ndarray:
        asp = w / max(1, h)
        fov = 0.50
        dist = max(
            (310.0 + 45.0 * self.explode) / (asp * math.tan(fov * 0.5)),
            (150.0 + 55.0 * self.explode) / math.tan(fov * 0.5),
        ) / self.zoom
        proj = _mat4_perspective(fov, asp, 8.0, 6500.0)
        view = (
            _mat4_translate(0.0, 0.0, -dist)
            @ _mat4_rot_x_rad(self.pitch - math.pi * 0.5)
            @ _mat4_rot_z(self.yaw)
            @ _mat4_translate(-self.pan[0], -self.pan[1], -(self.pan[2] + 20.0 * self.explode))
        )
        return proj @ view

    def _part_offset(self, pt: _PartEntry) -> np.ndarray:
        return self.explode_solver.offset_for(
            progress=self.explode,
            layer=pt.layer,
            explode_vec=pt.explode_vec,
            axis_vec=pt.axis_vec,
            custom_offset=pt.custom_offset,
            part_group=pt.group,
            isolate_group=self.isolate_group,
            staged=self.staged_explode,
        )

    def _part_model_matrix(self, pt: _PartEntry) -> np.ndarray:
        off = self._part_offset(pt)
        t_mat = _mat4_translate(float(off[0]), float(off[1]), float(off[2]))
        # Xoay dong bo theo goc thuc khi khong tach lap rap qua xa
        rot_m = np.eye(4, dtype=np.float32)
        if self.explode < 0.05:
            if pt.ten in ("vong_alice", "phe_alice"):
                rot_m = _rot_around_yz_pivot(self._cur_alice_deg, 0.0, Z_TIA)
            elif pt.ten == "br_servo_alice":
                rot_m = _rot_around_yz_pivot(-self._cur_alice_deg, 0.0, Z_SERVO)
            elif pt.ten in ("vong_bob", "phe_bob"):
                rot_m = _rot_around_yz_pivot(self._cur_bob_deg, 0.0, Z_TIA)
            elif pt.ten == "br_servo_bob":
                rot_m = _rot_around_yz_pivot(-self._cur_bob_deg, 0.0, Z_SERVO)
        return t_mat @ rot_m

    def _is_part_visible(self, pt: _PartEntry) -> bool:
        if not pt.visible:
            return False
        if pt.ten == "ref_tia_laser":
            if not self.show_laser or self.explode > 0.08 or self._laser_pwm <= 0:
                return False
            if self._channel_state == "YELLOW" or self._channel_item == "obstacle":
                return False
        if pt.meta.get("kind") == "ref" and not self.show_refs:
            return False
        if self.cut_mode == "cutaway" and pt.ten in self._cutaway_hide_parts:
            return False
        return True

    def _part_render_style(self, pt: _PartEntry) -> Tuple[List[float], float, float]:
        """Tra ve (color, alpha, glow) sau khi ap dung Cutaway / X-ray / Isolate."""
        col = [float(pt.color[0]), float(pt.color[1]), float(pt.color[2])]
        alpha = pt.alpha
        glow = 0.0
        if pt.ten == "ref_tia_laser":
            glow = 1.0
            pwm_fac = max(0.25, pwm_to_visual_brightness(self._laser_pwm))
            col = [1.0, 0.16 * pwm_fac, 0.22 * pwm_fac]
            alpha = 0.92 * pwm_fac * (0.40 if self._pulse_mode else 1.0)
            return col, alpha, glow

        if self.cut_mode == "xray" and pt.ten in self._xray_parts:
            alpha = min(alpha, 0.22)
        elif self.cut_mode == "cutaway" and pt.ten in ("tram_alice", "tram_bob"):
            alpha = min(alpha, 0.85)

        if self.isolate_group and pt.group != self.isolate_group:
            # Lam mo & ha mau cac cum ngoai vung co lap de nhin thang vao cum trong tam
            col = [c * 0.55 + 0.12 for c in col]
            alpha = min(alpha, 0.14)
        return col, alpha, glow

    def _emit_callouts(self) -> None:
        if not self._callouts_enabled or self._last_mvp is None:
            return
        w, h = float(self.width()), float(self.height())
        if w < 120.0 or h < 100.0:
            return
        specs = self.model_pkg.get_callouts_for(self.isolate_group, limit=5)
        items: List[dict] = []
        for sp in specs:
            pt = self.part_by_name.get(sp.part_name)
            if pt is None or not self._is_part_visible(pt):
                continue
            off = self._part_offset(pt)
            world_pt = (
                float(pt.center[0] + off[0]),
                float(pt.center[1] + off[1]),
                float(pt.center[2] + off[2]),
            )
            proj = project_3d_to_2d(world_pt, self._last_mvp, w, h)
            if proj is None:
                continue
            accent = "#00E5A8" if self.isolate_group else "#FFD43B"
            items.append({
                "x": proj[0],
                "y": proj[1],
                "title": sp.title,
                "sub": sp.sub,
                "accent": accent,
            })
        self.callouts_updated.emit(items)

    def _draw_vbo(self, buf: QOpenGLBuffer, vert_count: int, mvp: np.ndarray, model: np.ndarray, color, alpha: float, glow: float = 0.0, selected: float = 0.0):
        gl = self._gl
        prog = self._prog
        if gl is None or prog is None:
            return
        buf.bind()
        prog.setUniformValue("uMvp", self._to_qmatrix(mvp))
        prog.setUniformValue("uModel", self._to_qmatrix(model))
        prog.setUniformValue("uColor", float(color[0]), float(color[1]), float(color[2]))
        prog.setUniformValue("uAlpha", float(alpha))
        prog.setUniformValue("uGlow", float(glow))
        prog.setUniformValue("uSelected", float(selected))

        pos_loc = prog.attributeLocation("aPos")
        norm_loc = prog.attributeLocation("aNorm")
        if pos_loc < 0 or norm_loc < 0:
            buf.release()
            return
        gl.glEnableVertexAttribArray(pos_loc)
        gl.glEnableVertexAttribArray(norm_loc)
        gl.glVertexAttribPointer(pos_loc, 3, 0x1406, False, 24, 0)   # GL_FLOAT
        gl.glVertexAttribPointer(norm_loc, 3, 0x1406, False, 24, 12)
        gl.glDrawArrays(0x0004, 0, vert_count)  # GL_TRIANGLES
        gl.glDisableVertexAttribArray(pos_loc)
        gl.glDisableVertexAttribArray(norm_loc)
        buf.release()

    @staticmethod
    def _to_qmatrix(arr: np.ndarray):
        from PyQt6.QtGui import QMatrix4x4
        return QMatrix4x4(arr.reshape(-1).tolist())

    def paintGL(self):
        if not self._gl_ready or self._gl is None or self._prog is None:
            return
        gl = self._gl
        dpr = self.devicePixelRatioF()
        w = max(1, int(round(self.width() * dpr)))
        h = max(1, int(round(self.height() * dpr)))

        gl.glViewport(0, 0, w, h)
        gl.glClearColor(0.031, 0.043, 0.20, 1.0)  # #080B33
        gl.glClear(0x4000 | 0x0100)  # COLOR | DEPTH
        gl.glEnable(0x0B71)          # GL_DEPTH_TEST
        gl.glEnable(0x0BE2)          # GL_BLEND
        gl.glBlendFunc(0x0302, 0x0303)  # SRC_ALPHA, ONE_MINUS_SRC_ALPHA

        mvp = self._compute_vp(w, h)
        self._last_mvp = mvp
        self._prog.bind()

        # Xu ly click picking (neu co click truoc do) bang cach ve mau ID vao back-buffer
        if self._pending_pick is not None:
            px_f, py_f = self._pending_pick
            self._pending_pick = None
            hit = self._pick_part_gl(w, h, dpr, px_f, py_f, mvp)
            self.selected_part = hit
            self.part_clicked.emit(hit)
            gl.glClearColor(0.031, 0.043, 0.20, 1.0)
            gl.glClear(0x4000 | 0x0100)

        # Dup chuot vao 1 chi tiet -> phong thang vao cum do; dup vao nen trong -> ve toan bo
        if self._pending_double_pick is not None:
            px_f, py_f = self._pending_double_pick
            self._pending_double_pick = None
            hit = self._pick_part_gl(w, h, dpr, px_f, py_f, mvp)
            gid = hit.group if hit is not None else None
            self.selected_part = hit
            self.group_focus_requested.emit(gid)
            gl.glClearColor(0.031, 0.043, 0.20, 1.0)
            gl.glClear(0x4000 | 0x0100)

        # Sap xep ve chi tiet duc truoc, ban trong suot sau (X-ray / Isolate)
        styled = []
        for p in self.parts:
            if not self._is_part_visible(p) or p.gl_vbo is None:
                continue
            col, alpha, glow = self._part_render_style(p)
            styled.append((alpha, p, col, glow))
        styled.sort(key=lambda item: item[0], reverse=True)

        for alpha, pt, col, glow in styled:
            model = self._part_model_matrix(pt)
            gl.glDepthMask(alpha >= 0.95)
            self._draw_vbo(
                pt.gl_vbo, pt.vert_count, mvp, model, col, alpha,
                glow=glow, selected=(1.0 if pt is self.selected_part else 0.0),
            )

        # Ve them tam phim phan cuc & vach chi goc quay dong bo theo Alice/Bob
        if self.explode < 0.05 and self.isolate_group in (None, "alice", "bob", "giua", "laser", "ldr"):
            m_a = _rot_around_yz_pivot(self._cur_alice_deg, 0.0, Z_TIA)
            m_b = _rot_around_yz_pivot(self._cur_bob_deg, 0.0, Z_TIA)
            gl.glDepthMask(False)
            self._draw_vbo(*self._aux_vbos["film_alice"], mvp, m_a, [0.22, 0.48, 0.95], 0.42)
            self._draw_vbo(*self._aux_vbos["film_bob"],   mvp, m_b, [0.22, 0.48, 0.95], 0.42)
            gl.glDepthMask(True)
            self._draw_vbo(*self._aux_vbos["bar_alice"],  mvp, m_a, [1.0, 0.83, 0.23], 1.0, glow=0.8)
            self._draw_vbo(*self._aux_vbos["bar_bob"],    mvp, m_b, [1.0, 0.83, 0.23], 1.0, glow=0.8)

            # Ve vat can / kinh Eve o khe giua neu co
            if self._channel_state == "YELLOW" or self._channel_item == "obstacle":
                self._draw_vbo(*self._aux_vbos["slot_card"], mvp, np.eye(4, dtype=np.float32), [1.0, 0.83, 0.23], 0.96)
            elif self._channel_state == "RED" or self._channel_item.startswith("eve_"):
                eve_deg = float(self._channel_item.split("_", 1)[1]) if self._channel_item.startswith("eve_") else 22.5
                m_e = _rot_around_yz_pivot(eve_deg, 0.0, Z_TIA)
                self._draw_vbo(*self._aux_vbos["slot_card"], mvp, m_e, [0.95, 0.18, 0.32], 0.62)
                self._draw_vbo(*self._aux_vbos["eve_bar"], mvp, m_e, [1.0, 0.83, 0.23], 1.0, glow=0.8)
            elif self._channel_item == "plastic":
                gl.glDepthMask(False)
                self._draw_vbo(*self._aux_vbos["slot_card"], mvp, np.eye(4, dtype=np.float32), [0.45, 0.80, 1.0], 0.35)
                gl.glDepthMask(True)

            self._draw_live_effects(mvp)

        gl.glDepthMask(True)
        self._prog.release()

        self._frame_counter += 1
        if self._callouts_enabled and (self._frame_counter % self.perf_guard.callout_stride == 0):
            if not (self.perf_guard.simplify_effects and self._dragging):
                self._emit_callouts()

    def _draw_live_effects(self, mvp: np.ndarray):
        """Xung anh sang bay doc tia + chop sang o mieng Laser, tram giua va cam bien LDR."""
        gl = self._gl
        if gl is None or not self.show_laser:
            return
        gl.glDepthMask(False)

        if self._laser_flash > 0.01:
            m = _mat4_translate(BEAM_X0 + 2.0, 0.0, 0.0)
            self._draw_vbo(*self._aux_vbos["pho_halo"], mvp, m, [1.0, 0.35, 0.40], 0.75 * self._laser_flash, glow=1.0)

        if self._slot_flash > 0.01:
            m = _mat4_translate(X_SLOT, 0.0, 0.0)
            self._draw_vbo(*self._aux_vbos["pho_halo"], mvp, m, list(self._slot_col), 0.85 * self._slot_flash, glow=1.0)

        if self._ldr_flash > 0.01:
            m = _mat4_translate(BEAM_X1 + 0.6, 0.0, 0.0)
            self._draw_vbo(*self._aux_vbos["ldr_glow"], mvp, m, list(self._ldr_col), min(1.0, 0.95 * self._ldr_flash), glow=1.0)
            m2 = _mat4_translate(BEAM_X1 - 2.0, 0.0, 0.0)
            self._draw_vbo(*self._aux_vbos["pho_halo"], mvp, m2, list(self._ldr_col), 0.55 * self._ldr_flash, glow=1.0)

        # Vet sang + quang (trong suot)
        for ph in self._photons:
            vis = max(0.0, min(1.0, ph.alpha)) * (0.20 + 0.80 * max(0.0, min(1.0, ph.bright)))
            mt = _mat4_translate(ph.x, 0.0, 0.0)
            if ph.blocked:
                halo_col = [1.0, 0.83, 0.23]
            elif ph.eve:
                halo_col = [1.0, 0.20, 0.34]
            else:
                halo_col = [1.0, 0.30, 0.36]
            if not ph.blocked:
                self._draw_vbo(*self._aux_vbos["pho_trail"], mvp, mt, [1.0, 0.30, 0.34], 0.75 * vis, glow=1.0)
            self._draw_vbo(*self._aux_vbos["pho_halo"], mvp, mt, halo_col, 0.28 * vis + 0.06, glow=1.0)

        # Loi xung (dac): cham truoc kinh Alice, thanh phan cuc sau kinh Alice
        gl.glDepthMask(True)
        for ph in self._photons:
            vis = max(0.0, min(1.0, ph.alpha))
            lum = 0.30 + 0.70 * max(0.0, min(1.0, ph.bright))
            mt = _mat4_translate(ph.x, 0.0, 0.0)
            if ph.stage == 0:
                self._draw_vbo(*self._aux_vbos["pho_dot"], mvp, mt, [1.0, 0.55, 0.60], vis, glow=1.0)
                continue
            if ph.eve:
                col = [1.0, 0.24, 0.38]
            elif ph.basis_a == "x":
                col = [1.0, 0.83, 0.23]
            else:
                col = [0.0, 0.90, 0.66]
            col = [c * lum for c in col]
            rot = _rot_around_yz_pivot(ph.pol, 0.0, Z_TIA)
            self._draw_vbo(*self._aux_vbos["pho_blade"], mvp, mt @ rot, col, vis, glow=1.0)

    def _pick_part_gl(self, w: int, h: int, dpr: float, px_f: float, py_f: float, mvp: np.ndarray) -> Optional[_PartEntry]:
        gl = self._gl
        if gl is None:
            return None
        gl.glDisable(0x0BE2)  # tat blend de doc ID chinh xac
        gl.glDepthMask(True)
        gl.glClearColor(0.0, 0.0, 0.0, 1.0)
        gl.glClear(0x4000 | 0x0100)
        for pt in self.parts:
            if not self._is_part_visible(pt) or pt.gl_vbo is None:
                continue
            if self.isolate_group and pt.group != self.isolate_group:
                continue
            pid = pt.idx + 1
            id_col = [(pid & 255) / 255.0, ((pid >> 8) & 255) / 255.0, 0.0]
            self._draw_vbo(pt.gl_vbo, pt.vert_count, mvp, self._part_model_matrix(pt), id_col, 1.0, glow=1.0)
        gl.glEnable(0x0BE2)

        rx = max(0, min(w - 1, int(round(px_f * dpr))))
        ry = max(0, min(h - 1, h - 1 - int(round(py_f * dpr))))
        px_rgba = _read_gl_pixel_rgba(rx, ry)
        if px_rgba is None:
            return None
        picked_id = int(px_rgba[0]) + (int(px_rgba[1]) << 8)
        if 1 <= picked_id <= len(self.parts):
            return self.parts[picked_id - 1]
        return None

    def paintEvent(self, ev):
        if self._gl_ready:
            super().paintGL() if False else super().paintEvent(ev)
            return
        # Fallback 2D khi chay headless/offscreen khong co GPU context
        p = QPainter(self)
        w, h = float(self.width()), float(self.height())
        p.fillRect(self.rect(), QColor("#080B33"))
        p.setPen(QPen(QColor("#2E3BA8"), 1.5))
        p.drawRect(QRectF(1, 1, w - 2, h - 2))
        cy = h * 0.5
        x_l, x_r = 40.0, w - 40.0

        def sx(x_mm: float) -> float:
            return x_l + (x_r - x_l) * (x_mm - BEAM_X0) / (BEAM_X1 - BEAM_X0)

        beam_on = self._laser_pwm > 0
        p.setPen(QPen(QColor("#FF3B5C") if beam_on else QColor("#4F5AA6"), 3 if not self._pulse_mode else 1))
        p.drawLine(QPointF(x_l, cy), QPointF(x_r, cy))
        for x_mm, deg in ((X_FILM_ALICE, self._cur_alice_deg), (X_FILM_BOB, self._cur_bob_deg)):
            rad = math.radians(deg)
            p.setPen(QPen(QColor("#FFD43B"), 3))
            p.drawLine(QPointF(sx(x_mm) - math.sin(rad) * 22, cy + math.cos(rad) * 22),
                       QPointF(sx(x_mm) + math.sin(rad) * 22, cy - math.cos(rad) * 22))
        for ph in self._photons:
            rad = math.radians(ph.pol if ph.stage > 0 else 0.0)
            col = QColor("#FF9AA6") if ph.stage == 0 else QColor("#FF3E61" if ph.eve else ("#FFD43B" if ph.basis_a == "x" else "#00E5A8"))
            col.setAlphaF(max(0.15, min(1.0, ph.bright)) * max(0.0, ph.alpha))
            p.setPen(QPen(col, 4))
            px = sx(ph.x)
            if ph.stage == 0:
                p.drawPoint(QPointF(px, cy))
            else:
                p.drawLine(QPointF(px - math.sin(rad) * 14, cy + math.cos(rad) * 14),
                           QPointF(px + math.sin(rad) * 14, cy - math.cos(rad) * 14))
        if self._ldr_flash > 0.01:
            c = QColor.fromRgbF(*self._ldr_col)
            c.setAlphaF(min(1.0, self._ldr_flash))
            p.fillRect(QRectF(x_r - 6, cy - 12, 12, 24), c)
        p.setFont(QFont("JetBrains Mono", 10, QFont.Weight.Bold))
        p.setPen(QColor("#FFD43B"))
        p.drawText(
            QRectF(10, 10, w - 20, 30),
            Qt.AlignmentFlag.AlignCenter,
            f"3D (xem trước) | Alice={int(round(self._cur_alice_deg))}° · Bob={int(round(self._cur_bob_deg))}° · PWM={self._laser_pwm}",
        )
        p.end()

    # --- TUONG TAC CHUOT ---
    def mousePressEvent(self, ev):
        self._down_pos = ev.position()
        self._last_pos = ev.position()
        self._dragging = True
        self._drag_mode = "pan" if (ev.button() == Qt.MouseButton.RightButton or bool(ev.modifiers() & Qt.KeyboardModifier.ShiftModifier)) else "rot"
        self.user_interacted.emit()

    def mouseMoveEvent(self, ev):
        if not self._dragging:
            return
        cur = ev.position()
        dx = cur.x() - self._last_pos.x()
        dy = cur.y() - self._last_pos.y()
        self._last_pos = cur
        if self._drag_mode == "rot":
            self.yaw += dx * 0.0085
            self.pitch = max(-0.25, min(1.54, self.pitch + dy * 0.0065))
        else:
            k = 0.65 / self.zoom
            cy, sy = math.cos(self.yaw), math.sin(self.yaw)
            self.pan[0] -= dx * cy * k
            self.pan[1] -= dx * sy * k
            self.pan[2] += dy * k
        self.cam_rig.user_override(self.yaw, self.pitch, self.zoom, self.pan)
        self.update()

    def mouseReleaseEvent(self, ev):
        moved = math.hypot(ev.position().x() - self._down_pos.x(), ev.position().y() - self._down_pos.y())
        self._dragging = False
        if moved < 5.0 and ev.button() == Qt.MouseButton.LeftButton and self._gl_ready:
            self._pending_pick = (ev.position().x(), ev.position().y())
            self.update()

    def mouseDoubleClickEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton:
            self.user_interacted.emit()
            if self._gl_ready:
                self._pending_double_pick = (ev.position().x(), ev.position().y())
                self.update()
            ev.accept()
            return
        super().mouseDoubleClickEvent(ev)

    def wheelEvent(self, ev):
        dy = ev.angleDelta().y()
        if dy == 0:
            ev.ignore()
            return
        # Ti le theo quang lan: 1 nac chuot (120) ~ x1.2, touchpad lan nhe thi zoom nhe
        self._zoom_target = max(0.55, min(4.2, self._zoom_target * (1.0015 ** dy)))
        self.cam_rig.set_zoom_target(self._zoom_target)
        self.user_interacted.emit()
        ev.accept()


_STRIP_COLORS = {
    "keep": "#00E5A8",   # trung co so, giu bit
    "drop": "#9AA6E0",   # lech co so, bo
    "err": "#FF2E55",    # bit sai (co Eve)
    "block": "#FFD43B",  # bi che
}
_DEMO_SCENES = (
    ("clean", "Kênh sạch"),
    ("obstacle", "Tay che tia"),
    ("eve_22.5", "Nghe lén 22,5°"),
    ("eve_45", "Kính lệch 45°"),
)
_DEMO_SPEEDS = (("Chậm", 200.0), ("Vừa", 340.0), ("Nhanh", 620.0))
_DEMO_ROUNDS = 16


class _RoundStrip(QWidget):
    """Dai o vuong: moi o la 1 luot truyen (xanh giu, xam bo, do sai, vang bi che)."""

    CAP = 32

    def __init__(self, parent=None):
        super().__init__(parent)
        self.states: List[str] = []
        self.setFixedHeight(26)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def push(self, state: str):
        self.states.append(state)
        if len(self.states) > self.CAP:
            self.states = self.states[-self.CAP:]
        self.update()

    def clear(self):
        self.states.clear()
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        w, h = float(self.width()), float(self.height())
        p.fillRect(QRectF(0, 0, w, h), QColor("#080B33"))
        cell = max(6.0, min(h - 6.0, (w - 8.0) / self.CAP))
        gap = 2.0
        x = 4.0
        y = (h - cell) * 0.5
        for i in range(self.CAP):
            col = QColor(_STRIP_COLORS.get(self.states[i], "#151F5E")) if i < len(self.states) else QColor("#151F5E")
            p.fillRect(QRectF(x, y, cell - gap, cell), col)
            x += cell
        p.end()


class Model3DInspectorDialog(QDialog):
    """Hop thoai xem full 32 bo phan 3D bang GPU OpenGL (tat/bat, tach lap rap, xem thong so).

    Khong chan cua so chinh: mo hinh 3D chay theo phien truyen khoa that (servo xoay, xung sang bay)
    hoac chay thu 16 luot bang nut 'Chạy thử'."""

    def __init__(self, parent=None, ctrl=None, model_path: Optional[str] = None, config_path: Optional[str] = None):
        super().__init__(parent)
        self.setWindowTitle("HERMEX 3D · 32 Chi tiết Cơ khí (OpenGL GPU 60 FPS)")
        self.resize(1120, 720)
        self.model_pkg = load_model_package(model_path=model_path or MODEL_JSON_PATH, config_path=config_path)
        self.groups = list(self.model_pkg.groups)
        self.parts = [
            _PartEntry(
                i,
                pm,
                layer=self.model_pkg.config.layer_of(str(pm.get("ten", "")), str(pm.get("group", ""))),
                explode_override=self.model_pkg.config.explode_of(str(pm.get("ten", "")), pm.get("explode", [0.0, 0.0, 35.0])),
            )
            for i, pm in enumerate(self.model_pkg.parts_meta)
        ]
        self.part_by_name = {p.ten: p for p in self.parts}
        self._selected: Optional[_PartEntry] = None
        self.ctrl = ctrl
        self._live_session: bool = False
        self._armed: bool = False            # da nhan goc Alice moi, cho Laser bat de ban xung
        self._last_fire_t: float = 0.0
        self._live_view_done: bool = False
        self._photon_speed: float = 340.0
        self._rounds_seen: int = 0
        self._peer = None
        self._pending_bob: Optional[Tuple[float, float]] = None
        self._fire_gap: float = 0.0

        # Auto-Tour director
        self.tour = AutoTourDirector(self.model_pkg.config.tour_steps, loop=True)
        self._tour_last_t: float = time.perf_counter()
        self._tour_timer = QTimer(self)
        self._tour_timer.setInterval(16)
        self._tour_timer.timeout.connect(self._tour_tick)

        # Che do chay thu (tu mo phong 16 luot BB84)
        self._rng = random.Random()
        self._demo_on: bool = False
        self._demo_state: str = "idle"       # idle | settle | flight | pause
        self._demo_round: int = 0
        self._demo_cur: Optional[Tuple[str, int, str]] = None
        self._demo_t0: float = 0.0
        self._demo_res: List[dict] = []
        self._demo_timer = QTimer(self)
        self._demo_timer.setInterval(40)
        self._demo_timer.timeout.connect(self._demo_tick)

        self._build_ui()
        # Phim Space/R/X/T danh cho mo hinh 3D: nut bam khong duoc giu focus va nuot mat phim
        for b in self.findChildren(QPushButton):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setAutoDefault(False)
        self.gl_view.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.gl_view.setFocus()
        self._connect_ctrl()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(6)

        # 1 thanh dieu khien gon gang duy nhat (Goc, Cum, Che do vo, Thao tang, Nhan, Tour, WebGL)
        preset_items = [(key, lbl) for key, (lbl, *_r) in CAMERA_PRESETS.items()]
        self.teardown_bar = TeardownControlsBar(self.model_pkg, presets=preset_items, parent=self)
        self.teardown_bar.preset_selected.connect(self._on_preset_clicked)
        self.teardown_bar.isolate_changed.connect(self._on_isolate_changed)
        self.teardown_bar.cut_mode_changed.connect(self._on_cut_mode_changed)
        self.teardown_bar.explode_changed.connect(self._on_explode)
        self.teardown_bar.tour_toggled.connect(self._on_tour_toggled)
        self.teardown_bar.callouts_toggled.connect(self._on_callouts_toggled)
        self.teardown_bar.turntable_toggled.connect(self._on_turntable_toggled)
        self.teardown_bar.snapshot_clicked.connect(self._save_snapshot)
        self.teardown_bar.reset_clicked.connect(self._on_reset_view)
        self.teardown_bar.webgl_clicked.connect(self._open_webgl)
        self.teardown_bar.perf_tier_clicked.connect(self._on_perf_tier_clicked)
        root.addWidget(self.teardown_bar)

        # Giữ thuộc tính tương thích ngược với code cũ
        self.ex_slider = self.teardown_bar.explode_slider
        self.ex_lbl = self.teardown_bar.explode_lbl
        self.cut_btn = self.teardown_bar._mode_btns["cutaway"]

        sp = QSplitter(Qt.Orientation.Horizontal)
        self.gl_view = OpenGLBenchWidget(self.groups, self.parts, cutaway_default=False, model_pkg=self.model_pkg)
        self.gl_view.part_clicked.connect(self._on_part_selected)
        self.gl_view.group_focus_requested.connect(self._on_group_focus_requested)
        self.gl_view.photon_measured.connect(self._on_photon_measured)
        self.gl_view.user_interacted.connect(self._on_user_interacted)
        self.gl_view.perf_tier_changed.connect(lambda _t, lbl: self.teardown_bar.set_perf_label(lbl))

        self.callout_overlay = CalloutOverlayWidget(self.gl_view)
        self.callout_overlay.set_enabled(False)
        self.callout_overlay.setGeometry(self.gl_view.rect())
        self.callout_overlay.raise_()
        self.gl_view.callouts_updated.connect(self.callout_overlay.set_items)
        self.gl_view.installEventFilter(self)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(6)
        ll.addWidget(self.gl_view, stretch=1)
        ll.addWidget(self._build_live_bar())
        sp.addWidget(left)

        side = QFrame()
        side.setObjectName("LightCard")
        side.setMinimumWidth(250)
        side.setMaximumWidth(330)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(10, 10, 10, 10)
        sl.setSpacing(8)

        self.spec_title = QLabel("Click 1 bộ phận trên mô hình 3D")
        self.spec_title.setWordWrap(True)
        self.spec_title.setStyleSheet("font-weight: 800; color: #080B33;")
        self.spec_body = QLabel("Bấm trực tiếp vào chi tiết để xem thông số kích thước, vật liệu, vai trò và kéo dịch chuyển.")
        self.spec_body.setWordWrap(True)
        self.spec_body.setStyleSheet("font-size: 11.5px; color: #232A52;")
        sl.addWidget(self.spec_title)
        sl.addWidget(self.spec_body)

        self.part_slider = QSlider(Qt.Orientation.Horizontal)
        self.part_slider.setRange(-40, 140)
        self.part_slider.setEnabled(False)
        self.part_slider.valueChanged.connect(self._on_part_move)
        sl.addWidget(self.part_slider)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self._populate_tree()
        self.tree.itemChanged.connect(self._on_tree_changed)
        self.tree.itemClicked.connect(self._on_tree_clicked)
        sl.addWidget(self.tree, stretch=1)

        sp.addWidget(side)
        sp.setStretchFactor(0, 3)
        sp.setStretchFactor(1, 1)
        root.addWidget(sp, stretch=1)

    def eventFilter(self, obj, ev):
        from PyQt6.QtCore import QEvent
        if obj is getattr(self, "gl_view", None) and ev.type() == QEvent.Type.Resize:
            if hasattr(self, "callout_overlay"):
                self.callout_overlay.setGeometry(self.gl_view.rect())
        return super().eventFilter(obj, ev)

    def _on_preset_clicked(self, key: str):
        self._stop_tour()
        self.gl_view.apply_preset(key, smooth=True)

    def _on_isolate_changed(self, gid: Optional[str]):
        self._stop_tour()
        self.gl_view.set_isolate_group(gid, focus_camera=True)

    def _on_cut_mode_changed(self, mode: str):
        self._stop_tour()
        self.gl_view.set_cut_mode(mode)

    def _on_callouts_toggled(self, on: bool):
        self.gl_view.set_callouts_enabled(on)
        self.callout_overlay.set_enabled(on)

    def _on_turntable_toggled(self, on: bool):
        if on:
            self._stop_tour()
        self.gl_view.set_turntable(on)

    def _on_group_focus_requested(self, gid: Optional[str]):
        self.teardown_bar.set_isolate_group(gid)
        self.gl_view.set_isolate_group(gid, focus_camera=True)

    def _update_step_hint(self, pct: int):
        descs = self.model_pkg.config.layer_descriptions
        if pct <= 2 or not descs:
            self.callout_overlay.set_step_hint("")
            return
        idx = min(len(descs) - 1, max(0, int((pct - 1) * len(descs) / 100)))
        self.callout_overlay.set_step_hint(descs[idx])

    def _on_reset_view(self):
        self._stop_tour()
        self.gl_view.reset_view()
        self.teardown_bar.set_isolate_group(None)
        self.teardown_bar.set_cut_mode("solid")
        self.gl_view.set_cut_mode("solid")
        self.teardown_bar.set_explode_pct(0, emit=False)
        self.teardown_bar.set_turntable_active(False)
        self.callout_overlay.set_step_hint("")
        self.gl_view.apply_preset("iso", smooth=True)
        self.gl_view.update()

    def _save_snapshot(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Lưu ảnh mô hình 3D", "hermex_3d.png", "Ảnh PNG (*.png)"
        )
        if not path:
            return
        img = self.gl_view.grabFramebuffer()
        if not img.isNull() and img.save(path, "PNG"):
            self.live_detail.setText(f"Đã lưu ảnh 3D tại: {os.path.basename(path)}")
        else:
            self.live_detail.setText("Không thể lưu ảnh trên cấu hình đồ họa này")

    def keyPressEvent(self, ev):
        key = ev.key()
        if key == Qt.Key.Key_Space:
            self.teardown_bar._on_burst_click()
            ev.accept()
            return
        if key == Qt.Key.Key_R:
            self._on_reset_view()
            ev.accept()
            return
        if key == Qt.Key.Key_X:
            nxt = "solid" if self.gl_view.cut_mode == "xray" else "xray"
            self.teardown_bar._on_mode_click(nxt)
            ev.accept()
            return
        if key == Qt.Key.Key_T:
            nxt = not self.gl_view.turntable
            self.teardown_bar.set_turntable_active(nxt)
            self._on_turntable_toggled(nxt)
            ev.accept()
            return
        super().keyPressEvent(ev)

    def _on_perf_tier_clicked(self):
        self.gl_view.cycle_perf_tier()

    def _on_user_interacted(self):
        if self.gl_view.turntable:
            self.gl_view.set_turntable(False)
            self.teardown_bar.set_turntable_active(False)
        if self.tour.take_over():
            self._tour_timer.stop()
            self.teardown_bar.set_tour_active(False)
            self.callout_overlay.set_tour_banner("")

    def _on_tour_toggled(self, on: bool):
        if on:
            self._start_tour()
        else:
            self._stop_tour()

    def _start_tour(self):
        if self._demo_on:
            self._demo_stop(finished=False)
        self._tour_last_t = time.perf_counter()
        self.tour.start()
        self.teardown_bar.set_tour_active(True)
        if not self._tour_timer.isActive():
            self._tour_timer.start()

    def _stop_tour(self):
        was = self.tour.active
        self.tour.stop()
        self._tour_timer.stop()
        if hasattr(self, "teardown_bar"):
            self.teardown_bar.set_tour_active(False)
        if hasattr(self, "callout_overlay"):
            self.callout_overlay.set_tour_banner("")
        if was:
            self.gl_view.update()

    def _tour_tick(self):
        if not self.tour.active:
            self._tour_timer.stop()
            return
        now = time.perf_counter()
        dt = min(0.1, max(0.001, now - self._tour_last_t))
        self._tour_last_t = now
        frame = self.tour.advance(dt)
        if frame is None:
            self._stop_tour()
            return
        if frame.step_entered:
            self.gl_view.set_cut_mode(frame.cut_mode)
            self.teardown_bar.set_cut_mode(frame.cut_mode)
            self.gl_view.set_isolate_group(frame.isolate_group, focus_camera=(frame.preset is None))
            self.teardown_bar.set_isolate_group(frame.isolate_group)
            if frame.preset:
                self.gl_view.apply_preset(frame.preset, smooth=True)
            self.gl_view.set_angle("Alice", int(round(frame.alice_deg)))
            self.gl_view.set_angle("Bob", int(round(frame.bob_deg)))
            self.callout_overlay.set_tour_banner(f"GIỚI THIỆU: {frame.label} (chạm chuột để dừng)")
        ex_pct = int(round(frame.explode * 100.0))
        self.gl_view.set_explode_target(frame.explode, instant=False)
        self.teardown_bar.set_explode_pct(ex_pct, emit=False)
        self._update_step_hint(ex_pct)
        self.gl_view.update()

    # ------------------------------------------------------------------
    # THANH THEO DOI TRUYEN KHOA (chay thu hoac theo phien that)
    # ------------------------------------------------------------------
    def _build_live_bar(self) -> QFrame:
        box = QFrame()
        box.setObjectName("SoftBox")
        v = QVBoxLayout(box)
        v.setContentsMargins(8, 6, 8, 6)
        v.setSpacing(5)

        top = QHBoxLayout()
        top.setSpacing(6)
        self.btn_demo = QPushButton("Chạy thử")
        self.btn_demo.setObjectName("PrimaryBtn")
        self.btn_demo.clicked.connect(self._toggle_demo)
        self.scene_combo = QComboBox()
        for key, txt in _DEMO_SCENES:
            self.scene_combo.addItem(txt, key)
        self.scene_combo.currentIndexChanged.connect(self._on_scene_changed)
        self.speed_combo = QComboBox()
        for txt, spd in _DEMO_SPEEDS:
            self.speed_combo.addItem(txt, spd)
        self.speed_combo.setCurrentIndex(1)
        self.speed_combo.currentIndexChanged.connect(self._on_speed_changed)
        self.live_title = QLabel("Bấm Chạy thử, hoặc bấm Tạo khóa ở cửa sổ chính")
        self.live_title.setStyleSheet("font-weight: 800; color: #080B33;")
        top.addWidget(self.btn_demo)
        top.addWidget(self.scene_combo)
        top.addWidget(self.speed_combo)
        top.addWidget(self.live_title, stretch=1)
        self.btn_web = QPushButton("Bản Web")
        self.btn_web.setObjectName("SoftCobaltBtn")
        self.btn_web.setToolTip("Mở mô hình 3D tương tác trên trình duyệt")
        self.btn_web.clicked.connect(self._open_webgl)
        top.addWidget(self.btn_web)
        v.addLayout(top)

        self.round_strip = _RoundStrip()
        v.addWidget(self.round_strip)

        self.live_detail = QLabel("Xanh: giữ bit · Xám: lệch cơ sở, bỏ · Đỏ: bit sai · Vàng: bị che")
        self.live_detail.setWordWrap(True)
        self.live_detail.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #232A52;")
        v.addWidget(self.live_detail)
        return box

    def sync_from_bench(self, bench2d) -> None:
        """Lay goc servo + che do kenh hien tai tu sa ban 2D khi mo giua chung."""
        for role, attr in (("Alice", "_target_alice_deg"), ("Bob", "_target_bob_deg")):
            ang = getattr(bench2d, attr, None)
            if ang is not None:
                self.gl_view.set_angle(role, int(round(ang)))
                setattr(self.gl_view, "_cur_alice_deg" if role == "Alice" else "_cur_bob_deg", float(ang))
        item = str(getattr(bench2d, "_channel_item", "clean") or "clean")
        self.gl_view.set_channel_item(item)
        self._select_scene(item)
        if self.ctrl is not None:
            self.gl_view.set_laser_pwm(int(getattr(self.ctrl, "laser_pwm", DEFAULT_LASER_PWM)))

    def set_scene(self, item: str) -> None:
        """Cua so chinh doi tinh huong (kenh sach, tay che, Eve...): mo hinh 3D doi theo."""
        item = item or "clean"
        self._select_scene(item)
        self.gl_view.set_channel_item(item)
        self.gl_view.set_channel_state("IDLE", None)

    def _select_scene(self, item: str):
        for i in range(self.scene_combo.count()):
            if self.scene_combo.itemData(i) == item:
                self.scene_combo.blockSignals(True)
                self.scene_combo.setCurrentIndex(i)
                self.scene_combo.blockSignals(False)
                return

    def _enter_live_view(self):
        """Lan dau chay: bat lat cat + goc camera nhin thang vao tia."""
        if self._live_view_done:
            return
        self._live_view_done = True
        self.gl_view.set_isolate_group(None, focus_camera=False)
        self.teardown_bar.set_isolate_group(None)
        self.teardown_bar.set_cut_mode("cutaway")
        self.gl_view.set_cut_mode("cutaway")
        self.gl_view.apply_preset("live", smooth=True)

    # --- Ket noi voi phien that cua controller ---
    def _connect_ctrl(self):
        c = self.ctrl
        if c is None:
            return
        c.angle_updated.connect(self._on_ctrl_angle)
        c.laser_pwm_changed.connect(self._on_ctrl_pwm)
        c.progress_changed.connect(self._on_ctrl_progress)
        c.channel_result.connect(self._on_ctrl_channel)
        c.busy_changed.connect(self._on_ctrl_busy)

    def _disconnect_ctrl(self):
        c = self.ctrl
        if c is None:
            return
        for sig, slot in (
            (c.angle_updated, self._on_ctrl_angle),
            (c.laser_pwm_changed, self._on_ctrl_pwm),
            (c.progress_changed, self._on_ctrl_progress),
            (c.channel_result, self._on_ctrl_channel),
            (c.busy_changed, self._on_ctrl_busy),
        ):
            try:
                sig.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
        self.ctrl = None

    def done(self, result: int):
        self._stop_tour()
        self._demo_stop(finished=False)
        self._disconnect_ctrl()
        self._detach_peer()
        super().done(result)

    def closeEvent(self, ev):
        self._stop_tour()
        self._demo_stop(finished=False)
        self._disconnect_ctrl()
        self._detach_peer()
        super().closeEvent(ev)

    def hideEvent(self, ev):
        self._demo_timer.stop()
        self._tour_timer.stop()
        super().hideEvent(ev)

    def showEvent(self, ev):
        super().showEvent(ev)
        if self._demo_on and not self._demo_timer.isActive():
            self._demo_timer.start()
        if self.tour.active and not self._tour_timer.isActive():
            self._tour_last_t = time.perf_counter()
            self._tour_timer.start()

    def _on_ctrl_busy(self, busy: bool, task: str):
        if busy:
            self._stop_tour()
            self._demo_stop(finished=False)
            self._live_session = True
            self._rounds_seen = 0
            self._fire_gap = 0.0
            self._pending_bob = None
            self._last_fire_t = 0.0
            self.gl_view.reset_live_state()
            self.gl_view.set_pulse_mode(True)
            self.gl_view.set_channel_state("IDLE", None)
            self.round_strip.clear()
            self.btn_demo.setEnabled(False)
            self.live_title.setText(f"Theo dõi phiên thật: {task}")
            if self._can_fire():
                self.live_detail.setText("Servo xoay theo lệnh thật, mỗi lượt bắn 1 xung sáng.")
            else:
                self.live_detail.setText("Máy Bob chỉ thấy servo Bob xoay. Xung sáng chạy ở máy Alice.")
            self._enter_live_view()
        else:
            self._live_session = False
            self._armed = False
            self.btn_demo.setEnabled(True)
            self.gl_view.set_pulse_mode(False)
            self.live_title.setText("Phiên đã xong. Bấm Chạy thử để xem lại")

    def join_running_session(self) -> None:
        """Mo giua luc phien dang chay (that hoac mo phong): nhap cuoc ngay, khong doi phien sau."""
        c = self.ctrl
        if c is None:
            return
        try:
            if c.is_busy() and getattr(c, "_active_task", "idle") not in ("idle", "calib"):
                self._on_ctrl_busy(True, "đang truyền khóa")
        except (AttributeError, RuntimeError):
            pass

    def _can_fire(self) -> bool:
        """Chi may Alice (hoac che do 1 may) moi biet luc nao Laser bat de ban xung."""
        if self.ctrl is None:
            return False
        return str(getattr(self.ctrl, "role", "Alice")) == "Alice" or self._peer is not None

    def attach_peer(self, peer) -> None:
        """Che do Thu 1 may: nhan them goc servo Bob tu tram ao thu hai."""
        self._detach_peer()
        self._peer = peer
        peer.angle_updated.connect(self._on_ctrl_angle)
        peer.laser_pwm_changed.connect(self._on_ctrl_pwm)

    def detach_peer(self) -> None:
        self._detach_peer()

    def _detach_peer(self):
        peer = getattr(self, "_peer", None)
        if peer is not None:
            for sig, slot in ((peer.angle_updated, self._on_ctrl_angle), (peer.laser_pwm_changed, self._on_ctrl_pwm)):
                try:
                    sig.disconnect(slot)
                except (TypeError, RuntimeError):
                    pass
        self._peer = None

    def _on_ctrl_angle(self, role: str, ang: int):
        self.gl_view.set_angle(role, int(ang))
        if not self._live_session:
            return
        if role == "Alice":
            if self._can_fire():
                self._armed = True
        else:
            # Goc Bob co the toi truoc hoac sau lenh bat Laser cua cung luot
            if not self.gl_view.assign_bob_angle(float(ang)):
                self._pending_bob = (float(ang), time.perf_counter())

    def _on_ctrl_pwm(self, pwm: int):
        self.gl_view.set_laser_pwm(int(pwm))
        if not self._live_session or pwm <= 0 or not self._armed:
            return
        now = time.perf_counter()
        gap = now - self._last_fire_t
        if gap < 0.12:
            return
        # Luot nhanh: tang toc do bay de cac xung khong chong len nhau
        if gap < 5.0:
            self._fire_gap = 0.6 * self._fire_gap + 0.4 * gap if self._fire_gap > 0 else gap
        spd = max(340.0, min(1800.0, 303.0 / max(0.2, 3.0 * self._fire_gap))) if self._fire_gap > 0 else 340.0
        self._last_fire_t = now
        self._armed = False
        bob = None
        if self._pending_bob is not None and now - self._pending_bob[1] < 0.8:
            bob = self._pending_bob[0]
        self._pending_bob = None
        gl = self.gl_view
        self.gl_view.fire_photon(spd, alice_deg=gl._target_alice_deg, bob_deg=bob)

    def _on_ctrl_progress(self, val: int, mx: int, label: str):
        if self._live_session:
            self.live_title.setText(label)

    def _on_ctrl_channel(self, info: dict):
        status = str(info.get("status", "IDLE"))
        mean_l = info.get("mean_l")
        self.gl_view.set_channel_state(status, float(mean_l) if mean_l is not None else None)
        q = float(info.get("qber", 0.0))
        l_pct = round(float(mean_l or 0.0) * 100.0)
        verdict = {"GREEN": "AN TOÀN", "YELLOW": "BỊ CHE TIA", "RED": "CÓ NGHE LÉN"}.get(status, status)
        self.live_detail.setText(f"Kết quả: {verdict} · Lỗi {q:.1f}% · Sáng {l_pct}%")

    # --- Ket qua tung xung toi cam bien ---
    def _on_photon_measured(self, d: dict):
        a, b = int(round(d["alice_deg"])), int(round(d["bob_deg"]))
        ba, bb = d["basis_a"], d["basis_b"]
        lum_pct = round(float(d["lum"]) * 100.0)
        lbl_a = "+" if ba == "+" else ("×" if ba == "x" else "?")
        lbl_b = "+" if bb == "+" else ("×" if bb == "x" else "?")
        if d["blocked"]:
            state, text = "block", "Xung bị che tại trạm giữa, cảm biến không nhận được gì"
        elif d["matched"] is None:
            state, text = "drop", f"Alice {a}° ({lbl_a}) đã bắn · LDR sáng {lum_pct}%"
        elif d["matched"]:
            bit = 0 if d["lum"] >= 0.5 else 1
            wrong = False
            if self._demo_on and self._demo_cur is not None:
                wrong = (bit != self._demo_cur[1])
            state = "err" if wrong else "keep"
            text = f"Alice {a}° ({lbl_a}) → Bob {b}° ({lbl_b}): trùng cơ sở · LDR sáng {lum_pct}% · bit {bit}"
            if wrong:
                text += " · SAI (có Eve)"
        else:
            state, text = "drop", f"Alice {a}° ({lbl_a}) → Bob {b}° ({lbl_b}): lệch cơ sở, LDR chỉ sáng {lum_pct}%, bỏ lượt này"
        self.round_strip.push(state)
        self._rounds_seen += 1
        self.live_detail.setText(f"Lượt {self._rounds_seen}: {text}")
        if self._demo_on:
            self._demo_res.append({"state": state, "alice_bit": self._demo_cur[1] if self._demo_cur else 0,
                                   "lum": float(d["lum"]), "matched": d["matched"], "blocked": d["blocked"]})
            self._demo_state = "pause"
            self._demo_t0 = time.perf_counter()

    # --- Che do chay thu ---
    def _on_scene_changed(self, _i: int):
        self.gl_view.set_channel_item(str(self.scene_combo.currentData() or "clean"))
        self.gl_view.set_channel_state("IDLE", None)

    def _on_speed_changed(self, _i: int):
        self._photon_speed = float(self.speed_combo.currentData() or 340.0)

    def _toggle_demo(self):
        if self._demo_on:
            self._demo_stop(finished=False)
        else:
            self._demo_start()

    def _demo_start(self):
        if self._live_session:
            return
        self._stop_tour()
        self._enter_live_view()
        self._on_speed_changed(0)
        self._on_scene_changed(0)
        self.gl_view.reset_live_state()
        self.gl_view.set_laser_pwm(255)
        self.gl_view.set_pulse_mode(True)
        self.gl_view._bob_known = True
        self.round_strip.clear()
        self._rounds_seen = 0
        self._demo_res = []
        self._demo_round = 0
        self._demo_on = True
        self.btn_demo.setText("Dừng")
        self.btn_demo.setObjectName("DangerBtn")
        self.btn_demo.style().unpolish(self.btn_demo)
        self.btn_demo.style().polish(self.btn_demo)
        self.live_title.setText(f"Chạy thử lượt 1/{_DEMO_ROUNDS}")
        self._demo_begin_round()
        self._demo_timer.start()

    def _demo_stop(self, finished: bool):
        was_on = self._demo_on
        self._demo_on = False
        self._demo_timer.stop()
        self._demo_state = "idle"
        if hasattr(self, "btn_demo"):
            self.btn_demo.setText("Chạy lại" if finished else "Chạy thử")
            self.btn_demo.setObjectName("PrimaryBtn")
            self.btn_demo.style().unpolish(self.btn_demo)
            self.btn_demo.style().polish(self.btn_demo)
        if was_on and not finished:
            self.gl_view.clear_photons()
            self.gl_view.set_pulse_mode(False)
            self.live_title.setText("Đã dừng chạy thử")

    def _demo_begin_round(self):
        a_basis = self._rng.choice(("+", "x"))
        bit = self._rng.randint(0, 1)
        b_basis = self._rng.choice(("+", "x"))
        a_deg = {("+", 0): 0, ("+", 1): 90, ("x", 0): 45, ("x", 1): 135}[(a_basis, bit)]
        b_deg = 0 if b_basis == "+" else 45
        self._demo_cur = (a_basis, bit, b_basis)
        self.gl_view.set_angle("Alice", a_deg)
        self.gl_view.set_angle("Bob", b_deg)
        self._demo_state = "settle"
        self._demo_t0 = time.perf_counter()
        self.live_title.setText(f"Chạy thử lượt {self._demo_round + 1}/{_DEMO_ROUNDS}")

    def _demo_tick(self):
        if not self._demo_on:
            return
        now = time.perf_counter()
        if self._demo_state == "settle":
            if self.gl_view.servo_settled() and now - self._demo_t0 > 0.18:
                self.gl_view.fire_photon(self._photon_speed)
                self._demo_state = "flight"
                self._demo_t0 = now
            elif now - self._demo_t0 > 2.0:
                self._demo_t0 = now - 1.0
        elif self._demo_state == "flight":
            if now - self._demo_t0 > 8.0:   # du phong: xung bi mat
                self._demo_state = "pause"
                self._demo_t0 = now
        elif self._demo_state == "pause":
            if now - self._demo_t0 > 0.35:
                self._demo_round += 1
                if self._demo_round >= _DEMO_ROUNDS:
                    self._demo_finish()
                else:
                    self._demo_begin_round()

    def _demo_finish(self):
        res = self._demo_res
        kept = [r for r in res if r["state"] in ("keep", "err")]
        errs = [r for r in kept if r["state"] == "err"]
        blocked = [r for r in res if r["state"] == "block"]
        q = 100.0 * len(errs) / len(kept) if kept else 0.0
        bright = [r["lum"] for r in kept if r["alice_bit"] == 0]
        l_pct = 100.0 * (sum(bright) / len(bright)) if bright else 0.0
        if len(blocked) * 2 >= max(1, len(res)):
            status, msg = "YELLOW", "BỊ CHE TIA: không đủ ánh sáng, nhưng chưa thấy dấu hiệu Eve"
        elif q > 15.0 or (bright and l_pct < 78.0):
            status, msg = "RED", "CÓ NGHE LÉN: hủy khóa này"
        else:
            status, msg = "GREEN", "AN TOÀN: giữ được khóa"
        self.gl_view.set_channel_state(status, l_pct / 100.0 if bright else None)
        extra = f"Giữ {len(kept)} bit · Lỗi {q:.0f}%" + (f" · Sáng {l_pct:.0f}%" if bright else "")
        self.live_title.setText(msg)
        self.live_detail.setText(f"Xong {len(res)} lượt. {extra}")
        self._demo_stop(finished=True)
        self.gl_view.set_pulse_mode(False)

    def _populate_tree(self):
        self.tree.blockSignals(True)
        self.tree.clear()
        for g in self.groups:
            gi = QTreeWidgetItem([g["name"]])
            gi.setFlags(gi.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate)
            gi.setCheckState(0, Qt.CheckState.Checked)
            gi.setData(0, Qt.ItemDataRole.UserRole, ("group", g["id"]))
            for pn in g["parts"]:
                pm = self.part_by_name.get(pn)
                if not pm:
                    continue
                ci = QTreeWidgetItem([pm.meta.get("label", pn)])
                ci.setFlags(ci.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                ci.setCheckState(0, Qt.CheckState.Checked if pm.visible else Qt.CheckState.Unchecked)
                ci.setData(0, Qt.ItemDataRole.UserRole, ("part", pn))
                gi.addChild(ci)
            self.tree.addTopLevelItem(gi)
        self.tree.expandAll()
        self.tree.blockSignals(False)

    def _on_explode(self, v: int):
        self.gl_view.set_explode_target(v / 100.0, instant=False)
        self.ex_lbl.setText(f"{v}%")
        self._update_step_hint(int(v))

    def _on_part_selected(self, pt: Optional[_PartEntry]):
        self._selected = pt
        if pt is None:
            return
        m = pt.meta
        self.spec_title.setText(m.get("label", pt.ten))
        self.spec_body.setText(
            f"Vật liệu: {m.get('material', '')}\n"
            f"Kích thước: {m.get('dims', '')}\n"
            f"SL: {m.get('qty', 1)} · Thể tích: ~{m.get('volume_cm3', 0)} cm³\n"
            f"Vai trò: {m.get('role', '')}"
        )
        self.part_slider.blockSignals(True)
        self.part_slider.setValue(int(round(pt.custom_offset)))
        self.part_slider.setEnabled(True)
        self.part_slider.blockSignals(False)

    def _on_part_move(self, v: int):
        if self._selected:
            self._selected.custom_offset = float(v)
            self.gl_view.update()

    def _on_tree_changed(self, item: QTreeWidgetItem, _c: int):
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not data:
            return
        kind, key = data
        if kind == "part":
            pt = self.part_by_name.get(key)
            if pt:
                pt.visible = item.checkState(0) == Qt.CheckState.Checked
                self.gl_view.update()
        elif kind == "group":
            for i in range(item.childCount()):
                ch = item.child(i)
                cd = ch.data(0, Qt.ItemDataRole.UserRole)
                if cd and cd[0] == "part" and cd[1] in self.part_by_name:
                    self.part_by_name[cd[1]].visible = ch.checkState(0) == Qt.CheckState.Checked
            self.gl_view.update()

    def _on_tree_clicked(self, item: QTreeWidgetItem, _c: int):
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and data[0] == "part" and data[1] in self.part_by_name:
            pt = self.part_by_name[data[1]]
            self.gl_view.selected_part = pt
            self._on_part_selected(pt)
            self.gl_view.update()

    def _open_webgl(self):
        if os.path.isfile(WEB_3D_HTML_PATH):
            QDesktopServices.openUrl(QUrl.fromLocalFile(WEB_3D_HTML_PATH))

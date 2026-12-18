"""Buong Quang hoc 3D OpenGL GPU (60 FPS Z-buffer) + Lat cat 3D xoay dong bo theo hoat dong thuc."""
import base64
import ctypes
import json
import math
import os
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
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.calibration import APP_DIR, ROOT_DIR

MODEL_JSON_PATH = os.path.join(APP_DIR, "assets", "hermex_model_3d.json")
WEB_3D_HTML_PATH = os.path.join(ROOT_DIR, "web", "mo-hinh-3d.html")

Z_TIA = 74.0
Z_SERVO = 33.75  # z_tia - 40.25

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
    "live":  ("Lát cắt hoạt động", -0.34, 0.30, 1.32, [175.0, -5.0, 56.0]),
    "iso":   ("Tổng thể",          -0.52, 0.42, 1.02, [170.0, -10.0, 38.0]),
    "front": ("Mặt trước",          0.00, 0.08, 1.18, [170.0,   0.0, 46.0]),
    "top":   ("Từ trên",            0.00, 1.44, 1.04, [170.0, -12.0, 36.0]),
    "laser": ("Cụm Laser",         -0.68, 0.34, 2.25, [ 14.0,   0.0, 62.0]),
    "ldr":   ("Cụm LDR",            0.62, 0.34, 2.25, [315.0,   0.0, 58.0]),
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


class _PartEntry:
    def __init__(self, idx: int, meta: dict):
        self.idx = idx
        self.ten: str = meta["ten"]
        self.meta: dict = meta
        self.vbo_data, self.vert_count = _decode_interleaved_vbo(meta["v"])
        ex = meta.get("explode", [0.0, 0.0, 35.0])
        ex_arr = np.array(ex, dtype=np.float32)
        ex_len = float(np.linalg.norm(ex_arr)) or 1.0
        self.explode_vec = ex_arr
        self.axis_vec = ex_arr / ex_len
        self.color = np.array(meta.get("mau", [0.5, 0.55, 0.7]), dtype=np.float32)
        self.alpha = float(meta.get("alpha", 1.0))
        self.visible: bool = True
        self.custom_offset: float = 0.0
        self.gl_vbo: Optional[QOpenGLBuffer] = None


def load_hermex_3d_parts() -> Tuple[List[dict], List[_PartEntry]]:
    if not os.path.isfile(MODEL_JSON_PATH):
        return [], []
    with open(MODEL_JSON_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    groups = list(data.get("groups", []))
    parts = [_PartEntry(i, pm) for i, pm in enumerate(data.get("parts", []))]
    return groups, parts


class OpenGLBenchWidget(QOpenGLWidget):
    """Widget 3D GPU Z-buffer muot 60 FPS: lat cat 3D xoay theo goc Alice/Bob & PWM Laser."""

    part_clicked = pyqtSignal(object)  # _PartEntry | None

    def __init__(
        self,
        groups: Optional[List[dict]] = None,
        parts: Optional[List[_PartEntry]] = None,
        cutaway_default: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        if groups is None or parts is None:
            groups, parts = load_hermex_3d_parts()
        self.groups = groups
        self.parts = parts
        self.part_by_name: Dict[str, _PartEntry] = {p.ten: p for p in self.parts}

        self.setMinimumHeight(200)
        self.cutaway_mode: bool = cutaway_default
        self.explode: float = 0.0
        self.show_laser: bool = True
        self.show_refs: bool = True
        self.selected_part: Optional[_PartEntry] = None

        # Trang thai hoat dong thuc (xoay muot 60 FPS)
        self._target_alice_deg: float = 0.0
        self._cur_alice_deg: float = 0.0
        self._target_bob_deg: float = 0.0
        self._cur_bob_deg: float = 0.0
        self._laser_pwm: int = 255
        self._channel_state: str = "IDLE"  # IDLE | GREEN | YELLOW | RED
        self._channel_item: str = "clean"
        self._mean_l: Optional[float] = None
        self._active_role: str = "Alice"

        preset_key = "live" if cutaway_default else "iso"
        _, y, p, z, pan = CAMERA_PRESETS[preset_key]
        self.yaw, self.pitch, self.zoom, self.pan = y, p, z, list(pan)

        self._gl_ready = False
        self._gl = None
        self._prog: Optional[QOpenGLShaderProgram] = None
        self._aux_vbos: Dict[str, Tuple[QOpenGLBuffer, int]] = {}
        self._dragging = False
        self._drag_mode = "rot"
        self._last_pos = QPointF()
        self._down_pos = QPointF()
        self._pending_pick: Optional[Tuple[float, float]] = None

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._step_animation)
        self._anim_timer.start()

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
        self.cutaway_mode = bool(on)
        self.update()

    def apply_preset(self, key: str):
        _, y, p, z, pan = CAMERA_PRESETS.get(key, CAMERA_PRESETS["live"])
        self.yaw, self.pitch, self.zoom, self.pan = y, p, z, list(pan)
        self.update()

    def reset_view(self):
        self.explode = 0.0
        for pt in self.parts:
            pt.visible = True
            pt.custom_offset = 0.0
        self.show_laser = True
        self.show_refs = True
        self.selected_part = None
        self.apply_preset("live" if self.cutaway_mode else "iso")

    def _step_animation(self):
        changed = False
        for attr_cur, attr_tgt in (("_cur_alice_deg", "_target_alice_deg"), ("_cur_bob_deg", "_target_bob_deg")):
            cur = getattr(self, attr_cur)
            tgt = getattr(self, attr_tgt)
            if abs(tgt - cur) > 0.2:
                setattr(self, attr_cur, cur + (tgt - cur) * 0.28)
                changed = True
            elif cur != tgt:
                setattr(self, attr_cur, tgt)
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

    def _part_model_matrix(self, pt: _PartEntry) -> np.ndarray:
        off = pt.explode_vec * self.explode + pt.axis_vec * pt.custom_offset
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
        if self.cutaway_mode and pt.ten in CUTAWAY_HIDE_PARTS:
            return False
        return True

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

        # Sap xep ve chi tiet duc truoc, ban trong suot sau
        visible_parts = [p for p in self.parts if self._is_part_visible(p)]
        visible_parts.sort(key=lambda p: p.alpha, reverse=True)

        for pt in visible_parts:
            if pt.gl_vbo is None:
                continue
            model = self._part_model_matrix(pt)
            col = list(pt.color)
            alpha = pt.alpha
            glow = 0.0
            if pt.ten == "ref_tia_laser":
                glow = 1.0
                pwm_fac = max(0.25, self._laser_pwm / 255.0)
                col = [1.0, 0.16 * pwm_fac, 0.22 * pwm_fac]
                alpha = 0.92 * pwm_fac
            elif self.cutaway_mode and pt.ten in ("tram_alice", "tram_bob"):
                alpha = 0.85
            gl.glDepthMask(alpha >= 0.95)
            self._draw_vbo(
                pt.gl_vbo, pt.vert_count, mvp, model, col, alpha,
                glow=glow, selected=(1.0 if pt is self.selected_part else 0.0),
            )

        # Ve them tam phim phan cuc & vach chi goc quay dong bo theo Alice/Bob
        if self.explode < 0.05:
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

        gl.glDepthMask(True)
        self._prog.release()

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
            pid = pt.idx + 1
            id_col = [(pid & 255) / 255.0, ((pid >> 8) & 255) / 255.0, 0.0]
            self._draw_vbo(pt.gl_vbo, pt.vert_count, mvp, self._part_model_matrix(pt), id_col, 1.0, glow=1.0)
        gl.glEnable(0x0BE2)

        rx = max(0, min(w - 1, int(round(px_f * dpr))))
        ry = max(0, min(h - 1, h - 1 - int(round(py_f * dpr))))
        pixel = (ctypes.c_ubyte * 4)()
        gl.glReadPixels(rx, ry, 1, 1, 0x1908, 0x1401, pixel)  # GL_RGBA, GL_UNSIGNED_BYTE
        picked_id = int(pixel[0]) + (int(pixel[1]) << 8)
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
        p.setPen(QPen(QColor("#FF3B5C") if self._laser_pwm > 0 else QColor("#4F5AA6"), 3))
        p.drawLine(QPointF(40, cy), QPointF(w - 40, cy))
        p.setFont(QFont("JetBrains Mono", 10, QFont.Weight.Bold))
        p.setPen(QColor("#FFD43B"))
        p.drawText(
            QRectF(10, 10, w - 20, h - 20),
            Qt.AlignmentFlag.AlignCenter,
            f"3D Lát cắt (Offscreen Preview) | Alice={int(round(self._cur_alice_deg))}° · Bob={int(round(self._cur_bob_deg))}° · PWM={self._laser_pwm}",
        )
        p.end()

    # --- TUONG TAC CHUOT ---
    def mousePressEvent(self, ev):
        self._down_pos = ev.position()
        self._last_pos = ev.position()
        self._dragging = True
        self._drag_mode = "pan" if (ev.button() == Qt.MouseButton.RightButton or bool(ev.modifiers() & Qt.KeyboardModifier.ShiftModifier)) else "rot"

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
        self.update()

    def mouseReleaseEvent(self, ev):
        moved = math.hypot(ev.position().x() - self._down_pos.x(), ev.position().y() - self._down_pos.y())
        self._dragging = False
        if moved < 5.0 and ev.button() == Qt.MouseButton.LeftButton and self._gl_ready:
            self._pending_pick = (ev.position().x(), ev.position().y())
            self.update()

    def wheelEvent(self, ev):
        factor = 1.12 if ev.angleDelta().y() > 0 else 1.0 / 1.12
        self.zoom = max(0.55, min(4.2, self.zoom * factor))
        self.update()


class Model3DInspectorDialog(QDialog):
    """Hop thoai xem full 32 bo phan 3D bang GPU OpenGL (tat/bat, tach lap rap, xem thong so)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("HERMEX 3D · 32 Chi tiết Cơ khí (OpenGL GPU 60 FPS)")
        self.resize(1120, 680)
        groups, parts = load_hermex_3d_parts()
        self.groups = groups
        self.parts = parts
        self.part_by_name = {p.ten: p for p in parts}
        self._selected: Optional[_PartEntry] = None
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        bar = QFrame()
        bar.setObjectName("SoftBox")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(8, 6, 8, 6)
        bl.setSpacing(6)
        for key, (lbl, *_r) in CAMERA_PRESETS.items():
            b = QPushButton(lbl)
            b.clicked.connect(lambda _=False, k=key: self.gl_view.apply_preset(k))
            bl.addWidget(b)
        bl.addSpacing(8)
        bl.addWidget(QLabel("Tách:"))
        self.ex_slider = QSlider(Qt.Orientation.Horizontal)
        self.ex_slider.setRange(0, 100)
        self.ex_slider.setFixedWidth(130)
        self.ex_lbl = QLabel("0%")
        self.ex_slider.valueChanged.connect(self._on_explode)
        bl.addWidget(self.ex_slider)
        bl.addWidget(self.ex_lbl)

        self.cut_btn = QPushButton("Lát cắt 3D")
        self.cut_btn.setCheckable(True)
        self.cut_btn.setChecked(False)
        self.cut_btn.clicked.connect(lambda on: self.gl_view.set_cutaway(on))
        bl.addWidget(self.cut_btn)

        web_btn = QPushButton("Mở WebGL 3D")
        web_btn.setObjectName("SoftCobaltBtn")
        web_btn.clicked.connect(self._open_webgl)
        bl.addStretch(1)
        bl.addWidget(web_btn)
        root.addWidget(bar)

        sp = QSplitter(Qt.Orientation.Horizontal)
        self.gl_view = OpenGLBenchWidget(self.groups, self.parts, cutaway_default=False)
        self.gl_view.part_clicked.connect(self._on_part_selected)
        sp.addWidget(self.gl_view)

        side = QFrame()
        side.setObjectName("LightCard")
        side.setFixedWidth(330)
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
        self.gl_view.explode = v / 100.0
        self.ex_lbl.setText(f"{v}%")
        self.gl_view.update()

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

"""Tab Mo hinh 3D tuong tac tich hop trong App Python (numpy + QPainter, khong can WebEngine).

Tinh nang:
  - Hien thi du 32 chi tiet xuat tu code_python_freecad.py
  - Xoay, phong to/thu nho, dich chuyen, 5 goc nhin nhanh
  - Tat / bat tung cum & tung bo phan le
  - Thanh keo tach lap rap tong the (0-100%) & keo di doi rieng tung bo phan (-40..+140 mm)
  - Click truc tiep vao bo phan tren mo hinh 3D de hien bang Thong so ky thuat & Vai tro
  - Nut mo trinh xem WebGL toan man hinh 60 FPS (web/mo-hinh-3d.html)
"""
import base64
import json
import math
import os
from typing import Dict, List, Optional, Tuple

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QLinearGradient,
    QPainter,
    QPen,
    QPolygonF,
)
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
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

CAMERA_PRESETS = {
    "iso":   ("Tổng thể",  -0.52, 0.42, 1.05, [170.0, -10.0, 38.0]),
    "front": ("Mặt trước",  0.00, 0.08, 1.18, [170.0,   0.0, 42.0]),
    "top":   ("Từ trên",    0.00, 1.46, 1.05, [170.0, -12.0, 35.0]),
    "laser": ("Cụm Laser", -0.68, 0.34, 2.30, [ 12.0,   0.0, 62.0]),
    "ldr":   ("Cụm LDR",    0.62, 0.34, 2.30, [315.0,   0.0, 58.0]),
}


def _decode_tris_np(b64_str: str) -> Tuple[np.ndarray, np.ndarray]:
    """Giai ma base64 Int16 thanh mang tam giac (N, 3, 3) va phap tuyen (N, 3)."""
    raw = base64.b64decode(b64_str)
    if not raw:
        return np.zeros((0, 3, 3), dtype=np.float32), np.zeros((0, 3), dtype=np.float32)
    q = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 50.0
    tris = q.reshape(-1, 3, 3)
    e1 = tris[:, 1, :] - tris[:, 0, :]
    e2 = tris[:, 2, :] - tris[:, 0, :]
    normals = np.cross(e1, e2)
    lens = np.linalg.norm(normals, axis=1, keepdims=True)
    lens[lens < 1e-6] = 1.0
    normals /= lens
    return tris, normals


class _PartMesh:
    def __init__(self, idx: int, meta: dict):
        self.idx = idx
        self.ten: str = meta["ten"]
        self.meta: dict = meta
        self.tris, self.normals = _decode_tris_np(meta["v"])
        # Giam bot mat do tam giac chi khi dang keo chuot nhanh (de xoay cuc muot tren moi CPU)
        n_t = len(self.tris)
        stride = max(1, n_t // 260) if n_t > 320 else 1
        self.tris_fast = self.tris[::stride]
        self.normals_fast = self.normals[::stride]

        ex = meta.get("explode", [0.0, 0.0, 35.0])
        ex_arr = np.array(ex, dtype=np.float32)
        ex_len = float(np.linalg.norm(ex_arr)) or 1.0
        self.explode_vec = ex_arr
        self.axis_vec = ex_arr / ex_len
        self.color = np.array(meta.get("mau", [0.5, 0.55, 0.7]), dtype=np.float32)
        self.alpha = float(meta.get("alpha", 1.0))
        self.visible: bool = True
        self.custom_offset: float = 0.0


class NativeModel3DCanvas(QWidget):
    """Canvas 3D render bang numpy + QPainter (tuong thich 100% moi may Windows, click chon bo phan)."""

    part_clicked = pyqtSignal(object)  # _PartMesh | None

    def __init__(self, parts: List[_PartMesh], parent=None):
        super().__init__(parent)
        self.parts = parts
        self.setMinimumSize(420, 340)
        self.setMouseTracking(False)

        self.yaw = CAMERA_PRESETS["iso"][1]
        self.pitch = CAMERA_PRESETS["iso"][2]
        self.zoom = CAMERA_PRESETS["iso"][3]
        self.pan = list(CAMERA_PRESETS["iso"][4])
        self.explode = 0.0
        self.show_laser = True
        self.show_refs = True
        self.selected_part: Optional[_PartMesh] = None
        self._dragging = False
        self._drag_mode = "rot"
        self._last_pos = QPointF()
        self._down_pos = QPointF()

        # Cache tam giac man hinh cho click picking chinh xac
        self._pick_xy: Optional[np.ndarray] = None  # (M, 3, 2)
        self._pick_part_idx: Optional[np.ndarray] = None  # (M,)

    def apply_preset(self, key: str):
        _, y, p, z, pan = CAMERA_PRESETS.get(key, CAMERA_PRESETS["iso"])
        self.yaw, self.pitch, self.zoom, self.pan = y, p, z, list(pan)
        self.update()

    def _is_rendered(self, pt: _PartMesh) -> bool:
        if not pt.visible:
            return False
        if pt.ten == "ref_tia_laser" and (not self.show_laser or self.explode > 0.08):
            return False
        if pt.meta.get("kind") == "ref" and not self.show_refs:
            return False
        return True

    def _project_scene(self, fast: bool):
        w, h = float(self.width()), float(self.height())
        if w < 10 or h < 10:
            return None

        cy, sy = math.cos(self.yaw), math.sin(self.yaw)
        cp, sp = math.cos(self.pitch), math.sin(self.pitch)
        # Ma tran xoay (3x3): ap dung Rz(yaw) roi Rx(pitch)
        rz = np.array([[cy, -sy, 0.0], [sy, cy, 0.0], [0.0, 0.0, 1.0]], dtype=np.float32)
        rx = np.array([[1.0, 0.0, 0.0], [0.0, sp, cp], [0.0, -cp, sp]], dtype=np.float32)
        rot = rx @ rz
        rot_t = rot.T

        dist = (640.0 + 95.0 * self.explode) / self.zoom
        focal = min(w, h) * 1.48
        cx, cy_scr = w * 0.5, h * 0.5
        pan_vec = np.array([self.pan[0], self.pan[1], self.pan[2] + 20.0 * self.explode], dtype=np.float32)

        l1 = np.array([0.48, -0.58, 0.66], dtype=np.float32)
        l2 = np.array([-0.60, 0.45, 0.35], dtype=np.float32)

        all_xy = []
        all_z = []
        all_rgb = []
        all_alpha = []
        all_pidx = []

        for pt in self.parts:
            if not self._is_rendered(pt):
                continue
            tris = pt.tris_fast if fast else pt.tris
            norms = pt.normals_fast if fast else pt.normals
            if len(tris) == 0:
                continue

            off = pt.explode_vec * self.explode + pt.axis_vec * pt.custom_offset - pan_vec
            pts_cam = (tris + off) @ rot_t
            z_cam = pts_cam[:, :, 2] - dist
            # Bo tam giac sau camera
            valid = np.all(z_cam < -20.0, axis=1)
            if not np.any(valid):
                continue

            pts_cam = pts_cam[valid]
            norms_v = norms[valid]
            z_cam = z_cam[valid]

            # Chieu phoi canh
            inv_z = focal / (-z_cam)
            sx = cx + pts_cam[:, :, 0] * inv_z
            sy_scr = cy_scr - pts_cam[:, :, 1] * inv_z

            # Backface culling nhe (giu mat huong ve nguoi xem de giam 50% tam giac can ve!)
            area2 = (sx[:, 1] - sx[:, 0]) * (sy_scr[:, 2] - sy_scr[:, 0]) - (sx[:, 2] - sx[:, 0]) * (sy_scr[:, 1] - sy_scr[:, 0])
            front = area2 < -0.15  # chi giu mat du lon > 0.15px^2
            if not np.any(front):
                front = np.abs(area2) > 0.2
                if not np.any(front):
                    continue

            sx = sx[front]
            sy_scr = sy_scr[front]
            norms_v = norms_v[front]
            z_depth = np.mean(z_cam[front], axis=1)

            # Tinh anh sang 2 nguon
            d1 = np.maximum(np.abs(norms_v @ l1), 0.0)
            d2 = np.maximum(norms_v @ l2, 0.0) * 0.38
            hemi = 0.30 + 0.16 * np.maximum(norms_v[:, 2], 0.0)
            shade = np.clip(hemi + 0.62 * d1 + d2, 0.22, 1.18)

            if pt.meta.get("kind") == "laser":
                rgb = np.tile(np.array([255, 62, 72], dtype=np.float32), (len(z_depth), 1))
            else:
                base = pt.color * 255.0
                rgb = np.clip(base[None, :] * shade[:, None], 0, 255)
                if pt is self.selected_part:
                    rgb = np.clip(rgb * 0.55 + np.array([255, 214, 64]) * 0.45 + 22.0, 0, 255)

            xy = np.stack([sx, sy_scr], axis=2)  # (K, 3, 2)
            all_xy.append(xy)
            all_z.append(z_depth)
            all_rgb.append(rgb.astype(np.uint8))
            all_alpha.append(np.full(len(z_depth), int(round(pt.alpha * 255)), dtype=np.uint8))
            all_pidx.append(np.full(len(z_depth), pt.idx, dtype=np.int16))

        if not all_xy:
            return None

        xy_cat = np.concatenate(all_xy, axis=0)
        z_cat = np.concatenate(all_z, axis=0)
        rgb_cat = np.concatenate(all_rgb, axis=0)
        alp_cat = np.concatenate(all_alpha, axis=0)
        pidx_cat = np.concatenate(all_pidx, axis=0)

        # Painter's algorithm: xa ve truoc, gan ve sau (z_cam am -> gia tri nho hon la xa hon)
        order = np.argsort(z_cat)
        return xy_cat[order], rgb_cat[order], alp_cat[order], pidx_cat[order]

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, not self._dragging)
        w, h = float(self.width()), float(self.height())

        bg = QLinearGradient(0, 0, w, h)
        bg.setColorAt(0.0, QColor("#0B1136"))
        bg.setColorAt(1.0, QColor("#05081E"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(0, 0, w, h), 12, 12)

        proj = self._project_scene(fast=self._dragging)
        if proj is None:
            p.setPen(QColor("#94A3B8"))
            p.setFont(QFont("Be Vietnam Pro", 11))
            p.drawText(QRectF(0, 0, w, h), Qt.AlignmentFlag.AlignCenter, "Chưa có dữ liệu 3D để hiển thị")
            p.end()
            return

        xy, rgb, alp, pidx = proj
        self._pick_xy = xy
        self._pick_part_idx = pidx

        p.setPen(Qt.PenStyle.NoPen)
        # Vong lap ve nhanh bang QPolygonF
        xy_list = xy.tolist()
        rgb_list = rgb.tolist()
        alp_list = alp.tolist()
        for pts, col, a in zip(xy_list, rgb_list, alp_list):
            p.setBrush(QColor(col[0], col[1], col[2], a))
            p.drawPolygon(
                QPolygonF([
                    QPointF(pts[0][0], pts[0][1]),
                    QPointF(pts[1][0], pts[1][1]),
                    QPointF(pts[2][0], pts[2][1]),
                ])
            )

        # Ghi chu goc duoi
        p.setFont(QFont("Be Vietnam Pro", 9))
        p.setPen(QColor("#B8C3F8"))
        p.drawText(
            QRectF(10, h - 24, w - 20, 20),
            Qt.AlignmentFlag.AlignCenter,
            "Kéo trái: xoay · Cuộn: phóng/thu · Chuột phải: di chuyển · Click bộ phận: xem thông số",
        )
        p.end()

    def _pick_at(self, px: float, py: float) -> Optional[_PartMesh]:
        if self._pick_xy is None or self._pick_part_idx is None or len(self._pick_xy) == 0:
            return None
        # Kiem tra bounding box nhanh bang numpy, uu tien tam giac ve sau cung (gan nhat)
        xy = self._pick_xy
        x0, y0 = xy[:, 0, 0], xy[:, 0, 1]
        x1, y1 = xy[:, 1, 0], xy[:, 1, 1]
        x2, y2 = xy[:, 2, 0], xy[:, 2, 1]

        d1 = (px - x1) * (y0 - y1) - (x0 - x1) * (py - y1)
        d2 = (px - x2) * (y1 - y2) - (x1 - x2) * (py - y2)
        d3 = (px - x0) * (y2 - y0) - (x2 - x0) * (py - y0)
        has_neg = (d1 < 0) | (d2 < 0) | (d3 < 0)
        has_pos = (d1 > 0) | (d2 > 0) | (d3 > 0)
        inside = ~(has_neg & has_pos)
        hits = np.nonzero(inside)[0]
        if len(hits) == 0:
            return None
        frontmost = int(self._pick_part_idx[hits[-1]])
        return self.parts[frontmost]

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
        if moved < 5.0 and ev.button() == Qt.MouseButton.LeftButton:
            hit = self._pick_at(ev.position().x(), ev.position().y())
            self.selected_part = hit
            self.part_clicked.emit(hit)
        self.update()

    def wheelEvent(self, ev):
        delta = ev.angleDelta().y()
        factor = 1.12 if delta > 0 else 1.0 / 1.12
        self.zoom = max(0.55, min(4.2, self.zoom * factor))
        self.update()


class Model3DViewWidget(QWidget):
    """Tab Mo hinh 3D day du trong App Python (kem nut mo 3D WebGL 60 FPS)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.groups: List[dict] = []
        self.parts: List[_PartMesh] = []
        self.part_by_name: Dict[str, _PartMesh] = {}
        self._selected: Optional[_PartMesh] = None
        self._load_data()
        self._build_ui()

    def _load_data(self):
        if not os.path.isfile(MODEL_JSON_PATH):
            return
        try:
            with open(MODEL_JSON_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.groups = list(data.get("groups", []))
            for idx, pmeta in enumerate(data.get("parts", [])):
                pm = _PartMesh(idx, pmeta)
                self.parts.append(pm)
                self.part_by_name[pm.ten] = pm
        except Exception:
            self.groups = []
            self.parts = []

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        # Thanh dieu khien tren (2 hang gon gang khong bi cat chu)
        top = QFrame()
        top.setObjectName("SoftTintCard")
        t_col = QVBoxLayout(top)
        t_col.setContentsMargins(10, 7, 10, 7)
        t_col.setSpacing(6)

        row1 = QHBoxLayout()
        row1.setSpacing(6)
        cam_lbl = QLabel("Góc nhìn:")
        cam_lbl.setObjectName("FieldLabel")
        row1.addWidget(cam_lbl)
        for key, (label, *_rest) in CAMERA_PRESETS.items():
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, k=key: self.canvas.apply_preset(k))
            row1.addWidget(b)
        row1.addStretch(1)
        web_btn = QPushButton("🌐 Mở 3D WebGL toàn màn hình")
        web_btn.setObjectName("GoldBtn")
        web_btn.clicked.connect(self._open_webgl_viewer)
        row1.addWidget(web_btn)
        t_col.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        ex_lbl = QLabel("Tách lắp ráp (xa / gần):")
        ex_lbl.setObjectName("FieldLabel")
        self.ex_slider = QSlider(Qt.Orientation.Horizontal)
        self.ex_slider.setRange(0, 100)
        self.ex_slider.setFixedWidth(180)
        self.ex_val = QLabel("0%")
        self.ex_val.setMinimumWidth(38)
        self.ex_val.setStyleSheet("font-family: 'JetBrains Mono', monospace; font-weight: 800; color: #2446E6;")
        self.ex_slider.valueChanged.connect(self._on_explode_changed)
        row2.addWidget(ex_lbl)
        row2.addWidget(self.ex_slider)
        row2.addWidget(self.ex_val)

        self.laser_btn = QPushButton("Tia laser")
        self.laser_btn.setCheckable(True)
        self.laser_btn.setChecked(True)
        self.laser_btn.clicked.connect(self._toggle_laser)
        self.ref_btn = QPushButton("Linh kiện tham khảo")
        self.ref_btn.setCheckable(True)
        self.ref_btn.setChecked(True)
        self.ref_btn.clicked.connect(self._toggle_refs)
        reset_btn = QPushButton("Đặt lại góc nhìn")
        reset_btn.clicked.connect(self._reset_all)

        row2.addWidget(self.laser_btn)
        row2.addWidget(self.ref_btn)
        row2.addWidget(reset_btn)
        row2.addStretch(1)
        t_col.addLayout(row2)
        root.addWidget(top)

        # Than chinh: Trai la Canvas 3D, Phai la Thong so + Cay bo phan
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.canvas = NativeModel3DCanvas(self.parts)
        self.canvas.part_clicked.connect(self._on_part_selected)
        splitter.addWidget(self.canvas)

        side = QFrame()
        side.setObjectName("Card")
        side.setMinimumWidth(310)
        side.setMaximumWidth(370)
        s_lay = QVBoxLayout(side)
        s_lay.setContentsMargins(10, 10, 10, 10)
        s_lay.setSpacing(8)

        # The thong so bo phan dang chon
        spec_box = QFrame()
        spec_box.setObjectName("SoftTintCard")
        sp_lay = QVBoxLayout(spec_box)
        sp_lay.setContentsMargins(10, 8, 10, 8)
        sp_lay.setSpacing(5)

        self.spec_title = QLabel("Chọn 1 bộ phận trên mô hình 3D")
        self.spec_title.setWordWrap(True)
        self.spec_title.setStyleSheet("font-size: 13px; font-weight: 800; color: #0B1136;")
        self.spec_body = QLabel(
            "Bấm trực tiếp vào bất kỳ chi tiết nào (hoặc chọn trong danh sách bên dưới) để xem thông số kích thước, vật liệu, vai trò và kéo di dời riêng bộ phận đó."
        )
        self.spec_body.setWordWrap(True)
        self.spec_body.setStyleSheet("font-size: 11.5px; color: #334155;")
        sp_lay.addWidget(self.spec_title)
        sp_lay.addWidget(self.spec_body)

        mv_row = QHBoxLayout()
        mv_lbl = QLabel("Di dời bộ phận này:")
        mv_lbl.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #334155;")
        self.part_offset_val = QLabel("0 mm")
        self.part_offset_val.setStyleSheet("font-family: 'JetBrains Mono', monospace; font-weight: 800; color: #2446E6;")
        mv_row.addWidget(mv_lbl)
        mv_row.addStretch(1)
        mv_row.addWidget(self.part_offset_val)
        sp_lay.addLayout(mv_row)

        self.part_offset_slider = QSlider(Qt.Orientation.Horizontal)
        self.part_offset_slider.setRange(-40, 140)
        self.part_offset_slider.setValue(0)
        self.part_offset_slider.setEnabled(False)
        self.part_offset_slider.valueChanged.connect(self._on_part_offset_changed)
        sp_lay.addWidget(self.part_offset_slider)

        act_row = QHBoxLayout()
        self.btn_focus_part = QPushButton("Phóng tới")
        self.btn_focus_part.setEnabled(False)
        self.btn_focus_part.clicked.connect(self._focus_selected)
        self.btn_toggle_part = QPushButton("Ẩn bộ phận")
        self.btn_toggle_part.setEnabled(False)
        self.btn_toggle_part.clicked.connect(self._toggle_selected_visibility)
        act_row.addWidget(self.btn_focus_part)
        act_row.addWidget(self.btn_toggle_part)
        sp_lay.addLayout(act_row)
        s_lay.addWidget(spec_box)

        # Cay tat/bat tung cum & tung bo phan
        tree_hdr = QHBoxLayout()
        tl = QLabel(f"BẬT / TẮT BỘ PHẬN ({len(self.parts)} chi tiết)")
        tl.setObjectName("SectionTitle")
        show_all_btn = QPushButton("Hiện tất cả")
        show_all_btn.setObjectName("SoftBtn")
        show_all_btn.clicked.connect(self._show_all_parts)
        tree_hdr.addWidget(tl)
        tree_hdr.addStretch(1)
        tree_hdr.addWidget(show_all_btn)
        s_lay.addLayout(tree_hdr)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(16)
        self.tree.setStyleSheet("QTreeWidget { border: 1px solid #DCE4F5; border-radius: 8px; font-size: 12px; }")
        self._populate_tree()
        self.tree.itemChanged.connect(self._on_tree_item_changed)
        self.tree.itemClicked.connect(self._on_tree_item_clicked)
        s_lay.addWidget(self.tree, stretch=1)

        splitter.addWidget(side)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        root.addWidget(splitter, stretch=1)

    def _populate_tree(self):
        self.tree.blockSignals(True)
        self.tree.clear()
        for g in self.groups:
            g_item = QTreeWidgetItem([g["name"]])
            g_item.setFlags(g_item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate)
            g_item.setCheckState(0, Qt.CheckState.Checked)
            g_item.setData(0, Qt.ItemDataRole.UserRole, ("group", g["id"]))
            for pname in g["parts"]:
                pm = self.part_by_name.get(pname)
                if not pm:
                    continue
                c_item = QTreeWidgetItem([pm.meta.get("label", pname)])
                c_item.setFlags(c_item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                c_item.setCheckState(0, Qt.CheckState.Checked if pm.visible else Qt.CheckState.Unchecked)
                c_item.setData(0, Qt.ItemDataRole.UserRole, ("part", pname))
                g_item.addChild(c_item)
            self.tree.addTopLevelItem(g_item)
        self.tree.expandAll()
        self.tree.blockSignals(False)

    def _on_explode_changed(self, val: int):
        self.canvas.explode = val / 100.0
        self.ex_val.setText(f"{val}%")
        self.canvas.update()

    def _toggle_laser(self, checked: bool):
        self.canvas.show_laser = checked
        self.canvas.update()

    def _toggle_refs(self, checked: bool):
        self.canvas.show_refs = checked
        self.canvas.update()

    def _on_tree_item_changed(self, item: QTreeWidgetItem, _col: int):
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not data:
            return
        kind, key = data
        checked = item.checkState(0) == Qt.CheckState.Checked
        if kind == "part":
            pm = self.part_by_name.get(key)
            if pm:
                pm.visible = checked
                if pm is self._selected:
                    self.btn_toggle_part.setText("Ẩn bộ phận" if pm.visible else "Hiện bộ phận")
                self.canvas.update()
        elif kind == "group":
            for i in range(item.childCount()):
                ch = item.child(i)
                cdata = ch.data(0, Qt.ItemDataRole.UserRole)
                if cdata and cdata[0] == "part":
                    pm = self.part_by_name.get(cdata[1])
                    if pm:
                        pm.visible = ch.checkState(0) == Qt.CheckState.Checked
            self.canvas.update()

    def _on_tree_item_clicked(self, item: QTreeWidgetItem, _col: int):
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and data[0] == "part":
            pm = self.part_by_name.get(data[1])
            if pm:
                self.canvas.selected_part = pm
                self._on_part_selected(pm)
                self.canvas.update()

    def _on_part_selected(self, pm: Optional[_PartMesh]):
        self._selected = pm
        if pm is None:
            self.spec_title.setText("Chọn 1 bộ phận trên mô hình 3D")
            self.spec_body.setText(
                "Bấm trực tiếp vào bất kỳ chi tiết nào trên sa bàn để xem thông số kỹ thuật và di dời riêng bộ phận đó."
            )
            self.part_offset_slider.setEnabled(False)
            self.btn_focus_part.setEnabled(False)
            self.btn_toggle_part.setEnabled(False)
            return

        m = pm.meta
        self.spec_title.setText(m.get("label", pm.ten))
        tol = f"\n• Dung sai / Lắp: {m['tolerance']}" if m.get("tolerance") else ""
        self.spec_body.setText(
            f"• Vật liệu: {m.get('material', '—')}\n"
            f"• Kích thước: {m.get('dims', '—')}{tol}\n"
            f"• Số lượng: {m.get('qty', 1)} cái · Thể tích: ~{m.get('volume_cm3', 0)} cm³\n\n"
            f"Vai trò: {m.get('role', '')}"
        )
        self.part_offset_slider.blockSignals(True)
        self.part_offset_slider.setValue(int(round(pm.custom_offset)))
        self.part_offset_slider.setEnabled(True)
        self.part_offset_slider.blockSignals(False)
        self.part_offset_val.setText(f"{int(round(pm.custom_offset))} mm")
        self.btn_focus_part.setEnabled(True)
        self.btn_toggle_part.setEnabled(True)
        self.btn_toggle_part.setText("Ẩn bộ phận" if pm.visible else "Hiện bộ phận")

    def _on_part_offset_changed(self, val: int):
        if self._selected is None:
            return
        self._selected.custom_offset = float(val)
        self.part_offset_val.setText(f"{val} mm")
        self.canvas.update()

    def _focus_selected(self):
        if self._selected is None:
            return
        ctr = self._selected.meta.get("center", [170.0, 0.0, 45.0])
        self.canvas.pan = [float(ctr[0]), float(ctr[1]), float(ctr[2])]
        self.canvas.zoom = 2.4
        self.canvas.update()

    def _toggle_selected_visibility(self):
        if self._selected is None:
            return
        self._selected.visible = not self._selected.visible
        self.btn_toggle_part.setText("Ẩn bộ phận" if self._selected.visible else "Hiện bộ phận")
        self._populate_tree()
        self.canvas.update()

    def _show_all_parts(self):
        for pm in self.parts:
            pm.visible = True
        self.canvas.show_laser = True
        self.canvas.show_refs = True
        self.laser_btn.setChecked(True)
        self.ref_btn.setChecked(True)
        self._populate_tree()
        if self._selected:
            self.btn_toggle_part.setText("Ẩn bộ phận")
        self.canvas.update()

    def _reset_all(self):
        for pm in self.parts:
            pm.visible = True
            pm.custom_offset = 0.0
        self.ex_slider.setValue(0)
        self.canvas.show_laser = True
        self.canvas.show_refs = True
        self.laser_btn.setChecked(True)
        self.ref_btn.setChecked(True)
        self.canvas.selected_part = None
        self.canvas.apply_preset("iso")
        self._on_part_selected(None)
        self._populate_tree()

    def _open_webgl_viewer(self):
        if os.path.isfile(WEB_3D_HTML_PATH):
            QDesktopServices.openUrl(QUrl.fromLocalFile(WEB_3D_HTML_PATH))

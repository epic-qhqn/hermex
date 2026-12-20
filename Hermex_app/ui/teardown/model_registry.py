"""Nap model 3D JSON va cau hinh Teardown, tu dong tinh bbox/camera khi doi model moi."""
import json
import math
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

from ...core.calibration import APP_DIR

DEFAULT_MODEL_PATH = os.path.join(APP_DIR, "assets", "hermex_model_3d.json")
DEFAULT_CONFIG_PATH = os.path.join(APP_DIR, "assets", "hermex_teardown_config.json")


@dataclass
class CameraTarget:
    yaw: float = -0.52
    pitch: float = 0.42
    zoom: float = 1.02
    pan: Tuple[float, float, float] = (170.0, -10.0, 38.0)

    def as_dict(self) -> dict:
        return {
            "yaw": float(self.yaw),
            "pitch": float(self.pitch),
            "zoom": float(self.zoom),
            "pan": [float(self.pan[0]), float(self.pan[1]), float(self.pan[2])],
        }


@dataclass
class CalloutSpec:
    part_name: str
    title: str
    sub: str = ""


@dataclass
class GroupGeometry:
    group_id: str
    name: str
    short_label: str
    parts: List[str]
    bbox_min: Tuple[float, float, float]
    bbox_max: Tuple[float, float, float]
    center: Tuple[float, float, float]
    radius: float
    camera: CameraTarget


@dataclass
class TeardownConfig:
    version: str = "1.0"
    num_layers: int = 4
    default_layer: int = 2
    group_labels: Dict[str, str] = field(default_factory=dict)
    layer_descriptions: List[str] = field(default_factory=list)
    group_layers: Dict[str, int] = field(default_factory=dict)
    part_layers: Dict[str, int] = field(default_factory=dict)
    cutaway_hide_parts: Set[str] = field(default_factory=set)
    xray_parts: Set[str] = field(default_factory=set)
    explode_overrides: Dict[str, List[float]] = field(default_factory=dict)
    group_cameras: Dict[str, CameraTarget] = field(default_factory=dict)
    overview_callouts: List[str] = field(default_factory=list)
    callouts: Dict[str, CalloutSpec] = field(default_factory=dict)
    tour_steps: List[dict] = field(default_factory=list)

    def layer_of(self, part_name: str, group_id: str = "") -> int:
        if part_name in self.part_layers:
            return max(1, min(self.num_layers, int(self.part_layers[part_name])))
        if group_id in self.group_layers:
            return max(1, min(self.num_layers, int(self.group_layers[group_id])))
        return max(1, min(self.num_layers, int(self.default_layer)))

    def explode_of(self, part_name: str, fallback: List[float]) -> List[float]:
        ov = self.explode_overrides.get(part_name)
        if isinstance(ov, (list, tuple)) and len(ov) == 3:
            return [float(ov[0]), float(ov[1]), float(ov[2])]
        return [float(fallback[0]), float(fallback[1]), float(fallback[2])]


@dataclass
class ModelPackage:
    groups: List[dict]
    parts_meta: List[dict]
    group_geom: Dict[str, GroupGeometry]
    config: TeardownConfig
    model_path: str
    config_path: Optional[str]
    scene_center: Tuple[float, float, float]
    scene_radius: float

    def get_group_camera(self, group_id: Optional[str]) -> Optional[CameraTarget]:
        if not group_id:
            return None
        if group_id in self.config.group_cameras:
            return self.config.group_cameras[group_id]
        gg = self.group_geom.get(group_id)
        return gg.camera if gg is not None else None

    def get_short_group_label(self, group_id: str) -> str:
        if group_id in self.config.group_labels:
            return self.config.group_labels[group_id]
        gg = self.group_geom.get(group_id)
        if gg is not None:
            return gg.short_label
        return group_id.capitalize()[:14]

    def get_callouts_for(self, group_id: Optional[str], limit: int = 5) -> List[CalloutSpec]:
        """Tra ve toi da `limit` nhan tieu diem cho cum dang chon hoac toan canh."""
        out: List[CalloutSpec] = []
        meta_by_name = {str(pm.get("ten", "")): pm for pm in self.parts_meta}
        if group_id and group_id in self.group_geom:
            candidates = list(self.group_geom[group_id].parts)
            # Uu tien cac part co khai bao callout rieng
            candidates.sort(key=lambda pn: (0 if pn in self.config.callouts else 1))
        else:
            candidates = [pn for pn in self.config.overview_callouts if pn in meta_by_name]
            if not candidates:
                # Tu dong chon dai dien khi doi model 3D moi khong co config
                seen_groups: Set[str] = set()
                for pm in self.parts_meta:
                    gid = str(pm.get("group", ""))
                    pn = str(pm.get("ten", ""))
                    if gid not in seen_groups and pn and pn != "ref_tia_laser":
                        seen_groups.add(gid)
                        candidates.append(pn)
        for pn in candidates:
            if pn not in meta_by_name:
                continue
            spec = self.config.callouts.get(pn)
            if spec is None:
                pm = meta_by_name[pn]
                raw_lbl = str(pm.get("label", pn)).replace("\u2014", "-").replace("\u2013", "-")
                title = raw_lbl if len(raw_lbl) <= 22 else raw_lbl[:20] + ".."
                sub = str(pm.get("material", "")).replace("\u2014", "-").replace("\u2013", "-")
                if len(sub) > 24:
                    sub = sub[:22] + ".."
                spec = CalloutSpec(part_name=pn, title=title, sub=sub)
            out.append(spec)
            if len(out) >= limit:
                break
        return out


def _part_bbox(pm: dict) -> Tuple[Tuple[float, float, float], Tuple[float, float, float]]:
    bb = pm.get("bbox")
    if isinstance(bb, (list, tuple)) and len(bb) == 2:
        bmin, bmax = bb[0], bb[1]
        if len(bmin) == 3 and len(bmax) == 3:
            return (
                (float(bmin[0]), float(bmin[1]), float(bmin[2])),
                (float(bmax[0]), float(bmax[1]), float(bmax[2])),
            )
    if isinstance(bb, (list, tuple)) and len(bb) == 6:
        return (
            (float(bb[0]), float(bb[1]), float(bb[2])),
            (float(bb[3]), float(bb[4]), float(bb[5])),
        )
    c = pm.get("center", [0.0, 0.0, 0.0])
    if isinstance(c, (list, tuple)) and len(c) == 3:
        cx, cy, cz = float(c[0]), float(c[1]), float(c[2])
    else:
        cx = cy = cz = 0.0
    return ((cx - 10.0, cy - 10.0, cz - 10.0), (cx + 10.0, cy + 10.0, cz + 10.0))


def _auto_camera_for_bbox(
    bmin: Tuple[float, float, float],
    bmax: Tuple[float, float, float],
    scene_radius: float,
) -> CameraTarget:
    cx = (bmin[0] + bmax[0]) * 0.5
    cy = (bmin[1] + bmax[1]) * 0.5
    cz = (bmin[2] + bmax[2]) * 0.5
    dx = max(12.0, bmax[0] - bmin[0])
    dy = max(12.0, bmax[1] - bmin[1])
    dz = max(12.0, bmax[2] - bmin[2])
    rad = max(12.0, 0.5 * math.sqrt(dx * dx + dy * dy + dz * dz))
    ratio = scene_radius / rad if rad > 1e-3 else 1.0
    zoom = max(0.95, min(2.45, 0.85 * ratio))
    yaw = -0.45 if cx <= (bmin[0] + bmax[0]) * 0.5 + 1e-3 else 0.45
    return CameraTarget(yaw=yaw, pitch=0.34, zoom=zoom, pan=(cx, cy, cz))


def _short_label_from_name(name: str, gid: str) -> str:
    clean = (name or gid).replace("\u2014", "-").replace("\u2013", "-").strip()
    if "(" in clean:
        clean = clean.split("(", 1)[0].strip()
    if "&" in clean:
        clean = clean.split("&", 1)[0].strip()
    if len(clean) > 14:
        clean = clean[:14].strip()
    return clean or gid.capitalize()


def _load_config(config_path: Optional[str]) -> TeardownConfig:
    if not config_path or not os.path.isfile(config_path):
        return TeardownConfig()
    with open(config_path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    group_cams: Dict[str, CameraTarget] = {}
    for gid, spec in (raw.get("group_cameras") or {}).items():
        if not isinstance(spec, dict):
            continue
        pan = spec.get("pan", [170.0, 0.0, 40.0])
        group_cams[str(gid)] = CameraTarget(
            yaw=float(spec.get("yaw", -0.5)),
            pitch=float(spec.get("pitch", 0.35)),
            zoom=float(spec.get("zoom", 1.2)),
            pan=(float(pan[0]), float(pan[1]), float(pan[2])),
        )
    callouts: Dict[str, CalloutSpec] = {}
    for pn, cs in (raw.get("callouts") or {}).items():
        if isinstance(cs, dict):
            callouts[str(pn)] = CalloutSpec(
                part_name=str(pn),
                title=str(cs.get("title", pn)),
                sub=str(cs.get("sub", "")),
            )
    explode_overrides: Dict[str, List[float]] = {}
    for pn, vec in (raw.get("explode_overrides") or {}).items():
        if isinstance(vec, (list, tuple)) and len(vec) == 3:
            explode_overrides[str(pn)] = [float(vec[0]), float(vec[1]), float(vec[2])]
    return TeardownConfig(
        version=str(raw.get("version", "1.0")),
        num_layers=max(1, int(raw.get("num_layers", 4))),
        default_layer=max(1, int(raw.get("default_layer", 2))),
        group_labels={str(k): str(v) for k, v in (raw.get("group_labels") or {}).items()},
        layer_descriptions=[str(x) for x in (raw.get("layer_descriptions") or [])],
        group_layers={str(k): int(v) for k, v in (raw.get("group_layers") or {}).items()},
        part_layers={str(k): int(v) for k, v in (raw.get("part_layers") or {}).items()},
        cutaway_hide_parts={str(x) for x in (raw.get("cutaway_hide_parts") or [])},
        xray_parts={str(x) for x in (raw.get("xray_parts") or [])},
        explode_overrides=explode_overrides,
        group_cameras=group_cams,
        overview_callouts=[str(x) for x in (raw.get("overview_callouts") or [])],
        callouts=callouts,
        tour_steps=list(raw.get("tour_steps") or []),
    )


def load_model_package(
    model_path: Optional[str] = None,
    config_path: Optional[str] = None,
) -> ModelPackage:
    """Nap file model 3D bat ky va ghep cau hinh teardown (co fallback tu dong)."""
    mpath = model_path or DEFAULT_MODEL_PATH
    cpath = config_path if config_path is not None else DEFAULT_CONFIG_PATH
    cfg = _load_config(cpath)

    if not os.path.isfile(mpath):
        return ModelPackage(
            groups=[],
            parts_meta=[],
            group_geom={},
            config=cfg,
            model_path=mpath,
            config_path=cpath if (cpath and os.path.isfile(cpath)) else None,
            scene_center=(170.0, 0.0, 40.0),
            scene_radius=180.0,
        )

    with open(mpath, "r", encoding="utf-8") as f:
        data = json.load(f)

    parts_meta = list(data.get("parts", []))
    raw_groups = list(data.get("groups", []))

    # Neu model JSON moi khong khai bao groups, tu dong gom theo truong `group` trong parts
    if not raw_groups and parts_meta:
        grouped: Dict[str, List[str]] = {}
        for pm in parts_meta:
            gid = str(pm.get("group", "main"))
            grouped.setdefault(gid, []).append(str(pm.get("ten", "")))
        raw_groups = [
            {"id": gid, "name": gid.capitalize(), "parts": pnames}
            for gid, pnames in grouped.items()
        ]

    meta_by_name = {str(pm.get("ten", "")): pm for pm in parts_meta}

    # Tinh bbox toan canh de suy ra zoom tuong doi cho cac cum moi
    sx0 = sy0 = sz0 = float("inf")
    sx1 = sy1 = sz1 = float("-inf")
    for pm in parts_meta:
        b0, b1 = _part_bbox(pm)
        sx0, sy0, sz0 = min(sx0, b0[0]), min(sy0, b0[1]), min(sz0, b0[2])
        sx1, sy1, sz1 = max(sx1, b1[0]), max(sy1, b1[1]), max(sz1, b1[2])
    if not math.isfinite(sx0):
        sx0, sy0, sz0, sx1, sy1, sz1 = 0.0, -50.0, 0.0, 340.0, 50.0, 80.0
    scene_center = ((sx0 + sx1) * 0.5, (sy0 + sy1) * 0.5, (sz0 + sz1) * 0.5)
    scene_radius = max(
        40.0,
        0.5 * math.sqrt((sx1 - sx0) ** 2 + (sy1 - sy0) ** 2 + (sz1 - sz0) ** 2),
    )

    group_geom: Dict[str, GroupGeometry] = {}
    for g in raw_groups:
        gid = str(g.get("id", ""))
        gname = str(g.get("name", gid))
        pnames = [str(x) for x in (g.get("parts") or []) if str(x) in meta_by_name]
        bx0 = by0 = bz0 = float("inf")
        bx1 = by1 = bz1 = float("-inf")
        for pn in pnames:
            b0, b1 = _part_bbox(meta_by_name[pn])
            bx0, by0, bz0 = min(bx0, b0[0]), min(by0, b0[1]), min(bz0, b0[2])
            bx1, by1, bz1 = max(bx1, b1[0]), max(by1, b1[1]), max(bz1, b1[2])
        if not math.isfinite(bx0):
            bmin, bmax = (0.0, 0.0, 0.0), (20.0, 20.0, 20.0)
        else:
            bmin, bmax = (bx0, by0, bz0), (bx1, by1, bz1)
        center = ((bmin[0] + bmax[0]) * 0.5, (bmin[1] + bmax[1]) * 0.5, (bmin[2] + bmax[2]) * 0.5)
        rad = max(
            12.0,
            0.5 * math.sqrt((bmax[0] - bmin[0]) ** 2 + (bmax[1] - bmin[1]) ** 2 + (bmax[2] - bmin[2]) ** 2),
        )
        cam = cfg.group_cameras.get(gid) or _auto_camera_for_bbox(bmin, bmax, scene_radius)
        short = cfg.group_labels.get(gid) or _short_label_from_name(gname, gid)
        group_geom[gid] = GroupGeometry(
            group_id=gid,
            name=gname,
            short_label=short,
            parts=pnames,
            bbox_min=bmin,
            bbox_max=bmax,
            center=center,
            radius=rad,
            camera=cam,
        )

    return ModelPackage(
        groups=raw_groups,
        parts_meta=parts_meta,
        group_geom=group_geom,
        config=cfg,
        model_path=mpath,
        config_path=cpath if (cpath and os.path.isfile(cpath)) else None,
        scene_center=scene_center,
        scene_radius=scene_radius,
    )

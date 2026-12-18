"""Trinh nap & cache bo Sprite Pixel Art 16x16 offline sac net (Nearest-Neighbor) cho HERMEX."""
import os
from typing import Dict, Tuple

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap, QTransform

from ..core.calibration import APP_DIR

SPRITES_DIR = os.path.join(APP_DIR, "assets", "sprites")

_RAW_CACHE: Dict[str, QPixmap] = {}
_SCALED_CACHE: Dict[Tuple[str, int, bool], QPixmap] = {}


def _fallback_pixmap(name: str) -> QPixmap:
    """Ve 16x16 fallback sac net neu thieu file anh."""
    pm = QPixmap(16, 16)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    col = "#FF2E55" if "alice" in name or "red" in name else (
        "#3B82F6" if "bob" in name or "blue" in name else (
            "#FFD43B" if "key" in name or "bolt" in name else "#00E5A8"
        )
    )
    p.fillRect(2, 2, 12, 12, QColor("#080B33"))
    p.fillRect(4, 4, 8, 8, QColor(col))
    p.end()
    return pm


def get_sprite(name: str, scale: int = 4, flip_x: bool = False) -> QPixmap:
    """Lay QPixmap phong to Nearest-Neighbor (FastTransformation) khong bao gio bi mo."""
    key = (name, int(scale), bool(flip_x))
    cached = _SCALED_CACHE.get(key)
    if cached is not None:
        return cached

    raw = _RAW_CACHE.get(name)
    if raw is None:
        path = os.path.join(SPRITES_DIR, f"{name}.png")
        pm = QPixmap(path) if os.path.isfile(path) else QPixmap()
        raw = pm if not pm.isNull() else _fallback_pixmap(name)
        _RAW_CACHE[name] = raw

    out = raw
    if flip_x:
        out = out.transformed(QTransform().scale(-1.0, 1.0), Qt.TransformationMode.FastTransformation)
    if scale > 1:
        out = out.scaled(
            out.width() * scale,
            out.height() * scale,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )
    _SCALED_CACHE[key] = out
    return out


def get_icon(name: str, size: int = 16) -> QIcon:
    """Tao QIcon tu sprite 16x16 pixel sac net de thay the emoji tren cac nut bam."""
    scale = max(1, round(size / 16))
    return QIcon(get_sprite(name, scale=scale))


def list_installed_sprites() -> list[str]:
    if not os.path.isdir(SPRITES_DIR):
        return []
    return sorted(os.path.splitext(fn)[0] for fn in os.listdir(SPRITES_DIR) if fn.endswith(".png"))

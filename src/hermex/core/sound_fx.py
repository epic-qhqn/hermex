"""Trinh phat am thanh 8-bit chiptune sieu nhe offline (QSoundEffect + fallback winsound)."""
import os
import sys
from typing import Dict

from PyQt6.QtCore import QUrl

from .calibration import APP_DIR

SFX_DIR = os.path.join(APP_DIR, "assets", "sfx")

try:
    from PyQt6.QtMultimedia import QSoundEffect
    _HAS_QT_AUDIO = True
except Exception:
    QSoundEffect = None  # type: ignore
    _HAS_QT_AUDIO = False


class SoundManager:
    """Quan ly am thanh giao dien & game; tu dong im lang khi chay offscreen/headless."""

    def __init__(self):
        self.enabled: bool = True
        self.volume: float = 0.55
        self._effects: Dict[str, object] = {}
        self._headless: bool = (os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen")

    def list_sfx(self) -> list[str]:
        if not os.path.isdir(SFX_DIR):
            return []
        return sorted(os.path.splitext(fn)[0] for fn in os.listdir(SFX_DIR) if fn.endswith(".wav"))

    def set_enabled(self, on: bool):
        self.enabled = bool(on)

    def set_volume(self, vol: float):
        self.volume = max(0.0, min(1.0, float(vol)))
        for eff in self._effects.values():
            try:
                eff.setVolume(self.volume)  # type: ignore[attr-defined]
            except Exception:
                pass

    def play(self, name: str):
        if not self.enabled or self._headless:
            return
        path = os.path.join(SFX_DIR, f"{name}.wav")
        if not os.path.isfile(path):
            return

        if _HAS_QT_AUDIO and QSoundEffect is not None:
            try:
                eff = self._effects.get(name)
                if eff is None:
                    eff = QSoundEffect()
                    eff.setSource(QUrl.fromLocalFile(path))
                    eff.setVolume(self.volume)
                    self._effects[name] = eff
                eff.setVolume(self.volume)  # type: ignore[attr-defined]
                eff.play()  # type: ignore[attr-defined]
                return
            except Exception:
                pass

        if sys.platform == "win32":
            try:
                import winsound
                winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            except Exception:
                pass


SFX = SoundManager()

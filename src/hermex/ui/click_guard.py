"""Chong bam lap: bo qua cac cu bam lien tuc vao cung 1 nut trong khoang thoi gian ngan."""
from PyQt6.QtCore import QThread, QTimer
import time
from typing import Dict

_last_hit: Dict[str, float] = {}


def click_ok(key: str, cooldown_ms: int = 700) -> bool:
    """Tra ve True neu du thoi gian tu lan bam truoc cua cung 'key'; nguoc lai False (bo qua cu bam)."""
    now = time.monotonic()
    prev = _last_hit.get(key, 0.0)
    if now - prev < cooldown_ms / 1000.0:
        return False
    _last_hit[key] = now
    return True


def reset_guards() -> None:
    """Xoa moc thoi gian (dung trong kiem thu de cac phep bam lien tiep khong bi chan)."""
    _last_hit.clear()


def dispose_dialog(dlg) -> None:
    """Huy hop thoai da dong de khong tich luy (cho luong nen chay xong roi moi huy)."""
    running = [t for t in dlg.findChildren(QThread) if t.isRunning()]
    if running:
        running[0].finished.connect(lambda: QTimer.singleShot(50, lambda: dispose_dialog(dlg)))
        return
    dlg.deleteLater()

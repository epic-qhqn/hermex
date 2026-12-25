"""Dung QThread an toan khi dong app/dong hop thoai: khong bao gio huy luong con dang chay (Qt se abort)."""
import atexit
import time
from typing import Set

from PyQt6.QtCore import QThread

_LIVE: Set[QThread] = set()


def _purge() -> None:
    for w in [x for x in _LIVE if not x.isRunning()]:
        _LIVE.discard(w)


def retire_thread(worker) -> None:
    """Buong 1 worker: da xong thi huy ngay, con chay thi tach khoi cua so cha va giu song toi khi tu ket thuc."""
    if worker is None:
        return
    try:
        if not worker.isRunning():
            worker.deleteLater()
            return
        worker.setParent(None)
    except RuntimeError:  # doi tuong Qt da bi huy tu truoc
        return
    _purge()
    _LIVE.add(worker)


def wait_retired(timeout_s: float = 8.0) -> None:
    """Goi luc thoat app: cho cac luong da buong ket thuc han."""
    deadline = time.monotonic() + timeout_s
    for w in list(_LIVE):
        w.wait(max(1, int((deadline - time.monotonic()) * 1000)))
    _purge()


atexit.register(wait_retired)

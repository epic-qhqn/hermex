"""Tour huong dan nhanh 4 buoc kieu Spotlight (khong sua layout chinh, vuong vuc 0px)."""
from typing import Callable, List, Tuple

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from ..core.sound_fx import SFX
from .theme import fs


class SpotlightTourOverlay(QWidget):
    """Lop phu Spotlight 4 buoc chi cho nguoi dung thu tu thao tac ngay lan dau mo app."""

    tour_finished = pyqtSignal(bool)  # skipped_or_completed

    def __init__(self, parent: QWidget, steps: List[Tuple[Callable[[], QWidget], str, str]]):
        super().__init__(parent)
        self._steps = steps
        self._idx = 0
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self.card = QFrame(self)
        self.card.setObjectName("TourCard")
        self.card.setStyleSheet(
            "QFrame#TourCard { background-color: #080B33; border: 2px solid #FFD43B; border-radius: 0px; }"
            "QLabel { color: #FFFFFF; border: none; background: transparent; }"
        )
        cl = QVBoxLayout(self.card)
        cl.setContentsMargins(12, 10, 12, 10)
        cl.setSpacing(6)

        hdr = QHBoxLayout()
        self.step_badge = QLabel("1/4")
        self.step_badge.setStyleSheet(
            f"background: #FFD43B; color: #080B33; padding: 2px 6px; "
            f"font-family: 'JetBrains Mono', monospace; font-size: {fs(11.5)}; font-weight: 800;"
        )
        self.title_lbl = QLabel("")
        self.title_lbl.setStyleSheet(f"color: #FFD43B; font-size: {fs(15)}; font-weight: 800;")
        hdr.addWidget(self.step_badge)
        hdr.addWidget(self.title_lbl, stretch=1)
        cl.addLayout(hdr)

        self.body_lbl = QLabel("")
        self.body_lbl.setWordWrap(True)
        self.body_lbl.setStyleSheet(f"color: #E2E8F0; font-size: {fs(13.5)};")
        cl.addWidget(self.body_lbl)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        self.btn_skip = QPushButton("Bỏ qua")
        self.btn_skip.setStyleSheet(
            "background: transparent; color: #9AA6E0; border: 1.5px solid #4A59B5; "
            "border-radius: 0px; padding: 4px 8px; font-weight: 700;"
        )
        self.btn_skip.clicked.connect(lambda: self._finish(False))

        self.btn_prev = QPushButton("Trước")
        self.btn_prev.setStyleSheet(
            "background: #141C73; color: #FFFFFF; border: 1.5px solid #4A59B5; "
            "border-radius: 0px; padding: 4px 10px; font-weight: 700;"
        )
        self.btn_prev.clicked.connect(self._go_prev)

        self.btn_next = QPushButton("Tiếp ->")
        self.btn_next.setStyleSheet(
            "background: #FFD43B; color: #080B33; border: 2px solid #FFD43B; "
            "border-radius: 0px; padding: 4px 12px; font-weight: 800;"
        )
        self.btn_next.clicked.connect(self._go_next)

        btn_row.addWidget(self.btn_skip)
        btn_row.addStretch(1)
        btn_row.addWidget(self.btn_prev)
        btn_row.addWidget(self.btn_next)
        cl.addLayout(btn_row)

        self.hint_lbl = QLabel("Enter / →: Tiếp  |  ←: Trước  |  Esc: Bỏ qua")
        self.hint_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint_lbl.setStyleSheet(f"color: #9AA6E0; font-size: {fs(11)}; font-weight: 600;")
        cl.addWidget(self.hint_lbl)

        self.card.setFixedWidth(360)
        # Tab chi di vong trong the huong dan, khong nhay ra cac nut bi che phia sau
        for b in (self.btn_skip, self.btn_prev, self.btn_next):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.sync_geometry()

    def start(self):
        self._idx = 0
        self.sync_geometry()
        self._apply_step()
        self.show()
        self.raise_()
        self.setFocus()

    def sync_geometry(self):
        p = self.parentWidget()
        if p is not None:
            self.setGeometry(p.rect())
        self._position_card()

    def _ensure_target_scrolled_visible(self, w: QWidget):
        cur = w.parentWidget()
        while cur is not None:
            if isinstance(cur, QScrollArea):
                cur.ensureWidgetVisible(w, 12, 16)
                break
            cur = cur.parentWidget()

    def _target_rect(self) -> QRectF:
        if not self._steps or self._idx < 0 or self._idx >= len(self._steps):
            return QRectF()
        getter = self._steps[self._idx][0]
        w = getter()
        if w is None or not w.isVisible():
            return QRectF()
        tl = w.mapTo(self.parentWidget(), w.rect().topLeft())
        return QRectF(tl.x() - 4, tl.y() - 4, w.width() + 8, w.height() + 8)

    def _position_card(self):
        r = self._target_rect()
        cw, ch = self.card.width(), self.card.sizeHint().height()
        pw, ph = max(360, self.width()), max(240, self.height())
        if r.isNull():
            x = (pw - cw) // 2
            y = (ph - ch) // 2
        else:
            # Uu tien dat ben phai hoac ben trai neu target hep; neu rong thi dat duoi/tren
            if r.right() + 14 + cw <= pw:
                x = int(r.right() + 14)
                y = int(max(12, min(ph - ch - 12, r.top())))
            elif r.left() - 14 - cw >= 0:
                x = int(r.left() - 14 - cw)
                y = int(max(12, min(ph - ch - 12, r.top())))
            elif r.bottom() + 12 + ch <= ph:
                x = int(max(12, min(pw - cw - 12, r.center().x() - cw / 2)))
                y = int(r.bottom() + 12)
            else:
                x = int(max(12, min(pw - cw - 12, r.center().x() - cw / 2)))
                y = int(max(12, r.top() - 12 - ch))
        self.card.setGeometry(x, y, cw, max(128, ch))

    def _apply_step(self):
        n = len(self._steps)
        getter, title, body = self._steps[self._idx]
        w = getter()
        if w is not None and w.isVisible():
            self._ensure_target_scrolled_visible(w)
        self.step_badge.setText(f"{self._idx + 1}/{n}")
        self.title_lbl.setText(title)
        self.body_lbl.setText(body)
        self.btn_prev.setEnabled(self._idx > 0)
        self.btn_next.setText("Bắt đầu ngay!" if self._idx == n - 1 else "Tiếp ->")
        self._position_card()
        self.update()

    def _go_prev(self):
        if self._idx > 0:
            SFX.play("click")
            self._idx -= 1
            self._apply_step()

    def _go_next(self):
        SFX.play("click")
        if self._idx + 1 >= len(self._steps):
            self._finish(True)
        else:
            self._idx += 1
            self._apply_step()

    def _finish(self, completed: bool):
        SFX.play("green_ok" if completed else "click")
        self.hide()
        self.tour_finished.emit(completed)

    def focusNextPrevChild(self, _next: bool) -> bool:
        return True

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key.Key_Escape:
            self._finish(False)
            ev.accept()
            return
        if ev.key() in (Qt.Key.Key_Right, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._go_next()
            ev.accept()
            return
        if ev.key() == Qt.Key.Key_Left:
            self._go_prev()
            ev.accept()
            return
        super().keyPressEvent(ev)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton and not self.card.geometry().contains(ev.pos()):
            self._finish(False)
            ev.accept()
            return
        super().mousePressEvent(ev)

    def paintEvent(self, _ev):
        p = QPainter(self)
        outer = QPainterPath()
        outer.addRect(QRectF(self.rect()))
        r = self._target_rect()
        if not r.isNull():
            hole = QPainterPath()
            hole.addRect(r)
            dim = outer.subtracted(hole)
            p.fillPath(dim, QColor(4, 7, 28, 178))
            p.setPen(QPen(QColor("#FFD43B"), 3.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(r)
        else:
            p.fillPath(outer, QColor(4, 7, 28, 178))
        p.end()


class ContextCoachBar(QFrame):
    """Thanh goi y ngu canh gon 1 hang (co the bo qua bat cu luc nao, vuong 0px)."""

    dismissed = pyqtSignal()

    def __init__(self, parent: QWidget = None):
        super().__init__(parent)
        self.setObjectName("ContextCoachBar")
        self.setStyleSheet(
            "QFrame#ContextCoachBar { background-color: #080B33; border: 1.5px solid #2E3BA8; "
            "border-left: 4px solid #FFD43B; border-radius: 0px; }"
            "QFrame#ContextCoachBar QLabel { color: #E2E8F0; border: none; background: transparent; }"
        )
        self._action_cb: Callable[[], None] = lambda: None

        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 4, 6, 4)
        lay.setSpacing(8)

        self.badge_lbl = QLabel("HƯỚNG DẪN")
        lay.addWidget(self.badge_lbl)

        self.text_lbl = QLabel("")
        self.text_lbl.setWordWrap(True)
        lay.addWidget(self.text_lbl, stretch=1)

        self.btn_action = QPushButton("")
        self.btn_action.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_action.setVisible(False)
        self.btn_action.clicked.connect(self._on_action)
        lay.addWidget(self.btn_action)

        self.btn_dismiss = QPushButton("Bỏ qua")
        self.btn_dismiss.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_dismiss.clicked.connect(self._on_dismiss)
        lay.addWidget(self.btn_dismiss)

        self.setMaximumHeight(72)
        self.apply_font_scale()

    def apply_font_scale(self):
        self.badge_lbl.setStyleSheet(
            f"background-color: #FFD43B; color: #080B33; padding: 2px 6px; "
            f"font-family: 'JetBrains Mono', monospace; font-size: {fs(10.5)}; font-weight: 800;"
        )
        self.text_lbl.setStyleSheet(f"color: #F1F5F9; font-size: {fs(12.5)}; font-weight: 600;")
        self.btn_action.setStyleSheet(
            f"QPushButton {{ background-color: #00E5A8; color: #080B33; border: 1.5px solid #080B33; "
            f"border-radius: 0px; padding: 2px 8px; font-size: {fs(11.5)}; font-weight: 800; }}"
            f"QPushButton:hover {{ background-color: #5CF2C8; }}"
        )
        self.btn_dismiss.setStyleSheet(
            f"QPushButton {{ background-color: transparent; color: #9AA6E0; border: 1.5px solid #3B47B8; "
            f"border-radius: 0px; padding: 2px 8px; font-size: {fs(11.5)}; font-weight: 700; }}"
            f"QPushButton:hover {{ background-color: #1A237E; color: #FFFFFF; }}"
        )

    def set_tip(
        self,
        text: str,
        action_text: str = "",
        action_cb: Callable[[], None] = None,
        badge: str = "HƯỚNG DẪN",
    ):
        self.badge_lbl.setText(badge)
        self.text_lbl.setText(text)
        if action_text and action_cb is not None:
            self._action_cb = action_cb
            self.btn_action.setText(action_text)
            self.btn_action.setVisible(True)
        else:
            self._action_cb = lambda: None
            self.btn_action.setVisible(False)

    def _on_action(self):
        SFX.play("click")
        if self._action_cb is not None:
            self._action_cb()

    def _on_dismiss(self):
        SFX.play("click")
        self.hide()
        self.dismissed.emit()

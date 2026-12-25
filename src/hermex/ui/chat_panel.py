"""Tab Nhan tin: San khau minh hoa 3 chang AES-256-GCM + Chat 2 che do + Pixel Eve."""
import os

from PyQt6.QtCore import Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QPixmap
from PyQt6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..core.protocol_session import HermexSessionController
from ..core.qkd_engine import is_image_file, is_risky_file, strip_invisible
from ..core.sound_fx import SFX
from .aes_visualizer import AesVisualizerWidget
from .click_guard import click_ok
from .pixel_sprites import get_icon, get_sprite
from .theme import clear_inline_style, scale_inline_qss
from .ux_tour import ContextCoachBar


MAX_FEED_ITEMS = 200  # khung chat chi giu 200 dong gan nhat de chay lau khong cham


def _soft_wrap(text: str, every: int = 24) -> str:
    """Chen diem ngat vo hinh vao chuoi dai khong co dau cach de khong bi cat mat chu trong bong chat."""
    out = []
    run = 0
    for ch in text:
        out.append(ch)
        run = 0 if ch.isspace() else run + 1
        if run >= every:
            out.append("\u200b")
            run = 0
    return "".join(out)


class ChatPanelWidget(QWidget):
    """Khung nhan tin & gui anh truc quan hoa truc tiep qua trinh Ma hoa AES-256-GCM."""

    request_goto_keygen = pyqtSignal()
    request_auto_solo_chat = pyqtSignal(str, bool)  # text, secure

    def __init__(self, ctrl: HermexSessionController, parent=None):
        super().__init__(parent)
        self.ctrl = ctrl
        self._secure_mode: bool = False
        self._has_key: bool = False
        self.allow_auto_solo: bool = True  # dang chon "2 may" thi khong tu noi thu 1 may
        self._last_note: str = ""
        self._file_titles: dict = {}  # xfer_id -> (nhan tieu de, ten tep)
        self._build_ui()

        self.ctrl.key_state_changed.connect(self._on_key_state_changed)
        self.ctrl.chat_message.connect(self._on_chat_message)
        self.ctrl.file_event.connect(self._on_file_event)
        self.ctrl.lan_state_changed.connect(self._on_lan_state)

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 8, 10, 8)
        outer.setSpacing(6)

        self.coach_bar = ContextCoachBar()
        outer.addWidget(self.coach_bar)

        # 1. San khau minh hoa 3 chang AES-256-GCM (Ban goc -> Ma AES / Anh nhieu tuyet -> Giai ma + Pixel Eve)
        self.aes_viz = AesVisualizerWidget()
        outer.addWidget(self.aes_viz)

        # 2. Thanh chon nhanh 2 che do gui (gon, khong mo ngoac thua)
        top_bar = QFrame()
        top_bar.setObjectName("SoftBox")
        tb_lay = QHBoxLayout(top_bar)
        tb_lay.setContentsMargins(8, 6, 8, 6)
        tb_lay.setSpacing(6)

        self.btn_plain = QPushButton("Gửi thường")
        self.btn_plain.setIcon(get_icon("scroll"))
        self.btn_plain.setCheckable(True)
        self.btn_plain.setChecked(True)
        self.btn_plain.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_plain.clicked.connect(lambda: self._set_mode(False))

        self.btn_secure = QPushButton("Gửi mã hóa")
        self.btn_secure.setIcon(get_icon("padlock"))
        self.btn_secure.setCheckable(True)
        self.btn_secure.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_secure.clicked.connect(lambda: self._set_mode(True))

        tb_lay.addWidget(self.btn_plain)
        tb_lay.addWidget(self.btn_secure)
        tb_lay.addStretch(1)

        self.key_pill = QLabel("Chưa có khóa ánh sáng")
        self.key_pill.setStyleSheet(
            "background: #FFF9DB; color: #080B33; border: 2px solid #080B33; "
            "border-radius: 0px; padding: 4px 10px; font-size: 11.5px; font-weight: 800;"
        )
        tb_lay.addWidget(self.key_pill)
        outer.addWidget(top_bar)

        # 3. Khung Chat sach se
        chat_card = QFrame()
        chat_card.setObjectName("LightCard")
        cc_lay = QVBoxLayout(chat_card)
        cc_lay.setContentsMargins(10, 8, 10, 8)
        cc_lay.setSpacing(6)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.feed_host = QWidget()
        self.feed_lay = QVBoxLayout(self.feed_host)
        self.feed_lay.setContentsMargins(2, 2, 6, 2)
        self.feed_lay.setSpacing(6)

        # The khoi dau nhanh lap khoang trong khung Chat (tu an khi co tin nhan that)
        self.welcome_card = self._build_welcome_empty_state()
        self.feed_lay.addWidget(self.welcome_card)
        self.feed_lay.addStretch(1)
        self.scroll.setWidget(self.feed_host)
        # Cuon xuong cuoi SAU khi khung da tinh lai chieu cao (cuon ngay luc chen se thieu 1 tin)
        self._stick_bottom = True
        sb = self.scroll.verticalScrollBar()
        sb.rangeChanged.connect(lambda _lo, hi: sb.setValue(hi) if self._stick_bottom else None)
        sb.valueChanged.connect(self._on_feed_scrolled)
        cc_lay.addWidget(self.scroll, stretch=1)

        # Hang mau cau gui nhanh 1 cham
        quick_row = QHBoxLayout()
        quick_row.setSpacing(5)
        ql = QLabel("Gửi nhanh:")
        ql.setStyleSheet("font-size: 11px; font-weight: 800; color: #4D5682;")
        quick_row.addWidget(ql)
        for short, phrase in (
            ("Xin chào!", "Xin chào từ trạm lượng tử!"),
            ("Mật khẩu Lab", "Mật khẩu Lab: 2026"),
            ("Chống nghe lén", "BB84 chống nghe lén!"),
        ):
            qb = QPushButton(short)
            qb.setToolTip(phrase)
            qb.setStyleSheet("padding: 3px 8px; font-size: 11px; font-weight: 700;")
            qb.clicked.connect(lambda _=False, p=phrase: self._quick_send_phrase(p))
            quick_row.addWidget(qb)
        quick_row.addStretch(1)
        cc_lay.addLayout(quick_row)

        comp_row = QHBoxLayout()
        comp_row.setSpacing(6)
        self.attach_btn = QPushButton("Gửi file")
        self.attach_btn.setIcon(get_icon("chest_blue"))
        self.attach_btn.setObjectName("SoftCobaltBtn")
        self.attach_btn.setEnabled(False)
        self.attach_btn.clicked.connect(self._choose_and_send_file)

        self.demo_img_btn = QPushButton("Thử ảnh mẫu")
        self.demo_img_btn.setIcon(get_icon("gem_gold"))
        self.demo_img_btn.clicked.connect(self._demo_sample_image_aes)

        self.input_edit = QLineEdit()
        self.input_edit.setPlaceholderText("Nhập tin nhắn rồi nhấn Enter...")
        self.input_edit.returnPressed.connect(self._send_current_text)

        self.send_btn = QPushButton("Gửi")
        self.send_btn.setObjectName("PrimaryBtn")
        self.send_btn.clicked.connect(self._send_current_text)

        comp_row.addWidget(self.attach_btn)
        comp_row.addWidget(self.demo_img_btn)
        comp_row.addWidget(self.input_edit, stretch=1)
        comp_row.addWidget(self.send_btn)
        cc_lay.addLayout(comp_row)
        outer.addWidget(chat_card, stretch=1)
        self._refresh_mode_styles()
        self.refresh_coach_bar()

    def refresh_coach_bar(self):
        if self._has_key:
            self.coach_bar.set_tip(
                "Đã có khóa ánh sáng! Gõ tin nhắn rồi nhấn Enter để xem nội dung biến thành mã AES trước khi đi qua Wi-Fi.",
                "Thử ảnh mẫu",
                self._demo_sample_image_aes,
                badge="SẴN SÀNG",
            )
        else:
            self.coach_bar.set_tip(
                (
                    "Bạn vẫn gõ 'Gửi thường' để thử ngay (app tự nối thử 1 máy). Muốn 'Gửi mã hóa' thì tạo khóa trước nhé!"
                    if self.allow_auto_solo or self.ctrl.is_connected()
                    else "Đang chọn 2 máy: hãy nối Alice với Bob trước, rồi tạo khóa để gửi tin mã hóa nhé!"
                ),
                "Tạo khóa",
                self.request_goto_keygen.emit,
                badge="HƯỚNG DẪN",
            )

    def _build_welcome_empty_state(self) -> QFrame:
        box = QFrame()
        box.setObjectName("SoftBox")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)

        hdr = QLabel("So sánh tin thường và tin có khóa ánh sáng")
        hdr.setObjectName("SidebarHeading")
        lay.addWidget(hdr)

        cols = QHBoxLayout()
        cols.setSpacing(8)

        c_plain = QFrame()
        c_plain.setStyleSheet("QFrame { background: #FFF5F7; border: 2px solid #B00E37; border-radius: 0px; }")
        pl = QVBoxLayout(c_plain)
        pl.setContentsMargins(8, 7, 8, 7)
        pl.setSpacing(4)
        pt = QLabel("1. Gửi thường qua Wi-Fi")
        pt.setStyleSheet("font-weight: 800; color: #B00E37; border: none;")
        pd = QLabel("Tin nhắn đi nguyên văn qua Wi-Fi. Ai bắt được gói tin đều đọc hết nội dung bên trong.")
        pd.setWordWrap(True)
        pd.setStyleSheet("font-size: 11.5px; color: #232A52; border: none;")
        pb = QPushButton("Thử tin thường")
        pb.setIcon(get_icon("scroll"))
        pb.clicked.connect(lambda: self._demo_text_transfer(False))
        pb.setToolTip("Xem Eve đọc trộm tin gửi thường")
        pl.addWidget(pt)
        pl.addWidget(pd, stretch=1)
        pl.addWidget(pb)

        c_aes = QFrame()
        c_aes.setStyleSheet("QFrame { background: #ECFFF8; border: 2px solid #047857; border-radius: 0px; }")
        al = QVBoxLayout(c_aes)
        al.setContentsMargins(8, 7, 8, 7)
        al.setSpacing(4)
        at = QLabel("2. Gửi có khóa ánh sáng")
        at.setStyleSheet("font-weight: 800; color: #047857; border: none;")
        ad = QLabel("Khóa sinh ra từ tia sáng nên không bao giờ đi qua Wi-Fi. Nội dung được trộn thành mã rối và ảnh nhiễu.")
        ad.setWordWrap(True)
        ad.setStyleSheet("font-size: 11.5px; color: #232A52; border: none;")
        ab_row = QHBoxLayout()
        ab1 = QPushButton("Thử tin khóa")
        ab1.setIcon(get_icon("padlock"))
        ab1.setObjectName("PrimaryBtn")
        ab1.clicked.connect(lambda: self._demo_text_transfer(True))
        ab1.setToolTip("Gửi thử tin đã khóa bằng khóa ánh sáng")
        ab2 = QPushButton("Thử ảnh")
        ab2.setIcon(get_icon("gem_gold"))
        ab2.clicked.connect(self._demo_sample_image_aes)
        ab2.setToolTip("Gửi thử ảnh mã hóa, Eve chỉ thấy nhiễu")
        ab_row.addWidget(ab1, stretch=1)
        ab_row.addWidget(ab2)
        al.addWidget(at)
        al.addWidget(ad, stretch=1)
        al.addLayout(ab_row)

        cols.addWidget(c_plain, stretch=1)
        cols.addWidget(c_aes, stretch=1)
        lay.addLayout(cols)
        return box

    def _quick_send_phrase(self, phrase: str):
        SFX.play("click")
        if self.ctrl.is_connected():
            use_sec = self._secure_mode and self._has_key
            self.ctrl.send_chat(phrase, secure=use_sec)
        elif self.ctrl.hw_mode == "virtual" and not self._secure_mode:
            self.request_auto_solo_chat.emit(phrase, False)
        else:
            self._demo_text_transfer(self._has_key, custom_text=phrase)

    def _demo_text_transfer(self, secure: bool, custom_text: str = ""):
        from ..core.qkd_engine import encrypt_text_aes_gcm

        if not click_ok("chat_demo_text", 500):
            return
        sample_txt = custom_text or ("Mật khẩu phòng Lab: HERMEX-2026" if secure else "Hẹn gặp nhau lúc 14h tại phòng STEM!")
        if self.ctrl.is_connected() and ((not secure) or self._has_key):
            self.ctrl.send_chat(sample_txt, secure=secure)
            return
        if secure:
            bits = self.ctrl.session_key_bits if self.ctrl.session_key_bits else [1, 0, 1, 1, 0, 1, 0, 0, 1, 1, 0, 1, 0, 1, 1, 0]
            enc = encrypt_text_aes_gcm(sample_txt, bits)
            fp = self.ctrl.session_key_fp or "DEMO"
            wire = (enc["nonce_hex"] + enc["ciphertext_hex"]).upper()
            self.aes_viz.canvas.show_text_transfer(sample_txt, True, wire, fp)
            SFX.play("aes_lock")
        else:
            self.aes_viz.canvas.show_text_transfer(sample_txt, False, sample_txt, "")
            SFX.play("click")

    def _set_mode(self, secure: bool):
        if secure and not self._has_key:
            self._add_system_note("Chưa có khóa ánh sáng - hãy bấm Tạo khóa trước khi bật Gửi mã hóa.")
            self._secure_mode = False
        else:
            self._secure_mode = secure
        self._refresh_mode_styles()

    def _refresh_mode_styles(self):
        self.btn_plain.blockSignals(True)
        self.btn_secure.blockSignals(True)
        self.btn_plain.setChecked(not self._secure_mode)
        self.btn_secure.setChecked(self._secure_mode)
        self.btn_plain.blockSignals(False)
        self.btn_secure.blockSignals(False)

        if self._secure_mode:
            self.btn_secure.setStyleSheet("background: #00E5A8; color: #080B33; border: 2px solid #080B33; font-weight: 800;")
            clear_inline_style(self.btn_plain)
            self.input_edit.setPlaceholderText("Nhập tin nhắn bí mật...")
            self.send_btn.setText("Gửi mật")
        else:
            self.btn_plain.setStyleSheet("background: #FFD43B; color: #080B33; border: 2px solid #080B33; font-weight: 800;")
            clear_inline_style(self.btn_secure)
            self.input_edit.setPlaceholderText("Nhập tin nhắn thường...")
            self.send_btn.setText("Gửi thường")

    def _on_lan_state(self, state: str, _detail: str):
        connected = (state == "connected")
        # O che do Mo phong, luon cho phep bam Gui (app tu noi thu 1 may neu chua noi)
        self.send_btn.setEnabled(connected or self.ctrl.hw_mode == "virtual")
        self.attach_btn.setEnabled(connected and self._has_key)
        self.refresh_coach_bar()

    def _on_key_state_changed(self, active: bool, n_bits: int, fp: str, reason: str):
        self._has_key = active
        self.attach_btn.setEnabled(active and self.ctrl.is_connected())
        self.aes_viz.canvas.set_key_info(active, fp)
        if active:
            self.key_pill.setText(f"Khóa #{fp} · {n_bits} bit")
            self.key_pill.setStyleSheet(
                "background: #DCFCE7; color: #065F46; border: 2px solid #080B33; "
                "border-radius: 0px; padding: 4px 10px; font-size: 11.5px; font-weight: 800;"
            )
            self._secure_mode = True
            self._add_system_note("Đã mở khóa ánh sáng - sẵn sàng gửi tin và ảnh mã hóa AES!")
        else:
            self._secure_mode = False
            self.key_pill.setText("Chưa có khóa ánh sáng")
            self.key_pill.setStyleSheet(
                "background: #FEE2E2; color: #991B1B; border: 2px solid #080B33; "
                "border-radius: 0px; padding: 4px 10px; font-size: 11.5px; font-weight: 800;"
            )
            if reason:
                self._add_system_note(reason)
        self._refresh_mode_styles()
        self.refresh_coach_bar()

    def _insert_widget(self, w: QWidget):
        idx = max(0, self.feed_lay.count() - 1)
        for child in (w, *w.findChildren(QWidget)):
            if "font-size" in child.styleSheet():
                child.setStyleSheet(scale_inline_qss(child.styleSheet()))
        self._stick_bottom = True
        self.feed_lay.insertWidget(idx, w)
        while self.feed_lay.count() - 2 > MAX_FEED_ITEMS:  # -2: the chao dau va khoang dan cuoi
            old = self.feed_lay.takeAt(1).widget()
            if old is not None:
                old.deleteLater()
        QTimer.singleShot(0, self._scroll_to_bottom)

    def _scroll_to_bottom(self):
        if self._stick_bottom:
            sb = self.scroll.verticalScrollBar()
            sb.setValue(sb.maximum())

    def _on_feed_scrolled(self, val: int):
        # Nguoi dung keo len doc tin cu thi khong giat ve cuoi khi khung co gian
        self._stick_bottom = val >= self.scroll.verticalScrollBar().maximum() - 4

    def show_note(self, text: str):
        """Bao loi/chi dan ngay trong khung chat (khong lap lai cung 1 cau lien tiep)."""
        if text and text != self._last_note:
            self._add_system_note(text)

    def _add_system_note(self, text: str):
        self._last_note = text
        lbl = QLabel(_soft_wrap(text))
        lbl.setTextFormat(Qt.TextFormat.PlainText)
        lbl.setWordWrap(True)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet(
            "background: #EEF1FC; color: #232A52; border: 1px solid #CBD3EB; border-radius: 0px; "
            "padding: 5px 10px; font-size: 11.5px; font-weight: 600;"
        )
        self._insert_widget(lbl)

    def _on_chat_message(self, info: dict):
        if info.get("direction") == "note":
            self.show_note(str(info.get("text", "")))
            return
        self._last_note = ""
        if self.welcome_card.isVisible():
            self.welcome_card.setVisible(False)
        is_out = info.get("direction") == "out"
        is_sec = info.get("mode") == "secure"
        ok = bool(info.get("ok", True))
        txt = str(info.get("text", ""))
        wire = str(info.get("wire_preview", ""))

        # Cap nhat truc quan 3 chang AES + am thanh
        self.aes_viz.canvas.show_text_transfer(txt, is_sec, wire, self.ctrl.session_key_fp)
        SFX.play("aes_lock" if is_sec else "click")

        row = QWidget()
        r_lay = QHBoxLayout(row)
        r_lay.setContentsMargins(0, 0, 0, 0)
        bubble = QFrame()
        bg = "#ECFDF5" if (is_out and is_sec) else ("#FFFBEB" if is_out else ("#EEF2FF" if ok else "#FEF2F2"))
        bubble.setStyleSheet(f"QFrame {{ background: {bg}; border: 2px solid #080B33; border-radius: 0px; }}")
        b_lay = QVBoxLayout(bubble)
        b_lay.setContentsMargins(10, 6, 10, 6)
        b_lay.setSpacing(2)

        tag = "Mã hóa AES" if is_sec else "Gửi thường"
        head = QLabel(f"{info.get('sender', '')} · {info.get('ts', '')} · {tag}")
        head.setStyleSheet(f"font-size: 10.5px; font-weight: 800; color: {'#047857' if is_sec else '#B45309'}; border: none; background: transparent;")
        head.setTextFormat(Qt.TextFormat.PlainText)
        body = QLabel(_soft_wrap(txt))
        body.setTextFormat(Qt.TextFormat.PlainText)  # khong cho tin nhan chen the HTML
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.setStyleSheet("font-size: 13px; color: #080B33; border: none; background: transparent;")
        b_lay.addWidget(head)
        b_lay.addWidget(body)
        bubble.setMaximumWidth(480)

        if is_out:
            r_lay.addStretch(1)
            r_lay.addWidget(bubble)
        else:
            r_lay.addWidget(bubble)
            r_lay.addStretch(1)
        self._insert_widget(row)

    def _on_file_event(self, info: dict):
        if self.welcome_card.isVisible():
            self.welcome_card.setVisible(False)
        kind = info.get("kind")
        if kind == "error":
            self._add_system_note(f"Lỗi gửi file: {info.get('error', '')}")
            return
        if kind in ("delivered", "failed"):
            self._on_file_result(info, kind == "delivered")
            return
        is_out = kind == "sent"
        fname = str(info.get("filename", ""))
        fpath = str(info.get("path", ""))
        cipher_prev = str(info.get("cipher_preview", ""))
        self.aes_viz.canvas.show_file_transfer(fname, fpath if is_image_file(fname) else "", cipher_prev, str(info.get("key_fp", "")))
        SFX.play("aes_lock")

        row = QWidget()
        r_lay = QHBoxLayout(row)
        r_lay.setContentsMargins(0, 0, 0, 0)
        card = QFrame()
        card.setStyleSheet("QFrame { background: #E9FFF5; border: 2px solid #080B33; border-radius: 0px; }")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(10, 7, 10, 7)
        c_lay.setSpacing(4)
        verb = ("Đang gửi" if info.get("pending") else "Đã gửi") if is_out else "Đã nhận"
        title = QLabel(_soft_wrap(f"{verb}: {fname}"))
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setWordWrap(True)
        if is_out and info.get("xfer_id") is not None:
            self._file_titles[info["xfer_id"]] = (title, fname)
        title.setStyleSheet("font-weight: 800; color: #065F46; border: none; background: transparent;")
        c_lay.addWidget(title)
        if fpath and os.path.isfile(fpath) and is_image_file(fname):
            pix = QPixmap(fpath)
            if not pix.isNull():
                il = QLabel()
                il.setStyleSheet("border: none; background: transparent;")
                il.setPixmap(pix.scaled(180, 120, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                c_lay.addWidget(il)
        if fpath and os.path.isfile(fpath):
            ob = QPushButton("Mở file")
            ob.clicked.connect(lambda _=False, p=fpath: self._open_file(p))
            c_lay.addWidget(ob)
        card.setMaximumWidth(360)
        if is_out:
            r_lay.addStretch(1)
            r_lay.addWidget(card)
        else:
            r_lay.addWidget(card)
            r_lay.addStretch(1)
        self._insert_widget(row)

    def _on_file_result(self, info: dict, ok: bool):
        """May kia xac nhan (hoac khong) da mo duoc tep: luc nay moi doi thanh "Da gui"."""
        title, fname = self._file_titles.pop(info.get("xfer_id"), (None, str(info.get("filename", ""))))
        try:
            if title is not None:
                title.setText(_soft_wrap(f"{'Đã gửi xong' if ok else 'Gửi không thành công'}: {fname}"))
                title.setStyleSheet(
                    f"font-weight: 800; color: {'#065F46' if ok else '#B00E37'}; border: none; background: transparent;"
                )
        except RuntimeError:  # the da bi don khoi khung chat
            pass
        if not ok:
            self._add_system_note(f"{fname}: {info.get('error', '')}")

    def _open_file(self, path: str):
        if is_risky_file(path):
            ans = QMessageBox.warning(
                self,
                "Tệp có thể chạy lệnh",
                f"{os.path.basename(path)} là tệp chương trình. Chỉ mở nếu bạn tin người gửi.\nBạn vẫn muốn mở?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _send_current_text(self):
        txt = self.input_edit.text().strip()
        if not strip_invisible(txt):
            self.input_edit.clear()
            return
        if not self.ctrl.is_connected():
            if self.ctrl.hw_mode == "virtual":
                if self._secure_mode and not self._has_key and self.allow_auto_solo:
                    self._add_system_note("Chưa có khóa ánh sáng - đang gửi thử tin thường để bạn xem trước nhé!")
                    self.request_auto_solo_chat.emit(txt, False)
                    self.input_edit.clear()
                    return
                self.request_auto_solo_chat.emit(txt, self._secure_mode)
                if self.allow_auto_solo:
                    self.input_edit.clear()
                return
            self._add_system_note("Chế độ Mạch thật: hãy nối 2 máy Alice và Bob trước khi gửi tin.")
            return
        if self.ctrl.send_chat(txt, secure=self._secure_mode):
            self.input_edit.clear()

    def _choose_and_send_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn ảnh hoặc file", "", "Tất cả (*.*);;Ảnh (*.png *.jpg *.jpeg);;PDF (*.pdf);;Văn bản (*.txt)"
        )
        if path:
            self.ctrl.send_secure_file(path)

    def _demo_sample_image_aes(self):
        """1 cham tao anh mau Pixel Art va trinh dien ma hoa anh thanh nhieu tuyet AES -> Giai ma."""
        import tempfile
        from ..core.qkd_engine import encrypt_bytes_aes_gcm

        if not click_ok("chat_demo_image", 800):
            return
        pm = get_sprite("chest_red", scale=6)
        sample_path = os.path.join(tempfile.gettempdir(), "hermex_sample_aes.png")
        pm.save(sample_path, "PNG")
        bits = self.ctrl.session_key_bits if self.ctrl.session_key_bits else [1, 0, 1, 1, 0, 1, 0, 0, 1, 1, 0, 1, 0, 1, 1, 0]
        with open(sample_path, "rb") as f:
            raw = f.read()
        enc = encrypt_bytes_aes_gcm(raw, "anh_mau_hermex.png", bits)
        fp = self.ctrl.session_key_fp or "DEMO"
        cipher_preview = (enc["nonce_hex"] + enc["ciphertext_hex"][:48]).upper()
        self.aes_viz.canvas.show_file_transfer("anh_mau_hermex.png", sample_path, cipher_preview, fp)
        SFX.play("aes_lock")

"""Tab Nhan tin 2 che do (Thuong - lo ban ro vs Bao mat BB84 AES-256-GCM) & Truyen tep."""
import os
from typing import Optional

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices, QPixmap
from PyQt6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ..core.protocol_session import HermexSessionController
from ..core.qkd_engine import is_image_file


class ChatPanelWidget(QWidget):
    """Khung nhan tin & truyen tep so sanh truc tiep Ban ro (Thuong) vs Ma hoa khoa luong tu BB84."""

    def __init__(self, ctrl: HermexSessionController, parent=None):
        super().__init__(parent)
        self.ctrl = ctrl
        self._secure_mode: bool = False
        self._has_key: bool = False
        self._build_ui()

        self.ctrl.key_state_changed.connect(self._on_key_state_changed)
        self.ctrl.chat_message.connect(self._on_chat_message)
        self.ctrl.file_event.connect(self._on_file_event)
        self.ctrl.lan_state_changed.connect(self._on_lan_state)

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(10)

        # Thanh trang thai khoa & chon che do gui
        top_bar = QFrame()
        top_bar.setObjectName("SoftBox")
        tb_lay = QHBoxLayout(top_bar)
        tb_lay.setContentsMargins(10, 7, 10, 7)
        tb_lay.setSpacing(8)

        lbl_m = QLabel("Chế độ nhắn tin:")
        lbl_m.setObjectName("FieldLabel")
        tb_lay.addWidget(lbl_m)

        self.btn_plain = QPushButton("🔓 Nhắn tin thường (Không mã hóa)")
        self.btn_plain.setCheckable(True)
        self.btn_plain.setChecked(True)
        self.btn_plain.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_plain.clicked.connect(lambda: self._set_mode(False))

        self.btn_secure = QPushButton("🔒 Bảo mật bằng khóa BB84 (AES-256-GCM)")
        self.btn_secure.setCheckable(True)
        self.btn_secure.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_secure.clicked.connect(lambda: self._set_mode(True))

        tb_lay.addWidget(self.btn_plain)
        tb_lay.addWidget(self.btn_secure)
        tb_lay.addStretch(1)

        self.key_pill = QLabel("Chưa có khóa BB84 · Chạy tạo khóa để mở chat mật")
        self.key_pill.setStyleSheet(
            "background: #FFF9DB; color: #080B33; border: 1.5px solid #080B33; "
            "border-radius: 0px; padding: 4px 10px; font-size: 11.5px; font-weight: 800;"
        )
        tb_lay.addWidget(self.key_pill)
        outer.addWidget(top_bar)

        # Splitter: Trai la khung Chat, Phai la "Goc nhin ke nghe len Eve tren mang LAN"
        splitter = QSplitter(Qt.Orientation.Horizontal)

        # --- TRAI: KHUNG CHAT ---
        chat_card = QFrame()
        chat_card.setObjectName("LightCard")
        cc_lay = QVBoxLayout(chat_card)
        cc_lay.setContentsMargins(10, 10, 10, 10)
        cc_lay.setSpacing(8)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.feed_host = QWidget()
        self.feed_lay = QVBoxLayout(self.feed_host)
        self.feed_lay.setContentsMargins(4, 4, 8, 4)
        self.feed_lay.setSpacing(8)
        self.feed_lay.addStretch(1)
        self.scroll.setWidget(self.feed_host)
        cc_lay.addWidget(self.scroll, stretch=1)

        self._add_system_note(
            "Mẹo trải nghiệm: Hãy thử gửi 1 tin nhắn ở chế độ 'Nhắn tin thường' trước và nhìn sang ô 'Kẻ nghe lén Eve' bên phải — "
            "sau đó tạo khóa BB84 (Đèn Xanh) rồi bật chế độ 'Bảo mật BB84' để so sánh sự khác biệt!"
        )

        # Thanh nhap tin nhan + dinh kem tep
        comp_row = QHBoxLayout()
        comp_row.setSpacing(6)
        self.attach_btn = QPushButton("📎 Gửi tệp mật (AES)")
        self.attach_btn.setObjectName("SoftBtn")
        self.attach_btn.setEnabled(False)
        self.attach_btn.setToolTip("Chọn Ảnh / PDF / TXT để mã hóa bằng khóa BB84 và gửi qua mạng LAN")
        self.attach_btn.clicked.connect(self._choose_and_send_file)

        self.input_edit = QLineEdit()
        self.input_edit.setPlaceholderText("Nhập tin nhắn gửi sang máy kia (nhấn Enter để gửi)...")
        self.input_edit.returnPressed.connect(self._send_current_text)

        self.send_btn = QPushButton("Gửi tin")
        self.send_btn.setObjectName("PrimaryBtn")
        self.send_btn.clicked.connect(self._send_current_text)

        comp_row.addWidget(self.attach_btn)
        comp_row.addWidget(self.input_edit, stretch=1)
        comp_row.addWidget(self.send_btn)
        cc_lay.addLayout(comp_row)
        splitter.addWidget(chat_card)

        # --- PHAI: GOC NHIN EVE TREN DUONG TRUYEN LAN ---
        eve_card = QFrame()
        eve_card.setObjectName("DarkSubCard")
        ec_lay = QVBoxLayout(eve_card)
        ec_lay.setContentsMargins(12, 10, 12, 10)
        ec_lay.setSpacing(8)

        e_hdr = QHBoxLayout()
        e_title = QLabel("👁 GÓC NHÌN KẺ NGHE LÉN (EVE) TRÊN WI-FI / LAN")
        e_title.setObjectName("DarkCardEyebrow")
        clr_btn = QPushButton("Xóa")
        clr_btn.setStyleSheet(
            "background: transparent; color: #CBD5E1; border: 1px solid #3B49A8; "
            "border-radius: 0px; padding: 2px 9px; font-size: 11px;"
        )
        e_hdr.addWidget(e_title)
        e_hdr.addStretch(1)
        e_hdr.addWidget(clr_btn)
        ec_lay.addLayout(e_hdr)

        e_desc = QLabel(
            "Ô này mô phỏng đúng dữ liệu đi qua sóng Wi-Fi / dây mạng LAN. "
            "Tin nhắn thường sẽ lộ nguyên văn; còn tin/tệp mã hóa BB84 chỉ là chuỗi mã ngẫu nhiên vô nghĩa với Eve."
        )
        e_desc.setWordWrap(True)
        e_desc.setStyleSheet("color: #B8C3F8; font-size: 11.5px;")
        ec_lay.addWidget(e_desc)

        self.eve_console = QPlainTextEdit()
        self.eve_console.setObjectName("PacketConsole")
        self.eve_console.setReadOnly(True)
        self.eve_console.setMaximumBlockCount(400)
        clr_btn.clicked.connect(self.eve_console.clear)
        ec_lay.addWidget(self.eve_console, stretch=1)

        splitter.addWidget(eve_card)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        outer.addWidget(splitter, stretch=1)
        self._refresh_mode_styles()

    def _set_mode(self, secure: bool):
        if secure and not self._has_key:
            self._add_system_note(
                "🔒 Chưa có khóa BB84 Đèn Xanh! Hãy qua Tab 'Bảng điều khiển & Tạo khóa BB84' để tạo khóa trước."
            )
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
            self.btn_secure.setStyleSheet(
                "background: #059669; color: #FFFFFF; border: none; font-weight: 800;"
            )
            self.btn_plain.setStyleSheet("")
            self.input_edit.setPlaceholderText("🔒 Nhập tin nhắn MẬT (sẽ mã hóa AES-256-GCM bằng khóa BB84)...")
            self.send_btn.setText("Gửi mật 🔒")
        else:
            self.btn_plain.setStyleSheet(
                "background: #D97706; color: #FFFFFF; border: none; font-weight: 800;"
            )
            self.btn_secure.setStyleSheet("")
            self.input_edit.setPlaceholderText("🔓 Nhập tin nhắn THƯỜNG (gửi bản rõ không mã hóa)...")
            self.send_btn.setText("Gửi thường")

    def _on_lan_state(self, state: str, _detail: str):
        connected = state == "connected"
        self.send_btn.setEnabled(connected)
        self.attach_btn.setEnabled(connected and self._has_key)

    def _on_key_state_changed(self, active: bool, n_bits: int, fp: str, reason: str):
        self._has_key = active
        self.attach_btn.setEnabled(active and self.ctrl.is_connected())
        if active:
            self.key_pill.setText(f"🔒 Khóa BB84 #{fp} ({n_bits} bit -> AES-256)")
            self.key_pill.setStyleSheet(
                "background: #DCFCE7; color: #065F46; border: 1px solid #10B981; "
                "border-radius: 7px; padding: 4px 10px; font-size: 11.5px; font-weight: 800;"
            )
            self._secure_mode = True
            self._add_system_note(f"✅ {reason} — Đã tự động chuyển sang chế độ Nhắn tin & Gửi tệp BẢO MẬT BB84!")
        else:
            self._secure_mode = False
            self.key_pill.setText("🔓 Chưa có khóa BB84 (hoặc khóa đã bị hủy)")
            self.key_pill.setStyleSheet(
                "background: #FEE2E2; color: #991B1B; border: 1px solid #F87171; "
                "border-radius: 7px; padding: 4px 10px; font-size: 11.5px; font-weight: 800;"
            )
            if reason:
                self._add_system_note(f"🛑 {reason}")
        self._refresh_mode_styles()

    def _scroll_bottom(self):
        sb = self.scroll.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _insert_widget(self, w: QWidget):
        # Chen truoc stretch cuoi
        idx = max(0, self.feed_lay.count() - 1)
        self.feed_lay.insertWidget(idx, w)
        self._scroll_bottom()

    def _add_system_note(self, text: str):
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet(
            "background: #F1F5F9; color: #475569; border-radius: 8px; "
            "padding: 6px 10px; font-size: 11.5px;"
        )
        self._insert_widget(lbl)

    def _on_chat_message(self, info: dict):
        is_out = info.get("direction") == "out"
        is_sec = info.get("mode") == "secure"
        ok = bool(info.get("ok", True))

        row = QWidget()
        r_lay = QHBoxLayout(row)
        r_lay.setContentsMargins(0, 0, 0, 0)

        bubble = QFrame()
        if is_out:
            bg = "#ECFDF5" if is_sec else "#FFFBEB"
            bd = "#10B981" if is_sec else "#F59E0B"
        else:
            bg = "#EEF2FF" if (is_sec and ok) else ("#FEF2F2" if not ok else "#F8FAFC")
            bd = "#3B82F6" if (is_sec and ok) else ("#EF4444" if not ok else "#CBD5E1")
        bubble.setStyleSheet(f"QFrame {{ background: {bg}; border: 2px solid #080B33; border-radius: 0px; }}")
        b_lay = QVBoxLayout(bubble)
        b_lay.setContentsMargins(10, 7, 10, 7)
        b_lay.setSpacing(3)

        tag = "🔒 BẢO MẬT BB84" if is_sec else "🔓 BẢN RÕ (LỘ NỘI DUNG)"
        head = QLabel(f"{info.get('sender', '')} · {info.get('ts', '')} · {tag}")
        head.setStyleSheet(
            f"font-size: 10.5px; font-weight: 800; color: {'#047857' if is_sec else '#B45309'}; border: none; background: transparent;"
        )
        body = QLabel(str(info.get("text", "")))
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.setStyleSheet("font-size: 13px; color: #0F172A; border: none; background: transparent;")
        b_lay.addWidget(head)
        b_lay.addWidget(body)
        bubble.setMaximumWidth(460)

        if is_out:
            r_lay.addStretch(1)
            r_lay.addWidget(bubble)
        else:
            r_lay.addWidget(bubble)
            r_lay.addStretch(1)
        self._insert_widget(row)

        # Cap nhat khung goc nhin Eve
        prefix = "🔴 [LỘ NỘI DUNG]" if not is_sec else "🟢 [ĐÃ MÃ HÓA · AN TOÀN]"
        self.eve_console.appendPlainText(
            f"[{info.get('ts', '')}] {prefix} ({info.get('sender', '')})\n  {info.get('wire_preview', '')}\n"
        )

    def _on_file_event(self, info: dict):
        kind = info.get("kind")
        if kind == "error":
            self._add_system_note(f"❌ Tệp '{info.get('filename', '')}': {info.get('error', '')}")
            return

        is_out = kind == "sent"
        fname = str(info.get("filename", ""))
        size = int(info.get("size", 0))
        fpath = str(info.get("path", ""))
        sha_ok = bool(info.get("sha_ok", True))

        row = QWidget()
        r_lay = QHBoxLayout(row)
        r_lay.setContentsMargins(0, 0, 0, 0)
        card = QFrame()
        card.setStyleSheet(
            "QFrame { background: #E9FFF5; border: 2px solid #080B33; border-radius: 0px; }"
        )
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(10, 8, 10, 8)
        c_lay.setSpacing(5)

        title = QLabel(
            f"📎 {'Đã gửi tệp mật' if is_out else 'Đã giải mã tệp mật'}: {fname} ({size:,} B)"
        )
        title.setStyleSheet("font-weight: 800; color: #065F46; border: none; background: transparent;")
        c_lay.addWidget(title)

        sub = QLabel(
            f"AES-256-GCM · Khóa #{info.get('key_fp', '')} · SHA-256: {'KHỚP 100%' if sha_ok else 'LỆCH!'}"
        )
        sub.setStyleSheet("font-size: 11px; color: #047857; border: none; background: transparent;")
        c_lay.addWidget(sub)

        if fpath and os.path.isfile(fpath) and is_image_file(fname):
            pix = QPixmap(fpath)
            if not pix.isNull():
                img_lbl = QLabel()
                img_lbl.setStyleSheet("border: none; background: transparent;")
                img_lbl.setPixmap(pix.scaled(220, 150, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                c_lay.addWidget(img_lbl)

        if fpath and os.path.isfile(fpath):
            open_btn = QPushButton("Mở tệp")
            open_btn.setObjectName("SoftBtn")
            open_btn.clicked.connect(lambda _=False, p=fpath: QDesktopServices.openUrl(QUrl.fromLocalFile(p)))
            c_lay.addWidget(open_btn)

        card.setMaximumWidth(420)
        if is_out:
            r_lay.addStretch(1)
            r_lay.addWidget(card)
        else:
            r_lay.addWidget(card)
            r_lay.addStretch(1)
        self._insert_widget(row)

        self.eve_console.appendPlainText(
            f"🟢 [TỆP MÃ HÓA AES-256-GCM] {fname} ({size:,} B)\n"
            f"  Bản mã trên LAN: {info.get('cipher_preview', '')}\n"
            "  -> Eve không có khóa từ tia laser nên không thể mở tệp!\n"
        )

    def _send_current_text(self):
        txt = self.input_edit.text().strip()
        if not txt:
            return
        if self.ctrl.send_chat(txt, secure=self._secure_mode):
            self.input_edit.clear()

    def _choose_and_send_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn tệp gửi bảo mật bằng khóa BB84", "", "Tất cả tệp (*.*);;Ảnh (*.png *.jpg *.jpeg);;PDF (*.pdf);;Văn bản (*.txt)"
        )
        if path:
            self.ctrl.send_secure_file(path)

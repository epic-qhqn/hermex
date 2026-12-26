"""Bo kiem thu tich hop toan dien Hermex Studio v3 (3D OpenGL + SVG + Malus + 2 tram LAN TCP/UDP + GUI 3 tab)."""
import json
import os
import random
import socket
import statistics
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC_DIR = os.path.join(ROOT_DIR, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QCoreApplication, QEvent, QEventLoop, Qt, QTimer
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QApplication, QLabel, QPushButton

from hermex.core.calibration import analyze_environment, compute_quick_calib_2d, decode_bob_2d
from hermex.core.hardware import VirtualBenchConfig
from hermex.core.lan_transport import (
    LanDiscoveryBroadcaster,
    LanDiscoveryListener,
    run_lan_diagnostics,
)
from hermex.core.protocol_session import HermexSessionController
from hermex.core.qkd_engine import (
    ALICE_ANGLE_MAP,
    BOB_ANGLE_MAP,
    calculate_qber_and_L,
    classify_channel,
    decrypt_text_aes_gcm,
    encrypt_text_aes_gcm,
    identify_channel_case,
    sift_keys,
)
from hermex.ui.circuit_viewer import CircuitDiagramsDialog
from hermex.ui.help_coach import StemMiniLabDialog
from hermex.ui.main_window import MainWindow
from hermex.ui.optical_bench_3d import Model3DInspectorDialog


def _pump_until(pred, timeout_s: float = 12.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 40)
        if pred():
            return True
        time.sleep(0.015)
    return pred()


class TestHermexV3(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from unittest import mock
        cls.app = QApplication.instance() or QApplication(sys.argv)
        cls._calib_patch = mock.patch("hermex.core.protocol_session.load_calib_2d", return_value=None)
        cls._calib_patch.start()

    @classmethod
    def tearDownClass(cls):
        cls._calib_patch.stop()

    def test_01_3d_exports_integrity(self):
        app_json = os.path.join(ROOT_DIR, "src", "hermex", "assets", "hermex_model_3d.json")
        web_js = os.path.join(ROOT_DIR, "web", "js", "mo-hinh-data.js")
        web_html = os.path.join(ROOT_DIR, "web", "mo-hinh-3d.html")
        self.assertTrue(os.path.isfile(app_json))
        self.assertTrue(os.path.isfile(web_js))
        self.assertTrue(os.path.isfile(web_html))

        with open(app_json, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(len(data["groups"]), 7)
        self.assertEqual(len(data["parts"]), 32)
        names = {p["ten"] for p in data["parts"]}
        for required in (
            "ref_nhom_2040_500mm",
            "de_laser_de",
            "ngam_kep_laser",
            "tram_alice",
            "tram_bob",
            "br_servo_alice",
            "vong_alice",
            "tram_giua",
            "de_cam_bien",
            "pheu_cam_bien",
            "khay_ldr",
            "khay_hop_alice",
            "chan_sau_1",
        ):
            self.assertIn(required, names)
        for p in data["parts"]:
            self.assertTrue(len(p["v"]) > 16, f"Empty mesh for {p['ten']}")
            self.assertTrue(bool(p["label"]))
            self.assertTrue(bool(p["role"]))

    def test_02_virtual_bench_five_scenarios(self):
        random.seed(2026)
        vcfg = VirtualBenchConfig()
        vcfg.ambient_mode = "classroom"
        i_dark = float(sum(vcfg.compute_adc(laser_on=False) for _ in range(15)) / 15.0)

        samples = {}
        for a_ang, b_ang in ((0, 0), (90, 0), (45, 45), (135, 45)):
            samples[(a_ang, b_ang)] = [float(vcfg.compute_adc(a_ang, b_ang, True)) for _ in range(4)]
        calib = compute_quick_calib_2d(samples, i_dark)
        ana = analyze_environment(i_dark, 14.0, calib)
        self.assertIn(ana["grade"], ("good", "warn"))

        def run_case(item_name: str, n: int = 100):
            vcfg.channel_item = item_name
            a_bits = [random.randint(0, 1) for _ in range(n)]
            a_bases = [random.choice(["+", "x"]) for _ in range(n)]
            b_bases = [random.choice(["+", "x"]) for _ in range(n)]
            b_bits, b_l, b_blk = [], [], []
            for ab, av, bb in zip(a_bases, a_bits, b_bases):
                aa = ALICE_ANGLE_MAP[(ab, av)]
                ba = BOB_ANGLE_MAP[bb]
                adc = vcfg.compute_adc(aa, ba, True)
                bit, nl, blk = decode_bob_2d(adc, ba, i_dark, calib)
                b_bits.append(bit)
                b_l.append(nl)
                b_blk.append(blk)
            a_s, b_s, idx = sift_keys(a_bases, b_bases, a_bits, b_bits)
            bl_s = [b_l[i] for i in idx]
            met = calculate_qber_and_L(a_s, b_s, bl_s, sample_ratio=0.30)
            st, _ = classify_channel(float(met["qber_percent"]), float(met["mean_L_bit0"]), sum(b_blk) / n)
            case = identify_channel_case(st, float(met["qber_percent"]), float(met["mean_L_bit0"]), sum(b_blk) / n, 15.0, 0.78, i_dark, calib)
            return st, case["code"], float(met["qber_percent"]), float(met["mean_L_bit0"])

        st_clean, _, q_clean, l_clean = run_case("clean")
        self.assertEqual(st_clean, "GREEN", f"clean got {st_clean} Q={q_clean} L={l_clean}")

        st_pl, _, q_pl, l_pl = run_case("plastic")
        self.assertEqual(st_pl, "GREEN", f"plastic got {st_pl} Q={q_pl} L={l_pl}")

        st_obs, _, _, l_obs = run_case("obstacle")
        self.assertEqual(st_obs, "YELLOW", f"obstacle got {st_obs} L={l_obs}")

        st_45, _, q_45, _ = run_case("eve_45")
        self.assertEqual(st_45, "RED", f"eve_45 got {st_45} Q={q_45}")

        st_225, code_225, q_225, l_225 = run_case("eve_22.5")
        self.assertEqual(st_225, "RED", f"eve_22.5 got {st_225} Q={q_225} L={l_225}")
        self.assertEqual(code_225, "RED_EVE_22_5", f"Expected blind spot detection, got {code_225}")

    def test_03_text_crypto_roundtrip(self):
        key = [random.randint(0, 1) for _ in range(64)]
        pkg = encrypt_text_aes_gcm("Xin chào Hermex BB84! 🔒", key)
        plain = decrypt_text_aes_gcm(pkg["ciphertext_hex"], pkg["nonce_hex"], key)
        self.assertEqual(plain, "Xin chào Hermex BB84! 🔒")
        # Sai 1 bit khoa phai tu choi giai ma
        bad_key = list(key)
        bad_key[0] = 1 - bad_key[0]
        with self.assertRaises(Exception):
            decrypt_text_aes_gcm(pkg["ciphertext_hex"], pkg["nonce_hex"], bad_key)

    def test_04_two_station_lan_full_e2e(self):
        """Test 2 tram Alice + Bob ket noi TCP that + UDP Discovery + Chat + Calib + BB84 + File + Eve 22.5."""
        port = 5077
        discovered = []
        listener = LanDiscoveryListener()
        listener.peers_updated.connect(lambda ps: discovered.extend(ps))
        listener.start()
        broadcaster = LanDiscoveryBroadcaster(port, hw_mode="virtual", station_name="Alice-Test")
        broadcaster.start()
        try:
            ok_disc = _pump_until(lambda: any(p.get("port") == port for p in discovered), timeout_s=4.0)
            self.assertTrue(ok_disc, "Bob UDP Discovery did not find Alice broadcaster")
        finally:
            broadcaster.stop()
            listener.stop()

        alice = HermexSessionController()
        bob = HermexSessionController()
        alice.set_role("Alice")
        bob.set_role("Bob")
        alice.set_hw_mode("virtual")
        bob.set_hw_mode("virtual")
        alice.key_target_bits = 8

        bob_chats = []
        alice_chats = []
        bob_files = []
        bob.chat_message.connect(bob_chats.append)
        alice.chat_message.connect(alice_chats.append)
        bob.file_event.connect(bob_files.append)
        tx_seen = []
        alice.packet_emitted.connect(lambda d, m, n: tx_seen.append(m) if d.endswith("TX") else None)
        bob.packet_emitted.connect(lambda d, m, n: tx_seen.append(m) if d.endswith("TX") else None)

        try:
            alice.connect_lan("127.0.0.1", port)
            self.assertTrue(_pump_until(lambda: alice.net is not None, timeout_s=2.0))
            bob.connect_lan("127.0.0.1", port)
            self.assertTrue(
                _pump_until(lambda: alice.is_connected() and bob.is_connected() and bool(alice.peer_info), timeout_s=6.0),
                "Alice & Bob did not pair over TCP",
            )

            # 1. Nhan tin thuong (plain)
            self.assertTrue(alice.send_chat("Tin nhan thuong qua LAN", secure=False))
            self.assertTrue(
                _pump_until(lambda: any(m["direction"] == "in" and m["mode"] == "plain" for m in bob_chats), timeout_s=3.0)
            )
            self.assertEqual(bob_chats[-1]["text"], "Tin nhan thuong qua LAN")

            # 2. Hieu chuan 2 tram (khoi phat tu Bob!)
            bob.start_quick_calibration()
            self.assertTrue(_pump_until(lambda: not alice.is_busy() and not bob.is_busy() and alice.calib_2d is not None and bob.calib_2d is not None, timeout_s=10.0))

            # 3. Tao khoa BB84 kenh sach -> GREEN
            alice.sync_virtual_settings("classroom", "clean", broadcast=True)
            bob.sync_virtual_settings("classroom", "clean", broadcast=False)
            alice.start_bb84_session(n_rounds=96, wait_ms=200, n_samples=3, t_q=15.0, t_l=0.78)
            self.assertTrue(
                _pump_until(lambda: bool(alice.session_key_bits) and bool(bob.session_key_bits) and not alice.is_busy() and not bob.is_busy(), timeout_s=14.0),
                "BB84 clean did not produce active key",
            )
            self.assertEqual(alice.session_key_fp, bob.session_key_fp, "Alice & Bob key fingerprints mismatch!")
            self.assertTrue(alice.per_round_dark_diff)
            self.assertEqual(len(bob.bob_dark_adcs), 96, "Per-round ADC_dark count mismatch!")

            # 4. Nhan tin bao mat AES-256-GCM 2 chieu
            self.assertTrue(alice.send_chat("Bi mat luong tu 2026!", secure=True))
            self.assertTrue(
                _pump_until(lambda: any(m["direction"] == "in" and m["mode"] == "secure" and m["ok"] for m in bob_chats), timeout_s=3.0)
            )
            self.assertEqual(bob_chats[-1]["text"], "Bi mat luong tu 2026!")

            self.assertTrue(bob.send_chat("Bob da nhan ro!", secure=True))
            self.assertTrue(
                _pump_until(lambda: any(m["direction"] == "in" and m["mode"] == "secure" and m["ok"] for m in alice_chats), timeout_s=3.0)
            )
            self.assertEqual(alice_chats[-1]["text"], "Bob da nhan ro!")

            # 5. Gui tep ma hoa AES-256-GCM
            with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
                tf.write("Noi dung tep mat duoc bao ve bang khoa BB84!")
                tmp_path = tf.name
            try:
                self.assertTrue(alice.send_secure_file(tmp_path))
                self.assertTrue(_pump_until(lambda: any(ev.get("kind") == "received" for ev in bob_files), timeout_s=4.0))
                self.assertTrue(bob_files[-1]["sha_ok"])
            finally:
                if os.path.isfile(tmp_path):
                    os.remove(tmp_path)
                for ev in bob_files:
                    rp = ev.get("path")
                    if rp and os.path.isfile(rp):
                        os.remove(rp)

            # 6. Chen kinh Eve 22.5 -> phai RED va HUY KHOA ngay
            alice.sync_virtual_settings("classroom", "eve_22.5", broadcast=True)
            bob.sync_virtual_settings("classroom", "eve_22.5", broadcast=False)
            alice.start_bb84_session(n_rounds=64, wait_ms=200, n_samples=3, t_q=15.0, t_l=0.78)
            self.assertTrue(
                _pump_until(lambda: alice.last_channel_status == "RED" and bob.last_channel_status == "RED" and not alice.is_busy() and not bob.is_busy(), timeout_s=14.0),
                f"Expected RED on eve_22.5, got A={alice.last_channel_status} B={bob.last_channel_status}",
            )
            self.assertEqual(alice.session_key_bits, [])
            self.assertEqual(bob.session_key_bits, [])
            self.assertFalse(alice.send_chat("Khong duoc phep gui khi co Eve", secure=True))

            # 7. Khong goi nao di qua mang duoc chua bit/goc bi mat cua Alice
            self.assertTrue(tx_seen)
            for m in tx_seen:
                self.assertNotIn("alice_bits", m)
                self.assertNotIn("alice_angles", m)
                self.assertNotIn("TN5_AUDIT", str(m.get("type", "")))
        finally:
            alice.disconnect_lan()
            bob.disconnect_lan()

    def test_05_lan_diagnostics_and_gui_smoke(self):
        diag = run_lan_diagnostics("Alice", "0.0.0.0", 5099)
        self.assertIn("checks", diag)
        self.assertIn("firewall_ps_command", diag)

        from hermex.ui.circuit_schematics import (
            DIAGRAM_SPECS,
            build_bom_html,
            render_schematic_pixmap,
        )
        self.assertEqual(len(DIAGRAM_SPECS), 4)
        for key, _title, _desc in DIAGRAM_SPECS:
            pm = render_schematic_pixmap(key, scale=0.6)
            self.assertFalse(pm.isNull(), f"Null schematic pixmap: {key}")
            self.assertGreater(pm.width(), 400)
        bom_html = build_bom_html()
        self.assertIn("10Ω", bom_html)
        self.assertIn("MXD1230", bom_html)
        self.assertIn("S8050", bom_html)
        self.assertIn("E - B - C", bom_html)
        self.assertNotIn("47Ω", bom_html)
        self.assertNotIn("2SC1815", bom_html)
        self.assertNotIn("2N2222", bom_html)

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            settings_tmp = tf.name
        try:
            win = MainWindow(initial_role="alice", settings_path=settings_tmp, initial_mode="learn")
            win.show()
            for tab_idx in range(win.tabs.count()):
                win.tabs.setCurrentIndex(tab_idx)
                QCoreApplication.processEvents()
            self.assertEqual(win.tabs.count(), 3)
            self.assertIsNotNone(win.bench_2d)
            self.assertEqual(win.backdrop._bg.upper(), "#B00E37")
            # Alice: Sidebar ben TRAI (index 0)
            self.assertEqual(win.ws_lay.indexOf(win.sidebar_card), 0)

            win.btn_role_bob.click()
            QCoreApplication.processEvents()
            self.assertEqual(win.backdrop._bg.upper(), "#1F2FBF")
            # Bob: Dao nguoc guong Sidebar sang ben PHAI (index 1)
            self.assertEqual(win.ws_lay.indexOf(win.sidebar_card), 1)

            # Kiem tra bo Sprite Pixel Art offline (CC0), 8 file SFX & Anh nhieu tuyet AES
            from hermex.ui.pixel_sprites import list_installed_sprites
            from hermex.ui.aes_visualizer import ciphertext_to_noise_pixmap
            from hermex.core.sound_fx import SFX
            from hermex.core.calibration import apply_servo_trim, update_calib_tuning, get_servo_trim
            from hermex.ui.calibration_wizard import CalibrationWizardDialog

            self.assertGreaterEqual(len(list_installed_sprites()), 20)
            self.assertGreaterEqual(len(SFX.list_sfx()), 8)
            self.assertEqual(apply_servo_trim(45, -5), 40)
            self.assertEqual(apply_servo_trim(0, -10), 0)
            tuned = update_calib_tuning(None, servo_trim_alice=4, servo_trim_bob=-3, t_q=14.0, t_l=0.76, t_block=0.22)
            self.assertEqual(get_servo_trim(tuned, "Alice"), 4)
            self.assertEqual(get_servo_trim(tuned, "Bob"), -3)
            noise_pm = ciphertext_to_noise_pixmap(b"hermex-aes-cipher-bytes", 64, 32)
            self.assertFalse(noise_pm.isNull())

            # Test thu anh mau AES 1 cham & hop thoai Cam bien/Servo 2 tab
            win.chat_panel._demo_sample_image_aes()
            cal_dlg = CalibrationWizardDialog(win.ctrl, win)
            cal_dlg.show()
            QCoreApplication.processEvents()
            cal_dlg.close()

            # Bat/tat Tab Nhat ky qua menu Cai dat
            win.act_logs_tab.setChecked(True)
            win._toggle_logs_tab(True)
            self.assertEqual(win.tabs.count(), 4)
            win._toggle_logs_tab(False)
            self.assertEqual(win.tabs.count(), 3)

            circ_dlg = CircuitDiagramsDialog(win)
            circ_dlg.show()
            QCoreApplication.processEvents()
            circ_dlg.close()

            stem_dlg = StemMiniLabDialog(win._completed_challenges, initial_tab=0, parent=win)
            stem_dlg.show()
            QCoreApplication.processEvents()
            stem_dlg.close()

            insp_dlg = Model3DInspectorDialog(win)
            self.assertEqual(len(insp_dlg.parts), 32)
            insp_dlg.show()
            QCoreApplication.processEvents()
            insp_dlg.close()

            win.close()
        finally:
            if os.path.isfile(settings_tmp):
                os.remove(settings_tmp)

    def test_06_game_campaign_and_solo_demo(self):
        from hermex.core.wifi_hotspot import get_hotspot_status
        hs = get_hotspot_status()
        self.assertIsInstance(hs.ssid, str)

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            settings_tmp = tf.name
        try:
            win = MainWindow(initial_role="alice", settings_path=settings_tmp, initial_mode="learn")
            win.show()
            win.tabs.setCurrentIndex(1)
            QCoreApplication.processEvents()

            pg = win.pixel_game
            # 1. Che do Nguoi gac tia (4 man + 50/50 + bay 22.5)
            pg._select_game_mode("defender")
            pg.start_defender_stage()
            pg.set_bob_basis("+")
            pg._on_photon_hit("x", 45)
            self.assertEqual(pg._bits, 0)
            for _ in range(6):
                pg._on_photon_hit("+", 0)
            self.assertEqual(pg._phase, "stamp")
            pg.submit_defender_stamp("GREEN")
            self.assertEqual(pg._phase, "done")
            self.assertGreater(pg._score, 100)

            pg._stage_idx = 3  # Man 4: Bay 22.5
            pg.start_defender_stage()
            pg._enter_defender_stamp()
            pg.submit_defender_stamp("RED")
            self.assertTrue(pg.arena.eve_busted)

            # 2. Che do Doi vai lam Pixel Eve
            pg._select_game_mode("spy")
            pg.spy_slider.setValue(225)
            pg.run_spy_attempt()
            self.assertTrue(pg.arena.eve_busted)

            # 3. Che do Choi mach ESP32 (H2 Xoay kinh bat vung sang)
            pg._select_game_mode("hw")
            pg._set_hw_sub("h2")
            pg._update_h2_brightness(80.0)  # phai xoay kinh that su thi moi tinh gio giu
            pg._update_h2_brightness(50.0)
            for _ in range(32):
                pg._tick_h2()
            self.assertGreaterEqual(pg._hw_score_h2, 100)

            # 4. Solo 1 may tu ghep LAN noi bo
            win.tabs.setCurrentIndex(0)
            win.start_solo_sandbox()
            self.assertTrue(_pump_until(lambda: win.ctrl.is_connected(), timeout_s=5.0))
            win.close()
        finally:
            if os.path.isfile(settings_tmp):
                os.remove(settings_tmp)

    def test_07_no_long_dashes_and_single_source_truth(self):
        import pathlib
        from hermex.core.esp32_flasher import (
            get_target_source_info,
            inspect_flash_toolchain,
            load_firmware_manifest,
            scan_usb_serial_devices,
        )
        from hermex.ui.firmware_dialog import Esp32FlasherDialog
        from hermex.ui.help_coach import StemMiniLabDialog
        from hermex.ui.quantum_cards import (
            CHANNEL_CURIOSITY_PROMPTS,
            CURIOSITY_QUIZZES,
            CURRICULUM_BRIDGE,
            QUANTUM_CONCEPTS,
            REAL_EXPERIMENTS_SUMMARY,
            QuantumFactCard,
        )

        # 1. Khoa cung 0 dau gach dai (U+2014 / U+2013) trong src/hermex/ va AGENTS.md
        bad_files = []
        for p in list(pathlib.Path(ROOT_DIR, "src", "hermex").rglob("*.py")) + [pathlib.Path(ROOT_DIR, "AGENTS.md")]:
            txt = p.read_text(encoding="utf-8")
            if "\u2014" in txt or "\u2013" in txt:
                bad_files.append(str(p))
        self.assertEqual(bad_files, [], f"Found forbidden long dashes in: {bad_files}")

        # 2. Single Source of Truth cho firmware/
        manifest = load_firmware_manifest()
        self.assertIn("alice", manifest["targets"])
        self.assertIn("bob", manifest["targets"])
        for role in ("alice", "bob"):
            info = get_target_source_info(role)
            self.assertTrue(info["exists"], f"Missing .ino for {role}")
            self.assertEqual(len(info["source_sha256"]), 64)
        scan = scan_usb_serial_devices()
        self.assertIn("ports", scan)
        tc = inspect_flash_toolchain()
        self.assertIn("arduino_cli_ok", tc)

        # 3. Dialog Nap ESP32, Mini-Lab 5 tab & QuantumFactCard 3 tang
        self.assertEqual(len(QUANTUM_CONCEPTS), 10)
        for c in QUANTUM_CONCEPTS:
            self.assertTrue(str(c.get("hook", "")).strip())
            self.assertTrue(str(c.get("plain", "")).strip())
            self.assertTrue(str(c.get("science", "")).strip())
        self.assertEqual(len(CURRICULUM_BRIDGE), 5)
        self.assertEqual(len(CURIOSITY_QUIZZES), 4)
        self.assertEqual(len(CHANNEL_CURIOSITY_PROMPTS), 3)
        self.assertEqual(len(REAL_EXPERIMENTS_SUMMARY["calibration_before_after"]), 3)
        self.assertEqual(len(REAL_EXPERIMENTS_SUMMARY["five_scenarios"]), 5)

        fl = Esp32FlasherDialog("Alice", "")
        fl.show()
        QCoreApplication.processEvents()
        fl.close()

        ml = StemMiniLabDialog({}, initial_tab=2, t_l_pct=78.0)
        from PyQt6.QtWidgets import QTabWidget
        self.assertEqual(ml.findChild(QTabWidget).count(), 5)
        ml.show()
        QCoreApplication.processEvents()
        # Kiem tra 3 tuong tac moi trong Mini-Lab
        ml.sifting_game._toggle(1)
        ml.sifting_game._toggle(3)
        self.assertTrue(ml.sifting_game.check_answers())
        ml.superpos_canvas.shoot(20)
        self.assertEqual(ml.superpos_canvas._passed + ml.superpos_canvas._blocked, 20)
        c1 = ml.aes_scrambler.scramble()
        ml.aes_scrambler.edit.setText("HERMEX doi 1 chu")
        c2 = ml.aes_scrambler.scramble()
        self.assertNotEqual(c1, c2)
        ml.close()

        fc = QuantumFactCard()
        self.assertEqual(fc.explored_count(), 0)
        self.assertIn("Đố bạn:", fc.body_lbl.text())
        fc.btn_flip.click()
        self.assertEqual(fc.explored_count(), 1)
        self.assertEqual(fc.btn_flip.text(), "Tìm hiểu sâu")
        fc._step(1)
        self.assertTrue(fc.count_lbl.text().startswith(f"2/{len(QUANTUM_CONCEPTS)}"))

    def test_08_real_adaptive_calib_and_multi_aspect_ui(self):
        from hermex.core.calibration import compute_adaptive_thresholds, measure_virtual_calib_2d

        # 1. Hieu chuan that tren 3 moi truong ao -> nguong thich nghi thay doi hop ly + 5 kich ban dat 100%
        vcfg = VirtualBenchConfig()
        results_by_amb = {}
        for amb in ("dark", "classroom", "hall"):
            vcfg.ambient_mode = amb
            cal, i_dark, dark_sd = measure_virtual_calib_2d(vcfg)
            ad = compute_adaptive_thresholds(i_dark, dark_sd, cal)
            results_by_amb[amb] = ad
            self.assertGreaterEqual(ad["t_q"], 10.0)
            self.assertLessEqual(ad["t_q"], 20.0)
            self.assertGreaterEqual(ad["t_l"], 0.75)
            self.assertLessEqual(ad["t_l"], 0.82)

            # Kiem tra du 5 kich ban sau hieu chuan that
            for item, exp_status in (
                ("clean", "GREEN"),
                ("plastic", "GREEN"),
                ("obstacle", "YELLOW"),
                ("eve_22.5", "RED"),
                ("eve_45", "RED"),
            ):
                vcfg.channel_item = item
                a_bits, a_bases, b_bases, b_bits, b_l, b_blk = [], [], [], [], [], []
                for idx in range(72):
                    ab = "+" if idx % 2 == 0 else "x"
                    bb = ab
                    bit = (idx // 2) % 2
                    a_ang = (0 if bit == 0 else 90) if ab == "+" else (45 if bit == 0 else 135)
                    b_ang = 0 if bb == "+" else 45
                    adc = vcfg.compute_adc(alice_angle=a_ang, bob_angle=b_ang, laser_on=True)
                    dec_bit, nl, blk = decode_bob_2d(adc, b_ang, i_dark, cal, t_block_override=float(ad["t_block"]))
                    a_bits.append(bit)
                    a_bases.append(ab)
                    b_bases.append(bb)
                    b_bits.append(dec_bit)
                    b_l.append(nl)
                    b_blk.append(blk)
                met = calculate_qber_and_L(a_bits, b_bits, b_l, sample_ratio=0.50)
                qber = float(met["qber_percent"])
                mean_l = float(met["mean_L_bit0"])
                blk_r = sum(b_blk) / len(b_blk)
                st, _ = classify_channel(
                    qber, mean_l, blk_r,
                    t_q=float(ad["t_q"]), t_l=float(ad["t_l"]), t_block_l=float(ad["t_block"]),
                )
                self.assertEqual(st, exp_status, f"Amb={amb} item={item}: got {st} (Q={qber:.1f} L={mean_l:.2f})")

        self.assertLess(results_by_amb["dark"]["t_q"], results_by_amb["hall"]["t_q"])

        # 2. Mo app moi -> KHONG hien san so cung 15%/78%, chay hieu chuan that -> mo khoa + test 4 ty le man hinh
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            settings_tmp = tf.name
        try:
            win = MainWindow(initial_role="alice", settings_path=settings_tmp, initial_mode="learn")
            win.show()
            QCoreApplication.processEvents()
            self.assertFalse(win.ctrl.env_calibrated)
            self.assertNotIn("15%", win.sensor_summary_lbl.text())
            self.assertNotIn("78%", win.kpi_l_sub.text())

            win.btn_auto_calib.click()
            self.assertTrue(_pump_until(lambda: win.ctrl.env_calibrated and not win.ctrl.is_busy(), timeout_s=5.0))
            self.assertIn("Lỗi <=", win.sensor_summary_lbl.text())

            for w_sz, h_sz in ((1024, 768), (1280, 720), (1366, 768), (1920, 1080)):
                win.resize(w_sz, h_sz)
                for tab_i in range(win.tabs.count()):
                    win.tabs.setCurrentIndex(tab_i)
                    QCoreApplication.processEvents()
                    self.assertGreater(win.tabs.width(), 500)
                    self.assertGreater(win.sidebar_card.width(), 200)
            win.close()
        finally:
            if os.path.isfile(settings_tmp):
                os.remove(settings_tmp)

    def test_09_ux_tour_net_compensation_and_batching(self):
        from PyQt6.QtCore import QPointF

        # 1. C2: Kiem tra bu tru do tre mang (auto / far / off)
        c = HermexSessionController()
        c.set_role("Alice")
        c.set_hw_mode("virtual")
        c.rtt_ms = 120.0
        c.jitter_ms = 30.0
        c.set_net_config(mode="auto")
        self.assertGreater(c.compute_effective_net_margin_ms(), 150)
        c.set_net_config(mode="far", extra_margin_ms=200)
        self.assertGreaterEqual(c.compute_effective_net_margin_ms(), 240)
        c.set_net_config(mode="off")
        self.assertEqual(c.compute_effective_net_margin_ms(), 0)

        # 2. C3: Real mode TUYET DOI KHONG duoc phep batching (bao mat BB84)
        c.peer_info = {"hw_mode": "virtual"}
        c.set_hw_mode("real")
        c.set_net_config(virtual_batch_enabled=True)
        self.assertFalse(c.can_use_virtual_batch())

        # 3. C3: Batching 2 tram Virtual giam manh so goi TCP + khop khoa 100% + du mau ADC
        port = 5089
        alice = HermexSessionController()
        bob = HermexSessionController()
        alice.set_role("Alice")
        bob.set_role("Bob")
        alice.set_hw_mode("virtual")
        bob.set_hw_mode("virtual")
        alice.key_target_bits = 8
        alice.set_net_config(mode="auto", virtual_batch_enabled=True)
        bob.set_net_config(mode="auto", virtual_batch_enabled=True)
        adc_pairs = []
        bob.adc_round_sample.connect(lambda al, ad: adc_pairs.append((al, ad)))
        try:
            alice.connect_lan("127.0.0.1", port)
            self.assertTrue(_pump_until(lambda: alice.net is not None, timeout_s=2.0))
            bob.connect_lan("127.0.0.1", port)
            self.assertTrue(_pump_until(lambda: alice.is_connected() and bob.is_connected() and bool(alice.peer_info), timeout_s=6.0))
            self.assertTrue(alice.can_use_virtual_batch())

            alice.sync_virtual_settings("classroom", "clean", broadcast=True)
            bob.sync_virtual_settings("classroom", "clean", broadcast=False)
            alice.start_bb84_session(n_rounds=96, wait_ms=200, n_samples=3, t_q=15.0, t_l=0.78)
            self.assertTrue(
                _pump_until(lambda: bool(alice.session_key_bits) and bool(bob.session_key_bits) and not alice.is_busy() and not bob.is_busy(), timeout_s=10.0),
                "Virtual batch BB84 did not complete",
            )
            self.assertEqual(alice.session_key_fp, bob.session_key_fp)
            self.assertLessEqual(alice.last_batch_tx_count, 12, f"Expected batched TX <= 12, got {alice.last_batch_tx_count}")
            self.assertEqual(len(bob.bob_dark_adcs), 96)
            self.assertEqual(len(adc_pairs), 96)
        finally:
            alice.disconnect_lan()
            bob.disconnect_lan()

        # 4. A3 + B3 + D4: SpotlightTourOverlay, bench_2d D4 APIs & CalibrationWizard net UI
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            settings_tmp = tf.name
        try:
            win = MainWindow(initial_role="alice", settings_path=settings_tmp, initial_mode="learn")
            win.resize(1280, 720)
            win.show()
            QCoreApplication.processEvents()

            # A3: Tour 4 buoc
            win.start_tour()
            QCoreApplication.processEvents()
            self.assertIsNotNone(win._tour)
            self.assertTrue(win._tour.isVisible())
            win._tour._go_next()
            win._tour._go_next()
            win._tour._go_next()
            win._tour._go_next()
            self.assertFalse(win._tour.isVisible())
            self.assertTrue(win._tour_seen)

            # D4: bench_2d parts hit-test, ADC mini, LAN packet FX, calib banner
            win.bench_2d.set_angle("Alice", 0)
            win.bench_2d.set_angle("Bob", 45)
            win.bench_2d.push_adc_pair(950, 2960)
            win.bench_2d.push_lan_packet("SIFT")
            win.bench_2d.set_calib_banner("Hiệu chuẩn 2/5: 0°/0° -> 950 ADC", 0.4)
            win.bench_2d.repaint()
            for part_name in ("laser", "alice", "slot", "bob", "ldr"):
                self.assertIn(part_name, win.bench_2d._part_rects)
                ctr = win.bench_2d._part_rects[part_name].center()
                self.assertEqual(win.bench_2d._hit_part(QPointF(ctr.x(), ctr.y())), part_name)

            # B3: Hieu chuan lan 1 -> lan 2 phai co chuoi 'Truoc -> Nay'
            win.btn_auto_calib.click()
            self.assertTrue(_pump_until(lambda: win.ctrl.env_calibrated and not win.ctrl.is_busy(), timeout_s=6.0))
            self.assertIn("Mới chốt:", str(win.ctrl.env_calib_info.get("comparison", "")))
            from hermex.ui.click_guard import reset_guards
            reset_guards()
            win.btn_auto_calib.click()
            self.assertTrue(_pump_until(lambda: not win.ctrl.is_busy(), timeout_s=6.0))
            self.assertIn("Trước:", str(win.ctrl.env_calib_info.get("comparison", "")))

            win.close()
        finally:
            if os.path.isfile(settings_tmp):
                os.remove(settings_tmp)

    def test_10_malformed_packets_never_crash(self):
        for role in ("Alice", "Bob"):
            ctrl = HermexSessionController()
            ctrl.set_role(role)
            ctrl.set_hw_mode("virtual")
            bad = [
                {}, {"type": 5}, {"type": "PARITY_NEXT"}, {"type": "PARITY_DONE"},
                {"type": "BASES"}, {"type": "SAMPLE_BITS", "bits": "x"}, {"type": "CALIB_SYNC", "calib_2d": 7},
                {"type": "ROUND_READY"}, {"type": "FILE_DATA"}, {"type": "CHAT"}, {"type": "HELLO", "role": None},
                {"type": "TN5_AUDIT_REQ"}, {"type": "TN5_AUDIT_DATA"}, {"type": "???"}, [], "text", None,
            ]
            for msg in bad:
                ctrl._on_message_received(msg, 10)
        import pathlib
        src = pathlib.Path(ROOT_DIR, "src", "hermex", "core", "protocol_session.py").read_text(encoding="utf-8")
        self.assertNotIn("TN5_AUDIT", src)

    def test_11_pin_hmac_channel(self):
        from hermex.core.lan_transport import generate_pin

        pin = generate_pin()
        self.assertEqual(len(pin), 6)
        self.assertTrue(pin.isdigit())

        # PIN dung: 2 may ghep doi va tin nhan di qua binh thuong
        port = 5083
        alice, bob = HermexSessionController(), HermexSessionController()
        alice.set_role("Alice")
        bob.set_role("Bob")
        alice.set_hw_mode("virtual")
        bob.set_hw_mode("virtual")
        got = []
        bob.chat_message.connect(got.append)
        try:
            alice.connect_lan("127.0.0.1", port, pin)
            self.assertTrue(_pump_until(lambda: alice.net is not None, timeout_s=2.0))
            bob.connect_lan("127.0.0.1", port, pin)
            self.assertTrue(_pump_until(lambda: alice.is_connected() and bob.is_connected() and bool(alice.peer_info), timeout_s=6.0))
            self.assertTrue(alice.send_chat("PIN dung", secure=False))
            self.assertTrue(_pump_until(lambda: any(m.get("text") == "PIN dung" for m in got), timeout_s=3.0))
        finally:
            alice.disconnect_lan()
            bob.disconnect_lan()

        # PIN sai: khong lo thong tin, bao loi ro rang
        port = 5084
        alice, bob = HermexSessionController(), HermexSessionController()
        alice.set_role("Alice")
        bob.set_role("Bob")
        alice.set_hw_mode("virtual")
        bob.set_hw_mode("virtual")
        errs, got = [], []
        bob.error_emitted.connect(errs.append)
        alice.error_emitted.connect(errs.append)
        bob.chat_message.connect(got.append)
        try:
            alice.connect_lan("127.0.0.1", port, "123456")
            self.assertTrue(_pump_until(lambda: alice.net is not None, timeout_s=2.0))
            bob.connect_lan("127.0.0.1", port, "654321")
            self.assertTrue(_pump_until(lambda: any("PIN" in e for e in errs), timeout_s=12.0), "Expected wrong PIN error")
            self.assertEqual(got, [])
            self.assertEqual(alice.peer_info, {})
        finally:
            alice.disconnect_lan()
            bob.disconnect_lan()
    def test_12_privacy_amplification_and_key_pool(self):
        from hermex.core.qkd_engine import key_confirm_tag, privacy_amplify, secure_key_length

        # Tru bit lo qua Parity, uoc luong Eve tu QBER va bien an toan
        self.assertEqual(secure_key_length(90, 24, 0.0), 90 - 24 - 2 - 8)
        self.assertGreater(secure_key_length(90, 24, 0.0), secure_key_length(90, 24, 12.0))
        self.assertEqual(secure_key_length(20, 30, 0.0), 0)

        rng = random.Random(7)
        bits = [rng.randint(0, 1) for _ in range(90)]
        seed = "00112233445566778899aabbccddeeff"
        out = privacy_amplify(bits, 50, seed)
        self.assertEqual(len(out), 50)
        self.assertEqual(out, privacy_amplify(bits, 50, seed))
        self.assertNotEqual(out, privacy_amplify(bits, 50, "ff" * 16))
        flipped = list(bits)
        flipped[3] ^= 1
        self.assertNotEqual(out, privacy_amplify(flipped, 50, seed))
        self.assertEqual(key_confirm_tag(out, seed), key_confirm_tag(list(out), seed))
        self.assertNotEqual(key_confirm_tag(out, seed), key_confirm_tag(out[:-1] + [1 - out[-1]], seed))

        # Hai tram gom du khoa qua nhieu luot roi moi mo khoa, khoa 2 ben giong nhau
        port = 5085
        alice, bob = HermexSessionController(), HermexSessionController()
        alice.set_role("Alice")
        bob.set_role("Bob")
        alice.set_hw_mode("virtual")
        bob.set_hw_mode("virtual")
        alice.key_target_bits = 40
        pools = []
        alice.key_pool_changed.connect(lambda have, tgt: pools.append(have))
        try:
            alice.connect_lan("127.0.0.1", port)
            self.assertTrue(_pump_until(lambda: alice.net is not None, timeout_s=2.0))
            bob.connect_lan("127.0.0.1", port)
            self.assertTrue(_pump_until(lambda: alice.is_connected() and bob.is_connected() and bool(alice.peer_info), timeout_s=6.0))
            alice.sync_virtual_settings("classroom", "clean", broadcast=True)
            bob.sync_virtual_settings("classroom", "clean", broadcast=False)
            alice.start_bb84_session(n_rounds=96, wait_ms=200, n_samples=3, t_q=15.0, t_l=0.78)
            self.assertTrue(
                _pump_until(lambda: bool(alice.session_key_bits) and bool(bob.session_key_bits) and not alice.is_busy() and not bob.is_busy(), timeout_s=40.0),
                "Key pool did not fill",
            )
            self.assertGreaterEqual(len(alice.session_key_bits), 40)
            self.assertEqual(alice.session_key_bits, bob.session_key_bits)
            self.assertEqual(alice.session_key_fp, bob.session_key_fp)
            self.assertTrue(pools and max(pools) >= 40)
        finally:
            alice.disconnect_lan()
            bob.disconnect_lan()

    def test_13_eve_angle_estimation(self):
        import math
        from hermex.core.qkd_engine import estimate_eve_angle

        # Kiem tra o 0, 22.5, 45 deg voi nhieu nho
        rng = random.Random(42)
        errors = []
        for true_deg in (0.0, 22.5, 45.0):
            lp_true = math.cos(math.radians(true_deg)) ** 4
            lx_true = math.cos(math.radians(45.0 - true_deg)) ** 4
            lp = [max(0.0, lp_true + rng.uniform(-0.02, 0.02)) for _ in range(12)]
            lx = [max(0.0, lx_true + rng.uniform(-0.02, 0.02)) for _ in range(12)]
            res = estimate_eve_angle(lp, lx)
            self.assertTrue(res["ok"], f"Expected ok for {true_deg} deg, got {res}")
            errors.append(abs(float(res["angle_deg"]) - true_deg))
        self.assertLessEqual(max(errors), 6.0, f"Angle estimation errors too large: {errors}")

        # Mau qua it -> bao chua du du lieu
        self.assertFalse(estimate_eve_angle([0.7], [0.7])["ok"])

    def test_14_student_friendly_ux(self):
        """The kien thuc co cau noi don gian, bam lap khong tao nhieu phien, ten nut ngan, goi y thu tiep."""
        from PyQt6.QtWidgets import QPushButton

        from hermex.ui.click_guard import reset_guards
        from hermex.ui.quantum_cards import QUANTUM_CONCEPTS, TRY_TARGETS

        # 1. Moi the kien thuc co hook, plain, science va tinh huong de thu (khong dung gach dai)
        for c in QUANTUM_CONCEPTS:
            for key in ("hook", "plain", "science"):
                self.assertTrue(str(c.get(key, "")).strip(), f"{c['id']} thieu {key}")
                self.assertNotIn("\u2014", str(c[key]))
                self.assertNotIn("\u2013", str(c[key]))
            self.assertTrue(TRY_TARGETS.get(str(c["id"])), f"{c['id']} thieu tinh huong Thu")
        ids = [str(c["id"]) for c in QUANTUM_CONCEPTS]
        self.assertEqual(ids[:2], ["basics", "polarizer"], "2 the nen tang phai nam dau tien")

        fd, settings_tmp = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        try:
            reset_guards()
            win = MainWindow(initial_role="alice", settings_path=settings_tmp)
            win.resize(1280, 720)
            win.show()
            _pump_until(lambda: False, timeout_s=0.4)

            # 2. Ten nut ngan gon (cau nhan nhanh trong o chat la noi dung tin nhan nen khong tinh)
            quick_phrases = {"Xin chào từ trạm lượng tử!", "Mật khẩu Lab: 2026", "BB84 chống nghe lén!"}
            for b in win.findChildren(QPushButton):
                txt = b.text().replace("&&", "&")
                if txt in quick_phrases:
                    continue
                self.assertLessEqual(len(txt), 18, f"Ten nut qua dai: {txt!r}")

            # 3. Nut Thu tren the kien thuc chon san tinh huong tuong ung
            win.fact_card._idx = ids.index("malus_225")  # the Malus va diem mu 22,5 do
            win.fact_card._render()
            win.fact_card.btn_try.click()
            self.assertEqual(win._current_item, "eve_22.5")

            # 4. Bam Tao khoa lien tuc chi chay 1 phien, khong dung lai nhieu cap may thu
            win._select_scenario("clean")
            starts = {"n": 0, "solo": 0}
            orig_start = win.ctrl.start_bb84_session
            orig_solo = win.start_solo_sandbox

            def _count_start(*a, **k):
                if not k.get("_auto"):  # luot tu gom them khoa khong tinh la nguoi dung bam
                    starts["n"] += 1
                return orig_start(*a, **k)

            def _count_solo(*a, **k):
                starts["solo"] += 1
                return orig_solo(*a, **k)

            win.ctrl.start_bb84_session = _count_start
            win.start_solo_sandbox = _count_solo
            for _ in range(10):
                win.btn_start_bb84.click()
                _pump_until(lambda: False, timeout_s=0.01)
            self.assertTrue(_pump_until(lambda: win.ctrl.last_channel_status == "GREEN" and not win.ctrl.is_busy(), timeout_s=15.0))
            self.assertEqual(starts["n"], 1)
            self.assertEqual(starts["solo"], 1)

            # 5. Sau ket qua co goi y thu tinh huong tiep theo
            self.assertIn("Đã thử 1/4", win.result_title.text())
            self.assertIn("thử tiếp", win.result_title.text())

            # 6. Nut '?' tren thanh tren cung mo huong dan dung theo tung tab (Tao khoa / Choi game / Nhan tin)
            for tab_idx in (0, 1, 2):
                win.tabs.setCurrentIndex(tab_idx)
                win.btn_help_tour.click()
                QCoreApplication.processEvents()
                self.assertIsNotNone(win._tour)
                self.assertTrue(win._tour.isVisible())
                win._tour.btn_skip.click()

            # 7. Hop thoai Chinh cam bien & Cai mach ESP32 deu co nut Huong dan & ten nut gon
            from hermex.ui.calibration_wizard import CalibrationWizardDialog
            from hermex.ui.firmware_dialog import Esp32FlasherDialog

            for dlg in (CalibrationWizardDialog(win.ctrl, win), Esp32FlasherDialog("Alice", "", win)):
                dlg.show()
                QCoreApplication.processEvents()
                self.assertTrue(hasattr(dlg, "btn_help"))
                for b in dlg.findChildren(QPushButton):
                    txt = b.text().replace("&&", "&")
                    self.assertLessEqual(len(txt), 22, f"Ten nut trong dialog qua dai: {txt!r}")
                dlg.btn_help.click()
                QCoreApplication.processEvents()
                self.assertIsNotNone(dlg._tour)
                self.assertTrue(dlg._tour.isVisible())
                dlg._tour.btn_skip.click()
                dlg.close()

            # 8. Cau chuyen nhap mon 4 chuong tuong tac (StoryIntroDialog) + kinh Eve 22.5 vs 45 + game mach that H1/H2
            from hermex.ui.help_coach import StoryIntroDialog
            from hermex.ui.quantum_cards import STORY_CHAPTERS

            self.assertEqual(len(STORY_CHAPTERS), 4)
            for ch in STORY_CHAPTERS:
                for key in ("title", "body", "takeaway", "accent"):
                    self.assertTrue(str(ch.get(key, "")).strip())
                    self.assertNotIn("\u2014", str(ch[key]))
                    self.assertNotIn("\u2013", str(ch[key]))
            sdlg = StoryIntroDialog(win)
            sdlg.show()
            sdlg._go(0)
            sdlg.btn_ch1_send.click()
            sdlg._go(1)
            sdlg.btn_ch2_peek.click()
            self.assertTrue(sdlg.stage_ch2._eve_peek)
            sdlg._go(2)
            sdlg.btn_ch3_cross.click()
            self.assertEqual(sdlg.stage_ch3._bob_deg, 45)
            sdlg.btn_ch3_plus.click()
            self.assertEqual(sdlg.stage_ch3._bob_deg, 0)
            sdlg._go(3)
            sdlg.stage_ch4._pick(1)
            self.assertEqual(sdlg.selected_start_tab, 1)
            for b in sdlg.findChildren(QPushButton):
                txt = b.text().replace("&&", "&")
                if "\n" not in txt:
                    self.assertLessEqual(len(txt), 18, f"Nut Story qua dai: {txt!r}")
            sdlg.close()

            # Sa ban 2D ve duoc ca eve_22.5 va eve_45 khong loi
            for item in ("eve_22.5", "eve_45"):
                win.bench_2d.set_channel_item(item)
                win.bench_2d.grab()

            # Game mach that H1: Den Xanh hien nut xac nhan va cong diem dung cho Eve
            win.tabs.setCurrentIndex(1)
            win.pixel_game._select_game_mode("hw")
            win.pixel_game._set_hw_sub("h1")
            win.pixel_game._hw_h1_awaiting = True
            win.pixel_game._on_real_channel_result({"status": "GREEN", "qber": 2.0, "mean_l": 0.94})
            self.assertFalse(win.pixel_game._h1_confirm_box.isHidden())
            win.pixel_game.btn_h1_eve_won.click()
            self.assertEqual(win.pixel_game._hw_eve_pts, 1)
            self.assertTrue(win.pixel_game._h1_confirm_box.isHidden())

            # Game mach that H2: quy doi theo moc calib_2d thuc te + stop_hardware_monitors an toan
            win.ctrl.i_dark_session = 3000.0
            win.ctrl.calib_2d = {"by_basis": {"+": {"bright": 1000.0}, "x": {"bright": 1000.0}}}
            win.pixel_game._on_h2_adc_sample(2000)
            self.assertAlmostEqual(win.pixel_game.arena.hw_bright_pct, 50.0, places=1)
            win.pixel_game.stop_hardware_monitors()

            win.close()
        finally:
            if os.path.isfile(settings_tmp):
                os.remove(settings_tmp)

    def test_15_firmware_v2_optimization_and_safety(self):
        import json
        import pathlib
        import py_compile
        import re
        from hermex.ui.firmware_dialog import Esp32FlasherDialog

        def strip_comments(src: str) -> str:
            src = re.sub(r"/\*.*?\*/", "", src, flags=re.DOTALL)
            src = re.sub(r"//.*", "", src)
            return src

        manifest_path = pathlib.Path(ROOT_DIR, "firmware", "firmware_manifest.json")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest.get("firmware_version"), "2.1.0")
        self.assertEqual(manifest.get("version_cmd"), "VER\n")
        self.assertEqual(manifest.get("selftest_cmd"), "TEST\n")

        alice_src = pathlib.Path(ROOT_DIR, "firmware", "hermex_alice_esp32c3", "hermex_alice_esp32c3.ino").read_text(encoding="utf-8")
        bob_src = pathlib.Path(ROOT_DIR, "firmware", "hermex_bob_esp32c3", "hermex_bob_esp32c3.ino").read_text(encoding="utf-8")

        for name, raw in (("alice", alice_src), ("bob", bob_src)):
            self.assertNotIn("\u2014", raw, f"Long dash in {name}")
            self.assertNotIn("\u2013", raw, f"En dash in {name}")
            code = strip_comments(raw)
            self.assertIsNone(re.search(r"\bString\b", code), f"Heap String forbidden in {name} firmware")
            for sym in (
                "esp_task_wdt",
                "esp_reset_reason",
                "F_RX_OVF",
                "VER",
                "STAT",
                "STOP",
                "DETACH",
                "TEST",
                "BL:",
                "SERVO_LARGE_DEG",
                "SERVO_STEP_DELAY_MS = 20",
                "BOOT_SETTLE_MS",
            ):
                self.assertIn(sym, code, f"Missing {sym} in {name} firmware")
            self.assertNotIn("SERVO_CHUNK_PAUSE_MS", code, f"Mid-move pause breaks gear momentum in {name}")
            self.assertIn("digitalWrite(SERVO_PIN, LOW)", code, f"Missing anti-backpower LOW in {name}")
        self.assertNotIn("{0, 64, 128, 255", alice_src, "Self-test must not blast high PWM into LDR")

        self.assertIn("LASER_PWM_FREQ = 500;", alice_src)
        self.assertIn("WD:", alice_src)
        self.assertIn("ADC_11db", bob_src)
        self.assertIn("RS", bob_src)

        bench_py = pathlib.Path(ROOT_DIR, "scripts", "test_board_bench.py")
        self.assertTrue(bench_py.is_file())
        bench_txt = bench_py.read_text(encoding="utf-8")
        self.assertNotIn("\u2014", bench_txt)
        self.assertNotIn("\u2013", bench_txt)
        py_compile.compile(str(bench_py), doraise=True)

        dlg = Esp32FlasherDialog("Alice", "")
        self.assertTrue(hasattr(dlg, "btn_selftest"))
        dlg.show()
        QCoreApplication.processEvents()
        dlg.close()

        # Kiem tra chuan hoa R1 10 Ohm + MXD1230 + pinout ESP32-C3 Super Mini dung datasheet
        from hermex.ui.circuit_schematics import ESP32C3_LEFT_PINS, ESP32C3_RIGHT_PINS
        self.assertEqual(
            [p[0] for p in ESP32C3_LEFT_PINS],
            ["GPIO5", "GPIO6", "GPIO7", "GPIO8", "GPIO9", "GPIO10", "GPIO20", "GPIO21"],
        )
        self.assertEqual(
            [p[0] for p in ESP32C3_RIGHT_PINS],
            ["5V", "GND", "3V3", "GPIO4", "GPIO3", "GPIO2", "GPIO1", "GPIO0"],
        )
        for rel in (
            "AGENTS.md",
            "firmware/hermex_alice_esp32c3/hermex_alice_esp32c3.ino",
            "src/hermex/core/hardware.py",
            "src/hermex/core/protocol_session.py",
            "src/hermex/ui/circuit_schematics.py",
            "src/hermex/ui/circuit_viewer.py",
            "src/hermex/ui/optical_bench_2d.py",
            "scripts/test_board_bench.py",
        ):
            txt = pathlib.Path(ROOT_DIR, rel).read_text(encoding="utf-8")
            self.assertNotIn("R1 47", txt, f"Old R1 47 found in {rel}")
            self.assertNotIn("47Ω", txt, f"Old 47Ω found in {rel}")
            self.assertNotIn("47 Ohm", txt, f"Old 47 Ohm found in {rel}")
            self.assertNotIn("2SC1815", txt, f"Old 2SC1815 found in {rel}")
            self.assertNotIn("C1815", txt, f"Old C1815 found in {rel}")
            self.assertNotIn("2N2222", txt, f"Old 2N2222 found in {rel}")
        agents_txt = pathlib.Path(ROOT_DIR, "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("10Ω", agents_txt)
        self.assertIn("MXD1230", agents_txt)
        self.assertIn("S8050", agents_txt)
        self.assertFalse(pathlib.Path(ROOT_DIR, "src", "hermex", "assets", "diagrams").exists())

    def test_16_teardown_3d_module_and_low_end_perf(self):
        import base64
        import json
        import pathlib
        import numpy as np
        from hermex.ui.teardown import (
            AutoTourDirector,
            PerfTierGuard,
            SmoothCameraRig,
            StagedExplodeSolver,
            load_model_package,
        )
        from hermex.ui.teardown.callout_overlay import project_3d_to_2d

        # 0. Khong co dau gach dai trong cac file teardown moi
        new_files = [
            "src/hermex/assets/hermex_teardown_config.json",
            "src/hermex/ui/teardown/__init__.py",
            "src/hermex/ui/teardown/model_registry.py",
            "src/hermex/ui/teardown/teardown_engine.py",
            "src/hermex/ui/teardown/callout_overlay.py",
            "src/hermex/ui/teardown/teardown_controls.py",
            "src/hermex/ui/optical_bench_3d.py",
        ]
        for rel in new_files:
            txt = pathlib.Path(ROOT_DIR, rel).read_text(encoding="utf-8")
            self.assertNotIn("\u2014", txt, f"Em dash found in {rel}")
            self.assertNotIn("\u2013", txt, f"En dash found in {rel}")

        # 1. StagedExplodeSolver: tang ngoai (1) tach truoc tang loi (4)
        solver = StagedExplodeSolver(num_layers=4, overlap=0.35)
        f1 = solver.factor_for(0.35, layer=1)
        f4 = solver.factor_for(0.35, layer=4)
        self.assertGreater(f1, f4)
        self.assertEqual(solver.factor_for(0.0, layer=1), 0.0)
        self.assertEqual(solver.factor_for(1.0, layer=4), 1.0)
        # Co lap cum: part ngoai cum phai dung yen
        self.assertEqual(solver.factor_for(0.8, layer=1, part_group="mach", isolate_group="laser"), 0.0)
        self.assertGreater(solver.factor_for(0.8, layer=1, part_group="laser", isolate_group="laser"), 0.5)

        # 2. SmoothCameraRig: hoi tu muot & user_override huy glide ngay
        rig = SmoothCameraRig(yaw=0.0, pitch=0.2, zoom=1.0, pan=[0.0, 0.0, 0.0])
        rig.set_target(yaw=0.8, pitch=0.5, zoom=2.0, pan=[100.0, 0.0, 50.0])
        self.assertTrue(rig.gliding)
        for _ in range(40):
            rig.step(0.025)
        self.assertAlmostEqual(rig.yaw, 0.8, places=2)
        self.assertAlmostEqual(rig.zoom, 2.0, places=2)
        rig.set_target(yaw=1.5, pitch=0.5, zoom=2.5, pan=[0.0, 0.0, 0.0])
        rig.user_override(yaw=0.1, pitch=0.2, zoom=1.1, pan=[5.0, 5.0, 5.0])
        self.assertFalse(rig.gliding)
        self.assertAlmostEqual(rig.yaw, 0.1, places=4)

        # 3. AutoTourDirector: chay buoc + nha quyen ngay khi nguoi dung cham
        pkg = load_model_package()
        self.assertGreaterEqual(len(pkg.config.tour_steps), 4)
        tour = AutoTourDirector(pkg.config.tour_steps, loop=True)
        tour.start()
        fr0 = tour.advance(0.1)
        self.assertIsNotNone(fr0)
        self.assertTrue(fr0.step_entered)
        fr1 = tour.advance(4.0)
        self.assertIsNotNone(fr1)
        self.assertTrue(tour.take_over())
        self.assertFalse(tour.active)
        self.assertIsNone(tour.advance(0.1))

        # 4. PerfTierGuard: gia lap may yeu (frame 60 ms) -> tu ha tu 0 -> 1 -> 2
        guard = PerfTierGuard(initial_tier=0, slow_threshold_s=0.042, window_frames=6)
        self.assertEqual(guard.interval_ms, 16)
        downgraded = None
        for _ in range(6):
            downgraded = guard.record_dt(0.06)
        self.assertEqual(downgraded, 1)
        self.assertEqual(guard.interval_ms, 33)
        for _ in range(6):
            downgraded = guard.record_dt(0.06)
        self.assertEqual(downgraded, 2)
        self.assertTrue(guard.simplify_effects)

        # 5. Chieu 3D-to-2D co ban
        ident = np.eye(4, dtype=np.float32)
        p_center = project_3d_to_2d((0.0, 0.0, 0.0), ident, 800.0, 600.0)
        self.assertIsNotNone(p_center)
        self.assertAlmostEqual(p_center[0], 400.0, places=1)
        self.assertAlmostEqual(p_center[1], 300.0, places=1)
        self.assertIsNone(project_3d_to_2d((0.0, 0.0, 5.0), ident, 800.0, 600.0))

        # 6. Doi model 3D moi (mock JSON khong khop config cu) -> van nap & mo dialog muot
        tri = np.array([0, 0, 0, 500, 0, 0, 0, 500, 0], dtype="<i2")
        tri_b64 = base64.b64encode(tri.tobytes()).decode("ascii")
        mock_model = {
            "version": "mock",
            "groups": [],
            "parts": [
                {
                    "ten": f"custom_part_{i}",
                    "label": f"Chi tiet moi {i}",
                    "group": "alpha" if i < 3 else "beta",
                    "kind": "print_black",
                    "material": "PLA",
                    "qty": 1,
                    "volume_cm3": 2.0,
                    "dims": "10x10x10",
                    "role": "Thu nghiem",
                    "mau": [0.4, 0.6, 0.9],
                    "alpha": 1.0,
                    "explode": [0, 0, 20 + i * 5],
                    "bbox": [[i * 20, 0, 0], [i * 20 + 10, 10, 10]],
                    "center": [i * 20 + 5, 5, 5],
                    "v": tri_b64,
                }
                for i in range(5)
            ],
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as mf:
            json.dump(mock_model, mf, ensure_ascii=False)
            mock_path = mf.name
        try:
            mpkg = load_model_package(model_path=mock_path, config_path=None)
            self.assertEqual(len(mpkg.groups), 2)
            self.assertEqual(len(mpkg.parts_meta), 5)
            self.assertIsNotNone(mpkg.get_group_camera("alpha"))
            self.assertGreaterEqual(len(mpkg.get_callouts_for("alpha")), 1)
            mock_dlg = Model3DInspectorDialog(model_path=mock_path, config_path="")
            self.assertEqual(len(mock_dlg.parts), 5)
            mock_dlg.show()
            QCoreApplication.processEvents()
            mock_dlg.close()
        finally:
            if os.path.isfile(mock_path):
                os.remove(mock_path)

        # 7. Sandbox UI da ty le man hinh (4:3, HD, Laptop, Full HD) + doi che do vo + isolate + tour
        dlg = Model3DInspectorDialog()
        self.assertEqual(len(dlg.parts), 32)
        for mode in ("solid", "cutaway", "xray"):
            dlg.teardown_bar._on_mode_click(mode)
            self.assertEqual(dlg.gl_view.cut_mode, mode)
        for g in dlg.groups:
            dlg.teardown_bar._on_isolate_click(g["id"])
            self.assertEqual(dlg.gl_view.isolate_group, g["id"])
        dlg.teardown_bar._on_isolate_click(None)
        self.assertIsNone(dlg.gl_view.isolate_group)
        # 7. Kiem tra 0 va cham giua 31 chi tiet co khi khi thao tung 100% (gap 4 mm)
        mech = [p for p in dlg.parts if p.ten != "ref_tia_laser"]
        self.assertEqual(len(mech), 31)
        for i in range(len(mech)):
            bb_i = mech[i].meta["bbox"]
            ei = mech[i].explode_vec
            a0 = np.array(bb_i[:3], dtype=float) + ei
            a1 = np.array(bb_i[3:], dtype=float) + ei
            for j in range(i + 1, len(mech)):
                bb_j = mech[j].meta["bbox"]
                ej = mech[j].explode_vec
                b0 = np.array(bb_j[:3], dtype=float) + ej
                b1 = np.array(bb_j[3:], dtype=float) + ej
                overlap = all(a0[k] < b1[k] + 4.0 and b0[k] < a1[k] + 4.0 for k in range(3))
                self.assertFalse(overlap, f"Collision at explode=100%: {mech[i].ten} <-> {mech[j].ten}")

        # 8. Kiem tra _read_gl_pixel_rgba an toan (khong crash TypeError)
        from hermex.ui.optical_bench_3d import _read_gl_pixel_rgba
        _ = _read_gl_pixel_rgba(0, 0)

        # 9. Thanh cong cu 1 hang gon gang + nhan mac dinh tat + tu xoay + dat lai + 4 buoc + 4 ty le man hinh
        self.assertFalse(dlg.teardown_bar.btn_callouts.isChecked())
        self.assertEqual(len(dlg.model_pkg.config.layer_descriptions), 4)
        dlg.teardown_bar.btn_callouts.setChecked(True)
        self.assertTrue(dlg.gl_view._callouts_enabled)
        dlg.teardown_bar.btn_callouts.setChecked(False)
        dlg.teardown_bar.set_explode_pct(100, emit=True)
        self.assertAlmostEqual(dlg.gl_view._target_explode, 1.0, places=3)
        self.assertIn("Bước 4/4", dlg.callout_overlay._step_hint)

        # Tu xoay 360 do + nha quyen khi nguoi dung cham
        dlg.teardown_bar.btn_turn.setChecked(True)
        self.assertTrue(dlg.gl_view.turntable)
        yaw0 = dlg.gl_view.yaw
        dlg.gl_view._step_animation()
        self.assertGreaterEqual(dlg.gl_view.yaw, yaw0)
        dlg.gl_view.user_interacted.emit()
        self.assertFalse(dlg.gl_view.turntable)

        # Dat lai dua ve trang thai sach
        dlg.teardown_bar.btn_reset.click()
        self.assertIsNone(dlg.gl_view.isolate_group)
        self.assertEqual(dlg.gl_view.cut_mode, "solid")
        self.assertAlmostEqual(dlg.gl_view._target_explode, 0.0, places=3)
        self.assertEqual(dlg.callout_overlay._step_hint, "")

        dlg.teardown_bar.btn_tour.setChecked(True)
        self.assertTrue(dlg.tour.active)
        dlg._tour_tick()
        dlg.gl_view.user_interacted.emit()
        self.assertFalse(dlg.tour.active)

        for w, h in ((1024, 768), (1280, 720), (1366, 768), (1920, 1080)):
            dlg.resize(w, h)
            dlg.show()
            QCoreApplication.processEvents()
            self.assertLessEqual(dlg.teardown_bar.height(), 52)
            self.assertGreaterEqual(dlg.gl_view.width(), 400)
            self.assertGreaterEqual(dlg.gl_view.height(), 200)
            self.assertEqual(dlg.callout_overlay.size(), dlg.gl_view.size())
        dlg.close()

    def test_17_serial_no_reset_and_laser_toggle(self):
        import pathlib
        from unittest import mock
        from hermex.core import hardware
        from hermex.ui.circuit_schematics import build_bom_html

        # 1. open_serial_no_reset dat dtr=False, rts=False truoc khi goi open()
        events = []

        class FakeSerial:
            def __init__(self):
                self.port = None
                self.baudrate = None
                self.timeout = None
                self.write_timeout = None
                self._dtr = True
                self._rts = True
                self.is_open = False

            @property
            def dtr(self):
                return self._dtr

            @dtr.setter
            def dtr(self, val):
                self._dtr = val
                events.append(("dtr", val))

            @property
            def rts(self):
                return self._rts

            @rts.setter
            def rts(self, val):
                self._rts = val
                events.append(("rts", val))

            def open(self):
                events.append(("open", self._dtr, self._rts))
                self.is_open = True

            def close(self):
                events.append(("close", self._dtr, self._rts))
                self.is_open = False

        with mock.patch.object(hardware.serial, "Serial", FakeSerial):
            ser = hardware.open_serial_no_reset("COM9", 115200, timeout=0.5, write_timeout=1.0)
            self.assertTrue(ser.is_open)
            self.assertEqual(events, [("dtr", False), ("rts", False), ("open", False, False)])
            ser.close()

        # 2. QuickHwTestWorker: bat laser -> WD:0 + L:255 + disconnect(send_stop=False)
        #    tat laser -> L:0 + WD:300 + disconnect(send_stop=False)
        def run_worker_case(pwm_val):
            calls = []

            class FakeBoard:
                def __init__(self, port, servo_trim=0):
                    self.supports_v2 = True
                    self.supports_laser_pwm = True

                def connect(self, detect_f1=False, detect_laser_pwm=False, wait_boot_s=0.25):
                    calls.append(("connect", detect_laser_pwm))

                def set_laser_watchdog(self, seconds):
                    calls.append(("wd", seconds))
                    return f"WD:{seconds}"

                def set_alice_laser(self, pwm):
                    calls.append(("laser", pwm))
                    return pwm

                def disconnect(self, send_stop=True):
                    calls.append(("disconnect", send_stop))

            msgs = []
            with mock.patch.object(hardware, "SyncESP32Board", FakeBoard):
                w = hardware.QuickHwTestWorker("COM9", "Alice", laser_pwm=pwm_val)
                w.finished_msg.connect(lambda ok, m: msgs.append((ok, m)))
                w.run()
            return calls, msgs

        on_calls, on_msgs = run_worker_case(255)
        self.assertEqual(
            on_calls,
            [("connect", True), ("wd", 0), ("laser", 255), ("disconnect", False)],
        )
        self.assertTrue(on_msgs and on_msgs[0][0])

        off_calls, off_msgs = run_worker_case(0)
        self.assertEqual(
            off_calls,
            [("connect", True), ("laser", 0), ("wd", 300), ("disconnect", False)],
        )
        self.assertTrue(off_msgs and off_msgs[0][0])

        # 3. Firmware Alice mac dinh watchdog 300s (5 phut) va ghi nhan S8050 E-B-C
        ino_txt = pathlib.Path(
            ROOT_DIR, "firmware", "hermex_alice_esp32c3", "hermex_alice_esp32c3.ino"
        ).read_text(encoding="utf-8")
        self.assertIn("DEFAULT_LASER_WD_SEC = 300;", ino_txt)
        self.assertIn("S8050", ino_txt)
        self.assertIn("S8050", pathlib.Path(ROOT_DIR, "AGENTS.md").read_text(encoding="utf-8"))
        self.assertIn("S8050", build_bom_html())

        # 4. Thanh truot PWM Laser: dai 0..255 va gui L:<val> ngay khi tha tay
        from hermex.core.protocol_session import HermexSessionController
        from hermex.ui.calibration_wizard import CalibrationWizardDialog

        ctrl = HermexSessionController()
        dlg = CalibrationWizardDialog(ctrl)
        self.assertEqual(dlg.pwm_slider.minimum(), 0)
        self.assertEqual(dlg.pwm_slider.maximum(), 255)
        self.assertTrue(hasattr(dlg, "_on_pwm_slider_released"))
        dlg.close()

    def test_18_default_pwm5_auto_role_and_lab_tabs(self):
        import pathlib
        import re
        from hermex.core.qkd_engine import DEFAULT_LASER_PWM, pwm_to_visual_brightness

        # 1. Mac dinh PWM = 5/255 va duong cong sang 2D (0 -> 0%, 1 -> 50%, 5 -> 75%, 255 -> 100%)
        self.assertEqual(DEFAULT_LASER_PWM, 5)
        self.assertAlmostEqual(pwm_to_visual_brightness(0), 0.0, places=3)
        self.assertAlmostEqual(pwm_to_visual_brightness(1), 0.50, places=3)
        self.assertAlmostEqual(pwm_to_visual_brightness(5), 0.75, places=3)
        self.assertAlmostEqual(pwm_to_visual_brightness(255), 1.0, places=3)
        self.assertGreater(pwm_to_visual_brightness(100), pwm_to_visual_brightness(5))

        # 2. Firmware Alice/Bob toi uu: DEFAULT_LASER_PWM=5, idle yield delay(1), anti-spam lastServoCmdMs
        def strip_comments(src: str) -> str:
            src = re.sub(r"/\*.*?\*/", "", src, flags=re.DOTALL)
            return re.sub(r"//.*", "", src)

        alice_code = strip_comments(
            pathlib.Path(ROOT_DIR, "firmware", "hermex_alice_esp32c3", "hermex_alice_esp32c3.ino").read_text(encoding="utf-8")
        )
        bob_code = strip_comments(
            pathlib.Path(ROOT_DIR, "firmware", "hermex_bob_esp32c3", "hermex_bob_esp32c3.ino").read_text(encoding="utf-8")
        )
        self.assertIn("DEFAULT_LASER_PWM = 5;", alice_code)
        self.assertNotIn("HOST_LOST_MS", alice_code)
        self.assertNotIn("HOST_LOST_MS", bob_code)
        for nm, code in (("alice", alice_code), ("bob", bob_code)):
            self.assertIsNone(re.search(r"\bString\b", code), f"Heap String in {nm}")
            self.assertIn("lastServoCmdMs", code, f"Missing anti-spam in {nm}")
            self.assertIn("delay(1);", code, f"Missing idle yield in {nm}")

        # 3. Luon mo app voi PWM=1, canh bao do > 5, goi y doi vai (khong tu nhay), nhan vai mau do/xanh
        from unittest import mock
        from hermex.ui.calibration_wizard import CalibrationWizardDialog
        from hermex.ui.firmware_dialog import Esp32FlasherDialog
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            json.dump({"Alice": {"laser_pwm": 80}, "Bob": {"laser_pwm": 60}}, tf)
            settings_tmp = tf.name
        try:
            with mock.patch("hermex.core.protocol_session.load_calib_2d", return_value={"laser_pwm": 50}):
                win = MainWindow(initial_role="alice", settings_path=settings_tmp, initial_mode="lab")
            self.assertEqual(win.lab_tabs.count(), 3)
            self.assertEqual(win.pwm_slider.value(), 5)
            self.assertEqual(win.ctrl.laser_pwm, 5)

            # Canh bao PWM > 5 mau do trong sidebar nang cao va CalibrationWizardDialog
            self.assertTrue(win.lab_pwm_warn_lbl.isHidden())
            win.pwm_slider.setValue(6)
            self.assertFalse(win.lab_pwm_warn_lbl.isHidden())
            win.pwm_slider.setValue(5)
            self.assertTrue(win.lab_pwm_warn_lbl.isHidden())

            wiz = CalibrationWizardDialog(win.ctrl, win)
            self.assertEqual(wiz.pwm_slider.value(), 5)
            self.assertTrue(wiz.pwm_warn_lbl.isHidden())
            wiz.pwm_slider.setValue(7)
            self.assertFalse(wiz.pwm_warn_lbl.isHidden())
            self.assertIn("#B00E37", wiz.role_badge_lbl.styleSheet())
            # Nut Xem truc tiep phai bat va DUNG sach (khong bi khoi dong lai vo han)
            wiz.live_btn.click()
            self.assertIsNotNone(wiz._live_worker)
            self.assertTrue(wiz.live_btn.isChecked())
            self.assertEqual(wiz.live_btn.text(), "Dừng xem")
            wiz.live_btn.click()
            self.assertIsNone(wiz._live_worker)
            self.assertFalse(wiz.live_btn.isChecked())
            self.assertEqual(wiz.live_btn.text(), "Xem trực tiếp")
            wiz.close()

            fw_dlg = Esp32FlasherDialog("Bob", "", win)
            self.assertIn("#1F2FBF", fw_dlg.app_role_badge.styleSheet())
            fw_dlg.close()

            # Nhan vai mau do cho Alice, mau xanh cho Bob trong Settings & Lab
            self.assertIn("#B00E37", win.menu_role_lbl.styleSheet())
            self.assertIn("#B00E37", win.lab_role_badge.styleSheet())

            # Chi thay Bob khi dang o Alice -> KHONG tu chuyen, chi hien goi y (co the Bo qua)
            win.ctrl.hw_mode = "real"
            self.assertEqual(win.role_suggest_bar.objectName(), "RoleSuggestBar")
            win._on_ports_detected({"alice": None, "bob": "COM7", "ports": ["COM7", "COM9"]})
            self.assertEqual(win.ctrl.role, "Alice")
            self.assertEqual(win.ctrl.com_port, "COM9")
            self.assertFalse(win.role_suggest_bar.isHidden())
            self.assertEqual(win.bench_coach.btn_action.text(), "Đổi sang Bob")
            win.btn_role_suggest_skip.click()
            self.assertTrue(win.role_suggest_bar.isHidden())
            win._on_ports_detected({"alice": None, "bob": "COM7", "ports": ["COM7", "COM9"]})
            self.assertTrue(win.role_suggest_bar.isHidden())

            # Quet lai thu cong -> hien lai goi y -> bam Doi sang Bob
            win._dismissed_role_hint = None
            win._on_ports_detected({"alice": None, "bob": "COM7", "ports": ["COM7"]})
            self.assertFalse(win.role_suggest_bar.isHidden())
            win.btn_role_suggest_go.click()
            self.assertEqual(win.ctrl.role, "Bob")
            self.assertEqual(win.ctrl.com_port, "COM7")
            self.assertIn("#1F2FBF", win.menu_role_lbl.styleSheet())
            self.assertIn("#1F2FBF", win.lab_role_badge.styleSheet())

            # Thay CA 2 mach cung 1 may -> GIU NGUYEN vai tro hien tai (khong nhay loan)
            win._on_ports_detected({"alice": "COM5", "bob": "COM7", "ports": ["COM5", "COM7"]})
            self.assertEqual(win.ctrl.role, "Bob")
            self.assertEqual(win.ctrl.com_port, "COM7")
            self.assertTrue(win.role_suggest_bar.isHidden())
            self.assertIn("COM5", win.esp_status_lbl.text())
            self.assertIn("COM7", win.esp_status_lbl.text())

            for w, h in ((1024, 768), (1280, 720), (1366, 768), (1920, 1080)):
                win.resize(w, h)
                win.show()
                QCoreApplication.processEvents()
                self.assertTrue(win.lab_params_box.isVisible())
            win.close()
        finally:
            if os.path.isfile(settings_tmp):
                os.remove(settings_tmp)


class TestRealBoardFixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def test_19_latency_math_and_manual_timing(self):
        from hermex.core.latency import build_timing, clamp_timing, response_times, servo_move_extra_ms, settle_time_ms

        self.assertEqual(servo_move_extra_ms(0), 0)
        self.assertEqual(servo_move_extra_ms(30), 0)
        self.assertEqual(servo_move_extra_ms(45, supports_v2=True, timing_measured=False), 0)
        self.assertEqual(servo_move_extra_ms(90, supports_v2=True, timing_measured=False), 0)
        self.assertTrue(0 < servo_move_extra_ms(135, supports_v2=True, timing_measured=False) <= 20)
        self.assertTrue(0 < servo_move_extra_ms(135, supports_v2=True, timing_measured=True) <= 20)
        self.assertTrue(20 <= servo_move_extra_ms(135, supports_v2=False, timing_measured=False) <= 80)

        base = [1000] * 10
        ramp = [(t, max(400, 1000 - max(0, t - 100) * 6)) for t in range(0, 600, 10)]
        onset, dur = response_times(base, ramp)
        self.assertTrue(100 <= onset <= 120, onset)
        self.assertTrue(70 <= dur <= 110, dur)
        self.assertIsNone(response_times(base, [(t, 1003) for t in range(0, 600, 10)]))
        self.assertIsNone(settle_time_ms(1000, [(t, 1000) for t in range(0, 600, 10)]))

        cur = clamp_timing(None)
        out = build_timing(
            {"bob_servo": 200.0, "laser_on": 40.0, "laser_off": 130.0, "alice_servo": 300.0},
            {"laser_on": 50.0, "alice_servo": 60.0},
            160.0,
            cur,
        )
        self.assertEqual(out["wait_ms"], 275)
        self.assertEqual(out["laser_settle_ms"], 170)
        self.assertEqual(out["alice_settle_ms"], 190)
        self.assertEqual(out["source"], "measured")
        # Khong do duoc gi thi giu nguyen so cu
        self.assertEqual(build_timing({}, {}, None, cur)["source"], "default")

        ctrl = HermexSessionController()
        ctrl.set_timing({"wait_ms": 525, "laser_settle_ms": 9999}, source="manual", broadcast=False)
        self.assertEqual(ctrl.timing["laser_settle_ms"], 1500)
        ctrl.apply_calibrated_thresholds({"t_q": 12.0, "t_l": 0.8, "optimal_wait_ms": 200})
        self.assertEqual(ctrl.wait_ms, 525)
        self.assertEqual(ctrl.env_calib_info["optimal_wait_ms"], 525)

    def test_20_real_mode_dialogs_and_duplicate_packets(self):
        from unittest import mock
        from hermex.core import hardware as hw
        from hermex.ui.calibration_wizard import CalibrationWizardDialog

        class _Port:
            is_open = True
            dtr = rts = False

            def reset_input_buffer(self):
                pass

            def write(self, _data):
                pass

            def flush(self):
                pass

            def readline(self):
                time.sleep(0.01)
                return b"VER:BOB,2.0.0\n"

            def close(self):
                self.is_open = False

        with mock.patch.object(hw, "open_serial_no_reset", lambda *a, **k: _Port()):
            first = hw.SyncESP32Board("COMTEST")
            first.connect(wait_boot_s=0)
            first.disconnect()
            again = hw.SyncESP32Board("COMTEST")
            again.connect(wait_boot_s=0)  # cong phai duoc nha sau disconnect
            again.disconnect()

        # Nut "Dong" goi accept(): van phai dung luong doc cam bien de nha cong COM
        ctrl = HermexSessionController()
        dlg = CalibrationWizardDialog(ctrl)
        dlg._start_live()
        worker = dlg._live_worker
        dlg.accept()
        self.assertIsNone(dlg._live_worker)
        self.assertFalse(worker.isRunning())

        # Alice gui lai SESSION_INIT khi mach Bob mo cham: khong duoc khoi dong lai tu dau
        bob = HermexSessionController()
        bob.set_role("Bob")
        msg = {"type": "SESSION_INIT", "sid": "abc", "n_rounds": 8, "wait_ms": 200, "t_q": 15, "t_l": 0.78}
        with mock.patch.object(bob, "_ensure_hw_started") as start:
            bob._dispatch_message(msg, 1)
            bases = list(bob.bob_bases)
            bob._dispatch_message(msg, 1)
            self.assertEqual(start.call_count, 1)
            self.assertEqual(bases, bob.bob_bases)
        bob._finish_task()

    def test_21_simulation_ux_guidance_and_game_polish(self):
        from PyQt6.QtCore import Qt
        from hermex.ui.click_guard import reset_guards

        fd, settings_tmp = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        try:
            reset_guards()
            win = MainWindow(initial_role="alice", settings_path=settings_tmp, initial_mode="learn")
            win.resize(1280, 720)
            win.show()
            QCoreApplication.processEvents()

            # 1. Phan tach ro 1 may vs 2 may trong Sidebar; chuyen Mach ESP32 tu mo 2 may
            self.assertEqual(win._link_mode, "solo")
            self.assertFalse(win.solo_info_box.isHidden())
            self.assertTrue(win.lan_connect_box.isHidden())
            win.btn_link_lan.click()
            QCoreApplication.processEvents()
            self.assertEqual(win._link_mode, "lan")
            self.assertFalse(win.lan_connect_box.isHidden())
            self.assertTrue(win.solo_info_box.isHidden())
            win._set_hw_mode("real")
            QCoreApplication.processEvents()
            self.assertFalse(win.btn_link_solo.isEnabled())
            self.assertEqual(win._link_mode, "lan")
            win._set_hw_mode("virtual")
            QCoreApplication.processEvents()
            self.assertTrue(win.btn_link_solo.isEnabled())
            win.btn_link_solo.click()
            QCoreApplication.processEvents()

            # 2. ContextCoachBar tren ca 3 tab + Bo qua / nut '?' mo lai
            self.assertFalse(win.bench_coach.isHidden())
            win.bench_coach.btn_dismiss.click()
            QCoreApplication.processEvents()
            self.assertTrue(win._coach_dismissed)
            self.assertTrue(win.bench_coach.isHidden())
            self.assertTrue(win.pixel_game.coach_bar.isHidden())
            self.assertTrue(win.chat_panel.coach_bar.isHidden())
            win.btn_help_tour.click()
            QCoreApplication.processEvents()
            self.assertFalse(win._coach_dismissed)
            self.assertFalse(win.bench_coach.isHidden())
            if win._tour is not None:
                win._tour.btn_skip.click()

            # 3. Solo sandbox: ca 2 vong kinh Alice & Bob cung xoay + khong bao mo khoa som + auto-reply chat
            seen_angles = []
            win.start_solo_sandbox()
            self.assertTrue(_pump_until(lambda: win.ctrl.is_connected(), timeout_s=5.0))
            self.assertIsNotNone(win._solo_peer)
            win.ctrl.angle_updated.connect(lambda r, a: seen_angles.append((r, a)))
            win._solo_peer.angle_updated.connect(lambda r, a: seen_angles.append((r, a)))
            win.ctrl.angle_updated.emit("Alice", 0)
            win._solo_peer.angle_updated.emit("Bob", 45)
            QCoreApplication.processEvents()
            self.assertEqual(win.bench_2d._target_alice_deg, 0.0)
            self.assertEqual(win.bench_2d._target_bob_deg, 45.0)

            # Banner khong bao DA MO KHOA khi dang gom khoa chua du bit
            win.ctrl.session_key_bits = []
            win.ctrl._fill_origin = True
            win._on_channel_result({"status": "GREEN", "qber": 2.0, "mean_l": 0.94, "title": "Kenh sach"})
            self.assertNotIn("ĐÃ MỞ KHÓA", win.status_banner.text())
            self.assertTrue(win.btn_goto_chat.isHidden())
            win.ctrl._fill_origin = False

            # Nhan tin 1 may tu phan hoi that tu _solo_peer
            got_in = []
            win.ctrl.chat_message.connect(lambda info: got_in.append(info) if info.get("direction") == "in" else None)
            win.tabs.setCurrentIndex(2)
            win.chat_panel.input_edit.setText("Chao ban!")
            win.chat_panel._send_current_text()
            self.assertTrue(_pump_until(lambda: len(got_in) >= 1, timeout_s=4.0))
            self.assertIn("tin thường", got_in[0]["text"])

            # 4. PixelGameWidget: coach_bar, def_report co chuan 15%/78%, H2 label, phim A/D/Space & NoFocus
            win.tabs.setCurrentIndex(1)
            pg = win.pixel_game
            pg._select_game_mode("defender")
            self.assertEqual(pg.btn_plus.focusPolicy(), Qt.FocusPolicy.NoFocus)
            self.assertEqual(pg.btn_cross.focusPolicy(), Qt.FocusPolicy.NoFocus)
            self.assertEqual(pg.btn_slow.focusPolicy(), Qt.FocusPolicy.NoFocus)
            pg.start_defender_stage()
            self.assertTrue(pg.handle_key(Qt.Key.Key_D))
            self.assertEqual(pg.arena.bob_basis, "x")
            self.assertTrue(pg.handle_key(Qt.Key.Key_A))
            self.assertEqual(pg.arena.bob_basis, "+")
            pg._enter_defender_stamp()
            self.assertIn("15%", pg.def_report.text())
            self.assertIn("78%", pg.def_report.text())
            self.assertTrue(pg.handle_key(Qt.Key.Key_1))
            self.assertEqual(pg._phase, "done")
            pg._select_game_mode("hw")
            pg._set_hw_sub("h2")
            pg.h2_sim_slider.setValue(30)
            self.assertIn("30°", pg.h2_slider_lbl.text())

            # 5. Responsive 4 ty le man hinh
            for w_sz, h_sz in ((1024, 768), (1280, 720), (1366, 768), (1920, 1080)):
                win.resize(w_sz, h_sz)
                for tab_i in range(3):
                    win.tabs.setCurrentIndex(tab_i)
                    QCoreApplication.processEvents()
                    self.assertGreater(win.tabs.width(), 500)
            win.close()
        finally:
            if os.path.isfile(settings_tmp):
                os.remove(settings_tmp)

    def test_22_story_reset_font_scale_and_endless_game(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QPushButton
        from unittest import mock
        from hermex.ui.click_guard import reset_guards
        from hermex.ui.help_coach import StoryIntroDialog
        from hermex.ui.theme import build_hermex_qss, get_font_scale_key, set_font_scale_key

        # 1. StoryIntroDialog co checkbox 'Khong hien lai lan sau' mac dinh False
        sd = StoryIntroDialog()
        self.assertFalse(sd.chk_dont_show.isChecked())
        self.assertFalse(sd.dont_show_again)
        sd.chk_dont_show.setChecked(True)
        self.assertTrue(sd.dont_show_again)
        sd.close()

        # 2. He thong co chu toan cuc (small / medium / large)
        q_small = build_hermex_qss("small")
        self.assertEqual(get_font_scale_key(), "small")
        q_large = build_hermex_qss("large")
        self.assertEqual(get_font_scale_key(), "large")
        self.assertNotEqual(q_small, q_large)
        set_font_scale_key("medium")

        fd, settings_tmp = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        try:
            reset_guards()
            win = MainWindow(initial_role="alice", settings_path=settings_tmp, initial_mode="learn")
            win.resize(1280, 720)
            win.show()
            QCoreApplication.processEvents()

            # Doi co chu sang Lon & xac nhan luu/responsive + nut <= 18 ky tu
            win._set_font_scale("large")
            self.assertEqual(win._font_scale, "large")
            self.assertTrue(win.act_font_large.isChecked())
            for w_sz, h_sz in ((1024, 768), (1280, 720), (1366, 768), (1920, 1080)):
                win.resize(w_sz, h_sz)
                for tab_i in range(3):
                    win.tabs.setCurrentIndex(tab_i)
                    QCoreApplication.processEvents()
                    self.assertGreater(win.tabs.width(), 500)

            quick_phrases = {"Xin chào từ trạm lượng tử!", "Mật khẩu Lab: 2026", "BB84 chống nghe lén!"}
            for b in win.findChildren(QPushButton):
                txt = b.text().replace("&&", "&")
                if txt in quick_phrases:
                    continue
                self.assertLessEqual(len(txt), 18, f"Ten nut qua dai: {txt!r}")

            # Reset huong dan: dat lai co _story_seen/_tour_seen/_game_tour_seen/_coach_dismissed
            win._story_seen = True
            win._tour_seen = True
            win._coach_dismissed = True
            with mock.patch.object(win, "open_story_intro", return_value=0) as m_open:
                win._reset_onboarding_cache()
                self.assertEqual(m_open.call_count, 1)
            self.assertFalse(win._story_seen)
            self.assertFalse(win._tour_seen)
            self.assertFalse(win._coach_dismissed)

            # 3. Game Phuong an B: Che do Sinh ton + Wave 2 + Quet Eve [E] + Top 3 high score
            win.tabs.setCurrentIndex(1)
            pg = win.pixel_game
            pg._select_game_mode("defender")
            pg._set_defender_submode("endless")
            pg.start_defender_stage()
            pg.set_bob_basis("+")
            for _ in range(8):
                pg._on_photon_hit("+", 0)
            self.assertEqual(pg._wave, 2)
            pg.trigger_eve_sneak()
            self.assertTrue(pg._eve_sneak_active)
            sc_before = pg._score
            self.assertTrue(pg.handle_key(Qt.Key.Key_E))
            self.assertFalse(pg._eve_sneak_active)
            self.assertEqual(pg._score, sc_before + 120)
            pg._end_endless_run("Test xong")
            self.assertTrue(len(win._game_high_scores) >= 1)
            self.assertEqual(win._game_high_scores[0]["score"], pg._score)

            # 4. Lam Eve: Ban do nhiet + 3 nhiem vu trinh sat
            pg._select_game_mode("spy")
            for val in (0, 450, 225):
                pg.spy_slider.setValue(val)
                reset_guards()
                pg.run_spy_attempt()
            self.assertEqual(len(pg._spy_missions), 3)
            self.assertEqual(len(pg.arena.spy_tried), 3)
            self.assertIn("✓", pg.spy_missions_lbl.text())

            # Khoi phuc medium de khong anh huong test khac
            win._set_font_scale("medium")
            win.close()
        finally:
            set_font_scale_key("medium")
            if os.path.isfile(settings_tmp):
                os.remove(settings_tmp)

    def test_23_smart_one_click_calib_all_cases_and_anti_spam(self):
        from unittest import mock
        from PyQt6.QtWidgets import QPushButton
        from hermex.core.latency import build_timing, clamp_timing
        from hermex.ui.calibration_wizard import CalibrationWizardDialog

        # 1. Tach laser_on_ms / laser_off_ms & tu luu timing ngay ca khi chua co calib_2d
        cur = clamp_timing(None)
        out = build_timing(
            {"bob_servo": 180.0, "laser_on": 35.0, "laser_off": 140.0, "alice_servo": 260.0},
            {"laser_on": 40.0, "alice_servo": 50.0},
            150.0,
            cur,
        )
        self.assertEqual(out["laser_on_ms"], 60)
        self.assertEqual(out["laser_off_ms"], 180)
        self.assertEqual(out["laser_settle_ms"], 180)

        saved_calls = []
        c = HermexSessionController()
        c.calib_2d = None
        c.hw_mode = "real"
        c._save_calib = lambda cal: saved_calls.append(dict(cal))
        c.set_timing({"wait_ms": 350, "laser_on_ms": 55, "laser_off_ms": 160}, source="measured", broadcast=False)
        self.assertIsNotNone(c.calib_2d)
        self.assertEqual(len(saved_calls), 1)
        self.assertEqual(saved_calls[0]["timing"]["laser_on_ms"], 55)

        # 2. Xu ly du 6 kich ban trong start_smart_full_calibration()
        # Kich ban 1: 1 may Mo phong
        c1 = HermexSessionController()
        c1.set_hw_mode("virtual")
        with mock.patch.object(c1, "run_auto_env_calibration") as m_v:
            self.assertEqual(c1.start_smart_full_calibration(), "virtual_solo")
            self.assertEqual(m_v.call_count, 1)

        # Kich ban 2: 2 may cung Mo phong (Alice chay calib 2D, khong chay do tre phan cung)
        c2 = HermexSessionController()
        c2.set_role("Alice")
        c2.set_hw_mode("virtual")
        c2.peer_info = {"hw_mode": "virtual"}
        with mock.patch.object(c2, "is_connected", return_value=True), \
             mock.patch.object(c2, "_begin_alice_calibration") as m_cal, \
             mock.patch.object(c2, "_lat_begin_alice") as m_lat:
            self.assertEqual(c2.start_smart_full_calibration(), "virtual_lan")
            self.assertEqual(m_cal.call_count, 1)
            self.assertEqual(m_lat.call_count, 0)

        # Kich ban 3: 2 may cung Mach that (Alice noi chuoi 2 chang; Bob gui AUTO_CALIB_REQ & chong spam)
        c3a = HermexSessionController()
        c3a.set_role("Alice")
        c3a.set_hw_mode("real", "COM5")
        c3a.peer_info = {"hw_mode": "real"}
        with mock.patch.object(c3a, "is_connected", return_value=True), \
             mock.patch.object(c3a, "_lat_begin_alice") as m_lat_a:
            self.assertEqual(c3a.start_smart_full_calibration(), "real_lan")
            self.assertTrue(c3a._full_calib_chain)
            self.assertEqual(m_lat_a.call_count, 1)
        # Alice dang ban ma nhan AUTO_CALIB_REQ tu Bob -> bo qua em ai, khong tao phien thu 2
        c3a._active_task = "latency"
        with mock.patch.object(c3a, "start_smart_full_calibration") as m_dup:
            c3a._dispatch_message({"type": "AUTO_CALIB_REQ"}, 10)
            self.assertEqual(m_dup.call_count, 0)
        c3a._active_task = "idle"
        c3a._full_calib_chain = False

        # Bob gui AUTO_CALIB_REQ va spam 5 lan -> chi gui 1 goi tin
        c3b = HermexSessionController()
        c3b.set_role("Bob")
        c3b.set_hw_mode("real", "COM6")
        c3b.peer_info = {"hw_mode": "real"}
        sent_b = []
        with mock.patch.object(c3b, "is_connected", return_value=True), \
             mock.patch.object(c3b, "_send_tcp", side_effect=lambda p: sent_b.append(p)):
            self.assertEqual(c3b.start_smart_full_calibration(), "real_lan")
            for _ in range(4):
                self.assertEqual(c3b.start_smart_full_calibration(), "busy")
        self.assertEqual(len(sent_b), 1)
        self.assertEqual(sent_b[0]["type"], "AUTO_CALIB_REQ")
        c3b._clear_calib_pending()

        # Kich ban 5: 1 may cam 1 bo Alice le
        c5 = HermexSessionController()
        c5.set_role("Alice")
        c5.set_hw_mode("real", "COM5")
        errs5 = []
        c5.error_emitted.connect(errs5.append)
        self.assertEqual(c5.start_smart_full_calibration(), "real_single_alice")
        self.assertTrue(errs5)

        # Kich ban 6: 2 may lech che do (real vs virtual)
        c6 = HermexSessionController()
        c6.set_role("Alice")
        c6.set_hw_mode("real", "COM5")
        c6.peer_info = {"hw_mode": "virtual"}
        errs6 = []
        c6.error_emitted.connect(errs6.append)
        with mock.patch.object(c6, "is_connected", return_value=True):
            self.assertEqual(c6.start_smart_full_calibration(), "mismatch")
        self.assertTrue(any("lệch chế độ" in e for e in errs6))

        # 3. Kich ban 4: 1 may cam CA 2 mach ESP32 that Alice + Bob -> tu ghep doi noi bo
        fd, settings_tmp = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        try:
            win = MainWindow(initial_role="alice", settings_path=settings_tmp, initial_mode="learn")
            win.ctrl.set_hw_mode("real", "COM5")
            win._detected_alice_port = "COM5"
            win._detected_bob_port = "COM6"
            with mock.patch.object(win, "start_local_dual_real_sandbox") as m_dual:
                from hermex.ui.click_guard import reset_guards
                reset_guards()
                win._run_quick_env_calib()
                self.assertEqual(m_dual.call_count, 1)
                m_dual.assert_called_with(on_connected_action="smart_calib")

            # 4. CalibrationWizardDialog gon 2 tab + co nut btn_auto_all + ten nut <= 22 ky tu
            dlg = CalibrationWizardDialog(win.ctrl, win)
            self.assertEqual(dlg._tabs.count(), 2)
            self.assertTrue(hasattr(dlg, "btn_auto_all"))
            for b in dlg.findChildren(QPushButton):
                txt = b.text().replace("&&", "&")
                self.assertLessEqual(len(txt), 22, f"Ten nut dialog qua dai: {txt!r}")
            dlg.close()
            win.close()
        finally:
            if os.path.isfile(settings_tmp):
                os.remove(settings_tmp)


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class TestQaRegression(unittest.TestCase):
    """Khoa lai cac loi tim thay trong dot QA 11 vai nguoi dung ngay 2026-12-25 (AGENTS.md muc 5B)."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def setUp(self):
        from hermex.ui.click_guard import reset_guards
        reset_guards()
        fd, self.settings = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        os.remove(self.settings)
        self._open = []

    def tearDown(self):
        for obj in reversed(self._open):
            obj.close() if isinstance(obj, MainWindow) else obj.disconnect_lan()
        QCoreApplication.processEvents()
        if os.path.isfile(self.settings):
            os.remove(self.settings)

    def _win(self, role="alice"):
        win = MainWindow(initial_role=role, settings_path=self.settings, initial_mode="learn")
        win.show()
        self._open.append(win)
        QCoreApplication.processEvents()
        return win

    def _pair(self, pin="123456"):
        a, b = HermexSessionController(), HermexSessionController()
        a.set_role("Alice")
        b.set_role("Bob")
        self._open += [a, b]
        port = _free_port()
        a.connect_lan("127.0.0.1", port, pin)
        b.connect_lan("127.0.0.1", port, pin)
        self.assertTrue(_pump_until(lambda: a.is_connected() and b.is_connected() and a.peer_info and b.peer_info, 8.0))
        return a, b

    def _make_key(self, a, b):
        a.run_auto_env_calibration()
        self.assertTrue(_pump_until(lambda: a.env_calibrated and not a.is_busy() and not b.is_busy(), 10.0))
        a.start_bb84_session(n_rounds=240, wait_ms=300, n_samples=5, t_q=a.t_q, t_l=a.t_l, fill=True)
        self.assertTrue(_pump_until(lambda: a.session_key_bits and b.session_key_bits and not a.is_busy(), 30.0))
        self.assertEqual(a.session_key_bits, b.session_key_bits)

    def test_24_pin_visible_and_wrong_pin_keeps_waiting(self):
        """B1 + M1 + M5: PIN phai hien sau khi bam Cho may Bob; sai PIN khong lam mat tram."""
        win = self._win()
        win.btn_link_lan.click()
        port = _free_port()
        win.port_input.setText(str(port))
        win.btn_connect_lan.click()
        _pump_until(lambda: win.lan_chip.text() == "Đang chờ Bob...", 4.0)
        self.assertFalse(win.pin_show.isHidden())
        self.assertIsNotNone(win._broadcaster)
        pin = "".join(ch for ch in win.pin_show.text() if ch.isdigit())
        self.assertEqual(len(pin), 6)

        bad = HermexSessionController()
        bad.set_role("Bob")
        self._open.append(bad)
        states, errs = [], []
        bad.lan_state_changed.connect(lambda s, _d: states.append(s))
        bad.error_emitted.connect(errs.append)
        bad.connect_lan("127.0.0.1", port, "000000" if pin != "000000" else "111111")
        self.assertTrue(_pump_until(lambda: any("PIN" in e for e in errs), 8.0))
        self.assertNotIn("connected", states)
        self.assertIsNone(bad.net)  # bam 1 lan la noi lai duoc
        self.assertFalse(win.pin_show.isHidden())
        bad.connect_lan("127.0.0.1", port, pin)
        self.assertTrue(_pump_until(lambda: bad.is_connected() and win.ctrl.is_connected(), 8.0))

        bob = self._win("bob")
        bob.pin_input.setText(" PIN: 123 456\n")
        self.assertEqual(bob.pin_input.text(), "123456")
        bob.ip_input.setText(" http://192.168.1.7:5051/ ")
        self.assertEqual(bob._read_address(), ("192.168.1.7", 5051))

    def test_25_key_lives_and_dies_with_link(self):
        """H1 + H6: tao khoa moi thi bo khoa cu o ca 2 may; mat ket noi, doi vai thi het khoa."""
        a, b = self._pair()
        self._make_key(a, b)
        early = []
        a.channel_result.connect(lambda _i: early.append((bool(a.session_key_bits), a.is_gathering_key())))
        b.channel_result.connect(lambda _i: early.append((bool(b.session_key_bits), b.is_gathering_key())))
        first_fp = a.session_key_fp
        self._make_key(a, b)
        self.assertNotEqual(first_fp, a.session_key_fp)
        self.assertEqual(early[0], (False, True))
        self.assertEqual(early[1], (False, True))
        # Dang gom do ma bam lai thi gom tiep, khong mat so bit da co
        a.session_key_bits, a.key_pool = [], [1] * 30
        a._drop_key("thu", keep_pool=True)
        self.assertEqual(len(a.key_pool), 30)
        why = []
        b.key_state_changed.connect(lambda on, _n, _f, r: why.append((on, r)))
        a.disconnect_lan()
        self.assertTrue(_pump_until(lambda: not b.is_connected() and not b.session_key_bits, 6.0))
        self.assertEqual(a.session_key_bits, [])
        self.assertFalse(why[-1][0])
        self.assertIsNone(b.net)

    def test_26_bad_udp_packets_are_ignored(self):
        """H3: goi UDP rac trong Wi-Fi truong khong duoc lam app thoat."""
        from hermex.core.lan_transport import DISCOVERY_MAGIC, parse_discovery_packet
        good = json.dumps({"magic": DISCOVERY_MAGIC, "role": "Alice", "port": 5050, "name": "PC1"}).encode()
        self.assertEqual(parse_discovery_packet(good, "10.0.0.2")["port"], 5050)
        for raw in (b"[]", b"5", b"null", b'"x"', b"\xff\xfe", b"", b"[" * 5000):
            self.assertIsNone(parse_discovery_packet(raw, "10.0.0.2"))
        for bad_port in (None, [], {}, "abc", 0, 99999, float("inf")):
            raw = json.dumps({"magic": DISCOVERY_MAGIC, "role": "Alice", "port": bad_port}).encode()
            self.assertIsNone(parse_discovery_packet(raw, "10.0.0.2"), bad_port)

    def test_27_silent_or_failing_peer_never_hangs(self):
        """H2: may kia im lang, bo qua yeu cau hoac hong mach thi phien phai tu dung va bao ly do."""
        a, b = self._pair()
        a.run_auto_env_calibration()
        self.assertTrue(_pump_until(lambda: a.env_calibrated and not a.is_busy() and not b.is_busy(), 10.0))
        errs_a, errs_b = [], []
        a.error_emitted.connect(errs_a.append)
        b.error_emitted.connect(errs_b.append)
        a._stall_limit_ms = lambda: 700
        with mock.patch.object(b, "_dispatch_message"):  # Bob nhan goi nhung khong tra loi gi
            a.start_bb84_session(n_rounds=60, wait_ms=300, n_samples=5, t_q=a.t_q, t_l=a.t_l)
            self.assertTrue(a.is_busy())
            self.assertTrue(_pump_until(lambda: not a.is_busy(), 12.0))
        self.assertTrue(any("không phản hồi" in e for e in errs_a))

        b._active_task = "bb84"
        a._abort_peer("hw")
        self.assertTrue(_pump_until(lambda: not b.is_busy(), 5.0))
        self.assertTrue(any("ESP32" in e for e in errs_b))

        errs_b.clear()
        a._active_task = "bb84"  # Alice dang ban nen bo qua yeu cau cua Bob
        b.start_bb84_session(n_rounds=60, wait_ms=300, n_samples=5, t_q=b.t_q, t_l=b.t_l)
        self.assertTrue(b.is_busy())
        b._on_bb84_req_timeout()
        self.assertFalse(b.is_busy())
        self.assertTrue(errs_b)
        a._active_task = "idle"

    def test_28_send_never_blocks_ui_and_link_needs_pong(self):
        """H2 + H7: gui tep lon tra ve ngay; may kia bien mat thi tu nhan ra."""
        from hermex.core import lan_transport as lt
        srv = socket.socket()
        cli = None
        w = None
        try:
            srv.bind(("127.0.0.1", 0))
            srv.listen(1)
            with mock.patch.object(lt, "PEER_SILENT_S", 1.0):
                w = lt.PersistentTcpWorker("Bob", "127.0.0.1", srv.getsockname()[1])
                gone = []
                w.disconnected.connect(lambda: gone.append(1))
                w.start()
                cli, _ = srv.accept()  # noi roi im lang, khong doc cung khong tra loi
                self.assertTrue(_pump_until(w.is_connected, 4.0))
                t0 = time.monotonic()
                self.assertGreater(w.send({"type": "X", "d": "0" * 6_000_000}), 0)
                self.assertLess(time.monotonic() - t0, 0.5)
                self.assertTrue(_pump_until(lambda: bool(gone), 8.0))
        finally:
            if w is not None:
                w.stop()
            if cli is not None:
                cli.close()
            srv.close()

    def test_29_files_keep_names_ack_and_warn(self):
        """H7 + M12: bao da gui chi khi may kia xac nhan, trung ten khong ghi de."""
        from hermex.core.qkd_engine import is_risky_file, safe_received_name, strip_invisible, unique_path
        self.assertEqual(safe_received_name("..\\..\\a/b.txt"), "b.txt")
        self.assertEqual(safe_received_name("CON.txt"), "_CON.txt")
        self.assertEqual(safe_received_name("..."), "tep_nhan.bin")
        self.assertTrue(is_risky_file("anh.png.EXE"))
        self.assertFalse(is_risky_file("anh.png"))
        self.assertEqual(strip_invisible("\u200b \u2060\n"), "")
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "a.txt"), "w").close()
            self.assertTrue(unique_path(d, "a.txt").endswith("a (2).txt"))
        a, b = self._pair()
        self.assertFalse(a.send_chat("\u200b\u200b", secure=False))
        self._make_key(a, b)
        ev_a, ev_b = [], []
        a.file_event.connect(ev_a.append)
        b.file_event.connect(ev_b.append)
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "hermex_qa_trung_ten.txt")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write("xin chao")
            for _ in range(2):
                self.assertTrue(a.send_secure_file(src))
            self.assertTrue(ev_a[0]["pending"])
            self.assertTrue(_pump_until(lambda: sum(e["kind"] == "delivered" for e in ev_a) == 2, 6.0))
        got = [e["path"] for e in ev_b if e["kind"] == "received"]
        self.assertEqual(len(set(got)), 2)
        for path in got:
            os.remove(path)

    def test_30_game_keys_pause_score_and_h2(self):
        """H4 + H5 + M8 + U9 + U10."""
        win = self._win()
        pg = win.pixel_game
        for b in pg.findChildren(QPushButton):
            if b.window() is win and b.parent() is not pg.coach_bar:
                self.assertEqual(b.focusPolicy() if b in (pg.btn_m_def, pg.btn_m_spy, pg.btn_m_hw) else Qt.FocusPolicy.NoFocus,
                                 Qt.FocusPolicy.NoFocus)
        win.tabs.setCurrentIndex(1)
        pg._set_defender_submode("endless")
        pg.start_defender_stage()
        # Phim mui ten van vao game du nut khac dang giu focus
        ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier)
        self.assertTrue(win.eventFilter(win.btn_start_bb84, ev))
        self.assertEqual(pg.arena.bob_basis, "x")
        win.tabs.setCurrentIndex(0)
        self.assertFalse(win.eventFilter(win.btn_start_bb84, ev))
        self.assertTrue(pg.arena.paused)
        win.tabs.setCurrentIndex(1)
        self.assertTrue(pg._cd_timer.isActive())  # dem nguoc roi choi tiep, khong dung hinh
        self.assertTrue(_pump_until(lambda: not pg.arena.paused, 5.0))
        pg._score = 70
        pg.reset_defender()
        self.assertEqual(win._game_high_scores[0]["score"], 70)
        pg._select_game_mode("hw")
        pg._set_hw_sub("h2")
        pg.arena.hw_bright_pct = 50.0
        for _ in range(60):
            pg._tick_h2()
        self.assertEqual(pg._hw_score_h2, 0)

    def test_31_eve_physics_matches_simulator(self):
        """H11 + M11: game, Mini-Lab va sa ban ao dung chung 1 cong thuc."""
        from hermex.core.qkd_engine import eve_expected, refine_eve_case
        from hermex.ui.pixel_game import PixelGameWidget
        random.seed(7)
        bench = VirtualBenchConfig()
        med = lambda **k: int(statistics.median(bench.compute_adc(**k) for _ in range(5)))
        dark = med(laser_on=False)
        pairs = {(x, y): [med(alice_angle=x, bob_angle=y) for _ in range(4)] for x in (0, 45, 90, 135) for y in (0, 45)}
        cal = compute_quick_calib_2d(pairs, dark)
        for deg in (0.0, 22.5, 45.0, 67.5, 90.0):
            bench.channel_item = f"eve_{deg}"
            err, light = [], []
            for _ in range(600):
                basis, bit = random.choice("+x"), random.randint(0, 1)
                bob_a = BOB_ANGLE_MAP[basis]
                got, norm, _blk = decode_bob_2d(med(alice_angle=ALICE_ANGLE_MAP[(basis, bit)], bob_angle=bob_a), bob_a, dark, cal)
                err.append(got != bit)
                if bit == 0:
                    light.append(norm)
            q, l = eve_expected(deg)
            self.assertAlmostEqual(q, 100.0 * sum(err) / len(err), delta=7.0)
            self.assertAlmostEqual(l, 100.0 * sum(light) / len(light), delta=4.0)
            self.assertEqual(PixelGameWidget._spy_qber_of(deg), q)
        case = {"code": "RED_EVE_22_5", "title": "goc khéo (~22,5)"}
        self.assertIs(refine_eve_case(case, {"ok": True, "angle_deg": 22.0}), case)
        self.assertNotIn("22,5", refine_eve_case(case, {"ok": True, "angle_deg": 45.0})["title"])

    def test_32_two_pc_mode_never_starts_solo(self):
        """H9 + H12 + M2 + U7: dang chon 2 may thi bao chua noi, khong am tham chay 1 may."""
        win = self._win()
        win.btn_link_lan.click()
        win.port_input.setText(str(_free_port()))
        win.btn_connect_lan.click()
        with mock.patch.object(win, "start_solo_sandbox") as solo:
            win._start_bb84_clicked()
            win.tabs.setCurrentIndex(2)
            win.chat_panel.input_edit.setText("alo")
            win.chat_panel._send_current_text()
            solo.assert_not_called()
        self.assertIsNotNone(win.ctrl.net)
        self.assertEqual(win.chat_panel.input_edit.text(), "alo")
        self.assertIn("máy Bob", win.chat_panel._last_note)
        win._set_hw_mode("real")
        self.assertEqual(win.kpi_l_sub.text(), "Bấm Đo sáng trước")
        win._set_hw_mode("virtual")
        self.assertEqual(win.kpi_l_sub.text(), "Máy tự đo khi tạo khóa")

    def test_33_manual_laser_goes_dark(self):
        """H8: Laser bat tay phai tat khi dong hop thoai hoac dong app."""
        from hermex.ui.calibration_wizard import CalibrationWizardDialog
        win = self._win()
        dlg = CalibrationWizardDialog(win.ctrl, win)
        win.ctrl.hw_mode, win.ctrl.com_port = "real", "COM99"
        win.ctrl.manual_laser_on = True
        with mock.patch("hermex.core.protocol_session.QuickHwTestWorker") as worker:
            worker.return_value.isRunning.return_value = False
            dlg.reject()
            self.assertEqual(worker.call_args[0][:4], ("COM99", "Alice", None, 0))
        self.assertFalse(win.ctrl.manual_laser_on)
        win.ctrl.hw_mode, win.ctrl._laser_off_worker = "virtual", None
        dlg.deleteLater()

        # Do cong COM nhanh du phong v1 tuyet doi khong nhay L:255
        from hermex.core import hardware as hw
        sent_cmds = []

        class FakeV1Ser:
            is_open = True

            def __init__(self):
                self._queue = []

            def reset_input_buffer(self):
                self._queue.clear()

            def write(self, data):
                sent_cmds.append(data)
                if data == b"VER\n":
                    self._queue.append(b"ERR:UNKNOWN\n")
                elif data == b"0\n":
                    self._queue.append(b"OK:0\n")
                elif data == b"L:0\n":
                    self._queue.append(b"LASER:0\n")

            def flush(self):
                pass

            def readline(self):
                return self._queue.pop(0) if self._queue else b""

            def close(self):
                self.is_open = False

        with mock.patch.object(hw, "open_serial_no_reset", return_value=FakeV1Ser()):
            role, ext = hw.probe_esp32_port("COM99")
        self.assertEqual((role, ext), ("alice", True))
        self.assertIn(b"L:0\n", sent_cmds)
        self.assertNotIn(b"L:255\n", sent_cmds)

        sent_cmds.clear()
        board = hw.SyncESP32Board("COM99")
        board._ser = FakeV1Ser()
        self.assertTrue(board._probe_laser_pwm())
        self.assertIn(b"L:0\n", sent_cmds)
        self.assertNotIn(b"L:255\n", sent_cmds)

    def test_34_chat_plain_text_fonts_and_memory(self):
        """M3 + M4 + M13 + M14 + U18."""
        from hermex.ui.theme import scale_inline_qss, set_font_scale_key
        win = self._win()
        chat = win.chat_panel
        win.tabs.setCurrentIndex(2)
        win.resize(1100, 700)
        for i in range(30):
            chat._on_chat_message({"direction": "in", "sender": "Bob", "text": f"<b>tin {i}</b>", "ts": "10:00", "mode": "plain"})
        _pump_until(lambda: False, 0.2)
        body = [l for l in chat.feed_host.findChildren(QLabel) if "tin 29" in l.text()][0]
        self.assertEqual(body.textFormat(), Qt.TextFormat.PlainText)
        sb = chat.scroll.verticalScrollBar()
        self.assertGreater(sb.maximum(), 0)
        self.assertEqual(sb.value(), sb.maximum())
        try:
            win._set_font_scale("large")
            self.assertIn("font-size: 13.2px", chat.key_pill.styleSheet())
            win._set_font_scale("small")
            win._set_font_scale("medium")
            self.assertIn("font-size: 11.5px", chat.key_pill.styleSheet())
            self.assertEqual(scale_inline_qss(scale_inline_qss("font-size: 10px;")), scale_inline_qss("font-size: 10px;"))
        finally:
            set_font_scale_key("medium")
        # Bat roi tat Gui ma hoa: nut cu phai het mau xanh
        chat._has_key = True
        chat._set_mode(True)
        chat._set_mode(False)
        self.assertEqual(chat.btn_secure.styleSheet(), "")
        self.assertNotIn("00e5a8", chat.btn_secure.palette().button().color().name())
        key = next(iter(win._completed_challenges))
        win._on_challenge_event(key)
        win._switch_role("Bob")
        win._save_current_role_settings()
        again = MainWindow(settings_path=self.settings)
        self._open.append(again)
        self.assertEqual(again.ctrl.role, "Bob")
        self.assertTrue(again._completed_challenges[key])

        a, b = self._pair()
        sent = []
        a.packet_emitted.connect(lambda d, m, _n: sent.append(m["type"]) if "TX" in d else None)
        for v in range(5, 60):
            a.sync_virtual_settings("classroom", "clean", laser_pwm=v)
        self.assertTrue(_pump_until(lambda: b.virtual_cfg.laser_pwm == 59, 3.0))
        self.assertEqual(sent.count("VIRTUAL_SYNC"), 1)

    def test_35_real_hw_mirror_spinbox_and_mode_badges(self):
        """Goc doi mat Bob, canh bao col_span_net am, het race repeat#2, nut do sang Alice, mui ten QSpinBox, badge 1/2 may."""
        import pathlib
        from hermex.core.calibration import (
            analyze_environment,
            bob_physical_angle,
            compute_adaptive_thresholds,
            get_bob_mirror,
            has_bad_calib_contrast,
        )
        from hermex.core.qkd_engine import DEFAULT_LASER_PWM
        from hermex.ui.calibration_wizard import CalibrationWizardDialog
        from hermex.ui.theme import build_hermex_qss

        # 1. Bob face-to-face short-travel mirror mapping (180 <-> 135)
        self.assertTrue(get_bob_mirror(None))
        self.assertEqual(bob_physical_angle(0, 0, True), 180)
        self.assertEqual(bob_physical_angle(45, 0, True), 135)
        self.assertEqual(bob_physical_angle(90, 0, True), 90)
        self.assertEqual(bob_physical_angle(135, 0, True), 45)
        self.assertEqual(bob_physical_angle(0, 0, False), 0)
        self.assertEqual(bob_physical_angle(45, 0, False), 45)
        self.assertEqual(bob_physical_angle(45, -2, True), 133)

        # 2. Negative col_span_net must warn loudly, never report clean room
        inv_cal = {
            "per_bob_angle": {
                "0": {"col_span_net": 2262.3, "i_ref_net": 2642.3, "leakage_pct": 14.4},
                "45": {"col_span_net": -269.3, "i_ref_net": 652.7, "leakage_pct": 141.3},
            }
        }
        ad = compute_adaptive_thresholds(4070.0, 6.3, inv_cal)
        self.assertNotIn("Phòng tối / Ánh sáng chuẩn", ad["env_label"])
        self.assertIn("45°", ad["rationale"])
        an = analyze_environment(4070.0, 6.3, inv_cal)
        self.assertEqual(an["grade"], "bad")
        self.assertIn("Đảo chiều Servo Bob", " ".join(an["tips"]))
        bad_msg = has_bad_calib_contrast(inv_cal)
        self.assertIsNotNone(bad_msg)
        self.assertIn("45°", bad_msg)
        self.assertIsNone(
            has_bad_calib_contrast({"per_bob_angle": {"0": {"col_span_net": 2000}, "45": {"col_span_net": 2500}}})
        )

        # 3. Latency repeat #2 waits for _on_alice_laser_done before sending next LAT_PROBE
        a, _b = self._pair()
        a.hw_mode = "real"
        a._lat_open()
        a._lat_idx = 1  # laser_off
        sent_types = []
        a._send_tcp = lambda p: sent_types.append(p.get("type"))
        fake_hw = mock.MagicMock()
        a.hw = fake_hw
        a._dispatch_latency("LAT_RESULT", {"probe": "laser_off", "ms": 500.0, "onset": 15.0})
        self.assertEqual(sent_types, [], "Repeat #2 must wait for laser settle before sending LAT_PROBE")
        fake_hw.enqueue_alice_laser.assert_called_once_with(0, a.laser_pwm, settle_s=0.70)
        a._on_alice_laser_done(0, a.laser_pwm)
        self.assertEqual(sent_types, ["LAT_PROBE"])
        a._lat_timer.stop()
        a._active_task = "idle"
        a.hw = None

        # 4. CalibrationWizardDialog on Alice real mode refuses Alice COM for LDR, hides presets, resets PWM to 5
        win = self._win()
        win._set_hw_mode("real")
        win._detected_bob_port = ""
        win.ctrl.com_port = "COM_ALICE"
        dlg = CalibrationWizardDialog(win.ctrl, win)
        self.assertTrue(dlg.preset_row_widget.isHidden())
        with mock.patch("hermex.ui.calibration_wizard.LiveLdrMonitorWorker") as live_w, \
             mock.patch("hermex.ui.calibration_wizard.DarkMeasureWorker") as dark_w:
            dlg._start_live()
            dlg._run_dark_measure()
            live_w.assert_not_called()
            dark_w.assert_not_called()
        self.assertEqual(dlg.adc_big.text(), "Cần bo Bob")
        self.assertEqual(dlg.dark_prog.format(), "Cần bo Bob")
        dlg.pwm_slider.setValue(200)
        dlg.chk_bob_mirror.setChecked(False)
        dlg._reset_defaults()
        self.assertEqual(dlg.pwm_slider.value(), DEFAULT_LASER_PWM)
        self.assertTrue(dlg.chk_bob_mirror.isChecked())
        dlg.close()
        dlg.deleteLater()

        # 5. Arrow icons & QSS rules (0px border-radius)
        sprites_dir = pathlib.Path(ROOT_DIR, "src", "hermex", "assets", "sprites")
        self.assertTrue((sprites_dir / "arrow_up.png").is_file())
        self.assertTrue((sprites_dir / "arrow_down.png").is_file())
        qss = build_hermex_qss("medium")
        for token in (
            "QSpinBox::up-arrow",
            "QSpinBox::down-arrow",
            "QComboBox::down-arrow",
            "#SegModeBtn",
            "#ModeChipSolo",
            "#ModeChipLan",
        ):
            self.assertIn(token, qss)

        # 6. Clear 1-PC vs 2-PC badges (including 2 real boards on 1 PC)
        win._set_hw_mode("virtual")
        win._set_link_mode("solo")
        self.assertIn("1 MÁY", win.mode_chip.text())
        self.assertIn("1 MÁY", win.link_mode_badge.text())
        win._set_link_mode("lan")
        self.assertIn("2 MÁY", win.mode_chip.text())
        self.assertIn("2 MÁY", win.link_mode_badge.text())
        win._set_hw_mode("real")
        win._detected_alice_port = "COM5"
        win._detected_bob_port = "COM6"
        win._on_ports_detected({"alice": "COM5", "bob": "COM6", "ports": ["COM5", "COM6"]})
        self.assertTrue(win.btn_link_solo.isEnabled())
        win._set_link_mode("solo")
        self.assertEqual(win.mode_chip.text(), "1 MÁY · 2 MẠCH")
        self.assertIn("2 mạch thật", win.link_mode_badge.text())

    def test_36_zero_gain_guard_and_real_round_speed(self):
        """Chong vong lap gom khoa 0 bit khi n_rounds nho, toi uu toc do cung goc & mac dinh mach that."""
        a, _b = self._pair()
        errs = []
        a.error_emitted.connect(errs.append)

        # 1. Zero-progress circuit breaker stops immediately when n_rounds < 64 yields 0 bits
        a.n_rounds = 32
        a._fill_origin = True
        a._fill_args = {"n_rounds": 32}
        a.last_channel_status = "GREEN"
        a._last_batch_added = 0
        a._zero_gain_streak = 1
        a._finish_batch("[Alice]")
        self.assertFalse(a._fill_origin)
        self.assertTrue(any("0 bit" in e for e in errs))

        # Stops after 2 consecutive 0-bit batches for larger n_rounds
        errs.clear()
        a.n_rounds = 80
        a._fill_origin = True
        a._fill_args = {"n_rounds": 80}
        a._last_batch_added = 0
        a._zero_gain_streak = 1
        a._finish_batch("[Alice]")
        self.assertTrue(a._fill_origin)  # 1st zero batch allowed
        a._refill_pending = False
        a._zero_gain_streak = 2
        a._finish_batch("[Alice]")
        self.assertFalse(a._fill_origin)
        self.assertTrue(any("0 bit" in e for e in errs))

        # 2. Same-angle fast path on real Alice & Bob
        a.hw_mode = "real"
        a.timing = {
            "alice_settle_ms": 350,
            "laser_settle_ms": 560,
            "laser_on_ms": 90,
            "laser_off_ms": 560,
            "wait_ms": 1150,
            "source": "measured",
        }
        a.wait_ms = 1150
        a.n_rounds = 2
        a.alice_angles = [45, 45]
        a._last_alice_angle = 45
        fake_hw = mock.MagicMock()
        a.hw = fake_hw
        a._alice_start_next_round(1)
        fake_hw.enqueue_alice_angle.assert_called_once_with(1, 45, settle_s=0.02)

        a.bob_angles = [0, 0]
        a._last_bob_angle = 0
        a.n_samples = 5
        fake_hw.reset_mock()
        a._bob_on_round_ready(1, None, dark_first=True)
        _, kwargs = fake_hw.enqueue_bob_move_and_dark.call_args
        self.assertEqual(fake_hw.enqueue_bob_move_and_dark.call_args[0][2], 680)  # off_ms + 120
        self.assertEqual(kwargs.get("n_samples"), 3)

        # Fast Laser-ON mode (dark_first=False): Alice 0.12s diff-angle, Bob 260ms diff-angle
        a._session_dark_diff = False
        a.alice_angles = [0, 90]
        a._last_alice_angle = 0
        fake_hw.reset_mock()
        a._alice_start_next_round(1)
        fake_hw.enqueue_alice_angle.assert_called_once_with(1, 90, settle_s=0.12)

        a.bob_angles = [0, 45]
        a._last_bob_angle = 0
        fake_hw.reset_mock()
        a._bob_on_round_ready(1, None, dark_first=False)
        self.assertEqual(fake_hw.enqueue_bob_measure.call_args[0][2], 260)
        a.hw = None

        # _begin_alice_bb84 must turn Laser ON before Round 0 when per_round_dark_diff=False
        a.per_round_dark_diff = False
        a.laser_pwm = 5
        fake_hw_init = mock.MagicMock()
        fake_hw_init.supports_laser_pwm = True
        sent_before = []
        a._send_tcp = lambda p: sent_before.append((p.get("type"), fake_hw_init.enqueue_alice_laser.called))

        def _fake_ensure(cb):
            a.hw = fake_hw_init
            cb()

        with mock.patch.object(a, "_ensure_hw_started", side_effect=_fake_ensure):
            a._begin_alice_bb84(new_key=True, gather=True)
        fake_hw_init.enqueue_alice_laser.assert_called_once_with(-1, 5, settle_s=0.20)
        self.assertTrue(sent_before and sent_before[0] == ("SESSION_INIT", True))
        a.cancel_active_task()
        a.hw = None
        a.per_round_dark_diff = True

        # 3. 64-round real-hardware defaults (64 rounds, 16-bit key target, dark_diff OFF) and restore on virtual
        win = self._win()
        win._set_hw_mode("virtual")
        win._set_ui_mode("learn")
        self.assertFalse(win.fact_card.isHidden())
        win._set_ui_mode("lab")
        self.assertTrue(win.fact_card.isHidden())
        win._set_ui_mode("learn")
        win.nbits_spin.setValue(32)
        win.keybits_spin.setValue(128)
        win._set_hw_mode("real")
        self.assertEqual(win.nbits_spin.value(), 64)
        self.assertEqual(win.keybits_spin.value(), 16)
        self.assertFalse(win.chk_dark_diff.isChecked())
        self.assertFalse(win.ctrl.per_round_dark_diff)
        win._set_hw_mode("virtual")
        self.assertEqual(win.nbits_spin.value(), 240)
        self.assertEqual(win.keybits_spin.value(), 128)
        self.assertTrue(win.chk_dark_diff.isChecked())

        # 4. RED (Eve) revokes active key + stashes prior GREEN bits; "Tiep tuc" restores matching pool
        a.key_pool = [1, 0, 1, 1]
        a.session_key_bits = [0, 1]
        a._session_fill = True
        a._revoke_key("Eve", preserve_resume=True)
        self.assertEqual(a.session_key_bits, [])
        self.assertEqual(a.key_pool, [])
        self.assertTrue(a.has_resume_pool())

        _b.key_pool = [1, 0, 1, 1]
        _b._session_fill = True
        _b._revoke_key("Eve", preserve_resume=True)
        self.assertTrue(_b.has_resume_pool())

        # UI shows "Tiep tuc" button on RED / YELLOW and hides on GREEN
        win.ctrl._resume_pool = [1, 0, 1, 1]
        win._on_channel_result({"status": "RED", "qber": 20.0, "mean_l": 0.76, "title": "Eve"})
        self.assertFalse(win.btn_resume_bb84.isHidden())
        self.assertIn("4 bit", win.btn_resume_bb84.toolTip())
        win._on_channel_result({"status": "YELLOW", "qber": 0.0, "mean_l": 0.1, "title": "Vat can"})
        self.assertFalse(win.btn_resume_bb84.isHidden())
        win._on_channel_result({"status": "GREEN", "qber": 0.0, "mean_l": 0.95, "title": "Sach"})
        self.assertTrue(win.btn_resume_bb84.isHidden())
        win.ctrl._resume_pool = []

        # Resume transfers clean pool and clears _resume_pool on both Alice & Bob
        a._begin_alice_bb84(new_key=True, gather=True, resume_pool=True)
        self.assertEqual(a.key_pool, [1, 0, 1, 1])
        self.assertFalse(a.has_resume_pool())
        _b._bob_on_session_init({
            "sid": "r1", "n_rounds": 8, "wait_ms": 200, "t_q": 15.0, "t_l": 0.78,
            "fill": True, "new_key": False, "resume_pool": True,
        })
        self.assertEqual(_b.key_pool, [1, 0, 1, 1])
        self.assertFalse(_b.has_resume_pool())
        a.cancel_active_task()
        _b.cancel_active_task()

        # 5. Default 60 FPS app-wide (30 FPS opt-in) & clean res_strip
        self.assertFalse(win.act_low_power.isChecked())
        self.assertEqual(win.bench_2d._timer.interval(), 16)
        self.assertEqual(win.pixel_game.arena._timer.interval(), 16)
        self.assertEqual(win.chat_panel.aes_viz.canvas._timer.interval(), 16)
        win._toggle_low_power_fps(True, save=False)
        self.assertEqual(win.bench_2d._timer.interval(), 33)
        self.assertEqual(win.pixel_game.arena._timer.interval(), 33)
        self.assertEqual(win.chat_panel.aes_viz.canvas._timer.interval(), 33)
        win._toggle_low_power_fps(False, save=False)
        self.assertEqual(win.bench_2d._timer.interval(), 16)
        self.assertEqual(win.pixel_game.arena._timer.interval(), 16)
        self.assertEqual(win.chat_panel.aes_viz.canvas._timer.interval(), 16)
        self.assertFalse(hasattr(win, "btn_goto_game"))

    def test_37_intermittent_obstacle_role_hiding_busy_lock_and_quick_send(self):
        """Phan biet che tay ngat quang vs Eve, an nut theo vai, khoa nut khi ban, game click/W, Khoa tuc thi."""
        import math
        from hermex.core.qkd_engine import analyze_obstacle_bursts, classify_channel, identify_channel_case
        from hermex.ui.calibration_wizard import CalibrationWizardDialog

        # 1. Intermittent hand blocks (5s + 3-4s) -> YELLOW (not false RED)
        def _sim_64(item: str, block_ranges=(), seed: int = 11):
            rng = random.Random(seed)
            n = 64
            a_bits = [rng.randint(0, 1) for _ in range(n)]
            a_bases = [rng.choice(["+", "x"]) for _ in range(n)]
            b_bases = [rng.choice(["+", "x"]) for _ in range(n)]
            b_bits, b_l, b_blk = [], [], []
            for r in range(n):
                is_hand = any(lo <= r < hi for lo, hi in block_ranges)
                if is_hand:
                    nl = rng.uniform(0.0, 0.03)
                    bit = 1 if b_bases[r] == "+" else 0  # dark -> opposite bit for 0/45
                    if b_bases[r] in ("+", "x"):
                        bit = 1
                elif item == "clean":
                    nl = rng.uniform(0.88, 1.0) if a_bases[r] == b_bases[r] and a_bits[r] == 0 else (
                        rng.uniform(0.0, 0.04) if a_bases[r] == b_bases[r] else rng.uniform(0.42, 0.58)
                    )
                    bit = a_bits[r] if a_bases[r] == b_bases[r] else rng.randint(0, 1)
                elif item == "plastic":
                    nl = rng.uniform(0.80, 0.90) if a_bases[r] == b_bases[r] and a_bits[r] == 0 else (
                        rng.uniform(0.0, 0.04) if a_bases[r] == b_bases[r] else rng.uniform(0.38, 0.52)
                    )
                    bit = a_bits[r] if a_bases[r] == b_bases[r] else rng.randint(0, 1)
                else:
                    # Physical Malus 2-filter Eve transmission
                    deg = float(item.split("_")[1])
                    aa = ALICE_ANGLE_MAP[(a_bases[r], a_bits[r])]
                    ba = BOB_ANGLE_MAP[b_bases[r]]
                    leak = 0.035
                    t1 = leak + (1.0 - leak) * math.cos(math.radians(aa - deg)) ** 2
                    t2 = leak + (1.0 - leak) * math.cos(math.radians(deg - ba)) ** 2
                    nl = max(0.0, 0.91 * t1 * t2 + rng.gauss(0.0, 0.02))
                    bit = 0 if nl >= 0.33 else 1
                b_bits.append(bit)
                b_l.append(round(nl, 4))
                b_blk.append(int(nl < 0.24))
            a_s, b_s, matched = sift_keys(a_bases, b_bases, a_bits, b_bits)
            bl_s = [b_l[i] for i in matched]
            random.seed(seed)
            met = calculate_qber_and_L(a_s, b_s, bl_s, sample_ratio=0.30)
            s_idx = list(met["sample_indices"])
            a_samp = [a_s[i] for i in s_idx]
            b_samp = [b_s[i] for i in s_idx]
            l_samp = [bl_s[i] for i in s_idx]
            burst = analyze_obstacle_bursts(
                b_l, a_samp, b_samp, l_samp, matched, s_idx,
                t_q=15.0, t_l=0.78, t_block_l=0.24, bob_bases_all=b_bases,
            )
            st, _ = classify_channel(
                float(met["qber_percent"]), float(met["mean_L_bit0"]),
                sum(b_blk) / n, t_q=15.0, t_l=0.78, t_block_l=0.24,
                obstacle_burst=burst,
            )
            case = identify_channel_case(
                st, float(met["qber_percent"]), float(met["mean_L_bit0"]),
                sum(b_blk) / n, 15.0, 0.78, obstacle_burst=burst,
            )
            return st, case, met, burst

        # 5s (~7 rounds) + rest + 3-4s (~5 rounds) = 12/64 = 18.75% blocked
        st_int, case_int, met_int, b_int = _sim_64("clean", block_ranges=((8, 15), (28, 33)), seed=42)
        self.assertEqual(st_int, "YELLOW", f"intermittent hand got {st_int} met={met_int} burst={b_int}")
        self.assertIn("ngắt quãng", case_int["title"])

        # Single brief hand block (5 rounds dark) -> YELLOW
        st_br, _c, _m, b_br = _sim_64("clean", block_ranges=((14, 19),), seed=19)
        self.assertEqual(st_br, "YELLOW", f"brief hand got {st_br} burst={b_br}")

        # Clean & plastic must stay GREEN (no false YELLOW)
        for seed in (1, 3, 4, 5, 8):
            self.assertEqual(_sim_64("clean", seed=seed)[0], "GREEN")
            self.assertEqual(_sim_64("plastic", seed=seed)[0], "GREEN")

        # Real nonlinear LM393 clean channel: unmatched 45 deg rounds drop to 0.10-0.16
        # (blocked_ratio ~0.44, matching real COM6/COM7 logs) -> MUST stay GREEN!
        for seed in range(10):
            rng = random.Random(100 + seed)
            n = 64
            a_bits = [rng.randint(0, 1) for _ in range(n)]
            a_bases = [rng.choice(["+", "x"]) for _ in range(n)]
            b_bases = [rng.choice(["+", "x"]) for _ in range(n)]
            b_bits, b_l, b_blk = [], [], []
            for r in range(n):
                aa = ALICE_ANGLE_MAP[(a_bases[r], a_bits[r])]
                ba = BOB_ANGLE_MAP[b_bases[r]]
                d = abs(aa - ba) % 180
                if d == 0:
                    nl = max(0.82, min(1.0, 0.96 + rng.gauss(0.0, 0.03)))
                    bit = 0
                elif d == 90:
                    nl = max(0.01, min(0.09, 0.04 + rng.gauss(0.0, 0.02)))
                    bit = 1
                else:
                    # Unmatched cos^2(45 deg) reads dark on nonlinear LM393 LDR (0.09-0.17)
                    nl = max(0.09, min(0.17, 0.125 + rng.gauss(0.0, 0.02)))
                    bit = rng.randint(0, 1)
                b_bits.append(bit)
                b_l.append(round(nl, 4))
                b_blk.append(int(nl < 0.23))
            a_s, b_s, matched = sift_keys(a_bases, b_bases, a_bits, b_bits)
            bl_s = [b_l[i] for i in matched]
            random.seed(100 + seed)
            met = calculate_qber_and_L(a_s, b_s, bl_s, sample_ratio=0.25)
            s_idx = list(met["sample_indices"])
            burst = analyze_obstacle_bursts(
                b_l, [a_s[i] for i in s_idx], [b_s[i] for i in s_idx],
                [bl_s[i] for i in s_idx], matched, s_idx,
                t_q=13.0, t_l=0.80, t_block_l=0.23, bob_bases_all=b_bases,
            )
            st_nl, _ = classify_channel(
                float(met["qber_percent"]), float(met["mean_L_bit0"]),
                sum(b_blk) / n, t_q=13.0, t_l=0.80, t_block_l=0.23,
                obstacle_burst=burst,
            )
            self.assertEqual(st_nl, "GREEN", f"nonlinear clean seed={seed} got {st_nl} burst={burst} met={met}")

        # Exact measured COM6/COM7 8-pair optical table (with Bob 0 deg leakage 27.3%)
        real_table = {
            (0, 0): 1.045, (45, 0): 1.057, (90, 0): 0.270, (135, 0): 0.092,
            (0, 45): 0.820, (45, 45): 0.979, (90, 45): 0.817, (135, 45): 0.023,
        }
        for seed in range(50):
            rng = random.Random(300 + seed)
            n = 64
            ab = [rng.randint(0, 1) for _ in range(n)]
            abas = [rng.choice(["+", "x"]) for _ in range(n)]
            bbas = [rng.choice(["+", "x"]) for _ in range(n)]
            bl = [max(0.0, real_table[(ALICE_ANGLE_MAP[(abas[r], ab[r])], BOB_ANGLE_MAP[bbas[r]])] + rng.gauss(0.0, 0.025)) for r in range(n)]
            bb = [0 if x >= 0.55 else 1 for x in bl]
            a_s, b_s, matched = sift_keys(abas, bbas, ab, bb)
            bl_s = [bl[i] for i in matched]
            random.seed(300 + seed)
            met = calculate_qber_and_L(a_s, b_s, bl_s, sample_ratio=0.25)
            s_idx = list(met["sample_indices"])
            burst = analyze_obstacle_bursts(
                bl, [a_s[i] for i in s_idx], [b_s[i] for i in s_idx],
                [bl_s[i] for i in s_idx], matched, s_idx,
                t_q=12.0, t_l=0.81, t_block_l=0.22, bob_bases_all=bbas,
            )
            self.assertFalse(burst["strong_burst"], f"COM6/COM7 clean seed={seed} hit strong_burst={burst}")
        for seed in range(20):
            rng = random.Random(400 + seed)
            n = 64
            ab = [rng.randint(0, 1) for _ in range(n)]
            abas = [rng.choice(["+", "x"]) for _ in range(n)]
            bbas = [rng.choice(["+", "x"]) for _ in range(n)]
            bl, bb = [], []
            for r in range(n):
                if (8 <= r < 15) or (28 <= r < 33):
                    nl = rng.uniform(0.0, 0.025)
                    bit = 1
                else:
                    nl = max(0.0, real_table[(ALICE_ANGLE_MAP[(abas[r], ab[r])], BOB_ANGLE_MAP[bbas[r]])] + rng.gauss(0.0, 0.025))
                    bit = 0 if nl >= 0.55 else 1
                bl.append(nl)
                bb.append(bit)
            a_s, b_s, matched = sift_keys(abas, bbas, ab, bb)
            bl_s = [bl[i] for i in matched]
            random.seed(400 + seed)
            met = calculate_qber_and_L(a_s, b_s, bl_s, sample_ratio=0.25)
            s_idx = list(met["sample_indices"])
            burst = analyze_obstacle_bursts(
                bl, [a_s[i] for i in s_idx], [b_s[i] for i in s_idx],
                [bl_s[i] for i in s_idx], matched, s_idx,
                t_q=12.0, t_l=0.81, t_block_l=0.22, bob_bases_all=bbas,
            )
            st_h, _ = classify_channel(
                float(met["qber_percent"]), float(met["mean_L_bit0"]),
                sum(1 for x in bl if x < 0.22) / n, t_q=12.0, t_l=0.81, t_block_l=0.22,
                obstacle_burst=burst,
            )
            self.assertEqual(st_h, "YELLOW", f"COM6/COM7 hand seed={seed} got {st_h} burst={burst} met={met}")

        # Eve 0/22.5/45/67.5 with balanced sample must NEVER turn into YELLOW
        def _sim_eve_balanced(item: str, seed: int = 11):
            rng = random.Random(seed)
            n = 96
            a_bits = [rng.randint(0, 1) for _ in range(n)]
            a_bases = [rng.choice(["+", "x"]) for _ in range(n)]
            b_bases = [rng.choice(["+", "x"]) for _ in range(n)]
            b_bits, b_l, b_blk = [], [], []
            deg = float(item.split("_")[1])
            for r in range(n):
                aa = ALICE_ANGLE_MAP[(a_bases[r], a_bits[r])]
                ba = BOB_ANGLE_MAP[b_bases[r]]
                leak = 0.035
                t1 = leak + (1.0 - leak) * math.cos(math.radians(aa - deg)) ** 2
                t2 = leak + (1.0 - leak) * math.cos(math.radians(deg - ba)) ** 2
                nl = max(0.0, 0.91 * t1 * t2 + rng.gauss(0.0, 0.02))
                bit = 0 if nl >= 0.33 else 1
                b_bits.append(bit)
                b_l.append(round(nl, 4))
                b_blk.append(int(nl < 0.24))
            a_s, b_s, matched = sift_keys(a_bases, b_bases, a_bits, b_bits)
            bl_s = [b_l[i] for i in matched]
            random.seed(seed)
            met = calculate_qber_and_L(a_s, b_s, bl_s, sample_ratio=0.50)
            s_idx = list(met["sample_indices"])
            burst = analyze_obstacle_bursts(
                b_l, [a_s[i] for i in s_idx], [b_s[i] for i in s_idx],
                [bl_s[i] for i in s_idx], matched, s_idx,
                t_q=15.0, t_l=0.78, t_block_l=0.24, bob_bases_all=b_bases,
            )
            st, _ = classify_channel(
                float(met["qber_percent"]), float(met["mean_L_bit0"]),
                sum(b_blk) / n, t_q=15.0, t_l=0.78, t_block_l=0.24,
                obstacle_burst=burst,
            )
            return st, met, burst

        for eve_item in ("eve_0", "eve_22.5", "eve_45", "eve_67.5"):
            for seed in (3, 7, 13):
                st_e, me, be = _sim_eve_balanced(eve_item, seed=seed)
                self.assertEqual(st_e, "RED", f"{eve_item} seed={seed} got {st_e} met={me} burst={be}")

        # 2. Role-based hiding & comprehensive busy lockout
        win = self._win()
        win._set_hw_mode("real")
        win._detected_bob_port = ""
        win._switch_role("Alice", save=False)
        win._set_hw_mode("real")
        win._set_ui_mode("lab")
        self.assertFalse(win.lab_pwm_container.isHidden())
        self.assertFalse(win.chk_dark_diff.isHidden())
        wiz_a = CalibrationWizardDialog(win.ctrl, win)
        self.assertTrue(wiz_a.c1_card.isHidden())
        self.assertTrue(wiz_a.c2_card.isHidden())
        self.assertFalse(wiz_a.laser_card.isHidden())
        wiz_a.close()
        wiz_a.deleteLater()

        win._switch_role("Bob", save=False)
        win._set_hw_mode("real")
        win._set_ui_mode("lab")
        self.assertTrue(win.lab_pwm_container.isHidden())
        self.assertTrue(win.chk_dark_diff.isHidden())
        wiz_b = CalibrationWizardDialog(win.ctrl, win)
        self.assertTrue(wiz_b.laser_card.isHidden())
        self.assertFalse(wiz_b.c1_card.isHidden())
        wiz_b.close()
        wiz_b.deleteLater()

        win._on_busy_changed(True, "BB84")
        for w in (
            win.btn_role_alice,
            win.btn_role_bob,
            win.btn_link_lan,
            win.btn_connect_lan,
            win.btn_sensor_tune,
            win.btn_flash_esp,
            win.lab_params_box,
        ):
            self.assertFalse(w.isEnabled(), f"{w.objectName()} should be disabled while busy")
        self.assertFalse(win.act_calib.isEnabled())
        self.assertFalse(win.act_flash.isEnabled())
        self.assertTrue(win.btn_stop.isEnabled())
        win._on_busy_changed(False, "")
        self.assertTrue(win.btn_role_alice.isEnabled())
        self.assertTrue(win.btn_sensor_tune.isEnabled())
        self.assertFalse(win.btn_link_solo.isEnabled())  # single real board stays disabled
        self.assertFalse(win.btn_stop.isEnabled())

        # 3. Game upgrades: snappier countdown, click/W toggle, click Eve, NoFocus
        win._switch_role("Alice", save=False)
        win._set_hw_mode("virtual")
        win._set_ui_mode("learn")
        win.tabs.setCurrentIndex(1)
        pg = win.pixel_game
        self.assertEqual(pg._cd_timer.interval(), 380)
        for btn in (pg.btn_plus, pg.btn_cross, pg.btn_slow, pg.btn_scan_eve):
            self.assertEqual(btn.focusPolicy(), Qt.FocusPolicy.NoFocus)
        pg.start_defender_stage()
        pg.arena.paused = False
        b0 = pg.arena.bob_basis
        pg.handle_key(Qt.Key.Key_W)
        self.assertNotEqual(pg.arena.bob_basis, b0)
        pg.arena.canvas_toggle_bob.emit()
        self.assertEqual(pg.arena.bob_basis, b0)
        pg.trigger_eve_sneak()
        pg.arena.canvas_click_eve.emit()
        self.assertFalse(pg._eve_sneak_active)

        # H1 dedicated mode & stray-result guard
        pg._select_game_mode("hw")
        pg._set_hw_sub("h1")
        self.assertEqual(pg.arena.mode, "hw_h1")
        self.assertFalse(pg._hw_h1_awaiting)
        prev_h1_txt = pg.h1_lbl.text()
        pg._on_real_channel_result({"status": "RED", "qber": 42.0, "mean_l": 0.45})
        self.assertEqual(pg.h1_lbl.text(), prev_h1_txt)
        self.assertEqual(pg._hw_def_pts, 0)

        # 4. Chat "Khoa tuc thi" (real mini BB84 on send: clean sends & restores target, Eve blocks!)
        win._on_ports_detected({"alice": "COM6", "bob": "COM7", "ports": ["COM6", "COM7"]})
        self.assertEqual(win.ctrl.hw_mode, "virtual")
        win._set_link_mode("solo")
        win._select_scenario("clean")
        win.tabs.setCurrentIndex(2)
        chat = win.chat_panel
        chat._set_quick_key_mode(True)
        self.assertEqual(chat.send_btn.text(), "Khóa && Gửi")
        orig_target = win.ctrl.key_target_bits
        got_msgs = []
        win.ctrl.chat_message.connect(got_msgs.append)

        chat.input_edit.setText("Chao giam khao!")
        chat._send_current_text()
        self.assertTrue(
            _pump_until(lambda: any(m.get("direction") == "out" and m.get("mode") == "secure" and "Chao giam khao!" in m.get("text", "") for m in got_msgs), 12.0),
            f"Quick key send failed, msgs={got_msgs}",
        )
        self.assertEqual(chat.input_edit.text(), "")
        self.assertEqual(win.ctrl.key_target_bits, orig_target)

        # Now switch inline scenario to Eve 22.5 -> must block sending & preserve message text!
        win._select_scenario("eve_22.5")
        win.ctrl._revoke_key("test reset")
        got_msgs.clear()
        chat.input_edit.setText("Bi mat khong duoc lo!")
        chat._send_current_text()
        self.assertTrue(
            _pump_until(lambda: chat.aes_viz.canvas._mode == "blocked", 12.0),
            "Eve 22.5 did not block quick-key send!",
        )
        self.assertEqual(chat.input_edit.text(), "Bi mat khong duoc lo!")
        self.assertEqual(win.ctrl.session_key_bits, [])
        self.assertFalse(any(m.get("direction") == "out" for m in got_msgs))
        self.assertEqual(win.ctrl.key_target_bits, orig_target)

    def test_38_diagnostic_logger_and_ui_toggle(self):
        """HermexLogger luon ghi .txt day du ke ca khi tat hien thi tren UI, co loc theo nhom."""
        import shutil
        from hermex.core.app_logger import HermexLogger

        tmp_dir = tempfile.mkdtemp(prefix="hermex_log_test_")
        try:
            lg = HermexLogger(role="alice", log_dir=tmp_dir, enable_file=True)
            self.assertIsNotNone(lg.file_path)
            self.assertTrue(os.path.isfile(lg.file_path))
            lg.log("SYS", "khoi dong thu")
            lg.log("SET", "pwm=5 wait_ms=600")
            lg.log("HW", "COM6 ok", verbose=True)
            lg.log("ERR", "loi thu nghiem", level="ERROR")
            lg.close()
            with open(lg.file_path, "r", encoding="utf-8") as fh:
                content = fh.read()
            for tok in ("HERMEX DIAGNOSTIC LOG", "[SYS] khoi dong thu", "[SET] pwm=5", "[HW] COM6 ok", "[ERROR] [ERR] loi thu nghiem"):
                self.assertIn(tok, content)

            win = self._win()
            win._toggle_logs_tab(True)
            win.logger = HermexLogger(role="alice", log_dir=tmp_dir, enable_file=True)
            win.logger.add_listener(win._on_logger_line)
            log_path = win.logger.file_path
            win.btn_toggle_log_ui.setChecked(False)
            win._toggle_log_ui_display(False)
            before_ui = win.log_console.toPlainText()
            before_pkt = win.packet_console.toPlainText()
            win._append_log("Su kien khi tat UI")
            win._append_packet("-> TX", {"type": "PING"}, 18)
            self.assertEqual(win.log_console.toPlainText(), before_ui)
            self.assertEqual(win.packet_console.toPlainText(), before_pkt)
            with open(log_path, "r", encoding="utf-8") as fh:
                disk_txt = fh.read()
            self.assertIn("Su kien khi tat UI", disk_txt)
            self.assertIn("PING", disk_txt)

            win._append_log("[Lỗi] Loi gia lap ERR")
            win.btn_toggle_log_ui.setChecked(True)
            win._toggle_log_ui_display(True)
            idx_err = win.log_cat_combo.findData("ERR")
            win.log_cat_combo.setCurrentIndex(idx_err)
            shown = win.log_console.toPlainText()
            self.assertIn("Loi gia lap ERR", shown)
            self.assertNotIn("Su kien khi tat UI", shown)
            win.logger.close()
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)

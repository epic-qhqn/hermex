"""Bo kiem thu tich hop toan dien Hermex Studio v3 (3D OpenGL + SVG + Malus + 2 tram LAN TCP/UDP + GUI 3 tab)."""
import json
import os
import random
import sys
import tempfile
import time
import unittest

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QCoreApplication, QEventLoop, QTimer
from PyQt6.QtWidgets import QApplication

from Hermex_app.core.calibration import analyze_environment, compute_quick_calib_2d, decode_bob_2d
from Hermex_app.core.hardware import VirtualBenchConfig
from Hermex_app.core.lan_transport import (
    LanDiscoveryBroadcaster,
    LanDiscoveryListener,
    run_lan_diagnostics,
)
from Hermex_app.core.protocol_session import HermexSessionController
from Hermex_app.core.qkd_engine import (
    ALICE_ANGLE_MAP,
    BOB_ANGLE_MAP,
    calculate_qber_and_L,
    classify_channel,
    decrypt_text_aes_gcm,
    encrypt_text_aes_gcm,
    identify_channel_case,
    sift_keys,
)
from Hermex_app.ui.circuit_viewer import CircuitDiagramsDialog
from Hermex_app.ui.help_coach import StemMiniLabDialog
from Hermex_app.ui.main_window import MainWindow
from Hermex_app.ui.optical_bench_3d import Model3DInspectorDialog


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
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def test_01_3d_exports_integrity(self):
        app_json = os.path.join(ROOT_DIR, "Hermex_app", "assets", "hermex_model_3d.json")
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

        bob_chats = []
        alice_chats = []
        bob_files = []
        bob.chat_message.connect(bob_chats.append)
        alice.chat_message.connect(alice_chats.append)
        bob.file_event.connect(bob_files.append)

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
            alice.start_bb84_session(n_rounds=64, wait_ms=200, n_samples=3, t_q=15.0, t_l=0.78)
            self.assertTrue(
                _pump_until(lambda: bool(alice.session_key_bits) and bool(bob.session_key_bits) and not alice.is_busy() and not bob.is_busy(), timeout_s=14.0),
                "BB84 clean did not produce active key",
            )
            self.assertEqual(alice.session_key_fp, bob.session_key_fp, "Alice & Bob key fingerprints mismatch!")
            self.assertTrue(alice.per_round_dark_diff)
            self.assertEqual(len(bob.bob_dark_adcs), 64, "Per-round ADC_dark count mismatch!")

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
        finally:
            alice.disconnect_lan()
            bob.disconnect_lan()

    def test_05_lan_diagnostics_and_gui_smoke(self):
        diag = run_lan_diagnostics("Alice", "0.0.0.0", 5099)
        self.assertIn("checks", diag)
        self.assertIn("firewall_ps_command", diag)

        diag_dir = os.path.join(ROOT_DIR, "Hermex_app", "assets", "diagrams")
        expected_svgs = [
            "hermex-so-do-khoi.svg",
            "hermex-tram-alice-di-day.svg",
            "hermex-tram-bob-di-day.svg",
            "hermex-so-do-han-day-minh-hoa.svg",
        ]
        for fname in expected_svgs:
            self.assertTrue(os.path.isfile(os.path.join(diag_dir, fname)), f"Missing SVG diagram: {fname}")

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

            win.btn_role_bob.click()
            QCoreApplication.processEvents()
            self.assertEqual(win.backdrop._bg.upper(), "#1F2FBF")

            # Bat Tab Nhat ky ky thuat qua action trong Menu Ky thuat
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
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            settings_tmp = tf.name
        try:
            win = MainWindow(initial_role="alice", settings_path=settings_tmp, initial_mode="learn")
            win.show()
            win.tabs.setCurrentIndex(1)
            QCoreApplication.processEvents()

            gc = win.game_ctrl
            gc.start_current_level()
            # Test chong chap 50/50 khi lech co so & bat dung bit khi trung co so
            gc.select_bob_basis("+")
            gc._on_photon_hit_bob(45, "x", 0, False)
            self.assertEqual(gc.bits_caught, 0)
            for _ in range(8):
                gc._on_photon_hit_bob(0, "+", 0, False)
            self.assertEqual(gc.phase, "inspect")
            gc.submit_verdict("GREEN")
            self.assertEqual(gc.phase, "result")
            self.assertEqual(gc.hearts, 3)
            self.assertGreater(gc.score, 100)

            # Test Man 4 Bay diem mu Eve 22.5
            gc.level_idx = 3
            from Hermex_app.ui.bb84_game import CAMPAIGN_LEVELS
            gc.active_spec = CAMPAIGN_LEVELS[3]
            gc.start_current_level()
            gc._enter_inspect_phase()
            gc.submit_verdict("GREEN")  # Sap bay 22.5!
            self.assertEqual(gc.hearts, 2)

            # Choi lai man 4 va tom dung Eve
            gc.start_current_level()
            gc._enter_inspect_phase()
            gc.submit_verdict("RED")
            self.assertEqual(gc.hearts, 2)

            # Test Solo 1-click sandbox (1 cua so tu ghep LAN noi bo)
            win.tabs.setCurrentIndex(0)
            win.start_solo_sandbox()
            self.assertTrue(_pump_until(lambda: win.ctrl.is_connected(), timeout_s=5.0))
            win.close()
        finally:
            if os.path.isfile(settings_tmp):
                os.remove(settings_tmp)


if __name__ == "__main__":
    unittest.main(verbosity=2)

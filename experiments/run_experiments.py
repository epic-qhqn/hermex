#!/usr/bin/env python3
"""Cong cu dong lenh thu thap du lieu thi nghiem phan cung (TN0-TN5)."""

import argparse
import csv
import json
import math
import os
import platform
import random
import statistics
import subprocess
import sys
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import serial
import serial.tools.list_ports

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CALIB_PATH = os.path.join(ROOT_DIR, "calib_2d.json")
DEFAULT_DATA_DIR = os.path.join(ROOT_DIR, "data")

# Cho phep import module noi bo trong legacy/pyqt6/ khi kiem thu TN5 (Parity + SHA-256 + AES)
PYQT_DIR = os.path.join(ROOT_DIR, "legacy", "pyqt6")
if PYQT_DIR not in sys.path:
    sys.path.insert(0, PYQT_DIR)

CSV_FIELDS = [
    "round",
    "alice_basis",
    "alice_bit",
    "alice_angle",
    "bob_basis",
    "bob_angle",
    "adc_median",
    "wait_ms",
    "bob_bit",
    "matched",
    "is_blocked",
    "norm_L",
]

MALUS_ANGLES = list(range(0, 181, 15))  # 13 goc -> 13 x 13 = 169 cap
BB84_ALICE_MAP = {("+", 0): 0, ("+", 1): 90, ("x", 0): 45, ("x", 1): 135}
BB84_ANGLE_TO_PAIR = {0: ("+", 0), 90: ("+", 1), 45: ("x", 0), 135: ("x", 1)}
BB84_BOB_ANGLES = {"+": 0, "x": 45}


class BoardConn:
    """Ket noi dong bo toi 1 board ESP32-C3 (Alice hoac Bob)."""

    def __init__(self, ser: serial.Serial, role: str, supports_f1: bool = False):
        self.ser = ser
        self.role = role
        self.port = ser.port
        self.supports_f1 = supports_f1
        self.last_angle: Optional[int] = None

    def _read_matching(self, prefixes: Tuple[str, ...], timeout: float = 4.0) -> str:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            raw = self.ser.readline()
            if not raw:
                continue
            try:
                line = raw.decode("utf-8", errors="ignore").strip()
            except Exception:
                continue
            if not line:
                continue
            if line.startswith("ERR:"):
                raise RuntimeError(f"{self.role} ({self.port}) bao loi: {line}")
            for p in prefixes:
                if line.startswith(p):
                    return line
        raise TimeoutError(
            f"{self.role} ({self.port}) khong phan hoi {prefixes} trong {timeout}s."
        )

    def send_alice_angle(self, angle: int, settle_s: float = 0.05) -> None:
        """Gui goc toi Alice; firmware da quay muot xong moi tra OK."""
        self.ser.reset_input_buffer()
        self.ser.write(f"{angle}\n".encode("ascii"))
        self.ser.flush()
        self._read_matching(("OK:",), timeout=6.0)
        wait = 0.02 if self.last_angle == angle else settle_s
        self.last_angle = angle
        if wait > 0:
            time.sleep(wait)

    def read_bob_fast(self) -> int:
        """Doc 1 mau ADC nhanh tu Bob (dung lenh R\\n neu F1, hoac fallback)."""
        self.ser.reset_input_buffer()
        cmd = "R\n" if self.supports_f1 else f"{self.last_angle or 0}\n"
        self.ser.write(cmd.encode("ascii"))
        self.ser.flush()
        line = self._read_matching(("LDR:",), timeout=4.0)
        return int(line.split(":", 1)[1])

    def measure_bob_median(
        self, angle: int, wait_ms: int = 200, n_samples: int = 5
    ) -> int:
        """Xoay Servo Bob den `angle`, cho `wait_ms`, doc `n_samples` mau va lay trung vi."""
        self.ser.reset_input_buffer()
        if self.supports_f1:
            cmd = f"{angle},{wait_ms}\n"
        else:
            cmd = f"{angle}\n"
        self.ser.write(cmd.encode("ascii"))
        self.ser.flush()

        # Neu firmware cu co dinh 200ms nhung yeu cau wait_ms > 200, cho them phan chenh
        if not self.supports_f1 and wait_ms > 200:
            time.sleep((wait_ms - 200) / 1000.0)

        timeout = max(5.0, wait_ms / 1000.0 + 3.5)
        line = self._read_matching(("LDR:",), timeout=timeout)
        samples = [int(line.split(":", 1)[1])]
        self.last_angle = angle

        for _ in range(max(0, n_samples - 1)):
            if self.supports_f1:
                samples.append(self.read_bob_fast())
            else:
                self.ser.write(f"{angle}\n".encode("ascii"))
                self.ser.flush()
                extra = self._read_matching(("LDR:",), timeout=4.0)
                samples.append(int(extra.split(":", 1)[1]))

        return int(round(statistics.median(samples)))

    def close(self) -> None:
        try:
            if self.ser and self.ser.is_open:
                self.ser.close()
        except Exception:
            pass


def _probe_port(port_name: str, baud: int = 115200) -> Tuple[Optional[str], bool, bool]:
    """
    Mo cong COM, gui `0\\n` de nhan dien Alice ('OK:') hay Bob ('LDR:').
    Tra ve: (role_or_none, supports_f1_wait_and_read, supports_180_deg).
    """
    ser = None
    try:
        ser = serial.Serial(port_name, baud, timeout=0.8, write_timeout=1.0)
        time.sleep(1.8)  # cho ESP32-C3 USB CDC khoi dong on dinh
        ser.reset_input_buffer()
        ser.write(b"0\n")
        ser.flush()

        role = None
        deadline = time.monotonic() + 2.2
        while time.monotonic() < deadline:
            raw = ser.readline()
            if not raw:
                continue
            line = raw.decode("utf-8", errors="ignore").strip()
            if line.startswith("OK:"):
                role = "alice"
                break
            if line.startswith("LDR:"):
                role = "bob"
                break

        if role is None:
            return None, False, False

        supports_f1 = False
        supports_180 = False

        if role == "bob":
            ser.reset_input_buffer()
            ser.write(b"R\n")
            ser.flush()
            deadline = time.monotonic() + 1.0
            while time.monotonic() < deadline:
                line = ser.readline().decode("utf-8", errors="ignore").strip()
                if line.startswith("LDR:"):
                    supports_f1 = True
                    break

            ser.reset_input_buffer()
            ser.write(b"15,20\n" if supports_f1 else b"15\n")
            ser.flush()
            deadline = time.monotonic() + 1.2
            while time.monotonic() < deadline:
                line = ser.readline().decode("utf-8", errors="ignore").strip()
                if line.startswith("LDR:"):
                    supports_180 = True
                    break
                if line.startswith("ERR:INVALID_ANGLE"):
                    supports_180 = False
                    break
            # Tra ve goc 0 sau khi probe
            ser.write(b"0,150\n" if supports_f1 else b"0\n")
            ser.flush()
            ser.readline()
        else:
            ser.reset_input_buffer()
            ser.write(b"15\n")
            ser.flush()
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                line = ser.readline().decode("utf-8", errors="ignore").strip()
                if line.startswith("OK:15"):
                    supports_180 = True
                    supports_f1 = True
                    break
                if line.startswith("ERR:INVALID_ANGLE"):
                    supports_180 = False
                    break
            ser.write(b"0\n")
            ser.flush()
            ser.readline()

        return role, supports_f1, supports_180
    except Exception:
        return None, False, False
    finally:
        if ser is not None:
            try:
                ser.close()
            except Exception:
                pass


def open_boards_auto(
    alice_port: Optional[str] = None,
    bob_port: Optional[str] = None,
) -> Tuple[BoardConn, BoardConn]:
    """Tu do hoac mo dung cong COM cho Alice va Bob."""
    ports = list(serial.tools.list_ports.comports())
    if not ports:
        raise RuntimeError(
            "Khong tim thay cong COM nao. Hay cam 2 mach ESP32-C3 va dong Arduino Serial Monitor."
        )

    detected: Dict[str, Tuple[str, bool, bool]] = {}
    if not (alice_port and bob_port):
        print("\n[Do cong COM] Dang quet cac cong Serial hien co...")
        for p in ports:
            role, f1, full_180 = _probe_port(p.device)
            if role:
                detected[role] = (p.device, f1, full_180)
                print(
                    f"  - {p.device}: phat hien {role.upper()} "
                    f"(goc 0-180: {'CO' if full_180 else 'KHONG'}, lenh R/wait: {'CO' if f1 else 'KHONG'})"
                )
            else:
                print(f"  - {p.device}: khong phan hoi giao thuc Hermex ({p.description})")

    if not alice_port:
        if "alice" in detected:
            alice_port = detected["alice"][0]
        else:
            print("\nCong COM hien co:", [p.device for p in ports])
            alice_port = input("Nhap cong COM cho Alice (vd COM5): ").strip()

    if not bob_port:
        if "bob" in detected:
            bob_port = detected["bob"][0]
        else:
            print("\nCong COM hien co:", [p.device for p in ports])
            bob_port = input("Nhap cong COM cho Bob (vd COM6): ").strip()

    if alice_port == bob_port:
        raise RuntimeError(f"Cong Alice va Bob khong duoc trung nhau ({alice_port}).")

    # Kiem tra nhanh tinh nang F1 neu nguoi dung truyen tay --alice-port / --bob-port
    bob_f1 = detected["bob"][1] if "bob" in detected else _probe_port(bob_port)[1]

    a_ser = serial.Serial(alice_port, 115200, timeout=1.0, write_timeout=1.0)
    b_ser = serial.Serial(bob_port, 115200, timeout=1.0, write_timeout=1.0)
    time.sleep(1.8)
    a_ser.reset_input_buffer()
    b_ser.reset_input_buffer()

    alice = BoardConn(a_ser, "Alice", supports_f1=True)
    bob = BoardConn(b_ser, "Bob", supports_f1=bob_f1)
    alice.send_alice_angle(0, settle_s=0.25)
    bob.measure_bob_median(0, wait_ms=200, n_samples=1)
    print(f"[San sang] Alice={alice_port} | Bob={bob_port} (Bob F1={'CO' if bob_f1 else 'CU'})")
    return alice, bob


def git_commit_short() -> Optional[str]:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=3,
            cwd=ROOT_DIR,
        )
        return out.stdout.strip() or None
    except Exception:
        return None


def fmt_eta(seconds: float) -> str:
    sec = max(1, int(round(seconds)))
    m, s = divmod(sec, 60)
    return f"{m} phut {s:02d} giay" if m else f"{s} giay"


def make_session_dir(prefix: str, data_dir: str = DEFAULT_DATA_DIR) -> str:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.join(data_dir, f"{prefix}_{stamp}")
    os.makedirs(out_dir, exist_ok=True)
    return out_dir


def save_session_files(out_dir: str, rows: List[dict], meta: dict) -> None:
    raw_path = os.path.join(out_dir, "raw.csv")
    with open(raw_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k, "") for k in CSV_FIELDS})

    meta_path = os.path.join(out_dir, "meta.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)


def load_calib_2d(path: str = DEFAULT_CALIB_PATH) -> Optional[dict]:
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def measure_dark_baseline(
    bob: BoardConn,
    samples: int = 15,
    cached_dark: Optional[dict] = None,
    reuse: bool = False,
    interactive: bool = True,
) -> dict:
    """Do nhanh gia tri nen toi (tat laser / che cam bien LDR)."""
    if reuse and cached_dark is not None:
        print(f"[Nen toi] Dung lai gia tri nen toi truoc do: {cached_dark['i_dark_median']}")
        return cached_dark

    if interactive:
        prompt = "--> Hay TAT laser (hoac che kin LDR) de do nen toi [Enter de do"
        if cached_dark is not None:
            prompt += f", hoac go 'k' de dung lai {cached_dark['i_dark_median']}"
        prompt += "]: "
        ans = input(prompt).strip().lower()
        if ans == "k" and cached_dark is not None:
            return cached_dark

    bob.measure_bob_median(0, wait_ms=200, n_samples=1)
    vals = []
    for _ in range(samples):
        vals.append(bob.read_bob_fast())
        time.sleep(0.02)

    dark_med = float(statistics.median(vals))
    dark_sd = float(statistics.stdev(vals)) if len(vals) > 1 else 0.0
    info = {
        "i_dark_median": round(dark_med, 2),
        "i_dark_mean": round(statistics.mean(vals), 2),
        "i_dark_stdev": round(dark_sd, 2),
        "samples": len(vals),
    }
    print(f"[Nen toi] I_dark = {info['i_dark_median']} (stdev={info['i_dark_stdev']})")

    if interactive:
        input("--> Hay BAT laser tro lai (va dat dieu kien thu nghiem), nhan [Enter] de bat dau do...")
    return info


def prompt_condition(default: str, suggestions: str = "") -> str:
    msg = f"Nhap nhan dieu kien ({suggestions}) [mac dinh: {default}]: " if suggestions else f"Nhap nhan dieu kien [mac dinh: {default}]: "
    val = input(msg).strip()
    return val or default


def _detect_polarity(cells: Dict[Tuple[int, int], List[float]], angles: List[int], i_dark_cal: float) -> int:
    same_vals = [statistics.mean(cells[(a, a)]) for a in angles if (a, a) in cells]
    orth_vals = []
    for a in angles:
        b_orth = a + 90 if a <= 90 else a - 90
        if (a, b_orth) in cells:
            orth_vals.append(statistics.mean(cells[(a, b_orth)]))

    if same_vals and orth_vals and abs(statistics.mean(same_vals) - statistics.mean(orth_vals)) >= 30.0:
        return 1 if statistics.mean(same_vals) >= statistics.mean(orth_vals) else -1

    all_means = [statistics.mean(v) for v in cells.values() if v]
    if all_means:
        return -1 if (i_dark_cal - min(all_means)) >= (max(all_means) - i_dark_cal) else 1
    return -1 if i_dark_cal >= 2500 else 1


def _detect_alice_offset_deg(
    cells: Dict[Tuple[int, int], List[float]], polarity: int
) -> int:
    """Tim goc lech co khi giua 2 phim phan cuc (boi so 15) neu truc 0 bi xoay lech."""
    mean_cell = {k: statistics.mean(v) for k, v in cells.items() if v}

    def pair_contrast(delta: int) -> Tuple[float, float]:
        contrasts = []
        for b in (0, 45):
            a_br = (b + delta) % 180
            a_dk = (a_br + 90) % 180
            if (a_br, b) not in mean_cell or (a_dk, b) not in mean_cell:
                return -1e9, -1e9
            contrasts.append(polarity * (mean_cell[(a_br, b)] - mean_cell[(a_dk, b)]))
        return min(contrasts), sum(contrasts)

    min_0, sum_0 = pair_contrast(0)
    best_delta = 0
    best_score = (min_0, sum_0)
    for d in range(0, 180, 15):
        sc = pair_contrast(d)
        if sc > best_score:
            best_score = sc
            best_delta = d

    if best_delta == 0 or best_score[0] < 120.0:
        return 0
    if min_0 >= 0.88 * best_score[0]:
        return 0
    return best_delta


def compute_calib_2d_from_rows(rows: List[dict], i_dark_cal: float) -> dict:
    """Tinh bang hieu chuan 2D (nguong rieng theo tung goc Bob, bu lech truc & so sang cao)."""
    cells: Dict[Tuple[int, int], List[float]] = {}
    for row in rows:
        a = int(row["alice_angle"])
        b = int(row["bob_angle"])
        cells.setdefault((a, b), []).append(float(row["adc_median"]))

    angles = sorted({a for (a, _) in cells})
    matrix_mean = {
        str(a): {str(b): round(statistics.mean(cells[(a, b)]), 2) for b in angles if (a, b) in cells}
        for a in angles
    }

    polarity = _detect_polarity(cells, angles, i_dark_cal)
    all_means = [statistics.mean(v) for v in cells.values() if v]
    if polarity == -1 and all_means:
        global_best_bright_raw = min(all_means)
        global_span_net = max(0.0, i_dark_cal - global_best_bright_raw)
    elif all_means:
        global_best_bright_raw = max(all_means)
        global_span_net = max(0.0, global_best_bright_raw - i_dark_cal)
    else:
        global_best_bright_raw = i_dark_cal
        global_span_net = 0.0

    alice_offset_deg = _detect_alice_offset_deg(cells, polarity)

    per_bob_angle = {}
    bright_nets = []
    extinct_nets = []
    bright_raws = []
    extinct_raws = []
    low_contrast_angles = []

    for b in angles:
        if alice_offset_deg != 0:
            b_match = (b + alice_offset_deg) % 180
            b_orth = (b_match + 90) % 180
        else:
            b_match = b
            b_orth = b + 90 if b <= 90 else b - 90

        col_pairs = [(a, statistics.mean(cells[(a, b)])) for a in angles if (a, b) in cells]
        if col_pairs:
            best_a, best_raw = min(col_pairs, key=lambda x: x[1]) if polarity == -1 else max(col_pairs, key=lambda x: x[1])
            worst_a, worst_raw = max(col_pairs, key=lambda x: x[1]) if polarity == -1 else min(col_pairs, key=lambda x: x[1])
            col_span = polarity * (best_raw - worst_raw)
        else:
            best_a, col_span = b, 0.0

        if (b_match, b) not in cells or (b_orth, b) not in cells:
            continue
        i_bright_raw = statistics.mean(cells[(b_match, b)])
        i_extinct_raw = statistics.mean(cells[(b_orth, b)])
        i_ref_net = polarity * (i_bright_raw - i_dark_cal)
        i_ext_net = polarity * (i_extinct_raw - i_dark_cal)
        thr_raw = (i_bright_raw + i_extinct_raw) / 2.0
        thr_net = (i_ref_net + i_ext_net) / 2.0
        leakage_pct = max(0.0, (i_ext_net / i_ref_net * 100.0)) if i_ref_net > 0 else 0.0

        if b in (0, 45, 90, 135) and (i_ref_net - i_ext_net) < 120.0:
            low_contrast_angles.append(b)

        per_bob_angle[str(b)] = {
            "i_bright_raw": round(i_bright_raw, 2),
            "i_extinct_raw": round(i_extinct_raw, 2),
            "i_ref_net": round(i_ref_net, 2),
            "i_extinct_net": round(i_ext_net, 2),
            "threshold_raw": round(thr_raw, 2),
            "threshold_net": round(thr_net, 2),
            "leakage_pct": round(leakage_pct, 2),
            "best_alice_angle": int(best_a),
            "col_span_net": round(col_span, 2),
        }
        if b in (0, 45, 90, 135):
            bright_nets.append(i_ref_net)
            extinct_nets.append(i_ext_net)
            bright_raws.append(i_bright_raw)
            extinct_raws.append(i_extinct_raw)

    static_thr_net = (statistics.mean(bright_nets) + statistics.mean(extinct_nets)) / 2.0 if bright_nets else 0.0
    static_thr_raw = (statistics.mean(bright_raws) + statistics.mean(extinct_raws)) / 2.0 if bright_raws else 0.0
    alice_angle_map = {
        "+,0": (0 + alice_offset_deg) % 180,
        "+,1": (90 + alice_offset_deg) % 180,
        "x,0": (45 + alice_offset_deg) % 180,
        "x,1": (135 + alice_offset_deg) % 180,
    }

    return {
        "calibrated_at": datetime.now().isoformat(timespec="seconds"),
        "i_dark_cal": round(i_dark_cal, 2),
        "polarity": polarity,
        "alice_offset_deg": alice_offset_deg,
        "alice_angle_map": alice_angle_map,
        "global_best_bright_raw": round(global_best_bright_raw, 2),
        "global_span_net": round(global_span_net, 2),
        "low_contrast_angles": low_contrast_angles,
        "angles": angles,
        "per_bob_angle": per_bob_angle,
        "static_threshold_net": round(static_thr_net, 2),
        "static_threshold_raw": round(static_thr_raw, 2),
        "optimal_wait_ms": 200,
        "t_q": 11.0,
        "t_l": 0.80,
        "t_block": 0.20,
        "matrix_mean": matrix_mean,
    }


def _adjust_ref_for_ambient(
    entry: dict, polarity: int, i_dark_cal: float, i_dark_session: float
) -> Tuple[float, float]:
    """Bu phi tuyen cau chia ap khi polarity=-1 va anh sang phong lam giam i_dark_session."""
    i_ref_net = float(entry["i_ref_net"])
    thr_net = float(entry["threshold_net"])
    i_bright_raw = float(entry.get("i_bright_raw", 0.0))

    if (
        polarity == -1
        and i_ref_net > 0
        and i_bright_raw > 100.0
        and i_dark_cal > i_bright_raw
        and 100.0 < i_dark_session < i_dark_cal - 20.0
    ):
        g_dark_cal = 4095.0 / min(4095.0, max(100.0, i_dark_cal))
        g_dark_sess = 4095.0 / min(4095.0, max(100.0, i_dark_session))
        delta_g_room = max(0.0, g_dark_sess - g_dark_cal)
        g_bright_pred = (4095.0 / i_bright_raw) + delta_g_room
        i_bright_pred = 4095.0 / g_bright_pred if g_bright_pred > 0 else i_bright_raw
        i_ref_adj = max(max(80.0, 0.45 * i_ref_net), i_dark_session - i_bright_pred)
        scale = i_ref_adj / i_ref_net
        return i_ref_adj, thr_net * scale
    return i_ref_net, thr_net


def decode_bob_measurement(
    adc_median: int,
    bob_angle: int,
    i_dark_session: float,
    calib: Optional[dict],
) -> Tuple[int, float, int]:
    """
    Gan bob_bit (0/1), tinh norm_L va co is_blocked dua tren bang hieu chuan 2D.
    Ho tro ca khi ADC sang cao (2000-3600) nho chuan hoa bien do va bu cau chia ap.
    """
    entry = calib.get("per_bob_angle", {}).get(str(bob_angle)) if calib else None
    if not calib or not entry or float(entry.get("i_ref_net", 0.0)) <= 0:
        polarity = int(calib.get("polarity", -1 if i_dark_session >= 2500 else 1)) if calib else (-1 if i_dark_session >= 2500 else 1)
        span_fb = float(calib.get("global_span_net", 0.0)) if calib else 0.0
        if span_fb < 120.0:
            span_fb = 500.0 if i_dark_session >= 2500 else 1500.0
        net = polarity * (adc_median - i_dark_session)
        passed_bright = net >= (span_fb * 0.50)
        bob_bit = (1 if passed_bright else 0) if bob_angle in (90, 135) else (0 if passed_bright else 1)
        norm_L = round(max(0.0, net / span_fb), 4)
        return bob_bit, norm_L, int(norm_L < 0.20)

    polarity = int(calib.get("polarity", 1))
    i_dark_cal = float(calib.get("i_dark_cal", i_dark_session))
    i_ref_net, thr_net = _adjust_ref_for_ambient(entry, polarity, i_dark_cal, i_dark_session)
    net_val = polarity * (adc_median - i_dark_session)
    t_block = float(calib.get("t_block", 0.20))

    passed_bright = net_val >= thr_net
    if bob_angle in (90, 135):
        bob_bit = 1 if passed_bright else 0
    else:
        bob_bit = 0 if passed_bright else 1

    norm_L = (net_val / i_ref_net) if i_ref_net > 0 else 0.0
    is_blocked = int(norm_L < t_block)
    return bob_bit, round(norm_L, 4), is_blocked


def run_quick_check(alice: BoardConn, bob: BoardConn) -> None:
    """Kiem tra nhanh phan cung trong < 1 phut (khong ghi vao data/)."""
    print("\n" + "=" * 65)
    print("KIEM TRA NHANH 1 PHUT TRUOC KHI DO CHINH THUC")
    print("=" * 65)
    print("Thoi gian du kien: ~20 giay")

    test_angles = [0, 30, 45, 60, 90, 135, 165, 180]
    alice_ok = True
    bob.measure_bob_median(0, wait_ms=250, n_samples=3)
    sweep_b0 = {}
    for ang in test_angles:
        try:
            alice.send_alice_angle(ang, settle_s=0.05)
            vals = [bob.read_bob_fast() for _ in range(3)]
            sweep_b0[ang] = int(round(statistics.median(vals)))
        except Exception as e:
            alice_ok = False
            print(f"[CANH BAO] Alice loi o goc {ang}°: {e}")
    alice.send_alice_angle(0, settle_s=0.06)

    v0 = bob.measure_bob_median(0, wait_ms=250, n_samples=5)
    v45 = bob.measure_bob_median(45, wait_ms=250, n_samples=5)
    v90 = bob.measure_bob_median(90, wait_ms=250, n_samples=5)
    contrast = abs(v0 - v90)

    print(f"Alice 0° / Bob  0° (cung huong) : {v0}")
    print(f"Alice 0° / Bob 45° (lech 45°)   : {v45}")
    print(f"Alice 0° / Bob 90° (vuong goc)  : {v90}")
    print(f"Do chenh sang-toi |I(0)-I(90)|  : {contrast}")
    if sweep_b0:
        min_s = min(sweep_b0.values())
        max_s = max(sweep_b0.values())
        best_ang = min(sweep_b0, key=sweep_b0.get) if (max_s >= 2500 and (max_s - min_s) > 0) else max(sweep_b0, key=sweep_b0.get)
        print("Quet Alice 0..180° (Bob=0°)     :", " | ".join(f"{a}°:{v}" for a, v in sweep_b0.items()))
        print(f"Bien do quet (min..max)         : {min_s} .. {max_s} (chenh {max_s - min_s}) | Dinh sang o Alice {best_ang}°")
    print(f"Ho tro F1 (R & wait_ms linh hoat): {'CO' if bob.supports_f1 else 'CHUA NAP F1'}")
    print(f"Ho tro dai goc 0-180° (Alice)    : {'DAT' if alice_ok else 'CHUA'}")

    lo, hi = sorted([v0, v90])
    if sweep_b0 and (max(sweep_b0.values()) - min(sweep_b0.values())) >= 150 and contrast < 150:
        print(f"[CANH BAO] Tia sang thay doi o cac goc khac nhung Alice 0°/Bob 0° chenh thap ({contrast}). Co the lech truc phim phan cuc -> chay TN1 de tu dong tim offset!")
    elif contrast < 150:
        print("[CANH BAO] Do chenh sang-toi rat thap (<150). Kiem tra tam tia laser vao LDR, ket banh rang hoac doi R chia ap 47k-100k!")
    elif min(v0, v90) >= 2000 and contrast >= 150:
        print("[CHU Y] So ADC luc sang hoi cao (>2000), nhung chenh sang-toi dat >=150 -> Phuong an B van xu ly duoc (hay chay TN1 -> TN5)!")
    elif not (lo <= v45 <= hi):
        print("[CANH BAO] Gia tri Bob 45° khong nam giua 0° va 90°. Kiem tra truc trung cua 2 phim phan cuc hoac chay TN1!")
    else:
        print("[DAT] Duong truyen quang - co - dien tu phan hoi tot, san sang do TN1-TN5!")


def run_tn0_uniformity(
    alice: BoardConn,
    bob: BoardConn,
    repeats: int = 5,
    n_samples: int = 5,
    cached_dark: Optional[dict] = None,
    reuse_dark: bool = False,
    condition: Optional[str] = None,
    interactive: bool = True,
) -> dict:
    """Nghiem thu do dong deu nguon sang theo goc quay cua Alice (0..180 buoc 15)."""
    eta = len(MALUS_ANGLES) * (0.35 + repeats * 0.23)
    print(f"\n[TN0 - Do dong deu nguon sang] Thoi gian du kien: ~{fmt_eta(eta)}")
    dark = measure_dark_baseline(bob, cached_dark=cached_dark, reuse=reuse_dark, interactive=interactive)
    cond = condition or (prompt_condition("dong_deu_nguon_sang", "co/khong bo phim Bob") if interactive else "dong_deu_nguon_sang")

    sync_bob = True
    if interactive:
        ans = input("Bob quay dong bo theo Alice (y) hay co dinh goc 0° (n)? [y/n, mac dinh y]: ").strip().lower()
        sync_bob = (ans != "n")

    t0 = time.time()
    rows = []
    means_by_angle = {}
    rnd = 0
    for a in MALUS_ANGLES:
        alice.send_alice_angle(a, settle_s=0.35)
        b = a if sync_bob else 0
        vals = []
        for _ in range(repeats):
            rnd += 1
            adc = bob.measure_bob_median(b, wait_ms=200, n_samples=n_samples)
            vals.append(adc)
            rows.append({
                "round": rnd,
                "alice_basis": "",
                "alice_bit": "",
                "alice_angle": a,
                "bob_basis": "",
                "bob_angle": b,
                "adc_median": adc,
                "wait_ms": 200,
                "bob_bit": "",
                "matched": "",
                "is_blocked": 0,
                "norm_L": "",
            })
        m = statistics.mean(vals)
        means_by_angle[a] = m
        print(f"  Alice {a:3d}° / Bob {b:3d}° -> ADC TB = {m:6.1f} (net = {m - dark['i_dark_median']:6.1f})")

    net_means = [abs(m - dark["i_dark_median"]) for m in means_by_angle.values()]
    max_net = max(net_means) if net_means else 1.0
    for row in rows:
        row["norm_L"] = round((row["adc_median"] - dark["i_dark_median"]) / max_net, 4) if max_net > 0 else 0.0

    cv_pct = (statistics.stdev(net_means) / statistics.mean(net_means) * 100.0) if len(net_means) > 1 and statistics.mean(net_means) > 0 else 0.0
    out_dir = make_session_dir("TN0_uniformity")
    meta = {
        "experiment": "TN0_uniformity",
        "condition": cond,
        "sync_bob": sync_bob,
        "repeats": repeats,
        "n_samples": n_samples,
        "dark_baseline": dark,
        "cv_percent": round(cv_pct, 2),
        "alice_port": alice.port,
        "bob_port": bob.port,
        "duration_s": round(time.time() - t0, 1),
        "python": platform.python_version(),
        "git_commit": git_commit_short(),
    }
    save_session_files(out_dir, rows, meta)
    print(f"[TN0] He so bien thien nguon sang CV = {cv_pct:.2f}% | Da luu: {out_dir}")
    return dark


def run_tn1_malus(
    alice: BoardConn,
    bob: BoardConn,
    repeats: int = 3,
    n_samples: int = 3,
    wait_ms: int = 200,
    cached_dark: Optional[dict] = None,
    reuse_dark: bool = False,
    condition: Optional[str] = None,
    interactive: bool = True,
) -> dict:
    """TN1: Quet Malus 169 cap goc (0..180 buoc 15) x `repeats` lan & sinh calib_2d.json."""
    total_meas = len(MALUS_ANGLES) * len(MALUS_ANGLES) * repeats
    eta = len(MALUS_ANGLES) * 0.35 + total_meas * (wait_ms / 1000.0 + 0.025)
    print(f"\n[TN1 - Quet Malus 169 cap x {repeats} lan] Tong {total_meas} luot | Thoi gian du kien: ~{fmt_eta(eta)}")
    dark = measure_dark_baseline(bob, cached_dark=cached_dark, reuse=reuse_dark, interactive=interactive)
    cond = condition or (prompt_condition("malus_2d_kenh_sach", "den_tat / den_bat") if interactive else "malus_2d_kenh_sach")

    t0 = time.time()
    rows = []
    rnd = 0
    for idx_a, a in enumerate(MALUS_ANGLES, start=1):
        alice.send_alice_angle(a, settle_s=0.05)
        bob_seq = MALUS_ANGLES if idx_a % 2 == 1 else list(reversed(MALUS_ANGLES))
        for b in bob_seq:
            for _ in range(repeats):
                rnd += 1
                adc = bob.measure_bob_median(b, wait_ms=wait_ms, n_samples=n_samples)
                a_pair = BB84_ANGLE_TO_PAIR.get(a)
                b_pair = BB84_ANGLE_TO_PAIR.get(b)
                matched = int(a_pair[0] == b_pair[0]) if (a_pair and b_pair) else ""
                rows.append({
                    "round": rnd,
                    "alice_basis": a_pair[0] if a_pair else "",
                    "alice_bit": a_pair[1] if a_pair else "",
                    "alice_angle": a,
                    "bob_basis": b_pair[0] if b_pair else "",
                    "bob_angle": b,
                    "adc_median": adc,
                    "wait_ms": wait_ms,
                    "bob_bit": "",
                    "matched": matched,
                    "is_blocked": 0,
                    "norm_L": "",
                })
        elapsed = time.time() - t0
        print(f"  Tien do Alice {a:3d}° ({idx_a:2d}/{len(MALUS_ANGLES)}) | Da chay {fmt_eta(elapsed)}")

    calib = compute_calib_2d_from_rows(rows, i_dark_cal=dark["i_dark_median"])
    for row in rows:
        b_bit, norm_l, is_blk = decode_bob_measurement(
            row["adc_median"], row["bob_angle"], dark["i_dark_median"], calib
        )
        row["bob_bit"] = b_bit
        row["norm_L"] = norm_l
        row["is_blocked"] = is_blk

    with open(DEFAULT_CALIB_PATH, "w", encoding="utf-8") as f:
        json.dump(calib, f, ensure_ascii=False, indent=2)

    out_dir = make_session_dir("TN1")
    meta = {
        "experiment": "TN1",
        "condition": cond,
        "angles": MALUS_ANGLES,
        "repeats": repeats,
        "n_samples": n_samples,
        "wait_ms": wait_ms,
        "dark_baseline": dark,
        "calib_file": os.path.basename(DEFAULT_CALIB_PATH),
        "alice_port": alice.port,
        "bob_port": bob.port,
        "duration_s": round(time.time() - t0, 1),
        "python": platform.python_version(),
        "git_commit": git_commit_short(),
    }
    save_session_files(out_dir, rows, meta)
    print(f"[TN1] Hoan tat 169 cap goc trong {fmt_eta(time.time() - t0)}.")
    print(
        f"[TN1] Polarity={calib['polarity']} | I_dark={calib['i_dark_cal']} | "
        f"Bright_min={calib['global_best_bright_raw']} | Span={calib['global_span_net']}"
    )
    if calib["alice_offset_deg"] != 0:
        print(f"[TN1] Da phat hien lech truc phim phan cuc {calib['alice_offset_deg']}° -> tu dong luu alice_angle_map={calib['alice_angle_map']}")
    if calib["low_contrast_angles"]:
        print(f"[CANH BAO TN1] Cac goc Bob {calib['low_contrast_angles']} co chenh sang-toi < 120. Kiem tra co khi / tam laser truoc khi do TN3-TN5!")
    print(f"[TN1] Da cap nhat bang hieu chuan 2D: {DEFAULT_CALIB_PATH}")
    print(f"[TN1] Da luu du lieu tho: {out_dir}")
    return dark


def run_tn2_ldr_timing(
    alice: BoardConn,
    bob: BoardConn,
    wait_levels: Optional[List[int]] = None,
    repeats: int = 15,
    cached_dark: Optional[dict] = None,
    reuse_dark: bool = False,
    condition: Optional[str] = None,
    interactive: bool = True,
) -> dict:
    """TN2: Do thoi gian on dinh LDR o 4 muc cho (toi->sang va sang->toi)."""
    if wait_levels is None:
        wait_levels = [50, 100, 200, 400] if bob.supports_f1 else [200, 350, 500, 700]

    per_cycle_s = 0.70
    eta = len(wait_levels) * repeats * per_cycle_s + 2.0
    print(f"\n[TN2 - Dap ung LDR theo wait_ms={wait_levels}, {repeats} chu ky/muc] Thoi gian du kien: ~{fmt_eta(eta)}")
    dark = measure_dark_baseline(bob, cached_dark=cached_dark, reuse=reuse_dark, interactive=interactive)
    cond = condition or (prompt_condition("ldr_settling", "den_tat / den_bat") if interactive else "ldr_settling")
    calib = load_calib_2d()

    t0 = time.time()
    alice.send_alice_angle(0, settle_s=0.35)
    rows = []
    rnd = 0

    for w_ms in wait_levels:
        # Dua Bob ve goc 90 (toi) va cho on dinh truoc khi bat dau muc wait_ms moi
        bob.measure_bob_median(90, wait_ms=350, n_samples=1)
        vals_bright = []
        vals_dark = []

        for _ in range(repeats):
            # Buoc nhay Toi (90) -> Sang (0)
            rnd += 1
            adc_b = bob.measure_bob_median(0, wait_ms=w_ms, n_samples=1)
            vals_bright.append(adc_b)
            b_bit, norm_l, is_blk = decode_bob_measurement(adc_b, 0, dark["i_dark_median"], calib)
            rows.append({
                "round": rnd,
                "alice_basis": "+",
                "alice_bit": 0,
                "alice_angle": 0,
                "bob_basis": "+",
                "bob_angle": 0,
                "adc_median": adc_b,
                "wait_ms": w_ms,
                "bob_bit": b_bit,
                "matched": 1,
                "is_blocked": is_blk,
                "norm_L": norm_l,
            })
            # Cho on dinh hoan toan o muc sang truoc khi nhay ve toi
            extra_s = max(0.05, (320 - w_ms) / 1000.0)
            time.sleep(extra_s)

            # Buoc nhay Sang (0) -> Toi (90)
            rnd += 1
            adc_d = bob.measure_bob_median(90, wait_ms=w_ms, n_samples=1)
            vals_dark.append(adc_d)
            b_bit_d, norm_l_d, is_blk_d = decode_bob_measurement(adc_d, 0, dark["i_dark_median"], calib)
            rows.append({
                "round": rnd,
                "alice_basis": "+",
                "alice_bit": 0,
                "alice_angle": 0,
                "bob_basis": "+",
                "bob_angle": 90,
                "adc_median": adc_d,
                "wait_ms": w_ms,
                "bob_bit": b_bit_d,
                "matched": 1,
                "is_blocked": is_blk_d,
                "norm_L": norm_l_d,
            })
            time.sleep(extra_s)

        print(
            f"  wait={w_ms:3d} ms | 90->0° TB={statistics.mean(vals_bright):6.1f} (sd={statistics.stdev(vals_bright):5.1f})"
            f" | 0->90° TB={statistics.mean(vals_dark):6.1f} (sd={statistics.stdev(vals_dark):5.1f})"
        )

    out_dir = make_session_dir("TN2")
    meta = {
        "experiment": "TN2",
        "condition": cond,
        "wait_levels_ms": wait_levels,
        "repeats_per_level": repeats,
        "dark_baseline": dark,
        "alice_port": alice.port,
        "bob_port": bob.port,
        "duration_s": round(time.time() - t0, 1),
        "python": platform.python_version(),
        "git_commit": git_commit_short(),
    }
    save_session_files(out_dir, rows, meta)
    print(f"[TN2] Da luu du lieu tho: {out_dir}")
    return dark


def _run_bb84_hardware_rounds(
    alice: BoardConn,
    bob: BoardConn,
    rounds: int,
    wait_ms: int,
    n_samples: int,
    i_dark_session: float,
    calib: Optional[dict],
) -> Tuple[List[dict], dict]:
    """Chay `rounds` luot BB84 that qua 2 ESP32-C3 va tinh QBER + L."""
    rows = []
    alice_sifted = []
    bob_sifted = []
    norm_l_matched_bit0 = []
    blocked_count = 0

    alice_map = dict(BB84_ALICE_MAP)
    if calib and calib.get("alice_angle_map"):
        for k, v in calib["alice_angle_map"].items():
            basis_k, bit_k = k.split(",")
            alice_map[(basis_k, int(bit_k))] = int(v)
        if int(calib.get("alice_offset_deg", 0)) != 0:
            print(f"[Bu lech truc] Dang dung goc Alice theo calib_2d (offset={calib['alice_offset_deg']}°): {alice_map}")

    for idx in range(1, rounds + 1):
        a_basis = random.choice(["+", "x"])
        a_bit = random.randint(0, 1)
        a_angle = alice_map[(a_basis, a_bit)]

        b_basis = random.choice(["+", "x"])
        b_angle = BB84_BOB_ANGLES[b_basis]

        alice.send_alice_angle(a_angle, settle_s=0.05)
        adc_med = bob.measure_bob_median(b_angle, wait_ms=wait_ms, n_samples=n_samples)
        b_bit, norm_l, is_blk = decode_bob_measurement(adc_med, b_angle, i_dark_session, calib)

        matched = int(a_basis == b_basis)
        blocked_count += is_blk
        if matched:
            alice_sifted.append(a_bit)
            bob_sifted.append(b_bit)
            if a_bit == 0:
                norm_l_matched_bit0.append(norm_l)

        rows.append({
            "round": idx,
            "alice_basis": a_basis,
            "alice_bit": a_bit,
            "alice_angle": a_angle,
            "bob_basis": b_basis,
            "bob_angle": b_angle,
            "adc_median": adc_med,
            "wait_ms": wait_ms,
            "bob_bit": b_bit,
            "matched": matched,
            "is_blocked": is_blk,
            "norm_L": norm_l,
        })

        if idx % 20 == 0 or idx == rounds:
            cur_err = sum(1 for x, y in zip(alice_sifted, bob_sifted) if x != y)
            cur_qber = (cur_err / len(alice_sifted) * 100.0) if alice_sifted else 0.0
            cur_L = statistics.mean(norm_l_matched_bit0) if norm_l_matched_bit0 else 0.0
            print(f"  Luot {idx:3d}/{rounds} | Trung basis: {len(alice_sifted):2d} | QBER tam: {cur_qber:5.1f}% | L(bit0): {cur_L:.3f}")

    # Tinh QBER tren mau cong khai (25% so bit trung basis, toi thieu 1) va toan bo sifted
    n_sif = len(alice_sifted)
    if n_sif > 0:
        sample_k = max(1, round(n_sif * 0.25))
        sample_idx = set(random.sample(range(n_sif), min(sample_k, n_sif)))
        sample_err = sum(1 for i in sample_idx if alice_sifted[i] != bob_sifted[i])
        qber_sample = sample_err / len(sample_idx) * 100.0
        qber_full = sum(1 for x, y in zip(alice_sifted, bob_sifted) if x != y) / n_sif * 100.0
    else:
        sample_idx = set()
        qber_sample = 0.0
        qber_full = 0.0

    mean_L_bit0 = statistics.mean(norm_l_matched_bit0) if norm_l_matched_bit0 else 0.0
    stdev_L_bit0 = statistics.stdev(norm_l_matched_bit0) if len(norm_l_matched_bit0) > 1 else 0.0
    blocked_ratio = blocked_count / rounds if rounds > 0 else 0.0

    t_q = float(calib.get("t_q", 11.0)) if calib else 11.0
    t_l = float(calib.get("t_l", 0.80)) if calib else 0.80
    if blocked_ratio >= 0.50:
        status = "YELLOW"
        status_vi = "VANG (Mat tin hieu / Vat can duc)"
    elif qber_sample > t_q or mean_L_bit0 < t_l:
        status = "RED"
        status_vi = "DO (Bat thuong phan cuc / Nghi ngo Eve -> Huy khoa)"
    else:
        status = "GREEN"
        status_vi = "XANH (An toan)"

    summary = {
        "n_rounds": rounds,
        "n_sifted": n_sif,
        "sample_indices": sorted(sample_idx),
        "qber_sample_pct": round(qber_sample, 2),
        "qber_full_pct": round(qber_full, 2),
        "mean_L_bit0": round(mean_L_bit0, 4),
        "stdev_L_bit0": round(stdev_L_bit0, 4),
        "blocked_ratio": round(blocked_ratio, 4),
        "channel_status": status,
        "channel_status_vi": status_vi,
        "alice_sifted": alice_sifted,
        "bob_sifted": bob_sifted,
    }
    return rows, summary


def run_bb84_experiment(
    exp_code: str,
    alice: BoardConn,
    bob: BoardConn,
    rounds: int = 120,
    wait_ms: Optional[int] = None,
    n_samples: int = 5,
    cached_dark: Optional[dict] = None,
    reuse_dark: bool = False,
    condition: Optional[str] = None,
    ground_truth: Optional[str] = None,
    test_file: Optional[str] = None,
    interactive: bool = True,
) -> dict:
    """Chay 1 phien TN3, TN4 hoac TN5."""
    calib = load_calib_2d()
    if calib is None:
        print("[CANH BAO] Chua co calib_2d.json (nen chay TN1 truoc). Dang dung nguong mac dinh tam thoi.")
    w_ms = wait_ms if wait_ms is not None else int(calib.get("optimal_wait_ms", 200)) if calib else 200

    # Uoc tinh ~0.52s/luot
    eta = rounds * (0.28 + w_ms / 1000.0 + 0.03)
    print(f"\n[{exp_code}] {rounds} luot BB84 | wait_ms={w_ms}ms | Thoi gian du kien: ~{fmt_eta(eta)}")

    dark = measure_dark_baseline(bob, cached_dark=cached_dark, reuse=reuse_dark, interactive=interactive)

    if exp_code == "TN3":
        cond = condition or (prompt_condition("den_tat", "den_tat / den_bat") if interactive else "den_tat")
    elif exp_code == "TN4":
        if condition:
            cond = condition
        elif interactive:
            presets = ["vat_can", "nhua_trong", "eve_0", "eve_22.5", "eve_45", "eve_67.5", "eve_90"]
            print("Chon nhanh dieu kien TN4:")
            for i, p in enumerate(presets, 1):
                print(f"  {i}. {p}")
            choice = input("Nhap so (1-7) hoac go nhan tuy chinh [mac dinh: eve_22.5]: ").strip()
            if choice.isdigit() and 1 <= int(choice) <= len(presets):
                cond = presets[int(choice) - 1]
            else:
                cond = choice or "eve_22.5"
        else:
            cond = "eve_22.5"
    else:
        cond = condition or (prompt_condition("blind_test", "sach / vat_can / eve_xx / blind_test") if interactive else "blind_test")

    t0 = time.time()
    rows, summary = _run_bb84_hardware_rounds(
        alice, bob, rounds, w_ms, n_samples, dark["i_dark_median"], calib
    )

    tn5_info = {}
    if exp_code == "TN5":
        # Hau xu ly & kiem chung Parity + SHA-256 + AES-256-GCM neu kenh XANH
        from qkd_logic import parity_reconcile_local, derive_aes256_key
        from file_crypto import encrypt_bytes_aes_gcm, decrypt_bytes_aes_gcm
        import hashlib

        sample_set = set(summary["sample_indices"])
        a_rem = [b for i, b in enumerate(summary["alice_sifted"]) if i not in sample_set]
        b_rem = [b for i, b in enumerate(summary["bob_sifted"]) if i not in sample_set]

        if summary["channel_status"] == "GREEN" and a_rem:
            corrected_b, corrected_cnt, leaked_parity_bits = parity_reconcile_local(a_rem, b_rem, block_size=8)
            match_after = (a_rem == corrected_b)
            a_aes = derive_aes256_key(a_rem)
            b_aes = derive_aes256_key(corrected_b)

            if test_file and os.path.isfile(test_file):
                with open(test_file, "rb") as f:
                    raw_payload = f.read()
                fname = os.path.basename(test_file)
            else:
                raw_payload = b"HERMEX_TN5_VERIFICATION_PAYLOAD_2026"
                fname = "hermex_tn5_check.bin"

            pkg = encrypt_bytes_aes_gcm(raw_payload, fname, a_rem)
            dec_bytes = decrypt_bytes_aes_gcm(
                bytes.fromhex(pkg["ciphertext_hex"]),
                bytes.fromhex(pkg["nonce_hex"]),
                fname,
                corrected_b,
            )
            sha_ok = (
                hashlib.sha256(dec_bytes).hexdigest() == pkg["sha256_hex"]
                and dec_bytes == raw_payload
                and a_aes == b_aes
            )
            tn5_info = {
                "file_transferred": True,
                "filename": fname,
                "payload_bytes": len(raw_payload),
                "remaining_bits": len(a_rem),
                "parity_corrected_bits": corrected_cnt,
                "leaked_parity_bits": leaked_parity_bits,
                "key_match_after_parity": match_after,
                "sha256_match": sha_ok,
            }
            print(f"[TN5 Hau xu ly] Parity sua {corrected_cnt} bit | Khop khoa: {match_after} | AES-256-GCM + SHA-256 khop: {sha_ok}")
        else:
            tn5_info = {
                "file_transferred": False,
                "blocked_reason": summary["channel_status_vi"],
                "remaining_bits": len(a_rem),
                "parity_corrected_bits": 0,
                "sha256_match": False,
            }
            print(f"[TN5 Bao mat] Trang thai {summary['channel_status_vi']} -> HUY KHOA, CHAN GUI TEP.")

        gt = ground_truth
        if not gt and interactive:
            gt = input("Nhap nhan thuc te (ground truth: sach / vat_can / eve_22.5 / eve_45...) [bo trong = giong condition]: ").strip()
        tn5_info["ground_truth"] = gt or cond

    out_dir = make_session_dir(exp_code)
    meta = {
        "experiment": exp_code,
        "condition": cond,
        "rounds": rounds,
        "wait_ms": w_ms,
        "n_samples": n_samples,
        "dark_baseline": dark,
        "n_sifted": summary["n_sifted"],
        "qber_sample_pct": summary["qber_sample_pct"],
        "qber_full_pct": summary["qber_full_pct"],
        "mean_L_bit0": summary["mean_L_bit0"],
        "stdev_L_bit0": summary["stdev_L_bit0"],
        "blocked_ratio": summary["blocked_ratio"],
        "channel_status": summary["channel_status"],
        "channel_status_vi": summary["channel_status_vi"],
        "alice_port": alice.port,
        "bob_port": bob.port,
        "duration_s": round(time.time() - t0, 1),
        "python": platform.python_version(),
        "git_commit": git_commit_short(),
        **({"tn5": tn5_info} if tn5_info else {}),
    }
    save_session_files(out_dir, rows, meta)

    print("\n" + "-" * 60)
    print(f"[{exp_code} - {cond}] KET QUA PHIEN DO:")
    print(f"  So luot / Sau sifting : {rounds} / {summary['n_sifted']}")
    print(f"  QBER (mau 25% / full) : {summary['qber_sample_pct']:.2f}% / {summary['qber_full_pct']:.2f}%")
    print(f"  Muc sang chuan hoa L  : {summary['mean_L_bit0']:.3f} ± {summary['stdev_L_bit0']:.3f}")
    print(f"  Ti le mat tin hieu    : {summary['blocked_ratio']*100:.1f}%")
    print(f"  Trang thai kenh       : {summary['channel_status_vi']}")
    print(f"  Da luu vao            : {out_dir}")
    print("-" * 60)
    return dark


def interactive_menu(alice: BoardConn, bob: BoardConn) -> None:
    cached_dark: Optional[dict] = None
    while True:
        print("\n" + "=" * 65)
        print("HERMEX - CHAY NHANH THI NGHIEM PHAN CUNG (TN0 - TN5)")
        print("=" * 65)
        print("  0. Kiem tra nhanh 1 phut (ket noi, goc 0-180, tuong phan quang)")
        print("  u. Nghiem thu do dong deu nguon sang theo goc Alice (TN0)")
        print("  1. TN1 - Quet Malus 169 cap (0-180 buoc 15, lap 3) + Hieu chuan 2D")
        print("  2. TN2 - Do thoi gian on dinh LDR o 4 muc cho (50/100/200/400 ms)")
        print("  3. TN3 - Kenh sach (120 luot: den_tat / den_bat)")
        print("  4. TN4 - Kenh bat thuong (120 luot: vat_can / nhua_trong / 5 goc Eve)")
        print("  5. TN5 - Kiem thu thuc te & ngau nhien (BB84 + Parity + AES-256-GCM)")
        print("  q. Thoat")
        cmd = input("Chon bai do [0/u/1/2/3/4/5/q]: ").strip().lower()

        try:
            if cmd == "0":
                run_quick_check(alice, bob)
            elif cmd == "u":
                cached_dark = run_tn0_uniformity(alice, bob, cached_dark=cached_dark, interactive=True)
            elif cmd == "1":
                cached_dark = run_tn1_malus(alice, bob, repeats=3, cached_dark=cached_dark, interactive=True)
            elif cmd == "2":
                cached_dark = run_tn2_ldr_timing(alice, bob, cached_dark=cached_dark, interactive=True)
            elif cmd in ("3", "4", "5"):
                raw_n = input("So luot BB84 [100-150, mac dinh 120]: ").strip()
                n_rounds = int(raw_n) if raw_n else 120
                code = f"TN{cmd}"
                test_f = None
                if code == "TN5":
                    tf = input("Duong dan tep kiem thu (bo trong = goi thu chuan): ").strip().strip('"')
                    test_f = tf or None
                cached_dark = run_bb84_experiment(
                    code, alice, bob, rounds=n_rounds, cached_dark=cached_dark, test_file=test_f, interactive=True
                )
            elif cmd == "q":
                break
            else:
                print("Lua chon khong hop le.")
        except KeyboardInterrupt:
            print("\n[Da dung phien hien tai bang Ctrl+C - du lieu chua hoan tat khong duoc ghi.]")
        except Exception as exc:
            print(f"\n[LOI] {exc}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Chay nhanh thi nghiem phan cung Hermex TN0-TN5")
    parser.add_argument("--task", choices=["check", "tn0", "tn1", "tn2", "tn3", "tn4", "tn5"], help="Chay thang 1 bai khong can menu")
    parser.add_argument("--alice-port", help="Cong COM cua ESP32 Alice (bo trong = tu do)")
    parser.add_argument("--bob-port", help="Cong COM cua ESP32 Bob (bo trong = tu do)")
    parser.add_argument("--rounds", type=int, default=120, help="So luot cho TN3/TN4/TN5 (mac dinh 120)")
    parser.add_argument("--repeats", type=int, default=3, help="So lan lap cho TN1 (mac dinh 3) hoac TN2 (mac dinh 15 khi truyen ro)")
    parser.add_argument("--n-samples", type=int, default=5, help="So mau ADC de lay trung vi (TN3-TN5 mac dinh 5)")
    parser.add_argument("--wait-ms", type=int, default=None, help="Thoi gian cho LDR (ms)")
    parser.add_argument("--condition", help="Nhan dieu kien (vd den_tat, eve_22.5, vat_can)")
    parser.add_argument("--ground-truth", help="Nhan thuc te cho TN5")
    parser.add_argument("--file", dest="test_file", help="Tep kiem thu cho TN5")
    parser.add_argument("--reuse-dark", action="store_true", help="Bo qua hoi dung khi dung CLI (tu dong do nen toi ngay)")
    args = parser.parse_args()

    alice, bob = open_boards_auto(args.alice_port, args.bob_port)
    try:
        if not args.task:
            interactive_menu(alice, bob)
        elif args.task == "check":
            run_quick_check(alice, bob)
        elif args.task == "tn0":
            run_tn0_uniformity(alice, bob, repeats=max(3, args.repeats), condition=args.condition, interactive=not args.reuse_dark)
        elif args.task == "tn1":
            run_tn1_malus(alice, bob, repeats=args.repeats, wait_ms=args.wait_ms or 200, condition=args.condition, interactive=not args.reuse_dark)
        elif args.task == "tn2":
            rep = args.repeats if args.repeats != 3 else 15
            run_tn2_ldr_timing(alice, bob, repeats=rep, condition=args.condition, interactive=not args.reuse_dark)
        else:
            run_bb84_experiment(
                args.task.upper(),
                alice,
                bob,
                rounds=args.rounds,
                wait_ms=args.wait_ms,
                n_samples=args.n_samples,
                condition=args.condition,
                ground_truth=args.ground_truth,
                test_file=args.test_file,
                interactive=not args.reuse_dark,
            )
    finally:
        alice.close()
        bob.close()


if __name__ == "__main__":
    main()

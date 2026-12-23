"""Cong cu CLI test mach ESP32-C3 tren ban han (ho tro test rieng Alice truoc khi han Bob)."""
import argparse
import os
import sys
import time
from typing import Optional

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT_DIR, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import serial  # noqa: E402
from hermex.core.hardware import (  # noqa: E402
    list_available_ports,
    open_serial_no_reset,
    probe_esp32_port,
)


def _read_lines(ser: serial.Serial, stop_prefixes: tuple, timeout_s: float) -> list:
    lines = []
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        raw = ser.readline()
        if not raw:
            continue
        txt = raw.decode("utf-8", errors="ignore").strip()
        if not txt:
            continue
        print(f"  <- {txt}")
        lines.append(txt)
        if any(txt.startswith(p) for p in stop_prefixes):
            break
    return lines


def _send_cmd(ser: serial.Serial, cmd: str, stop_prefixes: tuple, timeout_s: float = 2.0) -> list:
    print(f"  -> {cmd}")
    ser.reset_input_buffer()
    ser.write(f"{cmd}\n".encode("ascii"))
    ser.flush()
    return _read_lines(ser, stop_prefixes, timeout_s)


def _auto_find_port(target_role: str, baudrate: int) -> tuple:
    ports = list_available_ports()
    if not ports:
        return None, None
    print(f"Dang quet cong COM: {', '.join(ports)} ...")
    for port in ports:
        role, _ = probe_esp32_port(port, baudrate=baudrate)
        if role and (target_role == "auto" or role == target_role):
            return port, role
    return None, None


def run_selftest(ser: serial.Serial, role: str) -> int:
    print("\n=== CHAY TU KIEM TRA HAN MACH ===")
    ver_lines = _send_cmd(ser, "VER", ("VER:", "ERR:"), 1.8)
    _send_cmd(ser, "STAT", ("STAT:", "ERR:"), 1.5)
    test_lines = _send_cmd(ser, "TEST", ("TEST:DONE", "STOPPED", "ERR:"), 15.0)
    if role == "bob":
        _send_cmd(ser, "RS", ("LDR_STAT:", "ERR:"), 1.5)
    ok = any(l.startswith("TEST:DONE") for l in test_lines) and any(
        l.startswith("VER:") for l in ver_lines
    )
    print("\nKet qua:", "DAT (OK)" if ok else "CHUA DAT / CAN KIEM TRA")
    return 0 if ok else 1


def interactive_alice(ser: serial.Serial) -> None:
    print("\n--- CHE DO TEST BAN HAN ALICE (GPIO4 Servo, GPIO3 Laser S8050 E-B-C) ---")
    print("Lenh nhanh:")
    print("  [0/45/90/135] Xoay Servo den goc BB84 (VD: 45)")
    print("  [l0/l64/l128/l255] Dat PWM Laser (VD: l128)")
    print("  [wd0] Tat tu tat Laser (giu tia lien tuc de can chinh)")
    print("  [wd60] Bat lai tu tat Laser sau 60s")
    print("  [t] Chay TEST tu dong (Laser + Servo)")
    print("  [s] Xem STAT (goc, PWM, nhiet, Brownout)")
    print("  [d] Nhả Servo (DETACH)")
    print("  [x] Dung khan + tat Laser (STOP)")
    print("  [q] Thoat (gui STOP an toan)")
    while True:
        try:
            raw = input("\nAlice> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not raw:
            continue
        low = raw.lower()
        if low == "q":
            break
        if low == "t":
            _send_cmd(ser, "TEST", ("TEST:DONE", "STOPPED", "ERR:"), 15.0)
        elif low == "s":
            _send_cmd(ser, "STAT", ("STAT:", "ERR:"), 1.5)
        elif low == "d":
            _send_cmd(ser, "DETACH", ("DETACHED", "ERR:"), 1.5)
        elif low == "x":
            _send_cmd(ser, "STOP", ("STOPPED", "ERR:"), 1.5)
        elif low.startswith("wd") and low[2:].isdigit():
            _send_cmd(ser, f"WD:{low[2:]}", ("WD:", "ERR:"), 1.5)
        elif low.startswith("l") and low[1:].isdigit():
            _send_cmd(ser, f"L:{low[1:]}", ("LASER:", "ERR:"), 1.5)
        elif low.isdigit():
            _send_cmd(ser, low, ("OK:", "ERR:"), 4.5)
        else:
            _send_cmd(ser, raw, ("OK:", "LASER:", "STAT:", "VER:", "PONG", "STOPPED", "DETACHED", "BL:", "WD:", "ERR:"), 2.0)


def interactive_bob(ser: serial.Serial) -> None:
    print("\n--- CHE DO TEST BAN HAN BOB (GPIO4 Servo, GPIO1 LM393) ---")
    print("Lenh nhanh:")
    print("  [0/45] Xoay Servo mem den goc co so")
    print("  [r] Doc 1 lan LDR (RS: mean/min/max/spread)")
    print("  [m] Theo doi LDR lien tuc 10 giay (Ctrl+C de dung)")
    print("  [t] Chay TEST tu dong (LDR + Servo)")
    print("  [s] Xem STAT (goc, LDR, nhiet, Brownout)")
    print("  [d] Nhả Servo (DETACH)")
    print("  [x] Dung khan (STOP)")
    print("  [q] Thoat (gui STOP an toan)")
    while True:
        try:
            raw = input("\nBob> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not raw:
            continue
        low = raw.lower()
        if low == "q":
            break
        if low == "t":
            _send_cmd(ser, "TEST", ("TEST:DONE", "STOPPED", "ERR:"), 15.0)
        elif low == "s":
            _send_cmd(ser, "STAT", ("STAT:", "ERR:"), 1.5)
        elif low == "r":
            _send_cmd(ser, "RS", ("LDR_STAT:", "ERR:"), 1.5)
        elif low == "m":
            end = time.monotonic() + 10.0
            try:
                while time.monotonic() < end:
                    _send_cmd(ser, "RS", ("LDR_STAT:", "ERR:"), 1.2)
                    time.sleep(0.35)
            except KeyboardInterrupt:
                print("  (Da dung theo doi)")
        elif low == "d":
            _send_cmd(ser, "DETACH", ("DETACHED", "ERR:"), 1.5)
        elif low == "x":
            _send_cmd(ser, "STOP", ("STOPPED", "ERR:"), 1.5)
        elif low.isdigit():
            _send_cmd(ser, low, ("LDR:", "ERR:"), 4.5)
        else:
            _send_cmd(ser, raw, ("LDR:", "LDR_STAT:", "STAT:", "VER:", "PONG", "STOPPED", "DETACHED", "BL:", "ERR:"), 2.0)


def main() -> int:
    parser = argparse.ArgumentParser(description="Test mach ESP32-C3 tren ban han (HERMEX v2.0)")
    parser.add_argument("--port", default="", help="Cong COM cu the (VD: COM5)")
    parser.add_argument("--role", choices=("auto", "alice", "bob"), default="auto", help="Tram can test")
    parser.add_argument("--baud", type=int, default=115200, help="Toc do Serial (mac dinh 115200)")
    parser.add_argument("--selftest", action="store_true", help="Chay tu kiem tra VER + STAT + TEST roi thoat")
    args = parser.parse_args()

    port: Optional[str] = args.port.strip() or None
    role: Optional[str] = None if args.role == "auto" else args.role

    if not port:
        port, detected_role = _auto_find_port(args.role, args.baud)
        if not port:
            print("Khong tim thay mach ESP32-C3 nao. Hay cam USB va thu --port COMx.")
            return 1
        role = role or detected_role
        print(f"Da phat hien {port} la tram {str(role).upper()}")

    ser = None
    try:
        ser = open_serial_no_reset(port, args.baud, timeout=0.4, write_timeout=1.0)
        time.sleep(0.25)
        ser.reset_input_buffer()

        if role is None:
            ver = _send_cmd(ser, "VER", ("VER:", "ERR:"), 1.5)
            if any("BOB" in l.upper() for l in ver):
                role = "bob"
            else:
                role = "alice"

        if args.selftest:
            return run_selftest(ser, role)

        _send_cmd(ser, "VER", ("VER:", "ERR:"), 1.5)
        _send_cmd(ser, "STAT", ("STAT:", "ERR:"), 1.5)
        if role == "bob":
            interactive_bob(ser)
        else:
            interactive_alice(ser)
        return 0
    except Exception as e:
        print(f"Loi ket noi {port}: {e}")
        return 1
    finally:
        if ser is not None:
            try:
                if ser.is_open:
                    ser.write(b"STOP\n")
                    ser.flush()
                ser.close()
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())

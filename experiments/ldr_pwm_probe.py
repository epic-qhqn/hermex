"""Do duong cong LDR theo muc PWM Laser (64/128/192/255) de khao sat tinh don dieu va do on dinh.

Che do mo phong (khong can mach):
    py -3.14 experiments/ldr_pwm_probe.py --sim

Che do mach that (can 2 cong COM Alice va Bob):
    py -3.14 experiments/ldr_pwm_probe.py --alice COM3 --bob COM4
"""
import argparse
import math
import statistics
import sys
import time
from typing import Dict, List


PWM_LEVELS = (64, 128, 192, 255)


def probe_simulated(n_samples: int = 20) -> Dict[int, List[float]]:
    import random
    rng = random.Random(2026)
    out: Dict[int, List[float]] = {}
    for pwm in PWM_LEVELS:
        # Mo hinh LDR hoi bao hoa theo PWM + nhieu nho
        base = 300.0 + 2600.0 * ((pwm / 255.0) ** 0.72)
        out[pwm] = [round(base + rng.gauss(0.0, 28.0), 1) for _ in range(n_samples)]
    return out


def probe_hardware(alice_port: str, bob_port: str, n_samples: int = 20, wait_s: float = 0.35) -> Dict[int, List[float]]:
    import serial
    a = serial.Serial(alice_port, 115200, timeout=1.0)
    b = serial.Serial(bob_port, 115200, timeout=1.0)
    time.sleep(1.5)
    out: Dict[int, List[float]] = {}
    try:
        a.write(b"0\n")
        b.write(b"0,300\n")
        time.sleep(0.5)
        for pwm in PWM_LEVELS:
            vals: List[float] = []
            for _ in range(n_samples):
                a.write(b"L:0\n")
                time.sleep(wait_s)
                b.write(b"R\n")
                dark_line = b.readline().decode("utf-8", errors="ignore").strip()
                a.write(f"L:{pwm}\n".encode("ascii"))
                time.sleep(wait_s)
                b.write(b"R\n")
                light_line = b.readline().decode("utf-8", errors="ignore").strip()
                if dark_line.startswith("LDR:") and light_line.startswith("LDR:"):
                    vals.append(float(light_line.split(":")[1]) - float(dark_line.split(":")[1]))
            out[pwm] = vals
    finally:
        a.write(b"L:0\n")
        a.close()
        b.close()
    return out


def summarize(data: Dict[int, List[float]]) -> bool:
    means = []
    print(f"{'PWM':>6} | {'Mean':>8} | {'SD':>7} | {'Min':>7} | {'Max':>7} | {'N':>3}")
    print("-" * 52)
    for pwm in PWM_LEVELS:
        vals = data.get(pwm, [])
        if not vals:
            print(f"{pwm:>6} | {'(rong)':>8}")
            return False
        m = statistics.mean(vals)
        sd = statistics.stdev(vals) if len(vals) > 1 else 0.0
        means.append(m)
        print(f"{pwm:>6} | {m:>8.1f} | {sd:>7.1f} | {min(vals):>7.1f} | {max(vals):>7.1f} | {len(vals):>3}")
    mono = all(means[i] < means[i + 1] for i in range(len(means) - 1))
    print("-" * 52)
    print(f"Don dieu tang theo PWM: {'CO' if mono else 'KHONG'}")
    if mono:
        gaps = [means[i + 1] - means[i] for i in range(len(means) - 1)]
        print(f"Khoang cach nho nhat giua 2 muc: {min(gaps):.1f} ADC")
    return mono


def main() -> int:
    parser = argparse.ArgumentParser(description="Do duong cong LDR theo PWM Laser.")
    parser.add_argument("--sim", action="store_true", help="Chay che do mo phong")
    parser.add_argument("--alice", default="", help="Cong COM Alice (vd COM3)")
    parser.add_argument("--bob", default="", help="Cong COM Bob (vd COM4)")
    parser.add_argument("--samples", type=int, default=20, help="So mau moi muc PWM")
    args = parser.parse_args()

    if args.sim or not (args.alice and args.bob):
        print("[Che do mo phong] Khong co cong COM, dung du lieu gia lap LDR.")
        data = probe_simulated(args.samples)
    else:
        data = probe_hardware(args.alice, args.bob, args.samples)
    ok = summarize(data)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

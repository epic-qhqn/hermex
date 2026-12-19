"""Ghep nhat ky Alice + Bob (xuat rieng tu app) thanh bang 12 cot, chay ngoai tuyen.

Dung:
    py -3.14 experiments/merge_tn5.py alice_log.csv bob_log.csv [ra.csv]
"""
import csv
import sys


def merge(alice_path: str, bob_path: str, out_path: str) -> int:
    with open(alice_path, newline="", encoding="utf-8") as f:
        alice = {int(r["round"]): r for r in csv.DictReader(f)}
    with open(bob_path, newline="", encoding="utf-8") as f:
        bob = list(csv.DictReader(f))
    n = 0
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "round", "alice_basis", "alice_bit", "alice_angle",
            "bob_basis", "bob_angle", "adc_median", "bob_bit",
            "norm_L", "is_blocked", "basis_match", "is_sample",
        ])
        for b in bob:
            a = alice.get(int(b["round"]))
            if a is None:
                continue
            w.writerow([
                b["round"], a["alice_basis"], a["alice_bit"], a["alice_angle"],
                b["bob_basis"], b["bob_angle"], b["adc_median"], b["bob_bit"],
                b["norm_L"], b["is_blocked"],
                int(a["alice_basis"] == b["bob_basis"]), b["is_sample"],
            ])
            n += 1
    return n


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    out = sys.argv[3] if len(sys.argv) > 3 else "merged_tn5.csv"
    print(f"Da ghep {merge(sys.argv[1], sys.argv[2], out)} luot -> {out}")

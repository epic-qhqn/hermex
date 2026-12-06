#!/usr/bin/env python3
"""Phan tich du lieu TN0-TN5 tu data/ va xuat 2 bieu do 300 DPI vao figures/."""

import argparse
import csv
import glob
import json
import math
import os
import re
import statistics
import sys
from typing import Dict, List, Optional, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Cau hinh font ho tro tieng Viet chuan va nen trang sach se
plt.rcParams["font.family"] = "sans-serif"
plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial", "Segoe UI", "Tahoma"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["figure.facecolor"] = "white"
plt.rcParams["axes.facecolor"] = "white"


def _load_session(folder: str) -> Optional[dict]:
    raw_path = os.path.join(folder, "raw.csv")
    meta_path = os.path.join(folder, "meta.json")
    if not os.path.isfile(raw_path):
        return None
    meta = {}
    if os.path.isfile(meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
        except Exception:
            meta = {}
    rows = []
    with open(raw_path, "r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rows.append(row)
    if not rows:
        return None
    return {"folder_name": os.path.basename(folder), "path": folder, "meta": meta, "rows": rows}


def discover_sessions(data_dir: str) -> Dict[str, List[dict]]:
    grouped: Dict[str, List[dict]] = {f"TN{i}": [] for i in range(6)}
    if not os.path.isdir(data_dir):
        return grouped
    for entry in sorted(os.listdir(data_dir)):
        full = os.path.join(data_dir, entry)
        if not os.path.isdir(full):
            continue
        m = re.match(r"^(TN[0-5])_", entry, flags=re.IGNORECASE)
        if not m:
            continue
        key = m.group(1).upper()
        sess = _load_session(full)
        if sess is not None:
            grouped[key].append(sess)
    return grouped


def _to_float(val, default=None):
    try:
        if val is None or val == "":
            return default
        return float(val)
    except (ValueError, TypeError):
        return default


def _to_int(val, default=None):
    try:
        if val is None or val == "":
            return default
        return int(float(val))
    except (ValueError, TypeError):
        return default


def _mean_sd(vals: List[float]) -> Tuple[float, float]:
    if not vals:
        return 0.0, 0.0
    m = statistics.mean(vals)
    sd = statistics.stdev(vals) if len(vals) > 1 else 0.0
    return m, sd


def _normalize_condition_key(cond: str) -> str:
    c = (cond or "").strip().lower().replace(",", ".").replace("-", "_").replace(" ", "_")
    if "vat_can" in c or "vatcan" in c or "duc" in c or "chan" in c:
        return "vat_can"
    if "nhua" in c or "trong" in c:
        return "nhua_trong"
    m = re.search(r"eve[_\s]*([0-9]+(?:\.[0-9]+)?)", c)
    if m:
        ang = float(m.group(1))
        ang_str = f"{ang:g}"
        return f"eve_{ang_str}"
    if "den_tat" in c or "tat_den" in c:
        return "den_tat"
    if "den_bat" in c or "bat_den" in c:
        return "den_bat"
    return c or "khac"


def analyze_tn0(sessions: List[dict]) -> None:
    print("\n" + "=" * 78)
    print("PHU LUC (TN0) - NGHIEM THU DO DONG DEU NGUON SANG THEO GOC ALICE")
    print("=" * 78)
    if not sessions:
        print("  [Chua co du lieu TN0_uniformity_* trong data/]")
        return
    sess = sessions[-1]
    dark = float(sess["meta"].get("dark_baseline", {}).get("i_dark_median", 0.0))
    by_ang: Dict[int, List[float]] = {}
    for r in sess["rows"]:
        a = _to_int(r.get("alice_angle"))
        v = _to_float(r.get("adc_median"))
        if a is not None and v is not None:
            by_ang.setdefault(a, []).append(v - dark)
    means = [statistics.mean(vals) for vals in by_ang.values() if vals]
    cv = (statistics.stdev(means) / statistics.mean(means) * 100.0) if len(means) > 1 and statistics.mean(means) > 0 else 0.0
    print(f"Phien do moi nhat: {sess['folder_name']} | Nen toi I_dark = {dark:.1f}")
    print(f"Goc Alice (°) | So mau | ADC Net TB ± DLC")
    for a in sorted(by_ang):
        m, sd = _mean_sd(by_ang[a])
        print(f"  {a:>10d}° | {len(by_ang[a]):>6d} | {m:7.1f} ± {sd:5.1f}")
    print(f"=> He so bien thien (CV) nguon sang theo goc: {cv:.2f}%")


def analyze_tn1(sessions: List[dict]) -> Optional[dict]:
    print("\n" + "=" * 78)
    print("BANG 3.1 (TN1) - QUET MALUS 2D, DO RO SANG & SO SANH NGUONG CO DINH VS 2D")
    print("=" * 78)
    if not sessions:
        print("  [Chua co du lieu TN1_* trong data/]")
        return None

    sess = sessions[-1]
    dark = float(sess["meta"].get("dark_baseline", {}).get("i_dark_median", 0.0))

    cells: Dict[Tuple[int, int], List[float]] = {}
    for r in sess["rows"]:
        a = _to_int(r.get("alice_angle"))
        b = _to_int(r.get("bob_angle"))
        v = _to_float(r.get("adc_median"))
        if a is not None and b is not None and v is not None:
            cells.setdefault((a, b), []).append(v)

    angles = sorted({a for (a, _) in cells})
    same_vals = [statistics.mean(cells[(a, a)]) for a in angles if (a, a) in cells]
    orth_vals = []
    for a in angles:
        b_orth = a + 90 if a <= 90 else a - 90
        if (a, b_orth) in cells:
            orth_vals.append(statistics.mean(cells[(a, b_orth)]))
    all_means = [statistics.mean(v) for v in cells.values() if v]
    if same_vals and orth_vals and abs(statistics.mean(same_vals) - statistics.mean(orth_vals)) >= 30.0:
        polarity = 1 if statistics.mean(same_vals) >= statistics.mean(orth_vals) else -1
    elif all_means:
        polarity = -1 if (dark - min(all_means)) >= (max(all_means) - dark) else 1
    else:
        polarity = -1 if dark >= 2500 else 1

    # Tu dong kiem tra xem 2 phim phan cuc co bi lech truc co khi (boi so 15) khong
    mean_cell = {k: statistics.mean(v) for k, v in cells.items() if v}

    def _pair_contrast(delta: int) -> Tuple[float, float]:
        cs = []
        for b in (0, 45):
            a_br = (b + delta) % 180
            a_dk = (a_br + 90) % 180
            if (a_br, b) not in mean_cell or (a_dk, b) not in mean_cell:
                return -1e9, -1e9
            cs.append(polarity * (mean_cell[(a_br, b)] - mean_cell[(a_dk, b)]))
        return min(cs), sum(cs)

    min_0, sum_0 = _pair_contrast(0)
    best_offset = 0
    best_score = (min_0, sum_0)
    for d in range(0, 180, 15):
        sc = _pair_contrast(d)
        if sc > best_score:
            best_score = sc
            best_offset = d
    offset_deg = 0 if (best_offset == 0 or best_score[0] < 120.0 or min_0 >= 0.88 * best_score[0]) else best_offset

    # Bang thong so theo tung goc Bob
    per_bob = {}
    leakages = []
    contrasts = []
    print(f"Phien TN1: {sess['folder_name']} | Tong cap goc: {len(cells)} | I_dark = {dark:.1f} | Polarity = {polarity}")
    if offset_deg != 0:
        print(f"[Thong bao] Phat hien lech truc phan cuc co khi: {offset_deg}° (tu dong quy chieu theo offset nay)")
    print("\n[1a] Do ro sang va nguong 2D theo tung goc Bob (BB84: 0, 45, 90, 135):")
    print("Goc Bob | I_sang(net) | I_toi(net) | Do ro sang (%) | Ti so S/T | Nguong 2D (net)")
    for b in angles:
        b_match = (b + offset_deg) % 180 if offset_deg != 0 else b
        b_orth = (b_match + 90) % 180 if offset_deg != 0 else (b + 90 if b <= 90 else b - 90)
        if (b_match, b) not in cells or (b_orth, b) not in cells:
            continue
        i_br = polarity * (statistics.mean(cells[(b_match, b)]) - dark)
        i_ex = polarity * (statistics.mean(cells[(b_orth, b)]) - dark)
        leak = max(0.0, i_ex / i_br * 100.0) if i_br > 0 else 0.0
        ratio = (i_br / i_ex) if i_ex > 0 else float("inf")
        thr_2d = (i_br + i_ex) / 2.0
        per_bob[b] = {"i_br": i_br, "i_ex": i_ex, "thr_2d": thr_2d, "leak": leak}
        if b in (0, 45, 90, 135):
            leakages.append(leak)
            if math.isfinite(ratio):
                contrasts.append(ratio)
            print(f"  {b:>4d}° | {i_br:11.1f} | {i_ex:10.1f} | {leak:13.2f}% | {ratio:9.2f} | {thr_2d:15.1f}")

    mean_leak = statistics.mean(leakages) if leakages else 0.0
    mean_contrast = statistics.mean(contrasts) if contrasts else 0.0
    print(f"  => Do ro sang TB (4 goc BB84): {mean_leak:.2f}% | Ti so sang/toi TB: {mean_contrast:.2f}x")

    # Sai so so voi dinh luat Malus cos^2(delta_theta)
    malus_by_delta: Dict[int, List[float]] = {}
    abs_errs = []
    sq_errs = []
    for (a, b), vals in cells.items():
        if b not in per_bob:
            continue
        span = per_bob[b]["i_br"] - per_bob[b]["i_ex"]
        if span <= 0:
            continue
        a_eff = ((a - offset_deg) % 180) if offset_deg != 0 else a
        delta = abs(a_eff - b)
        theory = math.cos(math.radians(delta)) ** 2
        for v in vals:
            net = polarity * (v - dark)
            norm_m = (net - per_bob[b]["i_ex"]) / span
            malus_by_delta.setdefault(delta, []).append(norm_m)
            err = norm_m - theory
            abs_errs.append(abs(err))
            sq_errs.append(err ** 2)

    mae_pct = statistics.mean(abs_errs) * 100.0 if abs_errs else 0.0
    rmse_pct = math.sqrt(statistics.mean(sq_errs)) * 100.0 if sq_errs else 0.0
    print(f"\n[1b] Doi chieu dinh luat Malus I_norm vs cos^2(delta_theta):")
    print(f"  - Sai so tuyet doi trung binh (MAE) : {mae_pct:.2f}%")
    print(f"  - Sai so toan phuong trung binh (RMSE): {rmse_pct:.2f}%")

    # So sanh loi bit nguong co dinh (1D static) vs nguong 2D theo tung goc Bob
    bb84_b_angles = [b for b in (0, 45, 90, 135) if b in per_bob]
    static_thr_net = statistics.mean([per_bob[b]["thr_2d"] for b in bb84_b_angles]) if bb84_b_angles else 0.0

    # Tap BB84 cung co so: Bob o goc 0/45 (chuan he thong) va ca 4 goc 0/45/90/135
    pair_map_alice = {
        (0 + offset_deg) % 180 if offset_deg != 0 else 0: ("+", 0),
        (90 + offset_deg) % 180 if offset_deg != 0 else 90: ("+", 1),
        (45 + offset_deg) % 180 if offset_deg != 0 else 45: ("x", 0),
        (135 + offset_deg) % 180 if offset_deg != 0 else 135: ("x", 1),
    }
    err_static_by_b: Dict[int, List[int]] = {b: [] for b in bb84_b_angles}
    err_2d_by_b: Dict[int, List[int]] = {b: [] for b in bb84_b_angles}

    for r in sess["rows"]:
        a = _to_int(r.get("alice_angle"))
        b = _to_int(r.get("bob_angle"))
        v = _to_float(r.get("adc_median"))
        if a not in pair_map_alice or b not in err_static_by_b or v is None:
            continue
        a_basis, a_bit = pair_map_alice[a]
        b_basis = "+" if b in (0, 90) else "x"
        if a_basis != b_basis:
            continue
        net = polarity * (v - dark)
        if b in (0, 45):
            bit_st = 0 if net >= static_thr_net else 1
            bit_2d = 0 if net >= per_bob[b]["thr_2d"] else 1
        else:
            bit_st = 1 if net >= static_thr_net else 0
            bit_2d = 1 if net >= per_bob[b]["thr_2d"] else 0
        err_static_by_b[b].append(int(bit_st != a_bit))
        err_2d_by_b[b].append(int(bit_2d != a_bit))

    print(f"\n[1c] Loi bit (BER %) khi dung nguong co dinh 1D (thr_net={static_thr_net:.1f}) vs nguong 2D:")
    print("Goc Bob | So luot | Loi nguong co dinh (%) | Loi nguong 2D (%)")
    all_st, all_2d = [], []
    bob_main_st, bob_main_2d = [], []
    for b in bb84_b_angles:
        st_list = err_static_by_b[b]
        d2_list = err_2d_by_b[b]
        if not st_list:
            continue
        st_pct = sum(st_list) / len(st_list) * 100.0
        d2_pct = sum(d2_list) / len(d2_list) * 100.0
        all_st.extend(st_list)
        all_2d.extend(d2_list)
        if b in (0, 45):
            bob_main_st.extend(st_list)
            bob_main_2d.extend(d2_list)
        print(f"  {b:>4d}° | {len(st_list):>7d} | {st_pct:21.2f}% | {d2_pct:16.2f}%")

    if bob_main_st:
        print(
            f"  Tong (Bob 0° & 45°): Loi co dinh = {sum(bob_main_st)/len(bob_main_st)*100:.2f}% "
            f"| Loi 2D = {sum(bob_main_2d)/len(bob_main_2d)*100:.2f}%"
        )
    if all_st:
        print(
            f"  Tong (ca 4 goc BB84): Loi co dinh = {sum(all_st)/len(all_st)*100:.2f}% "
            f"| Loi 2D = {sum(all_2d)/len(all_2d)*100:.2f}%"
        )

    return {
        "malus_by_delta": malus_by_delta,
        "mae_pct": mae_pct,
        "rmse_pct": rmse_pct,
        "mean_leak_pct": mean_leak,
        "per_bob": per_bob,
        "static_thr_net": static_thr_net,
    }


def analyze_tn2(sessions: List[dict], tn1_info: Optional[dict]) -> Optional[dict]:
    print("\n" + "=" * 78)
    print("BANG 3.2 (TN2) - DAP UNG THOI GIAN CHO LDR O 4 MUC WAIT_MS")
    print("=" * 78)
    if not sessions:
        print("  [Chua co du lieu TN2_* trong data/]")
        return None

    sess = sessions[-1]
    dark = float(sess["meta"].get("dark_baseline", {}).get("i_dark_median", 0.0))
    by_wait_bright: Dict[int, List[float]] = {}
    by_wait_dark: Dict[int, List[float]] = {}
    by_wait_err: Dict[int, List[int]] = {}

    thr_net_0 = tn1_info["per_bob"][0]["thr_2d"] if (tn1_info and 0 in tn1_info["per_bob"]) else None

    for r in sess["rows"]:
        w = _to_int(r.get("wait_ms"))
        b = _to_int(r.get("bob_angle"))
        v = _to_float(r.get("adc_median"))
        if w is None or b is None or v is None:
            continue
        net = v - dark
        if b == 0:
            by_wait_bright.setdefault(w, []).append(net)
            if thr_net_0 is not None:
                by_wait_err.setdefault(w, []).append(int(net < thr_net_0))
        elif b == 90:
            by_wait_dark.setdefault(w, []).append(net)
            if thr_net_0 is not None:
                by_wait_err.setdefault(w, []).append(int(net >= thr_net_0))

    waits = sorted(set(by_wait_bright) | set(by_wait_dark))
    if not waits:
        print("  [File TN2 rong]")
        return None

    ref_w = max(waits)
    ref_bright = statistics.mean(by_wait_bright[ref_w]) if by_wait_bright.get(ref_w) else 1.0
    ref_dark = statistics.mean(by_wait_dark[ref_w]) if by_wait_dark.get(ref_w) else 0.0
    ref_span = max(1.0, abs(ref_bright - ref_dark))

    print(f"Phien TN2: {sess['folder_name']} | Moc on dinh tham chieu: wait = {ref_w} ms")
    print("wait_ms | 90->0° TB ± DLC   | Dat on dinh (%) | 0->90° TB ± DLC   | Loi chuyen trang thai (%)")

    summary_rows = []
    for w in waits:
        mb, sdb = _mean_sd(by_wait_bright.get(w, []))
        md, sdd = _mean_sd(by_wait_dark.get(w, []))
        settle_pct = max(0.0, min(115.0, (mb - ref_dark) / ref_span * 100.0))
        errs = by_wait_err.get(w, [])
        err_pct = (sum(errs) / len(errs) * 100.0) if errs else 0.0
        summary_rows.append({
            "wait_ms": w,
            "bright_mean": mb,
            "bright_sd": sdb,
            "dark_mean": md,
            "dark_sd": sdd,
            "settle_pct": settle_pct,
            "err_pct": err_pct,
        })
        print(
            f"  {w:>4d}  | {mb:7.1f} ± {sdb:5.1f}   | {settle_pct:14.1f}% | {md:7.1f} ± {sdd:5.1f}   | {err_pct:24.2f}%"
        )

    # Chon muc wait nho nhat dat >= 95% on dinh va loi <= 2% (hoac nho nhat)
    candidates = [x for x in summary_rows if x["settle_pct"] >= 95.0 and x["err_pct"] <= 2.0]
    if not candidates:
        candidates = [x for x in summary_rows if x["settle_pct"] >= 90.0]
    optimal = candidates[0] if candidates else summary_rows[-1]
    print(f"=> Thoi gian cho LDR toi uu de xuat: {optimal['wait_ms']} ms (on dinh {optimal['settle_pct']:.1f}%, loi {optimal['err_pct']:.2f}%)")
    return {"rows": summary_rows, "optimal_wait_ms": optimal["wait_ms"]}


def _extract_session_metrics(sess: dict) -> dict:
    """Tinh QBER va L (tren bit 0 trung co so) tu raw.csv cua 1 phien BB84."""
    rows = sess["rows"]
    sifted_err = []
    l_bit0 = []
    blocked = []

    for r in rows:
        matched = _to_int(r.get("matched"), 0)
        a_bit = _to_int(r.get("alice_bit"))
        b_bit = _to_int(r.get("bob_bit"))
        norm_l = _to_float(r.get("norm_L"))
        blk = _to_int(r.get("is_blocked"), 0)
        blocked.append(blk)
        if matched == 1 and a_bit is not None and b_bit is not None:
            sifted_err.append(int(a_bit != b_bit))
            if a_bit == 0 and norm_l is not None:
                l_bit0.append(norm_l)

    qber_pct = (sum(sifted_err) / len(sifted_err) * 100.0) if sifted_err else 0.0
    mean_l, sd_l = _mean_sd(l_bit0)
    blk_ratio = (sum(blocked) / len(blocked) * 100.0) if blocked else 0.0
    cond_raw = sess["meta"].get("condition", "")
    return {
        "folder": sess["folder_name"],
        "condition": cond_raw,
        "cond_key": _normalize_condition_key(cond_raw),
        "n_rounds": len(rows),
        "n_sifted": len(sifted_err),
        "qber_pct": qber_pct,
        "mean_L": mean_l,
        "sd_L": sd_l,
        "blocked_pct": blk_ratio,
        "meta": sess["meta"],
    }


def analyze_tn3(sessions: List[dict]) -> List[dict]:
    print("\n" + "=" * 78)
    print("BANG 3.3 (TN3) - KENH SACH (TAT DEN / BAT DEN)")
    print("=" * 78)
    if not sessions:
        print("  [Chua co du lieu TN3_* trong data/]")
        return []

    items = [_extract_session_metrics(s) for s in sessions]
    print("Phien do                  | Dieu kien   | Luot | Sifted | QBER (%) | L_nen (bit0) TB ± DLC")
    for it in items:
        print(
            f"  {it['folder']:<23s} | {it['cond_key']:<11s} | {it['n_rounds']:4d} | {it['n_sifted']:6d} "
            f"| {it['qber_pct']:7.2f}% | {it['mean_L']:6.3f} ± {it['sd_L']:5.3f}"
        )

    for key, label in [("den_tat", "Tat den phong"), ("den_bat", "Bat den phong")]:
        sub = [it for it in items if it["cond_key"] == key]
        if sub:
            qm, qsd = _mean_sd([x["qber_pct"] for x in sub])
            lm, lsd = _mean_sd([x["mean_L"] for x in sub])
            print(f"  => {label:<16s} ({len(sub)} phien): QBER = {qm:.2f} ± {qsd:.2f}% | L = {lm:.3f} ± {lsd:.3f}")

    qm_all, qsd_all = _mean_sd([x["qber_pct"] for x in items])
    lm_all, lsd_all = _mean_sd([x["mean_L"] for x in items])
    print(f"  => TONG HOP TN3 ({len(items)} phien): QBER nen = {qm_all:.2f} ± {qsd_all:.2f}% | L nen = {lm_all:.3f} ± {lsd_all:.3f}")
    return items


def analyze_tn4(sessions: List[dict]) -> List[dict]:
    print("\n" + "=" * 78)
    print("BANG 3.4 (TN4) - KENH BAT THUONG (5 GOC EVE + NHUA TRONG + VAT CAN DUC)")
    print("=" * 78)
    if not sessions:
        print("  [Chua co du lieu TN4_* trong data/]")
        return []

    items = [_extract_session_metrics(s) for s in sessions]
    order = ["nhua_trong", "eve_0", "eve_22.5", "eve_45", "eve_67.5", "eve_90", "vat_can"]
    label_map = {
        "nhua_trong": "Tam nhua trong suot (doi chung)",
        "eve_0": "Eve goc 0°",
        "eve_22.5": "Eve goc 22,5°",
        "eve_45": "Eve goc 45°",
        "eve_67.5": "Eve goc 67,5°",
        "eve_90": "Eve goc 90°",
        "vat_can": "Vat can duc (tay/giay)",
    }

    by_key: Dict[str, List[dict]] = {}
    for it in items:
        by_key.setdefault(it["cond_key"], []).append(it)

    keys_sorted = [k for k in order if k in by_key] + [k for k in sorted(by_key) if k not in order]
    print("Dieu kien                        | So phien | QBER TB ± DLC (%) | L_bit0 TB ± DLC   | Mat tin hieu (%)")
    for k in keys_sorted:
        sub = by_key[k]
        qm, qsd = _mean_sd([x["qber_pct"] for x in sub])
        lm, lsd = _mean_sd([x["mean_L"] for x in sub])
        bm, _ = _mean_sd([x["blocked_pct"] for x in sub])
        disp = label_map.get(k, k)
        print(f"  {disp:<31s} | {len(sub):>8d} | {qm:6.2f} ± {qsd:5.2f}%   | {lm:6.3f} ± {lsd:5.3f} | {bm:15.1f}%")
    return items


def analyze_threshold_sweep(
    tn3_items: List[dict],
    tn4_items: List[dict],
    save_path: Optional[str] = None,
    optimal_wait_ms: Optional[int] = None,
) -> Tuple[float, float]:
    print("\n" + "=" * 78)
    print("BANG 3.5 - CHON CAP NGUONG TOI UU (t_Q, t_L) THEO TPR VA FPR")
    print("=" * 78)

    safe_sessions = list(tn3_items) + [x for x in tn4_items if x["cond_key"] == "nhua_trong"]
    eve_sessions = [x for x in tn4_items if x["cond_key"].startswith("eve_")]

    if not safe_sessions or not eve_sessions:
        print("  [Can du ca du lieu kenh sach (TN3/nhua_trong) va du lieu Eve (TN4) de toi uu nguong]")
        return 11.0, 0.80

    tq_grid = [8.0, 10.0, 11.0, 12.0, 15.0]
    tl_grid = [0.0, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90]

    candidates = []
    for tq in tq_grid:
        for tl in tl_grid:
            tp = sum(1 for x in eve_sessions if (x["qber_pct"] > tq or x["mean_L"] < tl))
            fp = sum(1 for x in safe_sessions if (x["qber_pct"] > tq or x["mean_L"] < tl))
            tpr = tp / len(eve_sessions) * 100.0
            fpr = fp / len(safe_sessions) * 100.0
            # Diem uu tien: toi da TPR, toi thieu FPR, gan moc vat ly (11%, 0.80)
            score = tpr - 1.5 * fpr - 0.05 * abs(tq - 11.0) - 2.0 * abs(tl - 0.80)
            candidates.append({
                "tq": tq,
                "tl": tl,
                "tp": tp,
                "n_eve": len(eve_sessions),
                "fp": fp,
                "n_safe": len(safe_sessions),
                "tpr": tpr,
                "fpr": fpr,
                "score": score,
            })

    # In bang cac ung vien tieu bieu (chi QBER vs ket hop QBER+L)
    best = max(candidates, key=lambda c: c["score"])
    show_list = []
    for c in candidates:
        if c["tl"] == 0.0 and c["tq"] in (11.0, 12.0):
            show_list.append(("Chi dung QBER", c))
        elif c["tq"] == 11.0 and c["tl"] in (0.70, 0.75, 0.80, 0.85):
            show_list.append(("Ket hop QBER+L", c))
        elif c == best:
            show_list.append(("TOI UU DE XUAT", c))

    # Loai trung lap giu thu tu
    seen = set()
    print(f"Tong mau danh gia: {len(safe_sessions)} phien an toan (TN3+nhua_trong) | {len(eve_sessions)} phien Eve (TN4)")
    print("Che do          |  t_Q (%) |  t_L  | Phat hien dung (TPR) | Bao nham (FPR)")
    for tag, c in show_list:
        key = (c["tq"], c["tl"])
        if key in seen:
            continue
        seen.add(key)
        mark = " <-- TOI UU" if c == best else ""
        print(
            f"  {tag:<13s} | {c['tq']:7.1f}% | {c['tl']:5.2f} | "
            f"{c['tp']:2d}/{c['n_eve']:<2d} ({c['tpr']:5.1f}%)      | "
            f"{c['fp']:2d}/{c['n_safe']:<2d} ({c['fpr']:5.1f}%){mark}"
        )

    if save_path and os.path.isfile(save_path):
        try:
            with open(save_path, "r", encoding="utf-8") as f:
                calib = json.load(f)
            calib["t_q"] = best["tq"]
            calib["t_l"] = best["tl"] if best["tl"] > 0 else 0.80
            if optimal_wait_ms is not None:
                calib["optimal_wait_ms"] = optimal_wait_ms
            with open(save_path, "w", encoding="utf-8") as f:
                json.dump(calib, f, ensure_ascii=False, indent=2)
            print(f"=> Da luu nguong toi uu t_Q={calib['t_q']}%, t_L={calib['t_l']} vao {os.path.basename(save_path)}")
        except Exception as e:
            print(f"[Canh bao] Khong cap nhat duoc calib_2d.json: {e}")

    return best["tq"], (best["tl"] if best["tl"] > 0 else 0.80)


def analyze_tn5(sessions: List[dict]) -> None:
    print("\n" + "=" * 78)
    print("BANG 3.6 (TN5) - THONG KE KIEM THU THUC TE & NGAU NHIEN KHONG BAO TRUOC")
    print("=" * 78)
    if not sessions:
        print("  [Chua co du lieu TN5_* trong data/]")
        return

    items = [_extract_session_metrics(s) for s in sessions]
    total = len(items)
    correct_cls = 0
    attack_total = 0
    attack_blocked = 0
    safe_total = 0
    safe_sha_ok = 0
    parity_counts = []

    print("Phien do                  | Thuc te      | Phan loai | QBER   | L_bit0 | Sua Parity | SHA-256")
    for it in items:
        meta = it["meta"]
        pred = meta.get("channel_status", "?")
        tn5 = meta.get("tn5", {})
        gt = _normalize_condition_key(tn5.get("ground_truth", it["condition"]))
        if gt in ("sach", "den_tat", "den_bat", "nhua_trong"):
            expected = "GREEN"
            safe_total += 1
            if pred == "GREEN" and tn5.get("sha256_match"):
                safe_sha_ok += 1
        elif gt == "vat_can":
            expected = "YELLOW"
            attack_total += 1
            if not tn5.get("file_transferred", False):
                attack_blocked += 1
        else:
            expected = "RED"
            attack_total += 1
            if not tn5.get("file_transferred", False):
                attack_blocked += 1

        if pred == expected:
            correct_cls += 1

        p_fix = _to_int(tn5.get("parity_corrected_bits"), 0)
        if pred == "GREEN":
            parity_counts.append(p_fix)
        sha_txt = "KHOP" if tn5.get("sha256_match") else ("CHAN" if not tn5.get("file_transferred", True) else "LECH")
        print(
            f"  {it['folder']:<23s} | {gt:<12s} | {pred:<9s} | {it['qber_pct']:5.1f}% | {it['mean_L']:6.3f} | "
            f"{p_fix:10d} | {sha_txt}"
        )

    print("\nTong hop TN5:")
    print(f"  - Tong so phien kiem thu                  : {total}")
    print(f"  - Phan loai dung 3 trang thai (Xanh/Vang/Do): {correct_cls}/{total} ({correct_cls/total*100:.1f}%)")
    if attack_total:
        print(f"  - Chan gui tep dung khi co vat can / Eve   : {attack_blocked}/{attack_total} ({attack_blocked/attack_total*100:.1f}%)")
    if safe_total:
        print(f"  - Truyen & giai ma khop SHA-256 khi an toan: {safe_sha_ok}/{safe_total} ({safe_sha_ok/safe_total*100:.1f}%)")
    if parity_counts:
        print(f"  - So bit sua bang Parity check (TB/phien)  : {statistics.mean(parity_counts):.2f} bit")


def plot_hinh_3_2(tn1_info: Optional[dict], tn2_info: Optional[dict], fig_dir: str) -> Optional[str]:
    if not tn1_info and not tn2_info:
        print("\n[Ve hinh 3.2] Bo qua vi chua co du lieu that TN1 va TN2 trong data/.")
        return None

    os.makedirs(fig_dir, exist_ok=True)
    out_path = os.path.join(fig_dir, "hinh_3_2_malus_ldr.png")

    fig, axes = plt.subplots(1, 2, figsize=(12.6, 5.2), dpi=300)
    fig.patch.set_facecolor("white")

    # (a) Malus thuc nghiem vs ly thuyet
    ax1 = axes[0]
    ax1.set_facecolor("white")
    theta_smooth = np.linspace(0, 180, 361)
    ax1.plot(
        theta_smooth,
        np.cos(np.radians(theta_smooth)) ** 2,
        "--",
        color="#1f4e79",
        linewidth=2.0,
        label="Lý thuyết Malus: cos²(Δθ)",
    )
    if tn1_info and tn1_info["malus_by_delta"]:
        deltas = sorted(tn1_info["malus_by_delta"])
        means = [statistics.mean(tn1_info["malus_by_delta"][d]) for d in deltas]
        sds = [
            statistics.stdev(tn1_info["malus_by_delta"][d]) if len(tn1_info["malus_by_delta"][d]) > 1 else 0.0
            for d in deltas
        ]
        ax1.errorbar(
            deltas,
            means,
            yerr=sds,
            fmt="o",
            color="#c0392b",
            ecolor="#e67e22",
            elinewidth=1.4,
            capsize=3.5,
            markersize=5.5,
            label="Đo thực tế (TB ± ĐLC)",
        )
        note = f"MAE = {tn1_info['mae_pct']:.2f}%\nĐộ rò sáng TB = {tn1_info['mean_leak_pct']:.2f}%"
        ax1.text(
            0.34,
            0.52,
            note,
            transform=ax1.transAxes,
            fontsize=9.5,
            bbox=dict(boxstyle="round,pad=0.4", facecolor="#f8f9fa", edgecolor="#adb5bd"),
        )
    else:
        ax1.text(0.5, 0.5, "Chưa có dữ liệu đo TN1", ha="center", va="center", transform=ax1.transAxes)

    ax1.set_title("(a) Đường cong Malus thực nghiệm vs Lý thuyết", fontsize=11.5, fontweight="bold", pad=10)
    ax1.set_xlabel("Độ lệch góc phân cực Δθ = |θ_Alice - θ_Bob| (độ)", fontsize=10)
    ax1.set_ylabel("Cường độ chuẩn hóa I_norm", fontsize=10)
    ax1.set_xlim(-5, 185)
    ax1.set_ylim(-0.08, 1.15)
    ax1.set_xticks(range(0, 181, 30))
    ax1.grid(True, linestyle=":", alpha=0.5)
    ax1.legend(loc="upper center", fontsize=9, frameon=True, facecolor="white")

    # (b) Dap ung thoi gian cho LDR
    ax2 = axes[1]
    ax2.set_facecolor("white")
    if tn2_info and tn2_info["rows"]:
        rows = tn2_info["rows"]
        waits = [r["wait_ms"] for r in rows]
        settle = [r["settle_pct"] for r in rows]
        errs = [r["err_pct"] for r in rows]
        opt_w = tn2_info["optimal_wait_ms"]

        l1 = ax2.plot(
            waits,
            settle,
            "-o",
            color="#1e8449",
            linewidth=2.2,
            markersize=6.5,
            label="Mức đạt ổn định Tối→Sáng (%)",
        )
        ax2.axhline(95.0, color="#1e8449", linestyle=":", linewidth=1.2, alpha=0.7)
        ax2.axvline(opt_w, color="#2980b9", linestyle="--", linewidth=1.6, label=f"Thời gian chờ tối ưu ({opt_w} ms)")

        ax2_r = ax2.twinx()
        l2 = ax2_r.plot(
            waits,
            errs,
            "-s",
            color="#c0392b",
            linewidth=1.8,
            markersize=5.5,
            label="Lỗi chuyển trạng thái (%)",
        )
        ax2_r.set_ylabel("Tỉ lệ lỗi chuyển trạng thái (%)", fontsize=10, color="#c0392b")
        ax2_r.tick_params(axis="y", labelcolor="#c0392b")
        ax2_r.set_ylim(-2, max(20, max(errs) * 1.25 + 3))

        lines = l1 + l2 + [ax2.get_lines()[-1]]
        labels = [ln.get_label() for ln in lines]
        ax2.legend(lines, labels, loc="center right", fontsize=8.8, frameon=True, facecolor="white")
        ax2.set_xticks(waits)
    else:
        ax2.text(0.5, 0.5, "Chưa có dữ liệu đo TN2", ha="center", va="center", transform=ax2.transAxes)

    ax2.set_title("(b) Đáp ứng ổn định LDR theo thời gian chờ", fontsize=11.5, fontweight="bold", pad=10)
    ax2.set_xlabel("Thời gian chờ sau khi xoay servo (ms)", fontsize=10)
    ax2.set_ylabel("Mức đạt ổn định (%)", fontsize=10, color="#1e8449")
    ax2.tick_params(axis="y", labelcolor="#1e8449")
    ax2.set_ylim(0, 115)
    ax2.grid(True, linestyle=":", alpha=0.5)

    fig.tight_layout(pad=1.6)
    fig.savefig(
        out_path,
        dpi=300,
        facecolor="white",
        bbox_inches="tight",
        metadata={"Title": "Hinh 3.2 - Duong cong Malus va dap ung LDR", "Creator": "Hermex QKD"},
    )
    plt.close(fig)
    print(f"\n[Da xuat anh] {out_path}")
    return out_path


def plot_hinh_3_3(
    tn3_items: List[dict],
    tn4_items: List[dict],
    t_q: float,
    t_l: float,
    fig_dir: str,
    t_block: float = 0.20,
) -> Optional[str]:
    if not tn3_items and not tn4_items:
        print("[Ve hinh 3.3] Bo qua vi chua co du lieu that TN3/TN4 trong data/.")
        return None

    os.makedirs(fig_dir, exist_ok=True)
    out_path = os.path.join(fig_dir, "hinh_3_3_tn4_qber_L.png")

    categories = [
        ("kenh_sach", "Kênh sạch\n(TN3)"),
        ("nhua_trong", "Nhựa trong\n(đối chứng)"),
        ("eve_0", "Eve 0°"),
        ("eve_22.5", "Eve 22,5°"),
        ("eve_45", "Eve 45°"),
        ("eve_67.5", "Eve 67,5°"),
        ("eve_90", "Eve 90°"),
        ("vat_can", "Vật cản đục"),
    ]

    by_cat: Dict[str, List[dict]] = {}
    if tn3_items:
        by_cat["kenh_sach"] = list(tn3_items)
    for it in tn4_items:
        by_cat.setdefault(it["cond_key"], []).append(it)

    active = [(k, lbl) for k, lbl in categories if k in by_cat]
    if not active:
        return None

    x = np.arange(len(active))
    q_means, q_sds, l_means, l_sds = [], [], [], []
    colors_q, colors_l = [], []
    eve_225_idx = None

    for i, (k, _) in enumerate(active):
        sub = by_cat[k]
        qm, qsd = _mean_sd([s["qber_pct"] for s in sub])
        lm, lsd = _mean_sd([s["mean_L"] for s in sub])
        q_means.append(qm)
        q_sds.append(qsd)
        l_means.append(lm)
        l_sds.append(lsd)
        if k in ("kenh_sach", "nhua_trong"):
            colors_q.append("#27ae60")
            colors_l.append("#27ae60")
        elif k == "vat_can":
            colors_q.append("#d4ac0d")
            colors_l.append("#d4ac0d")
        elif k == "eve_22.5":
            eve_225_idx = i
            colors_q.append("#e67e22")
            colors_l.append("#c0392b")
        else:
            colors_q.append("#c0392b")
            colors_l.append("#c0392b")

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11.5, 7.2), dpi=300, sharex=True)
    fig.patch.set_facecolor("white")

    # Tang tren: QBER (%)
    bars1 = ax1.bar(x, q_means, yerr=q_sds, capsize=4, width=0.56, color=colors_q, edgecolor="#2c3e50", linewidth=0.8)
    ax1.axhline(t_q, color="#c0392b", linestyle="--", linewidth=1.6, label=f"Ngưỡng cảnh báo t_Q = {t_q:.1f}%")
    ax1.set_ylabel("QBER (%)", fontsize=10.5, fontweight="bold")
    ax1.set_title("So sánh QBER và mức sáng chuẩn hóa L theo điều kiện kênh truyền (TN3 & TN4)", fontsize=12, fontweight="bold", pad=10)
    ax1.set_ylim(0, max(35.0, max(q + sd for q, sd in zip(q_means, q_sds)) + 14.0))
    ax1.grid(True, axis="y", linestyle=":", alpha=0.5)
    ax1.legend(loc="upper left", fontsize=9.5, frameon=True, facecolor="white")

    for rect, val, sd in zip(bars1, q_means, q_sds):
        ax1.text(rect.get_x() + rect.get_width() / 2.0, val + sd + 1.0, f"{val:.1f}%", ha="center", va="bottom", fontsize=8.8)

    # Tang duoi: Muc sang chuan hoa L
    bars2 = ax2.bar(x, l_means, yerr=l_sds, capsize=4, width=0.56, color=colors_l, edgecolor="#2c3e50", linewidth=0.8)
    ax2.axhline(t_l, color="#c0392b", linestyle="--", linewidth=1.6, label=f"Ngưỡng bất thường t_L = {t_l:.2f}")
    ax2.axhline(t_block, color="#b7950b", linestyle=":", linewidth=1.6, label=f"Ngưỡng mất tín hiệu t_block = {t_block:.2f}")
    ax2.set_ylabel("Mức sáng chuẩn hóa L", fontsize=10.5, fontweight="bold")
    ax2.set_ylim(0, max(1.25, max(l + sd for l, sd in zip(l_means, l_sds)) + 0.28))
    ax2.set_xticks(x)
    ax2.set_xticklabels([lbl for _, lbl in active], fontsize=9.5)
    ax2.grid(True, axis="y", linestyle=":", alpha=0.5)
    ax2.legend(loc="upper right", fontsize=9.5, frameon=True, facecolor="white")

    for rect, val, sd in zip(bars2, l_means, l_sds):
        ax2.text(rect.get_x() + rect.get_width() / 2.0, val + sd + 0.03, f"{val:.2f}", ha="center", va="bottom", fontsize=8.8)

    # Danh dau noi bat goc 22,5 do
    if eve_225_idx is not None:
        for ax in (ax1, ax2):
            ax.axvspan(eve_225_idx - 0.42, eve_225_idx + 0.42, color="#fdebd0", alpha=0.55, zorder=0)
        bars1[eve_225_idx].set_linewidth(2.0)
        bars2[eve_225_idx].set_linewidth(2.0)
        ax2.annotate(
            "Góc 22,5° (cần ngưỡng kép):\nL giảm rõ dù QBER gần t_Q",
            xy=(eve_225_idx + 0.26, max(0.05, l_means[eve_225_idx] * 0.82)),
            xytext=(min(len(active) - 1.5, eve_225_idx + 1.15), min(1.08, max(0.88, l_means[eve_225_idx] + 0.28))),
            fontsize=8.8,
            fontweight="bold",
            color="#922b21",
            bbox=dict(boxstyle="round,pad=0.35", facecolor="#fef5e7", edgecolor="#c0392b"),
            arrowprops=dict(arrowstyle="->", color="#c0392b", lw=1.4),
        )

    fig.tight_layout(pad=1.5)
    fig.savefig(
        out_path,
        dpi=300,
        facecolor="white",
        bbox_inches="tight",
        metadata={"Title": "Hinh 3.3 - QBER va muc sang chuan hoa L (TN4)", "Creator": "Hermex QKD"},
    )
    plt.close(fig)
    print(f"[Da xuat anh] {out_path}")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Phan tich du lieu TN0-TN5 va xuat do thi 300 DPI")
    parser.add_argument("--data-dir", default=os.path.join(ROOT_DIR, "data"), help="Thu muc chua du lieu TN*")
    parser.add_argument("--fig-dir", default=os.path.join(ROOT_DIR, "figures"), help="Thu muc luu anh do thi")
    parser.add_argument("--save-thresholds", action="store_true", help="Ghi nguong toi uu vao calib_2d.json")
    args = parser.parse_args()

    sessions = discover_sessions(args.data_dir)
    analyze_tn0(sessions["TN0"])
    tn1_info = analyze_tn1(sessions["TN1"])
    tn2_info = analyze_tn2(sessions["TN2"], tn1_info)
    tn3_items = analyze_tn3(sessions["TN3"])
    tn4_items = analyze_tn4(sessions["TN4"])

    calib_path = os.path.join(ROOT_DIR, "calib_2d.json") if args.save_thresholds else None
    opt_wait = tn2_info["optimal_wait_ms"] if tn2_info else None
    t_q, t_l = analyze_threshold_sweep(tn3_items, tn4_items, save_path=calib_path, optimal_wait_ms=opt_wait)
    analyze_tn5(sessions["TN5"])

    plot_hinh_3_2(tn1_info, tn2_info, args.fig_dir)
    plot_hinh_3_3(tn3_items, tn4_items, t_q, t_l, args.fig_dir)


if __name__ == "__main__":
    main()

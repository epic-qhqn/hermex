"""Quan ly cau hinh, bang hieu chuan calib_2d.json va phan tich moi truong tu dong."""
from datetime import datetime
import json
import os
import statistics
from typing import Dict, List, Optional, Tuple

from .qkd_engine import (
    ALICE_ANGLE_MAP,
    DEFAULT_LASER_PWM,
    DEFAULT_T_BLOCK,
    DEFAULT_T_L,
    DEFAULT_T_Q,
    DEFAULT_WAIT_MS,
)

CORE_DIR = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(CORE_DIR)
SRC_DIR = os.path.dirname(APP_DIR)
ROOT_DIR = os.path.dirname(SRC_DIR)

_SETTINGS_NAME = (
    "Hermex_settings.json"
    if os.path.isfile(os.path.join(APP_DIR, "Hermex_settings.json"))
    else "hermex_settings.json"
)
SETTINGS_PATH = os.path.join(APP_DIR, _SETTINGS_NAME)


def load_settings(path: str = SETTINGS_PATH) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_settings_role(
    path: str, role: str, values: dict, last_role: Optional[str] = None
) -> None:
    """Doc-ghi nguyen tu de 2 cua so Alice/Bob tren cung may khong de mat cau hinh nhau."""
    data = load_settings(path)
    data[role] = values
    if last_role:
        data["last_role"] = last_role
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except OSError:
        pass


def find_calib_2d_path() -> Optional[str]:
    for candidate in (
        os.path.join(ROOT_DIR, "calib_2d.json"),
        os.path.join(APP_DIR, "calib_2d.json"),
        os.path.join(ROOT_DIR, "legacy", "pyqt6", "calib_2d.json"),
    ):
        if os.path.isfile(candidate):
            return candidate
    return None


def load_calib_2d() -> Optional[dict]:
    path = find_calib_2d_path()
    if not path:
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def save_calib_2d(calib: dict, path: Optional[str] = None) -> str:
    dst = path or os.path.join(ROOT_DIR, "calib_2d.json")
    tmp = dst + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(calib, f, ensure_ascii=False, indent=2)
    os.replace(tmp, dst)
    return dst


def apply_servo_trim(angle: int, trim: int = 0) -> int:
    """Cong goc bu lech co khi servo (-15..+15 deg) va kep an toan [0..180]."""
    t = max(-15, min(15, int(trim)))
    return max(0, min(180, int(angle) + t))


def get_servo_trim(calib: Optional[dict], role: str) -> int:
    if not calib:
        return 0
    key = "servo_trim_alice" if str(role).lower() == "alice" else "servo_trim_bob"
    try:
        return max(-15, min(15, int(calib.get(key, 0))))
    except Exception:
        return 0


def get_bob_mirror(calib: Optional[dict]) -> bool:
    if not calib or "bob_mirror" not in calib:
        return True
    return bool(calib.get("bob_mirror", True))


def bob_physical_angle(angle: int, trim: int = 0, mirror: bool = True) -> int:
    """Anh xa goc logic BB84 cua Bob sang goc servo vat ly.
    Khi mirror=True (dat doi mat Alice): 0->180, 45->135, 90->90, 135->45.
    Nho do Bob chi xoay 45 deg giua co so '+' (180 deg) va 'x' (135 deg) thay vi 135 deg,
    dong nhat quang hoc vi cos^2(theta - 180 deg) = cos^2(theta) va tranh vung ket gan 0 deg.
    """
    a = int(angle) % 180
    base = (180 - a) if mirror else a
    return apply_servo_trim(base, trim)


def has_bad_calib_contrast(calib: Optional[dict]) -> Optional[str]:
    """Kiem tra per_bob_angle trong bang hieu chuan 2D.
    Tra ve chuoi canh bao tieng Viet neu co co so bi col_span_net <= 0, nguoc lai tra ve None.
    """
    per_bob = (calib or {}).get("per_bob_angle")
    if not isinstance(per_bob, dict) or not per_bob:
        return None
    bad_parts: List[str] = []
    label_map = {"0": "+ (0°)", "45": "× (45°)"}
    for key, info in per_bob.items():
        if not isinstance(info, dict):
            continue
        try:
            span = float(info.get("col_span_net", 0.0))
        except (TypeError, ValueError):
            continue
        if span <= 0.0:
            lbl = label_map.get(str(key), f"{key}°")
            bad_parts.append(f"{lbl}: {span:.0f} ADC")
    if not bad_parts:
        return None
    joined = ", ".join(bad_parts)
    return (
        f"Kết quả đo sáng chưa đạt ở cơ sở {joined} (độ chênh sáng/tối <= 0).\n"
        "Servo hoặc phim phân cực Bob có thể chưa tới đúng góc, chạy tạo khóa lúc này sẽ dễ lỗi ~50%."
    )


def update_calib_tuning(
    calib: Optional[dict],
    *,
    servo_trim_alice: Optional[int] = None,
    servo_trim_bob: Optional[int] = None,
    bob_mirror: Optional[bool] = None,
    laser_pwm: Optional[int] = None,
    t_q: Optional[float] = None,
    t_l: Optional[float] = None,
    t_block: Optional[float] = None,
    optimal_wait_ms: Optional[int] = None,
) -> dict:
    """Cap nhat thong so tinh chinh cam bien/servo vao bang calib_2d ma khong mat du lieu quet 2D."""
    out = dict(calib) if isinstance(calib, dict) else {
        "schema_version": "hermex_calib_2d_v3",
        "polarity": -1,
        "i_dark_cal": 2960.0,
        "per_bob_angle": {},
    }
    if servo_trim_alice is not None:
        out["servo_trim_alice"] = max(-15, min(15, int(servo_trim_alice)))
    if servo_trim_bob is not None:
        out["servo_trim_bob"] = max(-15, min(15, int(servo_trim_bob)))
    if bob_mirror is not None:
        out["bob_mirror"] = bool(bob_mirror)
    if laser_pwm is not None:
        out["laser_pwm"] = max(0, min(255, int(laser_pwm)))
    if t_q is not None:
        out["t_q"] = round(float(t_q), 1)
    if t_l is not None:
        out["t_l"] = round(float(t_l), 2)
    if t_block is not None:
        out["t_block"] = round(float(t_block), 2)
    if optimal_wait_ms is not None:
        out["optimal_wait_ms"] = max(150, min(2000, int(optimal_wait_ms)))
    out["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return out


def _adc_to_conductance_proxy(adc: float, polarity: int) -> float:
    if polarity == -1:
        denom = min(4095.0, max(120.0, float(adc)))
    else:
        denom = min(4095.0, max(120.0, 4095.0 - float(adc)))
    return 4095.0 / denom


def _adjust_ref_for_ambient(
    entry: dict, polarity: int, i_dark_cal: float, i_dark_session: float
) -> Tuple[float, float]:
    i_ref_net = float(entry["i_ref_net"])
    thr_net = float(entry["threshold_net"])
    i_bright_raw = float(entry.get("i_bright_raw", 0.0))
    i_ext_raw = float(entry.get("i_extinct_raw", 0.0))

    if abs(i_dark_session - i_dark_cal) <= 20.0 or i_ref_net <= 0:
        return i_ref_net, thr_net

    if (
        polarity == -1
        and i_bright_raw > 100.0
        and i_dark_cal > i_bright_raw
        and i_dark_session > 100.0
    ):
        g_dark_cal = _adc_to_conductance_proxy(i_dark_cal, -1)
        g_dark_sess = _adc_to_conductance_proxy(i_dark_session, -1)
        delta_g_room = g_dark_sess - g_dark_cal
        g_bright_pred = max(
            g_dark_sess + 0.05, _adc_to_conductance_proxy(i_bright_raw, -1) + delta_g_room
        )
        i_bright_pred = 4095.0 / g_bright_pred
        i_ref_adj = max(max(50.0, 0.12 * i_ref_net), i_dark_session - i_bright_pred)

        if i_ext_raw > 100.0 and i_dark_cal >= i_ext_raw:
            g_ext_pred = max(
                g_dark_sess, _adc_to_conductance_proxy(i_ext_raw, -1) + delta_g_room
            )
            i_ext_pred = 4095.0 / g_ext_pred
            i_ext_net_pred = max(0.0, i_dark_session - i_ext_pred)
            thr_adj = (i_ref_adj + i_ext_net_pred) / 2.0
        else:
            thr_adj = thr_net * (i_ref_adj / i_ref_net)
        return i_ref_adj, thr_adj

    if polarity == 1 and (4095.0 - i_dark_cal) > 200.0:
        scale = max(0.20, min(2.50, (4095.0 - i_dark_session) / (4095.0 - i_dark_cal)))
        return max(50.0, i_ref_net * scale), thr_net * scale

    return i_ref_net, thr_net


def decode_bob_2d(
    adc_median: int,
    bob_angle: int,
    i_dark_session: float,
    calib: Optional[dict],
    t_block_override: Optional[float] = None,
) -> Tuple[int, float, int]:
    entry = calib.get("per_bob_angle", {}).get(str(bob_angle)) if calib else None
    t_block_default = DEFAULT_T_BLOCK if t_block_override is None else float(t_block_override)

    if not calib or not entry or float(entry.get("i_ref_net", 0.0)) <= 0:
        inferred_pol = -1 if i_dark_session >= 350 else 1
        polarity = int(calib.get("polarity", inferred_pol)) if calib else inferred_pol
        span_fb = float(calib.get("global_span_net", 0.0)) if calib else 0.0
        if span_fb < 120.0:
            span_fb = max(220.0, min(1800.0, 0.55 * i_dark_session)) if polarity == -1 else 500.0
        net = polarity * (adc_median - i_dark_session)
        passed_bright = net >= (span_fb * 0.45)
        bob_bit = (1 if passed_bright else 0) if bob_angle in (90, 135) else (0 if passed_bright else 1)
        norm_l = round(max(0.0, net / span_fb), 4)
        return bob_bit, norm_l, int(norm_l < t_block_default)

    polarity = int(calib.get("polarity", -1))
    i_dark_cal = float(calib.get("i_dark_cal", i_dark_session))
    i_ref_net, thr_net = _adjust_ref_for_ambient(entry, polarity, i_dark_cal, i_dark_session)
    net_val = polarity * (adc_median - i_dark_session)
    t_block = float(calib.get("t_block", t_block_default)) if t_block_override is None else float(t_block_override)

    passed_bright = net_val >= thr_net
    bob_bit = (1 if passed_bright else 0) if bob_angle in (90, 135) else (0 if passed_bright else 1)

    i_bright_raw = float(entry.get("i_bright_raw", 0.0))
    use_cond = (
        (polarity == -1 and 120.0 <= i_bright_raw < i_dark_cal - 20.0 and i_dark_session > 120.0)
        or (polarity == 1 and 4095.0 - 120.0 >= i_bright_raw > i_dark_cal + 20.0 and i_dark_session < 3975.0)
    )
    if use_cond:
        g_ref = _adc_to_conductance_proxy(i_bright_raw, polarity) - _adc_to_conductance_proxy(i_dark_cal, polarity)
        if g_ref > 0.05:
            g_net = _adc_to_conductance_proxy(adc_median, polarity) - _adc_to_conductance_proxy(i_dark_session, polarity)
            norm_l = max(0.0, g_net / g_ref)
        else:
            norm_l = max(0.0, (net_val / i_ref_net) if i_ref_net > 0 else 0.0)
    else:
        norm_l = max(0.0, (net_val / i_ref_net) if i_ref_net > 0 else 0.0)

    return bob_bit, round(norm_l, 4), int(norm_l < t_block)


def compute_quick_calib_2d(
    samples_by_pair: Dict[Tuple[int, int], List[float]],
    i_dark_cal: float,
    alice_map: Optional[Dict[Tuple[str, int], int]] = None,
    wait_ms: int = DEFAULT_WAIT_MS,
    existing_calib: Optional[dict] = None,
    laser_pwm: int = DEFAULT_LASER_PWM,
    dark_sd: float = 0.0,
) -> dict:
    amap = dict(ALICE_ANGLE_MAP)
    if alice_map:
        amap.update(alice_map)

    pairs_cfg = [
        ("0", amap[("+", 0)], amap[("+", 1)]),
        ("45", amap[("x", 0)], amap[("x", 1)]),
    ]
    bright_means: List[float] = []
    dark_means: List[float] = []
    for b_str, a_br, a_dk in pairs_cfg:
        b_int = int(b_str)
        if (a_br, b_int) in samples_by_pair:
            bright_means.append(statistics.mean(samples_by_pair[(a_br, b_int)]))
        if (a_dk, b_int) in samples_by_pair:
            dark_means.append(statistics.mean(samples_by_pair[(a_dk, b_int)]))

    if bright_means and dark_means and abs(statistics.mean(bright_means) - statistics.mean(dark_means)) >= 20.0:
        polarity = -1 if statistics.mean(bright_means) < statistics.mean(dark_means) else 1
    else:
        polarity = -1 if i_dark_cal >= 350 else 1

    merged = dict(existing_calib) if isinstance(existing_calib, dict) else {}
    per_bob = dict(merged.get("per_bob_angle", {}))
    bright_nets: List[float] = []
    extinct_nets: List[float] = []
    bright_raws: List[float] = []

    for b_str, a_br, a_dk in pairs_cfg:
        b_int = int(b_str)
        vals_br = samples_by_pair.get((a_br, b_int), [])
        vals_dk = samples_by_pair.get((a_dk, b_int), [])
        if not vals_br or not vals_dk:
            continue
        i_br_raw = statistics.mean(vals_br)
        i_dk_raw = statistics.mean(vals_dk)
        i_ref_net = polarity * (i_br_raw - i_dark_cal)
        i_ext_net = polarity * (i_dk_raw - i_dark_cal)
        thr_raw = (i_br_raw + i_dk_raw) / 2.0
        thr_net = (i_ref_net + i_ext_net) / 2.0
        leakage = max(0.0, (i_ext_net / i_ref_net * 100.0)) if i_ref_net > 0 else 0.0
        per_bob[b_str] = {
            "i_bright_raw": round(i_br_raw, 2),
            "i_extinct_raw": round(i_dk_raw, 2),
            "i_ref_net": round(i_ref_net, 2),
            "i_extinct_net": round(i_ext_net, 2),
            "threshold_raw": round(thr_raw, 2),
            "threshold_net": round(thr_net, 2),
            "leakage_pct": round(leakage, 2),
            "best_alice_angle": int(a_br),
            "col_span_net": round(polarity * (i_br_raw - i_dk_raw), 2),
        }
        bright_nets.append(i_ref_net)
        extinct_nets.append(i_ext_net)
        bright_raws.append(i_br_raw)

    global_best_raw = (min(bright_raws) if polarity == -1 else max(bright_raws)) if bright_raws else i_dark_cal
    global_span_net = max(bright_nets) if bright_nets else 0.0
    static_thr_net = (statistics.mean(bright_nets) + statistics.mean(extinct_nets)) / 2.0 if bright_nets else 0.0

    merged.update({
        "calibrated_at": datetime.now().isoformat(timespec="seconds"),
        "source": "quick_hall_calib",
        "i_dark_cal": round(i_dark_cal, 2),
        "polarity": polarity,
        "alice_offset_deg": int(merged.get("alice_offset_deg", 0)),
        "alice_angle_map": {
            "+,0": amap[("+", 0)],
            "+,1": amap[("+", 1)],
            "x,0": amap[("x", 0)],
            "x,1": amap[("x", 1)],
        },
        "global_best_bright_raw": round(global_best_raw, 2),
        "global_span_net": round(global_span_net, 2),
        "per_bob_angle": per_bob,
        "static_threshold_net": round(static_thr_net, 2),
        "optimal_wait_ms": int(wait_ms),
        "laser_pwm": int(max(0, min(255, laser_pwm))),
        "dark_sd_cal": round(float(dark_sd), 2),
        "bob_mirror": get_bob_mirror(existing_calib),
    })
    adaptive = compute_adaptive_thresholds(i_dark_cal, dark_sd, merged)
    merged["t_q"] = float(adaptive["t_q"])
    merged["t_l"] = float(adaptive["t_l"])
    merged["t_block"] = float(adaptive["t_block"])
    merged["optimal_wait_ms"] = int(adaptive["optimal_wait_ms"])
    merged["env_label"] = str(adaptive["env_label"])
    merged["env_rationale"] = str(adaptive["rationale"])
    return merged


def compute_adaptive_thresholds(
    i_dark: float,
    dark_sd: float = 0.0,
    calib: Optional[dict] = None,
) -> Dict[str, object]:
    """Tinh nguong dong (t_q, t_l, t_block, wait_ms) truc tiep tu so lieu quang hoc vua do."""
    per = (calib or {}).get("per_bob_angle", {}) if isinstance(calib, dict) else {}
    has_2d = bool(per)
    bad_bases = [
        "+ (0°)" if str(b_key) == "0" else "× (45°)"
        for b_key, entry in per.items()
        if float(entry.get("col_span_net", entry.get("i_ref_net", 0.0))) <= 0.0
    ]
    spans = [float(v.get("col_span_net", v.get("i_ref_net", 0.0))) for v in per.values()]
    leaks = [float(v.get("leakage_pct", 0.0)) for v in per.values()]
    span_min = min(spans) if spans else 0.0
    leak_max = max(leaks) if leaks else 0.0

    dark_bright_factor = max(0.0, min(1.0, (3650.0 - float(i_dark)) / 1400.0))
    sd_factor = max(0.0, min(1.0, float(dark_sd) / 28.0))
    if has_2d and bad_bases:
        stress = 0.85
    elif span_min > 0.0:
        contrast_penalty = max(0.0, min(1.0, (2400.0 - span_min) / 1800.0))
        leak_penalty = max(0.0, min(1.0, (leak_max - 4.0) / 18.0))
        stress = 0.35 * dark_bright_factor + 0.30 * sd_factor + 0.25 * contrast_penalty + 0.10 * leak_penalty
    else:
        stress = 0.55 * dark_bright_factor + 0.45 * sd_factor

    t_q = round(max(10.0, min(20.0, 11.0 + stress * 8.0)), 1)
    # Giu t_l luon trong [0.75, 0.82] de bat chac goc diem mu Eve 22.5 deg va khong bao nham nhua trong
    t_l = round(max(0.75, min(0.82, 0.82 - stress * 0.07)), 2)
    t_block = round(max(0.20, min(0.28, 0.21 + stress * 0.06)), 2)

    if has_2d and bad_bases:
        env_label = f"Lệch / đảo cực cơ sở {', '.join(bad_bases)}"
        wait_ms = 300
    elif stress <= 0.28:
        env_label = "Phòng tối / Ánh sáng chuẩn"
        wait_ms = 200
    elif stress <= 0.62:
        env_label = "Phòng học có đèn"
        wait_ms = 250
    else:
        env_label = "Hội trường sáng / Nhiễu cao"
        wait_ms = 300

    if has_2d and bad_bases:
        rationale = (
            f"Cảnh báo: cơ sở {', '.join(bad_bases)} có tương phản <= 0 ({span_min:.0f} ADC). "
            "Kiểm tra mục 'Đảo chiều Servo Bob' hoặc xoay nhẹ thân Laser 22,5°-45° rồi đo lại."
        )
    elif span_min > 0.0:
        rationale = (
            f"Đo thực tế: nền tối {i_dark:.0f} ADC (SD {dark_sd:.1f}), tương phản {span_min:.0f} ADC, "
            f"rò sáng {leak_max:.1f}% -> QBER <= {t_q:.0f}%, Sáng >= {t_l * 100:.0f}%, Chặn vật cản < {t_block * 100:.0f}%."
        )
    else:
        rationale = (
            f"Đo nền tối thực tế: {i_dark:.0f} ADC (SD {dark_sd:.1f}) -> "
            f"đề xuất QBER <= {t_q:.0f}%, Sáng >= {t_l * 100:.0f}% (khuyên quét đủ 2 trạm để đo tương phản 2D)."
        )

    return {
        "t_q": t_q,
        "t_l": t_l,
        "t_block": t_block,
        "optimal_wait_ms": wait_ms,
        "env_label": env_label,
        "rationale": rationale,
        "span_min": round(span_min, 1),
        "leak_max": round(leak_max, 1),
        "i_dark": round(float(i_dark), 1),
        "dark_sd": round(float(dark_sd), 2),
    }


def measure_virtual_calib_2d(
    virtual_cfg,
    samples_per_pair: int = 4,
    dark_samples: int = 12,
    existing_calib: Optional[dict] = None,
) -> Tuple[dict, float, float]:
    """Hieu chuan that tren Sa ban Ao (VirtualBenchConfig): do ADC_dark + 4 cap goc sang/toi qua cung ham 2D."""
    saved_item = virtual_cfg.channel_item
    try:
        virtual_cfg.channel_item = "clean"
        dark_vals = [float(virtual_cfg.compute_adc(laser_on=False)) for _ in range(max(6, dark_samples))]
        i_dark = round(float(statistics.median(dark_vals)), 2)
        dark_sd = round(float(statistics.stdev(dark_vals)), 2) if len(dark_vals) > 1 else 0.0

        samples: Dict[Tuple[int, int], List[float]] = {}
        for a_deg, b_deg in ((0, 0), (90, 0), (45, 45), (135, 45)):
            vals = [
                float(virtual_cfg.compute_adc(alice_angle=a_deg, bob_angle=b_deg, laser_on=True))
                for _ in range(max(2, samples_per_pair))
            ]
            samples[(a_deg, b_deg)] = vals

        calib = compute_quick_calib_2d(
            samples,
            i_dark,
            wait_ms=DEFAULT_WAIT_MS,
            existing_calib=existing_calib,
            laser_pwm=virtual_cfg.laser_pwm,
            dark_sd=dark_sd,
        )
        calib["source"] = f"virtual_real_calib:{virtual_cfg.ambient_mode}"
        return calib, i_dark, dark_sd
    finally:
        virtual_cfg.channel_item = saved_item


def analyze_environment(
    i_dark: float,
    dark_sd: float = 0.0,
    calib: Optional[dict] = None,
) -> Dict[str, object]:
    """Tu dong danh gia chat luong tin hieu moi truong va goi y ho so anh sang phu hop."""
    if not calib or not calib.get("per_bob_angle"):
        return {
            "grade": "warn",
            "title": "Chưa có dữ liệu hiệu chuẩn 2D",
            "summary": "Hãy chạy bước Quét hiệu chuẩn nhanh (~6 giây) để hệ thống tự đo độ tương phản sáng/tối và gợi ý ngưỡng tối ưu.",
            "suggested_profile": "hall",
            "span_min": 0.0,
            "leak_max": 0.0,
            "tips": [
                "Bước 1: Che tia hoặc tắt laser 3 giây để lấy nền sáng phòng (I_dark).",
                "Bước 2: Bật laser, đảm bảo đường truyền sạch rồi bấm Quét tự động.",
            ],
        }

    per = calib.get("per_bob_angle", {})
    bad_bases = [
        "+ (0°)" if str(b_key) == "0" else "× (45°)"
        for b_key, entry in per.items()
        if float(entry.get("col_span_net", entry.get("i_ref_net", 0.0))) <= 0.0
    ]
    spans = [float(v.get("col_span_net", v.get("i_ref_net", 0.0))) for v in per.values()]
    leaks = [float(v.get("leakage_pct", 0.0)) for v in per.values()]
    span_min = min(spans) if spans else 0.0
    leak_max = max(leaks) if leaks else 0.0

    tips: List[str] = []
    if span_min <= 0.0 and bad_bases:
        grade = "bad"
        profile = "harsh"
        title = f"Cơ sở {', '.join(bad_bases)} bị ngược hoặc mất tương phản"
        summary = (
            f"Độ chênh sáng/tối ở cơ sở {', '.join(bad_bases)} không dương ({span_min:.0f} ADC). "
            "Thường do hai servo đặt đối mặt nhau chưa bật đảo chiều Bob, hoặc mặt phân cực của Laser chưa khớp trục."
        )
        tips.append("Vào Cài đặt -> Phần cứng & Nâng cao, kiểm tra ô 'Đảo chiều Servo Bob (khi đặt đối mặt với Alice)'.")
        tips.append("Nếu vẫn yếu ở cơ sở ×, xoay nhẹ thân đầu Laser khoảng 22,5°-45° rồi đo lại.")
    elif span_min < 40.0:
        grade = "bad"
        profile = "harsh"
        title = "Tia hầu như không đổi - kiểm tra nguồn 5V ngoài"
        summary = f"Độ chênh sáng/tối gần như bằng 0 ({span_min:.0f} ADC). Có thể chưa cắm Adapter 5V ngoài cho Servo/Laser hoặc tia trượt hẳn khỏi LDR."
        tips.append("Tia hầu như không đổi khi xoay - kiểm tra đã cắm nguồn Adapter 5V ngoài cho Servo/Laser và căn tia vào LDR chưa.")
        tips.append("Xoay 2 vít Yaw/Pitch trên đế Laser để đưa chấm đỏ vào chính giữa phễu LDR rồi quét lại.")
    elif span_min < 180.0:
        grade = "bad"
        profile = "harsh"
        title = "Tín hiệu tương phản yếu - Cần kiểm tra tia laser"
        summary = f"Độ chênh sáng/tối nhỏ ({span_min:.0f} ADC). Có thể tia laser lệch khỏi tâm phễu đen hoặc đèn phòng chiếu thẳng vào đầu thu."
        tips.append("Xoay 2 vít Yaw/Pitch trên đế Laser Kinematic để đưa chấm đỏ vào chính giữa phễu LDR.")
        tips.append("Tránh ánh đèn chiếu trực tiếp vào miệng phễu, sau đó chạy quét lại.")
    elif span_min < 450.0 or leak_max > 22.0 or dark_sd > 35.0:
        grade = "warn"
        profile = "harsh"
        title = "Môi trường sáng mạnh / nhiễu cao"
        summary = f"Tương phản {span_min:.0f} ADC · Rò sáng {leak_max:.1f}% · Nhiễu nền SD = {dark_sd:.1f}. Đề xuất hồ sơ Ánh sáng gắt (chờ 300ms, 7 mẫu)."
        tips.append("Áp dụng hồ sơ 'Ánh sáng gắt' để lọc nhiễu đèn trần và vẫn bắt tốt góc điểm mù 22,5°.")
    elif span_min >= 900.0 and leak_max <= 12.0 and dark_sd <= 15.0:
        grade = "good"
        profile = "standard"
        title = "Môi trường rất tốt (Phòng học / Lab chuẩn)"
        summary = f"Tương phản rất rõ ({span_min:.0f} ADC) · Rò sáng thấp ({leak_max:.1f}%). Đề xuất hồ sơ Chuẩn chặt (Q ≤ 11%, L ≥ 80%, chạy nhanh 200ms)."
        tips.append("Có thể chạy nhanh và chính xác cao; phát hiện rõ cả góc điểm mù 22,5°.")
    else:
        grade = "good"
        profile = "hall"
        title = "Môi trường ổn định (Phòng học / Hội trường)"
        summary = f"Tương phản tốt ({span_min:.0f} ADC) · Rò sáng {leak_max:.1f}%. Đề xuất hồ sơ Hội trường (Q ≤ 15%, L ≥ 78%, chờ 250ms)."
        tips.append("Phù hợp để trình diễn trực tiếp khi bật đèn phòng.")

    return {
        "grade": grade,
        "title": title,
        "summary": summary,
        "suggested_profile": profile,
        "span_min": round(span_min, 1),
        "leak_max": round(leak_max, 1),
        "tips": tips,
    }

"""Logic giao thuc BB84, phan loai 3 trang thai kenh, sua loi Parity va ma hoa AES-256-GCM."""
import hashlib
import hmac
import math
import os
import random
import statistics
import unicodedata
from typing import Dict, List, Optional, Sequence, Tuple

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ALICE_ANGLE_MAP = {("+", 0): 0, ("+", 1): 90, ("x", 0): 45, ("x", 1): 135}
BOB_ANGLE_MAP = {"+": 0, "x": 45}

DEFAULT_WAIT_MS = 300
DEFAULT_N_SAMPLES = 5
DEFAULT_LASER_PWM = 5
LASER_PWM_WARN_THRESHOLD = 5
DEFAULT_T_Q = 15.0
DEFAULT_T_L = 0.78
DEFAULT_T_BLOCK = 0.24
DEFAULT_T_BLOCK_RATIO = 0.72
PARITY_BLOCK_SIZE = 8
PARITY_MAX_PASSES = 4
KEY_TARGET_BITS = 128
PA_MARGIN_BITS = 8


def pwm_to_visual_brightness(pwm: int) -> float:
    """Anh xa PWM 0..255 sang do sang 0..1 (PWM 0 -> 0%, 1 -> 50%, 5 -> 75%, 255 -> 100%)."""
    val = max(0, min(255, int(pwm)))
    if val <= 0:
        return 0.0
    if val == 1:
        return 0.50
    if val <= 5:
        return 0.50 + 0.25 * ((val - 1) / 4.0)
    return 0.75 + 0.25 * (math.log1p(val - 5) / math.log1p(250))

CONDITION_PRESETS = [
    ("Demo LAN thuyết trình", "lan_demo"),
    ("Kênh sạch · Đèn phòng tắt", "den_tat"),
    ("Kênh sạch · Đèn hội trường bật", "den_bat"),
    ("Đối chứng · Tấm nhựa trong", "nhua_trong"),
    ("Vật cản đục · Che tia / Tay", "vat_can"),
    ("Nghe lén · Kính Eve 22.5° (điểm mù)", "eve_22.5"),
    ("Nghe lén · Kính Eve 45°", "eve_45"),
    ("Nghe lén · Kính Eve 67.5°", "eve_67.5"),
    ("Nghe lén · Kính Eve 90°", "eve_90"),
    ("Kiểm tra mù (TN5)", "blind_test"),
]

ENVIRONMENT_PROFILES = [
    ("Hội trường / Phòng học sáng (Q ≤ 15%, L ≥ 78%, chờ 250 ms)", "hall", 250, 5, 15, 78),
    ("Ánh sáng gắt / nhiễu cao (Q ≤ 16%, L ≥ 74%, chờ 300 ms)", "harsh", 300, 7, 16, 74),
    ("Chuẩn chặt phòng lab / tối (Q ≤ 11%, L ≥ 80%, chờ 200 ms)", "standard", 200, 5, 11, 80),
]

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}


def is_image_file(filename: str) -> bool:
    ext = os.path.splitext(os.path.basename(filename))[1].lower()
    return ext in IMAGE_EXTENSIONS


def sift_keys(alice_bases, bob_bases, alice_bits, bob_bits):
    lengths = {len(alice_bases), len(bob_bases), len(alice_bits), len(bob_bits)}
    if len(lengths) != 1:
        raise ValueError(
            f"Ca 4 mang dau vao phai cung do dai, hien tai: "
            f"alice_bases={len(alice_bases)}, bob_bases={len(bob_bases)}, "
            f"alice_bits={len(alice_bits)}, bob_bits={len(bob_bits)}"
        )

    alice_sifted = []
    bob_sifted = []
    matched_indices = []
    for i in range(len(alice_bases)):
        if alice_bases[i] == bob_bases[i]:
            alice_sifted.append(alice_bits[i])
            bob_sifted.append(bob_bits[i])
            matched_indices.append(i)
    return alice_sifted, bob_sifted, matched_indices


def calculate_qber(alice_sifted, bob_sifted, sample_ratio=0.2):
    if len(alice_sifted) != len(bob_sifted):
        raise ValueError(
            f"alice_sifted va bob_sifted phai cung do dai ({len(alice_sifted)} vs {len(bob_sifted)})"
        )
    if not (0 < sample_ratio <= 1):
        raise ValueError(f"sample_ratio phai trong (0, 1], hien tai: {sample_ratio}")

    n = len(alice_sifted)
    if n == 0:
        return 0.0, []

    sample_size = min(n, max(1, round(n * sample_ratio)))
    sample_indices = set(random.sample(range(n), sample_size))
    error_count = sum(1 for i in sample_indices if alice_sifted[i] != bob_sifted[i])
    qber_percent = (error_count / sample_size) * 100.0
    final_secret_key = [bit for i, bit in enumerate(alice_sifted) if i not in sample_indices]
    return qber_percent, final_secret_key


def compute_public_metrics(
    alice_sample_bits: Sequence[int],
    bob_sample_bits: Sequence[int],
    bob_sample_norm_l: Sequence[float],
) -> Dict[str, float]:
    """Tinh QBER (%) va muc sang chuan hoa L trung binh (tren luot bit 0) tu mau cong bo."""
    n = len(alice_sample_bits)
    if n == 0 or len(bob_sample_bits) != n or len(bob_sample_norm_l) != n:
        return {"qber_percent": 0.0, "mean_L_bit0": 0.0, "sample_size": 0}

    errors = sum(1 for a, b in zip(alice_sample_bits, bob_sample_bits) if int(a) != int(b))
    qber_percent = (errors / n) * 100.0

    l_bit0 = [float(l) for a, l in zip(alice_sample_bits, bob_sample_norm_l) if int(a) == 0]
    if not l_bit0:
        l_bit0 = [float(l) for l in bob_sample_norm_l]

    mean_l = statistics.mean(l_bit0) if l_bit0 else 0.0
    return {
        "qber_percent": round(qber_percent, 2),
        "mean_L_bit0": round(mean_l, 4),
        "sample_size": n,
    }


def calculate_qber_and_L(
    alice_sifted: Sequence[int],
    bob_sifted: Sequence[int],
    bob_norm_l_sifted: Sequence[float],
    sample_indices: Optional[Sequence[int]] = None,
    sample_ratio: float = 0.25,
) -> Dict[str, object]:
    n = len(alice_sifted)
    if n == 0:
        return {
            "qber_percent": 0.0,
            "mean_L_bit0": 0.0,
            "sample_indices": [],
            "alice_remaining": [],
            "bob_remaining": [],
        }

    if sample_indices is None:
        k = min(n, max(1, round(n * sample_ratio)))
        chosen = sorted(random.sample(range(n), k))
    else:
        chosen = sorted(set(int(i) for i in sample_indices if 0 <= int(i) < n))

    chosen_set = set(chosen)
    metrics = compute_public_metrics(
        [alice_sifted[i] for i in chosen],
        [bob_sifted[i] for i in chosen],
        [bob_norm_l_sifted[i] for i in chosen],
    )
    alice_rem = [int(alice_sifted[i]) for i in range(n) if i not in chosen_set]
    bob_rem = [int(bob_sifted[i]) for i in range(n) if i not in chosen_set]
    return {
        "qber_percent": metrics["qber_percent"],
        "mean_L_bit0": metrics["mean_L_bit0"],
        "sample_indices": chosen,
        "alice_remaining": alice_rem,
        "bob_remaining": bob_rem,
    }


def analyze_obstacle_bursts(
    bob_norm_l_all: Sequence[float],
    alice_sample_bits: Sequence[int],
    bob_sample_bits: Sequence[int],
    bob_sample_norm_l: Sequence[float],
    matched_indices: Sequence[int],
    sample_indices: Sequence[int],
    t_q: float = DEFAULT_T_Q,
    t_l: float = DEFAULT_T_L,
    t_block_l: float = DEFAULT_T_BLOCK,
    bob_bases_all: Optional[Sequence[str]] = None,
) -> Dict[str, object]:
    """Phat hien vat can che tay ngan / ngat quang (ke ca 3-5s roi bo ra).

    Nguyen ly vat ly: khi tay chan ngang, CA luot lech co so (khong nam trong
    matched_indices, binh thuong ~50% sang) lan luot cung co so deu tut ve toi han
    (<= t_deep) lien tiep nhau. Trong khi kinh Eve 22,5 deg co muc toi nhe hon va
    kinh phan cuc 0/45/90 deg thuong tac dong lech theo mot co so nhat dinh.
    Dong thoi cac mau NGOAI doan che van phai sach (QBER <= t_q, L >= t_l - 0.04).
    """
    n_all = len(bob_norm_l_all)
    if n_all == 0:
        return {
            "is_obstacle_burst": False,
            "strong_burst": False,
            "unblocked_clean": False,
            "burst_rounds": 0,
            "max_dark_run": 0,
            "unmatched_burst_dark": 0,
            "burst_ratio": 0.0,
            "bit0_blocked": 0,
            "clean_qber": 0.0,
            "clean_mean_l": 0.0,
        }

    t_burst = min(0.06, max(0.035, float(t_block_l) * 0.25))
    t_black = min(0.032, max(0.02, float(t_block_l) * 0.13))
    matched_set = set(int(i) for i in matched_indices)

    def _scan_runs(thr: float):
        in_run = [False] * n_all
        total_rounds = 0
        max_run = 0
        u_dark_total = 0
        bases_seen: set = set()
        i = 0
        while i < n_all:
            if float(bob_norm_l_all[i]) <= thr:
                s = i
                while i < n_all and float(bob_norm_l_all[i]) <= thr:
                    i += 1
                e = i - 1
                run_len = e - s + 1
                if run_len >= 3:
                    u_dark = sum(
                        1
                        for r in range(s, e + 1)
                        if r not in matched_set and float(bob_norm_l_all[r]) <= thr
                    )
                    if u_dark >= 1 or run_len >= 5:
                        for r in range(s, e + 1):
                            in_run[r] = True
                            if bob_bases_all is not None and r < len(bob_bases_all):
                                bases_seen.add(str(bob_bases_all[r]))
                        total_rounds += run_len
                        u_dark_total += u_dark
                        if run_len > max_run:
                            max_run = run_len
            else:
                i += 1
        return in_run, total_rounds, max_run, u_dark_total, bases_seen

    in_burst, burst_rounds, max_dark_run, unmatched_burst_dark, burst_bases = _scan_runs(t_burst)
    _in_blk, black_rounds, max_black_run, unmatched_black_dark, black_bases = _scan_runs(t_black)

    clean_samples: List[Tuple[int, int, float]] = []
    clean_b0_bases: set = set()
    blk_b0_bases: set = set()
    bit0_blocked = 0

    for s_idx, a_b, b_b, l_val in zip(
        sample_indices, alice_sample_bits, bob_sample_bits, bob_sample_norm_l
    ):
        si = int(s_idx)
        r_idx = int(matched_indices[si]) if 0 <= si < len(matched_indices) else -1
        ab = int(a_b)
        bb = int(b_b)
        lv = float(l_val)
        is_blk = (0 <= r_idx < n_all and in_burst[r_idx]) or (ab == 0 and lv <= t_burst)
        base_r = (
            str(bob_bases_all[r_idx])
            if (bob_bases_all is not None and 0 <= r_idx < len(bob_bases_all))
            else None
        )
        if is_blk:
            if ab == 0:
                bit0_blocked += 1
                if base_r is not None:
                    blk_b0_bases.add(base_r)
        else:
            clean_samples.append((ab, bb, lv))
            if ab == 0 and base_r is not None:
                clean_b0_bases.add(base_r)

    clean_bit0_ls = [lv for ab, _bb, lv in clean_samples if ab == 0]
    if not clean_samples or not clean_bit0_ls:
        clean_qber = 0.0
        clean_mean_l = 0.0
        unblocked_clean = False
    else:
        clean_qber = 100.0 * sum(1 for ab, bb, _ in clean_samples if ab != bb) / len(clean_samples)
        clean_mean_l = statistics.mean(clean_bit0_ls)
        unblocked_clean = (clean_qber <= float(t_q)) and (clean_mean_l >= float(t_l) - 0.04)

    polarizer_bias = (
        bob_bases_all is not None
        and len(clean_bit0_ls) >= 1
        and bit0_blocked >= 1
        and len(clean_b0_bases) == 1
        and len(blk_b0_bases) == 1
        and clean_b0_bases.isdisjoint(blk_b0_bases)
        and len(burst_bases) < 2
    )

    is_obstacle_burst = (
        (not polarizer_bias)
        and (burst_rounds >= 3)
        and (unmatched_burst_dark >= 1 or max_dark_run >= 5)
    )
    strong_burst = (
        (not polarizer_bias)
        and (max_black_run >= 5)
        and (black_rounds >= 5)
        and (unmatched_black_dark >= 2)
        and (bob_bases_all is None or len(black_bases) >= 2 or max_black_run >= 7)
    )
    out_burst_rounds = max(burst_rounds, black_rounds) if strong_burst else burst_rounds
    return {
        "is_obstacle_burst": is_obstacle_burst,
        "strong_burst": strong_burst,
        "unblocked_clean": unblocked_clean,
        "burst_rounds": out_burst_rounds,
        "max_dark_run": max_dark_run,
        "unmatched_burst_dark": unmatched_burst_dark,
        "black_burst_rounds": black_rounds,
        "max_black_run": max_black_run,
        "burst_ratio": round(out_burst_rounds / max(1, n_all), 4),
        "bit0_blocked": bit0_blocked,
        "clean_qber": round(clean_qber, 2),
        "clean_mean_l": round(clean_mean_l, 4),
    }


def classify_channel(
    qber_percent: float,
    mean_l_bit0: float,
    blocked_ratio_all: float,
    t_q: float = DEFAULT_T_Q,
    t_l: float = DEFAULT_T_L,
    t_block_ratio: float = DEFAULT_T_BLOCK_RATIO,
    t_block_l: float = DEFAULT_T_BLOCK,
    obstacle_burst: Optional[Dict[str, object]] = None,
) -> Tuple[str, str]:
    """Phan loai 3 trang thai: YELLOW (vat can), RED (bat thuong/Eve), GREEN (an toan)."""
    if mean_l_bit0 < t_block_l:
        return "YELLOW", "VÀNG - Có vật che ngang tia sáng"
    if blocked_ratio_all >= t_block_ratio and mean_l_bit0 < 0.40:
        if obstacle_burst is None or bool(obstacle_burst.get("unblocked_clean")):
            return "YELLOW", "VÀNG - Có vật che ngang tia sáng"
    if obstacle_burst:
        unblocked_clean = bool(obstacle_burst.get("unblocked_clean"))
        is_burst = bool(obstacle_burst.get("is_obstacle_burst"))
        strong_burst = bool(obstacle_burst.get("strong_burst"))
        bit0_blk = int(obstacle_burst.get("bit0_blocked") or 0)
        if is_burst and unblocked_clean and (qber_percent > t_q or mean_l_bit0 < t_l) and (bit0_blk >= 1 or strong_burst):
            return "YELLOW", "VÀNG - Có vật che ngang tia sáng (ngắt quãng)"
        if strong_burst and unblocked_clean:
            return "YELLOW", "VÀNG - Có vật che ngang tia sáng"
    if qber_percent > t_q or mean_l_bit0 < t_l:
        return "RED", "ĐỎ - Nghi có người nghe lén · Đã hủy khóa"
    return "GREEN", "XANH - Đường truyền sạch · Đã có khóa"


def identify_channel_case(
    status: str,
    qber: float,
    mean_l: float,
    blocked_ratio: float,
    t_q: float,
    t_l: float,
    i_dark_session: Optional[float] = None,
    calib: Optional[dict] = None,
    obstacle_burst: Optional[Dict[str, object]] = None,
) -> Dict[str, str]:
    """Phan tich nguyen nhan tu nhien, de hieu cho hoc sinh va nguoi moi dung."""
    if status == "GREEN":
        if calib is None:
            return {
                "code": "GREEN_NOCAL",
                "title": "XANH - Đường truyền sạch (chưa đo phòng)",
                "hint": "Đã tạo khóa xong. Bạn nên bấm Đo ánh sáng để máy nhận diện chuẩn hơn trong phòng này.",
            }
        return {
            "code": "GREEN_OK",
            "title": "XANH - Đường truyền sạch",
            "hint": "Lỗi đọc bit thấp và tia sáng rõ. Đã tạo xong khóa, bạn có thể sang tab Nhắn tin thử gửi tin mật.",
        }
    if status == "YELLOW":
        burst_n = int((obstacle_burst or {}).get("burst_rounds") or 0)
        if burst_n > 0 and mean_l >= 0.35:
            return {
                "code": "YELLOW_OBSTACLE",
                "title": "VÀNG - Có vật che tia ngắt quãng",
                "hint": (
                    f"Phát hiện {burst_n} lượt tia mất hẳn ánh sáng liên tiếp (còn lúc bỏ tay ra tia vẫn sạch). "
                    "Đây là vật cản, không phải Eve - bỏ vật cản ra rồi bấm Tiếp tục."
                ),
            }
        return {
            "code": "YELLOW_OBSTACLE",
            "title": "VÀNG - Tia sáng bị che ngang",
            "hint": (
                f"Ánh sáng tụt gần hết (còn {mean_l * 100:.0f}%, mất tia {blocked_ratio * 100:.0f}%), giống lúc có tay hay tờ giấy chắn ngang. "
                "Đây không phải kẻ nghe lén, bỏ vật cản ra là chạy lại được."
            ),
        }
    if qber <= t_q and mean_l < t_l:
        return {
            "code": "RED_EVE_22_5",
            "title": "ĐỎ - Phát hiện người nghe lén ở góc khéo (~22,5°)",
            "hint": (
                f"Lỗi đọc bit vẫn thấp ({qber:.1f}%), nhưng độ sáng giảm rõ còn {mean_l * 100:.0f}% (dưới mức {t_l * 100:.0f}%). "
                "Máy vẫn phát hiện ra vì tia đi qua thêm một tấm kính nữa và đã hủy khóa."
            ),
        }
    return {
        "code": "RED_EVE_POL",
        "title": "ĐỎ - Tia sáng bị bẻ lệch hướng (nghi có Eve)",
        "hint": (
            f"Tỉ lệ lỗi tăng cao ({qber:.1f}%, mức sáng {mean_l * 100:.0f}%). "
            "Có dấu hiệu bị đặt kính nghe lén nên máy đã hủy khóa để tránh lộ tin."
        ),
    }


def refine_eve_case(case: Dict[str, str], eve_est: Dict[str, object]) -> Dict[str, str]:
    """Chi goi la "goc khéo ~22,5 do" khi uoc luong goc thuc su nam quanh 22,5 do."""
    if case.get("code") != "RED_EVE_22_5" or not eve_est.get("ok"):
        return case
    deg = eve_est.get("angle_deg")
    if deg is None or 15.0 <= float(deg) <= 30.0:
        return case
    return dict(
        case,
        code="RED_EVE_DIM",
        title=f"ĐỎ - Phát hiện kính nghe lén (góc ~{float(deg):.0f}°)",
    )


def eve_expected(eve_deg: float) -> Tuple[float, float]:
    """Du doan (QBER %, do sang L % cua bit 0) khi Eve dat kinh o goc eve_deg.

    Dung chung cho game Lam Eve va Mini-Lab, cung cong thuc voi sa ban ao (VirtualBenchConfig):
    bit sai khi do sang sau 2 lan loc roi sang phia ben kia nguong. Nguong ADC nam giua sang va toi,
    doi ra do truyen qua chi khoang 33% vi quang tro khong tuyen tinh.
    """
    leak, loss, noise, thr = 0.035, 0.91, 0.03, 0.33

    def _trans(a: float, b: float) -> float:
        t1 = leak + (1.0 - leak) * math.cos(math.radians(a - eve_deg)) ** 2
        t2 = leak + (1.0 - leak) * math.cos(math.radians(eve_deg - b)) ** 2
        return loss * t1 * t2

    errs: List[float] = []
    lights: List[float] = []
    for basis in ("+", "x"):
        for bit in (0, 1):
            tr = _trans(ALICE_ANGLE_MAP[(basis, bit)], BOB_ANGLE_MAP[basis])
            p_bright = 0.5 * (1.0 + math.erf((tr - thr) / (noise * math.sqrt(2.0))))
            errs.append((1.0 - p_bright) if bit == 0 else p_bright)
            if bit == 0:
                lights.append(tr)
    return 100.0 * sum(errs) / len(errs), 100.0 * min(1.0, sum(lights) / len(lights))


def strip_invisible(text: str) -> str:
    """Bo khoang trang va ky tu vo hinh (zero-width...) de biet tin co noi dung that khong."""
    return "".join(ch for ch in text if not ch.isspace() and unicodedata.category(ch) not in ("Cf", "Cc", "Cs"))


RISKY_EXTS = (
    ".exe", ".msi", ".bat", ".cmd", ".com", ".scr", ".ps1", ".vbs", ".js", ".jse", ".wsf",
    ".lnk", ".jar", ".hta", ".reg", ".pif", ".cpl", ".sh",
)


def is_risky_file(name: str) -> bool:
    """Tep co the chay lenh khi mo: giao dien phai canh bao truoc."""
    return str(name).lower().rstrip(". ").endswith(RISKY_EXTS)


def safe_received_name(raw: str) -> str:
    """Ten tep an toan de luu: bo duong dan, ky tu cam cua Windows va ten thiet bi dac biet."""
    name = str(raw).replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join("_" if (ch in '<>:"|?*' or ord(ch) < 32) else ch for ch in name).strip().rstrip(". ")
    if not name or not name.strip("."):
        return "tep_nhan.bin"
    stem = name.split(".", 1)[0].upper()
    if stem in ("CON", "PRN", "AUX", "NUL") or (len(stem) == 4 and stem[:3] in ("COM", "LPT") and stem[3].isdigit()):
        name = "_" + name
    if len(name) > 120:
        base, ext = os.path.splitext(name)
        name = base[: 120 - len(ext[:16])] + ext[:16]
    return name


def unique_path(folder: str, name: str) -> str:
    """Trung ten thi them (2), (3)... de khong ghi de tep da nhan truoc do."""
    path = os.path.join(folder, name)
    base, ext = os.path.splitext(name)
    k = 2
    while os.path.exists(path):
        path = os.path.join(folder, f"{base} ({k}){ext}")
        k += 1
    return path


def parity_of(bits: Sequence[int]) -> int:
    return sum(int(b) for b in bits) % 2


def permute_indices(n_bits: int, pass_num: int) -> List[int]:
    idxs = list(range(n_bits))
    if pass_num > 1:
        rng = random.Random(2026 + pass_num)
        rng.shuffle(idxs)
    return idxs


def compute_block_parities(
    bits: Sequence[int], order_indices: Sequence[int], block_size: int = 8
) -> List[Tuple[int, int, int]]:
    ordered = [int(bits[i]) for i in order_indices]
    blocks = []
    for start in range(0, len(ordered), block_size):
        end = min(len(ordered), start + block_size)
        blocks.append((start, end, parity_of(ordered[start:end])))
    return blocks


def parity_reconcile_local(
    alice_bits: Sequence[int],
    bob_bits: Sequence[int],
    block_size: int = PARITY_BLOCK_SIZE,
    passes: int = PARITY_MAX_PASSES,
) -> Tuple[List[int], int, int]:
    n = min(len(alice_bits), len(bob_bits))
    alice = [int(x) for x in alice_bits[:n]]
    bob = [int(x) for x in bob_bits[:n]]
    total_fixed = 0
    leaked_parity_bits = 0

    for p in range(1, passes + 1):
        order = permute_indices(n, p)
        blocks = compute_block_parities(alice, order, block_size=block_size)
        leaked_parity_bits += len(blocks)

        for start, end, a_par in blocks:
            b_par = parity_of([bob[i] for i in order[start:end]])
            if a_par == b_par:
                continue
            left, right = start, end
            while right - left > 1:
                mid = (left + right) // 2
                a_left_par = parity_of([alice[i] for i in order[left:mid]])
                b_left_par = parity_of([bob[i] for i in order[left:mid]])
                leaked_parity_bits += 1
                if a_left_par != b_left_par:
                    right = mid
                else:
                    left = mid
            err_idx = order[left]
            bob[err_idx] = 1 - bob[err_idx]
            total_fixed += 1
    return bob, total_fixed, leaked_parity_bits


def secure_key_length(n_bits: int, leaked_bits: int, qber_percent: float, margin: int = PA_MARGIN_BITS) -> int:
    """So bit khoa an toan con lai sau khi tru bit da lo qua Parity, uoc luong Eve nghe duoc tu QBER va bien an toan."""
    t = math.ceil(max(0.0, float(qber_percent)) / 100.0 * int(n_bits)) + 2
    return max(0, int(n_bits) - int(leaked_bits) - t - int(margin))


def privacy_amplify(bits: Sequence[int], out_len: int, seed_hex: str) -> List[int]:
    """Khuech dai rieng tu bang bam Toeplitz (hat giong cong khai do Alice gui)."""
    n = len(bits)
    if out_len <= 0 or n == 0:
        return []
    seed = bytes.fromhex(seed_hex)
    need = out_len + n - 1
    stream = bytearray()
    ctr = 0
    while len(stream) * 8 < need:
        stream += hashlib.sha256(seed + ctr.to_bytes(4, "big")).digest()
        ctr += 1
    diag = int.from_bytes(stream, "big")
    x = sum(1 << j for j, b in enumerate(bits) if int(b))
    mask = (1 << n) - 1
    return [bin(((diag >> i) & mask) & x).count("1") & 1 for i in range(out_len)]


def key_confirm_tag(key_bits: Sequence[int], nonce_hex: str) -> str:
    """The xac nhan khoa 2 ben giong nhau ma khong lo khoa."""
    return hmac.new(derive_aes256_key(key_bits), b"hermex-confirm:" + bytes.fromhex(nonce_hex), hashlib.sha256).hexdigest()


def estimate_eve_angle(
    l_plus_samples: Sequence[float],
    l_cross_samples: Sequence[float],
    n_bootstrap: int = 200,
    seed: int = 2026,
) -> Dict[str, object]:
    """Uoc luong goc kinh nghe len Eve e (do) tu ti so L+/Lx = cos^4(e)/cos^4(45-e) cho vong bit 0."""
    lp = [max(0.0, float(x)) for x in l_plus_samples if x is not None]
    lx = [max(0.0, float(x)) for x in l_cross_samples if x is not None]
    if len(lp) < 2 or len(lx) < 2:
        return {"ok": False, "angle_deg": None, "margin_deg": None, "label": "Chưa đủ dữ liệu để đoán góc"}

    def _solve(mean_p: float, mean_x: float) -> Optional[float]:
        if mean_p < 0.02 and mean_x < 0.02:
            return None
        if mean_x < 1e-4:
            return 0.0
        if mean_p < 1e-4:
            return 45.0
        target_ratio = mean_p / mean_x
        lo, hi = -20.0, 65.0
        for _ in range(36):
            mid = 0.5 * (lo + hi)
            cp = math.cos(math.radians(mid)) ** 4
            cx = math.cos(math.radians(45.0 - mid)) ** 4
            ratio = cp / max(1e-6, cx)
            if ratio > target_ratio:
                lo = mid
            else:
                hi = mid
        return round(0.5 * (lo + hi), 1)

    est = _solve(statistics.mean(lp), statistics.mean(lx))
    if est is None:
        return {"ok": False, "angle_deg": None, "margin_deg": None, "label": "Chưa đủ dữ liệu để đoán góc"}

    rng = random.Random(seed)
    boots: List[float] = []
    for _ in range(max(20, int(n_bootstrap))):
        bp = statistics.mean(rng.choice(lp) for _ in range(len(lp)))
        bx = statistics.mean(rng.choice(lx) for _ in range(len(lx)))
        val = _solve(bp, bx)
        if val is not None:
            boots.append(val)
    if len(boots) >= 10:
        boots.sort()
        lo_ci = boots[int(0.05 * len(boots))]
        hi_ci = boots[min(len(boots) - 1, int(0.95 * len(boots)))]
        margin = round(max(1.0, 0.5 * (hi_ci - lo_ci)), 1)
    else:
        margin = 5.0

    # Neu tia sang van gan nhu 100% (chua co Eve), khong doan nham
    if statistics.mean(lp) >= 0.88 and statistics.mean(lx) >= 0.88:
        return {"ok": False, "angle_deg": None, "margin_deg": None, "label": "Kênh sáng bình thường"}

    est_clamped = max(0.0, min(90.0, est))
    return {
        "ok": True,
        "angle_deg": est_clamped,
        "margin_deg": margin,
        "label": f"Eve ở khoảng {est_clamped:.0f}° ± {margin:.0f}°",
    }


def derive_aes256_key(key_bits: Sequence[int]) -> bytes:
    if not key_bits:
        raise ValueError("Khong the dan xuat khoa AES-256 tu chuoi bit rong.")
    bit_str = "".join("1" if int(b) else "0" for b in key_bits)
    return hashlib.sha256(bit_str.encode("ascii")).digest()


def key_fingerprint(key_bits: Sequence[int]) -> str:
    """Ma nhan dien rut gon cua khoa (chi de doi chieu hien thi, khong lo khoa goc)."""
    if not key_bits:
        return "------"
    raw = derive_aes256_key(key_bits)
    return hashlib.sha256(b"hermex-fp:" + raw).hexdigest()[:8].upper()


def encrypt_bytes_aes_gcm(raw_bytes: bytes, filename: str, key_bits: Sequence[int]) -> dict:
    aes_key = derive_aes256_key(key_bits)
    nonce = os.urandom(12)
    safe_name = os.path.basename(filename) or "tep_nhan.bin"
    aad = safe_name.encode("utf-8")
    ciphertext = AESGCM(aes_key).encrypt(nonce, raw_bytes, aad)
    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
    return {
        "filename": safe_name,
        "size": len(raw_bytes),
        "nonce_hex": nonce.hex(),
        "ciphertext_hex": ciphertext.hex(),
        "sha256_hex": sha256_hex,
    }


def encrypt_file_aes_gcm(file_path: str, key_bits: Sequence[int]) -> dict:
    if not os.path.isfile(file_path):
        raise FileNotFoundError(f"Khong tim thay tep: {os.path.basename(file_path)}")
    with open(file_path, "rb") as f:
        raw_bytes = f.read()
    return encrypt_bytes_aes_gcm(raw_bytes, os.path.basename(file_path), key_bits)


def decrypt_bytes_aes_gcm(
    ciphertext: bytes, nonce: bytes, filename: str, key_bits: Sequence[int]
) -> bytes:
    aes_key = derive_aes256_key(key_bits)
    safe_name = os.path.basename(filename) or "tep_nhan.bin"
    aad = safe_name.encode("utf-8")
    return AESGCM(aes_key).decrypt(nonce, ciphertext, aad)


def encrypt_text_aes_gcm(text: str, key_bits: Sequence[int], context_aad: str = "hermex-chat") -> dict:
    aes_key = derive_aes256_key(key_bits)
    nonce = os.urandom(12)
    raw = text.encode("utf-8")
    ct = AESGCM(aes_key).encrypt(nonce, raw, context_aad.encode("utf-8"))
    return {
        "nonce_hex": nonce.hex(),
        "ciphertext_hex": ct.hex(),
        "aad": context_aad,
        "plain_len": len(raw),
    }


def decrypt_text_aes_gcm(
    ciphertext_hex: str, nonce_hex: str, key_bits: Sequence[int], context_aad: str = "hermex-chat"
) -> str:
    aes_key = derive_aes256_key(key_bits)
    raw = AESGCM(aes_key).decrypt(
        bytes.fromhex(nonce_hex),
        bytes.fromhex(ciphertext_hex),
        context_aad.encode("utf-8"),
    )
    return raw.decode("utf-8")

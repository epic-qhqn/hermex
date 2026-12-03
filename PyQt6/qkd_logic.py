"""
qkd_logic.py
============
Module xu ly logic cot loi cua giao thuc BB84 cho du an Hermex:
1. Sifting (loc khoa theo basis trung khop).
2. Tinh dong thoi 2 chi so: QBER va muc sang chuan hoa L (tren mau cong bo).
3. Phan loai 3 trang thai kenh: Xanh (An toan), Vang (Vat can duc), Do (Bat thuong/Eve).
4. Hau xu ly: Sua loi Parity check theo nhom bit + dan xuat khoa AES-256 bang SHA-256.
"""
import hashlib
import random
import statistics
from typing import Dict, List, Optional, Sequence, Tuple


# ============================================================
# 1. SIFTING - LOC KHOA THEO BASIS TRUNG KHOP
# ============================================================
def sift_keys(alice_bases, bob_bases, alice_bits, bob_bits):
    """
    So sanh mang basis (co so/goc do) giua Alice va Bob theo tung vi
    tri. Chi giu lai bit tai nhung vi tri ca hai ben TINH CO chon
    trung basis - day chinh la buoc sifting trong BB84, loai bo hoan
    toan nhung vi tri lech basis vi ket qua do o do khong dang tin
    cay (mang tinh ngau nhien, khong phan anh dung bit da gui).

    Args:
        alice_bases: danh sach basis Alice da dung de chuan bi tung bit
            (vd list ky tu '+'/'x', hoac list so 0/1 - chi can cung
            kieu du lieu so sanh duoc bang '==').
        bob_bases: danh sach basis Bob da dung de do tung bit, cung
            do dai voi alice_bases.
        alice_bits: danh sach bit goc Alice da gui, cung do dai.
        bob_bits: danh sach bit Bob do duoc, cung do dai.

    Returns:
        tuple (alice_sifted, bob_sifted, matched_indices):
            alice_sifted: list bit cua Alice tai cac vi tri basis trung.
            bob_sifted: list bit cua Bob tai cung cac vi tri do.
            matched_indices: list vi tri (index) basis trung khop.
        Tra ve rieng ca hai ben (khong gop chung thanh 1 mang) vi day
        la 2 "ban sao" khoa tho doc lap - chenh lech giua chung (neu
        co) chinh la thu ma calculate_qber() ben duoi do luong.

    Raises:
        ValueError: neu 4 mang dau vao khong cung do dai.
    """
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


# ============================================================
# 2. TINH QBER TU MOT MAU CONG KHAI SO SANH
# ============================================================
def calculate_qber(alice_sifted, bob_sifted, sample_ratio=0.2):
    """
    Trich ngau nhien mot ty le (mac dinh 20%) trong khoa tho da sift
    ra de "cong khai" so sanh giua Alice va Bob, tinh ty le loi bit
    luong tu (QBER) tu mau do. Phan con lai (KHONG nam trong mau) tro
    thanh khoa bi mat cuoi cung - vi bat ky bit nao da duoc cong khai
    so sanh deu khong con an toan de dung lam khoa nua, du no dung
    hay sai, nen BAT BUOC phai loai bo khoi khoa cuoi cung.

    Args:
        alice_sifted: khoa tho cua Alice (sau sift_keys()).
        bob_sifted: khoa tho cua Bob, cung do dai voi alice_sifted.
        sample_ratio: ty le (0.0 - 1.0) so bit duoc trich mau de cong
            khai so sanh. Mac dinh 0.2 (20%).

    Returns:
        tuple (qber_percent, final_secret_key):
            qber_percent: ty le loi (%) tren mau da so sanh, kieu float.
                Tra ve 0.0 neu khoa tho rong hoac mau rong (khong du
                du lieu de uoc luong).
            final_secret_key: list bit con lai SAU KHI da bo di cac
                bit thuoc mau cong khai - day la khoa thuc su dung
                duoc, lay tu phia Alice (quy uoc Alice la ben giu ban
                "chinh thuc" cua khoa trong mo phong nay).

    Raises:
        ValueError: neu 2 mang khoa tho khong cung do dai, hoac
            sample_ratio khong nam trong khoang (0, 1].
    """
    if len(alice_sifted) != len(bob_sifted):
        raise ValueError(
            f"alice_sifted va bob_sifted phai cung do dai, hien tai: "
            f"{len(alice_sifted)} va {len(bob_sifted)}"
        )
    if not (0 < sample_ratio <= 1):
        raise ValueError(f"sample_ratio phai trong khoang (0, 1], hien tai: {sample_ratio}")

    n = len(alice_sifted)
    if n == 0:
        return 0.0, []

    sample_size = max(1, round(n * sample_ratio))
    sample_size = min(sample_size, n)  # phong truong hop lam tron vuot qua do dai thuc te

    sample_indices = set(random.sample(range(n), sample_size))

    error_count = sum(
        1 for i in sample_indices if alice_sifted[i] != bob_sifted[i]
    )
    qber_percent = (error_count / sample_size) * 100

    final_secret_key = [
        bit for i, bit in enumerate(alice_sifted) if i not in sample_indices
    ]

    return qber_percent, final_secret_key


# ============================================================
# 3. TINH DONG THOI QBER VA MUC SANG CHUAN HOA L + PHAN LOAI 3 TRANG THAI
# ============================================================
def compute_public_metrics(
    alice_sample_bits: Sequence[int],
    bob_sample_bits: Sequence[int],
    bob_sample_norm_l: Sequence[float],
) -> Dict[str, float]:
    """
    Tinh dong thoi 2 chi so tren tap mau cong bo:
      - QBER (%): ty le bit lech giua Alice va Bob tren mau cong bo.
      - mean_L_bit0: trung binh muc sang chuan hoa L tren cac luot bit 0
        trong mau cong bo (vi bit 0 la trang thai sang cuc dai khi cung co so).
    """
    n = len(alice_sample_bits)
    if n == 0 or len(bob_sample_bits) != n or len(bob_sample_norm_l) != n:
        return {"qber_percent": 0.0, "mean_L_bit0": 0.0, "sample_size": 0}

    errors = sum(1 for a, b in zip(alice_sample_bits, bob_sample_bits) if int(a) != int(b))
    qber_percent = (errors / n) * 100.0

    # Chi lay cac luot Alice gui bit 0 trong mau cong bo de danh gia suy hao L
    l_bit0 = [float(l) for a, l in zip(alice_sample_bits, bob_sample_norm_l) if int(a) == 0]
    if not l_bit0:
        # Du phong hiem gap neu mau ngau nhien toan bit 1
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
    """
    Trich mau cong bo (hoac dung `sample_indices` da chot), tinh QBER + L,
    va tra ve phan khoa con lai (khong thuoc mau cong bo) cho ca 2 ben.
    """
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


def classify_channel(
    qber_percent: float,
    mean_l_bit0: float,
    blocked_ratio_all: float,
    t_q: float = 11.0,
    t_l: float = 0.80,
    t_block_ratio: float = 0.50,
    t_block_l: float = 0.20,
) -> Tuple[str, str]:
    """
    Phan loai kenh thanh 3 trang thai theo Bao cao KHKT:
      - YELLOW: Mat tin hieu / Vat can duc (nhieu luot bi chan sang hoac L < t_block_l).
      - RED   : Bat thuong phan cuc (QBER > t_q hoac L < t_l) -> huy khoa, chan gui tep.
      - GREEN : Kenh an toan (QBER <= t_q va L >= t_l) -> cho phep hau xu ly & gui tep.
    """
    if blocked_ratio_all >= t_block_ratio or mean_l_bit0 < t_block_l:
        return "YELLOW", "VÀNG — Mất tín hiệu / Vật cản đục"
    if qber_percent > t_q or mean_l_bit0 < t_l:
        return "RED", "ĐỎ — Bất thường phân cực (nghi ngờ Eve) → Hủy khóa"
    return "GREEN", "XANH — Kênh truyền an toàn"


# ============================================================
# 4. SUA LOI CHAN LE THEO NHOM BIT (PARITY CHECK) & SHA-256
# ============================================================
def parity_of(bits: Sequence[int]) -> int:
    """Tinh bit chan le (0 neu so luong bit 1 chan, 1 neu le)."""
    return sum(int(b) for b in bits) % 2


def permute_indices(n_bits: int, pass_num: int) -> List[int]:
    """
    Tao thu tu chi so xac dinh cho moi luot Parity check:
    - Luot 1: giu nguyen thu tu [0, 1, ..., n-1].
    - Luot 2+: xao tron bang seed co dinh de tach 2 loi neu lo cung nam 1 khoi.
    """
    idxs = list(range(n_bits))
    if pass_num > 1:
        rng = random.Random(2026 + pass_num)
        rng.shuffle(idxs)
    return idxs


def compute_block_parities(
    bits: Sequence[int], order_indices: Sequence[int], block_size: int = 8
) -> List[Tuple[int, int, int]]:
    """
    Chia chuoi bit (theo thu tu `order_indices`) thanh tung nhom `block_size` bit.
    Tra ve danh sach (start, end, parity_bit) cho moi nhom ma KHONG gui bit khoa.
    """
    ordered = [int(bits[i]) for i in order_indices]
    blocks = []
    for start in range(0, len(ordered), block_size):
        end = min(len(ordered), start + block_size)
        blocks.append((start, end, parity_of(ordered[start:end])))
    return blocks


def parity_reconcile_local(
    alice_bits: Sequence[int], bob_bits: Sequence[int], block_size: int = 8, passes: int = 2
) -> Tuple[List[int], int, int]:
    """
    Mo phong quy trinh sua loi Parity check 2 chieu giua Alice va Bob:
      1. Chia khoa thanh tung nhom `block_size` (mac dinh 8 bit).
      2. So sanh bit chan le (parity) cua tung nhom — neu khac nhau nghia la
         nhom do co so le bit loi (thuong la 1 bit loi).
      3. Dung tim kiem nhi phan (chia doi khoang [l, r) theo parity nua trai)
         de tim dung vi tri bit loi va dao bit do ben Bob.
      4. Chay `passes=2` luot (luot 2 xao tron chi so) de bat luon truong hop
         2 loi roi vao cung mot nhom o luot 1.

    Tra ve: (bob_bits_da_sua, so_bit_da_sua, tong_so_bit_parity_da_trao_doi).
    """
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
                continue  # Khoi nay khong lech parity -> bo qua

            # Tim kiem nhi phan de khoanh vung dung 1 vi tri loi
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

            # Dao bit loi tai vi tri tim duoc
            err_idx = order[left]
            bob[err_idx] = 1 - bob[err_idx]
            total_fixed += 1

    return bob, total_fixed, leaked_parity_bits


def derive_aes256_key(key_bits: Sequence[int]) -> bytes:
    """
    Khuat tan & nen khoa bi mat sau Parity check bang ham bam SHA-256:
    Dau vao: danh sach bit (0/1) co do dai bat ky.
    Dau ra : dung 32 byte (256 bit) dung truc tiep cho ma hoa AES-256-GCM.
    """
    if not key_bits:
        raise ValueError("Khong the dan xuat khoa AES-256 tu chuoi bit rong.")
    bit_str = "".join("1" if int(b) else "0" for b in key_bits)
    return hashlib.sha256(bit_str.encode("ascii")).digest()


# ============================================================
# KHOI KIEM THU DOC LAP - chi chay khi goi truc tiep file nay,
# khong chay khi module duoc import tu noi khac.
# ============================================================
if __name__ == "__main__":
    random.seed(42)  # co dinh seed de ket qua demo nay lap lai giong nhau moi lan chay

    NUM_RAW_BITS = 512  # khop dung QKD_PARAMS["KEY_LENGTH_RAW"] trong config.py cua du an -
                         # quy mo thuc te nay cho QBER uoc luong on dinh hon nhieu so voi
                         # bo du lieu qua nho (vd 20-200 bit), it bi anh huong boi may rui khi lay mau

    print("=" * 60)
    print(f"KICH BAN 1: Kenh sach (khong nghe len), {NUM_RAW_BITS} bit tho - ky vong QBER ~ 0%")
    print("=" * 60)

    alice_bases_1 = [random.choice(['+', 'x']) for _ in range(NUM_RAW_BITS)]
    bob_bases_1 = [random.choice(['+', 'x']) for _ in range(NUM_RAW_BITS)]
    alice_bits_1 = [random.randint(0, 1) for _ in range(NUM_RAW_BITS)]

    # Kenh sach: bob doc DUNG bit da gui moi khi trung basis; lech
    # basis thi ket qua ngau nhien (se bi sift_keys() loai bo, khong
    # anh huong QBER nen gia tri cu the khong quan trong).
    bob_bits_1 = [
        alice_bits_1[i] if alice_bases_1[i] == bob_bases_1[i] else random.randint(0, 1)
        for i in range(NUM_RAW_BITS)
    ]

    a_sifted_1, b_sifted_1, matched_1 = sift_keys(alice_bases_1, bob_bases_1, alice_bits_1, bob_bits_1)
    print(f"So bit ban dau         : {NUM_RAW_BITS}")
    print(f"So bit sau sifting     : {len(a_sifted_1)}  (~50% ly thuyet, vi 2 basis ngau nhien doc lap)")

    qber_1, final_key_1 = calculate_qber(a_sifted_1, b_sifted_1, sample_ratio=0.2)
    print(f"QBER uoc luong         : {qber_1:.2f}%")
    print(f"Khoa bi mat cuoi cung  : dai {len(final_key_1)} bit")
    print(f"  10 bit dau cua khoa  : {final_key_1[:10]}")

    print()
    print("=" * 60)
    print(f"KICH BAN 2: Co nghe len (Eve chen giua), {NUM_RAW_BITS} bit tho - ky vong QBER cao")
    print("=" * 60)

    # Mo phong tan cong intercept-resend: tai moi vi tri basis trung,
    # Eve co 25% kha nang lam sai lech bit doc duoc cua Bob - dung
    # dung ty le loi ly thuyet cua kieu tan cong nay tren BB84.
    alice_bases_2 = list(alice_bases_1)
    bob_bases_2 = list(bob_bases_1)
    alice_bits_2 = list(alice_bits_1)
    bob_bits_2 = list(bob_bits_1)

    matched_positions_2 = [i for i in range(NUM_RAW_BITS) if alice_bases_2[i] == bob_bases_2[i]]
    flip_positions = [i for i in matched_positions_2 if random.random() < 0.25]
    for i in flip_positions:
        bob_bits_2[i] = 1 - bob_bits_2[i]  # dao nguoc bit, mo phong nhieu do Eve gay ra

    a_sifted_2, b_sifted_2, matched_2 = sift_keys(alice_bases_2, bob_bases_2, alice_bits_2, bob_bits_2)
    print(f"So bit sau sifting     : {len(a_sifted_2)}")
    print(f"So bit bi Eve lam sai  : {len(flip_positions)} / {len(matched_positions_2)} vi tri basis trung"
          f" (~{100*len(flip_positions)/len(matched_positions_2):.1f}%)")

    qber_2, final_key_2 = calculate_qber(a_sifted_2, b_sifted_2, sample_ratio=0.2)
    print(f"QBER uoc luong         : {qber_2:.2f}%")
    print(f"Khoa bi mat cuoi cung  : dai {len(final_key_2)} bit")

    QBER_THRESHOLD = 11.0
    if qber_2 > QBER_THRESHOLD:
        print(f"=> QBER vuot nguong an toan {QBER_THRESHOLD}% - nghi ngo co nghe len, nen HUY khoa nay.")
    else:
        print(f"=> QBER duoi nguong an toan {QBER_THRESHOLD}% - kenh duoc xem la an toan.")

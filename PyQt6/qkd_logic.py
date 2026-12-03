"""Logic giao thuc BB84: sifting, QBER & L, phan loai kenh, Parity check va SHA-256."""

import hashlib
import random
import statistics
from typing import Dict, List, Optional, Sequence, Tuple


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
            f"alice_sifted va bob_sifted phai cung do dai, hien tai: "
            f"{len(alice_sifted)} va {len(bob_sifted)}"
        )
    if not (0 < sample_ratio <= 1):
        raise ValueError(f"sample_ratio phai trong khoang (0, 1], hien tai: {sample_ratio}")

    n = len(alice_sifted)
    if n == 0:
        return 0.0, []

    sample_size = max(1, round(n * sample_ratio))
    sample_size = min(sample_size, n)

    sample_indices = set(random.sample(range(n), sample_size))
    error_count = sum(1 for i in sample_indices if alice_sifted[i] != bob_sifted[i])
    qber_percent = (error_count / sample_size) * 100

    final_secret_key = [
        bit for i, bit in enumerate(alice_sifted) if i not in sample_indices
    ]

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

    # Bit 0 la trang thai sang cuc dai khi cung co so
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


def classify_channel(
    qber_percent: float,
    mean_l_bit0: float,
    blocked_ratio_all: float,
    t_q: float = 11.0,
    t_l: float = 0.80,
    t_block_ratio: float = 0.50,
    t_block_l: float = 0.20,
) -> Tuple[str, str]:
    """Phan loai 3 trang thai: YELLOW (mat tin hieu), RED (bat thuong/Eve), GREEN (an toan)."""
    if blocked_ratio_all >= t_block_ratio or mean_l_bit0 < t_block_l:
        return "YELLOW", "VÀNG - Mất tín hiệu / Vật cản đục"
    if qber_percent > t_q or mean_l_bit0 < t_l:
        return "RED", "ĐỎ - Bất thường phân cực (nghi ngờ Eve) → Hủy khóa"
    return "GREEN", "XANH - Kênh truyền an toàn"


def parity_of(bits: Sequence[int]) -> int:
    return sum(int(b) for b in bits) % 2


def permute_indices(n_bits: int, pass_num: int) -> List[int]:
    """Xao tron chi so xac dinh o luot 2+ de tach 2 bit loi roi cung 1 nhom."""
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
    alice_bits: Sequence[int], bob_bits: Sequence[int], block_size: int = 8, passes: int = 2
) -> Tuple[List[int], int, int]:
    """Sua loi bit giua Alice va Bob bang so sanh parity tung nhom + tim nhi phan."""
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


def derive_aes256_key(key_bits: Sequence[int]) -> bytes:
    """Bam SHA-256 chuoi bit khoa thanh dung 32 byte cho AES-256."""
    if not key_bits:
        raise ValueError("Khong the dan xuat khoa AES-256 tu chuoi bit rong.")
    bit_str = "".join("1" if int(b) else "0" for b in key_bits)
    return hashlib.sha256(bit_str.encode("ascii")).digest()


if __name__ == "__main__":
    random.seed(42)
    NUM_RAW_BITS = 512

    print("=" * 60)
    print(f"KICH BAN 1: Kenh sach (khong nghe len), {NUM_RAW_BITS} bit tho - ky vong QBER ~ 0%")
    print("=" * 60)

    alice_bases_1 = [random.choice(['+', 'x']) for _ in range(NUM_RAW_BITS)]
    bob_bases_1 = [random.choice(['+', 'x']) for _ in range(NUM_RAW_BITS)]
    alice_bits_1 = [random.randint(0, 1) for _ in range(NUM_RAW_BITS)]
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

    alice_bases_2 = list(alice_bases_1)
    bob_bases_2 = list(bob_bases_1)
    alice_bits_2 = list(alice_bits_1)
    bob_bits_2 = list(bob_bits_1)

    matched_positions_2 = [i for i in range(NUM_RAW_BITS) if alice_bases_2[i] == bob_bases_2[i]]
    flip_positions = [i for i in matched_positions_2 if random.random() < 0.25]
    for i in flip_positions:
        bob_bits_2[i] = 1 - bob_bits_2[i]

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

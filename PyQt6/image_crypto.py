"""Ma hoa va giai ma anh bang phep XOR theo key-stream nhi phan."""

import cv2
import numpy as np


def _normalize_bit_string(binary_key) -> str:
    if isinstance(binary_key, str):
        bit_string = binary_key
    else:
        bit_string = "".join(str(int(b)) for b in binary_key)

    if not bit_string:
        raise ValueError("binary_key không được rỗng.")
    if any(c not in "01" for c in bit_string):
        raise ValueError("binary_key chỉ được chứa ký tự '0' và '1' (hoặc các giá trị 0/1).")

    return bit_string


def _bits_to_key_bytes(binary_key) -> np.ndarray:
    bit_string = _normalize_bit_string(binary_key)

    remainder = len(bit_string) % 8
    if remainder != 0:
        bit_string += "0" * (8 - remainder)

    byte_values = [int(bit_string[i:i + 8], 2) for i in range(0, len(bit_string), 8)]
    return np.array(byte_values, dtype=np.uint8)


def _build_key_stream(binary_key, total_bytes: int) -> np.ndarray:
    key_bytes = _bits_to_key_bytes(binary_key)
    repeats = int(np.ceil(total_bytes / key_bytes.size))
    tiled = np.tile(key_bytes, repeats)
    return tiled[:total_bytes]


def encrypt_image(image_path: str, binary_key):
    image = cv2.imread(image_path)
    if image is None:
        raise FileNotFoundError(
            f"Không đọc được ảnh tại '{image_path}' - kiểm tra lại đường dẫn hoặc định dạng file."
        )

    original_shape = image.shape
    flat_image = image.reshape(-1).astype(np.uint8)
    key_stream = _build_key_stream(binary_key, flat_image.size)

    encrypted_flat = np.bitwise_xor(flat_image, key_stream)
    encrypted_matrix = encrypted_flat.reshape(original_shape)
    encrypted_bytes = encrypted_flat.tobytes()

    return encrypted_matrix, encrypted_bytes, original_shape


def decrypt_image(encrypted_bytes: bytes, binary_key, original_shape):
    encrypted_flat = np.frombuffer(encrypted_bytes, dtype=np.uint8)

    expected_size = int(np.prod(original_shape))
    if encrypted_flat.size != expected_size:
        raise ValueError(
            f"Số byte ảnh mã hoá ({encrypted_flat.size}) không khớp với "
            f"original_shape {original_shape} (kỳ vọng {expected_size} byte). "
            f"Có thể dữ liệu bị thiếu/dư khi truyền qua mạng, hoặc original_shape sai."
        )

    key_stream = _build_key_stream(binary_key, encrypted_flat.size)
    decrypted_flat = np.bitwise_xor(encrypted_flat, key_stream)
    decrypted_matrix = decrypted_flat.reshape(original_shape)
    decrypted_bytes = decrypted_flat.tobytes()

    return decrypted_matrix, decrypted_bytes


if __name__ == "__main__":
    import os
    import tempfile

    print("=" * 60)
    print("CHUAN BI ANH MAU DE KIEM THU")
    print("=" * 60)

    rng = np.random.default_rng(42)
    sample_image = rng.integers(0, 256, size=(48, 64, 3), dtype=np.uint8)

    tmp_dir = tempfile.mkdtemp()
    sample_path = os.path.join(tmp_dir, "anh_mau.png")
    cv2.imwrite(sample_path, sample_image)
    print(f"Đã tạo ảnh mẫu {sample_image.shape} tại: {sample_path}")

    fake_binary_key = "".join(str(rng.integers(0, 2)) for _ in range(64))
    print(f"Khóa nhị phân giả lập ({len(fake_binary_key)} bit): {fake_binary_key}")

    print()
    print("=" * 60)
    print("KICH BAN 1: Ma hoa roi giai ma bang DUNG khoa -> phai khop tuyet doi")
    print("=" * 60)

    enc_matrix, enc_bytes, shape = encrypt_image(sample_path, fake_binary_key)
    print(f"Đã mã hoá: shape={enc_matrix.shape}, số byte gửi qua mạng={len(enc_bytes)}")
    print(f"5 byte đầu ảnh gốc     : {sample_image.reshape(-1)[:5].tolist()}")
    print(f"5 byte đầu ảnh mã hoá  : {enc_matrix.reshape(-1)[:5].tolist()}")

    dec_matrix, dec_bytes = decrypt_image(enc_bytes, fake_binary_key, shape)
    is_pixel_perfect = np.array_equal(dec_matrix, sample_image)
    print(f"5 byte đầu ảnh giải mã : {dec_matrix.reshape(-1)[:5].tolist()}")
    print(f"Khôi phục khớp TUYỆT ĐỐI ảnh gốc: {is_pixel_perfect}")
    assert is_pixel_perfect, "LỖI: ảnh giải mã không khớp ảnh gốc dù dùng đúng khoá!"
    assert dec_bytes == sample_image.reshape(-1).tobytes(), "LỖI: chuỗi byte giải mã không khớp!"
    print("OK: giải mã bằng đúng khoá khôi phục ảnh hoàn hảo, không sai một byte nào.")

    print()
    print("=" * 60)
    print("KICH BAN 2: Giai ma bang SAI khoa -> anh phai vo vun, KHONG duoc khop")
    print("=" * 60)

    wrong_key = "".join(str(rng.integers(0, 2)) for _ in range(64))
    wrong_matrix, _ = decrypt_image(enc_bytes, wrong_key, shape)
    is_wrong_match = np.array_equal(wrong_matrix, sample_image)
    diff_ratio = np.mean(wrong_matrix != sample_image) * 100
    print(f"Khoá sai có vô tình khớp ảnh gốc không: {is_wrong_match}")
    print(f"Tỷ lệ byte sai lệch so với ảnh gốc: {diff_ratio:.1f}%")
    assert not is_wrong_match, "LỖI: khoá sai lại vô tình giải mã đúng - không hợp lý!"
    print("OK: dùng sai khoá thì ảnh giải mã hoàn toàn không khớp, đúng nguyên lý bảo mật của XOR.")

    print()
    print("=" * 60)
    print("KICH BAN 3: Kiem tra loi dau vao duoc bat dung")
    print("=" * 60)

    try:
        encrypt_image("duong_dan_khong_ton_tai.png", fake_binary_key)
        print("SAI: lẽ ra phải raise FileNotFoundError")
    except FileNotFoundError as e:
        print(f"OK: bắt đúng lỗi file không tồn tại -> {e}")

    try:
        decrypt_image(enc_bytes, fake_binary_key, (10, 10, 3))
        print("SAI: lẽ ra phải raise ValueError")
    except ValueError as e:
        print(f"OK: bắt đúng lỗi shape không khớp -> {e}")

    try:
        encrypt_image(sample_path, "khong-phai-bit")
        print("SAI: lẽ ra phải raise ValueError")
    except ValueError as e:
        print(f"OK: bắt đúng lỗi binary_key không hợp lệ -> {e}")

    print()
    print("TẤT CẢ KỊCH BẢN KIỂM THỬ ĐỀU PASS.")

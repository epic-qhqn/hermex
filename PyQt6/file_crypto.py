"""
file_crypto.py
==============
Module ma hoa va giai ma TEP TIN BAT KY (anh, PDF, van ban...) bang
AES-256-GCM su dung khoa 256-bit dan xuat tu SHA-256 cua khoa BB84.

Ghi chu bao mat de trinh bay khi phong van:
- Thuat toan: AES-256-GCM (xac thuc toan ven kem ma hoa - AEAD).
  Neu sai khoa hoac du lieu bi sua tren duong truyen, ham decrypt se
  nem loi `InvalidTag` ngay lap tuc.
- Nonce: 12 byte ngau nhien (os.urandom(12)) cho moi phien gui.
- An danh duong dan: Chi gan ten tep (os.path.basename), tuyet doi khong
  luu duong dan thu muc ca nhan vao goi tin hay AAD.
"""
import hashlib
import os
from typing import Sequence

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from qkd_logic import derive_aes256_key

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}


def is_image_file(filename: str) -> bool:
    """Kiem tra phan mo rong xem tep co phai dinh dang anh xem truoc duoc khong."""
    ext = os.path.splitext(os.path.basename(filename))[1].lower()
    return ext in IMAGE_EXTENSIONS


def encrypt_bytes_aes_gcm(raw_bytes: bytes, filename: str, key_bits: Sequence[int]) -> dict:
    """
    Ma hoa mang byte bat ky bang AES-256-GCM:
      1. Dan xuat khoa 32 byte bang SHA-256(key_bits).
      2. Sinh nonce ngau nhien 12 byte.
      3. Dung ten tep (basename) lam du lieu xac thuc kem (AAD).
      4. Tinh SHA-256 cua tep goc de ben nhan doi chieu toan ven.
    """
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
    """Doc tep bat ky tu o dia va ma hoa bang AES-256-GCM."""
    if not os.path.isfile(file_path):
        raise FileNotFoundError(f"Khong tim thay tep: {os.path.basename(file_path)}")
    with open(file_path, "rb") as f:
        raw_bytes = f.read()
    return encrypt_bytes_aes_gcm(raw_bytes, os.path.basename(file_path), key_bits)


def decrypt_bytes_aes_gcm(
    ciphertext: bytes, nonce: bytes, filename: str, key_bits: Sequence[int]
) -> bytes:
    """
    Giai ma du lieu AES-256-GCM bang khoa 256-bit tu tinh phia Bob.
    Neu khoa sai hoac goi tin bi thay doi, cryptography se bao InvalidTag.
    """
    aes_key = derive_aes256_key(key_bits)
    safe_name = os.path.basename(filename) or "tep_nhan.bin"
    aad = safe_name.encode("utf-8")
    return AESGCM(aes_key).decrypt(nonce, ciphertext, aad)

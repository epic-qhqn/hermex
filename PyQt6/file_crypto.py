"""Ma hoa va giai ma tep tin bat ky bang AES-256-GCM (khoa dan xuat qua SHA-256)."""

import hashlib
import os
from typing import Sequence

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from qkd_logic import derive_aes256_key

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}


def is_image_file(filename: str) -> bool:
    ext = os.path.splitext(os.path.basename(filename))[1].lower()
    return ext in IMAGE_EXTENSIONS


def encrypt_bytes_aes_gcm(raw_bytes: bytes, filename: str, key_bits: Sequence[int]) -> dict:
    """Ma hoa byte bang AES-256-GCM; gan ten tep (basename) lam AAD xac thuc."""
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
    """Giai ma AES-256-GCM; nem InvalidTag neu sai khoa hoac sai lech goi tin."""
    aes_key = derive_aes256_key(key_bits)
    safe_name = os.path.basename(filename) or "tep_nhan.bin"
    aad = safe_name.encode("utf-8")
    return AESGCM(aes_key).decrypt(nonce, ciphertext, aad)

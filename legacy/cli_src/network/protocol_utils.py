"""protocol_utils.py - Dong goi / giai goi du lieu truyen qua TCP."""
import struct


def pack_message(payload: bytes) -> bytes:
    header = struct.pack(">I", len(payload))
    return header + payload


def unpack_header(header_bytes: bytes) -> int:
    """Tra ve do dai payload doc duoc tu 4 byte header."""
    return struct.unpack(">I", header_bytes)[0]

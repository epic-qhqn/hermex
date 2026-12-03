"""Cau hinh mac dinh dung chung; ghi de bang config_local.py neu can."""

import os
from enum import Enum


class Role(Enum):
    ALICE = "ALICE"
    BOB = "BOB"


DEVICE_ROLE = Role(os.getenv("HERMEX_ROLE", "ALICE").upper())

NETWORK_CONFIG = {
    "HOST_BOB": "192.168.1.10",
    "TCP_PORT": 5050,
    "BUFFER_SIZE": 4096,
    "SOCKET_TIMEOUT": 10,
}

SERIAL_CONFIG = {
    "COM_PORT": "COM3",
    "BAUD_RATE": 115200,
    "SERIAL_TIMEOUT": 1,
}

QKD_PARAMS = {
    "KEY_LENGTH_RAW": 512,
    "QBER_SAMPLE_RATIO": 0.2,
    "QBER_THRESHOLD": 0.11,
}

PATHS = {
    "ASSETS_DIR": "assets",
    "SAMPLE_IMAGE": "assets/sample_images/lena.png",
    "LOG_DIR": "logs",
    "SEMAPHORE_ICONS": {
        0: "assets/icons/semaphore_0.png",
        45: "assets/icons/semaphore_45.png",
        90: "assets/icons/semaphore_90.png",
        135: "assets/icons/semaphore_135.png",
    },
}

try:
    from config_local import *  # noqa: F401,F403
except ImportError:
    pass

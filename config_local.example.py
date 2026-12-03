"""
Mau cau hinh rieng cho tung may (copy thanh config_local.py, khong commit len Git).

Vi du Alice:
    from config import Role
    DEVICE_ROLE = Role.ALICE
    SERIAL_CONFIG = {
        "COM_PORT": "COM5",
        "BAUD_RATE": 115200,
        "SERIAL_TIMEOUT": 1,
    }

Vi du Bob:
    from config import Role
    DEVICE_ROLE = Role.BOB
    NETWORK_CONFIG = {
        "HOST_BOB": "192.168.1.10",
        "TCP_PORT": 5050,
        "BUFFER_SIZE": 4096,
        "SOCKET_TIMEOUT": 10,
    }
"""

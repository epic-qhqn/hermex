"""Hieu chuan nguong anh sang moi truong cho cam bien LDR."""

import json
import os
import statistics
import time
from datetime import datetime

DEFAULT_CONFIG_PATH = "config.json"
DEFAULT_SAFETY_OFFSET = 300  # thang ADC 12-bit (0-4095)


def _read_one_ldr_sample(serial_conn, read_timeout_s: float = 3.0) -> int:
    deadline = time.monotonic() + read_timeout_s
    while time.monotonic() < deadline:
        raw = serial_conn.readline()
        if not raw:
            continue

        try:
            line = raw.decode("utf-8", errors="strict").strip()
        except UnicodeDecodeError:
            continue

        if not line.startswith("LDR:"):
            continue

        try:
            return int(line[len("LDR:"):])
        except ValueError:
            continue

    raise TimeoutError(
        f"Không nhận được dòng 'LDR:<giá trị>' hợp lệ nào trong {read_timeout_s}s. "
        f"Kiểm tra: ESP32 đã cắm đúng cổng, đúng baudrate, và đang chạy firmware "
        f"có gửi dữ liệu LDR chưa."
    )


def calibrate_ambient_light(serial_conn, samples: int = 20, delay_ms: int = 100) -> dict:
    if samples < 2:
        raise ValueError("samples phải >= 2 để tính được độ lệch chuẩn (standard deviation).")

    readings = []
    for i in range(samples):
        value = _read_one_ldr_sample(serial_conn)
        readings.append(value)
        if i < samples - 1:
            time.sleep(delay_ms / 1000)

    return {
        "mean": statistics.mean(readings),
        "stdev": statistics.stdev(readings),
        "samples": readings,
        "n": samples,
    }


def compute_dynamic_threshold(calibration_result: dict, safety_offset: int = DEFAULT_SAFETY_OFFSET) -> int:
    return round(calibration_result["mean"] + safety_offset)


def save_threshold_to_config(
    threshold: int,
    calibration_result: dict,
    config_path: str = DEFAULT_CONFIG_PATH,
) -> None:
    existing_data = {}
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                existing_data = json.load(f)
        except (json.JSONDecodeError, OSError):
            print(f"[Cảnh báo] Không đọc được '{config_path}' hiện có (hỏng/sai định dạng) - sẽ tạo mới.")
            existing_data = {}

    existing_data["ldr_calibration"] = {
        "threshold": threshold,
        "ambient_mean": calibration_result["mean"],
        "ambient_stdev": calibration_result["stdev"],
        "n_samples": calibration_result["n"],
        "calibrated_at": datetime.now().isoformat(timespec="seconds"),
    }

    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(existing_data, f, ensure_ascii=False, indent=2)


def run_calibration(
    serial_conn,
    samples: int = 20,
    delay_ms: int = 100,
    safety_offset: int = DEFAULT_SAFETY_OFFSET,
    config_path: str = DEFAULT_CONFIG_PATH,
):
    result = calibrate_ambient_light(serial_conn, samples=samples, delay_ms=delay_ms)
    threshold = compute_dynamic_threshold(result, safety_offset=safety_offset)
    save_threshold_to_config(threshold, result, config_path=config_path)
    return threshold, result


if __name__ == "__main__":
    import random

    class _FakeAmbientSerial:
        def __init__(self, mean=820, stdev=15, seed=42):
            self._rng = random.Random(seed)
            self._mean = mean
            self._stdev = stdev
            self._call_count = 0

        def readline(self) -> bytes:
            self._call_count += 1
            if self._call_count % 5 == 0:
                return b"ACK:SERVO:90\n"
            value = max(0, min(4095, round(self._rng.gauss(self._mean, self._stdev))))
            return f"LDR:{value}\n".encode("utf-8")

    print("=" * 60)
    print("KỊCH BẢN 1: Hiệu chuẩn với Serial giả lập (phòng ánh sáng ổn định)")
    print("=" * 60)

    fake_serial = _FakeAmbientSerial(mean=820, stdev=15)
    result = calibrate_ambient_light(fake_serial, samples=20, delay_ms=10)
    print(f"Số mẫu đã đọc     : {result['n']}")
    print(f"20 mẫu thô        : {result['samples']}")
    print(f"Trung bình (mean) : {result['mean']:.2f}")
    print(f"Độ lệch chuẩn     : {result['stdev']:.2f}")

    threshold = compute_dynamic_threshold(result, safety_offset=DEFAULT_SAFETY_OFFSET)
    print(f"Ngưỡng động (mean + offset {DEFAULT_SAFETY_OFFSET}): {threshold}")

    test_config_path = "config_demo.json"
    save_threshold_to_config(threshold, result, config_path=test_config_path)
    print(f"Đã lưu vào '{test_config_path}'. Nội dung:")
    with open(test_config_path, encoding="utf-8") as f:
        print(f.read())

    print()
    print("=" * 60)
    print("KỊCH BẢN 2: config.json đã có sẵn dữ liệu khác - không được ghi đè mất")
    print("=" * 60)

    with open(test_config_path, "w", encoding="utf-8") as f:
        json.dump({"some_other_setting": "giữ nguyên giá trị này"}, f, ensure_ascii=False, indent=2)

    threshold2, result2 = run_calibration(
        _FakeAmbientSerial(mean=700, stdev=10), samples=15, delay_ms=5, config_path=test_config_path
    )
    with open(test_config_path, encoding="utf-8") as f:
        final_data = json.load(f)
    print(json.dumps(final_data, ensure_ascii=False, indent=2))
    assert final_data.get("some_other_setting") == "giữ nguyên giá trị này", \
        "LỖI: mất dữ liệu cấu hình khác đã có sẵn trong file!"
    assert "ldr_calibration" in final_data, "LỖI: không thấy khoá ldr_calibration mới!"
    print("OK: khoá 'some_other_setting' có sẵn vẫn được giữ nguyên, chỉ thêm khoá 'ldr_calibration' mới.")

    os.remove(test_config_path)

"""Ho tro bat/tat nhanh Windows Mobile Hotspot (1 nut bam khong can Admin) & quet Wi-Fi lan can."""
from dataclasses import dataclass
import json
import subprocess
import sys
from typing import List, Optional

from PyQt6.QtCore import QThread, pyqtSignal


@dataclass
class HotspotInfo:
    supported: bool
    active: bool
    ssid: str
    password: str
    message: str


_PS_HOTSPOT_SCRIPT = r"""
$action = $args[0]
try {
    [Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime] | Out-Null
    [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime] | Out-Null
    Add-Type -AssemblyName System.Runtime.WindowsRuntime | Out-Null

    $asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
    })[0]
    function AwaitOp($op, $resType) {
        $t = $asTaskGeneric.MakeGenericMethod($resType).Invoke($null, @($op))
        $t.Wait(12000) | Out-Null
        return $t.Result
    }

    $profile = [Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile()
    if (-not $profile) {
        @{ supported=$false; active=$false; ssid=''; password=''; message='May chua co mang nguon de bat diem phat Windows. Hay noi ca 2 may chung 1 Wi-Fi hoac phat tu dien thoai.' } | ConvertTo-Json -Compress
        exit 0
    }
    $tm = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::CreateFromConnectionProfile($profile)
    $cfg = $tm.GetCurrentAccessPointConfiguration()
    $state = [string]$tm.TetheringOperationalState

    if ($action -eq 'start' -and $state -ne 'On') {
        $res = AwaitOp ($tm.StartTetheringAsync()) ([Windows.Networking.NetworkOperators.NetworkOperatorTetheringOperationResult])
        $state = [string]$tm.TetheringOperationalState
        $msg = if ($state -eq 'On') { 'Da bat Wi-Fi noi bo thanh cong' } else { 'Khong bat duoc Hotspot (' + $res.Status + ')' }
    } elseif ($action -eq 'stop' -and $state -eq 'On') {
        $res = AwaitOp ($tm.StopTetheringAsync()) ([Windows.Networking.NetworkOperators.NetworkOperatorTetheringOperationResult])
        $state = [string]$tm.TetheringOperationalState
        $msg = 'Da tat Wi-Fi noi bo'
    } else {
        $msg = if ($state -eq 'On') { 'Wi-Fi noi bo dang bat' } else { 'Wi-Fi noi bo dang tat' }
    }
    @{ supported=$true; active=($state -eq 'On'); ssid=[string]$cfg.Ssid; password=[string]$cfg.Passphrase; message=$msg } | ConvertTo-Json -Compress
} catch {
    @{ supported=$false; active=$false; ssid=''; password=''; message=('Khong ho tro Hotspot tu dong: ' + $_.Exception.Message) } | ConvertTo-Json -Compress
}
"""


def _run_ps_hotspot(action: str) -> HotspotInfo:
    if sys.platform != "win32":
        return HotspotInfo(False, False, "", "", "Chi ho tro tu dong bat Hotspot tren Windows 10/11.")
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", _PS_HOTSPOT_SCRIPT, action],
            capture_output=True,
            text=True,
            timeout=16,
            creationflags=flags,
        )
        raw = (proc.stdout or "").strip().splitlines()
        for line in reversed(raw):
            line = line.strip()
            if line.startswith("{") and line.endswith("}"):
                data = json.loads(line)
                return HotspotInfo(
                    supported=bool(data.get("supported", False)),
                    active=bool(data.get("active", False)),
                    ssid=str(data.get("ssid", "")),
                    password=str(data.get("password", "")),
                    message=str(data.get("message", "")),
                )
        return HotspotInfo(False, False, "", "", "Khong doc duoc trang thai Windows Mobile Hotspot.")
    except Exception as exc:
        return HotspotInfo(False, False, "", "", f"Loi goi Windows Hotspot: {exc}")


def get_hotspot_status() -> HotspotInfo:
    return _run_ps_hotspot("status")


def start_windows_hotspot() -> HotspotInfo:
    return _run_ps_hotspot("start")


def stop_windows_hotspot() -> HotspotInfo:
    return _run_ps_hotspot("stop")


def scan_nearby_wifi_ssids() -> List[str]:
    """Liet ke ten Wi-Fi xung quanh (de Bob xem nhanh ten Wi-Fi cua Alice)."""
    if sys.platform != "win32":
        return []
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            ["netsh", "wlan", "show", "networks"],
            capture_output=True,
            text=True,
            timeout=6,
            creationflags=flags,
        )
        out: List[str] = []
        for line in (proc.stdout or "").splitlines():
            if "SSID" in line and ":" in line and "BSSID" not in line:
                name = line.split(":", 1)[1].strip()
                if name and name not in out:
                    out.append(name)
        return out
    except Exception:
        return []


class HotspotWorker(QThread):
    """Chay lenh bat/tat/kiem tra Windows Mobile Hotspot tren luong nen khong lam do UI."""

    finished_info = pyqtSignal(object)  # HotspotInfo

    def __init__(self, action: str = "start", parent=None):
        super().__init__(parent)
        self.action = action

    def run(self):
        info = _run_ps_hotspot(self.action)
        self.finished_info.emit(info)

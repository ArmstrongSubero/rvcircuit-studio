# Copyright 2026 Armstrong Subero
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import os
import sys
import platform
import re as _re
import threading as _threading

from .common import QTimer, Signal, Qt
from PySide6.QtCore import QObject

try:
    import adafruit_board_toolkit.circuitpython_serial as _cp_serial
    HAS_ADAFRUIT_TOOLKIT = True
except ImportError:
    HAS_ADAFRUIT_TOOLKIT = False


def detect_circuitpy():
    """Path of the mounted CIRCUITPY drive, or None."""
    system = platform.system()

    if system == "Windows":
        return _detect_windows()
    elif system == "Darwin":
        return _detect_macos()
    elif system == "Linux":
        return _detect_linux()

    return None


_ERR_MODE_SET = False


def _suppress_disk_dialogs(kernel32):
    """Stop Windows showing a no disk dialog for empty card readers."""
    global _ERR_MODE_SET
    if _ERR_MODE_SET:
        return

    try:
        SEM_FAILCRITICALERRORS = 0x0001
        SEM_NOOPENFILEERRORBOX = 0x8000
        kernel32.SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOOPENFILEERRORBOX)
        _ERR_MODE_SET = True
    except Exception:
        _ERR_MODE_SET = True   # do not retry every poll


def _detect_windows():
    """Find CIRCUITPY by its volume label."""
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.windll.kernel32

    try:
        kernel32.GetLogicalDrives.restype = wintypes.DWORD
        kernel32.GetVolumeInformationW.argtypes = [
            wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
            ctypes.POINTER(wintypes.DWORD), wintypes.LPWSTR, wintypes.DWORD,
        ]
        kernel32.GetVolumeInformationW.restype = wintypes.BOOL
    except Exception:
        pass

    try:
        _suppress_disk_dialogs(kernel32)
        drives_mask = kernel32.GetLogicalDrives()
    except Exception:
        drives_mask = 0

    buf = ctypes.create_unicode_buffer(1024)
    for i, letter in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
        if drives_mask and not (drives_mask & (1 << i)):
            continue

        drive = f"{letter}:\\"
        try:
            result = kernel32.GetVolumeInformationW(drive, buf, 1024,
                                                    None, None, None, None, 0)
            if result and buf.value == "CIRCUITPY":
                return drive
        except Exception:
            continue

    if drives_mask:
        for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            drive = f"{letter}:\\"
            try:
                result = kernel32.GetVolumeInformationW(drive, buf, 1024,
                                                        None, None, None, None, 0)
                if result and buf.value == "CIRCUITPY":
                    return drive
            except Exception:
                continue

    return None


def _detect_macos():
    """Check /Volumes/ for CIRCUITPY."""
    volumes_dir = "/Volumes"
    if os.path.isdir(volumes_dir):
        for name in os.listdir(volumes_dir):
            if name.startswith("CIRCUITPY") or name.startswith("PYBFLASH"):
                path = os.path.join(volumes_dir, name)
                if os.path.isdir(path):
                    return path

    return None


def _unescape_mount(path):
    return _re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), path)


def _detect_linux_mounts():
    """Find CIRCUITPY in the mount table, wherever it was mounted."""
    try:
        with open("/proc/self/mounts", "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except OSError:
        return None

    for line in lines:
        fields = line.split()
        if len(fields) < 2:
            continue

        mount_point = _unescape_mount(fields[1])
        name = os.path.basename(mount_point.rstrip("/"))
        if name.startswith("CIRCUITPY") or name.startswith("PYBFLASH"):
            if os.path.isdir(mount_point):
                return mount_point

    return None


def _detect_linux():
    found = _detect_linux_mounts()
    if found:
        return found

    chromeos_path = "/mnt/chromeos/removable/CIRCUITPY"
    if os.path.isdir(chromeos_path):
        return chromeos_path

    search_roots = ["/media", "/mnt"]
    import getpass
    try:
        user = getpass.getuser()
        user_media = f"/media/{user}"
        if os.path.isdir(user_media):
            search_roots.insert(0, user_media)

        run_media = f"/run/media/{user}"
        if os.path.isdir(run_media):
            search_roots.insert(0, run_media)
    except Exception:
        pass

    for root in search_roots:
        if not os.path.isdir(root):
            continue

        try:
            for entry in os.listdir(root):
                if entry.startswith("CIRCUITPY") or entry.startswith("PYBFLASH"):
                    path = os.path.join(root, entry)
                    if os.path.isdir(path):
                        return path
        except PermissionError:
            continue

    return None


# USB IDs of the Baochip CircuitPython port, the pid.codes test pair.
BAOCHIP_USB_IDS = {(0x1209, 0x0001)}


def is_baochip(boot: dict) -> bool:
    """True when boot_out.txt came from a Baochip board."""
    if not boot:
        return False

    if boot.get("board_id", "").lower() == "dabao":
        return True

    return "baochip" in boot.get("raw", "").lower()


def find_repl_port():
    """Serial port of the connected CircuitPython board, or None."""
    if HAS_ADAFRUIT_TOOLKIT:
        try:
            ports = _cp_serial.repl_comports()
            if ports:
                return ports[0].device
        except Exception:
            pass

    try:
        import serial.tools.list_ports
        CP_VIDS = {0x239A, 0xF055, 0x2E8A}  # includes Raspberry Pi Pico
        for port in serial.tools.list_ports.comports():
            if hasattr(port, 'vid') and port.vid in CP_VIDS:
                return port.device

            if (getattr(port, 'vid', None), getattr(port, 'pid', None)) in BAOCHIP_USB_IDS:
                return port.device

            desc = (port.description or "").lower()
            if "circuitpython" in desc or "circuit python" in desc:
                return port.device
    except ImportError:
        pass

    return None


def safe_write(path: str, content: str) -> None:
    """Write content atomically, keeping line endings, encoding and BOM."""
    from .textio import write_text
    write_text(path, content)


def save_to_board(code: str, drive_path: str, filename: str = "code.py") -> bool:
    """Write code to the board. Returns False on failure."""
    target = os.path.join(drive_path, filename)
    try:
        from .textio import write_text
        write_text(target, code, write_through=True)
        return True
    except Exception:
        return False


class BoardStatus:
    DISCONNECTED = "disconnected"
    PARTIAL      = "partial"
    CONNECTED    = "connected"


class BoardWatcher(QObject):
    """Polls every 2 seconds for a board connecting or disconnecting."""
    board_connected    = Signal(str, str)   # drive path, port
    board_disconnected = Signal()
    board_status_changed = Signal(str)      # BoardStatus string
    _poll_result       = Signal(object, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._drive_path  = None
        self._repl_port   = None
        self._status      = BoardStatus.DISCONNECTED
        self._poll_busy   = False

        self._timer = QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self._poll)
        self._poll_result.connect(self._apply_poll)

    def start(self):
        self._timer.start()

    def stop(self):
        self._timer.stop()

    @property
    def drive_path(self):
        return self._drive_path

    @property
    def repl_port(self):
        return self._repl_port

    @property
    def status(self):
        return self._status

    def _poll(self):
        # Detection can block on a flaky drive, so run it off the UI thread.
        if self._poll_busy:
            return

        self._poll_busy = True
        _threading.Thread(target=self._poll_worker, daemon=True).start()

    def _poll_worker(self):
        try:
            drive = detect_circuitpy()
            port  = find_repl_port() if drive else None
        except Exception:
            drive, port = None, None
        finally:
            self._poll_busy = False

        try:
            self._poll_result.emit(drive, port)
        except RuntimeError:
            pass  # the window closed while polling

    def _apply_poll(self, drive, port):
        if not self._timer.isActive():
            return

        if drive and port:
            new_status = BoardStatus.CONNECTED
        elif drive:
            new_status = BoardStatus.PARTIAL
        else:
            new_status = BoardStatus.DISCONNECTED

        # Also emit when a board gains its serial port, so the REPL connects.
        first_sight = (new_status != BoardStatus.DISCONNECTED
                       and self._status == BoardStatus.DISCONNECTED)
        port_appeared = (new_status == BoardStatus.CONNECTED
                         and self._status == BoardStatus.PARTIAL)
        if first_sight or port_appeared:
            self._drive_path = drive
            self._repl_port  = port or ""
            self.board_connected.emit(drive, port or "")

        if new_status == BoardStatus.DISCONNECTED and self._status != BoardStatus.DISCONNECTED:
            self._drive_path = None
            self._repl_port  = None
            self.board_disconnected.emit()

        if new_status != self._status:
            self._status = new_status
            self._drive_path = drive
            self._repl_port  = port or ""
            self.board_status_changed.emit(new_status)


import re as _re


def read_boot_out(drive_path: str) -> dict:
    """Parse boot_out.txt, or return an empty dict."""
    boot_path = os.path.join(drive_path, "boot_out.txt")
    if not os.path.isfile(boot_path):
        return {}

    try:
        with open(boot_path, "r", encoding="utf-8", errors="replace") as f:
            raw = f.read()
    except Exception:
        return {}

    result = {"raw": raw.strip(), "version": "", "major": "",
              "board": "", "board_id": "", "outdated": False}

    m = _re.search(
        r"CircuitPython\s+([\d]+\.[\d]+\.[\d]+(?:\S*)?)\s+on\s+[^;]+;\s*(.+)",
        raw, _re.IGNORECASE
    )
    if m:
        result["version"] = m.group(1).strip()
        result["board"]   = m.group(2).strip()
        try:
            result["major"] = str(int(result["version"].split(".")[0]))
        except Exception:
            pass

    m2 = _re.search(r"Board\s+ID\s*:\s*(\S+)", raw, _re.IGNORECASE)
    if m2:
        result["board_id"] = m2.group(1).strip()

    return result


import urllib.request as _urllib_request
import json as _json

CP_RELEASES_API = "https://api.github.com/repos/adafruit/circuitpython/releases/latest"
CP_DOWNLOAD_PAGE = "https://circuitpython.org/board/{board_id}"


def _fetch_latest_cp_version() -> str:
    try:
        req = _urllib_request.Request(
            CP_RELEASES_API,
            headers={"User-Agent": "CircuitStudio/1.0"}
        )
        with _urllib_request.urlopen(req, timeout=8) as resp:
            data = _json.loads(resp.read().decode())

        tag = data.get("tag_name", "").lstrip("v")
        if any(x in tag for x in ("-alpha", "-beta", "-rc")):
            return ""

        return tag
    except Exception:
        return ""


def _version_tuple(v: str):
    """Convert '9.2.1' to (9, 2, 1) for comparison."""
    m = _re.match(r"(\d+)\.(\d+)\.(\d+)", v or "")
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)


def check_cp_version_async(board_version: str, board_id: str, callback):
    """Check for a newer CircuitPython release in the background."""
    def worker():
        latest = _fetch_latest_cp_version()
        if not latest:
            return

        board_t  = _version_tuple(board_version)
        latest_t = _version_tuple(latest)
        if board_t < latest_t:
            if board_id:
                url = CP_DOWNLOAD_PAGE.format(board_id=board_id)
            else:
                url = "https://circuitpython.org"

            callback(board_version, latest, url)

    _threading.Thread(target=worker, daemon=True).start()

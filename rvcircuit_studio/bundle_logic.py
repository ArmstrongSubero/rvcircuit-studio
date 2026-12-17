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

"""Library Manager helpers. The .mpy decoding follows circup."""

import os
import re

# Modules built into the firmware, never installed from the bundle.
BUILTIN_MODULES = {
    "adafruit_pixelbuf", "alarm", "analogio", "array", "audiobusio", "audiocore",
    "audioio", "audiomixer", "audiomp3", "audiopwmio", "binascii", "bitbangio",
    "bitmaptools", "board", "builtins", "busio", "collections", "countio",
    "digitalio", "displayio", "errno", "fontio", "framebufferio", "gc", "gifio",
    "hashlib", "i2cdisplaybus", "io", "ipaddress", "json", "keypad", "math",
    "microcontroller", "micropython", "neopixel_write", "nvm", "os",
    "paralleldisplaybus", "ps2io", "pulseio", "pwmio", "qrio", "rainbowio",
    "random", "re", "rgbmatrix", "rotaryio", "rtc", "sdcardio", "select", "sharpdisplay",
    "socketpool", "ssl", "storage", "struct", "supervisor", "sys", "terminalio",
    "time", "touchio", "traceback", "ulab", "usb_cdc", "usb_hid", "usb_midi",
    "vectorio", "watchdog", "wifi", "zlib",
}


def collect_top_level_imports(root_dir: str) -> list[str]:
    """Top level module names imported by the project."""
    found: set[str] = set()
    valid_ext = (".py",)

    for dirpath, dirnames, filenames in os.walk(root_dir):
        dirnames[:] = [
            d for d in dirnames
            if not d.startswith(".") and d.lower() != "lib"
        ]
        for fname in filenames:
            if fname.startswith("."):
                continue

            if not fname.lower().endswith(valid_ext):
                continue

            fpath = os.path.join(dirpath, fname)
            try:
                with open(fpath, "r", encoding="utf-8", errors="ignore") as fh:
                    _extract_imports(fh.read(), found)
            except Exception:
                continue

    return sorted(found)


def _extract_imports(source: str, out: set[str]) -> None:
    for raw in source.splitlines():
        line = raw.strip()
        if line.startswith("import "):
            body = line[len("import "):]
            for part in body.split(","):
                top = part.split(" as ")[0].split(".")[0].strip()
                if top:
                    out.add(top)
        elif line.startswith("from "):
            m = re.match(r"^from\s+([a-zA-Z_][\w\.]*)\s+import", line)
            if m:
                top = m.group(1).split(".")[0]
                if top:
                    out.add(top)


def is_bundle_library(name: str) -> bool:
    """True if name is not a firmware or local module."""
    return name.lower() not in BUILTIN_MODULES


def resolve_dependencies(manifest: dict, targets: list[str]) -> list[str]:
    """Target names plus all their dependencies from the bundle manifest."""
    visited: set[str] = set()

    def dfs(name: str) -> None:
        if name in visited:
            return

        visited.add(name)
        node = manifest.get(name)
        if not node:
            return

        deps = node.get("dependencies") or []
        ext = node.get("external_dependencies") or []
        for dep in list(deps) + list(ext):
            dfs(dep)

    for t in targets:
        if t:
            dfs(t)

    return sorted(visited)


_VER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


def parse_version(version_str: str):
    """Version string as a tuple of ints, or None."""
    if not version_str:
        return None

    m = _VER_RE.match(version_str.strip())
    if not m:
        m2 = re.match(r"^v?\s*(\d+)(?:\.(\d+))?(?:\.(\d+))?", version_str.strip())
        if not m2:
            return None

        return (
            int(m2.group(1)),
            int(m2.group(2)) if m2.group(2) else 0,
            int(m2.group(3)) if m2.group(3) else 0,
        )

    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def compare_versions(a, b) -> int:
    """Return <0 if a<b, 0 if equal, >0 if a>b. None sorts as (0,0,0)."""
    a = a or (0, 0, 0)
    b = b or (0, 0, 0)
    return (a > b) - (a < b)


def version_to_string(v) -> str:
    if not v:
        return ""

    return f"{v[0]}.{v[1]}.{v[2]}"


def read_installed_version(path: str):
    """__version__ of an installed .py, .mpy or package directory, or None."""
    if os.path.isdir(path):
        return _find_version_in_tree(path)

    return _version_from_file(path)


def _find_version_in_tree(dir_path: str):
    """First valid version found in a .py or .mpy under dir_path."""
    try:
        entries = sorted(os.listdir(dir_path))
    except Exception:
        return None

    files = [e for e in entries if os.path.isfile(os.path.join(dir_path, e))]
    subdirs = [e for e in entries if os.path.isdir(os.path.join(dir_path, e))]
    for e in files:
        if e.lower().endswith((".py", ".mpy")):
            v = _version_from_file(os.path.join(dir_path, e))
            if v:
                return v

    for d in subdirs:
        v = _find_version_in_tree(os.path.join(dir_path, d))
        if v:
            return v

    return None


def _version_from_file(path: str):
    lower = path.lower()
    try:
        if lower.endswith(".py"):
            with open(path, "r", encoding="utf-8", errors="ignore") as fh:
                content = fh.read()

            m = re.search(r"__version__\s*=\s*['\"]([^'\"]+)['\"]", content)
            if m:
                return parse_version(m.group(1))

            return None

        if lower.endswith(".mpy"):
            with open(path, "rb") as fh:
                buf = fh.read()

            return _version_from_mpy(buf)
    except Exception:
        return None

    return None


def _version_from_mpy(buf: bytes):
    """Read __version__ from a compiled .mpy file."""
    if len(buf) < 2:
        return None

    magic = bytes(buf[:2])
    needle = b"__version__"

    if magic == b"C\x06":
        max_decode = min(len(buf), 2 * 1024 * 1024)
        text = buf[:max_decode].decode("latin-1", errors="ignore")
        m = re.search(r"(\d+\.\d+\.\d+)\x00", text)
        return parse_version(m.group(1)) if m else None

    idx = buf.find(needle)
    if idx < 0:
        return None

    if magic == b"M\x03":
        loc = idx - 1
        halve = False
    elif magic == b"C\x05":
        loc = idx - 2
        halve = True
    else:
        return None

    if loc < 1:
        return None

    offset = 1
    while offset < loc:
        val = buf[loc - offset]
        if halve:
            val = val // 2

        if val == offset - 1:
            start = loc - offset + 1
            chunk = buf[start:loc]
            try:
                return parse_version(chunk.decode("latin-1", errors="ignore"))
            except Exception:
                return None

        offset += 1

    return None


def extract_imports_from_text(source: str) -> list[str]:
    """Top level imports from a single source string."""
    found: set[str] = set()
    _extract_imports(source, found)
    return sorted(found)


def installed_stems(lib_dir: str) -> set[str]:
    """Lowercase stems of whatever is currently in the board's lib/ folder."""
    stems: set[str] = set()
    if not lib_dir or not os.path.isdir(lib_dir):
        return stems

    try:
        for name in os.listdir(lib_dir):
            stems.add(name.rsplit(".", 1)[0].lower())
    except Exception:
        pass

    return stems


def find_missing_libraries(source: str, lib_dir: str, index: dict,
                           manifest: dict = None) -> list[str]:
    """Bundle libraries the code imports that are not in lib."""
    imported = extract_imports_from_text(source)
    have = installed_stems(lib_dir)
    index = index or {}
    manifest = manifest or {}

    missing = []
    for name in imported:
        low = name.lower()
        if not is_bundle_library(low):
            continue

        if low in have:
            continue

        if low in index or low in manifest:
            missing.append(low)

    return sorted(set(missing))

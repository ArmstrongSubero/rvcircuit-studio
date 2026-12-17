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

"""Text file reading and writing that keeps the original format."""

import os
import shutil
import tempfile


class BinaryFileError(Exception):
    pass


class TextFormat:
    __slots__ = ("encoding", "newline", "bom")

    def __init__(self, encoding="utf-8", newline="\n", bom=False):
        self.encoding = encoding
        self.newline = newline
        self.bom = bom

    def __repr__(self):
        return "TextFormat(%r, %r, bom=%r)" % (self.encoding, self.newline, self.bom)


DEFAULT_FORMAT = TextFormat()

_UTF8_BOM = b"\xef\xbb\xbf"
_SNIFF = 8192


def _looks_binary(data):
    head = data[:_SNIFF]
    if head.startswith((b"\xff\xfe", b"\xfe\xff")):
        return True

    return b"\x00" in head


def _detect_newline(data):
    crlf = data.count(b"\r\n")
    lf = data.count(b"\n") - crlf
    cr = data.count(b"\r") - crlf
    if crlf == 0 and lf == 0 and cr == 0:
        return "\n"

    if crlf >= lf and crlf >= cr:
        return "\r\n"

    if cr > lf:
        return "\r"

    return "\n"


def _decode(data):
    bom = data.startswith(_UTF8_BOM)
    body = data[len(_UTF8_BOM):] if bom else data
    try:
        return body.decode("utf-8"), "utf-8", bom
    except UnicodeDecodeError:
        return data.decode("latin-1"), "latin-1", False


def _normalize(text):
    return text.replace("\r\n", "\n").replace("\r", "\n")


def qt_offset(text, offset):
    """Position in a Qt document of the character at offset in text."""
    if text.isascii():
        return offset

    return len(text[:offset].encode("utf-16-le", "surrogatepass")) // 2


def py_offset(text, position):
    """Offset in text of the character at a Qt document position."""
    if text.isascii():
        return position

    raw = text.encode("utf-16-le", "surrogatepass")[:2 * max(0, position)]
    return len(raw.decode("utf-16-le", "ignore"))


def read_text(path):
    """Return (text, TextFormat). Text always uses '\\n' line endings."""
    with open(path, "rb") as f:
        data = f.read()

    if _looks_binary(data):
        raise BinaryFileError(path)

    text, encoding, bom = _decode(data)
    return _normalize(text), TextFormat(encoding, _detect_newline(data), bom)


def sniff_format(path):
    """Format of the file already on disk, or the default for a new file."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return TextFormat()

    if not data or _looks_binary(data):
        return TextFormat()

    _, encoding, bom = _decode(data)
    return TextFormat(encoding, _detect_newline(data), bom)


def encode_text(text, fmt):
    body = _normalize(text)
    if fmt.newline != "\n":
        body = body.replace("\n", fmt.newline)

    try:
        raw = body.encode(fmt.encoding)
    except UnicodeEncodeError as e:
        ch = e.object[e.start:e.end]
        raise UnicodeEncodeError(
            e.encoding, e.object, e.start, e.end,
            "this file isn't UTF-8, so %r can't be saved in it" % ch)

    if fmt.bom:
        raw = _UTF8_BOM + raw

    return raw


def _replace_write_through(src, dst):
    """os.replace that waits on Windows until the rename reaches the disk."""
    if os.name != "nt":
        os.replace(src, dst)
        try:
            dfd = os.open(os.path.dirname(dst) or ".", os.O_RDONLY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
        except OSError:
            pass

        return

    import ctypes
    MOVEFILE_REPLACE_EXISTING = 0x1
    MOVEFILE_WRITE_THROUGH = 0x8
    ok = ctypes.windll.kernel32.MoveFileExW(
        str(src), str(dst), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)
    if not ok:
        raise ctypes.WinError()


def write_text(path, text, fmt=None, write_through=False):
    """Write text atomically, keeping the format of the file on disk."""
    target = os.path.realpath(path)
    if fmt is None:
        fmt = sniff_format(target)

    raw = encode_text(text, fmt)
    directory = os.path.dirname(target) or "."
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".rvcs-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())

        try:
            if os.path.exists(target):
                shutil.copymode(target, tmp_path)
            elif os.name != "nt":
                mask = os.umask(0)
                os.umask(mask)
                os.chmod(tmp_path, 0o666 & ~mask)
        except OSError:
            pass

        if write_through:
            _replace_write_through(tmp_path, target)
        else:
            os.replace(tmp_path, target)
    except Exception:
        try:
            os.remove(tmp_path)
        except OSError:
            pass

        raise

    return fmt

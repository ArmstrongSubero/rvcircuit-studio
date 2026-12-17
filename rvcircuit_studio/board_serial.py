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

"""Raw REPL scripts for boards with no CIRCUITPY drive."""


def _as_bytes(content) -> bytes:
    if isinstance(content, bytes):
        return content

    return content.replace("\r\n", "\n").encode("utf-8", errors="surrogatepass")


def files_script(files: dict, delete_prefix: str = None, chunk: int = 128) -> str:
    """Script that writes files to the board and prints RV_SAVED when done."""
    lines = [
        "def _rv_files():",
        "    import os",
        "    unlocked = [False]",
        "    def _unlock():",
        "        if not unlocked[0]:",
        "            import storage",
        "            storage.remount('/', readonly=False)",
        "            unlocked[0] = True",
        "    def _do(fn, *args):",
        "        try:",
        "            return fn(*args)",
        "        except OSError as e:",
        "            if e.args[0] != 30 or unlocked[0]:",
        "                raise",
        "        _unlock()",
        "        return fn(*args)",
        "    def _open(path):",
        "        try:",
        "            return _do(open, path, 'wb')",
        "        except OSError as e:",
        "            if e.args[0] != 2:",
        "                raise",
        "        _do(os.mkdir, path.rsplit('/', 1)[0])",
        "        return _do(open, path, 'wb')",
    ]
    if delete_prefix:
        lines += [
            "    for n in os.listdir('/'):",
            f"        if n.startswith({delete_prefix!r}):",
            "            _do(os.remove, '/' + n)",
        ]

    for target, content in files.items():
        data = _as_bytes(content)
        lines += [
            f"    f = _open({target!r})",
            "    w = f.write",
        ]
        for i in range(0, len(data), chunk):
            lines.append(f"    w({data[i:i + chunk]!r})")

        lines.append("    f.close()")

    lines += [
        "    print('RV_SAVED')",
        "_rv_files()",
        "del _rv_files",
        "",
    ]
    return "\n".join(lines)


def saved(out) -> bool:
    return out is not None and "RV_SAVED" in out


def error_line(err: str) -> str:
    """Last line of a board traceback, for a short message."""
    return (err.strip().splitlines() or ["Unknown error"])[-1]

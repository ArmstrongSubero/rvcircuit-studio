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

"""Code completion for the CircuitPython API."""

import json
import os
import re

MAX_SOURCE_CHARS = 400000
MAIN = "__main__"

_api = None
_host = None
_file_cache = {}


def api():
    global _api
    if _api is None:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cp_api.json")
        try:
            with open(path, encoding="utf-8") as f:
                _api = json.load(f)
        except (OSError, ValueError):
            _api = {"modules": {}, "boards": {}, "builtins": [], "modnames": []}

    return _api


def set_host(host):
    """The main window. Its board and project say where to look for modules."""
    global _host
    _host = host


def host_context(current_file=None):
    """(board_id, folders to search for local modules)."""
    dirs = []
    if current_file:
        dirs.append(os.path.dirname(current_file))

    board_id = None
    if _host is not None:
        board_id = getattr(_host, "_board_id", None)
        for root in (getattr(_host, "current_project_directory", None),
                     getattr(_host, "_board_drive", None)):
            if root:
                dirs += [root, os.path.join(root, "lib")]

    seen = []
    for d in dirs:
        if d and d not in seen:
            seen.append(d)

    return board_id, seen


_IDENT = re.compile(r"[A-Za-z_]\w*")
_IMPORT = re.compile(r"\s*import\s+(.+)")
_FROM = re.compile(r"\s*from\s+([\w.]+)\s+import\s+(.+)")
_CLASS = re.compile(r"(\s*)class\s+([A-Za-z_]\w*)\s*(?:\(([^)]*)\))?\s*:")
_DEF = re.compile(r"(\s*)(?:async\s+)?def\s+([A-Za-z_]\w*)\s*\(")
_ASSIGN = re.compile(r"(\s*)(self\.)?([A-Za-z_]\w*)\s*(?::[^=]+)?=(?!=)\s*(.+)")
_WITH = re.compile(r"\s*(?:async\s+)?with\s+(.+?)\s+as\s+([A-Za-z_]\w*)\s*:")

_CTX_FROM = re.compile(r"\s*from\s+([\w.]*)$")
_CTX_IMPORT = re.compile(r"\s*import\s+(?:[\w.]+(?:\s+as\s+\w+)?\s*,\s*)*([\w.]*)$")
_CTX_FROM_IMPORT = re.compile(
    r"\s*from\s+([\w.]+)\s+import\s+\(?\s*(?:\w+(?:\s+as\s+\w+)?\s*,\s*)*\w*$")


def _strip_comment(line):
    """The line without its trailing comment, or None inside a string."""
    quote = None
    i = 0
    n = len(line)
    while i < n:
        c = line[i]
        if quote:
            if c == "\\":
                i += 2
                continue

            if c == quote:
                quote = None
        elif c in "\"'":
            quote = c
        elif c == "#":
            return line[:i]

        i += 1

    return None if quote else line


def _triple_state(line, state):
    """The triple quote still open at the end of the line, or None."""
    i = 0
    n = len(line)
    while i < n:
        if state:
            j = line.find(state, i)
            while j > 0 and line[j - 1] == "\\":
                j = line.find(state, j + 1)

            if j < 0:
                return state

            i = j + 3
            state = None
            continue

        c = line[i]
        if c == "#":
            return None

        if c in "\"'":
            if line.startswith(c * 3, i):
                state = c * 3
                i += 3
                continue

            i += 1
            while i < n and line[i] != c:
                i += 2 if line[i] == "\\" else 1

        i += 1

    return state


def _skip_group(text, i):
    """Index just past the bracket group opening at text[i], or -1."""
    pairs = {"(": ")", "[": "]", "{": "}"}
    stack = []
    n = len(text)
    while i < n:
        c = text[i]
        if c in "\"'":
            j = i + 1
            while j < n and text[j] != c:
                j += 2 if text[j] == "\\" else 1

            i = j
        elif c in pairs:
            stack.append(pairs[c])
        elif c in ")]}":
            if not stack or stack.pop() != c:
                return -1

            if not stack:
                return i + 1

        i += 1

    return -1


def _chain_start(text):
    """Start of the dotted expression that ends at the end of text."""
    i = len(text)
    while i > 0:
        c = text[i - 1]
        if c.isalnum() or c == "_" or c == ".":
            i -= 1
        elif c in ")]":
            depth = 0
            j = i - 1
            while j >= 0:
                if text[j] in ")]}":
                    depth += 1
                elif text[j] in "([{":
                    depth -= 1
                    if depth == 0:
                        break

                j -= 1

            if j < 0:
                return i

            i = j
        else:
            break

    return i


class _Resolver:
    def __init__(self, board_id, dirs):
        self.modules = api()["modules"]
        self.board = api()["boards"].get(board_id or "", None)
        self.dirs = dirs
        self.local = {}
        self.names = {}

    def module(self, name):
        if name in self.local:
            return self.local[name]

        if name in self.modules:
            return self.modules[name]

        found = _local_module(name, self.dirs)
        if found is not None:
            self.local[name] = found

        return found

    def klass(self, ref):
        mod, _, name = ref.rpartition(".")
        m = self.module(mod)
        return m["c"].get(name) if m else None

    def class_members(self, ref, seen=None):
        seen = seen or set()
        if ref in seen:
            return {}

        seen.add(ref)
        cls = self.klass(ref)
        if cls is None:
            return {}

        out = {}
        for base in cls.get("b", ()):
            out.update(self.class_members(base, seen))

        out.update(cls["m"])
        return out

    def module_members(self, name):
        mod = self.module(name)
        if mod is None:
            return {}

        out = dict(mod["m"])
        if name == "board" and self.board is not None:
            out.update(self.board["m"])

        return out

    def submodules(self, name):
        prefix = name + "."
        return {m[len(prefix):].split(".")[0] for m in self.modules if m.startswith(prefix)}

    def member(self, typ, name):
        kind, ref = typ
        if kind == "mod":
            mod = self.module(ref)
            if mod is None:
                return None

            if name in mod["c"]:
                return ("cls", ref + "." + name)

            members = self.module_members(ref)
            if members.get(name):
                return ("obj", members[name])

            if self.module(ref + "." + name) is not None and (ref + "." + name) in self.modules:
                return ("mod", ref + "." + name)

            return None

        t = self.class_members(ref).get(name)
        return ("obj", t) if t else None

    def members_of(self, typ):
        kind, ref = typ
        if kind == "mod":
            mod = self.module(ref)
            if mod is None:
                return None

            return set(self.module_members(ref)) | set(mod["c"]) | self.submodules(ref)

        if self.klass(ref) is None:
            return None

        return {n for n in self.class_members(ref) if not n.startswith("__")}

    def type_of(self, expr):
        """Type of a dotted expression such as board.I2C() or None."""
        expr = expr.strip()
        m = _IDENT.match(expr)
        if not m:
            return None

        typ = self.names.get(m.group(0))
        i = m.end()
        n = len(expr)
        while typ is not None and i < n:
            c = expr[i]
            if c == ".":
                m = _IDENT.match(expr, i + 1)
                if not m:
                    return None

                typ = self.member(typ, m.group(0))
                i = m.end()
            elif c == "(":
                i = _skip_group(expr, i)
                if i < 0:
                    return None

                if typ[0] == "cls":
                    typ = ("obj", typ[1])
                elif typ[0] != "obj":
                    return None
            elif c.isspace():
                i += 1
            else:
                return None

        return typ

    def bind_import(self, spec):
        for part in spec.split(","):
            words = part.split()
            if not words:
                continue

            name = words[0]
            if not re.fullmatch(r"[\w.]+", name):
                continue

            if len(words) == 3 and words[1] == "as":
                self.names[words[2]] = ("mod", name)
            elif len(words) == 1:
                top = name.split(".")[0]
                self.names[top] = ("mod", top)

    def bind_from(self, module, spec):
        spec = spec.strip().strip("()")
        if spec.strip() == "*":
            mod = self.module(module)
            for name in (set(self.module_members(module)) | set(mod["c"])) if mod else ():
                typ = self.member(("mod", module), name)
                if typ:
                    self.names[name] = typ

            return

        for part in spec.split(","):
            words = part.split()
            if not words or not _IDENT.fullmatch(words[0]):
                continue

            alias = words[2] if len(words) == 3 and words[1] == "as" else words[0]
            typ = self.member(("mod", module), words[0])
            if typ is None and (module + "." + words[0]) in self.modules:
                typ = ("mod", module + "." + words[0])

            if typ is not None:
                self.names[alias] = typ

    def scan(self, text, cursor_line):
        """Read the imports, classes and assignments of the current file."""
        main = {"m": {}, "c": {}}
        self.local[MAIN] = main
        klass = None
        klass_indent = 0
        cursor_class = None
        triple = None
        for number, raw in enumerate(text.split("\n")):
            was_open = triple
            triple = _triple_state(raw, triple)
            if was_open or triple:
                continue

            line = _strip_comment(raw)
            if line is None or not line.strip():
                continue

            indent = len(line) - len(line.lstrip())
            if klass is not None and indent <= klass_indent:
                klass = None

            if number == cursor_line:
                cursor_class = klass

            m = _CLASS.match(line)
            if m:
                klass = m.group(2)
                klass_indent = len(m.group(1))
                bases = []
                for base in (m.group(3) or "").split(","):
                    typ = self.type_of(base) if base.strip() else None
                    if typ and typ[0] == "cls":
                        bases.append(typ[1])

                main["c"][klass] = {"b": bases, "m": {}}
                self.names[klass] = ("cls", MAIN + "." + klass)
                continue

            m = _DEF.match(line)
            if m:
                if klass is not None and len(m.group(1)) > klass_indent:
                    main["c"][klass]["m"].setdefault(m.group(2), "")
                elif not m.group(1):
                    main["m"].setdefault(m.group(2), "")

                continue

            m = _FROM.match(line)
            if m:
                self.bind_from(m.group(1), m.group(2))
                continue

            m = _IMPORT.match(line)
            if m:
                self.bind_import(m.group(1))
                continue

            m = _WITH.match(line)
            if m:
                typ = self.type_of(m.group(1))
                if typ and typ[0] == "obj":
                    entered = self.class_members(typ[1]).get("__enter__")
                    self.names[m.group(2)] = ("obj", entered or typ[1])

                continue

            m = _ASSIGN.match(line)
            if m:
                typ = self.type_of(m.group(4))
                ref = typ[1] if typ and typ[0] == "obj" else ""
                if m.group(2):
                    if klass is not None:
                        members = main["c"][klass]["m"]
                        if ref or m.group(3) not in members:
                            members[m.group(3)] = ref
                elif klass is not None and indent > klass_indent:
                    main["c"][klass]["m"].setdefault(m.group(3), ref)
                elif typ is not None:
                    self.names[m.group(3)] = typ
                elif not m.group(1):
                    main["m"].setdefault(m.group(3), "")

        if cursor_class is not None:
            self.names["self"] = ("obj", MAIN + "." + cursor_class)

    def module_names(self, parent=""):
        if parent:
            return self.submodules(parent)

        names = api()["modnames"]
        if self.board is not None:
            out = {names[i] for i in self.board["mods"] if i < len(names)}
        else:
            out = set(names)

        out = {n.split(".")[0] for n in out if not n.startswith("_")}
        for d in self.dirs:
            try:
                entries = os.listdir(d)
            except OSError:
                continue

            for entry in entries:
                stem, ext = os.path.splitext(entry)
                if ext in (".py", ".mpy") or (not ext and os.path.isdir(os.path.join(d, entry))):
                    if _IDENT.fullmatch(stem) and not stem.startswith("_"):
                        out.add(stem)

        out.discard("code")
        out.discard("main")
        out.discard("boot")
        return out


def _local_module(name, dirs):
    """Members of a .py module found in dirs, or None."""
    rel = name.replace(".", os.sep)
    for d in dirs:
        for path in (os.path.join(d, rel + ".py"), os.path.join(d, rel, "__init__.py")):
            try:
                st = os.stat(path)
            except OSError:
                continue

            key = (st.st_mtime_ns, st.st_size)
            cached = _file_cache.get(path)
            if cached and cached[0] == key:
                return cached[1]

            try:
                if st.st_size > MAX_SOURCE_CHARS:
                    raise OSError

                with open(path, encoding="utf-8", errors="replace") as f:
                    text = f.read()
            except OSError:
                continue

            r = _Resolver(None, [])
            r.scan(text, -1)
            mod = r.local[MAIN]
            for cls in mod["c"].values():
                cls["b"] = []
                cls["m"] = {k: "" for k in cls["m"]}

            mod["m"] = {k: "" for k in mod["m"]}
            _file_cache[path] = (key, mod)
            return mod

    return None


def complete(text, cursor_line, prefix, board_id=None, dirs=()):
    """Names to offer at the cursor, or None to use the words of the file."""
    if len(text) > MAX_SOURCE_CHARS or len(prefix) > 2000:
        return None

    triple = None
    for number, line in enumerate(text.split("\n")):
        if number >= cursor_line:
            break

        triple = _triple_state(line, triple)

    if _triple_state(prefix, triple):
        return None

    if not triple and _strip_comment(prefix) != prefix:
        return None

    r = _Resolver(board_id, list(dirs))

    m = _CTX_FROM.match(prefix) or _CTX_IMPORT.match(prefix)
    if m:
        parent, _, _partial = m.group(1).rpartition(".")
        return r.module_names(parent)

    m = _CTX_FROM_IMPORT.match(prefix)
    if m:
        return r.members_of(("mod", m.group(1)))

    partial = re.search(r"\w*$", prefix).group(0)
    head = prefix[:len(prefix) - len(partial)]
    if not head.endswith("."):
        return None

    expr = head[:-1]
    expr = expr[_chain_start(expr):]
    if not expr or expr[0].isdigit():
        return None

    r.scan(text, cursor_line)
    typ = r.type_of(expr)
    if typ is None:
        return None

    words = r.members_of(typ)
    if words is not None and typ == ("mod", "board") and r.board is None:
        # On an unknown board, also offer the pin names the file already uses.
        words |= set(re.findall(r"\bboard\.([A-Za-z_]\w*)", text))

    return words

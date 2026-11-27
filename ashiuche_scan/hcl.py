"""Read literal block attributes without evaluating Terraform expressions."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

LEX = re.compile(
    r'(?P<space>\s+)|(?P<comment>\#.*|//.*)|(?P<block>/\*)|'
    r'(?P<here><<(-?)([\w-]+)[ \t]*\r?\n)|'
    r'(?P<string>"(?:[^"\\\n]|\\.)*")|(?P<word>[\w.-]+)|(?P<other>.)'
)


@dataclass
class Token:
    value: str
    line: int
    children: list[Token] | None = None


def tokens(source):
    root = []
    stack = [("", root)]
    offset, line = 0, 1
    while offset < len(source):
        match = LEX.match(source, offset)
        end = match.end()
        kind, value = match.lastgroup, match.group()
        if value.startswith("<<") and value.endswith("\n"):
            marker = value[2:].strip()
            indented = marker.startswith("-")
            marker = marker.lstrip("-")
            pattern = (r"^[ \t]*" if indented else "^") + re.escape(marker) + r"[ \t]*\r?$"
            closing = re.compile(pattern, re.M).search(source, end)
            if not closing:
                raise ValueError(f"unterminated heredoc at line {line}")
            end, value = closing.end(), "<heredoc>"
        elif kind == "block":
            closing = source.find("*/", end)
            if closing < 0:
                raise ValueError(f"unterminated comment at line {line}")
            end = closing + 2
        elif value == '"':
            raise ValueError(f"unterminated string at line {line}")
        if kind not in {"space", "block", "comment"}:
            if value in ("{", "[", "("):
                token = Token(value, line, [])
                stack[-1][1].append(token)
                stack.append(({"{": "}", "[": "]", "(": ")"}[value], token.children))
            elif value in ("}", "]", ")"):
                if value != stack[-1][0]:
                    raise ValueError(f"unexpected {value} at line {line}")
                stack.pop()
            else:
                stack[-1][1].append(Token(value, line))
        line += source.count("\n", offset, end)
        offset = end
    if len(stack) > 1:
        raise ValueError(f"expected {stack[-1][0]} before end of file")
    return root


@dataclass
class Block:
    kind: str
    labels: tuple
    line: int
    file: str
    attrs: dict = field(default_factory=dict)
    blocks: list = field(default_factory=list)

    @property
    def address(self):
        return ".".join(self.labels if self.kind == "resource" else (self.kind, *self.labels))


def key(token):
    return token.value.strip('"')


def body(parts, block):
    i = 0
    while i < len(parts):
        start = parts[i]
        if start.value == ",":
            i += 1
            continue
        i += 1
        if i < len(parts) and parts[i].value in ("=", ":"):
            i += 1
            first = i
            while i < len(parts) and parts[i].value != ",":
                if i > first and parts[i].line > parts[i-1].line:
                    break
                i += 1
            if first == i:
                raise ValueError(f"missing attribute value at line {start.line}")
            block.attrs[key(start)] = parts[first:i]
        else:
            labels = []
            while i < len(parts) and (parts[i].value.startswith('"') or re.fullmatch(r"[\w-]+", parts[i].value)):
                labels.append(key(parts[i]))
                i += 1
            if i >= len(parts) or parts[i].value != "{":
                raise ValueError(f"incomplete block at line {start.line}")
            child = Block(start.value, tuple(labels), start.line, block.file)
            if block.kind or child.kind in ("resource", "module", "variable"):
                body(parts[i].children, child)
            block.blocks.append(child)
            i += 1


def scalar(expr, defaults=None):
    if len(expr) != 1:
        return None
    raw = expr[0].value
    if defaults and raw.startswith("var."):
        return defaults.get(raw[4:])
    if raw.startswith('"') and '$' + '{' not in raw and '%{' not in raw:
        try:
            return json.loads(raw)
        except ValueError:
            return None
    if re.fullmatch(r"\d+", raw):
        return int(raw)
    return None


def object_entries(expr):
    if len(expr) != 1 or expr[0].value != "{":
        return None
    obj = Block("object", (), 0, "")
    try:
        body(expr[0].children, obj)
    except ValueError:
        return None
    return obj.attrs


def read_tree(path):
    files, skipped = [], []
    base = path if path.is_dir() else path.parent
    single = path.is_file()
    if single:
        files = list(base.glob("*.tf"))
    else:
        def onerror(error):
            skipped.append({"file": os.path.relpath(error.filename, base), "reason": error.strerror})
        for directory, dirs, names in os.walk(path, onerror=onerror):
            dirs[:] = sorted(d for d in dirs if d not in {".terraform", ".git"})
            files.extend(Path(directory, n) for n in sorted(names) if n.endswith(".tf"))
    blocks = []
    for tf in sorted(files):
        name = tf.relative_to(base).as_posix()
        try:
            if tf.is_symlink():
                raise ValueError("symbolic link")
            root = Block("", (), 1, name)
            body(tokens(tf.read_text(encoding="utf-8")), root)
            for block in root.blocks:
                expected = {"resource": 2, "module": 1, "variable": 1}.get(block.kind)
                if expected and len(block.labels) != expected:
                    raise ValueError(f"invalid {block.kind} labels at line {block.line}")
            allowed = {"variable"} if single and tf != path else {"resource", "module", "variable"}
            blocks.extend(b for b in root.blocks if b.kind in allowed)
        except (OSError, ValueError, RecursionError) as error:
            reason = error.strerror if isinstance(error, OSError) else str(error)
            skipped.append({"file": name, "reason": reason})
    return blocks, skipped

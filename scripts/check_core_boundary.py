#!/usr/bin/env python3
"""Enforce deterministic Stdlib-only core boundaries and pinned TigerBeetle submodule."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

FORBIDDEN_MODULES = (
    "Arg",
    "Async",
    "Async_kernel",
    "Async_unix",
    "Condition",
    "Domain",
    "Domainslib",
    "Eio",
    "Filename",
    "Gc",
    "In_channel",
    "Lwt",
    "Marshal",
    "Mutex",
    "Out_channel",
    "Random",
    "Scanf",
    "Semaphore",
    "Sys",
    "Thread",
    "Unix",
)

FORBIDDEN_IO_CALLS = (
    "Stdlib.stdin",
    "Stdlib.stdout",
    "Stdlib.stderr",
    "stdin",
    "stdout",
    "stderr",
    "open_in",
    "open_in_bin",
    "open_in_gen",
    "open_out",
    "open_out_bin",
    "open_out_gen",
    "close_in",
    "close_in_noerr",
    "close_out",
    "close_out_noerr",
    "flush",
    "flush_all",
    "input_char",
    "input_line",
    "really_input",
    "really_input_string",
    "input_byte",
    "input_binary_int",
    "input_value",
    "seek_in",
    "pos_in",
    "in_channel_length",
    "set_binary_mode_in",
    "output_char",
    "output_string",
    "output_bytes",
    "output_substring",
    "output_byte",
    "output_binary_int",
    "output_value",
    "seek_out",
    "pos_out",
    "out_channel_length",
    "set_binary_mode_out",
    "print_char",
    "print_string",
    "print_bytes",
    "print_int",
    "print_float",
    "print_endline",
    "print_newline",
    "prerr_char",
    "prerr_string",
    "prerr_bytes",
    "prerr_int",
    "prerr_float",
    "prerr_endline",
    "prerr_newline",
    "read_line",
    "read_int",
    "read_int_opt",
    "read_float",
    "read_float_opt",
)

# Modules that provide pure formatting/utilities alongside I/O functions:
# map module name -> (forbidden_members, allow_unqualified_when_opened).
PARTIAL_IO_MODULES: dict[str, tuple[tuple[str, ...], bool]] = {
    "Printf": (("printf", "eprintf", "fprintf", "kfprintf"), True),
    "Format": (
        (
            "printf",
            "eprintf",
            "fprintf",
            "kfprintf",
            "std_formatter",
            "err_formatter",
            "get_std_formatter",
            "get_err_formatter",
            "formatter_of_out_channel",
            "synchronized_formatter_of_out_channel",
            "set_formatter_out_channel",
            "pp_set_formatter_out_channel",
            "print_flush",
            "print_bool",
            "print_space",
            "print_cut",
            "print_break",
            "print_custom_break",
            "print_as",
            "print_substring",
            "print_substring_as",
            "print_if_newline",
            "force_newline",
            "print_tab",
            "print_tbreak",
        ),
        True,
    ),
    "Stdlib": (("input", "output"), False),
}

_IDENT_L = r"(?<![A-Za-z0-9_'])"
_IDENT_R = r"(?![A-Za-z0-9_'])"
_MOD_ALT = "|".join(FORBIDDEN_MODULES)
_MOD_PREFIX = r"(?:[A-Z][A-Za-z0-9_']*\s*\.\s*)*"
MODULE_RE = re.compile(
    rf"""
    {_IDENT_L}(?:open!?|include)\s+\(?\s*{_MOD_PREFIX}(?P<open>{_MOD_ALT}){_IDENT_R}
    | {_IDENT_L}module\s+[A-Z_][A-Za-z0-9_']*(?:\s*\([^)]*\))*(?:\s*:\s*(?:sig{_IDENT_R}(?:(?!{_IDENT_L}end{_IDENT_R}).)*?{_IDENT_L}end{_IDENT_R}|[A-Za-z_][A-Za-z0-9_'.]*))?\s*=\s*(?:functor\s*\([^)]*\)\s*->\s*)*\(?\s*{_MOD_PREFIX}(?P<alias>{_MOD_ALT}){_IDENT_R}
    | \(\s*module\s+{_MOD_PREFIX}(?P<pack>{_MOD_ALT}){_IDENT_R}
    | {_IDENT_L}module\s+type\s+of\s+\(?\s*{_MOD_PREFIX}(?P<mtype>{_MOD_ALT}){_IDENT_R}
    | {_IDENT_L}Stdlib\s*\.\s*(?P<stdlib>{_MOD_ALT}){_IDENT_R}
    | {_IDENT_L}(?P<qual>{_MOD_ALT})\s*\.
    """,
    re.VERBOSE | re.DOTALL,
)
MODULE_DEF_HEADER_RE = re.compile(
    _IDENT_L
    + r"module\s+(?:rec\s+)?"
    + r"(?P<lhs>[A-Z][A-Za-z0-9_']*)(?:\s*\([^)]*\))*"
    + rf"(?:\s*:\s*(?:sig{_IDENT_R}(?:(?!{_IDENT_L}end{_IDENT_R}).)*?{_IDENT_L}end{_IDENT_R}|[A-Za-z_][A-Za-z0-9_'.]*))?"
    + r"\s*=\s*",
    re.DOTALL,
)
_MODULE_ALIAS_RHS_RE = re.compile(
    r"(?:functor\s*\([^)]*\)\s*->\s*)*(?P<lparen>\()?\s*"
    + r"(?P<path>[A-Z][A-Za-z0-9_']*(?:\s*\.\s*[A-Z][A-Za-z0-9_']*)*)"
    + _IDENT_R,
    re.DOTALL,
)
_MODULE_STRUCT_RHS_RE = re.compile(
    r"(?:functor\s*\([^)]*\)\s*->\s*)*\s*(?P<struct>struct)" + _IDENT_R,
    re.DOTALL,
)
IO_CALL_RE = re.compile(
    _IDENT_L
    + "("
    + "|".join(re.escape(x).replace(r"\.", r"\s*\.\s*") for x in FORBIDDEN_IO_CALLS)
    + ")"
    + _IDENT_R
)
SHA_RE = re.compile(r"`([0-9a-f]{40})`")


def _match_quoted_string_open(source: str, i: int) -> tuple[str, int] | None:
    """If source[i:] starts an OCaml quoted string `{id|`, return (`|id}`, end_index)."""
    if source[i] != "{":
        return None
    n = len(source)
    j = i + 1
    while j < n and ("a" <= source[j] <= "z" or source[j] == "_"):
        j += 1
    if j < n and source[j] == "|":
        delim = source[i + 1 : j]
        return "|" + delim + "}", j + 1
    return None


def strip_ocaml_comments_and_strings(source: str) -> str:
    """Replace OCaml nested comments and string/char literals with spaces, preserving line numbers."""
    out: list[str] = []
    i = 0
    n = len(source)
    comment_depth = 0
    in_string = False
    quoted_close: str | None = None
    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if in_string:
            if ch == "\\" and i + 1 < n:
                out.append(" ")
                out.append("\n" if nxt == "\n" else " ")
                i += 2
            elif ch == '"':
                in_string = False
                out.append(" ")
                i += 1
            else:
                out.append("\n" if ch == "\n" else " ")
                i += 1
        elif quoted_close is not None:
            if source.startswith(quoted_close, i):
                out.append(" " * len(quoted_close))
                i += len(quoted_close)
                quoted_close = None
            else:
                out.append("\n" if ch == "\n" else " ")
                i += 1
        elif comment_depth > 0:
            if ch == "(" and nxt == "*":
                comment_depth += 1
                out.append("  ")
                i += 2
            elif ch == "*" and nxt == ")":
                comment_depth -= 1
                out.append("  ")
                i += 2
            elif ch == "'" and nxt == '"' and i + 2 < n and source[i + 2] == "'":
                out.append("   ")
                i += 3
            elif ch == "'" and nxt == "\\" and i + 3 < n and source[i + 3] == "'":
                out.append("    ")
                i += 4
            elif ch == '"':
                in_string = True
                out.append(" ")
                i += 1
            elif (q := _match_quoted_string_open(source, i)) is not None:
                quoted_close, end_open = q
                out.append(" " * (end_open - i))
                i = end_open
            else:
                out.append("\n" if ch == "\n" else " ")
                i += 1
        else:
            if ch == "(" and nxt == "*":
                comment_depth = 1
                out.append("  ")
                i += 2
            elif ch == '"':
                in_string = True
                out.append(" ")
                i += 1
            elif (q := _match_quoted_string_open(source, i)) is not None:
                quoted_close, end_open = q
                out.append(" " * (end_open - i))
                i = end_open
            elif ch == "'" and i + 2 < n and source[i + 2] == "'" and nxt != "\\":
                out.append("   ")
                i += 3
            elif ch == "'" and nxt == "\\" and i + 3 < n and source[i + 3] == "'":
                out.append("    ")
                i += 4
            else:
                out.append(ch)
                i += 1
    return "".join(out)


def check_src_dune(root: Path) -> list[str]:
    dune_path = root / "ocam/src/dune"
    if not dune_path.is_file():
        return [f"Missing {dune_path}."]
    # Strip `;` s-expression comments.
    lines = [line.split(";", 1)[0] for line in dune_path.read_text(encoding="utf-8").splitlines()]
    text = "\n".join(lines)
    m = re.search(r"\(\s*libraries\b([^)]*)\)", text, re.S)
    if m:
        libs = " ".join(m.group(1).split())
        return [
            f"ocam/src/dune declares `(libraries {libs})`, violating the Stdlib-only core boundary. "
            "Fix: remove `(libraries ...)` from ocam/src/dune and keep Async/I/O/external "
            "dependencies at an integration boundary outside ocam/src/."
        ]
    return []


def check_core_sources(root: Path) -> list[str]:
    src_dir = root / "ocam/src"
    if not src_dir.is_dir():
        return [f"Missing {src_dir}."]
    errors: list[str] = []
    for path in sorted(list(src_dir.glob("*.ml")) + list(src_dir.glob("*.mli"))):
        rel = path.relative_to(root)
        cleaned = strip_ocaml_comments_and_strings(path.read_text(encoding="utf-8"))
        for match in MODULE_RE.finditer(cleaned):
            group_name = match.lastgroup
            assert group_name is not None
            mod = match.group(group_name)
            lineno = cleaned.count("\n", 0, match.start(group_name)) + 1
            errors.append(
                f"{rel}:{lineno}: references non-deterministic/I/O/concurrency module `{mod}`. "
                "Fix: keep ocam/src/ deterministic and synchronous; move clock/I/O/Async "
                "calls to a caller or integration adapter."
            )
        for match in IO_CALL_RE.finditer(cleaned):
            ident = re.sub(r"\s+", "", match.group(1))
            lineno = cleaned.count("\n", 0, match.start(1)) + 1
            errors.append(
                f"{rel}:{lineno}: calls forbidden I/O primitive `{ident}` inside deterministic core. "
                "Fix: remove I/O from ocam/src/ and return structured values instead."
            )
        errors.extend(_check_partial_io_modules(rel, cleaned))
    return errors


_SCOPE_TOKEN_RE = re.compile(
    r";;"
    r"|[(\[{)\]}]"
    r"|(?<![A-Za-z0-9_'])(?:begin|struct|sig|object|end|let|in|and|type|exception|external|val|module|class|open|include)(?![A-Za-z0-9_'])"
)


def _find_matching_delim(text: str, open_pos: int) -> int:
    """Return index just past the delimiter matching text[open_pos] in (, [, {."""
    depth = 0
    for idx in range(open_pos, len(text)):
        ch = text[idx]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth == 0:
                return idx + 1
    return len(text)


def _find_block_scope_end(text: str, start_pos: int) -> int:
    """Return end index of the enclosing block/struct/parens starting at start_pos."""
    depth = 0
    for match in _SCOPE_TOKEN_RE.finditer(text, start_pos):
        tok = match.group(0)
        if tok in ("(", "[", "{", "begin", "struct", "sig", "object"):
            depth += 1
        elif tok in (")", "]", "}", "end"):
            if depth == 0:
                return match.start()
            depth -= 1
    return len(text)


def _let_has_matching_in(tokens: list[re.Match[str]], idx: int) -> bool:
    """Return True if the `let` at tokens[idx] is closed by a matching `in` in this block."""
    depth = 0
    let_depth = 1
    for match in tokens[idx + 1 :]:
        tok = match.group(0)
        if tok in ("(", "[", "{", "begin", "struct", "sig", "object"):
            depth += 1
        elif tok in (")", "]", "}", "end"):
            if depth == 0:
                return False
            depth -= 1
        elif depth == 0:
            if tok in (";;", "external", "val", "class"):
                return False
            if tok == "let":
                let_depth += 1
            elif tok == "in":
                let_depth -= 1
                if let_depth == 0:
                    return True
    return False


class _ModuleBinding(NamedTuple):
    lhs: str
    rhs_parts: tuple[str, ...] | None
    struct_span: tuple[int, int] | None
    decl_pos: int
    scope_start: int
    scope_end: int
    is_local: bool


class _IncludeStmt(NamedTuple):
    path: tuple[str, ...]
    decl_pos: int
    scope_start: int
    scope_end: int


class _OpenStmt(NamedTuple):
    path: tuple[str, ...]
    decl_pos: int
    scope_start: int
    scope_end: int


class _ValueDef(NamedTuple):
    name: str
    name_pos: int
    decl_pos: int
    scope_start: int
    scope_end: int
    is_local: bool


def _find_matching_block_bounds(text: str, start_pos: int) -> tuple[int, int]:
    """Return (close_start, close_end) for the closing delimiter matching start_pos."""
    depth = 0
    for match in _SCOPE_TOKEN_RE.finditer(text, start_pos):
        tok = match.group(0)
        if tok in ("(", "[", "{", "begin", "struct", "sig", "object"):
            depth += 1
        elif tok in (")", "]", "}", "end"):
            depth -= 1
            if depth == 0:
                return match.start(), match.end()
    return len(text), len(text)


def _find_let_expr_scope_end(
    text: str, start_pos: int, *, stop_at_and: bool = True
) -> int:
    """Return end index of the expression body following `let open/module ... in` or a let RHS."""
    tokens = list(_SCOPE_TOKEN_RE.finditer(text, start_pos))
    depth = 0
    let_depth = 0
    for idx, match in enumerate(tokens):
        tok = match.group(0)
        prev_tok = tokens[idx - 1].group(0) if idx > 0 else ""
        if tok in ("(", "[", "{", "begin", "struct", "sig", "object"):
            depth += 1
        elif tok in (")", "]", "}", "end"):
            if depth == 0:
                return match.start()
            depth -= 1
        elif depth == 0:
            if tok == ";;":
                return match.start()
            if tok == "let":
                if let_depth == 0 and not _let_has_matching_in(tokens, idx):
                    return match.start()
                let_depth += 1
            elif tok == "in":
                if let_depth == 0:
                    return match.start()
                let_depth -= 1
            elif tok == "and" and let_depth == 0:
                if stop_at_and:
                    return match.start()
            elif tok in ("external", "val", "class") and let_depth == 0:
                return match.start()
            elif (
                tok in ("type", "exception", "module", "open", "include")
                and let_depth == 0
                and prev_tok != "let"
            ):
                return match.start()
    return len(text)


def _find_enclosing_let_rec_eq(text: str, and_pos: int) -> int | None:
    """If `and` at and_pos belongs to a `let rec` group, return the position of its first `=`."""
    tokens = list(_SCOPE_TOKEN_RE.finditer(text, 0, and_pos))
    depth = 0
    in_depth = 0
    for match in reversed(tokens):
        tok = match.group(0)
        if tok in (")", "]", "}", "end"):
            depth += 1
        elif tok in ("(", "[", "{", "begin", "struct", "sig", "object"):
            if depth == 0:
                return None
            depth -= 1
        elif depth == 0:
            if tok == "in":
                in_depth += 1
            elif tok == "let":
                if in_depth > 0:
                    in_depth -= 1
                    continue
                if re.match(rf"let\s+rec{_IDENT_R}", text[match.start() :]):
                    return _find_eq_at_depth0(text, match.end())
                return None
            elif tok in (";;", "type", "exception", "external", "val", "class", "module"):
                if in_depth == 0:
                    return None
    return None


def _find_matching_in_end(text: str, start_pos: int) -> int | None:
    """Return index just past the matching `in` at depth 0 starting from start_pos."""
    depth = 0
    let_depth = 0
    for match in _SCOPE_TOKEN_RE.finditer(text, start_pos):
        tok = match.group(0)
        if tok in ("(", "[", "{", "begin", "struct", "sig", "object"):
            depth += 1
        elif tok in (")", "]", "}", "end"):
            if depth == 0:
                return None
            depth -= 1
        elif depth == 0:
            if tok == "let":
                let_depth += 1
            elif tok == "in":
                if let_depth == 0:
                    return match.end()
                let_depth -= 1
            elif tok == ";;":
                return None
    return None


def _find_eq_at_depth0(text: str, start_pos: int) -> int | None:
    """Return index of the first top-level `=` starting at start_pos (skipping nested blocks)."""
    depth = 0
    for match in re.finditer(
        r";;|[(\[{)\]}]|=|(?<![A-Za-z0-9_'])(?:begin|struct|sig|object|end)(?![A-Za-z0-9_'])",
        text[start_pos:],
    ):
        tok = match.group(0)
        if tok in ("(", "[", "{", "begin", "struct", "sig", "object"):
            depth += 1
        elif tok in (")", "]", "}", "end"):
            if depth == 0:
                return None
            depth -= 1
        elif depth == 0:
            if tok == ";;":
                return None
            if tok == "=":
                abs_pos = start_pos + match.start()
                prev_ch = text[abs_pos - 1] if abs_pos > 0 else ""
                next_ch = text[abs_pos + 1] if abs_pos + 1 < len(text) else ""
                if prev_ch not in "=!<>:" and next_ch not in "=>":
                    return abs_pos
    return None


class _ModuleEnv:
    """Lexically scoped module/value environment with memoized resolution."""

    def __init__(self, cleaned: str, member_alt: str) -> None:
        self.bindings: list[_ModuleBinding] = []
        self.includes: list[_IncludeStmt] = []
        self.opens: list[_OpenStmt] = []
        self.value_defs: list[_ValueDef] = []
        self.value_def_positions: set[int] = set()

        self._collect(cleaned, member_alt)

        self._target_cache: dict[
            tuple[tuple[str, ...], int], tuple[str, str | tuple[int, int]] | None
        ] = {}
        self._member_cache: dict[
            tuple[tuple[int, int], str], tuple[str, str | tuple[int, int]] | None
        ] = {}
        self._val_status_cache: dict[
            tuple[tuple[str, str | tuple[int, int]] | None, str], str
        ] = {}
        self._in_progress_targets: set[tuple[tuple[str, ...], int]] = set()
        self._in_progress_members: set[tuple[tuple[int, int], str]] = set()
        self._in_progress_vals: set[tuple[tuple[int, int], str]] = set()

        # Resolve opens once in declaration order so lookup across active opens is O(N) not O(2^N).
        self.opens.sort(key=lambda op: op.decl_pos)
        self.open_targets: list[
            tuple[_OpenStmt, tuple[str, str | tuple[int, int]] | None]
        ] = []
        self.struct_opens: list[tuple[_OpenStmt, tuple[int, int]]] = []
        for op in self.opens:
            target = self.resolve_target(op.path, op.decl_pos)
            self.open_targets.append((op, target))
            if target is not None and target[0] == "struct":
                assert isinstance(target[1], tuple)
                self.struct_opens.append((op, target[1]))

    def _collect(self, cleaned: str, member_alt: str) -> None:
        for match in MODULE_DEF_HEADER_RE.finditer(cleaned):
            lhs = match.group("lhs")
            decl_pos = match.start()
            rhs_start = match.end()
            prefix = cleaned[:decl_pos].rstrip()
            is_let_module = bool(re.search(rf"{_IDENT_L}let$", prefix))

            rhs_parts: tuple[str, ...] | None = None
            struct_span: tuple[int, int] | None = None
            rhs_end = rhs_start
            alias_match = _MODULE_ALIAS_RHS_RE.match(cleaned, rhs_start)
            if alias_match is not None:
                after_path = alias_match.end()
                # Functor applications such as `Map.Make(Int)` define a fresh module, not an alias.
                next_nonspace = re.match(r"\s*(\S)?", cleaned[after_path:])
                next_ch = next_nonspace.group(1) if next_nonspace else None
                if next_ch != "(":
                    rhs_parts = tuple(p.strip() for p in alias_match.group("path").split("."))
                    rhs_end = after_path
                    if alias_match.group("lparen"):
                        close_paren = re.match(r"\s*\)", cleaned[rhs_end:])
                        if close_paren is not None:
                            rhs_end += close_paren.end()
            if rhs_parts is None:
                struct_match = _MODULE_STRUCT_RHS_RE.match(cleaned, rhs_start)
                if struct_match is not None:
                    s_start = struct_match.start("struct")
                    body_end, rhs_end = _find_matching_block_bounds(cleaned, s_start)
                    struct_span = (s_start, body_end)
                elif rhs_start < len(cleaned) and cleaned[rhs_start] == "(":
                    rhs_end = _find_matching_delim(cleaned, rhs_start)

            if is_let_module:
                in_end = _find_matching_in_end(cleaned, rhs_end)
                if in_end is not None:
                    scope_start = in_end
                    scope_end = _find_let_expr_scope_end(cleaned, scope_start)
                    self.bindings.append(
                        _ModuleBinding(
                            lhs, rhs_parts, struct_span, decl_pos, scope_start, scope_end, True
                        )
                    )
                    continue
            scope_start = rhs_end
            scope_end = _find_block_scope_end(cleaned, scope_start)
            self.bindings.append(
                _ModuleBinding(
                    lhs, rhs_parts, struct_span, decl_pos, scope_start, scope_end, False
                )
            )

        local_open_re = re.compile(
            _IDENT_L
            + r"(?P<path>[A-Z][A-Za-z0-9_']*(?:\s*\.\s*[A-Z][A-Za-z0-9_']*)*)"
            + r"\s*\.\s*(?P<delim>[\(\[\{])"
        )
        for match in local_open_re.finditer(cleaned):
            path = tuple(p.strip() for p in match.group("path").split("."))
            open_pos = match.start("delim")
            self.opens.append(
                _OpenStmt(path, match.start(), open_pos, _find_matching_delim(cleaned, open_pos))
            )

        open_or_include_re = re.compile(
            _IDENT_L
            + r"(?P<kw>open!?|include)\s+(?P<lparen>\()?\s*"
            + r"(?P<path>[A-Z][A-Za-z0-9_']*(?:\s*\.\s*[A-Z][A-Za-z0-9_']*)*)"
            + _IDENT_R,
            re.DOTALL,
        )
        for match in open_or_include_re.finditer(cleaned):
            kw = match.group("kw")
            path = tuple(p.strip() for p in match.group("path").split("."))
            decl_pos = match.start()
            prefix = cleaned[:decl_pos].rstrip()
            is_let_open = kw.startswith("open") and bool(re.search(rf"{_IDENT_L}let$", prefix))
            if is_let_open:
                tail_re = (
                    rf"\s*\)\s*in{_IDENT_R}"
                    if match.group("lparen")
                    else rf"\s*in{_IDENT_R}"
                )
                in_match = re.match(tail_re, cleaned[match.end() :])
                if in_match is not None:
                    scope_start = match.end() + in_match.end()
                    scope_end = _find_let_expr_scope_end(cleaned, scope_start)
                    self.opens.append(_OpenStmt(path, decl_pos, scope_start, scope_end))
                    continue
            scope_start = match.end()
            if match.group("lparen"):
                close_paren = re.match(r"\s*\)", cleaned[scope_start:])
                if close_paren is not None:
                    scope_start += close_paren.end()
            scope_end = _find_block_scope_end(cleaned, scope_start)
            if kw == "include":
                self.includes.append(_IncludeStmt(path, decl_pos, scope_start, scope_end))
            self.opens.append(_OpenStmt(path, decl_pos, scope_start, scope_end))

        value_def_re = re.compile(
            _IDENT_L
            + r"(?P<kw>let(?:\s+rec)?|and|val)\s+(?P<name>"
            + member_alt
            + r")"
            + _IDENT_R
        )
        for match in value_def_re.finditer(cleaned):
            kw = match.group("kw")
            name = match.group("name")
            name_pos = match.start("name")
            self.value_def_positions.add(name_pos)
            if kw == "val":
                continue
            decl_pos = match.start()
            is_rec = bool(re.match(r"let\s+rec$", kw))
            rec_eq_pos = (
                _find_enclosing_let_rec_eq(cleaned, decl_pos) if kw == "and" else None
            )
            if rec_eq_pos is not None:
                is_rec = True
            eq_pos = _find_eq_at_depth0(cleaned, match.end())
            in_end = _find_matching_in_end(cleaned, match.end())
            if in_end is not None:
                if is_rec and (rec_eq_pos is not None or eq_pos is not None):
                    scope_start = (rec_eq_pos if rec_eq_pos is not None else eq_pos) + 1  # type: ignore[operator]
                else:
                    scope_start = in_end
                scope_end = _find_let_expr_scope_end(cleaned, in_end)
                self.value_defs.append(
                    _ValueDef(name, name_pos, decl_pos, scope_start, scope_end, True)
                )
                continue
            if eq_pos is None:
                continue
            if is_rec:
                scope_start = (rec_eq_pos if rec_eq_pos is not None else eq_pos) + 1
            else:
                scope_start = _find_let_expr_scope_end(
                    cleaned, eq_pos + 1, stop_at_and=False
                )
            scope_end = _find_block_scope_end(cleaned, match.end())
            self.value_defs.append(
                _ValueDef(name, name_pos, decl_pos, scope_start, scope_end, False)
            )

    def resolve_struct_member(
        self, struct_span: tuple[int, int], member: str, _depth: int = 0
    ) -> tuple[str, str | tuple[int, int]] | None:
        key = (struct_span, member)
        if key in self._member_cache:
            return self._member_cache[key]
        if _depth > 16 or key in self._in_progress_members:
            return None
        self._in_progress_members.add(key)
        try:
            s_start, body_end = struct_span
            candidates: list[tuple[int, tuple[str, str | tuple[int, int]] | None]] = []
            for b in self.bindings:
                if (
                    not b.is_local
                    and b.lhs == member
                    and s_start < b.decl_pos < body_end
                    and b.scope_end == body_end
                ):
                    if b.rhs_parts is not None:
                        resolved = self.resolve_target(b.rhs_parts, b.decl_pos, _depth + 1)
                    elif b.struct_span is not None:
                        resolved = ("struct", b.struct_span)
                    else:
                        resolved = None
                    candidates.append((b.decl_pos, resolved))
            for inc in self.includes:
                if s_start < inc.decl_pos < body_end and inc.scope_end == body_end:
                    inc_target = self.resolve_target(inc.path, inc.decl_pos, _depth + 1)
                    if inc_target is not None and inc_target[0] == "struct":
                        assert isinstance(inc_target[1], tuple)
                        sub = self.resolve_struct_member(inc_target[1], member, _depth + 1)
                        if sub is not None:
                            candidates.append((inc.decl_pos, sub))
            result = max(candidates, key=lambda item: item[0])[1] if candidates else None
            self._member_cache[key] = result
            return result
        finally:
            self._in_progress_members.discard(key)

    def resolve_target(
        self, path: tuple[str, ...], pos: int, _depth: int = 0
    ) -> tuple[str, str | tuple[int, int]] | None:
        if not path or _depth > 16:
            return None
        key = (path, pos)
        if key in self._target_cache:
            return self._target_cache[key]
        if key in self._in_progress_targets:
            return None
        self._in_progress_targets.add(key)
        try:
            if len(path) >= 2:
                prefix = self.resolve_target(path[:-1], pos, _depth + 1)
                if prefix is None:
                    result = None
                elif prefix == ("builtin", "Stdlib"):
                    result = ("builtin", path[-1])
                elif prefix[0] == "struct":
                    assert isinstance(prefix[1], tuple)
                    result = self.resolve_struct_member(prefix[1], path[-1], _depth + 1)
                else:
                    result = None
                self._target_cache[key] = result
                return result

            cur = path[0]
            candidates: list[tuple[int, tuple[str, str | tuple[int, int]] | None]] = []
            for b in self.bindings:
                if b.lhs == cur and b.scope_start <= pos < b.scope_end:
                    if b.rhs_parts is not None:
                        resolved = self.resolve_target(b.rhs_parts, b.decl_pos, _depth + 1)
                    elif b.struct_span is not None:
                        resolved = ("struct", b.struct_span)
                    else:
                        resolved = None
                    candidates.append((b.scope_start, resolved))
            # Only opens that resolved to a `struct` can export submodules.
            for op, struct_span in self.struct_opens:
                if op.scope_start <= pos < op.scope_end:
                    sub = self.resolve_struct_member(struct_span, cur, _depth + 1)
                    if sub is not None:
                        candidates.append((op.scope_start, sub))
            result = (
                max(candidates, key=lambda item: item[0])[1] if candidates else ("builtin", cur)
            )
            self._target_cache[key] = result
            return result
        finally:
            self._in_progress_targets.discard(key)

    def member_io_status(
        self, target: tuple[str, str | tuple[int, int]] | None, fn: str
    ) -> str:
        """Return partial-IO module name if `target` exposes `fn` as I/O, 'override' if shadowed, else 'absent'."""
        if target is None:
            return "absent"
        key = (target, fn)
        if key in self._val_status_cache:
            return self._val_status_cache[key]
        kind, val = target
        if kind == "builtin":
            assert isinstance(val, str)
            if val in PARTIAL_IO_MODULES and fn in PARTIAL_IO_MODULES[val][0]:
                res = val
            else:
                res = "absent"
            self._val_status_cache[key] = res
            return res
        assert isinstance(val, tuple)
        val_key = (val, fn)
        if val_key in self._in_progress_vals:
            return "absent"
        self._in_progress_vals.add(val_key)
        try:
            s_start, body_end = val
            candidates: list[tuple[int, str]] = []
            for v in self.value_defs:
                if (
                    not v.is_local
                    and v.name == fn
                    and s_start < v.decl_pos < body_end
                    and v.scope_end == body_end
                ):
                    candidates.append((v.decl_pos, "override"))
            for inc in self.includes:
                if s_start < inc.decl_pos < body_end and inc.scope_end == body_end:
                    inc_target = self.resolve_target(inc.path, inc.decl_pos)
                    status = self.member_io_status(inc_target, fn)
                    if status != "absent":
                        candidates.append((inc.decl_pos, status))
            res = max(candidates, key=lambda item: item[0])[1] if candidates else "absent"
            self._val_status_cache[key] = res
            return res
        finally:
            self._in_progress_vals.discard(val_key)


def _check_partial_io_modules(rel: Path, cleaned: str) -> list[str]:
    """Check I/O members of partially-allowed modules (e.g. Printf/Format) across scoped aliases and opens."""
    all_members = sorted(
        {m for members, _ in PARTIAL_IO_MODULES.values() for m in members},
        key=len,
        reverse=True,
    )
    member_alt = "|".join(re.escape(m) for m in all_members)
    env = _ModuleEnv(cleaned, member_alt)
    call_re = re.compile(
        _IDENT_L
        + r"(?:(?P<modpath>[A-Z][A-Za-z0-9_']*(?:\s*\.\s*[A-Z][A-Za-z0-9_']*)*)\s*\.\s*)?"
        + rf"(?P<fn>{member_alt})"
        + _IDENT_R
    )
    errors: list[str] = []
    for match in call_re.finditer(cleaned):
        modpath = match.group("modpath")
        fn = match.group("fn")
        fn_pos = match.start("fn")
        if modpath is not None:
            path = tuple(p.strip() for p in modpath.split("."))
            target = env.resolve_target(path, match.start())
            status = env.member_io_status(target, fn)
            if status not in PARTIAL_IO_MODULES:
                continue
            clean_mod = ".".join(path)
            ident = f"{clean_mod}.{fn}"
            lineno = cleaned.count("\n", 0, fn_pos) + 1
            errors.append(
                f"{rel}:{lineno}: calls forbidden I/O primitive `{ident}` inside deterministic core. "
                "Fix: remove I/O from ocam/src/ and return structured values instead."
            )
        else:
            if fn_pos in env.value_def_positions:
                continue
            # Skip field projections or qualified accesses through unrelated expressions (e.g. x.printf).
            prev_idx = fn_pos - 1
            while prev_idx >= 0 and cleaned[prev_idx].isspace():
                prev_idx -= 1
            if prev_idx >= 0 and cleaned[prev_idx] == ".":
                continue
            candidates: list[tuple[int, str]] = []
            for v in env.value_defs:
                if v.name == fn and v.scope_start <= fn_pos < v.scope_end:
                    candidates.append((v.scope_start, "override"))
            for op, target in env.open_targets:
                if op.scope_start <= fn_pos < op.scope_end:
                    status = env.member_io_status(target, fn)
                    if status == "override":
                        candidates.append((op.scope_start, "override"))
                    elif status in PARTIAL_IO_MODULES and PARTIAL_IO_MODULES[status][1]:
                        candidates.append((op.scope_start, status))
            if not candidates:
                continue
            winner = max(candidates, key=lambda item: item[0])[1]
            if winner in PARTIAL_IO_MODULES:
                lineno = cleaned.count("\n", 0, fn_pos) + 1
                errors.append(
                    f"{rel}:{lineno}: calls forbidden I/O primitive `{fn} (via opened {winner})` inside deterministic core. "
                    "Fix: remove I/O from ocam/src/ and return structured values instead."
                )
    return errors


def check_pinned_submodule(root: Path) -> list[str]:
    errors: list[str] = []
    doc_shas: dict[str, str] = {}
    for rel in ("README.md", "ocam/OCAML_REWRITE.md"):
        path = root / rel
        if not path.is_file():
            continue
        m = SHA_RE.search(path.read_text(encoding="utf-8"))
        if m:
            doc_shas[rel] = m.group(1)

    if not doc_shas:
        return ["Could not locate pinned TigerBeetle revision SHA in README.md or ocam/OCAML_REWRITE.md."]

    unique_doc_shas = set(doc_shas.values())
    if len(unique_doc_shas) != 1:
        summary = ", ".join(f"{k}={v}" for k, v in sorted(doc_shas.items()))
        errors.append(
            f"Documented TigerBeetle revision SHAs disagree ({summary}). "
            "Fix: keep README.md and ocam/OCAML_REWRITE.md pinned to the same submodule revision."
        )
        return errors

    expected_sha = next(iter(unique_doc_shas))
    ls_tree = subprocess.run(
        ["git", "-C", str(root), "ls-tree", "HEAD", "--", "path/to/tigerbeetle"],
        capture_output=True,
        text=True,
        check=False,
    )
    if ls_tree.returncode != 0 or not ls_tree.stdout.strip():
        errors.append(
            "Could not inspect gitlink `path/to/tigerbeetle` via `git ls-tree HEAD -- path/to/tigerbeetle`."
        )
        return errors

    parts = ls_tree.stdout.strip().split()
    actual_sha = parts[2] if len(parts) >= 3 else ""
    if actual_sha != expected_sha:
        errors.append(
            f"Submodule `path/to/tigerbeetle` is at {actual_sha}, but docs pin {expected_sha}. "
            "Fix: revert submodule changes (`git checkout HEAD -- path/to/tigerbeetle`) unless "
            "explicitly advancing the pinned TigerBeetle oracle."
        )

    status = subprocess.run(
        ["git", "-C", str(root), "status", "--porcelain", "--", "path/to/tigerbeetle"],
        capture_output=True,
        text=True,
        check=False,
    )
    if status.returncode == 0 and status.stdout.strip():
        errors.append(
            f"Submodule `path/to/tigerbeetle` has uncommitted changes ({status.stdout.strip()}). "
            "Fix: do not edit or advance the pinned TigerBeetle reference submodule."
        )
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory to check.",
    )
    args = parser.parse_args()
    root: Path = args.root

    errors = []
    errors.extend(check_src_dune(root))
    errors.extend(check_core_sources(root))
    errors.extend(check_pinned_submodule(root))

    if errors:
        print("Core boundary check FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(
        "check_core_boundary: OK (ocam/src is Stdlib-only and pure; "
        "path/to/tigerbeetle matches pinned revision)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

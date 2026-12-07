#!/usr/bin/env python3
"""Enforce deterministic Stdlib-only core boundaries and pinned TigerBeetle submodule."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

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
MODULE_ALIAS_DECL_RE = re.compile(
    _IDENT_L
    + r"module\s+(?P<lhs>[A-Z][A-Za-z0-9_']*)(?:\s*\([^)]*\))*"
    + rf"(?:\s*:\s*(?:sig{_IDENT_R}(?:(?!{_IDENT_L}end{_IDENT_R}).)*?{_IDENT_L}end{_IDENT_R}|[A-Za-z_][A-Za-z0-9_'.]*))?"
    + r"\s*=\s*(?:functor\s*\([^)]*\)\s*->\s*)*\(?\s*"
    + _MOD_PREFIX
    + r"(?P<rhs>[A-Z][A-Za-z0-9_']*)"
    + _IDENT_R,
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


def _find_let_open_scope_end(text: str, start_pos: int) -> int:
    """Return end index of the expression body following `let open M in`."""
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
            elif tok in ("and", "external", "val", "class") and let_depth == 0:
                return match.start()
            elif (
                tok in ("type", "exception", "module", "open", "include")
                and let_depth == 0
                and prev_tok != "let"
            ):
                return match.start()
    return len(text)


def _find_open_spans(cleaned: str, alias_alt: str) -> list[tuple[int, int]]:
    """Return lexical (start, end) spans where any alias in alias_alt is opened."""
    spans: list[tuple[int, int]] = []
    local_open_re = re.compile(
        rf"(?<![A-Za-z0-9_'])(?:{alias_alt})\s*\.\s*(?P<delim>[\(\[\{{])"
    )
    for match in local_open_re.finditer(cleaned):
        open_pos = match.start("delim")
        spans.append((open_pos, _find_matching_delim(cleaned, open_pos)))

    open_re = re.compile(
        rf"(?<![A-Za-z0-9_'])(?P<kw>open!?|include)\s+(?P<lparen>\()?\s*{_MOD_PREFIX}(?:{alias_alt})(?![A-Za-z0-9_'])",
        re.DOTALL,
    )
    for match in open_re.finditer(cleaned):
        kw = match.group("kw")
        prefix = cleaned[: match.start()].rstrip()
        is_let_open = kw.startswith("open") and bool(
            re.search(r"(?<![A-Za-z0-9_'])let$", prefix)
        )
        if is_let_open:
            tail_re = (
                r"\s*\)\s*in(?![A-Za-z0-9_'])"
                if match.group("lparen")
                else r"\s*in(?![A-Za-z0-9_'])"
            )
            in_match = re.match(tail_re, cleaned[match.end() :])
            if in_match is not None:
                scope_start = match.end() + in_match.end()
                spans.append((scope_start, _find_let_open_scope_end(cleaned, scope_start)))
                continue
        scope_start = match.end()
        if match.group("lparen"):
            close_paren = re.match(r"\s*\)", cleaned[scope_start:])
            if close_paren is not None:
                scope_start += close_paren.end()
        spans.append((scope_start, _find_block_scope_end(cleaned, scope_start)))
    return spans


def _check_partial_io_modules(rel: Path, cleaned: str) -> list[str]:
    """Check I/O members of partially-allowed modules (e.g. Printf/Format) across aliases and opens."""
    alias_pairs = [
        (m.group("lhs"), m.group("rhs")) for m in MODULE_ALIAS_DECL_RE.finditer(cleaned)
    ]
    errors: list[str] = []
    for mod_name, (members, allow_unqualified) in PARTIAL_IO_MODULES.items():
        aliases = {mod_name}
        changed = True
        while changed:
            changed = False
            for lhs, rhs in alias_pairs:
                if rhs in aliases and lhs not in aliases:
                    aliases.add(lhs)
                    changed = True

        alias_alt = "|".join(re.escape(a) for a in sorted(aliases, key=len, reverse=True))
        open_spans = _find_open_spans(cleaned, alias_alt) if allow_unqualified else []
        member_alt = "|".join(re.escape(m) for m in members)
        call_re = re.compile(
            rf"(?<![A-Za-z0-9_'])(?:(?P<mod>[A-Z][A-Za-z0-9_']*)\s*\.\s*)?(?P<fn>{member_alt})(?![A-Za-z0-9_'])"
        )
        for match in call_re.finditer(cleaned):
            mod = match.group("mod")
            fn = match.group("fn")
            if mod is not None:
                if mod not in aliases:
                    continue
                ident = f"{mod}.{fn}"
                lineno = cleaned.count("\n", 0, match.start("fn")) + 1
            else:
                fn_pos = match.start("fn")
                if not any(start <= fn_pos < end for start, end in open_spans):
                    continue
                # Skip field projections or qualified accesses through unrelated modules (e.g. x.printf).
                prev_idx = fn_pos - 1
                while prev_idx >= 0 and cleaned[prev_idx].isspace():
                    prev_idx -= 1
                if prev_idx >= 0 and cleaned[prev_idx] == ".":
                    continue
                ident = f"{fn} (via opened {mod_name})"
                lineno = cleaned.count("\n", 0, fn_pos) + 1
            errors.append(
                f"{rel}:{lineno}: calls forbidden I/O primitive `{ident}` inside deterministic core. "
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

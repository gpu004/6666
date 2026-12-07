#!/usr/bin/env python3
"""Verify OxCaml toolchain pins, opam exec usage in CI, and doc/manifest consistency."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

DOC_FILES = (
    "AGENTS.md",
    "README.md",
    "CONTRIBUTING.md",
    "doc/README.md",
    "doc/architecture.md",
    "ocam/OCAML_REWRITE.md",
)

WORKFLOW_FILES = (
    ".github/workflows/tb_ocaml_ci.yml",
    ".github/workflows/tb_ocaml_coverage.yml",
)

BARE_OPAM_TOOL_RE = re.compile(
    r"(?:^|[;&|(]\s*)(?:(?:if|then|elif|else|do|!)\s+)*"
    r"(?:[A-Z_][A-Z0-9_]*=(?:\"[^\"]*\"|'[^']*'|\S+)\s+)*"
    r"(dune|ocamlformat|bisect-ppx-report)\b"
)

CLAUSE_SEP_RE = re.compile(r"(?:\n\s*\n|\n(?=\s*(?:[-*]|#+)\s)|[.!?;](?:\s|$))")
STACK_CLAIM_RE = re.compile(
    r"(?:"
    r"(?i:\b(?:prefer|use[sd]?|using|built\s+(?:on|with)|depends?\s+on|stack|libraries)\b)"
    r".*?\b(?:Base\s*/\s*Core|Base|Core|Async)\b"
    r"|"
    r"\bBase\s*/\s*Core\b"
    r")"
)
NEGATION_RE = re.compile(
    r"\b(?:no|not|never|avoid|without|independent\s+of|rather\s+than|instead\s+of)\b",
    re.IGNORECASE,
)
BOUNDARY_QUAL_RE = re.compile(
    r"(?:\b(?:integration\s+boundary|adapter)\b|\boutside\s+(?:the\s+core\b|`?ocam/src\b))",
    re.IGNORECASE,
)


def extract_ci_pins(ci_text: str) -> tuple[str | None, str | None]:
    compiler = re.search(r"ocaml-compiler:\s*(oxcaml-compiler\.[A-Za-z0-9._+-]+)", ci_text)
    formatter = re.search(r"ocamlformat\.([A-Za-z0-9._+-]+)", ci_text)
    return (
        compiler.group(1) if compiler else None,
        f"ocamlformat.{formatter.group(1)}" if formatter else None,
    )


def _iter_workflow_commands(lines: list[str]) -> list[tuple[int, str]]:
    commands: list[tuple[int, str]] = []
    in_run_block = False
    block_indent = 0
    pending_lineno: int | None = None
    pending_parts: list[str] = []

    def flush_pending() -> None:
        nonlocal pending_lineno, pending_parts
        if pending_lineno is not None:
            commands.append((pending_lineno, " ".join(pending_parts)))
            pending_lineno = None
            pending_parts = []

    for lineno, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        run_match = re.match(r"^(\s*)(?:-\s+)?run:\s*(.*)$", raw_line)
        if run_match and (not in_run_block or indent <= block_indent):
            flush_pending()
            rest = run_match.group(2).strip()
            if rest in ("|", ">", "|-", ">-", "|+", ">+"):
                in_run_block = True
                block_indent = indent
            else:
                in_run_block = False
                if rest:
                    commands.append((lineno, rest))
            continue
        if in_run_block:
            if indent <= block_indent:
                flush_pending()
                in_run_block = False
                continue
            if pending_lineno is None:
                pending_lineno = lineno
            if stripped.endswith("\\") and not stripped.endswith("\\\\"):
                pending_parts.append(stripped[:-1].rstrip())
            else:
                pending_parts.append(stripped)
                flush_pending()

    flush_pending()
    return commands


def check_workflow_opam_exec(root: Path, rel_path: str) -> list[str]:
    path = root / rel_path
    if not path.is_file():
        return []
    errors: list[str] = []
    lines = path.read_text(encoding="utf-8").splitlines()
    for lineno, cmd_line in _iter_workflow_commands(lines):
        for m in BARE_OPAM_TOOL_RE.finditer(cmd_line):
            tool = m.group(1)
            errors.append(
                f"{rel_path}:{lineno}: invokes `{tool}` directly without `opam exec --` "
                f"({cmd_line!r}). Fix: prefix with `opam exec -- {tool} ...`."
            )
    return errors


def check_opam_and_dune_project(root: Path) -> list[str]:
    dune_proj = root / "ocam/dune-project"
    opam_file = root / "ocam/tigerbeetle_ocaml.opam"
    if not dune_proj.is_file() or not opam_file.is_file():
        return [
            "Missing ocam/dune-project or ocam/tigerbeetle_ocaml.opam; "
            "cannot verify manifest consistency."
        ]
    dp_text = dune_proj.read_text(encoding="utf-8")
    opam_text = opam_file.read_text(encoding="utf-8")
    errors: list[str] = []

    dp_synopsis = re.search(r'\(synopsis\s+"([^"]+)"\)', dp_text)
    opam_synopsis = re.search(r'^synopsis:\s*"([^"]+)"', opam_text, re.M)
    if dp_synopsis and opam_synopsis and dp_synopsis.group(1) != opam_synopsis.group(1):
        errors.append(
            "ocam/tigerbeetle_ocaml.opam synopsis differs from ocam/dune-project. "
            "Fix: edit ocam/dune-project and regenerate with `dune build tigerbeetle_ocaml.opam`."
        )

    dp_license = re.search(r"\(license\s+([^)\s]+)\)", dp_text)
    opam_license = re.search(r'^license:\s*"([^"]+)"', opam_text, re.M)
    if dp_license and opam_license and dp_license.group(1) != opam_license.group(1):
        errors.append(
            "ocam/tigerbeetle_ocaml.opam license differs from ocam/dune-project. "
            "Fix: edit ocam/dune-project and regenerate with `dune build tigerbeetle_ocaml.opam`."
        )

    for pkg in ("ocaml", "oxcaml", "qcheck"):
        in_dp = bool(re.search(rf"(?:^|\s|\(){re.escape(pkg)}(?:\s|\)|$)", dp_text, re.M))
        in_opam = bool(re.search(rf'"{re.escape(pkg)}"', opam_text))
        if in_dp != in_opam:
            errors.append(
                f"Dependency `{pkg}` mismatch between ocam/dune-project ({in_dp}) and "
                f"ocam/tigerbeetle_ocaml.opam ({in_opam}). Fix: regenerate with "
                "`dune build tigerbeetle_ocaml.opam`."
            )
    return errors


def _iter_doc_clauses(text: str) -> list[tuple[int, str]]:
    """Split markdown prose into (start_lineno, normalized_clause) pairs."""
    clauses: list[tuple[int, str]] = []
    pos = 0
    for sep in CLAUSE_SEP_RE.finditer(text):
        chunk = text[pos : sep.start()]
        stripped = chunk.lstrip()
        if stripped:
            offset = pos + (len(chunk) - len(stripped))
            lineno = text.count("\n", 0, offset) + 1
            clauses.append((lineno, " ".join(stripped.split())))
        pos = sep.end()
    tail = text[pos:]
    stripped = tail.lstrip()
    if stripped:
        offset = pos + (len(tail) - len(stripped))
        lineno = text.count("\n", 0, offset) + 1
        clauses.append((lineno, " ".join(stripped.split())))
    return clauses


def check_doc_core_stack(root: Path) -> list[str]:
    """Ensure docs do not claim Base/Core/Async as the core stack while ocam/src is Stdlib-only."""
    src_dune = root / "ocam/src/dune"
    if not src_dune.is_file():
        return []
    dune_text = "\n".join(
        line.split(";", 1)[0] for line in src_dune.read_text(encoding="utf-8").splitlines()
    )
    if re.search(r"\(\s*libraries\b", dune_text):
        return []

    errors: list[str] = []
    for rel_path in DOC_FILES:
        path = root / rel_path
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for lineno, clause in _iter_doc_clauses(text):
            match = STACK_CLAIM_RE.search(clause)
            if (
                match
                and not NEGATION_RE.search(clause[: match.end()])
                and not BOUNDARY_QUAL_RE.search(clause)
            ):
                errors.append(
                    f"{rel_path}:{lineno}: describes non-Stdlib stack/libraries ({match.group(0)!r}) "
                    "while ocam/src/dune is Stdlib-only. Fix: document the Stdlib-only core "
                    "boundary (keep Async at an integration boundary outside ocam/src/)."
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

    ci_path = root / ".github/workflows/tb_ocaml_ci.yml"
    if not ci_path.is_file():
        print(f"ERROR: missing {ci_path}", file=sys.stderr)
        return 1

    ci_text = ci_path.read_text(encoding="utf-8")
    errors: list[str] = []

    compiler_pin, formatter_pin = extract_ci_pins(ci_text)
    if not compiler_pin:
        errors.append(
            ".github/workflows/tb_ocaml_ci.yml: could not find pinned `oxcaml-compiler.<version>`."
        )
    if not formatter_pin:
        errors.append(
            ".github/workflows/tb_ocaml_ci.yml: could not find pinned `ocamlformat.<version>`."
        )

    # Check that docs stay synchronized with the CI pins.
    for rel_path in DOC_FILES:
        path = root / rel_path
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        if compiler_pin:
            found_compilers = re.findall(r"oxcaml-compiler\.[A-Za-z0-9._+-]+", text)
            for seen in sorted(set(found_compilers)):
                if seen != compiler_pin:
                    errors.append(
                        f"{rel_path}: references `{seen}`, but .github/workflows/tb_ocaml_ci.yml "
                        f"pins `{compiler_pin}`. Fix: update {rel_path} to `{compiler_pin}`."
                    )
            if rel_path in ("README.md", "CONTRIBUTING.md") and not found_compilers:
                errors.append(
                    f"{rel_path}: does not mention pinned compiler `{compiler_pin}` from "
                    ".github/workflows/tb_ocaml_ci.yml."
                )
        if formatter_pin:
            found_formatters = re.findall(r"ocamlformat\.[A-Za-z0-9._+-]+", text)
            for seen in sorted(set(found_formatters)):
                if seen != formatter_pin:
                    errors.append(
                        f"{rel_path}: references `{seen}`, but .github/workflows/tb_ocaml_ci.yml "
                        f"pins `{formatter_pin}`. Fix: update {rel_path} to `{formatter_pin}`."
                    )
            if rel_path in ("README.md", "CONTRIBUTING.md") and not found_formatters:
                errors.append(
                    f"{rel_path}: does not mention pinned formatter `{formatter_pin}` from "
                    ".github/workflows/tb_ocaml_ci.yml."
                )

    # Check that OxCaml docs/CI do not instruct `opam install . --deps-only ... --with-doc`,
    # since odoc does not build on the OxCaml overlay (see commit ffe200f).
    cov_path = root / ".github/workflows/tb_ocaml_coverage.yml"
    docs_built_on_upstream = cov_path.is_file() and "dune build @doc" in cov_path.read_text(
        encoding="utf-8"
    )
    if docs_built_on_upstream:
        with_doc_re = re.compile(r"opam\s+install\s+\.[^\n]*--with-doc\b")
        for rel_path in (".github/workflows/tb_ocaml_ci.yml",) + DOC_FILES:
            path = root / rel_path
            if not path.is_file():
                continue
            for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                if with_doc_re.search(line):
                    errors.append(
                        f"{rel_path}:{lineno}: recommends `{line.strip()}`, which fails on the "
                        "OxCaml opam overlay because `odoc` does not build there. Fix: document "
                        "`opam install odoc` on an upstream OCaml 5.2 switch (matching "
                        ".github/workflows/tb_ocaml_coverage.yml)."
                    )

    # Check that CI workflows invoke OCaml tools via `opam exec --`.
    for rel_path in WORKFLOW_FILES:
        errors.extend(check_workflow_opam_exec(root, rel_path))

    # Check dune-project vs generated tigerbeetle_ocaml.opam manifest fields.
    errors.extend(check_opam_and_dune_project(root))

    # Check that docs do not describe Base/Core/Async as the core stack while ocam/src is Stdlib-only.
    errors.extend(check_doc_core_stack(root))

    if errors:
        print("Toolchain & doc sync check FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(
        f"check_toolchain_sync: OK (compiler={compiler_pin}, formatter={formatter_pin}, "
        "CI opam-exec, docs, and opam manifest synchronized)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

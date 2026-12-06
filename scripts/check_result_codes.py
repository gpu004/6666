#!/usr/bin/env python3
"""Verify OCaml Result_code mappings and transience against pinned tigerbeetle.zig."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

CREATED_CODE = 0xFFFF_FFFF

# Upstream codes intentionally unrepresented in OCaml (documented in result_code.mli).
ACCOUNT_EXCLUDED_UPSTREAM = {
    "deprecated_ok",
    "reserved_field",
    "reserved_flag",
}
TRANSFER_EXCLUDED_UPSTREAM = {
    "deprecated_ok",
    "reserved_flag",
    "deprecated_18",
    "imported_event_timestamp_must_postdate_debit_account",
    "imported_event_timestamp_must_postdate_credit_account",
}


def extract_brace_block(text: str, header_pattern: str, label: str) -> str:
    match = re.search(header_pattern, text)
    if not match:
        raise ValueError(f"could not locate {label}")
    brace_start = text.find("{", match.start())
    if brace_start < 0:
        raise ValueError(f"could not locate opening brace for {label}")
    depth = 0
    for idx in range(brace_start, len(text)):
        ch = text[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[brace_start + 1 : idx]
    raise ValueError(f"unterminated brace block for {label}")


def parse_zig_enum(zig_text: str, enum_name: str) -> dict[str, int]:
    block = extract_brace_block(
        zig_text, rf"pub const {re.escape(enum_name)}\s*=\s*enum\(u32\)\s*\{{", enum_name
    )
    # Stop before methods or comptime blocks inside the enum.
    body = re.split(r"\b(?:pub\s+fn|fn|comptime)\b", block, maxsplit=1)[0]
    entries: dict[str, int] = {}
    for line in body.splitlines():
        line = line.split("//", 1)[0].strip()
        if not line:
            continue
        m = re.match(r"^([a-z0-9_]+)\s*=\s*(.+?)\s*,?$", line)
        if not m:
            continue
        name, raw_val = m.group(1), m.group(2).strip()
        if raw_val == "std.math.maxInt(u32)":
            entries[name] = CREATED_CODE
        elif raw_val.isdigit():
            entries[name] = int(raw_val)
        else:
            raise ValueError(f"unexpected enum value in {enum_name}.{name}: {raw_val!r}")
    if not entries:
        raise ValueError(f"parsed zero variants from {enum_name}")
    return entries


def parse_zig_transient(zig_text: str) -> tuple[set[str], set[str]]:
    enum_block = extract_brace_block(
        zig_text, r"pub const CreateTransferStatus\s*=\s*enum\(u32\)\s*\{", "CreateTransferStatus"
    )
    fn_block = extract_brace_block(
        enum_block, r"pub fn transient\([^)]*\)\s*bool\s*\{", "CreateTransferStatus.transient"
    )
    switch_block = extract_brace_block(fn_block, r"switch\s*\([^)]*\)\s*\{", "transient switch")
    transient_true: set[str] = set()
    transient_false: set[str] = set()
    for arm in re.finditer(r"((?:\.[a-z0-9_]+\s*,?\s*)+)=>\s*(true|false|unreachable)\s*,", switch_block):
        variants = re.findall(r"\.([a-z0-9_]+)", arm.group(1))
        outcome = arm.group(2)
        if outcome == "true":
            transient_true.update(variants)
        elif outcome == "false":
            transient_false.update(variants)
    return transient_true, transient_false


def parse_ocaml_variant_type(types_text: str, type_name: str) -> list[str]:
    m = re.search(rf"type {re.escape(type_name)}\s*=\s*\n((?:\s*\|\s*[A-Z][A-Za-z0-9_]*\s*\n)+)", types_text)
    if not m:
        raise ValueError(f"could not locate type {type_name} in ocam/src/types.ml")
    return re.findall(r"\|\s*([A-Z][A-Za-z0-9_]*)", m.group(1))


def parse_ocaml_code_token(token: str) -> int:
    token = token.strip()
    if token == "created_code":
        return CREATED_CODE
    return int(token.replace("_", ""), 0)


def parse_ocaml_mappings(rc_text: str, prefix: str) -> dict[str, list[int]]:
    """Parse either exhaustive `*_encoding = function` or list-based `*_mappings`."""
    mapping: dict[str, list[int]] = {}
    fn_match = re.search(rf"let {prefix}_encoding\s*=\s*function\s*\n(.*?)\n;;", rc_text, re.S)
    if fn_match:
        body = fn_match.group(1)
        for m in re.finditer(
            r"\|\s*([A-Z][A-Za-z0-9_]*)\s*->\s*(Exact|Coarse)\s+(\[[^\]]+\]|[A-Za-z0-9_]+)",
            body,
        ):
            status, kind, raw = m.group(1), m.group(2), m.group(3)
            if kind == "Exact":
                codes = [parse_ocaml_code_token(raw)]
            else:
                codes = [parse_ocaml_code_token(t) for t in re.findall(r"[A-Za-z0-9_]+", raw)]
            mapping[status] = codes
        return mapping

    list_match = re.search(rf"let {prefix}_mappings\b.*?=\s*\[(.*?)\]\s*\n;;", rc_text, re.S)
    if list_match:
        body = list_match.group(1)
        for m in re.finditer(
            r"(Exact|Coarse)\s*\(\s*([A-Z][A-Za-z0-9_]*)\s*,\s*(\[[^\]]+\]|[A-Za-z0-9_]+)\s*\)",
            body,
        ):
            kind, status, raw = m.group(1), m.group(2), m.group(3)
            if kind == "Exact":
                codes = [parse_ocaml_code_token(raw)]
            else:
                codes = [parse_ocaml_code_token(t) for t in re.findall(r"[A-Za-z0-9_]+", raw)]
            mapping[status] = codes
        return mapping

    raise ValueError(f"could not locate {prefix}_encoding or {prefix}_mappings in ocam/src/result_code.ml")


def parse_ocaml_status_list(rc_text: str, name: str) -> list[str] | None:
    m = re.search(rf"let {re.escape(name)}\b[^=]*=\s*\[(.*?)\]\s*\n;;", rc_text, re.S)
    if not m:
        return None
    return re.findall(r"\b([A-Z][A-Za-z0-9_]*)\b", m.group(1))


def parse_ocaml_transient(rc_text: str) -> tuple[set[str], set[str], bool]:
    m = re.search(r"let transfer_status_transient\s*=\s*function\s*\n(.*?)\n;;", rc_text, re.S)
    if not m:
        raise ValueError("could not locate transfer_status_transient in ocam/src/result_code.ml")
    body = m.group(1)
    has_wildcard = bool(re.search(r"\|\s*_\s*->", body))
    true_set: set[str] = set()
    false_set: set[str] = set()
    for arm in re.finditer(r"((?:\|\s*[A-Z_][A-Za-z0-9_]*\s*)+)->\s*(true|false)", body):
        names = [n for n in re.findall(r"\|\s*([A-Z_][A-Za-z0-9_]*)", arm.group(1)) if n != "_"]
        if arm.group(2) == "true":
            true_set.update(names)
        else:
            false_set.update(names)
    return true_set, false_set, has_wildcard


def check_enum_parity(
    label: str,
    zig_enum: dict[str, int],
    excluded: set[str],
    ocaml_variants: list[str],
    ocaml_mappings: dict[str, list[int]],
    ocaml_status_list: list[str] | None,
) -> list[str]:
    errors: list[str] = []
    code_to_zig = {code: name for name, code in zig_enum.items()}

    # 1. Every Types variant is mapped and listed.
    missing_variants = [v for v in ocaml_variants if v not in ocaml_mappings]
    if missing_variants:
        errors.append(
            f"{label}: Types variants missing from ocam/src/result_code.ml: {', '.join(missing_variants)}. "
            "Fix: add them to the exhaustive encoding function in ocam/src/result_code.ml."
        )
    if ocaml_status_list is not None:
        missing_in_list = [v for v in ocaml_variants if v not in ocaml_status_list]
        if missing_in_list:
            errors.append(
                f"{label}: Types variants missing from {label}_statuses in ocam/src/result_code.ml: "
                f"{', '.join(missing_in_list)}."
            )
        if len(ocaml_status_list) != len(set(ocaml_status_list)):
            errors.append(f"{label}: duplicate entries in {label}_statuses in ocam/src/result_code.ml.")

    # 2. Every mapped code exists upstream and is unique.
    seen_codes: dict[int, str] = {}
    for status, codes in ocaml_mappings.items():
        if not codes:
            errors.append(f"{label}: {status} maps to an empty code list in ocam/src/result_code.ml.")
        for code in codes:
            if code not in code_to_zig:
                errors.append(
                    f"{label}: {status} maps to unknown upstream code {code} not in ocam/src/tigerbeetle.zig."
                )
            elif code_to_zig[code] in excluded:
                errors.append(
                    f"{label}: {status} maps to excluded upstream code {code} ({code_to_zig[code]}). "
                    "Fix: update excluded list or mapping."
                )
            if code in seen_codes:
                errors.append(
                    f"{label}: upstream code {code} is mapped twice ({seen_codes[code]} and {status})."
                )
            seen_codes[code] = status

    # 3. Every non-excluded upstream code is covered.
    expected_codes = {code: name for name, code in zig_enum.items() if name not in excluded}
    missing_upstream = sorted(
        ((code, name) for code, name in expected_codes.items() if code not in seen_codes),
        key=lambda item: item[0],
    )
    if missing_upstream:
        formatted = ", ".join(f"{code} ({name})" for code, name in missing_upstream)
        errors.append(
            f"{label}: upstream ocam/src/tigerbeetle.zig codes missing from ocam/src/result_code.ml: "
            f"{formatted}. Fix: map each code in ocam/src/result_code.ml (or document it as excluded "
            "in ocam/src/result_code.mli and scripts/check_result_codes.py)."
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

    zig_path = root / "ocam/src/tigerbeetle.zig"
    types_path = root / "ocam/src/types.ml"
    rc_path = root / "ocam/src/result_code.ml"

    for path in (zig_path, types_path, rc_path):
        if not path.is_file():
            print(f"ERROR: required file not found: {path}", file=sys.stderr)
            return 1

    zig_text = zig_path.read_text(encoding="utf-8")
    types_text = types_path.read_text(encoding="utf-8")
    rc_text = rc_path.read_text(encoding="utf-8")

    errors: list[str] = []

    zig_account = parse_zig_enum(zig_text, "CreateAccountStatus")
    zig_transfer = parse_zig_enum(zig_text, "CreateTransferStatus")
    zig_transient_true, zig_transient_false = parse_zig_transient(zig_text)

    ocaml_account_variants = parse_ocaml_variant_type(types_text, "create_account_status")
    ocaml_transfer_variants = parse_ocaml_variant_type(types_text, "create_transfer_status")

    ocaml_account_map = parse_ocaml_mappings(rc_text, "account")
    ocaml_transfer_map = parse_ocaml_mappings(rc_text, "transfer")

    account_list = parse_ocaml_status_list(rc_text, "account_statuses")
    transfer_list = parse_ocaml_status_list(rc_text, "transfer_statuses")

    errors.extend(
        check_enum_parity(
            "account",
            zig_account,
            ACCOUNT_EXCLUDED_UPSTREAM,
            ocaml_account_variants,
            ocaml_account_map,
            account_list,
        )
    )
    errors.extend(
        check_enum_parity(
            "transfer",
            zig_transfer,
            TRANSFER_EXCLUDED_UPSTREAM,
            ocaml_transfer_variants,
            ocaml_transfer_map,
            transfer_list,
        )
    )

    # Check transfer_status_transient exhaustiveness and parity with tigerbeetle.zig.
    ocaml_true, ocaml_false, has_wildcard = parse_ocaml_transient(rc_text)
    if has_wildcard:
        errors.append(
            "transfer_status_transient in ocam/src/result_code.ml uses a wildcard `| _ ->` branch. "
            "Fix: match every Types.create_transfer_status constructor explicitly so new statuses "
            "cannot silently default to non-transient."
        )

    code_to_zig_transfer = {code: name for name, code in zig_transfer.items()}
    for status, codes in ocaml_transfer_map.items():
        zig_names = [code_to_zig_transfer[c] for c in codes if c in code_to_zig_transfer]
        if status == "Transfer_created":
            expected_transient = False
        else:
            flags = set()
            for name in zig_names:
                if name in zig_transient_true:
                    flags.add(True)
                elif name in zig_transient_false:
                    flags.add(False)
            if len(flags) > 1:
                errors.append(
                    f"transfer: coarse status {status} mixes transient and non-transient upstream codes "
                    f"({', '.join(zig_names)})."
                )
                continue
            if not flags:
                continue
            expected_transient = next(iter(flags))

        actual_transient = status in ocaml_true
        if not has_wildcard and status not in ocaml_true and status not in ocaml_false:
            errors.append(
                f"transfer_status_transient is missing explicit branch for {status} in ocam/src/result_code.ml."
            )
        elif actual_transient != expected_transient:
            errors.append(
                f"transfer_status_transient disagrees with ocam/src/tigerbeetle.zig for {status}: "
                f"OCaml has {actual_transient}, upstream has {expected_transient} ({', '.join(zig_names)}). "
                "Fix: update transfer_status_transient in ocam/src/result_code.ml."
            )

    if errors:
        print("Result_code parity check FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(
        f"check_result_codes: OK ({len(ocaml_account_map)} account statuses, "
        f"{len(ocaml_transfer_map)} transfer statuses matched against ocam/src/tigerbeetle.zig)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

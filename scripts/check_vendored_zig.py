#!/usr/bin/env python3
"""Verify vendored Zig sources under ocam/src match path/to/tigerbeetle/src byte-for-byte."""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

# Vendored Zig files under ocam/src/ (relative POSIX paths) explicitly allowed to
# have no counterpart under path/to/tigerbeetle/src/, mapped to the reason.
ALLOWED_MISSING_UPSTREAM: dict[str, str] = {}

# Vendored Zig files under ocam/src/ (relative POSIX paths) explicitly allowed to
# differ from path/to/tigerbeetle/src/, mapped to the reason.
ALLOWED_DRIFT: dict[str, str] = {}


def check_vendored_zig(root: Path) -> tuple[list[str], int, int]:
    """Compare every vendored ocam/src/**/*.zig against path/to/tigerbeetle/src/."""
    vendored_src = root / "ocam/src"
    upstream_src = root / "path/to/tigerbeetle/src"

    if not vendored_src.is_dir():
        return [f"Required directory not found: {vendored_src}."], 0, 0
    if not upstream_src.is_dir():
        return [
            f"Pinned TigerBeetle submodule source directory not found: {upstream_src}. "
            "Fix: initialize the submodule with `git submodule update --init --recursive`."
        ], 0, 0

    vendored_files = sorted(
        p for p in vendored_src.rglob("*.zig") if p.is_symlink() or not p.is_dir()
    )
    if not vendored_files:
        return [f"No vendored .zig files found under {vendored_src}."], 0, 0

    errors: list[str] = []
    matched = 0
    used_missing_allow: set[str] = set()
    used_drift_allow: set[str] = set()

    for vendored_path in vendored_files:
        rel = vendored_path.relative_to(vendored_src).as_posix()
        if vendored_path.is_symlink() or not vendored_path.is_file():
            errors.append(
                f"ocam/src/{rel}: unexpected symlink or non-regular file where a vendored Zig file is expected."
            )
            continue

        upstream_path = upstream_src / rel
        if upstream_path.is_symlink() or not upstream_path.is_file():
            reason = ALLOWED_MISSING_UPSTREAM.get(rel, "").strip()
            if rel in ALLOWED_MISSING_UPSTREAM:
                used_missing_allow.add(rel)
                if not reason:
                    errors.append(
                        f"ocam/src/{rel}: allowlisted in ALLOWED_MISSING_UPSTREAM without a reason."
                    )
            else:
                errors.append(
                    f"ocam/src/{rel}: no matching upstream file at path/to/tigerbeetle/src/{rel}. "
                    "Fix: remove the unmapped Zig file or list it with a reason in "
                    "ALLOWED_MISSING_UPSTREAM in scripts/check_vendored_zig.py."
                )
            continue

        vendored_bytes = vendored_path.read_bytes()
        upstream_bytes = upstream_path.read_bytes()
        if vendored_bytes != upstream_bytes:
            reason = ALLOWED_DRIFT.get(rel, "").strip()
            if rel in ALLOWED_DRIFT:
                used_drift_allow.add(rel)
                if not reason:
                    errors.append(
                        f"ocam/src/{rel}: allowlisted in ALLOWED_DRIFT without a reason."
                    )
            else:
                v_hash = hashlib.sha256(vendored_bytes).hexdigest()[:12]
                u_hash = hashlib.sha256(upstream_bytes).hexdigest()[:12]
                errors.append(
                    f"ocam/src/{rel}: bytes differ from path/to/tigerbeetle/src/{rel} "
                    f"(vendored sha256={v_hash}, upstream sha256={u_hash}). "
                    "Fix: restore from path/to/tigerbeetle/src/ so copied Zig sources remain "
                    "unchanged from the pinned TigerBeetle submodule."
                )
            continue

        matched += 1

    for rel in sorted(set(ALLOWED_MISSING_UPSTREAM) - used_missing_allow):
        errors.append(
            f"ALLOWED_MISSING_UPSTREAM contains stale entry `ocam/src/{rel}` "
            "(file is absent or now has an upstream counterpart). Fix: remove it from the allowlist."
        )
    for rel in sorted(set(ALLOWED_DRIFT) - used_drift_allow):
        errors.append(
            f"ALLOWED_DRIFT contains stale entry `ocam/src/{rel}` "
            "(file is absent, unmapped, or now matches upstream). Fix: remove it from the allowlist."
        )

    allowlisted = len(used_missing_allow) + len(used_drift_allow)
    return errors, matched, allowlisted


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory to check.",
    )
    args = parser.parse_args()

    errors, matched, allowlisted = check_vendored_zig(args.root)
    if errors:
        print("Vendored Zig parity check FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    suffix = f", {allowlisted} allowlisted" if allowlisted else ""
    print(
        f"check_vendored_zig: OK ({matched} vendored Zig files under ocam/src "
        f"match path/to/tigerbeetle/src byte-for-byte{suffix})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

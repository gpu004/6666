# Agent instructions

These instructions apply to the whole repository.

## Project

- Read `README.md` first for the current layout, OxCaml toolchain,
  dependencies, and Stdlib-only core boundary.
- Treat the pinned TigerBeetle submodule as the upstream behavior reference.
  Do not edit or advance it unless explicitly requested.
- Use the documented OxCaml toolchain (pinned OxCaml compiler and
  `ocamlformat` with `profile=janestreet`). Keep `ocam/src/` Stdlib-only,
  deterministic, and independent of Async (which belongs at an integration
  boundary), and keep wire/storage representations explicit.
- Keep the README and plan synchronized with material workflow or design
  changes.

## Version control

- Use `jj`, not Git, for version-control operations.
- Inspect `jj status` and `jj diff` before and after changes. Preserve unrelated
  working-copy changes.
- Do not commit, rebase, squash, abandon, move bookmarks, or push unless asked.
- Before committing or pushing, inspect `jj log` and `jj bookmark list`. Use the
  actual bookmark name; never assume `main` or `trunk`.
- After `jj commit`, `@` is normally the new working change and `@-` is the
  commit just created. Do not try to fix this with Git checkout commands.

### Commit and push workflow

When the user explicitly asks to commit and push:

1. Inspect `jj status`, `jj diff`, `jj log`, and `jj bookmark list`.
2. Each commit should represent one coherent change; use explicit paths and
   never include generated artifacts.
3. Move the actual bookmark to `@-`: `jj bookmark move <bookmark> --to @-`.
4. Push it: `jj git push --remote origin --bookmark <bookmark>`.
5. Fetch and verify the remote bookmark matches the expected commit.

## Working style

- Inspect the README, manifests, code, tests, and real execution path before
  changing anything.
- Make the smallest coherent change. Avoid unrelated cleanup, speculative
  abstractions, and unsupported correctness or performance claims.
- Treat review-only requests as read-only until fixes are explicitly requested.
- Match requested artifacts exactly; executable code, fixtures, transcripts,
  benchmark data, and prose are not interchangeable.
- Keep interfaces small, terminology consistent, invariants explicit, and side
  effects at the edges. Comment constraints and non-obvious reasoning only.

## Verification

- Run repository-native formatting, build, tests, and static checks in
  proportion to the change. Derive commands from current docs and manifests.
- Run `python3 scripts/check_result_codes.py` when changing status types or
  `Result_code` mappings (also enforced in CI).
- Run `python3 scripts/check_toolchain_sync.py` when changing CI workflows,
  `dune-project`, opam manifests, or toolchain docs (also enforced in CI).
- Run `python3 scripts/check_core_boundary.py` to verify `ocam/src/` stays
  Stdlib-only/deterministic and `path/to/tigerbeetle` remains pinned (also
  enforced in CI).
- Run `python3 scripts/check_vendored_zig.py` to verify vendored Zig sources
  under `ocam/src/` match `path/to/tigerbeetle/src/` (also enforced in CI).
- Compare compatibility work against the pinned TigerBeetle revision.
- Report exact checks run and any remaining blockers. Do not claim completion
  from static inspection when the real execution path can be tested.

## Skills

- Agent skills live in `.agents/skills/`; see its README for sources.
  `/create-verification-skill` and `/maintain-verification-skill` run on
  request only.

<!-- polylane:start -->
## Investigating production with Polylane

[Polylane](https://polylane.com/?ref=github.onboarding-pr) is an AI production engineer: it watches deploys, telemetry, incidents, and the infrastructure this repository ships to, investigates problems as they happen, and proposes fixes as pull requests. It is connected to this repository and available to coding agents through the [Polylane MCP server](https://mcp.polylane.com/mcp).

- When a question involves production behaviour (an error, a spike, a deploy, a missing signal), query Polylane through its MCP tools before reasoning from the code alone.
- When debugging a failure, start from the incident or issue Polylane recorded: it carries the evidence an investigation already gathered.
- Polylane reviews pull requests in this repository against the live infrastructure. Read its review comment before merging changes that touch production paths.
<!-- polylane:end -->

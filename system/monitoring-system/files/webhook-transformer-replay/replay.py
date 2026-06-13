#!/usr/bin/env python3
"""Replay Alertmanager webhook fixtures through the ntfy Jsonnet transformer.

This reproduces, offline, what the in-cluster `webhook-transformer` sidecar
(ghcr.io/khuedoan/webhook-transformer, see ../../values.yaml) does at runtime:
it takes the JSON body of an Alertmanager webhook, exposes it to Jsonnet as the
bare identifier `body`, exposes the container environment as `env`, evaluates
../webhook-transformer/alertmanager-to-ntfy.jsonnet, and POSTs the resulting
object to ntfy. This tool stops at "produce the object" so you can eyeball the
payload without waiting for a real alert to fire.

The transformer config is a plain Jsonnet object that references `body` and
`env` directly (not std.extVar / not a top-level function), so the only way it
can resolve those names is for the caller to bind them first. We therefore
prepend `local body = ...;` and `local env = ...;` to the config text and
evaluate the combined snippet -- byte-for-byte the same evaluation the sidecar
performs.

Jsonnet engine: this script does NOT reimplement Jsonnet. It shells out to a
real engine so the output cannot drift from production. It uses, in order:
  1. --jsonnet-bin / $JSONNET_BIN (an explicit CLI binary),
  2. the `_jsonnet` Python binding if importable,
  3. a `jsonnet` / `go-jsonnet` / `jrsonnet` binary found on $PATH.
`go-jsonnet` is included in the repo's Nix devshell, so `nix develop` provides a
working `jsonnet`. Otherwise: `brew install jsonnet` or `pip install jsonnet`.

Examples:
  ./replay.py                          # replay every fixture in ./fixtures
  ./replay.py fixtures/resolved.json   # replay one fixture
  ./replay.py -t home-alerts fixtures/critical-firing.json
  ./replay.py --show-snippet fixtures/watchdog.json
  ./replay.py --check-fixtures         # validate fixtures, no engine needed
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_TRANSFORMER = HERE.parent / "webhook-transformer" / "alertmanager-to-ntfy.jsonnet"
DEFAULT_FIXTURES_DIR = HERE / "fixtures"
DEFAULT_TOPIC = "alerts"
CLI_CANDIDATES = ("jsonnet", "go-jsonnet", "jrsonnet")

# Fields the transformer reads off the webhook body (it only looks at alerts[0]).
# Kept here so --check-fixtures can flag a bad fixture with a clear message
# instead of a raw Jsonnet stack trace.
REQUIRED_PATHS = (
    ("status",),
    ("alerts", 0, "labels", "alertname"),
    ("alerts", 0, "labels", "severity"),
    ("alerts", 0, "annotations", "description"),
)


class ReplayError(Exception):
    """A user-facing error (bad input, missing engine, evaluation failure)."""


# --------------------------------------------------------------------------- #
# Jsonnet engines
# --------------------------------------------------------------------------- #
def _make_cli_evaluator(binary: str):
    def evaluate(snippet: str, name: str) -> str:
        # Pass via a temp file rather than `-e` to avoid ARG_MAX / quoting
        # issues with large payloads.
        with tempfile.NamedTemporaryFile(
            "w", suffix=".jsonnet", prefix="replay-", delete=False
        ) as fh:
            fh.write(snippet)
            tmp = fh.name
        try:
            proc = subprocess.run(
                [binary, tmp],
                capture_output=True,
                text=True,
            )
        finally:
            os.unlink(tmp)
        if proc.returncode != 0:
            raise ReplayError(
                f"jsonnet engine failed for {name}:\n{proc.stderr.strip()}"
            )
        return proc.stdout

    return evaluate


def _make_pyjsonnet_evaluator(mod):
    def evaluate(snippet: str, name: str) -> str:
        try:
            return mod.evaluate_snippet(name, snippet)
        except RuntimeError as exc:  # _jsonnet raises RuntimeError on eval errors
            raise ReplayError(f"jsonnet engine failed for {name}:\n{exc}") from exc

    return evaluate


def resolve_engine(explicit_bin: str | None):
    """Return (evaluate_fn, description). Raise ReplayError if none available."""
    chosen = explicit_bin or os.environ.get("JSONNET_BIN")
    if chosen:
        path = shutil.which(chosen) or (chosen if Path(chosen).exists() else None)
        if not path:
            raise ReplayError(f"requested jsonnet binary not found: {chosen}")
        return _make_cli_evaluator(path), f"cli:{path}"

    try:
        import _jsonnet  # type: ignore
    except ImportError:
        pass
    else:
        return _make_pyjsonnet_evaluator(_jsonnet), "python:_jsonnet"

    for candidate in CLI_CANDIDATES:
        path = shutil.which(candidate)
        if path:
            return _make_cli_evaluator(path), f"cli:{path}"

    raise ReplayError(
        "no Jsonnet engine found. Use one of:\n"
        "  - nix develop            (provides go-jsonnet's `jsonnet`)\n"
        "  - brew install jsonnet\n"
        "  - pip install jsonnet    (provides the `_jsonnet` Python binding)\n"
        "or point at a binary with --jsonnet-bin / $JSONNET_BIN."
    )


# --------------------------------------------------------------------------- #
# Fixture handling
# --------------------------------------------------------------------------- #
def load_body(path: Path) -> dict:
    try:
        raw = path.read_text()
    except OSError as exc:
        raise ReplayError(f"cannot read fixture {path}: {exc}") from exc
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ReplayError(f"fixture {path} is not valid JSON: {exc}") from exc


def validate_body(body: object) -> list[str]:
    """Return a list of human-readable problems (empty == OK)."""
    problems: list[str] = []
    for path in REQUIRED_PATHS:
        cur: object = body
        for key in path:
            if isinstance(key, int):
                if not isinstance(cur, list) or len(cur) <= key:
                    cur = None
                    break
                cur = cur[key]
            else:
                if not isinstance(cur, dict) or key not in cur:
                    cur = None
                    break
                cur = cur[key]
        if cur is None:
            dotted = ".".join(str(k) for k in path)
            problems.append(f"missing required field: body.{dotted}")
    return problems


def build_snippet(transformer_text: str, body: dict, env: dict) -> str:
    # JSON is a strict subset of Jsonnet, so json.dumps produces valid Jsonnet
    # literals for the `local` bindings.
    return (
        f"local body = {json.dumps(body)};\n"
        f"local env = {json.dumps(env)};\n"
        f"{transformer_text}"
    )


def resolve_fixtures(positional: list[str], fixtures_dir: Path) -> list[Path]:
    if positional:
        return [Path(p) for p in positional]
    found = sorted(fixtures_dir.glob("*.json"))
    if not found:
        raise ReplayError(f"no *.json fixtures found in {fixtures_dir}")
    return found


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def parse_env_overrides(pairs: list[str], topic: str | None) -> dict:
    env = {"NTFY_TOPIC": topic or DEFAULT_TOPIC}
    for item in pairs:
        if "=" not in item:
            raise ReplayError(f"--env expects KEY=VALUE, got: {item}")
        key, value = item.split("=", 1)
        env[key] = value
    return env


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "fixtures",
        nargs="*",
        help="fixture JSON file(s); defaults to every *.json in the fixtures dir",
    )
    parser.add_argument(
        "-t",
        "--topic",
        help=f"value for env.NTFY_TOPIC (default: {DEFAULT_TOPIC})",
    )
    parser.add_argument(
        "-e",
        "--env",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="extra env entry exposed to Jsonnet as `env` (repeatable)",
    )
    parser.add_argument(
        "--transformer",
        type=Path,
        default=DEFAULT_TRANSFORMER,
        help="path to the Jsonnet transformer (default: the in-repo one)",
    )
    parser.add_argument(
        "--fixtures-dir",
        type=Path,
        default=DEFAULT_FIXTURES_DIR,
        help="directory scanned when no fixtures are given",
    )
    parser.add_argument(
        "--jsonnet-bin",
        help="explicit Jsonnet binary (overrides $JSONNET_BIN and auto-detect)",
    )
    parser.add_argument(
        "--show-snippet",
        action="store_true",
        help="print the assembled Jsonnet (body+env preamble + transformer)",
    )
    parser.add_argument(
        "--check-fixtures",
        action="store_true",
        help="only validate fixtures against required fields (no engine needed)",
    )
    return parser


def cmd_check(fixtures: list[Path]) -> int:
    failures = 0
    for path in fixtures:
        try:
            body = load_body(path)
        except ReplayError as exc:
            print(f"FAIL {path.name}: {exc}", file=sys.stderr)
            failures += 1
            continue
        problems = validate_body(body)
        if problems:
            failures += 1
            print(f"FAIL {path.name}:", file=sys.stderr)
            for problem in problems:
                print(f"  - {problem}", file=sys.stderr)
        else:
            print(f"OK   {path.name}")
    return 1 if failures else 0


def cmd_replay(args: argparse.Namespace, fixtures: list[Path], env: dict) -> int:
    try:
        transformer_text = args.transformer.read_text()
    except OSError as exc:
        raise ReplayError(f"cannot read transformer {args.transformer}: {exc}") from exc

    print(f"# env: {json.dumps(env)}", file=sys.stderr)

    # Resolve the engine up front so we fail fast -- except under --show-snippet,
    # where printing the assembled snippet is useful even with no engine present
    # (e.g. before you've run `nix develop`).
    evaluate = None
    engine_err: ReplayError | None = None
    try:
        evaluate, engine_desc = resolve_engine(args.jsonnet_bin)
        print(f"# engine: {engine_desc}", file=sys.stderr)
    except ReplayError as exc:
        if not args.show_snippet:
            raise
        engine_err = exc

    failures = 0
    for path in fixtures:
        print(f"\n==> {path.name}")
        try:
            body = load_body(path)
            problems = validate_body(body)
            if problems:
                raise ReplayError("; ".join(problems))
            snippet = build_snippet(transformer_text, body, env)
            if args.show_snippet:
                print("--- snippet ---")
                print(snippet)
                print("--- output ---")
            if evaluate is None:
                continue
            output = evaluate(snippet, path.name)
            # Normalize formatting (engines may differ in spacing/key order).
            payload = json.loads(output)
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        except ReplayError as exc:
            failures += 1
            print(f"ERROR: {exc}", file=sys.stderr)

    if engine_err is not None:
        print(f"\nnote: snippet shown but not evaluated -- {engine_err}", file=sys.stderr)
        return 1
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        fixtures = resolve_fixtures(args.fixtures, args.fixtures_dir)
        if args.check_fixtures:
            return cmd_check(fixtures)
        env = parse_env_overrides(args.env, args.topic)
        return cmd_replay(args, fixtures, env)
    except ReplayError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

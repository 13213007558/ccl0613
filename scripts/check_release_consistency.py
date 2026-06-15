# Check that release/version knowledge is consistent across the project.
#
# This tool statically reads project files only -- it never imports the package,
# never runs Git, and never builds anything (no extension compilation). It cross-checks:
#
#   * the declared release version (top heading of CHANGELOG.md) against the
#     release/compare links embedded in that same changelog entry;
#   * the `requires-python` floor against the Python versions exercised in CI;
#   * the `Programming Language :: Python` classifiers against the stable Python
#     versions exercised in CI (prerelease versions such as "3.15-dev" are expected
#     to have no classifier and are reported as informational, not as problems);
#   * internal CI coherence: the `quality` and `tests` job matrices, the Python
#     version pinned in release.yml, and the `PY_DEV` constant in duties.py;
#   * release-link coherence: the repository owner/name declared in pyproject.toml
#     and zensical.toml, and the GitHub links used in the latest changelog entry.
#
# Exit status is 0 when no error is found, 1 otherwise. Pass --strict to also fail
# on warnings.

from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

import yaml

# YORE: EOL 3.10: Replace block with line 2.
if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

ROOT = Path(__file__).resolve().parent.parent

# Files inspected by the checker, all relative to the project root.
PYPROJECT = "pyproject.toml"
CHANGELOG = "CHANGELOG.md"
ZENSICAL = "zensical.toml"
DUTIES = "duties.py"
CI_WORKFLOW = ".github/workflows/ci.yml"
RELEASE_WORKFLOW = ".github/workflows/release.yml"

# Check names, used to group findings in the report.
CHECK_LOAD = "files"
CHECK_VERSION = "version"
CHECK_FLOOR = "python-floor"
CHECK_CLASSIFIERS = "classifiers"
CHECK_CI = "ci-coherence"
CHECK_LINKS = "release-links"
CHECK_ORDER = (CHECK_LOAD, CHECK_VERSION, CHECK_FLOOR, CHECK_CLASSIFIERS, CHECK_CI, CHECK_LINKS)

_PY_RE = re.compile(r"^(\d+)\.(\d+)")
_STABLE_PY_RE = re.compile(r"^\d+\.\d+$")
_HEADING_RE = re.compile(r"^## \[(?P<ver>\d+\.\d+\.\d+)\]\((?P<url>[^)]+)\)")
_COMPARE_RE = re.compile(r"\[Compare with [^\]]+\]\([^)]*/compare/[^.]+\.\.\.(?P<to>[^)\s]+)\)")
_GH_URL_RE = re.compile(r"github\.com[:/](?P<owner>[^/]+)/(?P<repo>[^/#\s]+?)(?:\.git)?/?$")
_GH_LINK_RE = re.compile(
    r"github\.com/(?P<owner>[^/\s)]+)/(?P<repo>[^/\s)]+)/(?:releases/tag|compare|commit|issues|pull)/",
)
_PY_DEV_RE = re.compile(r'(?m)^PY_DEV\s*=\s*"(?P<value>\d+)"')


class Severity(Enum):
    """Severity level of a finding."""

    OK = "OK"
    WARN = "WARN"
    ERROR = "ERROR"


@dataclass
class Finding:
    """A single result produced by a check."""

    check: str
    severity: Severity
    message: str


@dataclass
class Context:
    """Parsed contents of every file the checker inspects."""

    root: Path
    pyproject: dict[str, Any] = field(default_factory=dict)
    changelog: str = ""
    zensical: dict[str, Any] = field(default_factory=dict)
    duties: str = ""
    ci: dict[str, Any] = field(default_factory=dict)
    release: dict[str, Any] = field(default_factory=dict)
    load_errors: list[str] = field(default_factory=list)


def _python_key(value: str) -> tuple[int, int] | None:
    """Return the (major, minor) tuple for a Python version string, or None."""
    match = _PY_RE.match(value.strip())
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2))


def _is_prerelease(value: str) -> bool:
    """Return whether a Python version string denotes a prerelease (e.g. "3.15-dev")."""
    return _python_key(value) is not None and _STABLE_PY_RE.match(value.strip()) is None


def _fmt(key: tuple[int, int]) -> str:
    """Format a (major, minor) tuple as "major.minor"."""
    return f"{key[0]}.{key[1]}"


def _repo_from_url(url: str) -> tuple[str, str] | None:
    """Extract the (owner, repo) pair from a GitHub URL, or None."""
    match = _GH_URL_RE.search(url.strip())
    if match is None:
        return None
    return match.group("owner"), match.group("repo")


def _load_toml(root: Path, name: str, errors: list[str]) -> dict[str, Any]:
    """Load a TOML file, recording a message on failure."""
    try:
        with (root / name).open("rb") as file:
            return tomllib.load(file)
    except OSError as error:
        errors.append(f"Could not read {name}: {error}")
    except tomllib.TOMLDecodeError as error:
        errors.append(f"Could not parse {name}: {error}")
    return {}


def _load_yaml(root: Path, name: str, errors: list[str]) -> dict[str, Any]:
    """Load a YAML file, recording a message on failure."""
    try:
        data = yaml.safe_load((root / name).read_text(encoding="utf-8"))
    except OSError as error:
        errors.append(f"Could not read {name}: {error}")
        return {}
    except yaml.YAMLError as error:
        errors.append(f"Could not parse {name}: {error}")
        return {}
    return data if isinstance(data, dict) else {}


def _load_text(root: Path, name: str, errors: list[str]) -> str:
    """Load a text file, recording a message on failure."""
    try:
        return (root / name).read_text(encoding="utf-8")
    except OSError as error:
        errors.append(f"Could not read {name}: {error}")
        return ""


def load_context(root: Path) -> Context:
    """Read and parse every file the checker depends on."""
    errors: list[str] = []
    return Context(
        root=root,
        pyproject=_load_toml(root, PYPROJECT, errors),
        changelog=_load_text(root, CHANGELOG, errors),
        zensical=_load_toml(root, ZENSICAL, errors),
        duties=_load_text(root, DUTIES, errors),
        ci=_load_yaml(root, CI_WORKFLOW, errors),
        release=_load_yaml(root, RELEASE_WORKFLOW, errors),
        load_errors=errors,
    )


def _job_python_versions(job: dict[str, Any]) -> list[str]:
    """Collect the Python versions exercised by a CI job (base matrix plus includes)."""
    matrix = (job.get("strategy") or {}).get("matrix") or {}
    versions = [str(value) for value in (matrix.get("python-version") or [])]
    versions.extend(
        str(include["python-version"])
        for include in matrix.get("include") or []
        if isinstance(include, dict) and "python-version" in include
    )
    return versions


def _release_python_versions(workflow: dict[str, Any]) -> list[str]:
    """Collect the Python versions configured in setup-python steps of a workflow."""
    versions: list[str] = []
    for job in (workflow.get("jobs") or {}).values():
        for step in job.get("steps") or []:
            if str(step.get("uses", "")).startswith("actions/setup-python"):
                with_block = step.get("with") or {}
                if "python-version" in with_block:
                    versions.append(str(with_block["python-version"]))
    return versions


def _top_changelog_block(changelog: str) -> str:
    """Return the text of the most recent changelog entry (between the first two headings)."""
    headings = list(re.finditer(r"(?m)^## \[", changelog))
    if not headings:
        return ""
    start = headings[0].start()
    end = headings[1].start() if len(headings) > 1 else len(changelog)
    return changelog[start:end]


def check_version(ctx: Context, findings: list[Finding]) -> None:
    """Check the declared version against the links of the latest changelog entry."""
    block = _top_changelog_block(ctx.changelog)
    if not block:
        findings.append(Finding(CHECK_VERSION, Severity.WARN, f"No release heading found in {CHANGELOG}."))
        return

    heading = _HEADING_RE.match(block)
    if heading is None:
        findings.append(
            Finding(CHECK_VERSION, Severity.ERROR, "Latest changelog heading is not a linked semver heading."),
        )
        return

    version = heading.group("ver")
    url = heading.group("url")
    if f"/releases/tag/{version}" not in url:
        findings.append(
            Finding(
                CHECK_VERSION,
                Severity.ERROR,
                f"Changelog heading version {version} does not match its release link ({url}).",
            ),
        )

    compare = _COMPARE_RE.search(block)
    if compare is not None and compare.group("to") != version:
        findings.append(
            Finding(
                CHECK_VERSION,
                Severity.WARN,
                f"Compare link target {compare.group('to')} does not match heading version {version}.",
            ),
        )

    findings.append(Finding(CHECK_VERSION, Severity.OK, f"Declared release version is {version} (links agree)."))


def _ci_python_sets(ctx: Context, findings: list[Finding]) -> tuple[set[tuple[int, int]], set[tuple[int, int]]]:
    """Return the (stable, prerelease) sets of Python versions found across CI jobs."""
    jobs = ctx.ci.get("jobs") or {}
    raw: list[str] = []
    for name in ("quality", "tests"):
        if name in jobs:
            raw.extend(_job_python_versions(jobs[name]))
    if not raw:
        findings.append(Finding(CHECK_CI, Severity.WARN, f"No Python versions found in {CI_WORKFLOW}."))
    stable = {key for value in raw if not _is_prerelease(value) and (key := _python_key(value))}
    prerelease = {key for value in raw if _is_prerelease(value) and (key := _python_key(value))}
    return stable, prerelease


def check_python_floor(ctx: Context, findings: list[Finding], ci_stable: set[tuple[int, int]]) -> None:
    """Check that the requires-python floor is actually exercised in CI."""
    requires = str((ctx.pyproject.get("project") or {}).get("requires-python", ""))
    match = re.search(r">=\s*(\d+)\.(\d+)", requires)
    if match is None:
        findings.append(Finding(CHECK_FLOOR, Severity.WARN, f"Could not parse requires-python ({requires!r})."))
        return

    floor = (int(match.group(1)), int(match.group(2)))
    if not ci_stable:
        return
    below = sorted(v for v in ci_stable if v < floor)
    if below:
        findings.append(
            Finding(
                CHECK_FLOOR,
                Severity.ERROR,
                f"CI tests Python {', '.join(map(_fmt, below))} below requires-python floor {_fmt(floor)}.",
            ),
        )
    if floor not in ci_stable:
        findings.append(
            Finding(
                CHECK_FLOOR,
                Severity.ERROR,
                f"requires-python floor {_fmt(floor)} is not present in the CI test matrix.",
            ),
        )
    else:
        findings.append(Finding(CHECK_FLOOR, Severity.OK, f"requires-python floor {_fmt(floor)} is tested in CI."))


def check_classifiers(
    ctx: Context,
    findings: list[Finding],
    ci_stable: set[tuple[int, int]],
    ci_prerelease: set[tuple[int, int]],
) -> None:
    """Check Python classifiers against the stable Python versions exercised in CI."""
    classifiers = (ctx.pyproject.get("project") or {}).get("classifiers") or []
    declared = {
        key
        for classifier in classifiers
        if re.search(r"Python :: \d+\.\d+$", str(classifier)) and (key := _python_key(str(classifier).split("::")[-1]))
    }
    if not declared:
        findings.append(
            Finding(CHECK_CLASSIFIERS, Severity.WARN, "No 'Programming Language :: Python :: X.Y' classifiers found."),
        )
        return

    findings.extend(
        Finding(CHECK_CLASSIFIERS, Severity.WARN, f"Python {_fmt(version)} is tested in CI but has no classifier.")
        for version in sorted(ci_stable - declared)
    )
    findings.extend(
        Finding(CHECK_CLASSIFIERS, Severity.WARN, f"Classifier for Python {_fmt(version)} has no matching CI job.")
        for version in sorted(declared - ci_stable)
    )
    if ci_prerelease:
        listed = ", ".join(map(_fmt, sorted(ci_prerelease)))
        findings.append(
            Finding(
                CHECK_CLASSIFIERS,
                Severity.OK,
                f"Prerelease Python {listed} tested in CI; classifiers intentionally omitted.",
            ),
        )
    if declared == ci_stable:
        findings.append(
            Finding(
                CHECK_CLASSIFIERS,
                Severity.OK,
                f"Classifiers match CI stable matrix ({', '.join(map(_fmt, sorted(declared)))}).",
            ),
        )


def check_ci_coherence(
    ctx: Context,
    findings: list[Finding],
    ci_prerelease: set[tuple[int, int]],
) -> None:
    """Check that CI jobs, release.yml, and duties.py agree on Python versions."""
    jobs = ctx.ci.get("jobs") or {}
    quality = {key for value in _job_python_versions(jobs.get("quality") or {}) if (key := _python_key(value))}
    tests = {key for value in _job_python_versions(jobs.get("tests") or {}) if (key := _python_key(value))}
    if quality and tests and quality != tests:
        diff = sorted(quality ^ tests)
        findings.append(
            Finding(
                CHECK_CI,
                Severity.WARN,
                f"'quality' and 'tests' CI matrices differ on Python {', '.join(map(_fmt, diff))}.",
            ),
        )
    elif quality and tests:
        findings.append(
            Finding(CHECK_CI, Severity.OK, "'quality' and 'tests' CI matrices cover the same Python versions."),
        )

    for value in _release_python_versions(ctx.release):
        key = _python_key(value)
        if key is None:
            continue
        if tests and key not in tests:
            findings.append(
                Finding(
                    CHECK_CI,
                    Severity.WARN,
                    f"{RELEASE_WORKFLOW} uses Python {value}, which is not in the CI test matrix.",
                ),
            )
        else:
            findings.append(Finding(CHECK_CI, Severity.OK, f"{RELEASE_WORKFLOW} uses Python {value} (covered by CI)."))

    dev_match = _PY_DEV_RE.search(ctx.duties)
    if dev_match is not None:
        raw = dev_match.group("value")
        dev_key = (int(raw[0]), int(raw[1:]))
        if ci_prerelease and dev_key not in ci_prerelease:
            listed = ", ".join(map(_fmt, sorted(ci_prerelease))) or "none"
            findings.append(
                Finding(
                    CHECK_CI,
                    Severity.WARN,
                    f"{DUTIES} PY_DEV={raw} ({_fmt(dev_key)}) does not match CI prerelease versions ({listed}).",
                ),
            )
        elif ci_prerelease:
            findings.append(Finding(CHECK_CI, Severity.OK, f"{DUTIES} PY_DEV={raw} matches the CI prerelease version."))


def _canonical_repo(ctx: Context, findings: list[Finding]) -> tuple[str, str] | None:
    """Resolve the canonical (owner, repo), flagging disagreement between sources."""
    candidates: dict[str, tuple[str, str]] = {}

    repository = ((ctx.pyproject.get("project") or {}).get("urls") or {}).get("Repository", "")
    if repository and (parsed := _repo_from_url(str(repository))):
        candidates["pyproject Repository URL"] = parsed

    zproject = ctx.zensical.get("project") or {}
    if zproject.get("repo_url") and (parsed := _repo_from_url(str(zproject["repo_url"]))):
        candidates["zensical repo_url"] = parsed
    repo_name = str(zproject.get("repo_name", ""))
    if repo_name.count("/") == 1:
        owner, repo = repo_name.split("/")
        candidates["zensical repo_name"] = (owner, repo)

    if not candidates:
        findings.append(
            Finding(CHECK_LINKS, Severity.WARN, "Could not determine the repository owner/name from project files."),
        )
        return None

    unique = set(candidates.values())
    if len(unique) > 1:
        details = "; ".join(f"{source}={owner}/{repo}" for source, (owner, repo) in candidates.items())
        findings.append(
            Finding(CHECK_LINKS, Severity.ERROR, f"Repository owner/name disagree between sources: {details}."),
        )
        return None
    return next(iter(unique))


def check_release_links(ctx: Context, findings: list[Finding]) -> None:
    """Check that the changelog and project URLs point at the canonical repository."""
    canonical = _canonical_repo(ctx, findings)

    urls = (ctx.pyproject.get("project") or {}).get("urls") or {}
    changelog_url = str(urls.get("Changelog", ""))
    if not changelog_url.startswith("http"):
        findings.append(Finding(CHECK_LINKS, Severity.WARN, "pyproject [project.urls] has no usable 'Changelog' URL."))

    if canonical is None:
        return

    block = _top_changelog_block(ctx.changelog)
    mismatched = {
        (match.group("owner"), match.group("repo"))
        for match in _GH_LINK_RE.finditer(block)
        if (match.group("owner"), match.group("repo")) != canonical
    }
    if mismatched:
        listed = ", ".join(f"{owner}/{repo}" for owner, repo in sorted(mismatched))
        findings.append(
            Finding(
                CHECK_LINKS,
                Severity.ERROR,
                f"Latest changelog entry links to {listed}, expected {canonical[0]}/{canonical[1]}.",
            ),
        )
    else:
        findings.append(
            Finding(CHECK_LINKS, Severity.OK, f"Release links point at {canonical[0]}/{canonical[1]}."),
        )


def run_checks(ctx: Context) -> list[Finding]:
    """Run every check against a context and return the collected findings."""
    findings: list[Finding] = [Finding(CHECK_LOAD, Severity.ERROR, error) for error in ctx.load_errors]
    if not ctx.load_errors:
        findings.append(Finding(CHECK_LOAD, Severity.OK, "All inspected files were read successfully."))

    ci_stable, ci_prerelease = _ci_python_sets(ctx, findings)
    check_version(ctx, findings)
    check_python_floor(ctx, findings, ci_stable)
    check_classifiers(ctx, findings, ci_stable, ci_prerelease)
    check_ci_coherence(ctx, findings, ci_prerelease)
    check_release_links(ctx, findings)
    return findings


_COLORS = {Severity.OK: "\033[32m", Severity.WARN: "\033[33m", Severity.ERROR: "\033[31m"}
_SYMBOLS = {Severity.OK: "✓", Severity.WARN: "!", Severity.ERROR: "✗"}
_RESET = "\033[0m"


def _paint(text: str, severity: Severity, *, color: bool) -> str:
    """Wrap text in an ANSI color for the given severity when color is enabled."""
    if not color:
        return text
    return f"{_COLORS[severity]}{text}{_RESET}"


def report(findings: list[Finding], *, color: bool | None = None) -> tuple[int, int]:
    """Print findings grouped by check and return the (errors, warnings) counts."""
    if color is None:
        color = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None

    by_check: dict[str, list[Finding]] = {name: [] for name in CHECK_ORDER}
    for finding in findings:
        by_check.setdefault(finding.check, []).append(finding)

    for name in CHECK_ORDER:
        group = by_check.get(name) or []
        print(f"\n[{name}]")
        if not group:
            print(f"  {_paint('✓ no checks ran', Severity.OK, color=color)}")
            continue
        for finding in group:
            symbol = _SYMBOLS[finding.severity]
            print(f"  {_paint(f'{symbol} {finding.message}', finding.severity, color=color)}")

    errors = sum(1 for finding in findings if finding.severity is Severity.ERROR)
    warnings = sum(1 for finding in findings if finding.severity is Severity.WARN)
    summary = f"\n{errors} error(s), {warnings} warning(s)."
    severity = Severity.ERROR if errors else Severity.WARN if warnings else Severity.OK
    print(_paint(summary, severity, color=color))
    return errors, warnings


def main(argv: list[str] | None = None) -> int:
    """Run the consistency checks and return a process exit code."""
    parser = argparse.ArgumentParser(description="Check release/version consistency across the project.")
    parser.add_argument("--root", type=Path, default=ROOT, help="Project root to inspect (default: repository root).")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as failures.")
    args = parser.parse_args(argv)

    findings = run_checks(load_context(args.root))
    errors, warnings = report(findings)
    if errors or (args.strict and warnings):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

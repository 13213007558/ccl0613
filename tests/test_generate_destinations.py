"""Tests for generation destination resolution."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from cli.core.input import InputManager
from cli.core.module.generation_destination import (
    GenerationDestination,
    build_remote_shell_path,
    build_scp_options,
    build_scp_remote_target,
    build_ssh_options,
    prompt_generation_destination,
    resolve_cli_destination,
    resolve_remote_home_directory,
    resolve_remote_upload_target,
    write_rendered_files_remote,
)


class _Result:
    """Minimal subprocess result stand-in shared across tests."""

    def __init__(self, returncode: int, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def test_resolve_cli_destination_uses_remote_defaults() -> None:
    """Remote generation should default the remote path to the template slug."""
    destination = resolve_cli_destination(
        output=None,
        remote="deploy",
        remote_path=None,
        slug="whoami",
    )

    assert destination is not None
    assert destination.is_remote is True
    assert destination.remote_host == "deploy"
    assert destination.remote_path == "~/whoami"


def test_resolve_cli_destination_rejects_mixed_local_and_remote_flags() -> None:
    """Local and remote destination flags are mutually exclusive."""
    with pytest.raises(ValueError, match="either --output"):
        resolve_cli_destination(
            output="./out",
            remote="deploy",
            remote_path=None,
            slug="whoami",
        )


def test_build_remote_shell_path_quotes_home_paths_with_spaces() -> None:
    """SSH mkdir paths should stay safe when the target contains spaces."""
    assert build_remote_shell_path("~/My Dir/app", trailing_slash=True) == "\"$HOME\"/'My Dir/app/'"


def test_build_scp_remote_target_preserves_home_expansion() -> None:
    """SCP targets should quote already-resolved absolute paths safely."""
    assert (
        build_scp_remote_target("deploy", "/home/test/My Dir/app", trailing_slash=True)
        == "deploy:'/home/test/My Dir/app/'"
    )


def test_resolve_remote_upload_target_expands_home_via_ssh(monkeypatch: pytest.MonkeyPatch) -> None:
    """SCP uploads should resolve ~ to the remote home directory before copying."""

    def fake_run(args: list[str], check: bool, capture_output: bool, text: bool) -> _Result:
        del check, capture_output, text
        assert args == ["ssh", "deploy", "printf '%s' \"$HOME\""]
        return _Result(returncode=0, stdout="/home/deploy")

    monkeypatch.setattr("cli.core.module.generation_destination.subprocess.run", fake_run)

    assert resolve_remote_upload_target("deploy", "~/dockhand", trailing_slash=True) == "deploy:/home/deploy/dockhand/"


def test_numbered_choice_accepts_numeric_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    """Numbered choices should accept the displayed index."""
    responses = iter(["2"])

    def fake_ask(*args: Any, **kwargs: Any) -> str:
        del args, kwargs
        return next(responses)

    monkeypatch.setattr("cli.core.input.input_manager.Prompt.ask", fake_ask)

    input_mgr = InputManager()

    assert input_mgr.numbered_choice("Store generated template in", ["local", "remote"], default="local") == "remote"


def test_numbered_choice_uses_numeric_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Numbered choices should display a clean numeric default."""
    captured: dict[str, Any] = {}

    def fake_ask(prompt: str, default: str = "", show_default: bool = False, **kwargs: Any) -> str:
        del prompt, kwargs
        captured["default"] = default
        captured["show_default"] = show_default
        return ""

    monkeypatch.setattr("cli.core.input.input_manager.Prompt.ask", fake_ask)

    input_mgr = InputManager()

    assert input_mgr.numbered_choice("Store generated template in", ["local", "remote"], default="local") == "local"
    assert captured == {"default": "1", "show_default": True}


def test_prompt_generation_destination_uses_numbered_choice_for_local(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Interactive destination selection should resolve local output via numbered choices."""
    calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    def fake_numbered_choice(self, prompt: str, choices: list[str], default: str | None = None) -> str:
        calls.append(("numbered_choice", (prompt, tuple(choices)), {"default": default}))
        del self
        return "local"

    def fake_text(self, prompt: str, default: str | None = None, **kwargs: Any) -> str:
        calls.append(("text", (prompt,), {"default": default, **kwargs}))
        del self
        return str(tmp_path / "whoami")

    monkeypatch.setattr(InputManager, "numbered_choice", fake_numbered_choice)
    monkeypatch.setattr(InputManager, "text", fake_text)

    destination = prompt_generation_destination("whoami")

    assert destination.mode == "local"
    assert destination.local_output_dir == tmp_path / "whoami"
    assert calls[0] == (
        "numbered_choice",
        ("Store generated template in", ("local", "remote")),
        {"default": "local"},
    )
    assert calls[1] == (
        "text",
        ("Local output directory",),
        {"default": str(Path.cwd() / "whoami")},
    )


def test_prompt_generation_destination_asks_for_remote_host_and_path(monkeypatch: pytest.MonkeyPatch) -> None:
    """Interactive remote destination should use direct text prompts for host and path."""
    calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
    responses = iter(["srv-test-1.home.clcreative.de", "~/dockhand", "", ""])

    def fake_numbered_choice(self, prompt: str, choices: list[str], default: str | None = None) -> str:
        calls.append(("numbered_choice", (prompt, tuple(choices)), {"default": default}))
        del self
        return "remote"

    def fake_text(self, prompt: str, default: str | None = None, **kwargs: Any) -> str:
        calls.append(("text", (prompt,), {"default": default, **kwargs}))
        del self
        return next(responses)

    monkeypatch.setattr(InputManager, "numbered_choice", fake_numbered_choice)
    monkeypatch.setattr(InputManager, "text", fake_text)

    destination = prompt_generation_destination("dockhand")

    assert destination.mode == "remote"
    assert destination.remote_host == "srv-test-1.home.clcreative.de"
    assert destination.remote_path == "~/dockhand"
    assert calls == [
        ("numbered_choice", ("Store generated template in", ("local", "remote")), {"default": "local"}),
        ("text", ("Remote server host or IP address",), {"default": None}),
        ("text", ("Remote target directory",), {"default": "~/dockhand"}),
        ("text", ("SSH port (leave empty for default 22)",), {"default": ""}),
        ("text", ("SSH identity file (leave empty for default)",), {"default": ""}),
    ]


# ---------------------------------------------------------------------------
# SSH option builders
# ---------------------------------------------------------------------------


def test_build_ssh_options_empty_when_no_params() -> None:
    """No SSH flags should be emitted when neither port nor identity file is given."""
    assert build_ssh_options() == []


def test_build_ssh_options_port_only() -> None:
    assert build_ssh_options(ssh_port=2222) == ["-p", "2222"]


def test_build_ssh_options_identity_only() -> None:
    assert build_ssh_options(ssh_identity_file="/home/me/.ssh/id_ed25519") == [
        "-i", "/home/me/.ssh/id_ed25519",
    ]


def test_build_ssh_options_port_and_identity() -> None:
    assert build_ssh_options(ssh_port=2222, ssh_identity_file="~/.ssh/lab_key") == [
        "-p", "2222", "-i", "~/.ssh/lab_key",
    ]


def test_build_scp_options_empty_when_no_params() -> None:
    """No SCP flags should be emitted when neither port nor identity file is given."""
    assert build_scp_options() == []


def test_build_scp_options_port_only() -> None:
    """SCP uses uppercase -P for port."""
    assert build_scp_options(ssh_port=2222) == ["-P", "2222"]


def test_build_scp_options_identity_only() -> None:
    assert build_scp_options(ssh_identity_file="/home/me/.ssh/id_ed25519") == [
        "-i", "/home/me/.ssh/id_ed25519",
    ]


def test_build_scp_options_port_and_identity() -> None:
    assert build_scp_options(ssh_port=2222, ssh_identity_file="~/.ssh/lab_key") == [
        "-P", "2222", "-i", "~/.ssh/lab_key",
    ]


# ---------------------------------------------------------------------------
# SSH parameter propagation through remote helpers
# ---------------------------------------------------------------------------


def test_resolve_remote_home_directory_passes_ssh_options(monkeypatch: pytest.MonkeyPatch) -> None:
    """resolve_remote_home_directory should forward -p and -i flags to ssh."""
    captured_args: list[list[str]] = []

    def fake_run(args: list[str], **kwargs: Any) -> _Result:
        captured_args.append(args)
        return _Result(returncode=0, stdout="/home/lab")

    monkeypatch.setattr("cli.core.module.generation_destination.subprocess.run", fake_run)

    result = resolve_remote_home_directory("lab-host", ssh_port=2222, ssh_identity_file="/keys/lab_key")

    assert result == "/home/lab"
    assert captured_args == [["ssh", "-p", "2222", "-i", "/keys/lab_key", "lab-host", "printf '%s' \"$HOME\""]]


def test_resolve_remote_home_directory_without_ssh_options(monkeypatch: pytest.MonkeyPatch) -> None:
    """resolve_remote_home_directory should emit no extra flags when SSH options are absent."""
    captured_args: list[list[str]] = []

    def fake_run(args: list[str], **kwargs: Any) -> _Result:
        captured_args.append(args)
        return _Result(returncode=0, stdout="/home/deploy")

    monkeypatch.setattr("cli.core.module.generation_destination.subprocess.run", fake_run)

    result = resolve_remote_home_directory("deploy")

    assert result == "/home/deploy"
    assert captured_args == [["ssh", "deploy", "printf '%s' \"$HOME\""]]


def test_resolve_remote_upload_target_propagates_ssh_options(monkeypatch: pytest.MonkeyPatch) -> None:
    """resolve_remote_upload_target should pass SSH options down to home-dir resolution."""
    captured_args: list[list[str]] = []

    def fake_run(args: list[str], **kwargs: Any) -> _Result:
        captured_args.append(args)
        return _Result(returncode=0, stdout="/home/lab")

    monkeypatch.setattr("cli.core.module.generation_destination.subprocess.run", fake_run)

    target = resolve_remote_upload_target(
        "lab-host", "~/app", trailing_slash=True,
        ssh_port=2222, ssh_identity_file="/keys/lab_key",
    )

    assert target == "lab-host:/home/lab/app/"
    assert captured_args == [["ssh", "-p", "2222", "-i", "/keys/lab_key", "lab-host", "printf '%s' \"$HOME\""]]


def test_write_rendered_files_remote_uses_ssh_options(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """write_rendered_files_remote should inject SSH/SCP options into home-probe, mkdir, and scp calls."""
    calls: list[list[str]] = []

    def fake_run(args: list[str], **kwargs: Any) -> _Result:
        calls.append(list(args))
        # Home-probe call returns a path; mkdir and scp always succeed.
        if "printf" in args:
            return _Result(returncode=0, stdout="/home/lab")
        return _Result(returncode=0)

    monkeypatch.setattr("cli.core.module.generation_destination.subprocess.run", fake_run)

    write_rendered_files_remote(
        "lab-host",
        "~/app",
        {"main.yaml": "key: value"},
        ssh_port=2222,
        ssh_identity_file="/keys/lab_key",
    )

    # Expect exactly three subprocess invocations: home probe, mkdir, scp.
    assert len(calls) == 3

    # 1) SSH home probe
    assert calls[0][0] == "ssh"
    assert "-p" in calls[0] and "2222" in calls[0]
    assert "-i" in calls[0] and "/keys/lab_key" in calls[0]
    assert "lab-host" in calls[0]

    # 2) SSH mkdir
    assert calls[1][0] == "ssh"
    assert "-p" in calls[1] and "2222" in calls[1]
    assert "-i" in calls[1] and "/keys/lab_key" in calls[1]
    assert "lab-host" in calls[1]
    assert any("mkdir" in arg for arg in calls[1])

    # 3) SCP upload
    assert calls[2][0] == "scp"
    assert "-P" in calls[2] and "2222" in calls[2]
    assert "-i" in calls[2] and "/keys/lab_key" in calls[2]
    assert "-r" in calls[2]


def test_write_rendered_files_remote_without_ssh_options(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """write_rendered_files_remote should not emit extra flags when no SSH options are given."""
    calls: list[list[str]] = []

    def fake_run(args: list[str], **kwargs: Any) -> _Result:
        calls.append(list(args))
        if "printf" in args:
            return _Result(returncode=0, stdout="/home/deploy")
        return _Result(returncode=0)

    monkeypatch.setattr("cli.core.module.generation_destination.subprocess.run", fake_run)

    write_rendered_files_remote(
        "deploy",
        "~/app",
        {"main.yaml": "key: value"},
    )

    assert len(calls) == 3

    # Home probe should be bare ssh
    assert calls[0] == ["ssh", "deploy", "printf '%s' \"$HOME\""]

    # mkdir should be bare ssh
    assert calls[1][0] == "ssh"
    assert "-p" not in calls[1]
    assert "-i" not in calls[1]

    # scp should be bare scp -r
    assert calls[2][0] == "scp"
    assert "-P" not in calls[2]
    assert "-i" not in calls[2]
    assert "-r" in calls[2]


# ---------------------------------------------------------------------------
# CLI destination resolution with SSH params
# ---------------------------------------------------------------------------


def test_resolve_cli_destination_passes_ssh_options() -> None:
    """resolve_cli_destination should store ssh_port and ssh_identity_file on the result."""
    dest = resolve_cli_destination(
        output=None,
        remote="lab-host",
        remote_path="~/app",
        slug="app",
        ssh_port=2222,
        ssh_identity_file="/keys/lab_key",
    )

    assert dest is not None
    assert dest.is_remote
    assert dest.remote_host == "lab-host"
    assert dest.remote_path == "~/app"
    assert dest.ssh_port == 2222
    assert dest.ssh_identity_file == "/keys/lab_key"


def test_resolve_cli_destination_ssh_options_default_none() -> None:
    """When SSH options are omitted the destination should carry None values."""
    dest = resolve_cli_destination(
        output=None,
        remote="deploy",
        remote_path=None,
        slug="app",
    )

    assert dest is not None
    assert dest.ssh_port is None
    assert dest.ssh_identity_file is None


def test_resolve_cli_destination_local_ignores_ssh_options() -> None:
    """SSH options should not appear on a local destination."""
    dest = resolve_cli_destination(
        output="/tmp/out",
        remote=None,
        remote_path=None,
        slug="app",
        ssh_port=2222,
        ssh_identity_file="/keys/lab_key",
    )

    assert dest is not None
    assert not dest.is_remote
    assert dest.ssh_port is None
    assert dest.ssh_identity_file is None


# ---------------------------------------------------------------------------
# GenerationDestination dataclass
# ---------------------------------------------------------------------------


def test_generation_destination_stores_ssh_fields() -> None:
    """The dataclass should expose ssh_port and ssh_identity_file fields."""
    dest = GenerationDestination(
        mode="remote",
        remote_host="lab-host",
        remote_path="~/app",
        ssh_port=2222,
        ssh_identity_file="/keys/lab_key",
    )

    assert dest.ssh_port == 2222
    assert dest.ssh_identity_file == "/keys/lab_key"


def test_generation_destination_ssh_fields_default_none() -> None:
    dest = GenerationDestination(mode="remote", remote_host="h", remote_path="~/p")

    assert dest.ssh_port is None
    assert dest.ssh_identity_file is None


# ---------------------------------------------------------------------------
# Interactive prompt collects SSH options
# ---------------------------------------------------------------------------


def test_prompt_generation_destination_collects_ssh_options(monkeypatch: pytest.MonkeyPatch) -> None:
    """Interactive remote prompts should capture SSH port and identity file."""
    responses = iter(["lab-host", "~/app", "2222", "/keys/lab_key"])

    def fake_numbered_choice(self, prompt: str, choices: list[str], default: str | None = None) -> str:
        del self
        return "remote"

    def fake_text(self, prompt: str, default: str | None = None, **kwargs: Any) -> str:
        del self
        return next(responses)

    monkeypatch.setattr(InputManager, "numbered_choice", fake_numbered_choice)
    monkeypatch.setattr(InputManager, "text", fake_text)

    dest = prompt_generation_destination("app")

    assert dest.mode == "remote"
    assert dest.remote_host == "lab-host"
    assert dest.remote_path == "~/app"
    assert dest.ssh_port == 2222
    assert dest.ssh_identity_file == "/keys/lab_key"

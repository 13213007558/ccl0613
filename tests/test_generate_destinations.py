"""Tests for generation destination resolution."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from cli.core.input import InputManager
from cli.core.module.generation_destination import (
    SSHConnectionOptions,
    build_remote_shell_path,
    build_scp_remote_target,
    prompt_generation_destination,
    resolve_cli_destination,
    resolve_remote_home_directory,
    resolve_remote_upload_target,
    write_rendered_files_remote,
)


class _CompletedProcess:
    """Minimal stand-in for subprocess.CompletedProcess used in monkeypatching."""

    def __init__(self, returncode: int, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


# A remote upload issues three subprocess calls: home probe + mkdir + scp.
EXPECTED_REMOTE_COMMAND_COUNT = 3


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

    class _Result:
        def __init__(self, returncode: int, stdout: str = "", stderr: str = "") -> None:
            self.returncode = returncode
            self.stdout = stdout
            self.stderr = stderr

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
    responses = iter(["srv-test-1.home.clcreative.de", "~/dockhand"])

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
    ]


def test_ssh_connection_options_use_distinct_port_flags_for_ssh_and_scp() -> None:
    """ssh uses a lowercase -p port flag while scp uses an uppercase -P flag."""
    options = SSHConnectionOptions(port=2222, identity_file="/keys/id_ed25519")

    assert options.ssh_args() == ["-p", "2222", "-i", "/keys/id_ed25519"]
    assert options.scp_args() == ["-P", "2222", "-i", "/keys/id_ed25519"]


def test_ssh_connection_options_emit_no_args_when_unset() -> None:
    """Default connection options should not inject any extra ssh/scp flags."""
    options = SSHConnectionOptions()

    assert options.ssh_args() == []
    assert options.scp_args() == []


def test_resolve_cli_destination_attaches_ssh_options() -> None:
    """Remote destinations should carry the resolved SSH connection options."""
    destination = resolve_cli_destination(
        output=None,
        remote="homelab",
        remote_path=None,
        slug="app",
        ssh_options=SSHConnectionOptions(port=2222, identity_file="/keys/id_ed25519"),
    )

    assert destination is not None
    assert destination.ssh_options == SSHConnectionOptions(port=2222, identity_file="/keys/id_ed25519")


def test_resolve_cli_destination_rejects_ssh_options_without_remote() -> None:
    """SSH connection flags are only meaningful together with --remote."""
    with pytest.raises(ValueError, match="require --remote"):
        resolve_cli_destination(
            output=None,
            remote=None,
            remote_path=None,
            slug="app",
            ssh_options=SSHConnectionOptions(port=2222),
        )


def test_resolve_remote_home_directory_uses_ssh_connection_options(monkeypatch: pytest.MonkeyPatch) -> None:
    """The home-directory probe should honor the configured port and identity file."""
    captured: dict[str, list[str]] = {}

    def fake_run(args: list[str], check: bool, capture_output: bool, text: bool) -> _CompletedProcess:
        del check, capture_output, text
        captured["args"] = list(args)
        return _CompletedProcess(returncode=0, stdout="/home/pi")

    monkeypatch.setattr("cli.core.module.generation_destination.subprocess.run", fake_run)

    options = SSHConnectionOptions(port=2222, identity_file="/keys/id_ed25519")
    assert resolve_remote_home_directory("homelab", options) == "/home/pi"
    assert captured["args"] == [
        "ssh",
        "-p",
        "2222",
        "-i",
        "/keys/id_ed25519",
        "homelab",
        "printf '%s' \"$HOME\"",
    ]


def test_write_rendered_files_remote_uses_same_ssh_options_for_all_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    """Home probe, remote mkdir, and scp upload must all use the same connection params."""
    options = SSHConnectionOptions(port=2222, identity_file="/keys/id_ed25519")
    calls: list[list[str]] = []

    def fake_run(args: list[str], check: bool, capture_output: bool, text: bool) -> _CompletedProcess:
        del check, capture_output, text
        calls.append(list(args))
        if args[0] == "ssh" and args[-1].startswith("printf"):
            return _CompletedProcess(returncode=0, stdout="/home/pi")
        return _CompletedProcess(returncode=0)

    monkeypatch.setattr("cli.core.module.generation_destination.subprocess.run", fake_run)

    write_rendered_files_remote("homelab", "~/app", {"main.tf": "x"}, options)

    assert len(calls) == EXPECTED_REMOTE_COMMAND_COUNT
    home_probe, mkdir_call, scp_call = calls

    # Home probe goes over ssh with the lowercase -p port flag.
    assert home_probe[:5] == ["ssh", "-p", "2222", "-i", "/keys/id_ed25519"]
    assert home_probe[5] == "homelab"
    assert home_probe[-1] == "printf '%s' \"$HOME\""

    # Remote mkdir reuses the exact same ssh connection params.
    assert mkdir_call[:5] == ["ssh", "-p", "2222", "-i", "/keys/id_ed25519"]
    assert mkdir_call[5] == "homelab"
    assert mkdir_call[-1] == 'mkdir -p -- "$HOME"/app'

    # scp upload reuses the params but with the uppercase -P port flag,
    # and targets the path resolved from the probed home directory.
    assert scp_call[:5] == ["scp", "-P", "2222", "-i", "/keys/id_ed25519"]
    assert scp_call[5] == "-r"
    assert scp_call[6].endswith("/.")
    assert scp_call[7] == "homelab:/home/pi/app/"


def test_write_rendered_files_remote_without_options_adds_no_ssh_flags(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without connection options the commands stay flag-free (backwards compatible)."""
    calls: list[list[str]] = []

    def fake_run(args: list[str], check: bool, capture_output: bool, text: bool) -> _CompletedProcess:
        del check, capture_output, text
        calls.append(list(args))
        if args[0] == "ssh" and args[-1].startswith("printf"):
            return _CompletedProcess(returncode=0, stdout="/home/pi")
        return _CompletedProcess(returncode=0)

    monkeypatch.setattr("cli.core.module.generation_destination.subprocess.run", fake_run)

    write_rendered_files_remote("homelab", "~/app", {"main.tf": "x"})

    assert len(calls) == EXPECTED_REMOTE_COMMAND_COUNT
    for call in calls:
        assert "-p" not in call
        assert "-P" not in call
        assert "-i" not in call
    assert calls[0][:2] == ["ssh", "homelab"]
    assert calls[1][:2] == ["ssh", "homelab"]
    assert calls[2][:2] == ["scp", "-r"]


def test_resolve_remote_upload_target_threads_ssh_options_into_home_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    """Resolving an scp target should probe the remote home using the given options."""
    captured: dict[str, list[str]] = {}

    def fake_run(args: list[str], check: bool, capture_output: bool, text: bool) -> _CompletedProcess:
        del check, capture_output, text
        captured["args"] = list(args)
        return _CompletedProcess(returncode=0, stdout="/home/deploy")

    monkeypatch.setattr("cli.core.module.generation_destination.subprocess.run", fake_run)

    options = SSHConnectionOptions(port=2200, identity_file="/keys/deploy")
    target = resolve_remote_upload_target("deploy", "~/dockhand", trailing_slash=True, ssh_options=options)

    assert target == "deploy:/home/deploy/dockhand/"
    assert captured["args"] == [
        "ssh",
        "-p",
        "2200",
        "-i",
        "/keys/deploy",
        "deploy",
        "printf '%s' \"$HOME\"",
    ]

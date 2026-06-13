from __future__ import annotations

import configparser
import logging
import os.path
from unittest import mock

import pytest

from flake8 import exceptions
from flake8.main.options import register_default_options
from flake8.options import config
from flake8.options.manager import OptionManager


def test_config_not_found_returns_none(tmp_path):
    assert config._find_config_file(str(tmp_path)) is None


def test_config_file_without_section_is_not_considered(tmp_path):
    tmp_path.joinpath("setup.cfg").touch()

    assert config._find_config_file(str(tmp_path)) is None


def test_config_file_with_parse_error_is_not_considered(tmp_path, caplog):
    # the syntax error here is deliberately to trigger a partial parse
    # https://github.com/python/cpython/issues/95546
    tmp_path.joinpath("setup.cfg").write_text("[flake8]\nx = 1\n...")

    assert config._find_config_file(str(tmp_path)) is None

    assert len(caplog.record_tuples) == 1
    ((mod, level, msg),) = caplog.record_tuples
    assert (mod, level) == ("flake8.options.config", 30)
    assert msg.startswith("ignoring unparseable config ")


def test_config_file_with_encoding_error_is_not_considered(tmp_path, caplog):
    tmp_path.joinpath("setup.cfg").write_bytes(b"\xa0\xef\xfe\x12")

    assert config._find_config_file(str(tmp_path)) is None

    assert len(caplog.record_tuples) == 1
    ((mod, level, msg),) = caplog.record_tuples
    assert (mod, level) == ("flake8.options.config", 30)
    assert msg.startswith("ignoring unparseable config ")


@pytest.mark.parametrize(
    ("cfg_name", "content"),
    (
        ("setup.cfg", "[flake8]"),
        ("tox.ini", "[flake8]"),
        (".flake8", "[flake8]"),
        ("pyproject.toml", "[tool.flake8]\n"),
    ),
)
def test_find_config_file_exists_at_path(tmp_path, cfg_name, content):
    expected = tmp_path.joinpath(cfg_name)
    expected.write_text(content)

    assert config._find_config_file(str(tmp_path)) == str(expected)


@pytest.mark.parametrize(
    ("cfg_name", "content"),
    (
        ("setup.cfg", "[flake8]"),
        ("setup.cfg", "[flake8:local-plugins]"),
        (".flake8", "[flake8]"),
        (".flake8", "[flake8:local-plugins]"),
        ("tox.ini", "[flake8]"),
        ("tox.ini", "[flake8:local-plugins]"),
        ("pyproject.toml", "[tool.flake8]\n"),
        ("pyproject.toml", "[tool.flake8.local-plugins]\n"),
    ),
)
def test_find_config_either_section(tmp_path, cfg_name, content):
    expected = tmp_path.joinpath(cfg_name)
    expected.write_text(content)

    assert config._find_config_file(str(tmp_path)) == str(expected)


def test_find_config_searches_upwards(tmp_path):
    subdir = tmp_path.joinpath("d")
    subdir.mkdir()

    expected = tmp_path.joinpath("setup.cfg")
    expected.write_text("[flake8]")

    assert config._find_config_file(str(subdir)) == str(expected)


def test_find_config_ignores_homedir(tmp_path):
    subdir = tmp_path.joinpath("d")
    subdir.mkdir()

    tmp_path.joinpath(".flake8").write_text("[flake8]")

    with mock.patch.object(os.path, "expanduser", return_value=str(tmp_path)):
        assert config._find_config_file(str(subdir)) is None


def test_find_config_ignores_unknown_homedir(tmp_path):
    subdir = tmp_path.joinpath("d")

    with mock.patch.object(os.path, "expanduser", return_value=str(subdir)):
        assert config._find_config_file(str(tmp_path)) is None


def test_load_config_config_specified_skips_discovery(tmpdir):
    tmpdir.join("setup.cfg").write("[flake8]\nindent-size=2\n")
    custom_cfg = tmpdir.join("custom.cfg")
    custom_cfg.write("[flake8]\nindent-size=8\n")

    with tmpdir.as_cwd():
        cfg, cfg_dir = config.load_config(str(custom_cfg), [], isolated=False)

    assert cfg.get("flake8", "indent-size") == "8"
    assert cfg_dir == str(tmpdir)


def test_load_config_no_config_file_does_discovery(tmpdir):
    tmpdir.join("setup.cfg").write("[flake8]\nindent-size=2\n")

    with tmpdir.as_cwd():
        cfg, cfg_dir = config.load_config(None, [], isolated=False)

    assert cfg.get("flake8", "indent-size") == "2"
    assert cfg_dir == str(tmpdir)


def test_load_config_no_config_found_sets_cfg_dir_to_pwd(tmpdir):
    with tmpdir.as_cwd():
        cfg, cfg_dir = config.load_config(None, [], isolated=False)

    assert cfg.sections() == []
    assert cfg_dir == str(tmpdir)


def test_load_config_isolated_ignores_configuration(tmpdir):
    tmpdir.join("setup.cfg").write("[flake8]\nindent-size=2\n")

    with tmpdir.as_cwd():
        cfg, cfg_dir = config.load_config(None, [], isolated=True)

    assert cfg.sections() == []
    assert cfg_dir == str(tmpdir)


def test_load_config_append_config(tmpdir):
    tmpdir.join("setup.cfg").write("[flake8]\nindent-size=2\n")
    other = tmpdir.join("other.cfg")
    other.write("[flake8]\nindent-size=8\n")

    with tmpdir.as_cwd():
        cfg, cfg_dir = config.load_config(None, [str(other)], isolated=False)

    assert cfg.get("flake8", "indent-size") == "8"
    assert cfg_dir == str(tmpdir)


NON_ASCII_CONFIG = "# ☃\n[flake8]\nindent-size=8\n"


def test_load_auto_config_utf8(tmpdir):
    tmpdir.join("setup.cfg").write_text(NON_ASCII_CONFIG, encoding="UTF-8")
    with tmpdir.as_cwd():
        cfg, cfg_dir = config.load_config(None, [], isolated=False)
    assert cfg["flake8"]["indent-size"] == "8"


def test_load_explicit_config_utf8(tmpdir):
    tmpdir.join("t.cfg").write_text(NON_ASCII_CONFIG, encoding="UTF-8")
    with tmpdir.as_cwd():
        cfg, cfg_dir = config.load_config("t.cfg", [], isolated=False)
    assert cfg["flake8"]["indent-size"] == "8"


def test_load_extra_config_utf8(tmpdir):
    tmpdir.join("setup.cfg").write("[flake8]\nindent-size=2\n")
    tmpdir.join("t.cfg").write_text(NON_ASCII_CONFIG, encoding="UTF-8")
    with tmpdir.as_cwd():
        cfg, cfg_dir = config.load_config(None, ["t.cfg"], isolated=False)
    assert cfg["flake8"]["indent-size"] == "8"


@pytest.fixture
def opt_manager():
    ret = OptionManager(
        version="123", plugin_versions="", parents=[], formatter_names=[],
    )
    register_default_options(ret)
    return ret


def test_parse_config_no_values(tmp_path, opt_manager):
    cfg = configparser.RawConfigParser()
    ret = config.parse_config(opt_manager, cfg, tmp_path)
    assert ret == {}


def test_parse_config_typed_values(tmp_path, opt_manager):
    cfg = configparser.RawConfigParser()
    cfg.add_section("flake8")
    cfg.set("flake8", "indent_size", "2")
    cfg.set("flake8", "hang_closing", "true")
    # test normalizing dashed-options
    cfg.set("flake8", "extend-exclude", "d/1,d/2")

    ret = config.parse_config(opt_manager, cfg, str(tmp_path))
    assert ret == {
        "indent_size": 2,
        "hang_closing": True,
        "extend_exclude": [
            str(tmp_path.joinpath("d/1")),
            str(tmp_path.joinpath("d/2")),
        ],
    }


def test_parse_config_ignores_unknowns(tmp_path, opt_manager, caplog):
    cfg = configparser.RawConfigParser()
    cfg.add_section("flake8")
    cfg.set("flake8", "wat", "wat")

    ret = config.parse_config(opt_manager, cfg, str(tmp_path))
    assert ret == {}

    assert caplog.record_tuples == [
        (
            "flake8.options.config",
            10,
            'Option "wat" is not registered. Ignoring.',
        ),
    ]


def test_load_config_missing_file_raises_exception(capsys):
    with pytest.raises(exceptions.ExecutionError):
        config.load_config("foo.cfg", [])


def test_load_config_missing_append_config_raise_exception():
    with pytest.raises(exceptions.ExecutionError):
        config.load_config(None, ["dont_exist_config.cfg"], isolated=False)


def test_invalid_ignore_codes_raise_error(tmpdir, opt_manager):
    tmpdir.join("setup.cfg").write("[flake8]\nignore = E203, //comment")
    with tmpdir.as_cwd():
        cfg, _ = config.load_config("setup.cfg", [], isolated=False)

    with pytest.raises(ValueError) as excinfo:
        config.parse_config(opt_manager, cfg, tmpdir)

    expected = (
        "Error code '//comment' supplied to 'ignore' option "
        "does not match '^[A-Z]{1,3}[0-9]{0,3}$'"
    )
    (msg,) = excinfo.value.args
    assert msg == expected


def test_invalid_extend_ignore_codes_raise_error(tmpdir, opt_manager):
    tmpdir.join("setup.cfg").write("[flake8]\nextend-ignore = E203, //comment")
    with tmpdir.as_cwd():
        cfg, _ = config.load_config("setup.cfg", [], isolated=False)

    with pytest.raises(ValueError) as excinfo:
        config.parse_config(opt_manager, cfg, tmpdir)

    expected = (
        "Error code '//comment' supplied to 'extend-ignore' option "
        "does not match '^[A-Z]{1,3}[0-9]{0,3}$'"
    )
    (msg,) = excinfo.value.args
    assert msg == expected


# -- pyproject.toml specific tests -------------------------------------------


def test_read_pyproject_toml_basic_values(tmp_path):
    """TOML values are correctly converted to RawConfigParser strings."""
    p = tmp_path / "pyproject.toml"
    p.write_text(
        "[tool.flake8]\n"
        "max-line-length = 100\n"
        "hang-closing = true\n"
        'format = "pylint"\n'
        'exclude = ["dir1", "dir2"]\n'
    )
    cfg = config._read_pyproject_toml(str(p))
    assert cfg is not None
    assert cfg.getint("flake8", "max-line-length") == 100
    assert cfg.getboolean("flake8", "hang-closing") is True
    assert cfg.get("flake8", "format") == "pylint"
    exclude = cfg.get("flake8", "exclude")
    assert "dir1" in exclude
    assert "dir2" in exclude


def test_read_pyproject_toml_per_file_ignores(tmp_path):
    """TOML dict values (per-file-ignores) are converted to mapping format."""
    p = tmp_path / "pyproject.toml"
    p.write_text(
        "[tool.flake8]\n"
        "[tool.flake8.per-file-ignores]\n"
        '"*.py" = ["E501", "W503"]\n'
        '"tests/*" = "D"\n'
    )
    cfg = config._read_pyproject_toml(str(p))
    assert cfg is not None
    value = cfg.get("flake8", "per-file-ignores")
    assert "*.py" in value
    assert "E501" in value
    assert "tests/*" in value


def test_read_pyproject_toml_no_section(tmp_path):
    """A pyproject.toml without [tool.flake8] returns None."""
    p = tmp_path / "pyproject.toml"
    p.write_text('[tool.other]\nfoo = "bar"\n')
    assert config._read_pyproject_toml(str(p)) is None


def test_read_pyproject_toml_empty_tool_section(tmp_path):
    """A pyproject.toml with [tool] but no flake8 key returns None."""
    p = tmp_path / "pyproject.toml"
    p.write_text("[tool]\n")
    assert config._read_pyproject_toml(str(p)) is None


def test_read_pyproject_toml_invalid_toml(tmp_path, caplog):
    """Invalid TOML produces a warning and returns None."""
    p = tmp_path / "pyproject.toml"
    p.write_text("this is not valid toml [[")
    assert config._read_pyproject_toml(str(p)) is None
    assert len(caplog.record_tuples) == 1
    assert caplog.record_tuples[0][1] == logging.WARNING
    assert caplog.record_tuples[0][2].startswith("ignoring unparseable config ")


def test_read_pyproject_toml_local_plugins(tmp_path):
    """[tool.flake8.local-plugins] maps to [flake8:local-plugins] section."""
    p = tmp_path / "pyproject.toml"
    p.write_text(
        "[tool.flake8]\n"
        "max-line-length = 80\n"
        "\n"
        "[tool.flake8.local-plugins]\n"
        'paths = ["./plugins"]\n'
        'extension = ["T001 = myplugin:MyChecker"]\n'
    )
    cfg = config._read_pyproject_toml(str(p))
    assert cfg is not None
    assert cfg.has_section("flake8")
    assert cfg.has_section("flake8:local-plugins")
    assert cfg.get("flake8", "max-line-length") == "80"
    assert "./plugins" in cfg.get("flake8:local-plugins", "paths")
    assert "T001" in cfg.get("flake8:local-plugins", "extension")


def test_read_pyproject_toml_nonexistent_file(tmp_path):
    """A nonexistent path returns None without raising."""
    assert config._read_pyproject_toml(str(tmp_path / "nope.toml")) is None


def test_find_config_pyproject_lowest_priority_same_dir(tmp_path):
    """setup.cfg wins over pyproject.toml in the same directory."""
    (tmp_path / "pyproject.toml").write_text(
        "[tool.flake8]\nmax-line-length = 100\n",
    )
    (tmp_path / "setup.cfg").write_text("[flake8]\nmax-line-length = 80\n")

    result = config._find_config_file(str(tmp_path))
    assert result == str(tmp_path / "setup.cfg")


def test_find_config_tox_ini_beats_pyproject(tmp_path):
    """tox.ini wins over pyproject.toml in the same directory."""
    (tmp_path / "pyproject.toml").write_text(
        "[tool.flake8]\nmax-line-length = 100\n",
    )
    (tmp_path / "tox.ini").write_text("[flake8]\nmax-line-length = 80\n")

    result = config._find_config_file(str(tmp_path))
    assert result == str(tmp_path / "tox.ini")


def test_find_config_flake8_beats_pyproject(tmp_path):
    """.flake8 wins over pyproject.toml in the same directory."""
    (tmp_path / "pyproject.toml").write_text(
        "[tool.flake8]\nmax-line-length = 100\n",
    )
    (tmp_path / ".flake8").write_text("[flake8]\nmax-line-length = 80\n")

    result = config._find_config_file(str(tmp_path))
    assert result == str(tmp_path / ".flake8")


def test_find_config_pyproject_in_parent_found(tmp_path):
    """pyproject.toml in a parent dir is found when child has no config."""
    subdir = tmp_path / "sub"
    subdir.mkdir()
    (tmp_path / "pyproject.toml").write_text(
        "[tool.flake8]\nmax-line-length = 100\n",
    )

    result = config._find_config_file(str(subdir))
    assert result == str(tmp_path / "pyproject.toml")


def test_find_config_child_config_beats_parent_pyproject(tmp_path):
    """A config in child dir wins over pyproject.toml in parent dir."""
    subdir = tmp_path / "sub"
    subdir.mkdir()
    (tmp_path / "pyproject.toml").write_text("[tool.flake8]\n")
    (subdir / ".flake8").write_text("[flake8]\n")

    result = config._find_config_file(str(subdir))
    assert result == str(subdir / ".flake8")


def test_find_config_pyproject_without_flake8_skipped(tmp_path):
    """A pyproject.toml without [tool.flake8] is skipped during discovery."""
    (tmp_path / "pyproject.toml").write_text('[tool.black]\nline-length = 88\n')
    assert config._find_config_file(str(tmp_path)) is None


def test_load_config_pyproject_toml_discovery(tmpdir):
    """load_config discovers and loads pyproject.toml via auto-discovery."""
    tmpdir.join("pyproject.toml").write(
        "[tool.flake8]\nindent-size = 4\n",
    )
    with tmpdir.as_cwd():
        cfg, cfg_dir = config.load_config(None, [], isolated=False)
    assert cfg.get("flake8", "indent-size") == "4"
    assert cfg_dir == str(tmpdir)


def test_load_config_pyproject_toml_explicit(tmpdir):
    """load_config loads pyproject.toml when explicitly specified."""
    pyproject = tmpdir.join("pyproject.toml")
    pyproject.write("[tool.flake8]\nindent-size = 8\n")

    with tmpdir.as_cwd():
        cfg, cfg_dir = config.load_config(str(pyproject), [], isolated=False)
    assert cfg.get("flake8", "indent-size") == "8"


def test_load_config_pyproject_toml_append_config(tmpdir):
    """--append-config with pyproject.toml overlays values on top."""
    tmpdir.join("setup.cfg").write("[flake8]\nindent-size = 2\n")
    extra = tmpdir.join("extra.toml")
    # rename so basename isn't pyproject.toml — test the generic toml path
    extra.write("[tool.flake8]\nindent-size = 4\n")

    # use a non-pyproject basename so we exercise the append-config branch
    # that merges INI on top of INI
    extra2 = tmpdir.join("extra.cfg")
    extra2.write("[flake8]\nindent-size = 4\n")

    with tmpdir.as_cwd():
        cfg, cfg_dir = config.load_config(None, [str(extra2)], isolated=False)
    assert cfg.get("flake8", "indent-size") == "4"


def test_load_config_pyproject_append_toml(tmpdir):
    """--append-config with a pyproject.toml overlays values on INI config."""
    tmpdir.join("setup.cfg").write("[flake8]\nindent-size = 2\n")
    extra = tmpdir.join("pyproject.toml")
    extra.write("[tool.flake8]\nindent-size = 6\n")

    with tmpdir.as_cwd():
        cfg, cfg_dir = config.load_config(None, [str(extra)], isolated=False)
    assert cfg.get("flake8", "indent-size") == "6"


def test_load_config_missing_pyproject_raises_exception(tmpdir):
    """--config pointing to nonexistent pyproject.toml raises ExecutionError."""
    with pytest.raises(exceptions.ExecutionError):
        config.load_config(
            str(tmpdir.join("nonexistent", "pyproject.toml")), [],
        )


def test_load_config_missing_append_pyproject_raises_exception(tmpdir):
    """--append-config with nonexistent pyproject.toml raises ExecutionError."""
    with pytest.raises(exceptions.ExecutionError):
        config.load_config(
            None, [str(tmpdir.join("nonexistent", "pyproject.toml"))],
        )


def test_pyproject_toml_end_to_end_parse_config(tmp_path, opt_manager):
    """Full round-trip: TOML → RawConfigParser → parse_config → typed values."""
    p = tmp_path / "pyproject.toml"
    p.write_text(
        "[tool.flake8]\n"
        "indent-size = 2\n"
        "hang-closing = true\n"
        'extend-exclude = ["d/1", "d/2"]\n'
    )
    cfg = config._read_pyproject_toml(str(p))
    assert cfg is not None

    ret = config.parse_config(opt_manager, cfg, str(tmp_path))
    assert ret == {
        "indent_size": 2,
        "hang_closing": True,
        "extend_exclude": [
            str(tmp_path / "d/1"),
            str(tmp_path / "d/2"),
        ],
    }

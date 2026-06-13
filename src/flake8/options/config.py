"""Config handling logic for Flake8."""
from __future__ import annotations

import configparser
import logging
import os.path
import sys
from typing import Any

if sys.version_info >= (3, 11):  # pragma: no cover (py311+)
    import tomllib
else:  # pragma: no cover (<py311)
    import tomli as tomllib

from flake8 import exceptions
from flake8.defaults import VALID_CODE_PREFIX
from flake8.options.manager import OptionManager

LOG = logging.getLogger(__name__)


def _stat_key(s: str) -> tuple[int, int]:
    # same as what's used by samefile / samestat
    st = os.stat(s)
    return st.st_ino, st.st_dev


def _pyproject_contains_flake8(path: str) -> bool:
    """Return whether a ``pyproject.toml`` declares ``[tool.flake8]``."""
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except OSError:
        # missing / unreadable: skip silently, matching `cfg.read` behavior
        return False
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        LOG.warning("ignoring unparseable config %s: %s", path, e)
        return False
    else:
        tool = data.get("tool")
        return isinstance(tool, dict) and "flake8" in tool


def _ini_contains_flake8(path: str) -> bool:
    """Return whether an INI config file declares a flake8 section."""
    cfg = configparser.RawConfigParser()
    try:
        cfg.read(path, encoding="UTF-8")
    except (UnicodeDecodeError, configparser.ParsingError) as e:
        LOG.warning("ignoring unparseable config %s: %s", path, e)
        return False
    else:
        return "flake8" in cfg or "flake8:local-plugins" in cfg


def _find_config_file(path: str) -> str | None:
    # on windows if the homedir isn't detected this returns back `~`
    home = os.path.expanduser("~")
    try:
        home_stat = _stat_key(home) if home != "~" else None
    except OSError:  # FileNotFoundError / PermissionError / etc.
        home_stat = None

    dir_stat = _stat_key(path)
    while True:
        # pyproject.toml has the lowest precedence of the discovered files
        # and is parsed as TOML rather than INI
        for candidate in ("setup.cfg", "tox.ini", ".flake8", "pyproject.toml"):
            cfg_path = os.path.join(path, candidate)
            if candidate == "pyproject.toml":
                found = _pyproject_contains_flake8(cfg_path)
            else:
                found = _ini_contains_flake8(cfg_path)
            if found:
                return cfg_path

        new_path = os.path.dirname(path)
        new_dir_stat = _stat_key(new_path)
        if new_dir_stat == dir_stat or new_dir_stat == home_stat:
            break
        else:
            path = new_path
            dir_stat = new_dir_stat

    # did not find any configuration file
    return None


def _stringify_toml_scalar(value: Any, *, option: str, filename: str) -> str:
    # NOTE: check ``bool`` before ``int`` -- ``bool`` is a subclass of ``int``
    if isinstance(value, bool):
        return "true" if value else "false"
    elif isinstance(value, (int, float)):
        return str(value)
    elif isinstance(value, str):
        return value
    else:
        raise exceptions.ExecutionError(
            f"{filename}: invalid value for option {option!r} in "
            f"[tool.flake8]: expected a string, number, boolean, or a list "
            f"of those but got {type(value).__name__}",
        )


def _stringify_toml_value(value: Any, *, option: str, filename: str) -> str:
    # configparser stores everything as strings and flake8 later splits
    # list-valued options on commas / whitespace, so join lists with newlines
    if isinstance(value, (list, tuple)):
        return "\n".join(
            _stringify_toml_scalar(item, option=option, filename=filename)
            for item in value
        )
    else:
        return _stringify_toml_scalar(value, option=option, filename=filename)


def _toml_sections_from_data(
    data: dict[str, Any],
    filename: str,
) -> dict[str, dict[str, str]] | None:
    """Convert a parsed ``pyproject.toml`` into configparser sections.

    Returns ``None`` when the file declares no ``[tool.flake8]`` table.
    """
    tool = data.get("tool")
    if not isinstance(tool, dict) or "flake8" not in tool:
        return None

    flake8_table = tool["flake8"]
    if not isinstance(flake8_table, dict):
        raise exceptions.ExecutionError(
            f"{filename}: [tool.flake8] must be a table",
        )
    flake8_table = dict(flake8_table)  # copy so we can pop the nested table

    sections: dict[str, dict[str, str]] = {}

    local_plugins = flake8_table.pop("local-plugins", None)
    if local_plugins is not None:
        if not isinstance(local_plugins, dict):
            raise exceptions.ExecutionError(
                f"{filename}: [tool.flake8.local-plugins] must be a table",
            )
        sections["flake8:local-plugins"] = {
            key: _stringify_toml_value(val, option=key, filename=filename)
            for key, val in local_plugins.items()
        }

    sections["flake8"] = {
        key: _stringify_toml_value(val, option=key, filename=filename)
        for key, val in flake8_table.items()
    }
    return sections


def _read_config_file(
    cfg: configparser.RawConfigParser,
    filename: str,
) -> bool:
    """Read an INI or TOML config file into ``cfg``, layering its values.

    Returns ``True`` if the file existed and was read.
    """
    if filename.endswith(".toml"):
        try:
            with open(filename, "rb") as f:
                data = tomllib.load(f)
        except FileNotFoundError:
            return False
        except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
            raise exceptions.ExecutionError(
                f"unable to parse config {filename}: {e}",
            )
        sections = _toml_sections_from_data(data, filename)
        if sections is not None:
            cfg.read_dict(sections)
        return True
    else:
        return bool(cfg.read(filename, encoding="UTF-8"))


def load_config(
    config: str | None,
    extra: list[str],
    *,
    isolated: bool = False,
) -> tuple[configparser.RawConfigParser, str]:
    """Load the configuration given the user options.

    - in ``isolated`` mode, return an empty configuration
    - if a config file is given in ``config`` use that, otherwise attempt to
      discover a configuration using ``setup.cfg`` / ``tox.ini`` / ``.flake8``
      / ``pyproject.toml`` (in that order of precedence)
    - finally, load any ``extra`` configuration files
    """
    pwd = os.path.abspath(".")

    if isolated:
        return configparser.RawConfigParser(), pwd

    if config is None:
        config = _find_config_file(pwd)

    cfg = configparser.RawConfigParser()
    if config is not None:
        if not _read_config_file(cfg, config):
            raise exceptions.ExecutionError(
                f"The specified config file does not exist: {config}",
            )
        cfg_dir = os.path.dirname(config)
    else:
        cfg_dir = pwd

    # TODO: remove this and replace it with configuration modifying plugins
    # read the additional configs afterwards
    for filename in extra:
        if not _read_config_file(cfg, filename):
            raise exceptions.ExecutionError(
                f"The specified config file does not exist: {filename}",
            )

    return cfg, cfg_dir


def parse_config(
    option_manager: OptionManager,
    cfg: configparser.RawConfigParser,
    cfg_dir: str,
) -> dict[str, Any]:
    """Parse and normalize the typed configuration options."""
    if "flake8" not in cfg:
        return {}

    config_dict = {}

    for option_name in cfg["flake8"]:
        option = option_manager.config_options_dict.get(option_name)
        if option is None:
            LOG.debug('Option "%s" is not registered. Ignoring.', option_name)
            continue

        # Use the appropriate method to parse the config value
        value: Any
        if option.type is int or option.action == "count":
            value = cfg.getint("flake8", option_name)
        elif option.action in {"store_true", "store_false"}:
            value = cfg.getboolean("flake8", option_name)
        else:
            value = cfg.get("flake8", option_name)

        LOG.debug('Option "%s" returned value: %r', option_name, value)

        final_value = option.normalize(value, cfg_dir)

        if option_name in {"ignore", "extend-ignore"}:
            for error_code in final_value:
                if not VALID_CODE_PREFIX.match(error_code):
                    raise ValueError(
                        f"Error code {error_code!r} "
                        f"supplied to {option_name!r} option "
                        f"does not match {VALID_CODE_PREFIX.pattern!r}",
                    )

        assert option.config_name is not None
        config_dict[option.config_name] = final_value

    return config_dict

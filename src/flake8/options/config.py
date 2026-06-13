"""Config handling logic for Flake8."""
from __future__ import annotations

import configparser
import logging
import os.path
import sys
from typing import Any

from flake8 import exceptions
from flake8.defaults import VALID_CODE_PREFIX
from flake8.options.manager import OptionManager

if sys.version_info >= (3, 11):
    import tomllib
else:
    try:
        import tomllib
    except ModuleNotFoundError:
        import tomli as tomllib  # type: ignore[no-redef]

LOG = logging.getLogger(__name__)


def _stat_key(s: str) -> tuple[int, int]:
    # same as what's used by samefile / samestat
    st = os.stat(s)
    return st.st_ino, st.st_dev


def _toml_value_to_config_string(value: Any) -> str:
    """Convert a TOML value to a string suitable for RawConfigParser.

    Produces strings compatible with downstream flake8 config parsing:
    - bools → ``"true"``/``"false"`` (for ``cfg.getboolean``)
    - ints → decimal string (for ``cfg.getint``)
    - lists → newline-joined strings (for ``parse_comma_separated_list``)
    - dicts → ``"pattern: code1,code2\\npattern2: code3"`` (for per-file-ignores)
    """
    if isinstance(value, bool):
        return "true" if value else "false"
    elif isinstance(value, int):
        return str(value)
    elif isinstance(value, str):
        return value
    elif isinstance(value, list):
        return "\n".join(str(item) for item in value)
    elif isinstance(value, dict):
        lines = []
        for pattern, codes in value.items():
            if isinstance(codes, list):
                codes_str = ",".join(str(c) for c in codes)
            else:
                codes_str = str(codes)
            lines.append(f"{pattern}: {codes_str}")
        return "\n".join(lines)
    else:
        return str(value)


def _read_pyproject_toml(path: str) -> configparser.RawConfigParser | None:
    """Read a pyproject.toml and extract [tool.flake8] into a RawConfigParser.

    Returns ``None`` if the file has no ``[tool.flake8]`` section or cannot
    be parsed.
    """
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except FileNotFoundError:
        return None
    except Exception as e:
        LOG.warning("ignoring unparseable config %s: %s", path, e)
        return None

    tool_section = data.get("tool", {})
    if "flake8" not in tool_section:
        return None

    tool_flake8 = dict(tool_section["flake8"])

    cfg = configparser.RawConfigParser()

    # Separate local-plugins into its own section
    local_plugins = tool_flake8.pop("local-plugins", None)

    # Always create the [flake8] section if it was present in pyproject.toml,
    # even if empty (mirrors configparser behavior for INI files).
    cfg.add_section("flake8")
    for key, value in tool_flake8.items():
        cfg.set("flake8", key, _toml_value_to_config_string(value))

    if local_plugins:
        cfg.add_section("flake8:local-plugins")
        for key, value in local_plugins.items():
            cfg.set(
                "flake8:local-plugins", key,
                _toml_value_to_config_string(value),
            )

    return cfg


def _find_config_file(path: str) -> str | None:
    # on windows if the homedir isn't detected this returns back `~`
    home = os.path.expanduser("~")
    try:
        home_stat = _stat_key(home) if home != "~" else None
    except OSError:  # FileNotFoundError / PermissionError / etc.
        home_stat = None

    dir_stat = _stat_key(path)
    while True:
        for candidate in ("setup.cfg", "tox.ini", ".flake8", "pyproject.toml"):
            cfg_path = os.path.join(path, candidate)

            if candidate == "pyproject.toml":
                # TOML files need a different parser
                if _read_pyproject_toml(cfg_path) is not None:
                    return cfg_path
            else:
                cfg = configparser.RawConfigParser()
                try:
                    cfg.read(cfg_path, encoding="UTF-8")
                except (UnicodeDecodeError, configparser.ParsingError) as e:
                    LOG.warning(
                        "ignoring unparseable config %s: %s", cfg_path, e,
                    )
                else:
                    # only consider it a config if it contains flake8 sections
                    if "flake8" in cfg or "flake8:local-plugins" in cfg:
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


def load_config(
    config: str | None,
    extra: list[str],
    *,
    isolated: bool = False,
) -> tuple[configparser.RawConfigParser, str]:
    """Load the configuration given the user options.

    - in ``isolated`` mode, return an empty configuration
    - if a config file is given in ``config`` use that, otherwise attempt to
      discover a configuration using ``tox.ini`` / ``setup.cfg`` / ``.flake8``
      / ``pyproject.toml``
    - finally, load any ``extra`` configuration files
    """
    pwd = os.path.abspath(".")

    if isolated:
        return configparser.RawConfigParser(), pwd

    if config is None:
        config = _find_config_file(pwd)

    cfg = configparser.RawConfigParser()
    if config is not None:
        if os.path.basename(config) == "pyproject.toml":
            if not os.path.isfile(config):
                raise exceptions.ExecutionError(
                    f"The specified config file does not exist: {config}",
                )
            cfg = _read_pyproject_toml(config) or configparser.RawConfigParser()
        else:
            if not cfg.read(config, encoding="UTF-8"):
                raise exceptions.ExecutionError(
                    f"The specified config file does not exist: {config}",
                )
        cfg_dir = os.path.dirname(config)
    else:
        cfg_dir = pwd

    # TODO: remove this and replace it with configuration modifying plugins
    # read the additional configs afterwards
    for filename in extra:
        if os.path.basename(filename) == "pyproject.toml":
            if not os.path.isfile(filename):
                raise exceptions.ExecutionError(
                    f"The specified config file does not exist: {filename}",
                )
            extra_cfg = _read_pyproject_toml(filename)
            if extra_cfg is not None:
                for section in extra_cfg.sections():
                    if not cfg.has_section(section):
                        cfg.add_section(section)
                    for key, value in extra_cfg.items(section):
                        cfg.set(section, key, value)
        else:
            if not cfg.read(filename, encoding="UTF-8"):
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
